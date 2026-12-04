#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pool_mirror.py — 池内 git-mirror tar 落位为本地 bare 仓库并生成 repo XML（M15 / P0-1）。

来源两模式（互斥，二选一）：
  A) 在线落位：--image/--meta [--repos a,b] [--fresh] [--key ... --decoder ...]
     逐仓先看 <mirror-root> 已落位裸仓 HEAD，与池清单一致 → SKIP_MIRROR（不再下载）；
     不一致或 --fresh → 重新拉取原子重建。
  B) 离线复用：--from-restore <restore_out> [--repos a,b]
     把 pool_restore 产物 projects/<origin>.git 直接 move 进 mirror-root——
     零二次下载、零双份拷贝（D2）；缺仓 → MIRROR_SKIP 提示，不回源。

用法：
  python3 tools/pool_mirror.py --image ghcr.io/zeek-zhao/manifests:<组> \
    --meta ghcr.io/zeek-zhao/manifests:<组>-meta [--repos kuaidian,app] \
    [--key ~/jwe.key --decoder ./ctd-decoder] --mirror-root ~/mirror \
    [--flat] [--fetch-base file:///home/user/mirror] [--xml-out pool-manifest.xml] [--fresh]

  python3 tools/pool_mirror.py --from-restore restore/smoke --mirror-root ~/mirror [--flat]

产物：<mirror-root>/[<组>/]<owner>/<仓>.git（origin 口径）+ mirror-manifest[-<组>].txt + pool-manifest.xml
（repo init -u 该 XML 后 repo sync --local-only 即全离线；无 git 环境跳过 HEAD 校验与复用判定，按全量重建。）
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
import argparse
import json
import shutil
import sys
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pool_manifest import render_manifest
from pool_restore import fetch_repo_tar, _proj_rel, _git_head
from pool_registry import validate_pools_manifest
from pool_registry import PoolError  # P2-8 领域异常基类
from pool_config import GHCR_BASE, OWNER, REPO_SYNC_J, MIRROR_JOBS, DECODER as DEFAULT_DECODER  # 下载/解密/对账唯一实现


# ---------------------------------------------------------------- B3：消费层架构（D10/D11/B3.2/B3.3）
PROJECT_OBJECTS = ".repo/project-objects"  # D10：mirror 真身固定落位前缀


def project_objects_path(root, origin):
    """D10：mirror 真身落 <root>/.repo/project-objects/<owner>/<repo>.git。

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


def render_local_manifest(origins, fetch_base="file://.repo/project-objects"):
    """B3.7/D11：生成本地 remote manifest（remotes-local.xml 的 project 清单）。

    ② 更新路径用本地清单 + 本地 remote（fetch=file://<mirror>/.repo/project-objects）。
    """
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<manifest>',
             '    <remote name="pool" fetch="%s" />' % fetch_base,
             '    <default remote="pool" />']
    for origin in sorted(set(origins or [])):
        o = str(origin).strip().strip("/")
        lines.append('    <project name="%s" />' % o)
    lines.append('</manifest>')
    return "\n".join(lines) + "\n"


def _get_pools_man(image):
    """仅拉取尾层 pools-manifest.json（决定目标集合与格式校验）。"""
    from pool_restore import ghcr_token, http_json, http_blob
    _host = GHCR_BASE.split("://", 1)[1]
    full = image if "://" in image or image.count("/") >= 2 else _host + "/" + OWNER + "/" + image
    repo_path = full.rsplit(":", 1)[0].replace("https://", "").split("/", 1)[1]
    ref = full.rsplit(":", 1)[1]
    tok, mode = ghcr_token(repo_path)
    print("token: %s" % mode)
    man = http_json(GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, ref), tok)
    tail = man["layers"][-1]
    blob = Path(tempfile.mkdtemp(prefix="pool-mirror-man-")) / "tail.tar"
    try:
        http_blob(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, tail["digest"]), tok, blob)
        with tarfile.open(blob) as tf:
            member = [m for m in tf.getmembers() if m.name.endswith("pools-manifest.json")][0]
            return repo_path, json.load(tf.extractfile(member))
    finally:
        shutil.rmtree(blob.parent, ignore_errors=True)


def _materialize(dec_tar, dest, head):
    """解压 mirror tar 到 dest（bare 仓库目录），临时目录+原子 rename；已存在则重建（幂等）。"""
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="pool-mirror-", dir=str(dest.parent)))
    try:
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
    """生成 repo 可用的本地 manifest XML；fetch 指向本地路径（--fetch-base 配置项）。

    审计 P0-2：渲染走共享层 pool_manifest（与构建侧单一实现）；
    path=语义检出路径（池清单 sem_path，旧池回退纯名）；name=<纯名>.git
    须与本地 .git 目录名一致（file:// 引用键）；linkfiles 离线完整保留。
    """
    fetch = fetch_base if fetch_base.endswith("/") else fetch_base + "/"
    projects = []
    for r in rows:
        ent = r.get("entry") or {}
        _br = ent.get("branch")
        _rel = ent.get("origin") or (r["name"] + ".git")  # name=URL 相对路径，与落位目录 _proj_rel 一致
        projects.append({
            "name": _rel,
            "path": ent.get("sem_path") or r["name"],
            "remote": "pool",
            "groups": ent.get("groups") or [group],
            "dest_branch": _br or None,
            # P1-2 尾巴：revision 与线上一致用 refs/heads/<branch>；缺 branch 回退 HEAD SHA（对账另入 mirror-info.txt）
            "revision": ("refs/heads/%s" % _br) if _br else (r.get("head") or "HEAD"),
            "linkfiles": ent.get("linkfiles") or [],
        })
    comments = ["<!-- 由 pool_mirror.py 自动生成（%s；来源组：%s）；fetch 指向本地 mirror 路径 -->"
                % (datetime.now().strftime("%Y-%m-%d %H:%M"), group)]
    prelude = ['    <remote name="pool" fetch="%s"/>' % fetch, '    <default sync-j="%d"/>' % REPO_SYNC_J]
    Path(xml_out).write_text(
        render_manifest(projects, prelude_lines=prelude, comments=comments),
        encoding="utf-8")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--image", default=None,
                   help="主组镜像（ghcr.io/owner/manifests:<g>[-<date>]；与 --from-restore 二选一）")
    p.add_argument("--meta", default=None, help="meta 镜像（同 tag + -meta；在线模式必填）")
    p.add_argument("--from-restore", default=None, metavar="DIR",
                   help="复用 pool_restore 产物目录（含 pools-manifest.json + projects/）——离线零下载落位")
    p.add_argument("--repos", default=None, help="子集（逗号分隔纯名；缺省=该组全部可用仓）")
    p.add_argument("--key", default=None, help="JWE 私钥路径（还原加密层时必填）")
    p.add_argument("--decoder", default=DEFAULT_DECODER, help="ctd-decoder 路径（config.yaml）")
    p.add_argument("--mirror-root", required=True, help="本地 mirror 池根目录")
    p.add_argument("--flat", action="store_true",
                   help="平铺布局 <root>/<owner>/<仓>.git（origin 口径；缺省为 <root>/<组>/<owner>/<仓>.git）")
    p.add_argument("--fetch-base", default=None,
                   help="生成 XML 的 remote fetch 前缀（缺省 file://<mirror-root 实路径>/）")
    p.add_argument("--xml-out", default=None, help="repo XML 输出路径（缺省 <root>/pool-manifest.xml）")
    p.add_argument("--fresh", action="store_true",
                   help="强制重建（忽略已落位复用判断）")
    p.add_argument("--jobs", type=int, default=MIRROR_JOBS,
                   help="并行落位线程数（P2-4；默认 %d，config.yaml）" % MIRROR_JOBS)
    args = p.parse_args(argv)

    if bool(args.image) == bool(args.from_restore):
        raise SystemExit("error: --image/--meta（在线落位）与 --from-restore（离线复用还原产物）二选一")
    if args.image and not args.meta:
        raise SystemExit("error: 在线落位需要 --meta（同 tag + -meta）")

    root = Path(args.mirror_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    xml_out = args.xml_out or str(root / "pool-manifest.xml")
    fetch_base = args.fetch_base or ("file://%s/" % root)

    # ---- 清单来源：在线（ghcr 尾层）或离线（还原产物目录）----
    if args.from_restore:
        man_file = Path(args.from_restore) / "pools-manifest.json"
        if not man_file.is_file():
            raise PoolError("还原产物目录缺 pools-manifest.json：%s（请先 pool_restore 还原）" % man_file)
        pools_man = json.loads(man_file.read_text(encoding="utf-8"))
        group = pools_man.get("group", "pool")
        source_dir = Path(args.from_restore) / "projects"
    else:
        _, pools_man = _get_pools_man(args.image)
        group = pools_man.get("group", "pool")
        source_dir = None
    fmt = pools_man.get("format")
    if fmt != "git-mirror":
        raise RuntimeError("该 tag 的池产物格式为 %r（旧版 HEAD 快照），不支持 mirror 落位；"
                           "请使用 format=git-mirror 的新 tag 重跑" % fmt)
    _errs = validate_pools_manifest(pools_man)
    if _errs:
        raise PoolError("pools-manifest 校验失败：%s" % "; ".join(_errs))

    # ---- 目标集合：--repos 子集（校验）或缺省全组 ----
    entries = pools_man.get("repos", [])
    by_name = {}
    for e in entries:
        n = e.get("name")
        if not n:
            continue
        if n in by_name:
            # P2-5：同仓名多行（多检出目录/双分支行）统一「首行+警告」口径（对齐 restore _match_entry）
            print("WARN 仓 %s 在清单中命中多行；mirror 取首行（%s@%s）"
                  % (n, by_name[n].get("sem_path") or by_name[n].get("path") or "?",
                     by_name[n].get("branch") or "?"), file=sys.stderr)
            continue
        by_name[n] = e
    if args.repos:
        want = [x.strip() for x in args.repos.split(",") if x.strip()]
        unknown = [x for x in want if x not in by_name]
        if unknown:
            raise PoolError("未知仓库名 %s（可用: %s）" % (unknown, sorted(by_name)))
    else:
        want = sorted(by_name)

    # D10：默认落 .repo/project-objects/<owner>/<repo>.git（origin 口径，无组层/无 flat 平铺）。
    # --flat 仅作历史兼容（BDD 旧场景），新路径与默认一致由 project_objects_path 决定。
    sub = root if args.flat else (root / PROJECT_OBJECTS)
    work = tempfile.mkdtemp(prefix="pool-mirror-work-")
    done, reused, failed = [], [], []

    def _place_one(name, entry):
        """P2-4：单仓落位（各仓写各自 dest，共享结构只读；返回 (kind, row, note)。）

        kind: done / reused / failed；note=单行日志（主线程汇总打印，避免并行交错）。
        HEAD 校验失败等致命错误直接 raise（future.result() 在主线程冒泡）。
        """
        dest = sub / _proj_rel(entry)  # P1-2 尾巴：A/B 统一 origin 口径（与 restore projects/<origin>.git 一致）
        head = entry.get("head", "")
        if source_dir is not None:
            # ---- B) 离线复用：还原产物 projects/<origin>.git → mirror-root（move，零下载）----
            src = source_dir / _proj_rel(entry)
            if not src.is_dir():
                return "failed", None, ("MIRROR_SKIP %s：还原产物缺 %s（未还原或已移走；先 pool_restore 再落位）"
                                        % (name, _proj_rel(entry)))
            gh = _git_head(src)
            if head and gh and gh != head:
                return "failed", None, ("MIRROR_SKIP %s：还原产物 HEAD 与池清单不一致（%s != %s）——请 --fresh 重新还原"
                                        % (name, (gh or "")[:12], head[:12]))
            if dest.exists():
                if not args.fresh and head and _git_head(dest) == head:
                    return "reused", {"name": name, "head": head, "entry": entry}, (
                        "SKIP_MIRROR %s（mirror 已有同 HEAD 落位；还原产物保留原地）" % name)
                shutil.rmtree(dest)  # 陈旧落位（HEAD 不一致）或 --fresh → 重建
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
            if head and _git_head(dest) != head:
                raise RuntimeError("%s HEAD 校验失败（移动后）" % dest)
            return "done", {"name": name, "dest": str(dest), "head": head, "entry": entry}, (
                "MIRROR_OK %s -> %s（复用还原产物，零下载）" % (name, dest))
        # ---- A) 在线落位：已落位且 HEAD 一致 → 跳过下载 ----
        if dest.exists() and not args.fresh and head and _git_head(dest) == head:
            return "reused", {"name": name, "head": head, "entry": entry}, (
                "SKIP_MIRROR %s（已落位且 HEAD 与池清单一致，跳过下载）" % name)
        try:
            _, _, m, dec_tar = fetch_repo_tar(args.image, args.meta, name,
                                              key=args.key, decoder=args.decoder,
                                              work=work, quiet=True)
        except RuntimeError as e:
            return "failed", None, "MIRROR_SKIP %s：%s" % (name, str(e)[:160])
        _materialize(dec_tar, dest, m.get("head", ""))
        return "done", {"name": name, "dest": str(dest), "head": m.get("head", ""), "entry": entry}, (
            "MIRROR_OK %s -> %s" % (name, dest))

    try:
        jobs = max(1, int(getattr(args, "jobs", 4) or 1))
        # P2-4：mirror 落位复用线程池（对齐 restore 并行度）；结果主线程归并，消除集合竞态
        if jobs == 1 or len(want) == 1:
            results = [_place_one(n, by_name[n]) for n in want]
        else:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=jobs) as _ex:
                results = list(_ex.map(lambda n: _place_one(n, by_name[n]), want))
        for _kind, _row, _note in results:
            print(_note, flush=True)
            if _kind == "done":
                done.append(_row)
            elif _kind == "reused":
                reused.append(_row)
        failed = [n for n in want
                  if n not in {r["name"] for r in done} | {r["name"] for r in reused}]

        rows = done + [{"name": r["name"], "head": r["head"]} for r in reused]
        if not rows:
            raise PoolError("没有仓库被落位" + ("（失败/跳过：%s）" % ", ".join(failed) if failed else ""))
        mm = (root / "mirror-manifest.txt") if args.flat else (root / ("mirror-manifest-%s.txt" % group))
        with open(mm, "w", encoding="utf-8") as fh:
            for r in done + reused:
                dest_r = r.get("dest") or str(sub / (r["name"] + ".git"))
                fh.write("%s\t%s\t%s\n" % (r["name"], dest_r, r["head"] or "-"))
        fb = fetch_base if args.flat else             ((fetch_base if fetch_base.endswith("/") else fetch_base + "/") + group + "/")
        _write_xml(done + reused, fb, xml_out, group)
        print("mirror-manifest -> %s（落位 %d，复用跳过 %d，失败跳过 %d）"
              % (mm, len(done), len(reused), len(failed)))
        print("repo XML -> %s（remote fetch=%s；repo init -u 该文件后 repo sync --local-only 即从本地拉取）"
              % (xml_out, fb))
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
