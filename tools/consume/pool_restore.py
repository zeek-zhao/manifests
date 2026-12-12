# -*- coding: utf-8 -*-
"""pool_restore.py — 消费侧组镜像还原（manifests 适配，DSN-20261128-017-v1.0）。"""
import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
import argparse, base64, hashlib, json, re, os, shutil, socket, subprocess, threading, sys, tarfile, tempfile, time
import urllib.request, urllib.error, urllib.parse
from pathlib import Path
from pool_config import (GHCR_BASE, OWNER, TIMEOUT_TOKEN, TIMEOUT_JSON, TIMEOUT_BLOB, TIMEOUT_SYNC,
                         BACKOFF_SECONDS, RESTORE_JOBS, DECODER as DEFAULT_DECODER, lfs_repos, cred_ghcr_token)

socket.setdefaulttimeout(120)  # F-48：urlopen timeout 只管建连，read idle 120s 抛 timeout 交重试

ACCEPT = ("application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
          "application/vnd.docker.distribution.manifest.v2+json, application/vnd.docker.distribution.manifest.list.v2+json")


def http_json(url, token=None, accept=ACCEPT):
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", "Bearer %s" % token)
    req.add_header("Accept", accept)
    with urllib.request.urlopen(req, timeout=TIMEOUT_JSON) as resp:
        return json.load(resp)


def _registry_token(token_url):
    try:
        with urllib.request.urlopen(token_url, timeout=TIMEOUT_TOKEN) as resp:
            data = json.load(resp)
            return data.get("token") or data.get("access_token", ""), "anonymous"
    except urllib.error.HTTPError as e:
        query = token_url.split("?", 1)[1] if "?" in token_url else ""
        fallbacks = []
        if e.code == 401:  # 标准 realm 发现（WWW-Authenticate: Bearer realm="…"）
            m = re.search(r'realm="([^"]+)"', (e.headers or {}).get("WWW-Authenticate", ""))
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
    pat = (os.environ.get("GH_PAT") or "").strip()
    if not pat:
        return None, "none"
    req = urllib.request.Request(
        GHCR_BASE + "/token?service=ghcr.io&scope=repository:%s:pull" % repo_path)
    req.add_header("Authorization", "Basic "
                   + base64.b64encode(("x-access-token:%s" % pat).encode()).decode())
    with urllib.request.urlopen(req, timeout=TIMEOUT_JSON) as resp:
        return json.load(resp).get("token", ""), "pat"


def _pull_token(repo_path):
    tok, mode = _ghcr_pat_token(repo_path)
    return (tok, mode) if tok else ghcr_token(repo_path)


def http_blob(url, token, dest, resume=True, _retry=3, label=""):
    dest = Path(dest)
    part = dest.with_suffix(dest.suffix + ".part")
    # B13/P0：blob GET 必须带 Accept: application/octet-stream（否则 CDN 慢路径读超时，B12 卡整轮真根因）
    headers = {"Authorization": "Bearer %s" % token, "Accept": "application/octet-stream"}
    offset = 0
    if resume and part.exists():
        offset = part.stat().st_size
        headers["Range"] = "bytes=%d-" % offset
    total = offset
    done = offset
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=TIMEOUT_BLOB) as resp:
            mode = "ab" if (offset and resp.status == 206) else "wb"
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
        # F-80k：DNS/SSL/Errno9 网络抖动；part 保留=Range 续传起点；指数退避 2/4/8s。
        if _retry > 0:
            wait_s = 2 ** (4 - _retry)
            # F-80m：最后一搏（_retry==1）清 part 干净全量重下（大 blob Range 续传有错位风险）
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
    # F-80l：提前 EOF/CDN 截断（2.5 分钟"完成"1010MB 实锤）——完整性断言续传重试
    if total and done < total:
        if _retry > 0:
            wait_s = 2 ** (4 - _retry)
            print("RETRY %s 不完整 %d/%d MiB，%ds 后续传（%d/%d）"
                  % (label or dest.name, done >> 20, total >> 20,
                     wait_s, 4 - _retry, 3), file=sys.stderr, flush=True)
            time.sleep(wait_s)
            return http_blob(url, token, dest, resume=True,
                             _retry=_retry - 1, label=label)
        raise RuntimeError("blob 不完整（重试耗尽）: %d/%d 字节 %s" % (done, total, dest))
    try:
        part.replace(dest)
    except FileNotFoundError:
        # B10-1/P0：目标已由并发线程 rename 完成 → 视为成功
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
# F-81e：fd3 进程级常驻 /dev/null，decode 用 dup2 覆盖、用毕恢复，永不 close(3)
#（close(3) 会误伤并发线程刚 open 的 fd：runner 实锤 Errno 9 三连）
_DEVNULL3 = os.open(os.devnull, os.O_RDONLY)
if _DEVNULL3 != 3:
    os.dup2(_DEVNULL3, 3)
    os.close(_DEVNULL3)


def decode_layer(decoder, key_file, enc_blob, payload_bin, out_tar, work):
    # B3.6：缺 key 与错 key 分开报
    if not key_file or not Path(key_file).is_file():
        raise FileNotFoundError("JWE 私钥文件不存在：%s（缺 key）" % key_file)
    decoder = os.path.abspath(decoder)
    key_file = os.path.abspath(key_file)
    enc_blob, payload_bin, out_tar = Path(enc_blob).resolve(), Path(payload_bin).resolve(), Path(out_tar).resolve()
    keys_dir = Path(Path(work) / "dec-keys")
    old_umask = os.umask(0o077)  # B3.6：0700——私钥副本仅 owner 可读
    try:
        keys_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(keys_dir, 0o700)
    finally:
        os.umask(old_umask)
    key_copy = keys_dir / "key"
    shutil.copy(key_file, key_copy)
    os.chmod(key_copy, 0o600)
    # F-88：open/dup2 与 subprocess.run 同锁，防并发线程再次 dup2 覆盖 fd3
    #（实锤 UnmarshalAny/hmac 不匹配竞态；下载才是瓶颈，decode 串行不损失吞吐）
    with _DECODE_LOCK:
        fd = os.open(payload_bin, os.O_RDONLY)
        os.dup2(fd, 3)  # F-81e：payload 恰好落在常驻 fd3
        os.close(fd)
        try:
            with open(enc_blob, "rb") as fin, open(out_tar, "wb") as fout, \
                    open(str(Path(work) / "dec-err.log"), "wb") as ferr:
                r = subprocess.run(
                    [decoder, "--decryption-keys-path", str(keys_dir)],
                    stdin=fin, stdout=fout, stderr=ferr,
                    pass_fds=(3,), cwd=str(work))
            if r.returncode != 0:
                # F-81h：dec-err.log 尾部随异常透出
                _err_tail = ""
                try:
                    _err_tail = (Path(work) / "dec-err.log").read_text(
                        encoding="utf-8", errors="replace")[-200:].strip()
                except OSError:
                    pass
                raise RuntimeError("ctd-decoder 退出码 %d：%s"
                                   % (r.returncode, _err_tail or "（dec-err.log 为空）"))
            # F-75/F-81b：rc=0 但 key 不匹配/层损坏不报错；产物=gzip(tar) 或明文 tar 均合法，
            # ustar 校验只对非 gzip 产物执行（gzip 的在 fetch_repo_tar gunzip 后做）
            with open(out_tar, "rb") as _vh:
                if _vh.read(2) != b"\x1f\x8b":
                    _verify_tar(out_tar, "解密产物")
        finally:
            os.dup2(_DEVNULL3, 3)  # F-81e：恢复常驻 fd3，不 close


def _verify_tar(path, what):
    p = Path(path)
    size = p.stat().st_size if p.exists() else -1
    if size < 1024:
        raise RuntimeError("%s 过小（%d B），不是有效 tar——JWE key 不匹配或镜像层损坏" % (what, size))
    with open(p, "rb") as f:
        f.seek(257)
        magic = f.read(5)
    if magic != b"ustar":
        raise RuntimeError("%s tar 魔数缺失（offset257=%r）——JWE key 不匹配或解密失败" % (what, magic))


_MI_LOCK = threading.Lock()  # mirror-info.txt 多线程追加互斥（M22 并行还原）


def _proj_rel(entry):
    return entry.get("origin") or (entry.get("name") or "repo") + ".git"


def _match_entry(pools_man, repo, path=None):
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
    try:
        r = subprocess.run(["git", "-C", str(proj_dir), "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip() or None
    except Exception:
        return None


def _layers_backward(man):
    return reversed(man.get("layers", []))


def fetch_repo_tar(image, meta, repo, key=None, decoder="ctd-decoder", work=None, quiet=False,
                   out_dir=None, fresh=False):
    if meta is None:
        meta = image.rsplit(":", 1)[0] + "-meta" + (":" + image.rsplit(":", 1)[1] if ":" in image else "")
    if ":" not in image.rsplit("/", 1)[-1] or ":" not in meta.rsplit("/", 1)[-1]:
        raise RuntimeError("镜像引用必须带 tag")

    def _full(img):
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
        # P0 修复：清单层可能被 locked.xml 尾层抢占——从后往前扫，首个含 pools-manifest.json 即命中
        pools_man = None
        tail_blob = work / "tail.tar"
        for layer in _layers_backward(man):
            http_blob(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, layer["digest"]), tok, tail_blob)
            with tarfile.open(tail_blob) as tf:
                pm = [m for m in tf.getmembers() if m.name.endswith("pools-manifest.json")]
                if pm:
                    pools_man = json.load(tf.extractfile(pm[0]))
                # B7-5/D9：消费端丢弃 locked.xml（旧 locked 层只当普通层跳过，不落盘不固定 SHA）
            if pools_man is not None:
                break
        if pools_man is None:
            raise RuntimeError("组镜像各层均无 pools-manifest.json（含尾层，已从后往前扫描）")
        entry = _match_entry(pools_man, repo)
        if entry is None:
            raise RepoNotInManifest("pools-manifest 中无仓库 %s（可用: %s）"
                                    % (repo, [m.get("name") for m in pools_man["repos"]]))
        # M32 增量：本地 HEAD 与池清单 head 一致 → 跳过下载解密（tar_p=None 信号）
        if out_dir and not fresh:
            proj_dir = Path(out_dir) / _proj_rel(entry)
            if proj_dir.exists() and entry.get("head"):
                got = _git_head(proj_dir)
                if got and got == entry["head"]:
                    if not quiet:
                        print("SKIP_RESTORE %s（本地 HEAD 与池清单一致，跳过下载）" % repo)
                    return repo_path, pools_man, entry, None
        layer = man["layers"][entry["layer_index"]]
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
                    payload_bin.name, [p.name for p in (work / "payloads").glob("*.bin")]))
            enc_blob = work / "enc-layer.bin"
            dec_tar = work / "dec-layer.tar"
            # F-80m：下载-解密两轮重试；第 2 轮强制清 blob/tar 全量重下（Range 续传错位实锤）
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
        # F-81：解密输出=gzip(tar)（imgcrypt 不解压）——gunzip 后才是层内 tar（实锤全链验证）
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
        # 每仓一层：对账对象=层解包后的 entry["path"]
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
    pass


class RepoNotInManifest(RuntimeError):
    pass


def _fail(msg):
    print("error: %s" % msg, file=sys.stderr)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--image", default=None, help="主组镜像（ghcr.io/owner/manifests:<g>[-<date>]）")
    p.add_argument("--meta", default=None, help="meta 镜像（同 tag + -meta；--list 模式可省）")
    p.add_argument("--list", action="store_true", help="只列组/仓清单（名称/用途/加密标记），不还原")
    p.add_argument("--list-groups", action="store_true", help="只打印组名全集（每行一个，供 installer 使用）")
    p.add_argument("--list-tags", action="store_true",
                   help="B10-3：打印 ghcr 原始 tag 全集（每行一个，供 precheck 逐桶校验 image/-meta 存在）")
    p.add_argument("--owner", default=None, help="--list 时按 owner 前缀过滤")
    p.add_argument("--check-key", action="store_true",
                   help="校验密钥可用性：试解整组首个加密层，全明文则跳过；不落盘还原。"
                        "退出码 0=通过/跳过、2=密钥错误、3=缺 key 降级")
    # B7-5：--repo/--repos 已彻底删除（选择单位上移到 orchestrator plan）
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
        # B10-3/P0：原始 tag 全集供 precheck；私有 package 匿名不可见——注入 GH_PAT 时走 PAT
        # 交换，不赌匿名（2026-12-07 CI 实锤）；n 默认 100 会截断→n=1000（F-95 实锤）；
        # PAT 无 packages:read 时 list 空——空则回退匿名重试。
        repo_path = OWNER + "/manifests"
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
        # M31-06/K-1/K-2：试解首个加密层；全 public 跳过；缺 key 降级 rc=3（不中断整轮）
        tok, _m = ghcr_token(OWNER + "/manifests")
        entries = _meta_entries(args.image, args.meta, tok) or []
        enc = [e["name"] for e in entries if e.get("encrypted")]
        if not enc:
            print("KEY_VERIFY_SKIP: 整组无加密层（%d 个明文仓），无需密钥" % len(entries))
            return 0
        if not args.key:
            print("KEY_VERIFY_SKIP_KEY: 所选含加密仓（%s 等）但未提供 --key——将跳过这些加密仓、仅还原公开仓"
                  % enc[0])
            return 3
        try:
            fetch_repo_tar(args.image, args.meta, enc[0], key=args.key, decoder=args.decoder)
        except Exception as exc:
            _fail("KEY_VERIFY_FAIL: 密钥不可用（%s）——请核对私钥文件后重试" % exc)
            return 2
        print("KEY_VERIFY_OK: 密钥可用（试解 %s 加密层成功）" % enc[0])
        return 0
    # B7-5：只保留全组还原；K-4：并行路径逐个捕获 EncryptedKeyRequired 降级跳过
    tok, _m = ghcr_token(OWNER + "/manifests")
    repos = [e["name"] for e in _meta_entries(args.image, args.meta, tok) or []]
    if not repos:
        p.error("全组还原失败：pools-manifest 清单为空")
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
    print("RESTORE_START %s" % repo, file=sys.stderr, flush=True)
    work = tempfile.mkdtemp(prefix="pool-restore-main-")  # F-26：共享 work，防悬挂引用
    try:
        last_exc = None
        # F-47：ghcr CDN 断连常态化——5 次指数退避（config.yaml retry.backoff_seconds；YAML 缺失时 pool_config 内置默认 (5, 15, 45, 90, 120)）
        _backoff = tuple(BACKOFF_SECONDS)
        for attempt, backoff in enumerate(_backoff):
            try:
                repo_path, pools_man, entry, tar_p = fetch_repo_tar(
                    args.image, args.meta, repo, key=args.key, decoder=args.decoder, work=work,
                    out_dir=args.out, fresh=getattr(args, "fresh", False))
                last_exc = None
                break
            except (EncryptedKeyRequired, RepoNotInManifest):
                raise  # P1-1：确定性失败重试无意义，上层统一降级跳过
            except Exception as exc:
                last_exc = exc
                for stale in Path(work).glob("*.part"):  # 坏尺寸循环续传防护
                    stale.unlink()
                if attempt == len(_backoff) - 1:
                    print("RESTORE_FAIL %s（第 %d 次失败，放弃：%s）" % (repo, attempt + 1, exc))
                else:
                    print("RESTORE_RETRY %s（第 %d 次失败：%s）——%ds 后重试" % (repo, attempt + 1, exc, backoff))
                    time.sleep(backoff)
        if last_exc is not None:
            raise last_exc
        if tar_p is None:
            return  # SKIP_RESTORE：增量命中，无需落盘
        # PLN-20261210-001：repo mirror 原生布局落盘（顶层 <origin>.git）
        rel = _proj_rel(entry)
        proj_dir = Path(args.out) / rel
        proj_dir.mkdir(parents=True, exist_ok=True)
        # B17/P1-3：解压前水位预检（<1GB 拒该仓，比解到一半 ENOSPC 干净）
        _free = _disk_free_kb(proj_dir)
        if _free is not None and _free < (1 << 10):
            raise RuntimeError("磁盘可用 %.1fGB < 1GB 水位（落位盘将满，tar 解压必失败）；"
                                "换 --out 到大盘或清理后重跑" % (_free / (1 << 20)))
        subprocess.run(["tar", "-xf", str(tar_p), "-C", str(proj_dir)], check=True)
        # PLN-20261210-001：补 <rel>.git 相对符号链接兼容 repo --reference
        #（TC13c 实测：无该链接时不命中，alternates 为空）；非 Linux/无权限仅告警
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
        print("HEAD_OK %s（%s）" % (repo, got[:12] if got else "None"))
    else:
        print("RESTORE_OK %s -> %s （池清单无 head 记录，跳过对账）" % (repo, rel))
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
        _wl = pool_lfs.parse_whitelist(lfs_repos())
        if _wl:  # 还原产物跨组顶层扁平 <owner>/<repo>.git，不按组过滤
            _local = {}
            _projects = Path(args.out)
            for _pd in _projects.glob("*.git/lfs/objects"):
                if _pd.is_symlink():
                    continue
                for _f in _pd.rglob("*"):
                    if _f.is_file() and len(_f.name) == 64 and all(c in "0123456789abcdef" for c in _f.name.lower()):
                        _local[str(_f)] = hashlib.sha256(_f.read_bytes()).hexdigest()
            _lmf = Path(args.out) / "lfs-manifest.json"
            _rep = pool_lfs.verify(json.loads(_lmf.read_text(encoding="utf-8")) if _lmf.exists() else [], _local)
            if not _rep["ok"]:
                raise RuntimeError("LFS OID 对账失败：缺失 %s 不符 %s" % (_rep["missing"], _rep["mismatch"]))
            print("LFS_VERIFY_OK（%d 对象）" % _rep["total"])
    # pools-manifest.json 随还原落盘，便于二次对账与追溯
    man_out = Path(args.out) / "pools-manifest.json"
    man_out.write_text(json.dumps(pools_man, ensure_ascii=False, indent=2), encoding="utf-8")
    print("manifest -> %s" % man_out)


def _meta_entries(image, meta_image, token):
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
    import json as _json
    import tarfile as _tarf
    import tempfile as _tf
    import urllib.request as _rq
    full = image if "/" in image.rsplit(":", 1)[0] else "ghcr.io/" + OWNER + "/" + image
    repo_path = full.rsplit(":", 1)[0].replace("https://", "")
    ref = full.rsplit(":", 1)[1]
    tok = _json.loads(_rq.urlopen(
        GHCR_BASE + "/token?service=ghcr.io&scope=repository:%s:pull" % repo_path).read())["token"]
    accept = ACCEPT
    req = _rq.Request(GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, ref),
                      headers={"Authorization": "Bearer " + tok, "Accept": accept})
    man = _json.loads(_rq.urlopen(req).read())
    if "manifests" in man:  # attestation index：取非 unknown 平台唯一条目
        cand = [m for m in man["manifests"]
                if m.get("platform", {}).get("architecture") not in ("unknown", None)]
        man = _json.loads(_rq.urlopen(_rq.Request(
            GHCR_BASE + "/v2/%s/manifests/%s" % (repo_path, cand[0]["digest"]),
            headers={"Authorization": "Bearer " + tok, "Accept": accept})).read())
    # P0：从后往前扫，首个含 pools-manifest.json 的层即命中
    pm = None
    with _tf.TemporaryDirectory(prefix="pool-list-") as td:
        for layer in reversed(man.get("layers", [])):
            blob = _rq.urlopen(_rq.Request(GHCR_BASE + "/v2/%s/blobs/%s" % (repo_path, layer["digest"]),
                                           headers={"Authorization": "Bearer " + tok,
                                                    "Accept": "application/octet-stream"})).read()
            blob_path = Path(td) / "probe.tgz"
            blob_path.write_bytes(blob)
            with _tarf.open(blob_path) as tf:
                # 先判名再解压：大数据层无清单，跳过 extractall
                hit = next((n for n in tf.getnames() if n.endswith("pools-manifest.json")), None)
                if hit is None:
                    continue
                tf.extractall(td, filter="data")
            pm = _json.loads((Path(td) / hit).read_text(encoding="utf-8"))
            break
        if pm is None:
            raise RuntimeError("组镜像各层均无 pools-manifest.json（含尾层，已从后往前扫描）")
    repos = pm.get("repos", [])
    if owner:  # owner 前缀过滤（origin/repo 完整标识）
        repos = [r for r in repos
                 if str(r.get("origin") or r.get("repo") or "").startswith(owner.rstrip("/") + "/")]
    print("组: %s（%d 仓）" % (pm.get("group"), len(repos)))
    for r in repos:
        print("  - %s / %s / %s" % (r["name"], r.get("purpose") or "（用途未登记）",
                                    "加密" if r.get("encrypted") else "明文"))


if __name__ == "__main__":
    sys.exit(main())  # K-2：check-key 退出码 0/2/3 必须对 shell 可见
