# -*- coding: utf-8 -*-
"""sync 支持工具合集（F-98 P2b 合并，原 tools/sync/ 五脚本 → 单模块）。

子命令：autofill_repos / sync_self_repos / stats_report / fake_registry / accept_restore
用法：python3 tools/engine/support.py <cmd> [原脚本参数...]（参数与原脚本逐字兼容）
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import openpyxl
from openpyxl import load_workbook
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_TOOLS_ROOT = Path(__file__).resolve().parent.parent
if str(_TOOLS_ROOT) not in sys.path:
    sys.path.insert(0, str(_TOOLS_ROOT))
from pool_config import cred_api_token, cred_api_env_name, WORKBOOK, OWNER  # noqa: E402

DEFAULT_XLSX = Path(WORKBOOK)  # B21/R14：路径以 config.yaml 为权威源（原 catalogs/ 硬编码致 Issue #19 连败）
DATA_START_ROW = 2   # B20/R15：字段说明已迁到独立 sheet，数据从第 2 行起
API = "https://api.github.com/repos/{}"

# ---------------- autofill_repos ----------------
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

def autofill_main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", help="仅处理该行（owner/repo.git）")
    ap.add_argument("--xlsx", type=Path, default=DEFAULT_XLSX)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mark-deleted", action="store_true",
                    help="反向比对：GitHub 已删除（404）的仓库记录到 config/data/deleted-repos.json，"
                         "供 generate_manifests --skip-deleted 跳过同步（七件事架构第3件事）")
    args = ap.parse_args(argv)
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

# ---------------- sync_self_repos ----------------
def gh_get(url: str, token: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "manifests-sync-self",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as resp:
        return json.loads(resp.read().decode())

def fetch_self_repos(owner: str, token: str) -> dict:
    repos = {}
    page = 1
    while True:
        batch = gh_get(
            f"https://api.github.com/user/repos?per_page=100&page={page}&type=owner&sort=full_name",
            token,
        )
        if not batch:
            break
        for repo in batch:
            if repo.get("owner", {}).get("login") == owner:
                repos[repo["full_name"] + ".git"] = repo
        if len(batch) < 100:
            break
        page += 1
    return repos

def sync_self_main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Sync self-owned repositories (name prefix == config.self_owner) into the")
    parser.add_argument("--xlsx", type=Path, default=DEFAULT_XLSX)
    parser.add_argument("--dry-run", action="store_true", help="report actions without saving")
    args = parser.parse_args(argv)
    token = cred_api_token()
    if not token:
        print("%s not set" % cred_api_env_name())
        return 2
    if not args.xlsx.exists():
        print(f"错误：工作簿不存在：{args.xlsx}（权威路径来自 config.yaml paths.workbook）", file=sys.stderr)
        return 2
    wb = load_workbook(args.xlsx)
    ws = wb["repos"]
    header = [c.value for c in ws[1]]
    col = {name: header.index(name) + 1 for name in header if name}
    cfg_ws = wb["config"]
    self_owner = ""
    for row in cfg_ws.iter_rows(min_row=2, values_only=True):
        if row and str(row[0]).strip() == "self_owner":
            self_owner = str(row[1]).strip() if row[1] else ""
            break
    if not self_owner:
        print("config.self_owner missing")
        return 2
    try:
        upstream = fetch_self_repos(self_owner, token)
    except Exception as exc:  # noqa: BLE001 - report API failures verbatim
        print(f"GitHub API error: {exc}")
        return 2
    prefix = self_owner + "/"
    seen_names = set()
    actions = []
    max_row = ws.max_row
    for r in range(max_row, 2, -1):
        name = ws.cell(row=r, column=col["name"]).value
        name = str(name).strip() if name else ""
        if not name.startswith(prefix):
            continue
        seen_names.add(name)
        seen_before = any(
            str(ws.cell(row=rr, column=col["name"]).value or "").strip() == name
            for rr in range(3, r)
        )
        if seen_before:
            continue
        platform = str(ws.cell(row=r, column=col["platform"]).value or "").strip()
        if platform and platform != "github":
            actions.append(f"row {r}: {name} 平台为 {platform}，跳过（K5）")
            continue
        repo = upstream.get(name)
        if not repo:
            ws.delete_rows(r)
            actions.append(f"row {r}: {name} 上游已消失，删除整行")
            continue
        row_changes = []
        default_branch = repo.get("default_branch", "")
        if default_branch and str(ws.cell(row=r, column=col["branch"]).value or "").strip() != default_branch:
            ws.cell(row=r, column=col["branch"]).value = default_branch
            row_changes.append(f"branch={default_branch}")
        if not platform:
            ws.cell(row=r, column=col["platform"]).value = "github"
            row_changes.append("platform=github")
        description = repo.get("description") or ""
        if str(ws.cell(row=r, column=col["description"]).value or "").strip() != description.strip():
            ws.cell(row=r, column=col["description"]).value = description
            row_changes.append("description=API")
        visibility = "private" if (repo.get("visibility") == "private" or repo.get("private")) else "public"
        if str(ws.cell(row=r, column=col["仓库属性"]).value or "").strip() != visibility:
            ws.cell(row=r, column=col["仓库属性"]).value = visibility
            row_changes.append(f"仓库属性={visibility}")
        if not str(ws.cell(row=r, column=col["path"]).value or "").strip():
            ws.cell(row=r, column=col["path"]).value = "project/" + name[len(prefix):].removesuffix(".git")
            row_changes.append("path 补全")
        if row_changes:
            actions.append(f"row {r}: {name} 更新 " + ", ".join(row_changes))
    new_names = [n for n in upstream if n not in seen_names]
    for name in sorted(new_names):
        repo = upstream[name]
        r = ws.max_row + 1
        repo_short = name[len(prefix):-len(".git")]
        defaults = {
            "name": name,
            "path": f"project/{repo_short}",
            "branch": repo.get("default_branch", ""),
            "platform": "github",
            "description": repo.get("description") or "",
            "仓库属性": "private" if (repo.get("visibility") == "private" or repo.get("private")) else "public",
        }
        for key, value in defaults.items():
            if key in col:
                ws.cell(row=r, column=col[key]).value = value
        actions.append(f"row {r}: {name} 新增（API）")
    if args.dry_run:
        print(f"[dry-run] {len(actions)} action(s):")
        for action in actions:
            print("  " + action)
        return 0
    if not actions:
        print("no changes")
        return 0
    for name in wb.sheetnames[:4]:
        ws = wb[name]
        if not ws.auto_filter.ref:
            ws.auto_filter.ref = ws.dimensions
    wb.save(args.xlsx)
    print(f"saved {args.xlsx}; {len(actions)} action(s):")
    for action in actions:
        print("  " + action)
    return 0

# ---------------- stats_report ----------------
SHEET = "动态统计"
DATA_START = 3
HEADERS = ["name", "platform", "标签分类", "仓库属性", "stars", "forks", "pushed_at"]
DOCS = {
    "name": "仓库全名 owner/repo.git（与 repos 表一致）",
    "platform": "托管平台（github 行才有 API 指标，其余平台留空）",
    "标签分类": "引自 repos 表标签分类（管理统计维度）",
    "仓库属性": "public/private（引自 repos 表）",
    "stars": "GitHub API stargazers_count（实时拉取）",
    "forks": "GitHub API forks_count（实时拉取）",
    "pushed_at": "GitHub API pushed_at（UTC 日期部分）",
}
AUX_TAG_HEAD = 2      # J2:J15 标签计数，I2:I15 标签名
AUX_PLAT_HEAD = 19    # J19:J22 平台计数
AUX_VIS_ROW = 26      # I26/J26 public、I27/J27 private
HDR_FILL = PatternFill("solid", fgColor="37474F")
DOCS_FILL = PatternFill("solid", fgColor="E3E9F0")
BAND_FILL = PatternFill("solid", fgColor="D6DEE7")

def _gh_headers(token: str) -> dict:
    h = {"Accept": "application/vnd.github+json", "User-Agent": "manifests-stats"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h

def fetch_metrics(names: list[str], token: str, sleep: float = 0.15) -> dict:
    out: dict = {}
    for full in names:
        url = f"https://api.github.com/repos/{full}"
        req = urllib.request.Request(url, headers=_gh_headers(token))
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                d = json.load(resp)
            out[full] = {
                "stars": int(d.get("stargazers_count") or 0),
                "forks": int(d.get("forks_count") or 0),
                "pushed_at": (d.get("pushed_at") or "")[:10],
            }
        except Exception as exc:  # noqa: BLE001  (404 private/deleted → leave empty)
            print(f"  [warn] {full}: {exc}")
        time.sleep(sleep)
    return out

def build_sheet(wb, repos: list[dict], metrics: dict) -> None:
    if SHEET in wb.sheetnames:
        del wb[SHEET]
    ws = wb.create_sheet(SHEET)
    for c, h in enumerate(HEADERS, 1):
        cell = ws.cell(1, c)
        cell.value = h
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HDR_FILL
    for c, h in enumerate(HEADERS, 1):
        cell = ws.cell(2, c)
        cell.value = DOCS[h]
        cell.font = Font(italic=True, size=9, color="546E7A")
        cell.fill = DOCS_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for i, r in enumerate(repos):
        row = DATA_START + i
        full = r["name"]
        key = full[:-4] if full.endswith(".git") else full
        m = metrics.get(key, {})
        vals = [
            full,
            r.get("platform") or "",
            r.get("标签分类") or "",
            r.get("仓库属性") or "",
            m.get("stars"),
            m.get("forks"),
            m.get("pushed_at"),
        ]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row, c)
            if v is not None:
                cell.value = v
            if (row - DATA_START) % 2 == 0:
                cell.fill = BAND_FILL
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{row - 1}"
    gh_rows = DATA_START + len(repos) - 1
    stat = wb["统计"]
    tag_start = None
    for r in range(1, stat.max_row + 1):
        if stat.cell(r, 1).value == "标签分类体系（在此维护清单，下拉与统计自动跟随）":
            tag_start = r + 1
            break
    labels = []
    if tag_start:
        r = tag_start
        while stat.cell(r, 1).value:
            labels.append(stat.cell(r, 1).value)
            r += 1
    ws.cell(1, 10).value = "标签分布（图表数据源，勿手改）"
    for i, lab in enumerate(labels):
        ws.cell(AUX_TAG_HEAD + i, 9).value = lab
        ws.cell(AUX_TAG_HEAD + i, 10).value = f"=COUNTIF($C${DATA_START}:$C${gh_rows},I{AUX_TAG_HEAD + i})"
    platforms = sorted({r.get("platform") or "" for r in repos})
    ws.cell(18, 10).value = "平台分布（图表数据源，勿手改）"
    for i, p in enumerate(platforms):
        ws.cell(AUX_PLAT_HEAD + i, 9).value = p
        ws.cell(AUX_PLAT_HEAD + i, 10).value = f"=COUNTIF($B${DATA_START}:$B${gh_rows},I{AUX_PLAT_HEAD + i})"
    ws.cell(25, 10).value = "仓库属性（图表数据源，勿手改）"
    for i, v in enumerate(("public", "private")):
        ws.cell(AUX_VIS_ROW + i, 9).value = v
        ws.cell(AUX_VIS_ROW + i, 10).value = f"=COUNTIF($D${DATA_START}:$D${gh_rows},I{AUX_VIS_ROW + i})"
    _add_charts(ws, len(labels), len(platforms))
    _auto_width(ws)

# generate 3 native charts（bar/pie/line）至动态统计 sheet
def _add_charts(ws, n_labels: int, n_plats: int) -> None:
    bar = BarChart()
    bar.type, bar.style, bar.title = "col", 10, "标签分类分布"
    bar.add_data(Reference(ws, min_col=10, min_row=AUX_TAG_HEAD, max_row=AUX_TAG_HEAD + n_labels - 1), titles_from_data=False)
    bar.set_categories(Reference(ws, min_col=9, min_row=AUX_TAG_HEAD, max_row=AUX_TAG_HEAD + n_labels - 1))
    bar.height, bar.width, bar.legend = 8, 18, None
    ws.add_chart(bar, "M2")
    pie = PieChart()
    pie.title = "平台分布"
    pie.add_data(Reference(ws, min_col=10, min_row=AUX_PLAT_HEAD, max_row=AUX_PLAT_HEAD + n_plats - 1), titles_from_data=False)
    pie.set_categories(Reference(ws, min_col=9, min_row=AUX_PLAT_HEAD, max_row=AUX_PLAT_HEAD + n_plats - 1))
    pie.height, pie.width = 8, 12
    ws.add_chart(pie, "M20")
    vis = PieChart()
    vis.title = "public / private"
    vis.add_data(Reference(ws, min_col=10, min_row=AUX_VIS_ROW, max_row=AUX_VIS_ROW + 1), titles_from_data=False)
    vis.set_categories(Reference(ws, min_col=9, min_row=AUX_VIS_ROW, max_row=AUX_VIS_ROW + 1))
    vis.height, vis.width = 8, 12
    ws.add_chart(vis, "M38")

def _auto_width(ws) -> None:
    for col in range(1, len(HEADERS) + 1):
        best = 0
        for r in (1, 2):
            v = ws.cell(r, col).value or ""
            best = max(best, sum(2 if ord(ch) > 0x2E7F else 1 for ch in str(v)))
        ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = min(best + 2, 30)

def stats_main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Dynamically pull GitHub repository metrics and generate statistics charts into the 动态统计 sheet")
    ap.add_argument("--xlsx", type=Path, default=DEFAULT_XLSX, help="Workbook path")
    args = ap.parse_args(argv)
    token = cred_api_token()
    sys.path.insert(0, str(_TOOLS_ROOT / "generate"))
    import generate_manifests as gm  # noqa: E402  (load_from_excel reuse)
    ctx = gm.load_from_excel(str(args.xlsx))
    repos = ctx["repositories"]
    gh_names = []
    for r in repos:
        if r.get("platform") == "github":
            n = r["name"]
            gh_names.append(n[:-4] if n.endswith(".git") else n)
    print(f"Pulling metrics for {len(gh_names)} github repos (token: {'yes' if token else 'NO'}) ...")
    metrics = fetch_metrics(gh_names, token)
    wb = openpyxl.load_workbook(args.xlsx)
    build_sheet(wb, repos, metrics)
    wb.save(args.xlsx)
    got = len(metrics)
    print(f"动态统计 sheet rebuilt: {len(repos)} rows, {got}/{len(gh_names)} github repos with metrics.")
    return 0

# ---------------- fake_registry ----------------
def _sha256(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()

def _layer_blob(root, repo_path, payload):
    digest = _sha256(payload)
    bdir = Path(root) / repo_path / "blobs"
    bdir.mkdir(parents=True, exist_ok=True)
    (bdir / digest.replace(":", "_")).write_bytes(payload)
    return {"mediaType": "application/vnd.oci.image.layer.v1.tar", "digest": digest,
            "size": len(payload)}

STATS = {"blobs": 0, "manifests": 0, "blob_sizes": []}

def reset_stats():
    STATS["blobs"] = 0
    STATS["manifests"] = 0
    STATS["blob_sizes"] = []

def publish(root, image, repo_dir, origin, head=None, encrypted=False, extra_repos=None):
    root = Path(root)
    repo_path = image.replace("https://", "").split("/", 1)[-1].rsplit(":", 1)[0]
    tag = image.rsplit(":", 1)[1]
    repo_dir = Path(repo_dir)
    if not head:
        head = (repo_dir / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref:"):
            ref = head.split(":", 1)[1].strip()
            rp = repo_dir / ref
            if not rp.exists():
                for _alt in ("refs/heads/master", "refs/heads/main"):
                    if (repo_dir / _alt).exists():
                        ref = _alt
                        break
            head = (repo_dir / ref).read_text(encoding="utf-8").strip()
    inner = io.BytesIO()
    with tarfile.open(fileobj=inner, mode="w") as tf:
        tf.add(str(repo_dir), arcname=".")
    inner_bytes = inner.getvalue()
    pure = origin.rsplit("/", 1)[-1]
    name = pure[:-4] if pure.endswith(".git") else pure  # 与构建侧同口径：name=纯名，origin 带 .git
    group = image.rsplit(":", 1)[1]
    layer1 = io.BytesIO()
    with tarfile.open(fileobj=layer1, mode="w") as tf:
        info = tarfile.TarInfo("pools/%s/%s.tar" % (group, name))
        info.size = len(inner_bytes)
        tf.addfile(info, io.BytesIO(inner_bytes))
    repos = [{"name": name, "origin": origin, "path": "pools/%s/%s.tar" % (group, name),
              "sha256": hashlib.sha256(inner_bytes).hexdigest(), "head": head,
              "image": group, "encrypted": bool(encrypted)}]
    repos += list(extra_repos or [])
    for _r in repos:
        _r.setdefault("layer_index", 0)
    man_bytes = json.dumps({"group": group, "image": group, "repos": repos},
                           ensure_ascii=False).encode("utf-8")
    layer2 = io.BytesIO()
    with tarfile.open(fileobj=layer2, mode="w") as tf:
        info = tarfile.TarInfo("pools-manifest.json")
        info.size = len(man_bytes)
        tf.addfile(info, io.BytesIO(man_bytes))
    layers = [_layer_blob(root, repo_path, layer1.getvalue()),
              _layer_blob(root, repo_path, layer2.getvalue())]
    man = {"schemaVersion": 2,
           "mediaType": "application/vnd.oci.image.manifest.v1+json",
           "config": {"mediaType": "application/vnd.oci.image.config.v1+json",
                      "digest": _sha256(b"{}"), "size": 2},
           "layers": layers}
    raw = json.dumps(man).encode("utf-8")
    mdir = root / repo_path / "manifests"
    mdir.mkdir(parents=True, exist_ok=True)
    (mdir / ("%s.json" % tag)).write_bytes(raw)
    (mdir / ("%s.digest" % tag)).write_text(_sha256(raw), encoding="utf-8")
    return image, _sha256(raw)

class _Handler(BaseHTTPRequestHandler):
    root = None
    def log_message(self, *a):  # 静默（CI 日志只保留断言）
        return
    def _send(self, code, body=b"", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
    def do_HEAD(self):
        self.do_GET()
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if "/blobs/" in path:
            STATS["blobs"] += 1
            try:
                _rp, _dg = path[len("/v2/"):].split("/blobs/", 1)
                _f = Path(self.root) / _rp / "blobs" / _dg.replace(":", "_")
                STATS["blob_sizes"].append(_f.stat().st_size)
            except (OSError, ValueError):
                STATS["blob_sizes"].append(-1)
        elif "/manifests/" in path:
            STATS["manifests"] += 1
        root = Path(self.root)
        if path == "/token":
            return self._send(200, json.dumps({"token": "fake"}).encode(),
                              {"Content-Type": "application/json"})
        if path in ("/v2", "/v2/"):
            return self._send(200, b"{}", {"Content-Type": "application/json"})
        if not path.startswith("/v2/"):
            return self._send(404, b'{"errors":[{"code":"NOT_FOUND"}]}')
        rest = path[len("/v2/"):]
        if rest.endswith("/tags/list"):
            rp = rest[: -len("/tags/list")]
            mdir = root / rp / "manifests"
            tags = sorted(p.stem for p in mdir.glob("*.json")) if mdir.is_dir() else []
            return self._send(200, json.dumps({"tags": tags}).encode(),
                              {"Content-Type": "application/json"})
        if "/manifests/" in rest:
            rp, ref = rest.split("/manifests/", 1)
            f = root / rp / "manifests" / ("%s.json" % ref)
            dg = root / rp / "manifests" / ("%s.digest" % ref)
            if not f.is_file():
                return self._send(404, b'{"errors":[{"code":"MANIFEST_UNKNOWN"}]}')
            raw = f.read_bytes()
            return self._send(200, raw, {
                "Content-Type": "application/vnd.oci.image.manifest.v1+json",
                "Docker-Content-Digest": dg.read_text().strip() if dg.is_file() else _sha256(raw),
            })
        if "/blobs/" in rest:
            rp, digest = rest.split("/blobs/", 1)
            f = root / rp / "blobs" / digest.replace(":", "_")
            if not f.is_file():
                return self._send(404, b'{"errors":[{"code":"BLOB_UNKNOWN"}]}')
            data = f.read_bytes()
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                start = int(rng.split("=", 1)[1].split("-", 1)[0] or 0)
                body = data[start:]
                self.send_response(206)
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, len(data) - 1, len(data)))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)
                return None
            return self._send(200, data, {"Content-Type": "application/octet-stream"})
        return self._send(404, b'{"errors":[{"code":"NOT_FOUND"}]}')

def serve(root, port=0):
    handler = type("_H", (_Handler,), {"root": str(root)})
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, th, "http://127.0.0.1:%d" % srv.server_address[1]

def fake_registry_main(argv=None):
    ap = argparse.ArgumentParser(description="L2 假 registry——离线 OCI/ghcr 最小实现（stdlib，无第三方依赖）。")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("publish")
    p.add_argument("--root", required=True)
    p.add_argument("--repo", required=True, help="镜像引用，如 manifests:sample")
    p.add_argument("--repo-dir", required=True, help="本地裸仓目录")
    p.add_argument("--origin", required=True, help="仓 origin，如 owner/x.git")
    p.add_argument("--head", default="")
    s = sub.add_parser("serve")
    s.add_argument("--root", required=True)
    s.add_argument("--port", type=int, default=0)
    args = ap.parse_args(argv)
    if args.cmd == "publish":
        img, digest = publish(args.root, args.repo, args.repo_dir, args.origin, args.head)
        print("PUBLISHED %s %s" % (img, digest))
        return 0
    srv, _th, base = serve(args.root, args.port)
    print("FAKE_REGISTRY %s" % base, flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()
    return 0

# ---------------- accept_restore ----------------
import pool_restore as _pr  # noqa: E402  B20/R13：模块级引用，便于 L2 假 registry 注入 GHCR_BASE

def _repo_path(image):
    head = image.rsplit(":", 1)[0].replace("https://", "")
    if "/" in head:
        return head.split("/", 1)[1]
    import pool_config as _pc
    return "%s/%s" % (_pc.OWNER, head)

def _gate(name, ok, detail=""):
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, ("：" + detail) if detail else ""),
          file=sys.stdout if ok else sys.stderr)
    return {"gate": name, "ok": bool(ok), "detail": detail}

def _repo_available():
    return shutil.which("repo") is not None

def _last_line(rc):
    text = (rc.stderr or rc.stdout or "").strip()
    return text.splitlines()[-1] if text else ""

def _norm_repo(raw):
    s = (raw or "").strip()
    if s.startswith("error:"):
        s = s[len("error:"):].strip()
    if "Cannot checkout" in s:
        s = s.split("Cannot checkout", 1)[1].strip()
    if s.startswith("Cannot fetch"):
        toks = [t for t in s.split() if "/" in t]
        return toks[0].strip() if toks else ""
    s = s.rsplit(":", 1)[-1].strip() if s.count(":") and " " not in s.rsplit(":", 1)[-1] else s
    toks = [t for t in s.replace("(", " ").replace(")", " ").split() if "/" in t]
    return toks[-1] if toks else ""

def _failing_repos(log):
    out, in_fail = [], False
    for line in (log or "").splitlines():
        s = line.strip()
        if s.startswith("Failing repos"):
            in_fail = True
            continue
        if in_fail:
            if not s or s.startswith("="):
                in_fail = False
                continue
            out.append(s)
        elif s.startswith("error:"):
            out.append(s)
    return sorted(set(x for x in (_norm_repo(r) for r in out) if x))

def _landed_paths(landing):
    man = Path(landing) / "mirror-manifest.txt"
    if not man.is_file():
        return set()
    names = set()
    for line in man.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split("\t")
        if not parts or not parts[0].strip():
            continue
        origin = parts[0].strip()
        names.add(origin)
        names.add(origin[:-4] if origin.endswith(".git") else origin)
    return names

def _pool_miss(failing, landed):
    return sorted(set(failing or []) & set(landed or []))

def _network_line_count(log):
    n = 0
    for line in (log or "").splitlines():
        s = line.strip()
        if s.startswith("Fetching:") or "Downloading" in s or "Receiving objects" in s:
            n += 1
    return n

def run(image, meta, repo, landing, skip_g2=False, skip_g3=False, manifest_url="", manifest_xml="default.xml",
        key=None, decoder="ctd-decoder"):
    gates = []
    landing = Path(landing)
    landing.mkdir(parents=True, exist_ok=True)
    proj_root = landing  # PLN-20261210-001：顶层布局
    try:
        tok, mode = _pr.ghcr_token(_repo_path(image))
        man = _pr.http_json(_pr.GHCR_BASE + "/v2/%s/manifests/%s"
                            % (_repo_path(image), image.rsplit(":", 1)[1]), tok)
        layers = man.get("layers") or []
        gates.append(_gate("G0 清单可达", bool(layers),
                           "layers=%d base=%s token=%s" % (len(layers), _pr.GHCR_BASE, mode)))
    except Exception as exc:  # noqa: BLE001 验收闸门需把异常转成失败项
        gates.append(_gate("G0 清单可达", False, str(exc)[:200]))
        return gates
    head1 = ""
    repo_key = repo.rsplit("/", 1)[-1]
    if repo_key.endswith(".git"):
        repo_key = repo_key[:-4]
    try:
        work = landing / ".accept-work"
        work.mkdir(parents=True, exist_ok=True)
        rp, _pm, entry, tar_p = _pr.fetch_repo_tar(image, meta, repo_key, key=key,
                                                   decoder=decoder, work=str(work),
                                                   out_dir=str(landing))
        if tar_p is None:
            incr = (landing / _pr._proj_rel(entry)).exists()
            gates.append(_gate("G1 层拉取与落位", incr,
                               "SKIP_RESTORE 命中（增量跳过：本地 HEAD 与池清单一致）" if incr
                               else "首跑不应 SKIP_RESTORE（落位目录应为空）"))
            return gates
        keep = landing / str(entry.get("path") or "")
        if keep.parent and not keep.exists():
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tar_p, keep)
        dest = landing / _pr._proj_rel(entry)
        proj_root.mkdir(parents=True, exist_ok=True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        with tarfile.open(tar_p) as tf:
            tf.extractall(dest, filter="data")
        head1 = subprocess.run(["git", "--git-dir", str(dest), "rev-parse", "HEAD"],
                               capture_output=True, text=True).stdout.strip()
        want = str(entry.get("head") or "").strip()
        ok = bool(head1) and (not want or head1 == want)
        gates.append(_gate("G1 层拉取与落位", ok, "%s HEAD=%s want=%s"
                           % (dest, head1[:12], want[:12] or "-")))
    except Exception as exc:  # noqa: BLE001
        gates.append(_gate("G1 层拉取与落位", False, str(exc)[:200]))
        return gates
    if skip_g2:
        gates.append(_gate("G2 manifest 仓 init", True, "SKIP（--skip-g2）"))
    elif not _repo_available():
        gates.append(_gate("G2 manifest 仓 init", False, "环境缺 repo 工具（pip install repo 或 apt）"))
    else:
        url = manifest_url or ("file://%s/manifest" % Path(landing).resolve())
        rc = subprocess.run(["repo", "init", "-u", url, "-m", manifest_xml],
                            cwd=str(landing), capture_output=True, text=True)
        gates.append(_gate("G2 manifest 仓 init", rc.returncode == 0,
                           _last_line(rc) or "ok"))
    if skip_g3:
        gates.append(_gate("G3 检出", True, "SKIP（--skip-g3）"))
    elif not _repo_available():
        gates.append(_gate("G3 检出", False, "环境缺 repo 工具"))
    else:
        landed = _landed_paths(landing)
        rc = subprocess.run(["repo", "sync", "-j4"], cwd=str(landing),
                            capture_output=True, text=True)
        log = (rc.stdout or "") + (rc.stderr or "")
        failing = _failing_repos(log)
        pool_miss = _pool_miss(failing, landed)
        ok = rc.returncode == 0 or not pool_miss
        gates.append(_gate("G3 检出", ok, "rc=%s 失败仓=%d（池外降级 %d，池内失败 %d）%s"
                           % (rc.returncode, len(failing), len(failing) - len(pool_miss),
                              len(pool_miss), ("；" + ",".join(pool_miss[:3])) if pool_miss else "")))
        rc2 = subprocess.run(["repo", "sync", "-j4"], cwd=str(landing),
                             capture_output=True, text=True)
        log2 = (rc2.stdout or "") + (rc2.stderr or "")
        n2 = _network_line_count(log2)
        ok5 = n2 == 0 and (rc2.returncode == 0
                           or not _pool_miss(_failing_repos(log2), landed))
        gates.append(_gate("G5 幂等 0 下载", ok5,
                           "第二次 sync rc=%s 网络行=%d" % (rc2.returncode, n2)))
    try:
        _rp, _pm, _e, tar2 = _pr.fetch_repo_tar(image, meta, repo_key, key=key,
                                                decoder=decoder, out_dir=str(landing))
        head2 = subprocess.run(["git", "--git-dir", str(dest), "rev-parse", "HEAD"],
                               capture_output=True, text=True).stdout.strip()
        gates.append(_gate("G4 幂等重跑", tar2 is None and head2 == head1,
                           "SKIP_RESTORE=%s HEAD 一致=%s" % (tar2 is None, head2 == head1)))
    except Exception as exc:  # noqa: BLE001
        gates.append(_gate("G4 幂等重跑", False, str(exc)[:200]))
    return gates

def _default_decoder():
    for base in (Path.cwd(), Path(__file__).resolve().parents[2]):
        cand = base / "pool-tools" / "ctd-decoder"
        if cand.is_file():
            return str(cand)
    return "ctd-decoder"

def accept_restore_main(argv=None):
    ap = argparse.ArgumentParser(description="还原验收闸门 G0–G4（L2 假 registry / L3 真镜像通用）。")
    ap.add_argument("--image", required=True, help="镜像引用，如 manifests:sample")
    ap.add_argument("--meta", default="", help="meta 镜像（默认 <image>-meta）")
    ap.add_argument("--repo", required=True, help="仓 origin，如 owner/x.git")
    ap.add_argument("--landing", default="", help="落位根（默认临时目录）")
    ap.add_argument("--skip-g2", action="store_true")
    ap.add_argument("--skip-g3", action="store_true")
    ap.add_argument("--key", default="", help="JWE 私钥路径（加密层解密；明文层可省）")
    ap.add_argument("--decoder", default="", help="解密器路径（默认就近找 pool-tools/ctd-decoder）")
    ap.add_argument("--manifest-url", default="")
    ap.add_argument("--manifest-xml", default="default.xml")
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)
    landing = args.landing or tempfile.mkdtemp(prefix="accept-restore-")
    if args.meta:
        meta = args.meta
    else:
        head, _, tag = args.image.rpartition(":")
        meta = ("%s:%s-meta" % (head, tag)) if tag else (args.image + "-meta")
    gates = run(args.image, meta, args.repo, landing, args.skip_g2, args.skip_g3,
                args.manifest_url, args.manifest_xml,
                args.key or None, args.decoder or _default_decoder())
    failed = [g["gate"] for g in gates if not g["ok"]]
    result = {"image": args.image, "repo": args.repo, "landing": str(landing),
              "gates": gates, "failed": failed}
    if args.json:
        Path(args.json).write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    print("ACCEPT %s（%d/%d 通过）%s"
          % ("OK" if not failed else "FAIL", len(gates) - len(failed), len(gates),
             ("失败: " + ", ".join(failed)) if failed else ""))
    return 0 if not failed else 1

_CLI = {
    "autofill_repos": autofill_main,
    "sync_self_repos": sync_self_main,
    "stats_report": stats_main,
    "fake_registry": fake_registry_main,
    "accept_restore": accept_restore_main,
}

def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] in _CLI:
        return _CLI[args[0]](args[1:])
    print("usage: support.py {%s} [args...]" % "|".join(_CLI), file=sys.stderr)
    return 2

if __name__ == "__main__":
    sys.exit(main())
