#!/usr/bin/env python3
"""autofill_repos.py - 新仓库自动填充（TSK-20261128-015 #4）

对 manifests.xlsx repos 表 github 平台的行，扫描空字段并用 GitHub API 自动填充：
  branch <- default_branch; platform <- github（空才补）;
  description <- API description（空才补，自有行照 API、外部行同样可填）;
  仓库属性 <- private/public。
（B20/R15：仓库大小(MB)/language 列已退役，不再回填。）
知识列（purpose/标签分类/note/groups_manual/linkfiles）**永不自动填写**，
留人工/AI 辅助（当前无 LLM 凭证，规则推断不落盘）。

用法：
  python3 tools/autofill_repos.py [--repo owner/repo.git] [--dry-run]
  （GitHub 认证取 GH_TOKEN / GITHUB_TOKEN；无 token 时依赖匿名限额并可能 403）

原子性：仅更新存在且为空的单元格；任何写盘前打印全部拟议变更。
"""
from __future__ import annotations

# --- toolchain layering bootstrap: 分层后裸名 import 兼容（仓库内多目录 / kit 扁平双布局）---
import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
# 仓库布局下排除 kit 抽取目录 pool-tools（旧版模块会遮蔽 tools/common 权威源）
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
# --- end bootstrap ---
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

from openpyxl import load_workbook

REPO_ROOT = _ROOT
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))
from pool_config import cred_api_token, WORKBOOK  # noqa: E402  (§4 凭证单点收口 / D2 路径权威源)

DEFAULT_XLSX = Path(WORKBOOK)  # B21/R14：路径以 config.yaml 为权威源（原 catalogs/ 硬编码致 Issue #19 连败）
DATA_START_ROW = 2   # B20/R15：字段说明已迁到独立 sheet，数据从第 2 行起
API = "https://api.github.com/repos/{}"


def _token() -> str:
    return cred_api_token()


def _fetch(full_name: str, token: str) -> dict | None:
    req = urllib.request.Request(API.format(full_name))
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "manifests-autofill")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except Exception as exc:  # 404/403/网络
        print(f"  !! {full_name}: {exc}")
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", help="仅处理该行（owner/repo.git）")
    ap.add_argument("--xlsx", type=Path, default=DEFAULT_XLSX)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mark-deleted", action="store_true",
                    help="反向比对：GitHub 已删除（404）的仓库记录到 config/data/deleted-repos.json，"
                         "供 generate_manifests --skip-deleted 跳过同步（七件事架构第3件事）")
    args = ap.parse_args()

    token = _token()
    if not token:
        print("WARN: 无 GH_TOKEN/GITHUB_TOKEN，匿名限额（60/h）大概率不足")
    if not args.xlsx.exists():
        print(f"错误：工作簿不存在：{args.xlsx}（权威路径来自 config.yaml paths.workbook）", file=sys.stderr)
        return 2

    wb = load_workbook(args.xlsx)
    ws = wb["repos"]
    header = {str(ws.cell(row=1, column=c).value or "").strip(): c
              for c in range(1, ws.max_column + 1)}
    FILL = ["branch", "platform", "description", "仓库属性"]
    actions: list[tuple[int, str, str, object]] = []
    cache: dict[str, dict | None] = {}

    for r in range(DATA_START_ROW, ws.max_row + 1):
        name = str(ws.cell(row=r, column=1).value or "").strip()
        if not name or name == "合计":
            if name == "合计":
                break
            continue
        if args.repo and name != args.repo:
            continue
        platform = str(ws.cell(row=r, column=header["platform"]).value or "").strip()
        if platform != "github":
            continue
        empties = [f for f in FILL
                   if not str(ws.cell(row=r, column=header[f]).value or "").strip()]
        if not empties:
            continue
        full = name[:-4] if name.endswith(".git") else name
        if full not in cache:
            cache[full] = _fetch(full, token)
            time.sleep(0.2)
        m = cache[full]
        if not m:
            continue
        if "branch" in empties and m.get("default_branch"):
            actions.append((r, name, "branch", m["default_branch"]))
        if "platform" in empties:
            actions.append((r, name, "platform", "github"))
        if "description" in empties and m.get("description"):
            actions.append((r, name, "description", m["description"]))
        if "仓库属性" in empties:
            vis = "private" if (m.get("visibility") == "private" or m.get("private")) else "public"
            actions.append((r, name, "仓库属性", vis))
        # B20/R15：仓库大小(MB) / language 列已从 Excel 退役，此处不再回填。

    # 七件事-③：反向比对已删除仓库（只标记，不改 Excel 知识列；人工确认后移除行）
    if args.mark_deleted:
        deleted_path = args.xlsx.parent / "deleted-repos.json"
        known: list[str] = []
        if deleted_path.exists():
            try:
                known = json.loads(deleted_path.read_text(encoding="utf-8"))
            except Exception:
                known = []
        for r in range(DATA_START_ROW, ws.max_row + 1):
            name = str(ws.cell(row=r, column=1).value or "").strip()
            if not name or name == "合计":
                if name == "合计":
                    break
                continue
            platform = str(ws.cell(row=r, column=header.get("platform", 0)).value or "").strip()
            if platform != "github":
                continue
            full = name[:-4] if name.endswith(".git") else name
            if full in known:
                continue
            if full not in cache:
                cache[full] = _fetch(full, token)
                time.sleep(0.2)
            if cache[full] is None:
                # 404/不可达都先按删除候选记录；人工确认后从 Excel 移除
                known.append(full)
                print(f"  [deleted?] {full}")
        if known:
            if args.dry_run:
                print(f"dry-run：deleted-repos.json 拟更新为 {known}")
            else:
                deleted_path.write_text(json.dumps(known, indent=2, ensure_ascii=False) + "\n",
                                        encoding="utf-8")
                print(f"已写 {len(known)} 个删除候选 -> {deleted_path}")
        else:
            print("deleted-repos.json 无变化")
        return 0

    if not actions:
        print("无需填充：目标行无空字段（或 API 全部不可达）")
        return 0
    for r, name, field, val in actions:
        print(f"  行{r} {name}: {field} <- {val}")
    if args.dry_run:
        print(f"dry-run：共 {len(actions)} 项，未写盘")
        return 0
    for r, _, field, val in actions:
        ws.cell(row=r, column=header[field]).value = val
    wb.save(args.xlsx)
    print(f"已写 {len(actions)} 项 -> {args.xlsx}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
