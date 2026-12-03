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

from typing import Iterable, List, Optional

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
