#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pool_build.py — 组镜像池构建编排（manifests 适配，DSN-20261128-017-v1.0）。

安全模型（红线）：
  1. private 仓库所在层必须 imgcrypt(JWE) 加密后才允许推送公开镜像；
  2. 明文层三不：不 push、不出构建机（ctx 随 CI 生命周期销毁）、不进任何缓存；
  3. 代码下载与 tar 打包在同一进程内原子完成，明文 clone 目录用完即删。

阶段（CI 每步调用一个阶段；本地可 --stage all）：
  fetch    B1/D8：git init --bare + fetch --prune 显式 refspec（仅 heads/tags，剥离 refs/pull/*）
           → 确定性 tar(--sort/mtime@0/owner0) → sha256 → clone 即删；全量克隆不浅仓。
           B1.5/D7：桶>5GB 摘最大仓独立镜像；单仓超限全量例外（D8，允许>5GB）。
  build    pools-manifest.json + Dockerfile(FROM scratch 每仓一层) + docker build（复用 layer cache）。
           D9：不生成/不打包 locked.xml，一律跟随分支最新。同内容→同 digest（E10）。
  encrypt  containerd import --no-unpack -> ctr-enc encrypt 加密 private 层 -> layerinfo 校验。
           D3：私有仓一律 private 镜像，整镜像加密；公开镜像零加密层。
  push     红线自检（encrypted 层全部带 ENCRYPTION）-> ctr-enc images push ghcr
  meta     从 ghcr 取加密层 descriptor -> genpayload(go) -> payloads/ -> -meta 明文小镜像 -> docker push
           （meta 镜像公开无妨：payload 只含公钥参数与 digest，不含机密；消费侧零 go 依赖）

维度：B1 起主流程按 --image 分桶（D6 组与镜像解耦）；--group 保留至 B2 切 CI 后删除。
依赖：docker、git；encrypt/push/meta 阶段另需 containerd 静态二进制 + ctr-enc(imgcrypt v2)。
凭据：仅环境变量 GH_PAT（不落日志、不写入任何文件）。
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
import shutil
import subprocess
import sys
import tempfile
import re
import time
import base64
import urllib.request
import urllib.parse
from collections import defaultdict
from pathlib import Path

from pool_registry import PoolError as _PoolError  # P2-8 领域异常基类
from pool_registry import (pure_name, is_big_image, assert_repo_within_limit,  # noqa: F401
                           assert_big_bucket, RepoLimitError, validate_pools_manifest)  # P2-6 / P1-3 / B20-R08

from pool_config import (GHCR_BASE, IMAGE_REPO, OWNER, BUILD_CTX,
                         JWE_PUBLIC_KEY, CONTAINERD_SOCKET, CTR_ENC, SNAPSHOT as SNAPSHOT_PATH,
                         lfs_repos, GOPROXY, cred_ghcr_token, cred_ghcr_env_name,
                         IMAGE_SPLIT_GB, REPO_MAX_GB)
from pool_restore import ghcr_token as _ghcr_token, http_json as _http_json  # P1-1 共享层（F-57 修复漏 import）


def sh(cmd, env=None, cwd=None, capture=False):
    """执行命令；命令参数列表形式，token 只经 env 传递不进 argv 日志。"""
    e = dict(os.environ)
    if env:
        e.update(env)
    print("+ %s" % " ".join(cmd), flush=True)
    r = subprocess.run(
        cmd, env=e, cwd=cwd,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError("命令失败(%d): %s" % (r.returncode, " ".join(cmd)))
    return (r.stdout or "").strip() if capture else ""


def gh_pat():
    tok = cred_ghcr_token()
    if not tok:
        raise RuntimeError("环境变量 %s 未设置（凭据只走环境变量）" % cred_ghcr_env_name())
    return tok


def host_of(platform):
    return {
        "github": "github.com",
        "gitee": "gitee.com",
        "gitlab": "gitlab.com",
        "yoctoproject": "yoctoproject.org/git",
        "github_https": "github.com",
    }.get(str(platform or "github").lower(), "github.com")


def repo_url(entry):
    """clone URL：优先 origin（快照 name 列=真实 owner/repo.git）。

    注意：item["name"] 是 pure_name（剥 owner 的纯名，仅用于 tar/层内文件名），
    不能用于拼 URL——快照 path 列是组前缀路径（qt/DBoS-Desktop）也不是 GitHub 身份。
    """
    host = host_of(entry.get("platform"))
    raw = str(entry.get("origin") or entry.get("name") or "").strip("/")
    if "/" not in raw:
        raw = OWNER + "/%s" % raw
    if not raw.endswith(".git"):
        raw += ".git"
    return "https://%s/%s" % (host, raw), raw


def clone_url_with_auth(url, platform, tok):
    """D3 修复：按平台注入凭证，根治「5 组从未产出」。

    原实现无条件把 GitHub PAT 以 `x-access-token:<tok>@` 注入所有 URL，但 gitee.com /
    gitlab.com / yoctoproject.org 不认 GitHub token → clone 401 失败 → 降级跳过 →
    esp/openharmony/raspberrypi(gitee) 与 rk(gitlab) 整组拉空、从未产出。
    这 5 组全部为 public 仓，正确做法是：仅 github 平台注入 PAT（拉私有/提额），
    其余平台公开仓匿名 clone。
    """
    if not tok:
        return url
    if host_of(platform) == "github.com":
        return url.replace("https://", "https://x-access-token:%s@" % tok)
    return url



def load_group(snapshot_path, group):
    """读快照取组内条目；返回 (池内条目, 超大条目=恒空)。encrypted = 仓库属性==private。

    B18/P1-5 + B20/R08：组模式与 image 模式统一——组内不按体积分流（D3 退役），
    构建侧也不再自动拆桶（D7 退役，超阈值仅告警）；oversized 恒空仅为兼容旧调用方签名。
    """
    data = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    pools = []
    for r in data["repositories"]:
        groups = r.get("groups") or ""
        if isinstance(groups, list):
            groups = ",".join(str(x) for x in groups)
        if group not in [g.strip() for g in str(groups).split(",") if g.strip()]:
            continue
        # B20/R15：仓库大小(MB) 列已从快照退役；size_mb 由 stage_fetch 的
        # _du_mb 实测覆写（R08），此处占位 0.0。
        item = {
            "name": pure_name(r),
            "origin": str(r.get("name") or "").strip(),
            "platform": r.get("platform", "github"),
            "encrypted": str(r.get("仓库属性", "")).strip() == "private",
            "size_mb": 0.0,
            "purpose": str(r.get("purpose") or "").strip(),  # M23：用途随 manifest 分发
            # 审计 P0-2：语义检出路径/分支/组/linkfiles 随池分发（还原侧 XML 与主仓语义一致）
            "path": str(r.get("path") or "").strip(),
            "branch": str(r.get("branch") or "").strip(),
            "groups": list(r.get("groups") or []),
            "linkfiles": list(r.get("linkfiles") or []),
        }
        pools.append(item)
    # F-58：组内 pure_name 重名时带 owner 消歧（不同 owner 同名仓均入池；
    # 否则池内 tar 同名静默覆盖、pools-manifest 主键冲突）。
    # 分隔符用 __ 而非 /：全链假设 name 无斜杠（tar 路径/Dockerfile COPY 直拼）。
    _dup = {}
    for it in pools:
        _dup[it["name"]] = _dup.get(it["name"], 0) + 1
    for it in pools:
        if _dup.get(it["name"], 0) > 1:
            _o = (it.get("origin") or "").strip()
            if _o.endswith(".git"):
                _o = _o[:-4]
            if _o:
                it["name"] = _o.replace("/", "__")
    return pools, []


# ---------------------------------------------------------------- B1：image 维度构建

def _entry_from_row(r, image):
    """快照行 → 池条目（origin 为主键；name 用纯名作 tar 内文件名）。"""
    # B20/R15：仓库大小(MB) 列已从快照退役；size_mb 由 stage_fetch 的
    # _du_mb 实测覆写（R08），此处占位 0.0。
    return {
        "name": pure_name(r),
        "origin": str(r.get("name") or "").strip(),  # 全链主键（B0）
        "image": image,
        "platform": r.get("platform", "github"),
        "encrypted": str(r.get("仓库属性", "")).strip() == "private",
        "size_mb": 0.0,  # B20/R15：体积列已退役，stage_fetch 的 _du_mb 实测覆写（R08）
        "purpose": str(r.get("purpose") or "").strip(),
        "path": str(r.get("path") or "").strip(),
        "branch": str(r.get("branch") or "").strip(),
        "groups": list(r.get("groups") or []),
        "linkfiles": list(r.get("linkfiles") or []),
    }


def load_image(snapshot_path, image):
    """B1.1/D6：按 image 列分桶；同 origin 多行只打一份 tar（D7/E9 obsidian 两 path）。

    返回 (entries, dup_paths)：entries 每 origin 唯一（首行的 path 为主检出路径），
    dup_paths 记录同 origin 的其余 path，由 build_pools_manifest 产出第二/多个 project。
    """
    data = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    entries, dup_paths = [], defaultdict(list)
    seen_origin = {}
    for r in data["repositories"]:
        img = str(r.get("image") or "").strip()
        if not img or img != image:
            continue
        ent = _entry_from_row(r, image)
        origin = ent["origin"]
        if origin in seen_origin:
            dup_paths[origin].append({"path": ent["path"], "branch": ent["branch"],
                                      "name": ent["name"]})
            continue
        seen_origin[origin] = ent
        entries.append(ent)
    # 纯名重名带 owner 消歧（仅 tar 内文件名，不影响 origin 主键）
    dup = defaultdict(int)
    for e in entries:
        dup[e["name"]] += 1
    for e in entries:
        if dup[e["name"]] > 1 and e["origin"]:
            e["name"] = e["origin"].rstrip(".git").replace("/", "__") if e["origin"].endswith(".git") \
                else e["origin"].replace("/", "__")
    for e in entries:
        e["dup_paths"] = dup_paths.get(e["origin"], [])
    return entries, dict(dup_paths)


def detect_submodules(bare_dir):
    """B6/E12：检测裸仓 HEAD 树是否含 .gitmodules（子模块仓）。

    返回子模块路径列表；空列表=无子模块。构建侧据此告警，消费侧文档提示——
    子模块引用不会随单仓 tar 自动拉取，必须显式告警而不是静默失败。
    """
    try:
        r = subprocess.run(["git", "-C", str(bare_dir), "show", "HEAD:.gitmodules"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if r.returncode != 0:
            return []
        text = r.stdout.decode(errors="replace")
        return re.findall(r"^\s*path\s*=\s*(.+?)\s*$", text, re.M)
    except (OSError, ValueError):
        return []


def bucket_content_key(entries):
    """B1.4 内容 hash：桶内 (origin, commit/head) 集合的确定性摘要。

    与上一版一致则跳过 fetch/build/push，只做 tag 维护（E10）。head 尚未 fetch 时
    以 origin+branch 作为稳定代理键（fetch 后 stage_fetch 回填 head 再算一次）。
    """
    parts = []
    for e in sorted(entries, key=lambda x: x.get("origin", "")):
        head = e.get("head") or ("branch:" + str(e.get("branch") or ""))
        parts.append("%s@%s" % (e.get("origin", ""), head))
    raw = "|".join(parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def should_skip_bucket(prev_key, cur_key):
    """B1.4/E10：上一版与当前 content key 一致 → SKIP（打印原因由调用方负责）。"""
    return bool(prev_key) and prev_key == cur_key


# ---------------------------------------------------------------- fetch

def _du_mb(path):
    """B20/R08：裸仓实测体积（MB，du -sm 块占用，向上取整）——单仓上限与桶体积告警的唯一口径。"""
    try:
        out = sh(["du", "-sm", str(path)], capture=True).strip().split()
        return float(out[0]) if out else 0.0
    except (OSError, ValueError, RuntimeError):
        return 0.0


def _head_of(bare, name):
    """B16/F-65：head 提取+硬校验——非 40 位 hex（如悬空 HEAD 字面量 'HEAD'）直接报错不入池。"""
    head = sh(["git", "-C", str(bare), "rev-parse", "HEAD"], capture=True).strip()
    if not re.fullmatch(r"[0-9a-f]{40}", head or ""):
        raise RuntimeError("rev-parse HEAD 异常（%s）: %r——分支解析或克隆不完整" % (name, head))
    return head


def _pick_branch(bare, branch):
    """B16/F-65：默认分支选定。

    优先级：Excel 配置分支存在 > main > master > 字典序首个分支。
    bare 仓 fetch 已完成后调用；返回目标分支名。
    """
    out = sh(["git", "-C", str(bare), "for-each-ref",
              "--format=%(refname:short)", "refs/heads/"], capture=True)
    heads = [x.strip() for x in (out or "").splitlines() if x.strip()]
    if branch and branch in heads:
        return branch
    if "main" in heads:
        return "main"
    if "master" in heads:
        return "master"
    return heads[0] if heads else branch


def stage_fetch(args, entries):
    ctx = Path(args.ctx) / args.group
    tars = ctx / "pools" / args.group
    tars.mkdir(parents=True, exist_ok=True)
    tok = gh_pat()
    heads = {}
    skipped = []
    fetched = []
    for ent in entries:
        url, path = repo_url(ent)
        work = Path(tempfile.mkdtemp(prefix="pool-clone-", dir=str(ctx)))
        try:
            bare = work / "r.git"
            # D3 修复：仅 github 平台注入 GitHub PAT；gitee/gitlab 公开仓匿名 clone，
            # 避免 GitHub token 被对端拒绝导致整组拉空（esp/log/openharmony/raspberrypi/rk）。
            auth = clone_url_with_auth(url, ent.get("platform"), tok)
            # GIT_LFS_SKIP_SMUDGE：LFS 指针随池分发（与普通 clone 语义一致，大文件内容不含）；
            # HTTP/1.1：大仓库 HTTP2 framing 层易断流。
            # mirror clone 的 fetch 路径不走 smudge，SKIP_SMUDGE 不够——必须直接禁用
            # filter.lfs.*（runner 预装 git-lfs 时 filter-process 会因上游 LFS 404 炸掉 clone）。
            # 重试 3 次；仍失败则降级跳过该仓并记入 manifest.skipped（不炸整组）。
            # B1.2/D8/E13：显式 refspec 只拉 heads+tags，禁止 refs/pull/*（PR ref 剥离、
            # 体积下降）；全量克隆（不再 --depth/浅仓）。symbolic-ref HEAD 指向 manifest branch。
            branch = ent.get("branch") or "main"
            err = None
            for attempt in range(3):
                cmds = [
                    ["git", "-c", "http.version=HTTP/1.1", "init", "--bare", "--quiet", str(bare)],
                    # F-64：runner git 2.56 在 fetch 完成后会触发异步 auto-maintenance
                    # （后台 gc 仍写 objects）→ 确定性打包报 "file changed as we read it"。
                    # 仓库级显式关闭 gc 与后台维护；fetch 命令再带 -c 双保险。
                    ["git", "-C", str(bare), "config", "gc.auto", "0"],
                    ["git", "-C", str(bare), "config", "maintenance.auto", "false"],
                    ["git", "-C", str(bare),
                     "-c", "filter.lfs.process=", "-c", "filter.lfs.smudge=cat",
                     "-c", "filter.lfs.required=false", "-c", "http.version=HTTP/1.1",
                     "-c", "gc.auto=0", "-c", "maintenance.auto=false",
                     "fetch", "--prune", "--quiet", auth,
                     "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*"],
                ]
                for cmd in cmds:
                    r = subprocess.run(
                        cmd, env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"},
                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                    if r.returncode != 0:
                        break
                if r.returncode == 0:
                    # F-65：默认分支探测（在 fetch 成功后，此时 refs/heads 可枚举）——
                    # Excel 未配 branch 或配置分支不存在时，以远端实际分支为准
                    # （如 ROBOTIS 三仓无 main 只有 master/humble；旧逻辑悬空指向
                    # refs/heads/main → rev-parse HEAD 输出字面量 'HEAD' 入池被校验拒收）。
                    target = _pick_branch(bare, branch)
                    if target != branch:
                        print("  警告[F65 分支修正]: %s 无分支 %s，改用 %s（Excel 请补正）"
                              % (ent["name"], branch or "（未配置）", target))
                        ent["branch"] = target
                    sr = subprocess.run(
                        ["git", "-C", str(bare), "symbolic-ref", "HEAD",
                         "refs/heads/" + target],
                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                    if sr.returncode != 0:
                        err = sr.stderr.decode(errors="replace").strip()[:200] or "symbolic-ref 失败"
                        shutil.rmtree(work, ignore_errors=True)
                        work.mkdir(parents=True, exist_ok=True)
                        bare = work / "r.git"
                        continue
                    err = None
                    break
                err = r.stderr.decode(errors="replace").strip().splitlines()[-1:] or ["未知错误"]
                err = err[0][:200]
                shutil.rmtree(work, ignore_errors=True)
                work.mkdir(parents=True, exist_ok=True)
                bare = work / "r.git"
            if err is not None:
                print("  fetch %s 降级跳过：%s" % (path, err))
                skipped.append({"name": ent["name"], "url": url, "reason": err})
                continue
            head = _head_of(bare, ent["name"])
            # B20/R08：实测体积入条目（后续桶体积告警/清单都用实测，不再用 Excel 估值）。
            ent["size_mb"] = _du_mb(bare)
            ent["size_mb_measured"] = True
            # B20/R08：单仓硬上限——big-* 例外桶豁免；超限即报错（rc=10），不静默跳过。
            if not is_big_image(ent.get("image") or args.group):
                assert_repo_within_limit(ent["name"], ent["size_mb"], REPO_MAX_GB)
            # F-65：_head_of 内含硬校验——非 40 位 hex（如悬空 HEAD 字面量）直接报错不入池。
            # B6/E12：子模块仓告警——子模块引用不随单仓 tar 自动拉取，显式告警不静默失败。
            subs = detect_submodules(bare)
            if subs:
                ent["submodule_warning"] = ("仓库 %s 含子模块 %s；子模块内容不在本池分发范围，"
                                            "检出后需另行处理" % (ent["name"], ", ".join(subs)))
                print("  警告[E12 子模块]: %s" % ent["submodule_warning"])
            ent["head"] = head
            # 产物 = mirror bare 本体（M15：下载对象从 HEAD 快照改为仓库镜像，
            # 消费侧解压落位后 repo 可直接 file:// 指向；clone 已禁用 lfs filter，
            # 指针文件原样入池，打包本身不触发任何 git filter）。
            # B1.3/E10：确定性打包——同内容 → 同 digest（--sort/mtime@0/owner0/group0/numeric）。
            # F-64：tar 对 objects 的读竞态（git 后台维护尾流）重试 3 次，间隔 2s。
            tmp = tars / ("%s.tar.tmp" % ent["name"])
            final = tars / ("%s.tar" % ent["name"])
            tar_rc = 1
            for tar_attempt in range(3):
                with open(tmp, "wb") as fh:
                    tar_rc = subprocess.run(["tar", "--sort=name", "--mtime=@0", "--owner=0",
                                             "--group=0", "--numeric-owner",
                                             "-C", str(bare), "-cf", "-", "."],
                                            stdout=fh).returncode
                if tar_rc == 0:
                    break
                time.sleep(2)
            if tar_rc != 0:
                raise RuntimeError("tar 打包失败（%s）：objects 竞态未收敛或磁盘异常" % ent["name"])
            tmp.rename(final)  # 原子落盘：tar 完整写完才出现在正式路径
            digest = hashlib.sha256(final.read_bytes()).hexdigest()
            ent["tar"] = str(final)
            ent["sha256"] = digest
            heads[ent["name"]] = head
            fetched.append(ent)
            print("  fetch %s HEAD=%s sha256=%s… %dKB"
                  % (path, head[:12], digest[:16], final.stat().st_size // 1024))
        finally:
            shutil.rmtree(work, ignore_errors=True)  # 明文 clone 即删（红线 3）
    if skipped:
        print("  跳过 %d 仓：%s" % (len(skipped), ", ".join(s["name"] for s in skipped)))
    (ctx / "heads.json").write_text(json.dumps(heads, indent=2), encoding="utf-8")
    (ctx / "skipped.json").write_text(json.dumps(skipped, ensure_ascii=False, indent=2), encoding="utf-8")
    # B1.4/E10：记录桶内容 key（fetch 后 head 已回填），供 CI 跨周判定 SKIP。
    (ctx / "content-key.txt").write_text(bucket_content_key(fetched), encoding="utf-8")
    leftovers = [p.name for p in ctx.rglob("*") if p.is_dir() and p.name.startswith("pool-clone-")]
    if leftovers:
        raise RuntimeError("原子性审计失败：clone 目录残留 %s" % leftovers)
    return heads, skipped, fetched


# ---------------------------------------------------------------- build

def build_pools_manifest(group, image, entries, skipped, jwe_recipient):
    """构造组池 pools-manifest.json（纯函数，供 stage_build 与 BDD 共用）。"""
    man = {
        "group": group,
        "image": image,
        "format": "git-mirror",
        # B12/P0-2：has_encrypted = any(encrypted)，meta tag 是否产出的唯一判据，
        # 随清单发布，消费侧（预检/落位）据此决定是否要求/拉取 -meta，与构建侧同口径。
        "has_encrypted": any(bool(e.get("encrypted")) for e in entries),
        "jwe_recipient": str(jwe_recipient),
        "lfs_policy": "LFS 指针随池分发，大文件内容不含（与普通 clone 语义一致；GIT_LFS_SKIP_SMUDGE=1）",
        "skipped": skipped,
        "repos": [
            {
                "name": ent["name"],
                "head": ent.get("head", ""),
                "layer_index": i,
                "path": "pools/%s/%s.tar" % (group, ent["name"]),
                "encrypted": ent["encrypted"],
                "sha256": ent["sha256"],
                # M23/SC-M23-07：用途说明随池分发（数据源=Excel snapshot purpose 列，供 installer 展示）
                "purpose": ent.get("purpose", ""),
                # M31-01：origin 随池分发（owner 过滤数据源；格式 owner/repo.git）
                "origin": ent.get("origin", ""),
                # 审计 P0-2：语义检出路径/分支/组/linkfiles 随池分发
                "sem_path": ent.get("path", ""),
                # B18/P0-2：快照体积估值随池分发（消费侧磁盘预检数据源；MB）
                "size_mb": ent.get("size_mb", 0),
                "branch": ent.get("branch", ""),
                "groups": ent.get("groups", []),
                "linkfiles": ent.get("linkfiles", []),
                # B6/E12：子模块告警随池分发，消费侧可见（不静默失败）
                "submodule_warning": ent.get("submodule_warning", ""),
            }
            for i, ent in enumerate(entries)
        ],
    }
    errs = validate_pools_manifest(man)
    if errs:
        raise RuntimeError("pools-manifest 校验失败：%s" % "; ".join(errs))
    return man


def stage_build(args, entries, image):
    ctx = Path(args.ctx) / args.group
    for ent in entries:
        if "sha256" not in ent:
            raise RuntimeError("%s 尚未 fetch（缺 sha256）" % ent["name"])
    skipped = json.loads((ctx / "skipped.json").read_text(encoding="utf-8")) \
        if (ctx / "skipped.json").exists() else []
    manifest = build_pools_manifest(args.group, image, entries, skipped,
                                    Path(args.jwe_pub).resolve())
    (ctx / "pools-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    # D9/B1.6：不再生成/打包 locked.xml —— 一律跟随分支最新，无固定 SHA。
    lines = ["FROM scratch"]
    for ent in entries:
        lines.append("COPY pools/%s/%s.tar pools/%s/" % (args.group, ent["name"], args.group))
    lines.append("COPY pools-manifest.json pools/%s/" % args.group)
    (ctx / "Dockerfile").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # B1/E10：同内容复用 layer cache（去掉 --no-cache，确定性 tar 保证同内容同 digest）。
    sh(["docker", "build",
        "--provenance=false", "--sbom=false",
        "-t", image, str(ctx)])
    return manifest


# ---------------------------------------------------------------- LFS 对象镜像（审计 P1-7）

def stage_lfs(args, entries, image):
    """LFS 对象镜像构建（白名单驱动）：config.yaml lists.lfs_repos 登记该组仓才执行。

    登记仓在构建侧 bare 上 git lfs fetch --all 拉全对象 → pool_lfs.objects_manifest
    生成 lfs-manifest.json → 与对象 tar 一起打入 <image>-lfs（FROM scratch 单层）。
    白名单空/该组无登记 → LFS_SKIP（池镜像维持指针语义，互不影响）。
    全链路实测依赖首个白名单登记仓（见白名单文件头注释）。

    预留能力（TSK-034 N2 方案 A 降级）：本函数未接入 STAGES 调度（:486），当前不产出
    -lfs 镜像；消费侧对账逻辑已就绪（白名单驱动，空白名单自动跳过）。接入步骤见
    DSN-20261129-001 §6：白名单登记有效仓 → STAGES 增加 "lfs" → BDD 往返用例。
    """
    import pool_lfs
    wl = pool_lfs.parse_whitelist(lfs_repos())  # config.yaml lists.lfs_repos
    mine = [w for w in wl if w["group"] == args.group]
    if not mine:
        print("LFS_SKIP 组 %s 无 LFS 白名单登记" % args.group)
        return
    by_repo = {e["name"]: e for e in entries}
    ctx = Path(args.ctx) / ("%s-lfs" % args.group)
    obj_dir = ctx / "objects"
    obj_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for w in mine:
        repo = w["path"].rsplit("/", 1)[-1].replace(".git", "")
        ent = by_repo.get(repo)
        if ent is None:
            raise _PoolError("LFS 白名单仓 %s 不在本组池清单中" % w["path"])
        bare = Path(ent.get("_bare") or ctx / repo / ".git")  # _bare 由 fetch 阶段可选记录
        if not bare.exists():
            raise RuntimeError("LFS 白名单仓 %s 的 bare 目录不存在：%s" % (repo, bare))
        sh(["git", "-C", str(bare), "lfs", "fetch", "--all"])
        out = sh(["git", "-C", str(bare), "lfs", "ls-files",
                  "--format=%O\t%s\t%f"], capture=True)
        items = pool_lfs.objects_manifest(
            "\n".join("%s * %s %s" % tuple(l.split("\t")) for l in out.strip().splitlines() if l))
        for it in items:
            src = bare / "lfs" / "objects" / it["oid"][:2] / it["oid"][2:4] / it["oid"]
            if not src.exists():
                raise RuntimeError("LFS 对象缺失（fetch 后仍无）：%s %s" % (repo, it["oid"]))
            (obj_dir / it["oid"]).write_bytes(src.read_bytes())
        manifest.extend(dict(it, repo=repo) for it in items)
    (ctx / "lfs-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["FROM scratch", "COPY lfs-manifest.json lfs/", "COPY objects lfs/objects/"]
    (ctx / "Dockerfile").write_text("\n".join(lines) + "\n", encoding="utf-8")
    lfs_image = image.rsplit(":", 1)[0] + "-lfs:" + image.rsplit(":", 1)[1]
    sh(["docker", "build", "--provenance=false", "--sbom=false",
        "-t", lfs_image, str(ctx)])
    print("LFS_OK %s（%d 对象）" % (lfs_image, len(manifest)))


# ---------------------------------------------------------------- encrypt/push/meta

def ctr_enc(args, sub, capture=False):
    env = {"CONTAINERD_ADDRESS": args.address}
    return sh([args.ctr_enc, "-a", args.address, "--namespace", "pool"] + sub, env=env, capture=capture)


def _plain_ctr(args, sub, capture=False):
    """F-70：imgcrypt fork（v2.0.3）的 images 查询子命令不可用（images ls exit 1），
    push progress 也不含 manifest/config 行——标准查询走 containerd 静态包自带的 ctr
    （CI 设 POOL_CTR_BIN=/tmp/containerd-bin/bin/ctr，同一 socket/namespace）；
    未配置（本地/BDD fake）时回退 fork ctr-enc。"""
    plain = os.environ.get("POOL_CTR_BIN")
    if plain:
        return sh([plain, "-a", args.address, "--namespace", "pool"] + sub, capture=capture)
    return ctr_enc(args, sub, capture=capture)


def stage_encrypt(args, entries, image):
    ctx = Path(args.ctx) / args.group
    # docker save 明文 tar 仅存在于构建机 ctx 目录内（红线 2：不出构建机，随清理销毁）
    img_tar = ctx / "image.tar"
    sh(["docker", "save", image, "-o", str(img_tar)])
    ctr_enc(args, ["images", "import", "--no-unpack", str(img_tar)])
    man = json.loads((ctx / "pools-manifest.json").read_text(encoding="utf-8"))
    for m in man["repos"]:
        if m["encrypted"]:
            ctr_enc(args, ["images", "encrypt", "--recipient", "jwe:" + str(Path(args.jwe_pub).resolve()),
                           "--platform", "linux/amd64", "--layer", str(m["layer_index"]), image])
    info = ctr_enc(args, ["images", "layerinfo", "--platform", "linux/amd64", image], capture=True)
    man["_layerinfo"] = info
    (ctx / "pools-manifest.json").write_text(
        json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    print(info)
    return info


def redline_check(layerinfo_text, manifest):
    """红线自检：encrypted=true 的层必须加密，否则拒绝 push。

    layerinfo 数据行列结构：# DIGEST PLATFORM SIZE ENCRYPTION RECIPIENTS；
    加密行 ENCRYPTION/RECIPIENTS 有值（split 后 >=6 段），明文行空列被 split 吃掉（4 段）。
    注意：加密行的加密标识是列值（如 jwe），不含字面 "ENCRYPTION"（表头才有）。
    """
    rows = {}
    for line in layerinfo_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if parts and parts[0].isdigit():
            rows[int(parts[0])] = parts
    bad = [m["layer_index"] for m in manifest["repos"]
           if m["encrypted"] and len(rows.get(m["layer_index"], [])) < 6]
    if bad:
        raise RuntimeError("红线拦截：private 层未加密 %s，禁止推送公开镜像" % bad)


def _repunch_tag(args, image_ref, tok, want_digest=None):
    """F-73：ctr-enc push 的 by-tag manifest PUT 不可靠（zeek 桶 2026-12-06 连续
    7 轮静默短路：blobs 上传 complete+push exit 0，但 tag 未落 registry、packages
    API 无 version 注册；而 ghcr 的 HEAD/GET 对 push 端又有缓存假绿 200）——
    预判验证全部不可信，改确定性自愈：无条件 content get raw → PUT by tag →
    GET 复核 digest。PUT 幂等无害（12 个健康桶同样走此路径）。
    返回 "repunched"；registry 异常或补绑失败一律 raise（CI 红）。
    """
    import urllib.request
    # D4 单一来源：pool 镜像恒发往 manifests 仓（owner/manifests）——
    # 旧 rsplit 解析 image_ref 会丢仓段（ghcr.io/<owner>/manifests:tag → ghcr.io/<owner>）→ 400
    repo = _manifest_repo_path()
    tag = image_ref.rsplit(":", 1)[1]
    reg_tok = _ghcr_api_token(tok, repo)
    base = "%s/v2/%s/manifests/%s" % (GHCR_BASE, repo, tag)
    # ghcr 内容协商：不带 Accept 的 manifests 请求直接 400（手工补绑实证）
    accept = ", ".join([
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.index.v1+json"])
    # F-70：期望 digest 多级锚定——①push 输出 digest 行（标准 ctr）②images ls -q
    # 的 ref@digest 行（imgcrypt fork 无 digest 行；--format 模板在 fork exit 1 不可用）。
    want = want_digest
    if not (want or "").startswith("sha256:"):
        try:
            rows = (_plain_ctr(args, ["images", "ls", "name==" + image_ref],
                               capture=True) or "").splitlines()
        except RuntimeError:
            rows = []  # F-70：fork 的 images ls 整体不可用（POOL_CTR_BIN 未配/失败）
        for line in rows:
            for tk in line.split():
                # 表头（REF TYPE DIGEST ...）无 sha256 token，自动跳过
                if tk.startswith("sha256:") and len(tk) == 71:
                    want = tk
                    break
            if (want or "").startswith("sha256:"):
                break
    if not (want or "").startswith("sha256:"):
        raise RuntimeError("F-67 补绑失败：无法锚定 manifest digest（push 无 digest 行且 ls -q 空）")

    def _get_digest():
        # F-72：验证必须用 GET——ghcr 对部分包的 HEAD 返回缓存假绿（HEAD 200+新
        # digest 但 GET/pull 404，zeek 桶 2026-12-06 实证）。GET 4KB manifest 换真值。
        # F-73：GET 仍有缓存假绿（runner 端 GET 200+digest 一致但 docker pull 404），
        # 仅作 PUT 后复核，不作跳过 PUT 的依据。
        with urllib.request.urlopen(urllib.request.Request(
                base, headers={"Authorization": "Bearer %s" % reg_tok, "Accept": accept},
                method="GET"), timeout=30) as resp:
            return resp.headers.get("Docker-Content-Digest") or ""

    # F-73 确定性自愈：跳过预判，无条件 PUT
    raw = ctr_enc(args, ["content", "get", want], capture=True)
    if not raw:
        raise RuntimeError("F-67 补绑失败：content get %s 为空" % want)
    raw_bytes = raw.encode() if isinstance(raw, str) else raw
    body_json = json.loads(raw_bytes) or {}
    media = body_json.get("mediaType")
    if not media:
        # F-77：OCI manifest/index 合法省略 mediaType 字段（由 Content-Type 承载），
        # 盲 fallback docker v2 会让 Content-Type 与 body 结构不符 → MANIFEST_INVALID。
        if "manifests" in body_json:
            media = "application/vnd.oci.image.index.v1+json"
        elif any(str(l.get("mediaType", "")).startswith("application/vnd.oci.")
                 for l in body_json.get("layers") or []) \
                or str((body_json.get("config") or {}).get("mediaType", "")).startswith("application/vnd.oci."):
            media = "application/vnd.oci.image.manifest.v1+json"
        else:
            media = "application/vnd.docker.distribution.manifest.v2+json"
    put = urllib.request.Request(
        base, data=raw_bytes, method="PUT",
        headers={"Authorization": "Bearer %s" % reg_tok, "Content-Type": media})
    try:
        with urllib.request.urlopen(put, timeout=60) as resp:
            if resp.status not in (200, 201):
                raise RuntimeError("F-73 补绑失败：PUT %s → HTTP %s" % (tag, resp.status))
    except urllib.error.HTTPError as e:
        # F-77：400/4xx 必须带出 ghcr 错误体（MANIFEST_BLOB_UNKNOWN 等），否则只有一行 400 无法排障
        body = ""
        try:
            body = e.read().decode(errors="replace")[:300]
        except Exception:
            pass
        raise RuntimeError("F-77 补绑 PUT %s → HTTP %s：%s（media=%s raw=%dB）"
                           % (tag, e.code, body, media, len(raw_bytes))) from e
    # F-69d：PUT 后复核 digest 真实一致（幽灵绑定/内容协商竞态兜底）
    got = _get_digest()
    if got != want:
        raise RuntimeError("F-73 补绑复核失败：PUT 后 registry=%s 期望=%s（tag=%s）"
                           % (got[:26], want[:26], tag))
    return "repunched"


def _plain_ctr_cmd(args):
    """F-80n：标准 ctr 命令列表版（_plain_ctr 的 capture 形态复用同一 socket）。"""
    plain = os.environ.get("POOL_CTR_BIN")
    if plain:
        return [plain, "-a", args.address, "--namespace", "pool"]
    return [os.environ.get("POOL_CTRENC_BIN", "ctr-enc"), "-a", args.address,
            "--namespace", "pool"]


def _repunch_raw(args, image_ref):
    """F-80n：取 manifest 原始字节（containerd content store 按 digest 读）。"""
    ref_tag = image_ref.rsplit("/", 1)[-1]
    ls = _plain_ctr(args, ["images", "ls", "name==%s" % image_ref], capture=True)
    m = re.search(r"sha256:[0-9a-f]{64}", ls or "")
    if not m:
        raise RuntimeError("F-80n 锚定 %s 失败（images ls 无 digest）" % ref_tag)
    raw = ctr_enc(args, ["content", "get", m.group(0)], capture=True)
    if not raw:
        raise RuntimeError("F-80n content get manifest 为空（%s）" % ref_tag)
    return raw


def _blob_backfill(args, tok, repo_path, ref):
    """F-80n：push 后对 manifest 声明的 blobs 逐个 HEAD 校验，缺失的从本地
    containerd content 取 raw，走 ghcr blob upload API（POST init + PUT ?digest=）
    回填并复核。根因：ctr-enc push 对大 blob 静默丢失而 manifest PUT 成功
    （BLOB_UNKNOWN 实锤：private 桶 246MB enc 层 40 个仓批量缺失）。
    任一 blob 回填后仍缺失 → raise（CI 红）。"""
    reg_tok = _ghcr_api_token(tok, repo_path)
    base = GHCR_BASE + "/v2/%s" % repo_path
    raw = _repunch_raw(args, image_ref=ref)
    man = json.loads(raw)
    objs = [man.get("config")] + list(man.get("layers") or [])
    missing = 0
    for obj in objs:
        if not obj:
            continue
        digest, size = obj.get("digest"), int(obj.get("size") or 0)
        if not digest:
            continue
        head = urllib.request.Request(base + "/blobs/" + digest, method="HEAD",
                                      headers={"Authorization": "Bearer %s" % reg_tok})
        try:
            with urllib.request.urlopen(head, timeout=30) as resp:
                if resp.status == 200:
                    continue
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        except (urllib.error.URLError, OSError) as exc:
            raise RuntimeError("F-80n blob HEAD %s 失败：%s" % (digest[:26], exc))
        # 404 → 回填：ctr-enc content get 取 raw → upload API
        blob_path = Path(args.ctx) / "blob-backfill.bin"
        got = subprocess.run(_plain_ctr_cmd(args) + ["content", "get", digest],
                             capture=True)
        if got.returncode != 0 or not got.stdout:
            raise RuntimeError("F-80n content get %s 失败 rc=%d（本地 content 缺失）"
                               % (digest[:26], got.returncode))
        blob_path.write_bytes(got.stdout)
        if len(got.stdout) != size:
            raise RuntimeError("F-80n content get %s 大小不符 %d != %s"
                               % (digest[:26], len(got.stdout), size))
        init = urllib.request.Request(base + "/blobs/uploads/", method="POST",
                                      headers={"Authorization": "Bearer %s" % reg_tok})
        with urllib.request.urlopen(init, timeout=60) as resp:
            loc = resp.headers.get("Location")
            if not loc:
                raise RuntimeError("F-80n upload init 无 Location（%s）" % digest[:26])
        if loc.startswith("/"):
            loc = GHCR_BASE + loc
        sep = "&" if "?" in loc else "?"
        put = urllib.request.Request(
            "%s%sdigest=%s" % (loc, sep, urllib.parse.quote(digest, safe="")),
            method="PUT", data=got.stdout,
            headers={"Authorization": "Bearer %s" % reg_tok,
                     "Content-Type": "application/octet-stream",
                     "Content-Length": str(len(got.stdout))})
        with urllib.request.urlopen(put, timeout=900) as resp:
            if resp.status not in (200, 201, 202):
                raise RuntimeError("F-80n blob PUT %s → HTTP %s" % (digest[:26], resp.status))
        with urllib.request.urlopen(urllib.request.Request(
                base + "/blobs/" + digest, method="HEAD",
                headers={"Authorization": "Bearer %s" % reg_tok}), timeout=30) as resp:
            if resp.status != 200:
                raise RuntimeError("F-80n blob 回填复核失败 %s → HTTP %s" % (digest[:26], resp.status))
        missing += 1
        print("BLOB_BACKFILL %s（%d MiB）" % (digest[:30], size >> 20), flush=True)
        blob_path.unlink(missing_ok=True)
    print("BLOB_VERIFY %s：声明 %d，回填 %d"
          % (ref.rsplit("/", 1)[-1], len(objs), missing), flush=True)
    if missing:
        print("WARN F-80n：检测到 ctr-enc push 静默丢 blob %d 个（已回填）" % missing, flush=True)


def _docker_pull_verify(tok, repo_path, tag):
    """F-73 消费者终验：ghcr 的 HEAD/GET/packages API 三面均有缓存假绿或残缺
    视图，唯一权威判据=docker pull（runner 上有 docker daemon，工作流本就使用）。
    失败 raise（CI 红）。tag 取 ref 末段（stable 可能是完整引用或裸 tag 名）。"""
    import subprocess
    full_ref = "ghcr.io/%s:%s" % (repo_path, tag.rsplit(":", 1)[-1])
    login = subprocess.run(
        ["docker", "login", "ghcr.io", "-u", OWNER, "--password-stdin"],
        input=tok.encode(), capture_output=True)
    if login.returncode != 0:
        raise RuntimeError("F-73 docker login 失败：%s"
                           % (login.stderr or login.stdout).decode(errors="replace")[-200:])
    p = subprocess.run(["docker", "pull", full_ref], capture_output=True)
    if p.returncode != 0:
        raise RuntimeError("F-73 pull 终验失败 %s：%s" % (
            full_ref, (p.stderr or p.stdout or b"").decode(errors="replace")[-200:]))
    print("PULL_VERIFY %s OK" % full_ref)


def stage_push(args, image, stable=None):
    info = ctr_enc(args, ["images", "layerinfo", "--platform", "linux/amd64", image], capture=True)
    print("--- layerinfo（红线审计）---\n%s" % (info or "(空)"), flush=True)
    ctx = Path(args.ctx) / args.group
    man = json.loads((ctx / "pools-manifest.json").read_text(encoding="utf-8"))
    redline_check(info, man)
    tok = gh_pat()
    push_out = ctr_enc(args, ["images", "push", "--platform", "linux/amd64",
                              "--user", OWNER + ":%s" % tok, image], capture=True)
    tail = (push_out or "").strip().splitlines()[-3:]
    print("PUSH_TAIL %s" % " | ".join(tail))
    # ctr push 的 progress 行格式：manifest sha256:xxx: done（docker 的 digest: 行 fork 不打）
    m = (re.search(r"digest:\s*(sha256:[0-9a-f]{64})", push_out or "")
         or re.search(r"\bmanifest\s+(sha256:[0-9a-f]{64})", push_out or ""))
    # F-70：fork 无 digest 行时交由 _repunch_tag 多级锚定（ls -q ref@digest）
    want = m.group(1) if m else None
    note = _repunch_tag(args, image, tok, want_digest=want)
    print("TAG_BIND %s %s" % (image, note))
    # F-80n：ctr-enc push 大 blob 静默丢失（BLOB_UNKNOWN 实锤）——manifest 声明的
    # blobs 逐个 HEAD，缺则从本地 content 经 upload API 回填（含 meta/enc 全部层）
    _blob_backfill(args, tok, _manifest_repo_path(), image)
    if stable:
        def ce(_args, cmd, capture=False):
            return ctr_enc(args, cmd, capture=capture)

        sync_stable(ce, image, stable, user=OWNER + ":%s" % tok)
        note2 = _repunch_tag(args, stable, tok, want_digest=want)
        print("TAG_BIND %s %s" % (stable, note2))
    # F-73：消费者视角终验（日期 tag 为主；stable 缺省时仅验 push tag）
    repo_path = _manifest_repo_path()
    _docker_pull_verify(tok, repo_path, image.rsplit(":", 1)[1])
    if stable:
        _docker_pull_verify(tok, repo_path, stable)
    # v2 方案 B：构建期采集压缩体积（config+layers 口径）→ SIZE_OK 行供 CI 落 pool-stats.json
    # manifest API 需 registry token（PAT 直传 403——run 48600243639 实证），先做 token 交换
    try:
        reg_tok = _ghcr_api_token(tok, repo_path)
        size_b = manifest_size(reg_tok, repo_path, image.rsplit(":", 1)[1])
        print("SIZE_OK %s %d" % (args.group, size_b), flush=True)
    except Exception as e:  # 体积采集失败不阻断发布（菜单显示「未知」兜底）
        print("SIZE_SKIP %s：%s" % (args.group, e), flush=True)
    print("PUSH_OK %s" % image)




def stage_meta(args, entries, image, meta_image=None, meta_stable=None):
    """加密层 payload -> payloads/*.bin -> meta 明文镜像 -> docker push（双 tag）。"""
    if ":" not in image.rsplit("/", 1)[-1]:
        raise RuntimeError("image 必须带 tag：%s" % image)
    image_repo = image.rsplit(":", 1)[0].replace("https://", "")
    name_only = image_repo.split("/", 1)[1]
    ref = image.rsplit(":", 1)[1]
    tok = _ghcr_token(name_only)[0]  # restore 版返回 (token, source)
    man = _http_json(GHCR_BASE + "/v2/%s/manifests/%s" % (name_only, ref), tok)
    ctx = Path(args.ctx) / args.group
    payloads = ctx / "payloads"
    payloads.mkdir(exist_ok=True)
    jwe_layers = [l for l in man.get("layers", [])
                  if any("enc.keys.jwe" in k for k in (l.get("annotations") or {}))]
    if not jwe_layers:
        raise RuntimeError("ghcr manifest 中未见加密层（annotations 缺失）")
    for l in jwe_layers:
        out = payloads / ("%s.bin" % l["digest"].split(":")[1][:12])
        # genpayload 依赖 imgcrypt/typeurl 包：go run 的模块解析基于 CWD，
        # 必须在含 go.mod 的 imgcrypt 源码树内执行（GENPAYLOAD_DIR=树根）。
        gen_dir = os.environ.get("GENPAYLOAD_DIR")
        if gen_dir:
            go_file, go_cwd = str(Path(gen_dir) / "genpayload_ci.go"), gen_dir
        else:
            go_file = str(Path(__file__).resolve().parent / "pool-tools" / "genpayload")
            go_cwd = None
        djson = payloads / ("d-%s.json" % l["digest"].split(":")[1][:12])
        djson.write_text(json.dumps(l), encoding="utf-8")
        # go run 的 CWD 在 imgcrypt 树内，descriptor/out 必须传绝对路径
        sh(["go", "run", go_file, "--descriptor", str(djson.resolve()),
            "--out", str(out.resolve())],
           env={"GOPROXY": os.environ.get("GOPROXY", GOPROXY)},  # C2：默认取 config，env 可覆写
           cwd=go_cwd)
    mlines = ["FROM scratch", "COPY payloads/ payloads/"]
    (ctx / "Dockerfile.meta").write_text("\n".join(mlines) + "\n", encoding="utf-8")
    if meta_image is None:
        meta_image = image + "-meta"
    sh(["docker", "build",
        "--provenance=false", "--sbom=false",
        "-t", meta_image, "-f", str(ctx / "Dockerfile.meta"), str(ctx)])
    sh(["docker", "push", meta_image])
    if meta_stable:
        sh(["docker", "tag", meta_image, meta_stable])
        sh(["docker", "push", meta_stable])
    print("META_OK %s（payloads=%d）" % (meta_image, len(jwe_layers)))


# ---------------------------------------------------------------- main

# ---- M17 单一 manifests 镜像与「类型+日期」双 tag ------------------------

DEFAULT_TAG = time.strftime("%Y%m%d-%H%M")  # 分钟级（v2 方案：命名到分钟，keep=3）


def tags_for(group, date_tag):
    """组与分钟 tag -> 四引用（池日期/池固定/载荷日期/载荷固定）。

    固定 tag 始终指向该类型最新成功构建（同 digest 多引用）。
    """
    base = IMAGE_REPO
    return {
        "pool_date": "%s:%s-%s" % (base, group, date_tag),
        "pool_stable": "%s:%s" % (base, group),
        "meta_date": "%s:%s-meta-%s" % (base, group, date_tag),
        "meta_stable": "%s:%s-meta" % (base, group),
    }


def resolve_refs(refs, tag):
    """B21/R06：ci 临时 tag 不覆盖生产固定 tag。

    ci 产物用临时 JWE 公钥加密（pool-e2e full）——若同步到 rolling tag，
    生产私钥将无法解密被污染的固定 tag（20261207 private 实证：
    rolling private 被 ci794139 临时产物覆盖、private-meta 缺失，消费端全量 404）。
    """
    if str(tag).startswith("ci"):
        print("B21/R06：ci 临时 tag %s——跳过固定 tag 同步（pool_stable/meta_stable 不覆盖）" % tag)
        return dict(refs, pool_stable=None, meta_stable=None)
    return refs


def tags_to_prune(all_tags, group, keep=3):
    """保留策略（v2 分钟级）：固定 tag 永不删；每组保留最近 keep 个分钟 tag。

    tag 双格式：
      - 现行 `<group>[-meta]-<YYYYMMDD-HHMM>`：按时间降序保留最近 keep 个，其余删；
      - 遗留 `<group>[-meta]-<YYYYMMDD>`（v1 日期 tag）：一律列入待删（v2 切换一次性清理，
        信息已由固定 tag + 分钟 tag 承载）。
    不属于该组、无日期后缀的 tag（如 :kit、ci 临时 tag）一律不动。
    """
    rx_new = re.compile(r"^(%s)(-meta)?-(\d{8}-\d{4})$" % re.escape(group))
    rx_old = re.compile(r"^(%s)(-meta)?-(\d{8})$" % re.escape(group))
    dated = sorted({rx_new.match(t).group(3) for t in all_tags if rx_new.match(t)},
                   reverse=True)
    stale = set(dated[keep:])
    return sorted(t for t in all_tags
                  if (m := rx_new.match(t)) and m.group(3) in stale
                  or rx_old.match(t))


def manifest_size(tok, repo_path, ref):
    """镜像压缩体积（registry 权威口径）：manifest（含 index 展开子清单）
    config+layers 尺寸求和（字节）。用于构建期采集体积 → pool-stats.json。"""
    man = _http_json(GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, ref), tok)
    total = 0
    children = man.get("manifests") or []
    if children:
        for c in children:
            total += c.get("size", 0)  # index 条目自身尺寸
            sub = _http_json(GHCR_BASE + "/v2/%s/manifests/%s"
                             % (repo_path, c["digest"]), tok)
            total += sum(l.get("size", 0) for l in sub.get("layers", []))
            total += sub.get("config", {}).get("size", 0)
    else:
        total = sum(l.get("size", 0) for l in man.get("layers", []))
        if man.get("config", {}).get("size"):
            total += man["config"]["size"]
    return total


def sync_stable(ctr_enc_fn, image, stable, user=None):
    """把日期 tag 引用复制为固定 tag 并推送（同 digest，registry 侧秒级）。"""
    ctr_enc_fn(None, ["images", "tag", image, stable])
    push_cmd = ["images", "push", "--platform", "linux/amd64"]
    if user:
        push_cmd += ["--user", user]
    ctr_enc_fn(None, push_cmd + [stable])


STAGES = ["fetch", "build", "encrypt", "push", "meta"]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # B1/B2：构建维度由 group 迁到 image（D6 组与镜像解耦）。--group 保留至 B2 切 CI 后删除。
    p.add_argument("--group", default=None)
    p.add_argument("--image", default=None, help="B1：按 image 列分桶构建（优先于 --group）")
    p.add_argument("--snapshot", default=SNAPSHOT_PATH)
    p.add_argument("--ctx", default=BUILD_CTX)
    p.add_argument("--tag", default=DEFAULT_TAG, help="日期 tag（缺省 UTC 当日）")
    p.add_argument("--jwe-pub", default=JWE_PUBLIC_KEY)
    p.add_argument("--stage", default="all", help=",".join(STAGES) + " 或 all")
    p.add_argument("--ctr-enc", default=CTR_ENC)
    p.add_argument("--address", default=CONTAINERD_SOCKET)
    args = p.parse_args(argv)
    if not args.image and not args.group:
        p.error("必须指定 --image 或 --group（B1 起推荐 --image）")

    dim = args.image or args.group  # tag 维度名（image 模式下 = image 名）
    # B1/B2：所有 stage 的 ctx 子目录与 tag 维度统一用 dim（image 名），
    # 避免 image 模式下 args.group=None 导致 out/pool/None。
    args.group = dim
    if args.image:
        # B1/D6：按 image 列分桶；同 origin 多行只打一份 tar（多 path 记 dup_paths）。
        entries, _dup_paths = load_image(args.snapshot, args.image)
    else:
        entries, _ = load_group(args.snapshot, args.group)
    # B20/R08：构建侧不再自动拆桶（D7 退役）——桶超阈值只告警，由人工决定是否拆；
    # big-* 例外桶只允许 1 仓（单仓超上限的人工隔离桶）。
    assert_big_bucket(dim, entries)
    if not entries and args.stage in ("all", "fetch", "build"):
        raise RuntimeError("%s %s 无条目" % ("image" if args.image else "组", dim))
    refs = resolve_refs(tags_for(dim, args.tag), args.tag)
    image = refs["pool_date"]
    stages = STAGES if args.stage == "all" else [s.strip() for s in args.stage.split(",")]
    for s in stages:
        if s not in STAGES:
            p.error("未知阶段 %s" % s)

    for s in stages:
        if s == "fetch":
            heads, skipped, fetched = stage_fetch(args, entries)
            entries = fetched  # 降级跳过的仓不进后续 build/encrypt/push
            # B20/R08：桶体积实测告警（仅告警，不阻断、不自动拆桶）。
            _total_mb = sum(float(e.get("size_mb") or 0) for e in entries)
            if _total_mb > IMAGE_SPLIT_GB * 1024:
                print("  警告[B20/R08] 桶 %s 实测 %.2fGB 超过告警阈值 %.0fGB——"
                      "构建继续；如需拆桶请在 Excel image 列人工指定"
                      % (dim, _total_mb / 1024.0, IMAGE_SPLIT_GB), file=sys.stderr)
            else:
                print("  桶体积 %s 实测 %.2fGB（阈值 %.0fGB）"
                      % (dim, _total_mb / 1024.0, IMAGE_SPLIT_GB))
        elif s == "build":
            stage_build(args, entries, image)
        elif s == "encrypt":
            stage_encrypt(args, entries, image)
        elif s == "push":
            stage_push(args, image, refs["pool_stable"])
        elif s == "meta":
            # B12/P0-2：has_encrypted 为唯一判据——build 阶段已写入 pools-manifest.json，
            # 这里从清单读取，杜绝第二套 any(encrypted) 口径漂移；清单缺失时按 entries 兜底。
            _pm_path = Path(args.ctx) / args.group / "pools-manifest.json"
            if _pm_path.is_file():
                _has_enc = bool(json.loads(_pm_path.read_text(encoding="utf-8")).get("has_encrypted"))
            else:
                _has_enc = any(e.get("encrypted") for e in entries)
            if _has_enc:
                stage_meta(args, entries, image, refs["meta_date"], refs["meta_stable"])
            else:
                print("META_SKIP %s：纯明文组（has_encrypted=false，零 private 仓）无 payload 可分发，不产 -meta tag" % args.group)
    print("POOL_BUILD_DONE %s" % ",".join(stages))


# ---- M18 ghcr 日期 tag 自动清理（保留策略落地）--------------------------

def _manifest_repo_path():
    """registry API 的 repo 路径参数（owner/manifests，无 host）；D4 单一来源 IMAGE_REPO。"""
    return IMAGE_REPO.split("/", 1)[1]  # ghcr.io/<owner>/manifests → <owner>/manifests


def _ghcr_api_token(pat, repo):
    """交换带 push scope 的 registry token（DELETE manifest 需要）。"""
    basic = base64.b64encode((OWNER + ":%s" % pat).encode()).decode()
    req = urllib.request.Request(
        "%s/token?service=ghcr.io&scope=repository:%s:pull,push" % (GHCR_BASE, repo),
        headers={"Authorization": "Basic %s" % basic})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)["token"]


def inject_purpose(entry, purpose):
    """M23/SC-M23-07：pools-manifest 条目注入用途说明（数据源=Excel snapshot purpose 列）。"""
    entry = dict(entry)
    entry["purpose"] = purpose or ""
    return entry


def extra_stale_tags(all_tags, keep=3):
    """prune 扩展（M21/审计 M1）：大仓独立镜像（*-big-<date/分钟>）与消费套件
    （kit/git-<date|分钟>）的版本 tag 超过最近 keep 个的删除；固定 tag（*-big / kit / git）
    与组池 tag 不动。v2 迁移：kit/git/testenv 并入 manifests 包（GUIDE-image-governance §3），
    git 纳入 keep 策略；testenv 内容指纹 tag（hex12 非日期）天然不匹配，永不在删。"""
    buckets = {}
    for t in all_tags:
        m = re.search(r"-(\d{8}-\d{4}|\d{8})$", t)
        if not m:
            continue  # 固定 tag / 内容指纹（如 testenv-<hash12>）/ 组池固定名
        stem = t[: m.start()]
        if stem.endswith("-big") or stem in ("kit", "git", "kit-full"):
            buckets.setdefault(stem, []).append(m.group(1))
    stale = []
    for stem, vers in sorted(buckets.items()):
        # 分钟 tag 与遗留日期 tag 混存时按字典序统一排序即可正确保新去旧
        for v in sorted(vers)[:max(len(vers) - keep, 0)]:
            stale.append("%s-%s" % (stem, v))
    return stale


def prune_stale_tags(group, keep=3, pat=None, repo=None):
    """列 manifests 包 tags，删除该组超出最近 keep 个日期的 tag（固定 tag 不动）。"""
    repo = repo or _manifest_repo_path()  # D4：owner/manifests 单一来源 IMAGE_REPO
    tok = _ghcr_api_token(pat or gh_pat(), repo)
    req = urllib.request.Request(
        "%s/v2/%s/tags/list" % (GHCR_BASE, repo),
        headers={"Authorization": "Bearer %s" % tok})
    with urllib.request.urlopen(req, timeout=30) as resp:
        all_tags = json.load(resp).get("tags", [])
    stale = tags_to_prune(all_tags, group, keep=keep)
    if not stale:
        print("PRUNE_OK %s：无可清理（保留固定+最近 %d 个日期 tag）" % (group, keep))
        return []
    deleted = []
    for tag in stale:
        try:
            head = urllib.request.Request(
                "%s/v2/%s/manifests/%s" % (GHCR_BASE, repo, tag),
                headers={"Authorization": "Bearer %s" % tok,
                         "Accept": "application/vnd.oci.image.manifest.v1+json, "
                                   "application/vnd.oci.image.index.v1+json"})
            with urllib.request.urlopen(head, timeout=30) as resp:
                digest = resp.headers.get("Docker-Content-Digest")
            if not digest:
                continue
            dele = urllib.request.Request(
                "%s/v2/%s/manifests/%s" % (GHCR_BASE, repo, digest),
                headers={"Authorization": "Bearer %s" % tok}, method="DELETE")
            urllib.request.urlopen(dele, timeout=30)
            deleted.append(tag)
            print("PRUNED %s (%s)" % (tag, digest[:18]))
        except Exception as exc:  # noqa: BLE001 单 tag 失败不阻断
            print("PRUNE_SKIP %s：%s" % (tag, exc))
    print("PRUNE_OK %s：删除 %d 个过期 tag" % (group, len(deleted)))
    return deleted


# B7-5：旧「大仓独立镜像（浅仓）」实现 big_whitelist/big_tags/big_manifest_entry/
# big_build 已删除——D7 桶拆分（>5GB 摘最大仓、全量克隆）+ D8 禁用浅仓已取代旧语义，
# 且 config.yaml lists.big_repos 一并删除。见 load_group / assert_big_bucket。


def cleanup_after_build(group, keep=3):
    """构建后清理（D3 明文 ctx 不出构建机）：组过期日期 tag prune + ghcr stray extra tag prune。

    M31：workflow 内联版因嵌套括号错位（json.loads 吞 HTTPResponse / print 未闭合）
    连续两轮标红——逻辑收编进本函数，workflow 只留一行调用。
    """
    prune_stale_tags(group, keep=keep)
    import json as _json
    import urllib.request as _rq
    repo = _manifest_repo_path()  # D4：owner/manifests 单一来源 IMAGE_REPO
    tok_q = _rq.urlopen("%s/token?service=ghcr.io&scope=repository:%s:pull" % (GHCR_BASE, repo))
    tok = _json.loads(tok_q.read())["token"]
    req = _rq.Request("%s/v2/%s/tags/list" % (GHCR_BASE, repo),
                      headers={"Authorization": "Bearer " + tok})
    tags = _json.loads(_rq.urlopen(req).read().decode()).get("tags", [])
    print("EXTRA_PRUNE", extra_stale_tags(tags, keep=keep))


def _classify_history(versions, keep=3):
    """F-67：cleanup_history 的纯分类核心（无 IO，SC-B16-11 可单测）。

    返回 (plan, protected_n)：plan=[(描述, version_id)]，protected_n=保护版本数。
    - kit 精确 tag / 裸主 tag（固定名，无日期后缀）→ 保护（消费侧 :latest 语义，
      retured 桶裸名由 cleanup_retired 单独清理）；
    - <组>[-meta]-YYYYMMDD → 按组按日期降序 keep 个日期，窗口外删；
    - 其余（无 tag 残渣）→ 全删。
    """
    dated_re = re.compile(r"^([a-z]+)-(meta-)?(\d{8})$")
    protected, stray, by_group = [], [], {}
    for v in versions:
        tags = ((v.get("metadata") or {}).get("container") or {}).get("tags") or []
        if "kit" in tags:
            protected.append(v)
            continue
        if any(re.fullmatch(r"[a-z][a-z0-9]*", t) for t in tags):
            protected.append(v)
            continue
        hits = [m for m in (dated_re.match(t) for t in tags) if m]
        if hits:
            m = hits[0]
            by_group.setdefault(m.group(1), []).append((m.group(3), v))
        else:
            stray.append((tags or ["<untagged>"], v))

    plan = []
    for g, items in sorted(by_group.items()):
        dates = sorted({d for d, _ in items}, reverse=True)
        stale_dates = set(dates[keep:])
        for d, v in items:
            if d in stale_dates:
                plan.append(("%s-%s" % (g, d), v["id"]))
    for tags, v in stray:
        plan.append(("stray:%s" % ",".join(tags), v["id"]))
    return plan, len(protected)


def cleanup_history(keep=3, dry_run=True, token=None):
    """M32 历史债清理（GitHub packages API——registry v2 删 tag 405 不可删）：

    枚举 manifests 包全部版本并分类：
    - kit 稳定版本：tags 含精确 "kit" → 保护（installer 恒拉 :kit 最新）
    - 组日期版本：tags 形如 <组>-YYYYMMDD / <组>-meta-YYYYMMDD → 按组按日期降序 keep 个日期，
      窗口外的成对版本删除
    - stray：无 tag 或 tag 不成对的版本（测试镜像、un digested 残渣）→ 全删

    dry_run=True 只打印计划不删除。返回删除计划列表 [(tag描述, version_id), ...]。
    凭据仅环境变量 GH_PAT（需要 delete:packages scope）。
    """
    import urllib.error
    import urllib.request
    tok = (token or cred_ghcr_token() or "").strip()
    if not tok:
        raise RuntimeError("环境变量 %s 未设置（packages API 清理需要 delete:packages）" % cred_ghcr_env_name())
    api = "https://api.github.com"
    headers = {"Authorization": "Bearer %s" % tok, "Accept": "application/vnd.github+json"}

    versions, page = [], 1
    while True:
        req = urllib.request.Request(
            api + "/user/packages/container/manifests/versions?per_page=100&page=%d" % page,
            headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp:
            batch = json.load(resp)
        if not batch:
            break
        versions += batch
        page += 1
    print("枚举版本 %d 个（%d 页）" % (len(versions), page - 1))

    plan, protected_n = _classify_history(versions, keep=keep)

    print("保护（kit/裸主 tag 稳定）：%d 个" % protected_n)
    print("计划删除 %d 个版本%s" % (len(plan), "（dry-run，仅打印）" if dry_run else ""))
    for desc, vid in plan[:40]:
        print("  - %s (id=%d)" % (desc, vid))
    if len(plan) > 40:
        print("  … 其余 %d 个略" % (len(plan) - 40))
    if dry_run:
        return plan

    deleted, failed = 0, []
    for desc, vid in plan:
        req = urllib.request.Request(api + "/user/packages/container/manifests/versions/%d" % vid,
                                     method="DELETE", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                if resp.status == 204:
                    deleted += 1
        except urllib.error.HTTPError as e:
            failed.append((desc, vid, e.code))
    print("已删除 %d / %d（失败 %d）" % (deleted, len(plan), len(failed)))
    for desc, vid, code in failed[:10]:
        print("  失败: %s (id=%d) HTTP %d" % (desc, vid, code))
    return plan


if __name__ == "__main__":
    try:
        main()
    except RepoLimitError as e:
        # B20/R08：尺寸约束违规 → rc=10（区别于 rc=2 运行期错误）
        print("FATAL: %s" % e, file=sys.stderr)
        sys.exit(10)
    except RuntimeError as e:
        print("FATAL: %s" % e, file=sys.stderr)
        sys.exit(2)
