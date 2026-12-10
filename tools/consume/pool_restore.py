#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pool_restore.py — 消费侧组镜像还原（manifests 适配，DSN-20261128-017-v1.0）。

用法（消费侧仅需：python3 + ctd-decoder 二进制 + JWE 私钥）：
  python3 tools/pool_restore.py \
    --image ghcr.io/zeek-zhao/manifests:<组> \
    --meta  ghcr.io/zeek-zhao/manifests:<组>-meta \
    --key ~/.secrets/jwe.key --out restore/
  # B7-5：整组还原（选择单位上移到 orchestrator plan；无 --repo/--repos 子集参数）

流程：token 交换（匿名优先；401/403 回退 GH_PAT 仅兜底）→ 主镜像 manifest → 尾层 pools-manifest.json
  → -meta 镜像取 payload.bin（F-19：ctd-decoder 需 fd3 payload）→ 拉加密层 blob
  → ctd-decoder 解密 → tar 解包 → sha256 对账 manifest（RESTORE_OK / RESTORE_FAIL）。
凭证口径（R5）：镜像包匿名可拉，拉取/还原默认**不需要任何 PAT**；private 仓内容已加密，
只需 JWE 私钥解加密层。GH_PAT 回退仅用于包仍 private 的兜底场景（正常公开包匿名拉取不触发）。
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
import base64
import hashlib
import json
import re
import os
import shutil
import socket
import subprocess
import threading
import sys
import tarfile
import tempfile
import time
import urllib.request
import urllib.error
from pathlib import Path

from pool_config import (GHCR_BASE, OWNER, TIMEOUT_TOKEN, TIMEOUT_JSON, TIMEOUT_BLOB, TIMEOUT_SYNC,
                         BACKOFF_SECONDS, RESTORE_JOBS, DECODER as DEFAULT_DECODER, lfs_repos, cred_ghcr_token)

# F-48：urlopen timeout 只管连接建立，body 读取可无限挂死（openharmony 大 blob 实证 20min 零进度）——
# 全局 socket 超时让 read idle 120s 抛 timeout，交由 _restore_one 指数退避重试链接住
socket.setdefaulttimeout(120)


def http_json(url, token=None, accept=(
        "application/vnd.oci.image.index.v1+json, "
        "application/vnd.oci.image.manifest.v1+json, "
        "application/vnd.docker.distribution.manifest.v2+json, "
        "application/vnd.docker.distribution.manifest.list.v2+json")):
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", "Bearer %s" % token)
    req.add_header("Accept", accept)
    with urllib.request.urlopen(req, timeout=TIMEOUT_JSON) as resp:
        return json.load(resp)


def _registry_token(token_url):
    """标准 registry token 交换：401 时按 WWW-Authenticate realm 重试（M23 mirror 通道）。"""
    try:
        with urllib.request.urlopen(token_url, timeout=TIMEOUT_TOKEN) as resp:
            data = json.load(resp)
            return data.get("token") or data.get("access_token", ""), "anonymous"
    except urllib.error.HTTPError as e:
        query = token_url.split("?", 1)[1] if "?" in token_url else ""
        fallbacks = []
        if e.code == 401:  # 标准 realm 发现（WWW-Authenticate: Bearer realm="…"）
            realm_hdr = (e.headers or {}).get("WWW-Authenticate", "")
            m = re.search(r'realm="([^"]+)"', realm_hdr)
            if m:
                sep = "&" if "?" in m.group(1) else "?"
                fallbacks.append(m.group(1) + sep + "scope=" + urllib.parse.quote(
                    token_url.split("scope=")[1].split("&")[0], safe=""))
        elif e.code == 403:  # daocloud 约定：token 端点在 /auth/token
            fallbacks.append(GHCR_BASE + "/auth/token" + ("?" + query if query else ""))
        for fallback_url in fallbacks:
            try:
                with urllib.request.urlopen(fallback_url, timeout=TIMEOUT_TOKEN) as resp:
                    data = json.load(resp)
                    return data.get("token") or data.get("access_token", ""), "mirror"
            except urllib.error.HTTPError:
                continue
        raise


def ghcr_token(image_repo):
    """匿名 token 优先（ghcr 直连或 mirror=GHCR_BASE）；mirror realm 发现。
    GH_PAT 回退仅兜底：正常公开包匿名拉取不触发；仅当 401/403（包仍 private）且
    注入了 GH_PAT 时才走 PAT。还原流程默认不要求 PAT（R5）。"""
    url = GHCR_BASE + "/token?service=ghcr.io&scope=repository:%s:pull" % image_repo
    try:
        return _registry_token(url)
    except urllib.error.HTTPError as e:
        _pat = cred_ghcr_token()
        if e.code in (401, 403) and _pat:
            basic = base64.b64encode((OWNER + ":%s" % _pat).encode()).decode()
            req = urllib.request.Request(url, headers={"Authorization": "Basic %s" % basic})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)["token"], "pat"
        raise RuntimeError("token 交换失败（HTTP %d）：镜像未公开且未提供 GH_PAT？" % e.code)




def _ghcr_pat_token(repo_path):
    """F-75：PAT（GH_PAT env）Basic 交换 ghcr pull token；无 PAT 返回 (None, "none")。
    私有 package 的 manifest/blob 匿名 token 无拉取权，必须 PAT 优先。"""
    pat = (os.environ.get("GH_PAT") or "").strip()
    if not pat:
        return None, "none"
    import base64
    req = urllib.request.Request(
        GHCR_BASE + "/token?service=ghcr.io&scope=repository:%s:pull" % repo_path)
    req.add_header("Authorization", "Basic "
                   + base64.b64encode(("x-access-token:%s" % pat).encode()).decode())
    with urllib.request.urlopen(req, timeout=TIMEOUT_JSON) as resp:
        return json.load(resp).get("token", ""), "pat"


def _pull_token(repo_path):
    """F-75 统一入口：PAT 优先（私有桶），匿名兜底（纯公开桶离线场景）。"""
    tok, mode = _ghcr_pat_token(repo_path)
    if tok:
        return tok, mode
    return ghcr_token(repo_path)

def http_blob(url, token, dest, resume=True, _retry=3, label=""):
    """blob 下载（M32 断点续传）：dest.part 存在 → Range: bytes=<size>- 续传（206 追加）；
    服务端不支持 Range（200 全量）→ 回退重头写；完成后原子 rename 到 dest。
    下载中断留下的 .part 是续传起点；解密/对账失败说明 part 内容可疑，重试前应清 part。

    B10-1/P0：part.replace() 在并发/外部清理下可能抛 FileNotFoundError（另一线程已
    rename 或 part 被清）——兜底重下一次，绝不把该异常直接抛成 traceback。

    B17/P1-2：下载进度到 stderr（每 64MiB 或收到 Content-Length 时按 25% 步进），
    label=仓库名（进度行可读）；续传时 offset 计入百分比。

    B17/F-80k：网络类异常（URLError/DNS/SSL/Errno 9/超时）指数退避重试（默认 3 次），
    .part 保留作续传起点（ghcr 支持 Range，M32 实测）；part 若因异常中断损坏，
    解密层魔数校验兜底清 part 重下（_restore_one except 分支）。
    """
    dest = Path(dest)
    part = dest.with_suffix(dest.suffix + ".part")
    # B13/P0：实测 ghcr 对「不带 Accept 头」的 blob GET 走 CDN 慢路径稳定读超时
    # （带 Accept: application/octet-stream 则 200/0.5s）——这是 B12 卡整轮的真根因，非纯网络 502。
    headers = {"Authorization": "Bearer %s" % token, "Accept": "application/octet-stream"}
    offset = 0
    if resume and part.exists():
        offset = part.stat().st_size
        headers["Range"] = "bytes=%d-" % offset
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_BLOB) as resp:
            if offset and resp.status == 206:
                mode = "ab"  # 续传：从 part 末尾追加
            else:
                mode = "wb"  # 200 全量（或不支持 Range）回退重头
            total = offset + int(resp.headers.get("Content-Length") or 0)
            done = offset
            _next_mark = 0
            with open(part, mode) as fh:
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
                    done += len(chunk)
                    # B17/P1-2：进度行——大 blob（>64MiB）按 64MiB 步进，小 blob 静默（防刷屏）
                    if total > (64 << 20) and done - _next_mark >= (64 << 20):
                        _next_mark = done
                        print("DL %s %d%%（%dMiB/%dMiB）"
                              % (label or dest.name, done * 100 // max(total, 1),
                                 done >> 20, total >> 20), file=sys.stderr, flush=True)
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError, ValueError) as exc:
        # F-80k：full 组合（64 仓/1010MB/8 线程）实测网络抖动形态——DNS -3、SSL
        # RECORD_LAYER_FAILURE、[Errno 9] Bad file descriptor 共 20+ 仓一轮失败。
        # part 保留=Range 续传起点；指数退避 2/4/8s。
        if _retry > 0:
            wait_s = 2 ** (4 - _retry)
            # F-80m：最后一搏（_retry==1）清 part 干净全量重下——Range 续传在大
            # blob + 网络中断场景存在错位风险（续传后解密「tar 魔数缺失」实锤）。
            fresh = _retry <= 1
            if fresh and part.exists():
                try:
                    if part.is_dir():
                        shutil.rmtree(part, ignore_errors=True)
                    else:
                        part.unlink()
                except OSError:
                    pass
            print("RETRY %s %ds 后重试（%d/%d%s）：%s"
                  % (label or dest.name, wait_s, 4 - _retry, 3,
                     "，清缓存全量" if fresh else "，续传", exc),
                  file=sys.stderr, flush=True)
            time.sleep(wait_s)
            return http_blob(url, token, dest, resume=not fresh,
                             _retry=_retry - 1, label=label)
        raise
    # F-80l：提前 EOF/CDN 截断——resp.read 提前返回空被当正常结束，partial blob
    # 直接解密产出随机字节 tar（41 私有仓「tar 魔数缺失」实锤：2.5 分钟"完成"1010MB
    # 不可能，下载实为截断）。完整性断言：total 已知且 done<total → 续传重试。
    if total and done < total:
        if _retry > 0:
            wait_s = 2 ** (4 - _retry)
            print("RETRY %s 不完整 %d/%d MiB，%ds 后续传（%d/%d）"
                  % (label or dest.name, done >> 20, total >> 20,
                     wait_s, 4 - _retry, 3), file=sys.stderr, flush=True)
            time.sleep(wait_s)
            return http_blob(url, token, dest, resume=True,
                             _retry=_retry - 1, label=label)
        raise RuntimeError("blob 不完整（重试耗尽）: %d/%d 字节 %s"
                           % (done, total, dest))
    try:
        part.replace(dest)
    except FileNotFoundError:
        # B10-1/P0：目标已由并发线程 rename 完成 → 视为成功；否则清 part 重下一次。
        if dest.is_file():
            return
        if part.exists():
            try:
                part.unlink()
            except OSError:
                pass
        if _retry > 0:
            http_blob(url, token, dest, resume=False, _retry=_retry - 1, label=label)
        else:
            raise RuntimeError("blob 落盘失败（rename 重试后仍缺）: %s" % dest)


_DECODE_LOCK = threading.Lock()  # F-81c：decode 串行化（dup2 到 fd3 的竞态窗口）
# F-81e：fd3 进程级常驻——进程启动即占住 fd3（/dev/null），decode 用 dup2 覆盖、用毕恢复，
# 永不 close(3)。close(3) 会让 fd 编号复用误伤并发线程刚 open 的 fd（runner 实锤
# Errno 9 RETRY/tarfile.next Errno 9/IsADirectoryError 三连）。
_DEVNULL3 = os.open(os.devnull, os.O_RDONLY)
if _DEVNULL3 != 3:
    os.dup2(_DEVNULL3, 3)
    os.close(_DEVNULL3)


def decode_layer(decoder, key_file, enc_blob, payload_bin, out_tar, work):
    """ctd-decoder：密文走 stdin，payload 走 fd3（imgcrypt main_unix.go payloadFD=3）。

    B3.6：解密目录 umask 0700（私钥副本不允许 group/other 可读）；缺 key 与错 key 分别报错。
    """
    # B3.6：缺 key（文件不存在）与错 key（解密失败）分开报，便于用户区分处理。
    if not key_file or not Path(key_file).is_file():
        raise FileNotFoundError("JWE 私钥文件不存在：%s（缺 key）" % key_file)
    # 子进程 cwd=work，所有相对路径先转绝对（否则在 work 下解析失败）
    decoder = os.path.abspath(decoder)
    key_file = os.path.abspath(key_file)
    enc_blob = Path(enc_blob).resolve()
    payload_bin = Path(payload_bin).resolve()
    out_tar = Path(out_tar).resolve()
    keys_dir = Path(Path(work) / "dec-keys")
    old_umask = os.umask(0o077)  # B3.6：0700——私钥副本仅 owner 可读
    try:
        keys_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(keys_dir, 0o700)
    finally:
        os.umask(old_umask)
    key_copy = keys_dir / "key"
    shutil.copy(key_file, key_copy)
    os.chmod(key_copy, 0o600)  # B3.6：私钥副本 0600
    # F-81c：fd3 进程级唯一且 os.close(3) 可能误关并发线程此刻打开/复用的 fd
    #（runner 实锤：jobs=4 时 tarfile.next Errno 9）——decode 段全程持全局锁串行化
    #（decode 非瓶颈，网络下载才是）。
    with _DECODE_LOCK:
        # F-88：open/dup2 必须与 subprocess.run 同锁。dup2 在锁外时，worker 等锁期间
        # 其他线程会再次 dup2 覆盖 fd3，子进程继承到别的仓的 payload——表现为
        # 「could not UnmarshalAny() ... type with url : not found」或「exp hmac 不匹配」
        #（run 47871103445：orgflow/srvkit 相邻 idx 中招，本机宿主+testenv 容器复现
        # 均 41/41，纯时序竞态；下载才是瓶颈，通常不重叠故多数轮次侥幸全过）。
        fd = os.open(payload_bin, os.O_RDONLY)
        os.dup2(fd, 3)  # F-81e：覆盖常驻 fd3（原 /dev/null），payload 恰好落在 fd3
        os.close(fd)
        try:
            with open(enc_blob, "rb") as fin, open(out_tar, "wb") as fout, \
                    open(str(Path(work) / "dec-err.log"), "wb") as ferr:
                r = subprocess.run(
                    [decoder, "--decryption-keys-path", str(keys_dir)],
                    stdin=fin, stdout=fout, stderr=ferr,
                    pass_fds=(3,), cwd=str(work))
            if r.returncode != 0:
                # F-81h：dec-err.log 尾部随异常透出（runner 沙箱 /tmp 不可回查）
                _err_tail = ""
                try:
                    _err_tail = (Path(work) / "dec-err.log").read_text(
                        encoding="utf-8", errors="replace")[-200:].strip()
                except OSError:
                    pass
                raise RuntimeError("ctd-decoder 退出码 %d：%s"
                                   % (r.returncode, _err_tail or "（dec-err.log 为空）"))
            # F-75/F-81b：rc=0 但产物为垃圾（key 不匹配/层损坏）时 ctd-decoder 不报错。
            # 解密输出=层 blob 原始形态：gzip(tar)（blob 上传形态）或明文 tar，两者均合法；
            # ustar 校验只对非 gzip 产物执行，gzip 的 ustar 校验在 fetch_repo_tar gunzip 后做
            # （runner 实锤：gzip 产物 offset257 随机字节被误判「魔数缺失」→41 仓误 SKIP）。
            with open(out_tar, "rb") as _vh:
                _vh_head = _vh.read(2)
            if _vh_head != b"\x1f\x8b":
                _verify_tar(out_tar, "解密产物")
        finally:
            os.dup2(_DEVNULL3, 3)  # F-81e：恢复常驻 fd3，不 close（编号复用误伤并发 fd）


def _verify_tar(path, what):
    """tar 产物最小校验：大小 >=1KB 且 offset 257 处为 ustar 魔数。"""
    p = Path(path)
    size = p.stat().st_size if p.exists() else -1
    if size < 1024:
        raise RuntimeError("%s 过小（%d B），不是有效 tar——JWE key 不匹配或镜像层损坏"
                           % (what, size))
    with open(p, "rb") as f:
        f.seek(257)
        magic = f.read(5)
    if magic != b"ustar":
        raise RuntimeError("%s tar 魔数缺失（offset257=%r）——JWE key 不匹配或解密失败"
                           % (what, magic))



_MI_LOCK = threading.Lock()  # mirror-info.txt 多线程追加互斥（M22 并行还原）


def _proj_rel(entry):
    """PLN-20261210-001：entry → repo mirror 顶层相对路径（origin=owner/repo.git 优先，退仓名.git）；
    repo --mirror 原生落位=顶层 <owner>/<repo>.git（--reference 仅匹配该布局，projects/ 前缀已废弃）。"""
    o = entry.get("origin") or ""
    if o:
        return o
    return (entry.get("name") or "repo") + ".git"


def _match_entry(pools_man, repo, path=None):
    """P2-5：清单内仓条目匹配（(name, path) 双键口径）。

    path 给定 → (name, sem_path) 精确匹配；省略 → name 单键。
    name 命中多行（同仓名多检出目录/双分支行，如 obsidian@main 与 obsidian@markdown）
    时提示并取首行——restore/mirror/scan 三处口径统一为「首行+警告」。
    """
    hits = [m for m in pools_man["repos"] if m.get("name") == repo]
    if path is not None:
        hits = [m for m in hits if (m.get("sem_path") or m.get("path")) == path]
    if not hits:
        return None
    if len(hits) > 1:
        print("WARN 仓 %s 在清单中命中 %d 行（%s）；已取首行（如需指定另一检出目录请反馈池维护者）"
              % (repo, len(hits),
                 ", ".join("%s@%s" % ((m.get("sem_path") or m.get("path") or "?"),
                                      m.get("branch") or "?") for m in hits)),
              file=sys.stderr)
    return hits[0]


def _git_head(proj_dir):
    """读本地 bare 仓 HEAD commit；失败返回 None。"""
    try:
        r = subprocess.run(["git", "-C", str(proj_dir), "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip() or None
    except Exception:
        return None


def _layers_backward(man):
    """P0 修复：镜像层从后往前迭代。

    线上镜像 P1-6 在 pools-manifest.json 层之后又 COPY 了 locked.xml（成为新尾层），
    读取端不能再假设 layers[-1]=清单层——从后往前找含 pools-manifest.json 的层，
    首个命中即清单层。合成镜像 BDD 夹具尾层仍是清单时同样成立（向后兼容）。
    """
    for layer in reversed(man.get("layers", [])):
        yield layer


def fetch_repo_tar(image, meta, repo, key=None, decoder="ctd-decoder", work=None, quiet=False,
                   out_dir=None, fresh=False):
    """拉取某仓库在组镜像中的层 tar（加密层解密/明文直拉）并完成 sha256 对账。

    返回 (repo_path, pools_man, entry, tar_path)；work 为 None 时自建临时目录并自清。
    """
    if meta is None:
        meta = image.rsplit(":", 1)[0] + "-meta" + (":" + image.rsplit(":", 1)[1] if ":" in image else "")
    if ":" not in image.rsplit("/", 1)[-1] or ":" not in meta.rsplit("/", 1)[-1]:
        raise RuntimeError("镜像引用必须带 tag")

    def _full(img):
        """B7-5 短名归一：`robot` → `manifests:robot` → `ghcr.io/<owner>/manifests:robot`；
        `manifests:robot` → `ghcr.io/<owner>/manifests:robot`。不得 IndexError 崩溃。"""
        head = img.rsplit(":", 1)[0]
        if "/" not in head:
            if ":" not in img:  # 纯短名（topic/组名）先补默认仓库 manifests 与 tag
                img = "manifests:" + img
            return "ghcr.io/" + OWNER + "/" + img
        return img

    image, meta = _full(image), _full(meta)
    repo_path = image.rsplit(":", 1)[0].replace("https://", "").split("/", 1)[1]
    meta_path = meta.rsplit(":", 1)[0].split("/", 1)[1]
    ref = image.rsplit(":", 1)[1]
    meta_ref = meta.rsplit(":", 1)[1]
    own_work = work is None
    work = Path(tempfile.mkdtemp(prefix="pool-restore-")) if own_work else Path(work)

    try:
        tok, mode = ghcr_token(repo_path)
        if not quiet:
            print("token: %s" % mode)

        man = http_json(GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, ref), tok)
        # P0 修复：线上镜像 P1-6 在清单层后又 COPY 了 locked.xml（尾层被抢占），
        # 清单层不再恒等于 layers[-1]——从后往前扫，首个含 pools-manifest.json 的层即清单层。
        # locked.xml 独立收集（可能在与清单不同的层），每仓幂等落盘。
        pools_man = None
        tail_blob = work / "tail.tar"
        for layer in _layers_backward(man):
            http_blob(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, layer["digest"]), tok, tail_blob)
            with tarfile.open(tail_blob) as tf:
                members = tf.getmembers()
                pm = [m for m in members if m.name.endswith("pools-manifest.json")]
                if pm:
                    pools_man = json.load(tf.extractfile(pm[0]))
                # B7-5/D9：消费端丢弃 locked.xml——旧镜像里的 locked 层只当普通层跳过，
                # 不再落盘、不再固定 SHA。层倒序扫描继续找 pools-manifest 即可。
            if pools_man is not None:
                break
        if pools_man is None:
            raise RuntimeError("组镜像各层均无 pools-manifest.json（含尾层，已从后往前扫描）")

        entry = _match_entry(pools_man, repo)
        if entry is None:
            raise RepoNotInManifest("pools-manifest 中无仓库 %s（可用: %s）"
                                    % (repo, [m.get("name") for m in pools_man["repos"]]))

        # M32 增量更新 + PLN-20261210-001：本地 <rel>.git（顶层）的 HEAD 与池清单 entry head 一致
        # → 跳过下载解密（tar_p=None 信号）；旧池无 head 记录时不增量（全量解压覆盖）
        if out_dir and not fresh:
            proj_dir = Path(out_dir) / _proj_rel(entry)
            if proj_dir.exists() and entry.get("head"):
                got = _git_head(proj_dir)
                if got and got == entry["head"]:
                    if not quiet:
                        print("SKIP_RESTORE %s（本地 HEAD 与池清单一致，跳过下载）" % repo)
                    return repo_path, pools_man, entry, None

        layer = man["layers"][entry["layer_index"]]

        # 拉层：加密层走 meta payload + ctd-decoder；明文层（public）直接落 tar
        is_encrypted = layer["mediaType"].endswith("+encrypted") or \
            "enc.keys.jwe" in str(layer.get("annotations") or {})
        if is_encrypted:
            if not key:
                raise EncryptedKeyRequired("仓库 %s 位于加密层，还原需 --key <JWE 私钥>" % repo)
            meta_tok = ghcr_token(meta_path)[0]
            meta_man = http_json(GHCR_BASE + "/v2/%s/manifests/%s" % (meta_path, meta_ref), meta_tok)
            if "layers" not in meta_man and "manifests" in meta_man:
                # buildx attestation index：取目标平台单 manifest 再拉一层
                cand = [m for m in meta_man["manifests"]
                        if (m.get("platform") or {}).get("architecture") not in ("unknown", None)]
                if len(cand) != 1:
                    raise RuntimeError("meta 镜像 index 无法唯一定位目标 manifest（%d 候选）" % len(cand))
                meta_man = http_json(GHCR_BASE + "/v2/%s/manifests/%s"
                                     % (meta_path, cand[0]["digest"]), meta_tok)
            meta_layer = meta_man["layers"][0]
            meta_blob = work / "meta.tar"
            http_blob(GHCR_BASE + "/v2/%s/blobs/%s" % (meta_path, meta_layer["digest"]), meta_tok, meta_blob)
            with tarfile.open(meta_blob) as tf:
                for m in tf.getmembers():
                    tf.extract(m, work, filter="data")
            payload_bin = work / "payloads" / ("%s.bin" % layer["digest"].split(":")[1][:12])
            if not payload_bin.exists():
                raise RuntimeError("meta 镜像缺 payload：%s（可用: %s）" % (
                    payload_bin.name,
                    [p.name for p in (work / "payloads").glob("*.bin")]))
            enc_blob = work / "enc-layer.bin"
            dec_tar = work / "dec-layer.tar"
            # F-80m：enc 层下载-解密两轮重试。第 1 轮按常规（允许 .part 续传）；
            # 失败后第 2 轮强制清 blob/tar 干净全量重下——大 blob 的 Range 续传在
            # CDN/网络中断场景存在错位风险（RETRY 续传后仍「tar 魔数缺失」实锤），
            # 最终以 sha256 对账为正确性兜底。
            decode_err = None
            for attempt in (1, 2):
                try:
                    if attempt == 2:
                        for stale in (enc_blob, dec_tar):
                            if stale.is_dir():
                                shutil.rmtree(stale, ignore_errors=True)
                            elif stale.exists():
                                stale.unlink()
                    http_blob(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, layer["digest"]),
                              tok, enc_blob, resume=(attempt == 1), label=repo)
                    decode_layer(decoder, key, enc_blob, payload_bin, dec_tar, work)
                    decode_err = None
                    break
                except EncryptedKeyRequired:
                    raise
                except RuntimeError as exc:
                    decode_err = exc
            if decode_err is not None:
                raise decode_err
        else:
            dec_tar = work / "plain-layer.bin"
            http_blob(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, layer["digest"]), tok, dec_tar)

        # F-81：解密输出=docker 层 blob 原始形态 gzip(tar)——imgcrypt 解密只还原
        # 加密前字节，不解压；gunzip 后才是层内 tar（含 pools/<g>/<仓>.tar）。
        # 实锤：本地 nas-server 全链验证（blob→decoder→gzip→gunzip→内层 tar 完整）。
        with open(dec_tar, "rb") as _fh:
            _magic = _fh.read(2)
        if _magic == b"\x1f\x8b":
            _gz = work / "dec-layer.tgz"
            dec_tar.rename(_gz)
            import gzip as _gzip
            with _gzip.open(_gz) as _src, open(dec_tar, "wb") as _dst:
                shutil.copyfileobj(_src, _dst)
            print("GUNZIP_LAYER %s" % repo)
        _verify_tar(dec_tar, "解压产物")

        # 每仓一层：层 blob 解包后，仓 tar 位于镜像 fs 内的 entry["path"]——对账对象是它
        ex = work / "extracted"
        ex.mkdir(exist_ok=True)
        with tarfile.open(dec_tar) as tf:
            tf.extractall(ex, filter="data")
        target = ex / (entry.get("path") or entry.get("tar"))
        if not target.exists():
            raise RuntimeError("层内未找到 %s（层解包异常）" % (entry.get("path") or entry.get("tar")))
        got = hashlib.sha256(target.read_bytes()).hexdigest()
        if got != entry["sha256"]:
            raise RuntimeError("sha256 对账失败 %s != %s" % (got[:16], entry["sha256"][:16]))
        return repo_path, pools_man, entry, target
    finally:
        if own_work:
            shutil.rmtree(work, ignore_errors=True)


class EncryptedKeyRequired(RuntimeError):
    """M23：加密层还原缺 JWE 私钥（全组模式捕获→跳过并汇总提示）。"""


class RepoNotInManifest(RuntimeError):
    """P1-1：仓库不在 pools-manifest 清单——确定性失败，不进退避重试。"""


def _fail(msg):
    """stderr 错误输出（M23：--list-groups 等无 image 模式的参数校验）。"""
    import sys as _sys
    print("error: %s" % msg, file=_sys.stderr)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--image", default=None, help="主组镜像（ghcr.io/owner/manifests:<g>[-<date>]）")
    p.add_argument("--meta", default=None, help="meta 镜像（同 tag + -meta；--list 模式可省）")
    p.add_argument("--list", action="store_true", help="只列组/仓清单（名称/用途/加密标记），不还原")
    p.add_argument("--list-groups", action="store_true", help="只打印组名全集（每行一个，供 installer 使用）")
    p.add_argument("--list-tags", action="store_true",
                   help="B10-3：打印 ghcr 原始 tag 全集（每行一个，供 precheck 逐桶校验 image/-meta 存在）")
    p.add_argument("--owner", default=None, help="--list 时按 owner 前缀过滤（如 zeek-zhao）")
    p.add_argument("--check-key", action="store_true",
                   help="校验密钥可用性：试解整组首个加密层，全明文则跳过；不落盘还原。"
                        "退出码 0=通过/跳过、2=密钥错误、3=缺 key 降级")
    # B7-5：--repo/--repos 已彻底删除（选择单位上移到 orchestrator plan，pool_restore 只做整组还原）。
    p.add_argument("--jobs", type=int, default=RESTORE_JOBS, help="多仓并行线程数（默认 %d，config.yaml）" % RESTORE_JOBS)
    p.add_argument("--fresh", action="store_true", help="强制全量还原（忽略本地增量比对，M32）")
    p.add_argument("--key", default=None, help="JWE 私钥路径（PKCS8；仅还原加密层时必填，public 明文层可省）")
    p.add_argument("--decoder", default=DEFAULT_DECODER, help="ctd-decoder 路径（config.yaml）")
    p.add_argument("--out", default="restore", help="还原输出目录")
    # M33/F-53：manifest 对齐（installer 三问后传入；写入 mirror-info.txt 供 repo init --reference 使用）
    p.add_argument("--manifest-url", default=None, help="manifest 仓库 URL（repo init -u 参数来源）")
    p.add_argument("--manifest-xml", default=None, help="manifest XML 文件名（repo init -m 参数来源）")
    p.add_argument("--manifest-branch", default=None, help="manifest 分支（repo init -b 参数来源）")
    args = p.parse_args(argv)

    if not args.image and not args.list_groups and not args.list_tags:
        _fail("--image 必填（或使用 --list-groups / --list-tags / --list）")
        return 2

    if args.list_groups:
        for g in list_groups():
            print(g)
        return 0

    if args.list_tags:
        # B10-3/P0：原始 tag 全集（含 -meta/日期 tag），供 precheck 精确校验每个 image 与 -meta。
        # B17：私有 package 的 tags/list 匿名不可见（private 桶会被误报缺失）——
        # 注入 GH_PAT 时直接走 PAT 交换，不赌匿名（2026-12-07 CI 实锤）。
        repo_path = OWNER + "/manifests"
        # F-95：n 默认 100 会截断（tag 字典序后段被吞，2026-12-10 实锤 zeek-20261210 消失）；
        # PAT 无 packages:read 时交换成功但 list 返回空——空则回退匿名重试。
        url = GHCR_BASE + "/v2/%s/tags/list?n=1000" % repo_path
        tok, _mode = _pull_token(repo_path)
        tags = http_json(url, tok).get("tags", []) or []
        if not tags:
            tags = http_json(url, None).get("tags", []) or []
        for tag in sorted(set(tags)):
            print(tag)
        return 0

    if args.list:
        _list_manifest(args.image, owner=args.owner)
        return
    if args.check_key:
        # 密钥可用性校验（M31-06 / K-1 / K-2）：试解整组首个加密层；
        # 全 public → 跳过；缺 key → 统一降级跳过（与还原路径一致，不再一刀切中断）。
        tok, _m = ghcr_token(OWNER + "/manifests")
        entries = _meta_entries(args.image, args.meta, tok) or []
        enc = [e["name"] for e in entries if e.get("encrypted")]
        if not enc:
            print("KEY_VERIFY_SKIP: 整组无加密层（%d 个明文仓），无需密钥" % len(entries))
            return 0
        if not args.key:
            # K-2：缺 key 不再中断整轮——返回专用退出码 3，交给调用方降级跳过加密仓。
            print("KEY_VERIFY_SKIP_KEY: 所选含加密仓（%s 等）但未提供 --key——将跳过这些加密仓、仅还原公开仓"
                  % enc[0])
            return 3
        # 试解首个加密层：失败才是真错误（密钥错/损坏），返回 2 终止。
        try:
            fetch_repo_tar(args.image, args.meta, enc[0], key=args.key, decoder=args.decoder)
        except Exception as exc:
            _fail("KEY_VERIFY_FAIL: 密钥不可用（%s）——请核对私钥文件后重试" % exc)
            return 2
        print("KEY_VERIFY_OK: 密钥可用（试解 %s 加密层成功）" % enc[0])
        return 0
    # B7-5：只保留全组还原（选择单位上移到 orchestrator plan）。
    # 清单来自组镜像尾层，逐仓执行；加密缺 key 汇总跳过。
    tok, _m = ghcr_token(OWNER + "/manifests")
    repos = [e["name"] for e in _meta_entries(args.image, args.meta, tok) or []]
    if not repos:
        p.error("全组还原失败：pools-manifest 清单为空")
    # 多仓并行（M22/L3）：ThreadPoolExecutor，网络 IO 密集；每仓独立 work 子目录（ctd-decoder 无共享状态）
    # K-4：并行路径逐个捕获 EncryptedKeyRequired，缺 key 只跳过该仓，不再整批抛错（与全组/单仓路径一致）。
    from concurrent.futures import ThreadPoolExecutor, as_completed
    jobs = max(1, min(args.jobs, len(repos)))
    print("并行还原 %d 仓 / %d 线程" % (len(repos), jobs))
    skipped = []
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        futures = {ex.submit(_restore_one, args, r): r for r in repos}
        _done_n = 0
        for fut in as_completed(futures):
            name = futures[fut]
            _done_n += 1
            # B17/P1-2：完成心跳——每仓一行进度（含跳过），用户可见剩余量
            print("RESTORE_PROGRESS %d/%d" % (_done_n, len(repos)), file=sys.stderr, flush=True)
            try:
                fut.result()
            except (EncryptedKeyRequired, RepoNotInManifest) as exc:
                skipped.append(name)
                print("跳过 %s：%s" % (name, exc))
    if skipped:
        print("已跳过 %d 个仓（缺 key / 不在清单）： %s" % (len(skipped), ", ".join(skipped)))
        print("密钥来源：管理者的备份仓库（获取 jwe.key 后带 --key 重跑即可还原以上仓）")


def _disk_free_kb(path):
    """B17/P1-3：df -Pk 可用 KB（失败返回 None，预检降级跳过）。"""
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


def _restore_one(args, repo):
    """单仓还原 + 落盘 + 对账打印（多仓并行时每线程独立调用）。"""
    # B17/P1-2：RESTORE_START 逐仓行——长跑时用户可见哪些仓在进行中
    print("RESTORE_START %s" % repo, file=sys.stderr, flush=True)
    work = tempfile.mkdtemp(prefix="pool-restore-main-")  # F-26：共享 work，防悬挂引用
    try:
        last_exc = None
        # F-47：36 仓全克隆长跑下 ghcr CDN 断连常态化（final11/12 实证 27/36、7/36 随机炸），
        # 3 次×5s 线性退避不够——改 5 次指数退避；序列取自 config.yaml retry.backoff_seconds
        # （YAML 缺失时 pool_config 内置默认 (5, 15, 45, 90, 120)），本处不再重复兜底。
        _backoff = tuple(BACKOFF_SECONDS)
        for attempt, backoff in enumerate(_backoff):
            try:
                repo_path, pools_man, entry, tar_p = fetch_repo_tar(
                    args.image, args.meta, repo, key=args.key, decoder=args.decoder, work=work,
                    out_dir=args.out, fresh=getattr(args, "fresh", False))
                last_exc = None
                break
            except (EncryptedKeyRequired, RepoNotInManifest):
                # P1-1：确定性失败（缺 key / 仓不在清单）重试无意义——立即抛出，不空转 275s。
                # 上层（单仓/全组/并行）已统一捕获这两类异常并降级跳过，不在这里吞。
                raise
            except Exception as exc:
                last_exc = exc
                # .part 内容可疑（解码/对账失败）→ 清掉重试，防坏尺寸循环续传
                for stale in Path(work).glob("*.part"):
                    stale.unlink()
                is_last = (attempt == len(_backoff) - 1)
                if is_last:
                    print("RESTORE_FAIL %s（第 %d 次失败，放弃：%s）" % (repo, attempt + 1, exc))
                else:
                    print("RESTORE_RETRY %s（第 %d 次失败：%s）——%ds 后重试" % (repo, attempt + 1, exc, backoff))
                    import time as _t
                    _t.sleep(backoff)
        if last_exc is not None:
            raise last_exc
        if tar_p is None:
            return  # SKIP_RESTORE：增量命中，无需落盘
        # PLN-20261210-001：repo mirror 原生布局落盘（顶层 <origin>.git，池 tar=mirror bare 本体直接解压）
        rel = _proj_rel(entry)
        proj_dir = Path(args.out) / rel
        proj_dir.mkdir(parents=True, exist_ok=True)
        # B17/P1-3：解压前水位预检（<1GB 拒该仓）——tar 解压是峰值 I/O，提前拦住
        # 比解到一半 ENOSPC 干净；已落位仓重跑自动续做。
        _free = _disk_free_kb(proj_dir)
        if _free is not None and _free < (1 << 10):
            raise RuntimeError("磁盘可用 %.1fGB < 1GB 水位（落位盘将满，tar 解压必失败）；"
                                "换 --out 到大盘或清理后重跑" % (_free / (1 << 20)))
        subprocess.run(["tar", "-xf", str(tar_p), "-C", str(proj_dir)], check=True)
        # PLN-20261210-001：repo 的 --reference 解析 reference/<project name>.git（name 含 .git
        # 后缀 → 双 .git 路径）；落位仓为单 .git，补一条相对符号链接兼容 public-URL 消费链
        # （TC13c 实测：无该链接时 --reference 不命中，alternates 为空）。非 Linux/无权限仅告警。
        try:
            ref_link = Path(args.out) / (rel + ".git")
            if not ref_link.exists():
                ref_link.symlink_to(proj_dir.name, target_is_directory=True)
        except OSError as _e:
            print("WARN: --reference 兼容链接创建失败 %s: %s" % (rel + ".git", _e))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    # M33/SC-M33-06：解压后 HEAD 与构建清单 entry head 对账（不一致=报缺，不静默）
    got = _git_head(proj_dir)
    if entry.get("head"):
        if got != entry["head"]:
            raise RuntimeError("HEAD 对账失败 %s: 本地 %s != 清单 %s" % (repo, (got or "None")[:12], entry["head"][:12]))
        head_note = got[:12] if got else "None"
        print("HEAD_OK %s（%s）" % (repo, head_note))
    else:
        head_note = "（池清单无 head 记录，跳过对账）"
        print("RESTORE_OK %s -> %s %s" % (repo, rel, head_note))
    print("RESTORE_OK %s -> %s" % (repo, rel))
    # mirror-info.txt：manifest 对齐信息 + 每仓对账记录（多线程追加互斥）
    with _MI_LOCK:
        mi = Path(args.out) / "mirror-info.txt"
        first = not mi.exists()
        with open(mi, "a", encoding="utf-8") as fh:
            if first:
                fh.write("manifest-url: %s\n" % (getattr(args, "manifest_url", "") or "（未指定）"))
                fh.write("manifest-xml: %s\n" % (getattr(args, "manifest_xml", "") or "（未指定）"))
                fh.write("manifest-branch: %s\n" % (getattr(args, "manifest_branch", "") or "（未指定）"))
            fh.write("%s -> %s HEAD=%s\n" % (repo, rel, (got or "none")[:12]))
    # 审计 P1-7：还原后 LFS OID 对账（白名单驱动；空白名单跳过）
    if args.out:
        import pool_lfs
        _wl = pool_lfs.parse_whitelist(lfs_repos())  # config.yaml lists.lfs_repos
        if _wl:  # 白名单声明存在 LFS 组即对账（还原产物跨组顶层扁平 <owner>/<repo>.git，不按组过滤）
            _projects = Path(args.out)
            _local = {}
            for _pd in _projects.glob("*.git/lfs/objects"):
                if _pd.is_symlink():
                    continue
                for _f in _pd.rglob("*"):
                    if _f.is_file() and _f.name and all(c in "0123456789abcdef" for c in _f.name.lower()) and len(_f.name) == 64:
                        import hashlib
                        _h = hashlib.sha256(_f.read_bytes()).hexdigest()
                        _local[str(_f)] = _h
            _rep = pool_lfs.verify(json.loads((Path(args.out) / "lfs-manifest.json").read_text(encoding="utf-8"))
                                   if (Path(args.out) / "lfs-manifest.json").exists() else [], _local)
            if not _rep["ok"]:
                raise RuntimeError("LFS OID 对账失败：缺失 %s 不符 %s" % (_rep["missing"], _rep["mismatch"]))
            print("LFS_VERIFY_OK（%d 对象）" % _rep["total"])

    # pools-manifest.json 随还原落盘，便于二次对账与追溯
    man_out = Path(args.out) / "pools-manifest.json"
    man_out.write_text(json.dumps(pools_man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("manifest -> %s" % man_out)



def _meta_entries(image, meta_image, token):
    """全组还原（M23）：拉 meta 镜像尾层 pools-manifest.json 返回 repos 条目（不下载数据层）。"""
    import gzip as _gzip
    import io as _io
    import tarfile as _tarfile
    from urllib.request import Request as _Req, urlopen as _urlopen

    def _norm(x):
        x = x or image
        if "/" not in x.rsplit(":", 1)[0]:
            x = "ghcr.io/" + OWNER + "/" + x
        return x.replace("https://", "")

    # pools-manifest 恒位于「组镜像」尾层（pools/<组>/pools-manifest.json）；meta 镜像只有解密 payload
    meta_full = _norm(image)
    repo_path = meta_full.rsplit(":", 1)[0].replace("ghcr.io/", "")
    ref = meta_full.rsplit(":", 1)[1]
    accept = ("application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
              "application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json")
    man = http_json(GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, ref), token, accept=accept)
    if "manifests" in man:  # buildx attestation index：取非 unknown 平台唯一条目
        cand = [m for m in man["manifests"]
                if (m.get("platform") or {}).get("architecture") not in ("unknown", None)]
        man = http_json(GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, cand[0]["digest"]), token, accept=accept)
    # P0 修复：清单层可能被后续 locked.xml 抢占尾层——从后往前扫，首个含清单的层即命中。
    for layer in reversed(man.get("layers", [])):
        req = _Req(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, layer["digest"]),
                   headers={"Authorization": "Bearer %s" % token, "Accept": "application/octet-stream"})
        with _urlopen(req, timeout=TIMEOUT_SYNC) as resp:
            raw = resp.read()
        data = _gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        with _tarfile.open(fileobj=_io.BytesIO(data)) as tf:
            for n in tf.getnames():
                if n.endswith("pools-manifest.json"):
                    return json.load(tf.extractfile(n)).get("repos", [])
    return []


def list_groups():
    """tags/list 经 GHCR_BASE（realm 通道）解析组名全集（M23：installer 动态组菜单）。"""
    repo_path = OWNER + "/manifests"
    tok, _mode = ghcr_token(repo_path)
    data = http_json(GHCR_BASE + "/v2/%s/tags/list" % repo_path, tok)
    tagset = set(data.get("tags", []))
    groups = set()
    for tag in tagset:
        if any(s in tag for s in ("-meta", "kit", "-big", "-lfs")) or tag.isdigit():
            continue
        g = tag.rsplit("-", 1)[0] if tag.rsplit("-", 1)[-1].isdigit() else tag
        # 成对校验：正式组必有 <组>-meta 载荷镜像（M31：剔除 stray tag 污染组菜单）
        if (g + "-meta") not in tagset:
            continue
        groups.add(g)
    return sorted(groups)


def _list_manifest(image, owner=None):
    """--list：拉组镜像尾层 pools-manifest.json 打印组/仓/用途（不还原）。"""
    import json as _json
    import urllib.request as _rq
    full = image if "/" in image.rsplit(":", 1)[0] else "ghcr.io/" + OWNER + "/" + image
    repo_path = full.rsplit(":", 1)[0].replace("https://", "")
    ref = full.rsplit(":", 1)[1]
    tok_q = GHCR_BASE + "/token?service=ghcr.io&scope=repository:%s:pull" % repo_path
    tok = _json.loads(_rq.urlopen(tok_q).read())["token"]
    accept = ("application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
              "application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json")
    req = _rq.Request(GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, ref),
                      headers={"Authorization": "Bearer " + tok, "Accept": accept})
    man = _json.loads(_rq.urlopen(req).read())
    if "manifests" in man:  # attestation index：取非 unknown 平台唯一条目
        cand = [m for m in man["manifests"]
                if m.get("platform", {}).get("architecture") not in ("unknown", None)]
        man = _json.loads(_rq.urlopen(_rq.Request(
            GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, cand[0]["digest"]),
            headers={"Authorization": "Bearer " + tok, "Accept": accept})).read())
    # P0 修复：线上镜像 P1-6 清单层后追加了 locked.xml（尾层被抢占），
    # 不能再假设 layers[-1]=清单——从后往前扫，首个含 pools-manifest.json 的层即命中。
    import tempfile as _tf
    import tarfile as _tarf
    pm = None
    with _tf.TemporaryDirectory(prefix="pool-list-") as td:
        for layer in reversed(man.get("layers", [])):
            blob = _rq.urlopen(_rq.Request(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, layer["digest"]),
                                           headers={"Authorization": "Bearer " + tok,
                                                    "Accept": "application/octet-stream"})).read()
            blob_path = Path(td) / "probe.tgz"
            blob_path.write_bytes(blob)
            with _tarf.open(blob_path) as tf:
                # 先判名再解压：大数据层无清单，跳过 extractall（避免无谓解包 git 快照）
                hit = next((n for n in tf.getnames() if n.endswith("pools-manifest.json")), None)
                if hit is None:
                    continue
                tf.extractall(td, filter="data")
            pm = _json.loads((Path(td) / hit).read_text(encoding="utf-8"))
            break
        if pm is None:
            raise RuntimeError("组镜像各层均无 pools-manifest.json（含尾层，已从后往前扫描）")
    repos = pm.get("repos", [])
    if owner:  # owner 前缀过滤（origin/repo 完整标识 zeek-zhao/<repo>.git）
        repos = [r for r in repos
                 if str(r.get("origin") or r.get("repo") or "").startswith(owner.rstrip("/") + "/")]
    print("组: %s（%d 仓）" % (pm.get("group"), len(repos)))
    for r in repos:
        print("  - %s / %s / %s" % (r["name"], r.get("purpose") or "（用途未登记）",
                                    "加密" if r.get("encrypted") else "明文"))


if __name__ == "__main__":
    # K-2：check-key 的退出码（0=通过/跳过、2=密钥错误、3=缺 key 降级）必须对 shell 可见。
    sys.exit(main())
