"""repo manifest 渲染共享层（审计 P0-2 / 决策 D3：XML 生成单一实现）。

构建侧（generate_manifests.py，Excel→XML）与还原侧（pool_mirror.py，
pools-manifest.json→XML）共用 render_project / render_manifest，
保证两侧 project dict 契约与 XML 形态一致；差异仅数据源：
  - 构建侧 revision=refs/heads/<branch>；还原侧 revision=对账 HEAD（离线锁定）。
  - 还原侧 remote 名固定 "pool"、fetch 指向本地 mirror 根（file://<mirror-root>/）。

project dict 契约（两侧一致）：
    name        仓标识（构建侧=Excel name；还原侧=<纯名>.git，须与本地 .git 目录名一致）
    path        语义检出路径（Excel path 列；还原侧旧池回退纯名）
    remote      remote 名
    groups      组列表（list[str]）
    dest_branch 分支（可 None → XML 省略 dest-branch 属性）
    revision    refs/heads/<branch> 或锁定 HEAD 或 "HEAD"（可 None → XML 省略 revision）
    linkfiles   [{"src": ..., "dest": ...}]（离线完整保留）
"""

# --- toolchain layering bootstrap: 分层后裸名 import 兼容（仓库内多目录 / kit 扁平双布局）---
import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir()]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
# --- end bootstrap ---
from typing import Iterable, List

from pool_config import OWNER, REPO_SYNC_J

XML_DECL = '<?xml version="1.0" encoding="UTF-8"?>'


def render_project(project: dict) -> List[str]:
    """单个 <project> 元素（含 linkfile 子元素）；属性顺序与构建侧历史输出一致。"""
    attrs = [
        ('path', project["path"]),
        ('remote', project["remote"]),
        ('groups', ",".join(project["groups"])),
        ('name', project["name"]),
    ]
    if project.get("dest_branch"):
        attrs.append(('dest-branch', project["dest_branch"]))
    if project.get("revision"):
        attrs.append(('revision', project["revision"]))
    head = ("    <project " + " ".join('%s="%s"' % (k, v) for k, v in attrs)
            + (" >" if project.get("linkfiles") else " />"))
    lines = [head]
    for lf in project.get("linkfiles") or []:
        lines.append('        <linkfile src="%s" dest="%s" />' % (lf["src"], lf["dest"]))
    if project.get("linkfiles"):
        lines.append("    </project>")
    return lines


def render_manifest(projects: Iterable[dict], headers: Iterable[str] = (),
                    prelude_lines: Iterable[str] = (),
                    comments: Iterable[str] = ()) -> str:
    """完整 manifest XML 文本。

    headers:   <include name="..."/> 行（构建侧清单头；4 空格缩进）
    prelude_lines: <remote>/<default> 等前置元素行（调用方自带缩进）
    comments:  XML 声明与 <manifest> 之间的注释行
    """
    lines = [XML_DECL]
    lines.extend(comments)
    lines.append("<manifest>")
    headers = list(headers)
    for h in headers:
        lines.append('    <include name="%s" />' % h)
    lines.extend(prelude_lines)
    projects = list(projects)
    if projects and headers:
        lines.append("")
    for project in projects:
        lines.extend(render_project(project))
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"


REMOTE_FETCH = "https://github.com/" + OWNER


def build_locked_xml(pools_man):
    """审计 P1-6：发版锁定清单 locked.xml —— revision=构建期 40 位 HEAD SHA。

    数据源=组池 pools-manifest（build 侧已回填 sem_path/branch/groups/head）；
    无有效 head 的仓跳过（locked 语义=只锁定已知 SHA），数量计入注释行。
    """
    from pool_registry import HEX40
    projects, skipped = [], []
    for r in pools_man.get("repos", []):
        head = (r.get("head") or "").strip()
        if not HEX40.match(head):
            skipped.append(r.get("name"))
            continue
        projects.append({
            "name": r.get("origin") or (r["name"] + ".git"),
            "path": r.get("sem_path") or r["name"],
            "remote": "pool",
            "groups": r.get("groups") or [pools_man.get("group", "pool")],
            "dest_branch": r.get("branch") or None,
            "revision": head,
        })
    comments = [
        "locked.xml — 发版锁定清单（审计 P1-6）：revision=构建期 HEAD SHA",
        "数据源=%s（组 %s）；无 head 记录跳过 %d 仓" % (
            pools_man.get("image", "?"), pools_man.get("group", "?"), len(skipped)),
    ]
    return render_manifest(projects, prelude_lines=[
        '<remote name="pool" fetch="%s" />' % REMOTE_FETCH,
        '<default remote="pool" sync-j="%d" />' % REPO_SYNC_J,
    ], comments=comments)
