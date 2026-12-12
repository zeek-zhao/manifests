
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
from typing import Iterable, List

XML_DECL = '<?xml version="1.0" encoding="UTF-8"?>'

def render_project(project: dict) -> List[str]:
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

# B9-2：build_locked_xml（发版锁定清单 locked.xml，remote="pool"）已按 D9 删除——
# 消费端禁止生成 locked.xml、禁止 remote="pool"（F-96：本地 XML 清单已整体退役）。
