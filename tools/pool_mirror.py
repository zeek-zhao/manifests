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

产物：<mirror-root>/[<组>/]<仓>.git + mirror-manifest[-<组>].txt + pool-manifest.xml
（repo init -u 该 XML 后 repo sync --local-only 即全离线；无 git 环境跳过 HEAD 校验与复用判定，按全量重建。）
"""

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
from pool_config import GHCR_BASE  # 下载/解密/对账唯一实现


def _get_pools_man(image):
    """仅拉取尾层 pools-manifest.json（决定目标集合与格式校验）。"""
    from pool_restore import ghcr_token, http_json, http_blob
    _host = GHCR_BASE.split("://", 1)[1]
    full = image if "://" in image or image.count("/") >= 2 else _host + "/zeek-zhao/" + image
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
        projects.append({
            "name": r["name"] + ".git",
            "path": ent.get("sem_path") or r["name"],
            "remote": "pool",
            "groups": ent.get("groups") or [group],
            "dest_branch": ent.get("branch") or None,
            "revision": r.get("head") or "HEAD",
            "linkfiles": ent.get("linkfiles") or [],
        })
    comments = ["<!-- 由 pool_mirror.py 自动生成（%s；来源组：%s）；fetch 指向本地 mirror 路径 -->"
                % (datetime.now().strftime("%Y-%m-%d %H:%M"), group)]
    prelude = ['    <remote name="pool" fetch="%s"/>' % fetch, '    <default sync-j="4"/>']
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
    p.add_argument("--decoder", default="ctd-decoder", help="ctd-decoder 路径")
    p.add_argument("--mirror-root", required=True, help="本地 mirror 池根目录")
    p.add_argument("--flat", action="store_true",
                   help="平铺布局 <root>/<仓>.git（缺省为 <root>/<组>/<仓>.git）")
    p.add_argument("--fetch-base", default=None,
                   help="生成 XML 的 remote fetch 前缀（缺省 file://<mirror-root 实路径>/）")
    p.add_argument("--xml-out", default=None, help="repo XML 输出路径（缺省 <root>/pool-manifest.xml）")
    p.add_argument("--fresh", action="store_true",
                   help="强制重建（忽略已落位裸仓的 HEAD 复用判定）")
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
            raise RuntimeError("还原产物目录缺 pools-manifest.json：%s（请先 pool_restore 还原）" % man_file)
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
        raise RuntimeError("pools-manifest 校验失败：%s" % "; ".join(_errs))

    # ---- 目标集合：--repos 子集（校验）或缺省全组 ----
    entries = pools_man.get("repos", [])
    by_name = {e.get("name"): e for e in entries if e.get("name")}
    if args.repos:
        want = [x.strip() for x in args.repos.split(",") if x.strip()]
        unknown = [x for x in want if x not in by_name]
        if unknown:
            raise RuntimeError("未知仓库名 %s（可用: %s）" % (unknown, sorted(by_name)))
    else:
        want = sorted(by_name)

    sub = root if args.flat else root / group
    work = tempfile.mkdtemp(prefix="pool-mirror-work-")
    done, reused, failed = [], [], []
    try:
        for name in want:
            entry = by_name[name]
            dest = sub / ("%s.git" % name)
            head = entry.get("head", "")
            if source_dir is not None:
                # ---- B) 离线复用：还原产物 projects/<origin>.git → mirror-root（move，零下载）----
                src = source_dir / _proj_rel(entry)
                if not src.is_dir():
                    print("MIRROR_SKIP %s：还原产物缺 %s（未还原或已移走；先 pool_restore 再落位）"
                          % (name, _proj_rel(entry)))
                    failed.append(name)
                    continue
                if head and _git_head(src) and _git_head(src) != head:
                    print("MIRROR_SKIP %s：还原产物 HEAD 与池清单不一致（%s != %s）——请 --fresh 重新还原"
                          % (name, (_git_head(src) or "")[:12], head[:12]))
                    failed.append(name)
                    continue
                if dest.exists():
                    if not args.fresh and head and _git_head(dest) == head:
                        print("SKIP_MIRROR %s（mirror 已有同 HEAD 落位；还原产物保留原地）" % name)
                        reused.append({"name": name, "head": head, "entry": entry})
                        continue
                    shutil.rmtree(dest)  # 陈旧落位（HEAD 不一致）或 --fresh → 重建
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dest))
                if head and _git_head(dest) != head:
                    raise RuntimeError("%s HEAD 校验失败（移动后）" % dest)
                done.append({"name": name, "dest": str(dest), "head": head, "entry": entry})
                print("MIRROR_OK %s -> %s（复用还原产物，零下载）" % (name, dest))
            else:
                # ---- A) 在线落位：已落位且 HEAD 一致 → 跳过下载 ----
                if dest.exists() and not args.fresh and head and _git_head(dest) == head:
                    print("SKIP_MIRROR %s（已落位且 HEAD 与池清单一致，跳过下载）" % name)
                    reused.append({"name": name, "head": head, "entry": entry})
                    continue
                try:
                    _, _, m, dec_tar = fetch_repo_tar(args.image, args.meta, name,
                                                      key=args.key, decoder=args.decoder,
                                                      work=work, quiet=len(want) > 1)
                except RuntimeError as e:
                    print("MIRROR_SKIP %s：%s" % (name, str(e)[:160]))
                    failed.append(name)
                    continue
                _materialize(dec_tar, dest, m.get("head", ""))
                done.append({"name": name, "dest": str(dest), "head": m.get("head", ""), "entry": entry})
                print("MIRROR_OK %s -> %s" % (name, dest))

        rows = done + [{"name": r["name"], "head": r["head"]} for r in reused]
        if not rows:
            raise RuntimeError("没有仓库被落位" + ("（失败/跳过：%s）" % ", ".join(failed) if failed else ""))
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
