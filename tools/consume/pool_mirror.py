#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pool_mirror.py — 按 image 路由把 git-mirror tar 落位为本地 bare 仓库并生成本地清单（B7-4）。

来源两模式（互斥，二选一）：
  A) 在线落位：--image/--meta [--fresh] [--key ... --decoder ...]
     逐仓先看 <mirror-root> 已落位裸仓 HEAD + PoolState 命中 → SKIP_MIRROR（不再下载）；
     不一致或 --fresh → 重新拉取原子重建。
  B) 离线复用：--from-restore <restore_out>
     把 pool_restore 产物顶层 <origin>.git 直接 move 进 mirror-root——
     零二次下载、零双份拷贝（D2）；缺仓 → MIRROR_SKIP 提示，不回源。

B7-5：--repo/--repos 子集已彻底删除（选择单位上移到 orchestrator plan）；
      --flat 已删除（真身固定落 <root>/<owner>/<repo>.git，PLN-20261210-001 顶层布局）。

用法：
  python3 tools/pool_mirror.py --image ghcr.io/zeek-zhao/manifests:<组> \
    --meta ghcr.io/zeek-zhao/manifests:<组>-meta \
    [--key ~/jwe.key --decoder ./ctd-decoder] --mirror-root ~/mirror [--fresh]

  python3 tools/pool_mirror.py --from-restore restore/<组> --mirror-root ~/mirror

产物：<mirror-root>/<owner>/<仓>.git（origin 唯一键，repo --mirror 原生布局）
      + mirror-manifest.txt + pool-manifest.xml / default-local.xml（四原名 remote、绝对 fetch）
      （repo init -m default-local.xml 后 repo sync --local-only 即全离线）。
"""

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
import hashlib
import json
import os
import re
import shutil
import sys

import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pool_manifest import render_manifest, render_project
from pool_restore import fetch_repo_tar, _proj_rel, _git_head
from pool_registry import validate_pools_manifest
from pool_registry import PoolError, DiskError  # B20/R07 领域异常  # P2-8 领域异常基类

from pool_config import GHCR_BASE, OWNER, REPO_SYNC_J, MIRROR_JOBS, DECODER as DEFAULT_DECODER  # 下载/解密/对账唯一实现


# ---------------------------------------------------------------- B3：消费层架构（D10/D11/B3.2/B3.3）
PROJECT_OBJECTS = ""  # PLN-20261210-001：mirror 真身落 <root>/<owner>/<repo>.git（v1 的 .repo/project-objects 深路径已废弃）


def project_objects_path(root, origin):
    """PLN-20261210-001：mirror 真身落 <root>/<owner>/<repo>.git（repo --mirror 原生布局）。

    origin=owner/repo.git（全链主键，B0）；禁止外层 <组>/<owner>/... 与 flat 平铺。
    """
    origin = str(origin or "").strip().strip("/")
    if not origin.endswith(".git"):
        raise ValueError("origin 必须是 owner/repo.git：%s" % origin)
    return str(Path(root) / PROJECT_OBJECTS / origin)


def route_by_image(image_to_repos):
    """B3.2：按仓的 image 路由——输入 {image: [origin,...]}，输出 {origin: image}。

    同 origin 出现在两个镜像 → 报错（private 优先规则 B0 已保证，出现即数据错误）。
    """
    route = {}
    conflicts = []
    for image, origins in (image_to_repos or {}).items():
        for origin in origins or []:
            if origin in route and route[origin] != image:
                conflicts.append((origin, route[origin], image))
            else:
                route[origin] = image
    if conflicts:
        raise ValueError("同 origin 出现在多个镜像（数据错误）：%s" % conflicts)
    return route


def merge_pools_manifests(manifests):
    """B3.2：合并多份 pools-manifest.json 的 repos；同 origin 重复即报错。"""
    merged, seen = [], {}
    for man in manifests or []:
        for r in (man.get("repos") or []):
            origin = str(r.get("origin") or r.get("name") or "")
            if origin in seen:
                raise ValueError("合并冲突：origin %s 出现在多份清单" % origin)
            seen[origin] = True
            merged.append(r)
    return merged


class PoolState:
    """B3.3/.pool-state.json：image→digest→{已落位 origin 集合, 落位时间}。

    纯逻辑，不直接读写磁盘（便于 BDD/单测）；调用方负责 load/save JSON。
    """

    def __init__(self, state=None):
        self._data = dict(state or {})

    def is_landed(self, image, digest, origin):
        entry = self._data.get(image, {}).get(digest, {})
        return origin in set(entry.get("origins", []))

    def mark_landed(self, image, digest, origin, when):
        self._data.setdefault(image, {}).setdefault(digest, {"origins": [], "landed_at": when})
        e = self._data[image][digest]
        if origin not in e["origins"]:
            e["origins"].append(origin)
        e["landed_at"] = when

    def to_dict(self):
        return self._data


# B7-4/D11：本地清单保留分片里的四个 remote 原名（不再造 remote="pool"），
# 四个 remote 的 fetch 全部指向同一绝对路径 file://<mirror-root>/。
LOCAL_REMOTE_NAMES = ("github_https", "gitee_https", "gitlab_https", "yoctoproject_https")


def render_local_manifest(origins, fetch_base="file://<mirror-root>",
                          remotes=None, sync_j=None, with_default=True):
    """B3.7/B7-4/D11：生成本地 remote manifest（② 更新路径用）。

    - fetch_base：file://<abs mirror-root>（绝对路径占位或真实路径，由调用方注入）。
      默认 `file://<mirror-root>` 占位，兼容离线 BDD 夹具；真实落位由调用方注入绝对路径。
    - remotes：要声明的 remote 名集合；缺省用 LOCAL_REMOTE_NAMES 四个原名，
      全部 fetch 同一绝对路径。`remote="pool"` 已废弃（B7-4）。
    - with_default：是否写 <default>；分片里 group-*.xml 的 project 自带 remote，故本地
      清单只需 remote 声明 + project（保留原名由调用方在 project 上标注）。
    """
    fetch = fetch_base if fetch_base.endswith("/") else fetch_base + "/"
    names = list(remotes) if remotes else list(LOCAL_REMOTE_NAMES)
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<!-- 本地清单（B7-4/D11）：四个 remote fetch 同一绝对路径，project 保留原名 -->',
             '<manifest>']
    for name in names:
        lines.append('    <remote name="%s" fetch="%s" />' % (name, fetch))
    if with_default and names:
        lines.append('    <default remote="%s" sync-j="%d" />' % (names[0], sync_j or REPO_SYNC_J))
    for origin in sorted(set(origins or [])):
        o = str(origin).strip().strip("/")
        lines.append('    <project name="%s" />' % o)
    lines.append('</manifest>')
    return "\n".join(lines) + "\n"


def _get_pools_man(image):
    """B9-2/P0-4：拉取清单——从新到旧扫描所有层找 pools-manifest.json。

    线上镜像在清单层之后又 COPY 了 locked.xml 成为新尾层，不能再假设
    layers[-1]=清单层（会 IndexError/读不到）。复用 pool_restore._layers_backward
    这一唯一正确实现，首个含 pools-manifest.json 的层即清单层（B9-6 尾层夹具回归）。
    """
    from pool_restore import _pull_token, http_json, http_blob, _layers_backward
    _host = GHCR_BASE.split("://", 1)[1]
    full = image if "://" in image or image.count("/") >= 2 else _host + "/" + OWNER + "/" + image
    repo_path = full.rsplit(":", 1)[0].replace("https://", "").split("/", 1)[1]
    ref = full.rsplit(":", 1)[1]
    tok, mode = _pull_token(repo_path)   # F-75：PAT 优先（私有桶匿名 token 无拉取权）
    print("token: %s" % mode)
    man = http_json(GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, ref), tok)
    work = Path(tempfile.mkdtemp(prefix="pool-mirror-man-"))
    blob = work / "layer.tar"
    try:
        for layer in _layers_backward(man):
            http_blob(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, layer["digest"]), tok, blob)
            with tarfile.open(blob) as tf:
                members = [m for m in tf.getmembers() if m.name.endswith("pools-manifest.json")]
                if members:
                    return repo_path, json.load(tf.extractfile(members[0]))
        raise RuntimeError("镜像各层均无 pools-manifest.json（已从后往前扫描全部层）")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _verify_ustar(path):
    """F-81d：tar 最小校验（>=1KB 且 offset257=ustar），给解包失败一个清晰报错锚点。"""
    from pool_restore import _verify_tar as _vt  # 单一实现复用
    _vt(path, "待解包 mirror tar")


def _materialize(dec_tar, dest, head):
    """解压 mirror tar 到 dest（bare 仓库目录），临时目录+原子 rename；已存在则重建（幂等）。"""
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="pool-mirror-", dir=str(dest.parent)))
    try:
        # F-81d：失败重下后 dec_tar 体积相同但内容损坏（tar 头部截断/错位）时，
        # extractall 中途 IsADirectoryError——旧 tar 残留会被误判成 bare 结构，抛出无上下文。
        # 先做最小校验（ustar 魔数）给 fail-fast 一个清晰锚点。
        _verify_ustar(dec_tar)
        with tarfile.open(dec_tar) as tf:
            tf.extractall(tmp, filter="data")
        # tar 顶层是 bare 内容（./HEAD ./objects ...）；处理一层包装目录的容错
        if (tmp / "HEAD").exists():
            src = tmp
        else:
            inner = [d for d in tmp.iterdir() if d.is_dir() and (d / "HEAD").exists()]
            if len(inner) != 1:
                raise RuntimeError("tar 内未找到 bare 仓库结构（HEAD 缺失）")
            src = inner[0]
        src.rename(dest)  # 同盘 rename = 原子
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # rev-parse 校验（消费侧用 repo 必有 git；无 git 时跳过并提示）
    if shutil.which("git"):
        got = _git_head(dest)
        if got and head and got != head:
            raise RuntimeError("%s HEAD 校验失败 %s != %s"
                               % (dest, got[:12], head[:12]))
    else:
        print("  （未检测到 git，跳过 HEAD 校验）")
    return dest


def _write_xml(rows, fetch_base, xml_out, group):
    """B7-4/D11：生成 repo 可用的本地 manifest XML。

    - 渲染走共享层 pool_manifest（与构建侧单一实现）。
    - remote：四个原名（github_https/gitee_https/gitlab_https/yoctoproject_https），
      fetch 全部指向同一绝对路径 file://<mirror-root>/（B7-4：不再造 remote="pool"）。
    - project 保留语义字段：path=sem_path、remote=平台原名、groups、dest_branch、revision、linkfiles。
    - default.xml（public remotes）与本地清单唯一差异即 remote 映射（D12）。
    """
    fetch = fetch_base if fetch_base.endswith("/") else fetch_base + "/"
    projects = []
    for r in rows:
        ent = r.get("entry") or {}
        _br = ent.get("branch")
        _rel = ent.get("origin") or r.get("origin") or (r["name"] + ".git")
        plat = str(ent.get("platform") or r.get("platform") or "github").strip()
        remote_name = "%s_https" % plat if plat in ("github", "gitee", "gitlab", "yoctoproject") else "github_https"
        projects.append({
            "name": _rel,
            "path": ent.get("sem_path") or r["name"],  # 旧池无 sem_path 回退纯名（不用 tar 内部 path）
            "remote": remote_name,
            "groups": ent.get("groups") or [group],
            "dest_branch": _br or None,
            "revision": ("refs/heads/%s" % _br) if _br else (r.get("head") or "HEAD"),
            "linkfiles": ent.get("linkfiles") or [],
        })
    comments = ["<!-- 由 pool_mirror.py 自动生成（%s；来源 %s）；四个 remote fetch 同一绝对路径 -->"
                % (datetime.now().strftime("%Y-%m-%d %H:%M"), group)]
    prelude = ['    <remote name="%s" fetch="%s" />' % (n, fetch) for n in LOCAL_REMOTE_NAMES]
    prelude.append('    <default sync-j="%d" />' % REPO_SYNC_J)
    Path(xml_out).write_text(
        render_manifest(projects, prelude_lines=prelude, comments=comments),
        encoding="utf-8")


# ---------------------------------------------------------------- F-90：default-local.xml include 化 + 只增不减（TSK-20261211 用户裁定）
#
# default-local.xml 不再整文件重写（多桶/多次还原互相覆盖，实锤：linux 桶跑完 zeek 桶再跑，
# 前者的 project 从清单里消失）。新语义：
#   - 每桶一个分片 <landing>/manifest/include/group-local-<桶>.xml（与 repo include 片段同构，
#     全 <manifest> 文档）；同名 project 已存在则一个字节不动，缺失才追加（只增不减）；
#   - default-local.xml = 四 remote prelude + 全部分片 <include> 并集（排序幂等）；
#   - pool-manifest.xml 维持旧行为（单次运行快照视图，兼容旧消费方）。
_PROJ_NAME_RE = re.compile(r'<project\b[^>]*\bname="([^"]+)"')
_LOCAL_INC_RE = re.compile(r'<include\s+name="(include/group-local-[^"]+\.xml)"')


def _local_inc_name(group: str) -> str:
    return "include/group-local-%s.xml" % group


def _upsert_local_fragment(root: Path, group: str, projects: list) -> bool:
    """写/并集更新 group-local-<group>.xml 分片；返回是否产生内容变化。

    只增不减：已存在 project（按 name）原样保留，仅追加新增 project；
    同组重跑（revision 变了也不覆盖既有行——历史行即当时还原凭证）。
    """
    frag = root / "manifest" / "include" / ("group-local-%s.xml" % group)
    frag.parent.mkdir(parents=True, exist_ok=True)
    old_names: set = set()
    old_lines: list = []
    if frag.exists():
        text = frag.read_text(encoding="utf-8")
        old_lines = [ln for ln in text.splitlines() if ln.strip().startswith("<project")]
        old_names = set(_PROJ_NAME_RE.findall(text))
    new_lines = []
    added = 0
    for p in projects:
        name = p.get("name") or ""
        if name in old_names:
            continue
        new_lines.extend(render_project(p))
        old_names.add(name)
        added += 1
    if not old_lines and not added:
        return False
    if added or not frag.exists():
        all_lines = old_lines + new_lines
        head = '<?xml version="1.0" encoding="UTF-8"?>\n<manifest>'
        frag.write_text(head + "\n" + "\n".join(all_lines) + "\n</manifest>\n", encoding="utf-8")
        return True
    return False


def _render_local_default(include_names: list, fetch_base: str) -> str:
    """default-local.xml：四 remote prelude + 全部分片 include（排序幂等）。"""
    fetch = fetch_base if fetch_base.endswith("/") else fetch_base + "/"
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<manifest>",
             "<!-- 由 pool_mirror.py 生成（F-90 只增不减语义）；remote 四原名 fetch 同一绝对路径 -->"]
    lines += ['    <remote name="%s" fetch="%s" />' % (n, fetch) for n in LOCAL_REMOTE_NAMES]
    lines.append('    <default sync-j="%d" />' % REPO_SYNC_J)
    for inc in sorted(set(include_names)):
        lines.append('    <include name="%s" />' % inc)
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"


def _write_local_union(root: Path, rows_by_group: dict, fetch_base: str, xml_out: str) -> dict:
    """按桶并集写出分片 + default-local.xml；返回 {"groups", "changed"}。"""
    include_names = []
    frag_dir = root / "manifest" / "include"
    if frag_dir.is_dir():
        include_names = [p.name for p in frag_dir.glob("group-local-*.xml")]
        include_names = [_local_inc_name(n[len("group-local-"):-len(".xml")]) for n in include_names]
    for g in sorted(rows_by_group):
        _upsert_local_fragment(root, g, rows_by_group[g]["projects"])
        include_names.append(_local_inc_name(g))
    Path(xml_out).write_text(_render_local_default(include_names, fetch_base), encoding="utf-8")
    return {"groups": sorted(rows_by_group), "changed": True}


def _disk_free_kb(path):
    """B17/P1-3：df -Pk 读取路径所在文件系统可用 KB；读取失败返回 None（预检降级跳过）。"""
    import subprocess
    try:
        out = subprocess.run(["df", "-Pk", str(path)], capture_output=True,
                             text=True, timeout=10).stdout
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 4:
                return int(parts[3])
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def disk_precheck(path, min_free_mb, what):
    """B17/P1-3 + B20/R07：落位磁盘水位预检。不足抛 DiskError（→ rc=9）。
    min_free_mb<=0 关闭；df 不可用时静默放行（预检是尽力而为，不阻塞离线环境）。"""
    if min_free_mb <= 0:
        return
    free_kb = _disk_free_kb(path)
    if free_kb is None:
        return
    need_kb = min_free_mb << 10
    if free_kb < need_kb:
        raise DiskError(
            "MIRROR_ENOSPC_PRE %s：磁盘可用 %.1fGB，低于水位 %.1fGB（落位解压峰值约为"
            " 池体积 2 倍）。处置：换 --mirror-root 到大盘，或清理空间后重跑"
            "（已落位仓 PoolState 命中自动续做）。退出码 rc=9。" %
            (what, free_kb / (1 << 20), min_free_mb / 1024.0))


def bucket_name_of(ref):
    """桶名归一（R09 回执键）：ghcr.io/o/manifests:tools → tools（桶名在 tag 位）。

    与 orchestrator plan 的 image 键同构；空/异常输入回退 "pool"。"""
    ref = str(ref or "").strip()
    if not ref:
        return "pool"
    seg = ref.rsplit("/", 1)[-1]
    # 池镜像引用形如 ghcr.io/<owner>/manifests:<桶>——桶名在 tag 位，不是仓名
    name = seg.split(":", 1)[1] if ":" in seg else seg
    name = name.split("@", 1)[0].strip()
    if name.startswith("manifests-"):
        name = name[len("manifests-"):]
    return name or "pool"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--image", default=None,
                   help="镜像引用（ghcr.io/owner/manifests:<image>[-<date>]；与 --from-restore 二选一）")
    p.add_argument("--meta", default=None,
                   help="meta 镜像（同 tag + -meta；B12/P0-2：仅加密桶落位需要，纯明文桶省略）")
    p.add_argument("--from-restore", default=None, metavar="DIR",
                   help="复用 pool_restore 产物目录（含 pools-manifest.json + 顶层 <owner>/<repo>.git）——离线零下载落位")
    p.add_argument("--images", default=None,
                   help="多镜像逗号分隔（B7-4/D6）：按仓 image 路由的镜像集合，逐镜像落位到同一 mirror 根")
    p.add_argument("--key", default=None, help="JWE 私钥路径（还原加密层时必填）")
    p.add_argument("--decoder", default=DEFAULT_DECODER, help="ctd-decoder 路径（config.yaml）")
    p.add_argument("--mirror-root", required=True, help="本地 mirror 池根目录")
    p.add_argument("--fetch-base", default=None,
                   help="本地清单 remote fetch 绝对路径（缺省 file://<mirror-root>）")
    p.add_argument("--xml-out", default=None, help="本地清单输出路径（缺省 <root>/default-local.xml）")
    p.add_argument("--fresh", action="store_true", help="强制重建（忽略 PoolState/HEAD 命中）")
    p.add_argument("--jobs", type=int, default=MIRROR_JOBS,
                   help="并行落位线程数（默认 %d，config.yaml）" % MIRROR_JOBS)
    p.add_argument("--min-free-mb", type=int, default=2048,
                   help="B17/P1-3：落位盘最低可用水位 MB（默认 2048；0=关闭预检；不足 rc=9）")
    # B7-5：--repos / --flat 已删除（子集按下游 orchestrator 计划传入；落位固定顶层布局）。
    args = p.parse_args(argv)

    if not args.image and not args.from_restore:
        raise SystemExit("error: 需要 --image（在线）或 --from-restore（离线）或 --images（多镜像在线）")
    # B12/P0-2：--meta 不再硬性必填。纯明文桶（has_encrypted=false）构建侧不产 -meta，
    # 落位走明文层直拉，无需 meta；仅加密仓在被解时才由 fetch_repo_tar 抛 EncryptedKeyRequired。
    # 若确实碰到加密层而没给 meta，fetch_repo_tar 会以领域异常明确报错，不在此处一刀切。

    root = Path(args.mirror_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    # B17/P1-3：启动磁盘预检（默认 2GB 水位，--min-free-mb 覆盖）——不足提前阻断，
    # 不下载完才发现盘满；ENOSPC 单仓级识别已有（B13/P1-2）。
    # D10/B7-4：fetch 用绝对路径指向 mirror 真身；默认由 root 派生。
    fetch_base = args.fetch_base or ("file://%s" % Path(root).resolve())
    xml_out = args.xml_out or str(root / "default-local.xml")

    # ---- 清单来源：在线单镜像 / 在线多镜像 / 离线还原产物 ----
    pools_man_list = []
    if args.from_restore:
        man_file = Path(args.from_restore) / "pools-manifest.json"
        if not man_file.is_file():
            raise PoolError("还原产物目录缺 pools-manifest.json：%s（请先 pool_restore 还原）" % man_file)
        pools_man_list.append(json.loads(man_file.read_text(encoding="utf-8")))
    else:
        images = [x.strip() for x in (args.images or args.image).split(",") if x.strip()]
        for im in images:
            _repo, man = _get_pools_man(im)
            pools_man_list.append(man)

    # 先逐份校验 schema/format（重名等错误优先于跨镜像合并冲突，B7-6）。
    for man in pools_man_list:
        fmt = man.get("format")
        if fmt != "git-mirror":
            raise RuntimeError("池产物格式为 %r（旧版 HEAD 快照），需 format=git-mirror" % fmt)
        _errs = validate_pools_manifest(man)
        if _errs:
            raise PoolError("pools-manifest 校验失败：%s" % "; ".join(_errs))
    # B3.2/B7-4：多份 pools-manifest 合并，同 origin 出现两个镜像 → 报错（D3 数据错误）。
    merged_repos = merge_pools_manifests(pools_man_list)
    if not merged_repos:
        raise PoolError("镜像清单为空（无仓库可落位）")

    # B7-4：按仓 image 路由（同 origin 多镜像已在 merge 中拦截）；此处按 _proj_rel 去重落位。
    # _proj_rel = origin(owner/repo.git) 优先，否则纯名+.git，兼容历史纯名清单。
    by_origin = {}
    for e in merged_repos:
        origin = _proj_rel(e)
        if not origin or origin == "repo.git":
            continue
        if origin in by_origin:
            # 同 origin 多 path：打包按 origin 去重一份（B7-6），清单两行由上游保留。
            print("WARN 同 origin %s 多行，mirror 落位去重取首行" % origin, file=sys.stderr)
            continue
        by_origin[origin] = e

    # B3.3/B7-4：PoolState 缓存（image→digest→origins），命中即跳过；落位目录 umask 0700。
    state_path = root / ".pool-state.json"
    old_umask = os.umask(0o077)
    try:
        state = PoolState(json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else None)
    finally:
        os.umask(old_umask)
    # B20/R01：不做体积估算（Excel 三体积列已删）——落位前只校验最低可用空间闸门；
    # 真实空间不足由落位过程实测触发 DiskError → rc=9（含续做指引）。
    _min_free = int(getattr(args, "min_free_mb", 2048) or 0)
    disk_precheck(root, _min_free, "落位前最低可用空间")

    work = tempfile.mkdtemp(prefix="pool-mirror-work-")
    done, reused, failed = [], [], []

    def _origin_key(entry):
        return str(entry.get("origin") or entry.get("name") or "").strip()

    def _place_one(origin, entry):
        """单仓落位到 <root>/<owner>/<repo>.git。

        B10-1/P0：每个仓一个独立工作子目录 <work>/<sha1(origin)[:12]>/，
        fetch_repo_tar 写死的 tail.tar/meta.tar/enc-layer.bin/plain-layer.bin/
        dec-layer.tar/extracted/ 全在各自子目录内，互不干扰；用完只清自己的子目录。
        """
        dest = Path(project_objects_path(root, origin))
        head = entry.get("head", "")
        digest = entry.get("digest") or head or "unknown"
        # 镜像归属：优先 entry.image，否则按 origin 路由表
        image = str(entry.get("image") or route.get(origin) or "other")
        if not args.fresh and state.is_landed(image, digest, origin) and dest.exists() \
                and (not head or _git_head(dest) == head):
            return "reused", {"origin": origin, "head": head}, (
                "SKIP_MIRROR %s（PoolState 命中/B7-4）" % origin)
        if args.from_restore:
            src = Path(args.from_restore) / _proj_rel(entry)
            if not src.is_dir():
                return "failed", None, "MIRROR_SKIP %s：还原产物缺 %s" % (origin, _proj_rel(entry))
            if dest.exists():
                shutil.rmtree(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
            # PLN-20261210-001：--reference 兼容链接（repo 解析 reference/<name>.git，双 .git）
            try:
                ref_link = Path(args.mirror_root) / (_proj_rel(entry) + ".git")
                if not ref_link.exists():
                    ref_link.symlink_to(dest.name, target_is_directory=True)
            except OSError as _e:
                print("WARN: --reference 兼容链接创建失败 %s: %s" % (_proj_rel(entry) + ".git", _e))
            if head and _git_head(dest) != head:
                raise RuntimeError("%s HEAD 校验失败（移动后）" % dest)
            return "done", {"origin": origin, "dest": str(dest), "head": head}, (
                "MIRROR_OK %s -> %s（离线复用，零下载）" % (origin, dest))
        if dest.exists() and not args.fresh and head and _git_head(dest) == head:
            return "done", {"origin": origin, "dest": str(dest), "head": head}, (
                "SKIP_MIRROR %s（已落位同 HEAD）" % origin)
        # B10-1/P0：独立子目录，sha1(origin)[:12] 稳定且按仓唯一（重跑命中同一目录）。
        # B17/P1-3：每仓落位前水位（512MB）——中途盘满提前拦截该仓，已落位仓不回滚
        disk_precheck(root, 512, origin)
        repo_work = Path(work) / hashlib.sha1(origin.encode("utf-8")).hexdigest()[:12]
        try:
            repo_work.mkdir(parents=True, exist_ok=True)
            try:
                img_ref = entry.get("image_ref") or (args.image or (args.images or "").split(",")[0])
                meta_ref = args.meta
                _, _, m, dec_tar = fetch_repo_tar(img_ref, meta_ref, entry.get("name"),
                                                  key=args.key, decoder=args.decoder,
                                                  work=str(repo_work), quiet=True)
            except OSError as e:
                # B13/P1-2：ENOSPC(errno=28) 单独识别——明确「磁盘不足，非网络/密钥问题」，
                # 已落位仓可重跑续做（PoolState 命中跳过），避免 20 行 tarfile 堆栈。
                if getattr(e, "errno", None) == 28:
                    return "failed", None, (
                        "MIRROR_ENOSPC %s：磁盘空间不足（不是网络/密钥问题）；"
                        "请换 --landing-root 到大盘或清理空间后重跑，已落位仓会自动续做" % origin)
                return "failed", None, "MIRROR_SKIP %s：%s" % (origin, str(e)[:160])
            except RuntimeError as e:
                return "failed", None, "MIRROR_SKIP %s：%s" % (origin, str(e)[:160])
            _materialize(dec_tar, dest, m.get("head", ""))
            return "done", {"origin": origin, "dest": str(dest), "head": m.get("head", "")}, (
                "MIRROR_OK %s -> %s" % (origin, dest))
        finally:
            # 异常/中断兜底：只清本仓子目录，不动共享 work 与其他线程。
            shutil.rmtree(repo_work, ignore_errors=True)

    # route 表：{origin: image}（B3.2），供 entry 未带 image 时兜底
    route = {}
    for man in pools_man_list:
        for e in (man.get("repos") or []):
            o = str(e.get("origin") or e.get("name") or "").strip()
            im = str(e.get("image") or man.get("group") or "other")
            if o and o not in route:
                route[o] = im
    try:
        jobs = max(1, int(args.jobs or 1))
        origins = list(by_origin)
        if jobs == 1 or len(origins) == 1:
            results = [_place_one(o, by_origin[o]) for o in origins]
        else:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=jobs) as _ex:
                results = list(_ex.map(lambda o: _place_one(o, by_origin[o]), origins))
        _enospc_failed = 0  # B17/P1-3：磁盘类失败计数（rc=9 依据）
        _decode_fails = []  # B17/F-81h：解码失败仓（诊断明细用）
        for _kind, _row, _note in results:
            print(_note, flush=True)
            if _kind == "failed" and _note and "ENOSPC" in _note:
                _enospc_failed += 1
            if _kind == "failed" and _note and "ctd-decoder" in _note:
                _decode_fails.append(_note)
            if _kind == "done":
                done.append(_row)
                if _row:
                    state.mark_landed(route.get(_row["origin"], "other"),
                                      _row.get("head") or "unknown", _row["origin"],
                                      datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ"))
            elif _kind == "reused":
                reused.append(_row)
        failed = [o for o in origins if o not in {r["origin"] for r in done + reused if r}]
        if not done and not reused:
            raise PoolError("没有仓库被落位" + ("（失败：%s）" % ", ".join(failed) if failed else ""))
        # 状态持久化（umask 0700）
        old_umask = os.umask(0o077)
        try:
            state_path.write_text(json.dumps(state.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            os.umask(old_umask)
        # B7-4：本地清单 fetch 绝对路径、四个 remote 原名、project 语义字段保留；落 mirror 根目录。
        landed_rows = []
        for r in done + reused:
            if not r:
                continue
            o = r["origin"]
            ent = dict(by_origin.get(o, {}))
            ent.setdefault("name", o.rsplit("/", 1)[-1].replace(".git", ""))
            landed_rows.append({"name": ent["name"], "head": r.get("head", ""), "entry": ent})
        # 带语义字段的本地清单（pool-manifest.xml 兼容 + default-local.xml 给 ② 用）
        pm_xml = str(root / "pool-manifest.xml")
        src_group = str((pools_man_list[0].get("group") if pools_man_list else None) or "pool")
        _write_xml(landed_rows, fetch_base, pm_xml, src_group)
        # F-90（TSK-20261211 用户裁定）：default-local.xml 改 include 化 + 只增不减——
        # 每桶分片 include/group-local-<桶>.xml（同名 project 不动、缺失才追加），
        # 多桶/多次还原并集共存，不再整文件互相覆盖。
        _rows_by_group: dict = {}
        for r in landed_rows:
            _o = (r.get("entry") or {}).get("origin")
            _g = route.get(_o, src_group)
            _rows_by_group.setdefault(_g, []).append(r)
        for _g, _rs in _rows_by_group.items():
            _projs = []
            for r in _rs:
                ent = r.get("entry") or {}
                _br = ent.get("branch")
                _rel = ent.get("origin") or r.get("origin") or (r["name"] + ".git")
                plat = str(ent.get("platform") or r.get("platform") or "github").strip()
                _rn = "%s_https" % plat if plat in ("github", "gitee", "gitlab", "yoctoproject") else "github_https"
                _projs.append({
                    "name": _rel,
                    "path": ent.get("sem_path") or r["name"],
                    "remote": _rn,
                    "groups": ent.get("groups") or [_g],
                    "dest_branch": _br or None,
                    "revision": ("refs/heads/%s" % _br) if _br else (r.get("head") or "HEAD"),
                    "linkfiles": ent.get("linkfiles") or [],
                })
            _rows_by_group[_g] = {"projects": _projs}
        _local = _write_local_union(root, _rows_by_group, fetch_base, xml_out)
        # mdir 副本同步（checkout.sh 把 default-local.xml 拷进 manifest 仓时 include 已就位）
        _mdir_xml = root / "manifest" / "default-local.xml"
        try:
            _mdir_xml.write_text(Path(xml_out).read_text(encoding="utf-8"), encoding="utf-8")
        except OSError:
            pass
        mm = root / "mirror-manifest.txt"
        # F-80c：追加写——多桶共用一个 landing_root，逐桶覆盖会只剩最后桶的清单
        # （e2e linux,zeek 实锤：期望 20 vs 实际 27）。消费方（orchestrator/e2e_assert）
        # 均 set 化读取，重跑同仓重复行幂等无害。
        # F-81i：清单 = 分片权威修订源（mirror-manifest.txt 的 head 列与清单 revision 对齐）。
        with open(mm, "a", encoding="utf-8") as fh:
            for r in done + reused:
                if r:
                    fh.write("%s\t%s\t%s\n" % (r["origin"], r.get("dest", ""), r.get("head") or "-"))
        print("mirror-manifest -> %s（落位 %d，复用 %d，失败 %d）"
              % (mm, len(done), len(reused), len(failed)))
        print("本地清单 -> %s（四个 remote fetch=%s；② repo init -m 用）"
              % (xml_out, fetch_base))
        print("落位总数 %d，失败 %d" % (len(landed_rows), len(failed)))
        # B20/R09：桶级回执（orchestrator 据此判定「全成才算完成」）。
        # pool_origins = 本桶池内容（构建侧降级仓不在其中 → 只 WARN 不阻断事务）。
        # F-82：桶名归一（回执键须与 plan 的 image 键同构，否则 R09 强校验恒跳过）
        _bucket_name = bucket_name_of(args.image or (args.images or "").split(",")[0])
        _report = {
            "image": _bucket_name,
            "pool_origins": sorted(by_origin),
            "landed": sorted([r["origin"] for r in (done + reused) if r]),
            "failed": sorted([f[0] for f in failed if f]),
        }
        try:
            _rp = root / (".pool-bucket-%s.json" % _bucket_name)
            _rp.write_text(json.dumps(_report, ensure_ascii=False, indent=1),
                           encoding="utf-8")
            print("桶回执 -> %s（池内 %d，落位 %d，失败 %d）"
                  % (_rp, len(_report["pool_origins"]), len(_report["landed"]),
                     len(_report["failed"])))
        except OSError as exc:
            print("warn: 桶回执写入失败（R09 强校验将跳过）：%s" % exc, file=sys.stderr)
        # B17/F-81h：解码类失败独立明细——dec-err.log 尾部随 MIRROR_SKIP 打出
        #（runner 沙箱 /tmp 不可回查，错误必须进 stdout 才可诊断）
        if _decode_fails:
            print("MIRROR_DEC_FAIL_SUMMARY 解码失败 %d 个（明细见上方 MIRROR_SKIP 行）"
                  % _decode_fails, file=sys.stderr)
        # B17/P1-3：磁盘类失败（预检/水位/ENOSPC）独立 rc=9；其余失败 rc=1
        if _enospc_failed:
            print("MIRROR_ENOSPC_SUMMARY %d 个仓因磁盘不足失败（rc=9）；已落位仓重跑自动续做"
                  % _enospc_failed, file=sys.stderr)
            raise SystemExit(9)
        if failed:
            raise SystemExit(1)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except DiskError as exc:
        # B20/R07：磁盘类领域异常 → rc=9（区别于网络/数据/密钥失败）
        print("error: %s" % exc, file=sys.stderr)
        raise SystemExit(9)
    except PoolError as exc:
        msg = str(exc)
        print("error: %s" % msg, file=sys.stderr)
        # B17/P1-3 兼容：消息含 ENOSPC 的历史路径仍归 rc=9
        raise SystemExit(9 if "ENOSPC" in msg else 1)
