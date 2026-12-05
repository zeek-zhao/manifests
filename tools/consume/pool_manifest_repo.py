#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B10/P0-4 + 硬性要求2/3：选组后自动生成可被 `repo init -u file://...` 使用的本地清单仓。

产物布局（<landing>/manifest/）：
  default.xml              —— 只 include 选中的组（按组名排序，幂等）
  include/group-<g>.xml    —— 从 kit 内 manifests/include/ 复制所选组分片
  remotes/remotes-local.xml —— 四个原名 remote（fetch 绝对路径占位，生成时注入）

关键语义：
- 追加组不重建：再次运行读已有 default.xml，对 include 做「并集」，仅追加新增组；
  已存在的 group-<g>.xml 分片一个字节都不重写（mtime 不变）；include/ 已有文件不覆盖。
- 分片来源优先级：kit_dir/manifests/include/ > 仓库 manifests/include/ > 快照动态生成。
- 纯本地文件操作，零网络、零下载；return 结构化结果供 installer/CLI 打印与验收。

红线：不生成 locked.xml；不写 remote="pool"；remote 只用 LOCAL_REMOTE_NAMES 四个原名。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

# 与 pool_mirror.LOCAL_REMOTE_NAMES 保持同一常量（不 import 以免 bootstrap 依赖）。
REMOTE_NAMES = ("github_https", "gitee_https", "gitlab_https", "yoctoproject_https")
XML_DECL = '<?xml version="1.0" encoding="UTF-8"?>'
DEFAULT_REMOTE = REMOTE_NAMES[0]


def _include_name(group: str) -> str:
    return "include/group-%s.xml" % group


def _fetch_base(landing_root: str) -> str:
    """绝对路径占位：<landing>/.repo/project-objects/（B10/P1-2 由生成时注入）。"""
    root = Path(str(landing_root)).expanduser().resolve()
    return "file://%s/.repo/project-objects/" % root


def read_existing_groups(default_xml: Path) -> list:
    """读已有 default.xml 的 include 组名（追加并集用）；不存在/损坏 → []。"""
    if not default_xml.is_file():
        return []
    try:
        text = default_xml.read_text(encoding="utf-8")
    except OSError:
        return []
    import re
    names = re.findall(r'<include\s+name="include/group-([^"]+)\.xml"\s*/?>', text)
    return sorted(set(names))


def _render_default_xml(groups: list, fetch: str) -> str:
    """default.xml：四原名 remote 内联 + 只 include 选中组（按组名排序）。"""
    lines = [XML_DECL,
             "<!-- 本地清单仓（B10）：repo init -u file://<landing>/manifest 可用；remote fetch 绝对路径生成时注入 -->",
             "<manifest>"]
    for name in REMOTE_NAMES:
        lines.append('    <remote name="%s" fetch="%s" />' % (name, fetch))
    lines.append('    <default remote="%s" sync-j="4" />' % DEFAULT_REMOTE)
    for g in sorted(set(groups)):
        lines.append('    <include name="%s" />' % _include_name(g))
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"


def _render_remotes_xml(fetch: str) -> str:
    lines = [XML_DECL,
             "<!-- 四个原名 remote（B10/P1-2）；fetch 绝对路径由生成时注入，非 remote=poll -->",
             "<manifest>"]
    for name in REMOTE_NAMES:
        lines.append('    <remote name="%s" fetch="%s" />' % (name, fetch))
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"


# B10-2/P0：platform → 四原名 remote（永远不用 image 名）；unknown 回退 github_https。
_PLATFORM_REMOTE = {
    "github": "github_https",
    "gitee": "gitee_https",
    "gitlab": "gitlab_https",
    "yocto": "yoctoproject_https",
    "yoctoproject": "yoctoproject_https",
}


def remote_for_platform(platform: str) -> str:
    """B10-2/P0：按 platform 映射原名 remote，绝不返回 image 名（private/ai 等）。"""
    return _PLATFORM_REMOTE.get(str(platform or "").strip().lower(), DEFAULT_REMOTE)


def _render_group_from_snapshot(group: str, snapshot: dict) -> str:
    """kit/仓库无该组分片时，从快照动态生成 group-<g>.xml（快照=唯一人工源）。

    B10-2/P0：project 必须同时带 path/name/remote（platform 原名）/
    revision=refs/heads/<branch> / dest-branch=<branch>；remote 永不用 image 名。
    """
    projects = [r for r in snapshot.get("repositories", [])
                if group in (r.get("groups") or [])]
    lines = [XML_DECL, "<manifest>"]
    for r in projects:
        branch = str(r.get("branch") or "").strip()
        revision = ("refs/heads/%s" % branch) if branch else (r.get("head") or "HEAD")
        remote = remote_for_platform(r.get("platform"))
        attrs = [
            ('path', r.get("path", "")),
            ('remote', remote),
            ('groups', ",".join(r.get("groups") or [])),
            ('name', r.get("name", "")),
            ('revision', revision),
        ]
        if branch:
            attrs.append(('dest-branch', branch))
        lines.append("    <project %s />" % " ".join(
            '%s="%s"' % (k, v) for k, v in attrs))
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"


def _source_dirs(kit_dir: str = ""):
    """分片来源搜索顺序：kit 内 manifests/include/ > 仓库 manifests/include/。"""
    dirs = []
    if kit_dir:
        dirs.append(Path(kit_dir) / "manifests" / "include")
    here = Path(__file__).resolve().parent
    dirs.append(here.parent.parent / "manifests" / "include")  # <repo>/manifests/include
    return [d for d in dirs if d.is_dir()]


def ensure_manifest_repo(landing_root: str, groups: list,
                         kit_dir: str = "", snapshot: dict = None) -> dict:
    """生成/追加 <landing>/manifest/ 本地清单仓（幂等并集）。

    返回：{"manifest_dir", "groups", "added", "reused", "created_files", "git_init"}
    - added：本次新 include 的组；reused：已在 default.xml 里、未重建的组。
    - created_files：本次新建/重写的相对文件名列表（分片已存在时不入列）。
    - git_init：是否本次执行了 git init（已存在 .git 则为 False）。
    """
    root = Path(str(landing_root)).expanduser().resolve()
    mdir = root / "manifest"
    inc = mdir / "include"
    rem = mdir / "remotes"
    mdir.mkdir(parents=True, exist_ok=True)
    inc.mkdir(parents=True, exist_ok=True)
    rem.mkdir(parents=True, exist_ok=True)

    default_xml = mdir / "default.xml"
    existing = read_existing_groups(default_xml)
    incoming = sorted(set(g for g in (groups or []) if str(g).strip()))
    union = sorted(set(existing) | set(incoming))    # 并集：追加不重建
    added = sorted(set(union) - set(existing))
    reused = sorted(set(union) & set(existing))

    fetch = _fetch_base(landing_root)
    created_files = []

    # 分片：仅新建缺失的；已存在的一个字节不动（mtime 不变）。
    src_dirs = _source_dirs(kit_dir)
    snap = snapshot if isinstance(snapshot, dict) else {}
    for g in union:
        dest = inc / ("group-%s.xml" % g)
        if not dest.exists():
            copied = False
            for sd in src_dirs:
                cand = sd / ("group-%s.xml" % g)
                if cand.is_file():
                    shutil.copyfile(cand, dest)
                    copied = True
                    break
            if not copied:
                dest.write_text(_render_group_from_snapshot(g, snap), encoding="utf-8")
            created_files.append("include/group-%s.xml" % g)

    # remotes-local.xml：四个原名 remote；已存在则不重写（幂等）。
    remotes_xml = rem / "remotes-local.xml"
    if not remotes_xml.exists():
        remotes_xml.write_text(_render_remotes_xml(fetch), encoding="utf-8")
        created_files.append("remotes/remotes-local.xml")

    # default.xml：按并集重写 include 行（排序保证幂等；分片不动）。
    default_xml.write_text(_render_default_xml(union, fetch), encoding="utf-8")
    if "default.xml" not in created_files:
        created_files.append("default.xml")

    # git init 成清单仓（幂等：已有 .git 跳过）。
    git_init = False
    if not (mdir / ".git").exists():
        try:
            subprocess.run(["git", "init", "-q", str(mdir)], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            git_init = True
        except (OSError, subprocess.SubprocessError):
            git_init = False

    return {"manifest_dir": str(mdir), "groups": union, "added": added,
            "reused": reused, "created_files": created_files, "git_init": git_init}


def _selftest() -> int:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="mrepo-") as td:
        snap = {"repositories": [
            {"path": "a/x", "groups": ["g1"], "image": "g1", "name": "o/x.git"},
            {"path": "b/y", "groups": ["g2"], "image": "g2", "name": "o/y.git"},
        ]}
        r1 = ensure_manifest_repo(td, ["g1", "g2"], snapshot=snap)
        assert r1["groups"] == ["g1", "g2"], r1
        assert sorted(r1["added"]) == ["g1", "g2"], r1
        d = Path(td) / "manifest"
        assert (d / "default.xml").is_file() and (d / ".git").is_dir()
        assert (d / "remotes" / "remotes-local.xml").is_file()
        assert 'remote="pool"' not in (d / "default.xml").read_text(encoding="utf-8")
        g2 = d / "include" / "group-g2.xml"
        mt = g2.stat().st_mtime_ns
        r2 = ensure_manifest_repo(td, ["g1", "g3"], snapshot=snap)  # 追加 g3
        assert r2["groups"] == ["g1", "g2", "g3"], r2
        assert r2["added"] == ["g3"] and "g2" in r2["reused"], r2
        assert g2.stat().st_mtime_ns == mt, "已有分片被重写（mtime 变化）"
        assert r2["git_init"] is False, "重复运行不应再 git init"
        inc_count = (d / "default.xml").read_text(encoding="utf-8").count("<include ")
        assert inc_count == 3, inc_count
    return 0


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if argv and argv[0] == "--selftest":
        return _selftest()
    p = argparse.ArgumentParser(description="B10 本地清单仓生成（幂等并集）")
    p.add_argument("--landing-root", required=True)
    p.add_argument("--groups", required=True, help="逗号分隔组名")
    p.add_argument("--kit-dir", default="")
    p.add_argument("--snapshot", default="", help="快照 JSON（无 kit 分片时动态生成）")
    a = p.parse_args(argv)
    snap = None
    if a.snapshot and Path(a.snapshot).is_file():
        snap = json.loads(Path(a.snapshot).read_text(encoding="utf-8"))
    groups = [g.strip() for g in a.groups.split(",") if g.strip()]
    result = ensure_manifest_repo(a.landing_root, groups, a.kit_dir, snap)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
