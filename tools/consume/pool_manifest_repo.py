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
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# 与 pool_mirror.LOCAL_REMOTE_NAMES 保持同一常量（不 import 以免 bootstrap 依赖）。
REMOTE_NAMES = ("github_https", "gitee_https", "gitlab_https", "yoctoproject_https")
XML_DECL = '<?xml version="1.0" encoding="UTF-8"?>'
DEFAULT_REMOTE = REMOTE_NAMES[0]

# B13/P0-1：清单仓「生成即提交」——注入固定身份，不依赖用户全局 git 配置，禁用 gpg 签名。
_GIT_IDENTITY = ["-c", "user.name=pool", "-c", "user.email=pool@local",
                 "-c", "commit.gpgsign=false"]


class ManifestCommitError(RuntimeError):
    """清单仓提交或 ls-remote 自检失败（B13/P0-1）；CLI 映射为 rc=8。"""


def _git(mdir: Path, args: list, check: bool = True) -> subprocess.CompletedProcess:
    """在清单仓内执行带固定身份的 git 子命令。"""
    cmd = ["git", "-C", str(mdir)] + _GIT_IDENTITY + args
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and r.returncode != 0:
        raise ManifestCommitError("git %s 失败: %s" % (
            " ".join(args), (r.stderr or r.stdout).strip()[:300]))
    return r


def _atomic_write(path: Path, text: str) -> None:
    """临时文件 + os.replace 原子替换，杜绝半写 default.xml/include（B13/P0-2）。"""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(path))


def _include_name(group: str) -> str:
    return "include/group-%s.xml" % group


def _fetch_base(landing_root: str) -> str:
    """绝对路径占位：<landing>/（PLN-20261210-001 顶层布局；仅离线模式用）。"""
    root = Path(str(landing_root)).expanduser().resolve()
    return "file://%s/" % root


# N5：本地清单 remote 默认指向各平台 https 源（用户裁定：default.xml 默认 https，
# 本地镜像目录通过 repo --reference 加速，不再写死本机 file:// 路径）。
REMOTE_FETCHES = {
    "github_https": "https://github.com/",
    "gitee_https": "https://gitee.com/",
    "gitlab_https": "https://gitlab.com/",
    "yoctoproject_https": "https://git.yoctoproject.org/git/",
}


def _fetch_map(offline: bool = False, landing_root: str = "") -> dict:
    """remote→fetch 映射；https 默认，offline=True 时回落本地池 file://（N5）。"""
    if not offline:
        return dict(REMOTE_FETCHES)
    base = _fetch_base(landing_root)
    return {n: base for n in REMOTE_NAMES}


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


def _render_default_xml(groups: list, fetch: str, fetch_map: dict = None) -> str:
    """default.xml：四原名 remote 内联（N5：默认各平台 https，offline 时本地池）+ 只 include 选中组。"""
    fm = fetch_map or {n: fetch for n in REMOTE_NAMES}
    lines = [XML_DECL,
             "<!-- 本地清单仓（B10/N5）：repo init -u file://<landing>/manifest 可用；remote 默认 https 源，离线加速走 repo 加 reference=landing 参数 -->",
             "<manifest>"]
    for name in REMOTE_NAMES:
        lines.append('    <remote name="%s" fetch="%s" />' % (name, fm[name]))
    lines.append('    <default remote="%s" sync-j="4" />' % DEFAULT_REMOTE)
    for g in sorted(set(groups)):
        lines.append('    <include name="%s" />' % _include_name(g))
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"


def _patch_revisions(xml_path: Path, heads: dict) -> int:
    """F-81i：分片 project revision 用池真实 head 覆写（mirror-manifest.txt 权威）。

    Excel 未配 branch 的仓（robot 三仓实锤）revision=refs/heads/main 与 bare 实际
    分支不符→repo 检出失败「工作区缺 git 仓」；head 短 sha 与池 tar 精确对应，
    fetch 全 refs 后必可检出。返回覆盖条数。
    """
    text = xml_path.read_text(encoding="utf-8")
    n = 0
    for origin, head in heads.items():
        if not head or head == "-":
            continue
        # project 行按 name=origin 锚定，revision 换成 head
        pattern = re.compile(
            r'(<project\b[^>]*\bname="%s"[^>]*\brevision=")[^"]*(")' % re.escape(origin))
        text, k = pattern.subn(lambda m: m.group(1) + head + m.group(2), text)
        n += k
    if n:
        _atomic_write(xml_path, text)
    return n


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
    B16/MS-3 多组去重：过滤维度=image==group（桶唯一键，与池构建/kit 分片同维度）。
    旧口径 groups 列表含 group 会让多组仓（groups=[robot,zeek]）进多个分片，
    default.xml 并集 include 即 repo duplicate project——分组重叠由此根除。
    """
    projects = [r for r in snapshot.get("repositories", [])
                if str(r.get("image") or "").strip() == group]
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


def _project_names(xml_path: Path) -> set:
    """解析分片中全部 project name（跨分片去重检测用）。"""
    try:
        text = xml_path.read_text(encoding="utf-8")
    except OSError:
        return set()
    return set(re.findall(r'<project\b[^>]*\bname="([^"]+)"', text))


def _project_rows(xml_path: Path) -> list:
    """B17/P0-5：解析分片的 (name, path, 整行) 三元组列表（只含 <project 行）。"""
    try:
        text = xml_path.read_text(encoding="utf-8")
    except OSError:
        return []
    rows = []
    for line in text.splitlines():
        m = re.search(r'<project\b[^>]*\bname="([^"]+)"', line)
        if not m:
            continue
        pm = re.search(r'\bpath="([^"]*)"', line)
        rows.append((m.group(1), pm.group(1) if pm else "", line))
    return rows


def _attr(line: str, key: str) -> str:
    m = re.search(r'\b%s="([^"]*)"' % key, line)
    return m.group(1) if m else ""


def _dedup_union(inc: Path, union: list) -> dict:
    """B17/P0-5 多组去重合并（取代旧「检测到重复即 raise」）：

    - **首组拥有**：同一 project name 出现在多个组分片时，归属字母序最小的组；
      其余分片物理剔除该 project 行（重写分片；确定性——同组集合重跑结果一致）。
    - **groups 并集**：owner 行的 groups 属性 = 该 name 出现过的所有组 ∪ 原行 groups
      （排序去重；其余属性原样保留）。
    - **同名双 path 判数据错**：同 name 的 path 不一致（如 obsidian 历史双行）属
      数据矛盾，静默去重会埋雷 → raise ValueError（Excel/快照修数）。
    - 返回 {"rewritten": [分片相对名], "merged": [name, ...]}；历史脏分片首次
      重写一次后即幂等（再跑无变化不重写）。
    """
    occurrences = {}   # name -> [(group, path, line)]
    for g in union:
        for name, path, line in _project_rows(inc / ("group-%s.xml" % g)):
            occurrences.setdefault(name, []).append((g, path, line))
    owners = {}        # name -> owner group（字母序最小）
    groups_of = {}     # name -> set(groups 并集)
    for name, occs in occurrences.items():
        paths = {p for (_, p, _) in occs}
        if len(paths) > 1:
            raise ValueError(
                "数据错误：project %s 在清单分片中存在不同 path（%s）——"
                "请修 Excel/快照后再还原（同仓多检出路径必须先合行）"
                % (name, " vs ".join(sorted(paths))))
        owners[name] = sorted({g for (g, _, _) in occs})[0]
        groups_of[name] = set()
        for (_, _, line) in occs:
            groups_of[name] |= {x.strip() for x in _attr(line, "groups").split(",") if x.strip()}
        for (g, _, _) in occs:
            groups_of[name].add(g)

    rewritten, merged = [], []
    for g in union:
        f = inc / ("group-%s.xml" % g)
        rows = _project_rows(f)
        if not rows:
            continue
        new_lines, changed = [], False
        for (name, _path, line) in rows:
            if owners.get(name) != g:
                changed = True          # 非本组拥有 → 剔除
                continue
            want_groups = ",".join(sorted(groups_of.get(name) or set()))
            if _attr(line, "groups") != want_groups and want_groups:
                line = re.sub(r'\bgroups="[^"]*"', 'groups="%s"' % want_groups, line)
                changed = True
            new_lines.append(line)
        if changed:
            # 保持非 project 行（XML 声明/manifest 标签）在原位置：按原顺序重拼
            out, it = [], iter(new_lines)
            for ln in f.read_text(encoding="utf-8").splitlines():
                if ln.strip().startswith("<project"):
                    try:
                        out.append(next(it))
                    except StopIteration:
                        pass
                else:
                    out.append(ln)
            _atomic_write(f, "\n".join(out) + "\n")
            rewritten.append("include/group-%s.xml" % g)
    merged = sorted(n for n, o in occurrences.items() if len(o) > 1)
    return {"rewritten": rewritten, "merged": merged}


def _check_cross_group_dup(inc: Path, union: list) -> list:
    """B16/MS-3：并集组分片间的 project name 重复检测（去重后的最终校验）。

    B17/P0-5 后本函数只应返回空——非空说明 _dedup_union 未生效（内部缺陷），
    照旧 raise 让问题停在清单生成期。
    """
    seen = {}
    dups = []
    for g in union:
        for name in sorted(_project_names(inc / ("group-%s.xml" % g))):
            if name in seen:
                dups.append("%s -> %s+%s" % (name, seen[name], g))
            seen[name] = g
    return dups


def _check_remotes(inc: Path, union: list) -> list:
    """N5/用户裁定：分片 project 的 remote= 必须是四原名之一（private/esp 等非法
    remote 是旧版清单残留的实锤问题），生成期直接拦截。返回违规列表。"""
    bad = []
    for g in union:
        f = inc / ("group-%s.xml" % g)
        if not f.is_file():
            continue
        for m in re.finditer(r'<project\b[^>]*\bremote="([^"]+)"', f.read_text(encoding="utf-8")):
            if m.group(1) not in REMOTE_NAMES:
                bad.append("group-%s.xml remote=%s" % (g, m.group(1)))
    return bad


def ensure_manifest_repo(landing_root: str, groups: list,
                         kit_dir: str = "", snapshot: dict = None) -> dict:
    """生成/追加 <landing>/manifest/ 本地清单仓（幂等并集）。

    返回：{"manifest_dir", "groups", "added", "reused", "created_files", "git_init",
          "committed", "commit", "branch"}
    - added：本次新 include 的组；reused：已在 default.xml 里、未重建的组。
    - created_files：本次新建/重写的相对文件名列表（分片已存在时不入列）。
    - git_init：是否本次执行了 git init（已存在 .git 则为 False）。
    - committed：本次是否产生新 commit；commit：HEAD sha；branch：当前分支名（不写死 master/main）。
    B13/P0-1：每次调用都保证 HEAD 有 commit（repo init 需要 ls-remote HEAD 非空）。
    """
    root = Path(str(landing_root)).expanduser().resolve()
    mdir = root / "manifest"
    inc = mdir / "include"
    rem = mdir / "remotes"
    mdir.mkdir(parents=True, exist_ok=True)
    inc.mkdir(parents=True, exist_ok=True)
    rem.mkdir(parents=True, exist_ok=True)
    # F-91（TSK-20261211 用户裁定）：manifests 清单仓以 kit 内 bundle（dock）为权威源——
    # 不再从快照生成；解开后就地放置，组/数据源以 bundle 为准。
    # bundle 不存在（旧 kit / 部分 BDD 夹具）时回退原快照生成路径，保证兼容。
    if kit_dir:
        bundle = Path(kit_dir) / "manifests.bundle"
        if bundle.is_file() and not (mdir / ".git").exists():
            # F-91b：mdir 可能已存在非空（上一轮还原残留清单文件，git clone 拒绝非空目录）——
            # 先克隆到临时目录，再把 .git 与工作树内容并入 mdir（dock 内容为权威，覆盖旧文件）。
            import tempfile as _tf
            _tmpd = Path(_tf.mkdtemp(prefix="manifests-dock-"))
            r = subprocess.run(["git", "clone", "-q", str(bundle.resolve()), str(_tmpd / "m")],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if r.returncode != 0:
                shutil.rmtree(_tmpd, ignore_errors=True)
                raise ManifestCommitError(
                    "manifests.bundle clone 失败: %s" % ((r.stderr or r.stdout).strip()[:300]))
            try:
                shutil.move(str(_tmpd / "m" / ".git"), str(mdir / ".git"))
                shutil.copytree(str(_tmpd / "m"), str(mdir), dirs_exist_ok=True)
            finally:
                shutil.rmtree(_tmpd, ignore_errors=True)
            # F-94（用户实测 checkout.sh「fatal: unable to resolve HEAD」）：bundle 以
            # `git bundle create f HEAD` 打包时只含 HEAD 伪引用（ls-remote 仅 HEAD、无
            # refs/heads/*），clone 后必为 detached HEAD → repo init -b <branch> 无分支
            # 可解析 → UpdateManifestError。dock 并入后必须落实命名分支。
            _br = subprocess.run(["git", "-C", str(mdir), "rev-parse", "--abbrev-ref", "HEAD"],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if (_br.stdout or "").strip() in ("", "HEAD"):
                _cb = subprocess.run(["git", "-C", str(mdir), "checkout", "-q", "-b", "main"],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                if _cb.returncode != 0:
                    raise ManifestCommitError(
                        "dock clone 为 detached HEAD 且落分支失败: %s" % ((_cb.stderr or "").strip()[:300]))

    default_xml = mdir / "default.xml"
    existing = read_existing_groups(default_xml)
    incoming = sorted(set(g for g in (groups or []) if str(g).strip()))
    union = sorted(set(existing) | set(incoming))    # 并集：追加不重建
    added = sorted(set(union) - set(existing))
    reused = sorted(set(union) & set(existing))

    fetch = _fetch_base(landing_root)
    fmap = _fetch_map(offline=False)          # N5：默认 https 源；本地加速走 --reference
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
                    _atomic_write(dest, cand.read_text(encoding="utf-8"))
                    copied = True
                    break
            if not copied:
                _atomic_write(dest, _render_group_from_snapshot(g, snap))
            created_files.append("include/group-%s.xml" % g)

    # F-81i：分片 revision 用池真实 head 覆写（mirror-manifest.txt 权威）——
    # Excel 未配 branch 的仓（robot 三仓实锤）revision=refs/heads/main 与 bare
    # 实际分支不符，repo 检出失败「工作区缺 git 仓」。
    mm = root / "mirror-manifest.txt"
    heads: dict = {}
    if mm.is_file():
        for line in mm.read_text(encoding="utf-8").splitlines():
            parts = line.split("\t")
            if len(parts) == 3 and parts[0] and parts[2] not in ("", "-"):
                heads[parts[0]] = parts[2]
    if heads:
        for inc_g in sorted(inc.glob("group-*.xml")):
            _patch_revisions(inc_g, heads)
        # pool-manifest.xml/default-local.xml 由 pool_mirror 在落位后写出，
        # ensure（编排时序在其前）可能尚不存在——只 patch 已存在的，缺省跳过。
        for extra in ("pool-manifest.xml", "default-local.xml"):
            _p = mdir / extra
            if _p.is_file():
                _patch_revisions(_p, heads)

    # remotes-local.xml：四个原名 remote，fetch=本地镜像目录顶层（file://<landing>/）。
    # F-81g：每次调用都重写（原"已存在则不重写"是 M22 时代在线 fetch 版的残留——
    # 旧文件 fetch=https://github.com/... 会让池内仓在 sync 时走在线网络，
    # runner 网络抖动即 Failing repos (network) 实锤；file:// 池内秒出、池外自然失败容错）。
    remotes_xml = rem / "remotes-local.xml"
    _atomic_write(remotes_xml, _render_remotes_xml(fetch))
    created_files.append("remotes/remotes-local.xml")

    # default.xml：按并集重写 include 行（排序保证幂等；分片不动）。
    # B13/P0-2：内容无变化时不重写（保留 mtime），避免无谓的 commit 漂移。
    # B17/P0-5：先跨分片去重合并（首组拥有+groups 并集+双 path 判错），再做
    # 重复检测兜底（去重后应恒空；非空=内部缺陷照旧 raise）。
    dedup = _dedup_union(inc, union)
    if dedup["rewritten"]:
        for rel in dedup["rewritten"]:
            if rel not in created_files:
                created_files.append(rel)
    dups = _check_cross_group_dup(inc, union)
    if dups:
        raise RuntimeError("多组并集存在重复 project（去重未生效，内部缺陷）：\n  "
                           + "\n  ".join(dups[:10]))
    bad_remotes = _check_remotes(inc, union)
    if bad_remotes:
        raise RuntimeError("分片存在未定义 remote（只允许 %s）：\n  " % "/".join(REMOTE_NAMES)
                           + "\n  ".join(bad_remotes[:10]))
    new_default = _render_default_xml(union, fetch, fmap)
    if not default_xml.exists() or default_xml.read_text(encoding="utf-8") != new_default:
        _atomic_write(default_xml, new_default)
        if "default.xml" not in created_files:
            created_files.append("default.xml")

    # B13/P0-1：清单仓三步原子动作——git init → git add -A → git commit。
    # 幂等：git status --porcelain 为空则跳过 commit（无变化不产生新提交）。
    git_init = False
    if not (mdir / ".git").exists():
        r = subprocess.run(["git", "init", "-q", str(mdir)], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True)
        if r.returncode != 0:
            raise ManifestCommitError("git init 失败: %s" % (r.stderr or r.stdout).strip()[:300])
        git_init = True

    # 清单仓 .gitignore（B13/P1-5）：忽略 Windows 侧编辑脏文件，避免 commit 内容漂移。
    gi = mdir / ".gitignore"
    if not gi.exists():
        _atomic_write(gi, "*.swp\n.DS_Store\n*.tmp\n")

    committed = False
    status = _git(mdir, ["status", "--porcelain"]).stdout.strip()
    if status:
        _git(mdir, ["add", "-A"])
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        msg = "pool manifest: %s %s" % (",".join(union) or "-", ts)
        _git(mdir, ["commit", "-qm", msg])
        committed = True
    # 无论是否新提交，都确保 HEAD 已有 commit（首次运行必然 committed=True）。
    head = _git(mdir, ["rev-parse", "--verify", "HEAD"], check=False)
    if head.returncode != 0:
        raise ManifestCommitError("清单仓 HEAD 无 commit（git log 为空，repo init 将失败）")
    commit_sha = head.stdout.strip()
    branch = _git(mdir, ["rev-parse", "--abbrev-ref", "HEAD"], check=False).stdout.strip() or "master"

    # B13/P0-1-④：提交后自检 ls-remote -q --symref --exit-code <mdir> HEAD 必须 rc=0。
    ls = subprocess.run(["git", "ls-remote", "-q", "--symref", "--exit-code", str(mdir), "HEAD"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if ls.returncode != 0:
        raise ManifestCommitError("清单仓提交后 ls-remote HEAD 自检失败（rc=%d）：%s"
                                  % (ls.returncode, (ls.stderr or ls.stdout).strip()[:300]))

    return {"manifest_dir": str(mdir), "groups": union, "added": added,
            "reused": reused, "created_files": created_files, "git_init": git_init,
            "committed": committed, "commit": commit_sha, "branch": branch}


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
        # B13/P0-1 BDD：清单仓至少 1 commit + ls-remote rc=0（无全局身份时 -c 注入生效）
        assert r1["committed"] is True and r1["commit"], "首次生成应产生 commit"
        assert r1["branch"], "应回读真实分支名"
        def _ncommit():
            return len(subprocess.run(["git", "-C", str(d), "log", "--format=%h"],
                                      stdout=subprocess.PIPE, text=True).stdout.split())
        n1 = _ncommit()
        assert n1 == 1, "首次应恰好 1 commit，实际 %d" % n1
        ls = subprocess.run(["git", "ls-remote", "-q", "--symref", "--exit-code", str(d), "HEAD"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert ls.returncode == 0, "ls-remote HEAD 应 rc=0：%s" % ls.stderr
        g2 = d / "include" / "group-g2.xml"
        mt = g2.stat().st_mtime_ns
        r2 = ensure_manifest_repo(td, ["g1", "g3"], snapshot=snap)  # 追加 g3
        assert r2["groups"] == ["g1", "g2", "g3"], r2
        assert r2["added"] == ["g3"] and "g2" in r2["reused"], r2
        assert g2.stat().st_mtime_ns == mt, "已有分片被重写（mtime 变化）"
        assert r2["git_init"] is False, "重复运行不应再 git init"
        assert r2["committed"] is True and _ncommit() == n1 + 1, "追加新组 commit 数应 +1"
        inc_count = (d / "default.xml").read_text(encoding="utf-8").count("<include ")
        assert inc_count == 3, inc_count
        # BDD：无变化重复运行 → 不产生新 commit（幂等）
        r3 = ensure_manifest_repo(td, ["g1", "g3"], snapshot=snap)
        assert r3["committed"] is False, "无变化重复运行不应新增 commit"
        assert _ncommit() == n1 + 1, "幂等重复运行 commit 数不应变化"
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
    try:
        result = ensure_manifest_repo(a.landing_root, groups, a.kit_dir, snap)
    except ManifestCommitError as e:
        print("清单仓提交失败：%s" % e, file=sys.stderr)
        return 8  # B13/P0-1：清单仓 commit/ls-remote 自检失败的独立错误码
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
