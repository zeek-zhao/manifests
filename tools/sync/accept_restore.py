#!/usr/bin/env python3
"""B20/R13：还原验收闸门 G0–G4（L2 假 registry / L3 真镜像通用）。

闸门：
  G0 清单可达      拉 image 与 image-meta 清单，打印 digest
  G1 层拉取+落位    fetch_repo_tar → 解压到 <landing>/.repo/project-objects/<origin>
  G2 manifest 仓   repo init -m（需 repo 与网络；--skip-g2 可跳过）
  G3 检出          repo sync --local-only（同上）
  G4 幂等          重跑 fetch（同 out_dir）必须 SKIP_RESTORE，且 HEAD 不变

用法：
  GHCR_BASE=http://127.0.0.1:PORT python3 tools/sync/accept_restore.py \
      --image manifests:sample --repo o/x.git --landing /tmp/acc [--skip-g2] [--json out.json]

退出码：0 全通过；1 任一闸门失败（失败项进 stderr 与 --json）。
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_TOOLS = _HERE.parent
for _d in [_TOOLS] + [p for p in _TOOLS.iterdir() if p.is_dir()]:
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import pool_restore as _pr  # noqa: E402  B20/R13：模块级引用，便于 L2 假 registry 注入 GHCR_BASE


def _repo_path(image):
    """镜像引用 → registry 内 repo_path（与 fetch_repo_tar 同口径，去掉 host 段）。

    B21/R14：裸桶名（如 manifests:tools）按 pool_config.OWNER 补全为 owner/manifests，
    否则 token scope=repository:manifests:pull 被 ghcr 拒 400（G0 全红）。
    """
    head = image.rsplit(":", 1)[0].replace("https://", "")
    if "/" in head:
        return head.split("/", 1)[1]
    import pool_config as _pc
    return "%s/%s" % (_pc.OWNER, head)


def _gate(name, ok, detail=""):
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, ("：" + detail) if detail else ""),
          file=sys.stdout if ok else sys.stderr)
    return {"gate": name, "ok": bool(ok), "detail": detail}



def _repo_available():
    """repo 工具是否可用（CI/本机均应具备；缺失时 G2/G3 明确失败而非静默跳过）。"""
    return shutil.which("repo") is not None


def _last_line(rc):
    text = (rc.stderr or rc.stdout or "").strip()
    return text.splitlines()[-1] if text else ""


def _norm_repo(raw):
    """把 repo 输出行归一成 manifest path（去 error:/Cannot checkout 前缀，取末段路径）。"""
    s = (raw or "").strip()
    if s.startswith("error:"):
        s = s[len("error:"):].strip()
    if "Cannot checkout" in s:
        s = s.split("Cannot checkout", 1)[1].strip()
    if s.startswith("Cannot fetch"):
        # B21/R10 修复：`Cannot fetch <repo> from <url>` 的 repo 在首段而非末段——
        # 首版取末段归一成 file:// 路径，与 landed 集合永远对不上，池外判定失真。
        toks = [t for t in s.split() if "/" in t]
        return toks[0].strip() if toks else ""
    s = s.rsplit(":", 1)[-1].strip() if s.count(":") and " " not in s.rsplit(":", 1)[-1] else s
    toks = [t for t in s.replace("(", " ").replace(")", " ").split() if "/" in t]
    return toks[-1] if toks else ""


def _failing_repos(log):
    """从 repo sync 输出解析失败仓路径（Failing repos 段 / error: 行），归一去重。"""
    out, in_fail = [], False
    for line in (log or "").splitlines():
        s = line.strip()
        if s.startswith("Failing repos"):
            in_fail = True
            continue
        if in_fail:
            if not s or s.startswith("="):
                in_fail = False
                continue
            out.append(s)
        elif s.startswith("error:"):
            out.append(s)
    return sorted(set(x for x in (_norm_repo(r) for r in out) if x))


def _landed_paths(landing):
    """落位池内仓的 manifest path 集合（来自 mirror-manifest.txt 的 origin 首列）。"""
    man = Path(landing) / "mirror-manifest.txt"
    if not man.is_file():
        return set()
    names = set()
    for line in man.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split("\t")
        if not parts or not parts[0].strip():
            continue
        origin = parts[0].strip()
        names.add(origin)
        names.add(origin[:-4] if origin.endswith(".git") else origin)
    return names


def _pool_miss(failing, landed):
    """池内失败仓 = 失败集合 ∩ 落位集合；池外降级仓（清单引用但未入池）不阻断验收（B21/R10）。"""
    return sorted(set(failing or []) & set(landed or []))


def _network_line_count(log):
    """R11 幂等证据：统计第二次 sync 的网络下载行（应为 0）。"""
    n = 0
    for line in (log or "").splitlines():
        s = line.strip()
        if s.startswith("Fetching:") or "Downloading" in s or "Receiving objects" in s:
            n += 1
    return n


def run(image, meta, repo, landing, skip_g2=False, skip_g3=False, manifest_url="", manifest_xml="default.xml",
        key=None, decoder="ctd-decoder"):
    gates = []
    landing = Path(landing)
    landing.mkdir(parents=True, exist_ok=True)
    proj_root = landing / ".repo" / "project-objects"

    # G0 清单可达
    try:
        tok, mode = _pr.ghcr_token(_repo_path(image))
        man = _pr.http_json(_pr.GHCR_BASE + "/v2/%s/manifests/%s"
                            % (_repo_path(image), image.rsplit(":", 1)[1]), tok)
        layers = man.get("layers") or []
        gates.append(_gate("G0 清单可达", bool(layers),
                           "layers=%d base=%s token=%s" % (len(layers), _pr.GHCR_BASE, mode)))
    except Exception as exc:  # noqa: BLE001 验收闸门需把异常转成失败项
        gates.append(_gate("G0 清单可达", False, str(exc)[:200]))
        return gates

    # G1 拉取 + 落位
    head1 = ""
    try:
        # work 必须显式传入：fetch_repo_tar 在 work=None 时会自清临时目录，
        # 返回的 tar_path 随之失效（首版踩坑：Errno 2 找不到 extracted/pools/...）。
        work = landing / ".accept-work"
        work.mkdir(parents=True, exist_ok=True)
        # B21/R14：--repo 允许 origin（owner/repo.git）或纯名（vim-fast）；池清单 name=纯名
        repo_key = repo.rsplit("/", 1)[-1]
        if repo_key.endswith(".git"):
            repo_key = repo_key[:-4]
        rp, _pm, entry, tar_p = _pr.fetch_repo_tar(image, meta, repo_key, key=key,
                                                   decoder=decoder, work=str(work),
                                                   out_dir=str(landing))
        if tar_p is None:
            # 增量命中（M32）：本地 projects/<rel> HEAD 与池清单一致属正常跳过
            # （SC-R11-3 幂等第二次运行即走此分支）；仅首跑（landing 为空）却 SKIP 才算失败。
            incr = (landing / "projects" / _pr._proj_rel(entry)).exists()
            gates.append(_gate("G1 层拉取与落位", incr,
                               "SKIP_RESTORE 命中（增量跳过：本地 HEAD 与池清单一致）" if incr
                               else "首跑不应 SKIP_RESTORE（落位目录应为空）"))
            return gates
        # 池 tar 落到 landing/<entry.path>：G4 幂等重跑依赖它做 sha256 比对后 SKIP_RESTORE
        keep = landing / str(entry.get("path") or "")
        if keep.parent and not keep.exists():
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tar_p, keep)
        # 落位目录须与生产布局一致（M33/B10）：<landing>/projects/<owner/repo.git>——
        # SKIP_RESTORE 增量判据即 out_dir/projects/<_proj_rel> 的 HEAD 对账（pool_restore:440）。
        dest = landing / "projects" / _pr._proj_rel(entry)
        proj_root.mkdir(parents=True, exist_ok=True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        import tarfile
        dest.mkdir(parents=True)
        with tarfile.open(tar_p) as tf:
            tf.extractall(dest, filter="data")
        head1 = subprocess.run(["git", "--git-dir", str(dest), "rev-parse", "HEAD"],
                               capture_output=True, text=True).stdout.strip()
        want = str(entry.get("head") or "").strip()
        ok = bool(head1) and (not want or head1 == want)
        gates.append(_gate("G1 层拉取与落位", ok, "%s HEAD=%s want=%s"
                           % (dest, head1[:12], want[:12] or "-")))
    except Exception as exc:  # noqa: BLE001
        gates.append(_gate("G1 层拉取与落位", False, str(exc)[:200]))
        return gates

    # G2/G3/G5 manifest 仓与检出（需 repo 工具；B20/R10+R11）
    if skip_g2:
        gates.append(_gate("G2 manifest 仓 init", True, "SKIP（--skip-g2）"))
    elif not _repo_available():
        gates.append(_gate("G2 manifest 仓 init", False, "环境缺 repo 工具（pip install repo 或 apt）"))
    else:
        url = manifest_url or ("file://%s/manifest" % Path(landing).resolve())
        # 消费者侧是「检出工作树」，不是建镜像——不加 --mirror（那是构建侧语义）。
        rc = subprocess.run(["repo", "init", "-u", url, "-m", manifest_xml],
                            cwd=str(landing), capture_output=True, text=True)
        gates.append(_gate("G2 manifest 仓 init", rc.returncode == 0,
                           _last_line(rc) or "ok"))
    if skip_g3:
        gates.append(_gate("G3 检出", True, "SKIP（--skip-g3）"))
    elif not _repo_available():
        gates.append(_gate("G3 检出", False, "环境缺 repo 工具"))
    else:
        # B17/F-80i 教训：--local-only 对 fresh workspace 是 no-op（要求 project 已检出过）。
        # 正确姿势=remotes 指向 file://<landing>/.repo/project-objects/ 后普通 sync：
        # 池内仓本地 fetch 秒级完成，池外降级仓失败走 WARN 容错（不阻断验收）。
        landed = _landed_paths(landing)
        rc = subprocess.run(["repo", "sync", "-j4"], cwd=str(landing),
                            capture_output=True, text=True)
        log = (rc.stdout or "") + (rc.stderr or "")
        failing = _failing_repos(log)
        pool_miss = _pool_miss(failing, landed)
        ok = rc.returncode == 0 or not pool_miss
        gates.append(_gate("G3 检出", ok, "rc=%s 失败仓=%d（池外降级 %d，池内失败 %d）%s"
                           % (rc.returncode, len(failing), len(failing) - len(pool_miss),
                              len(pool_miss), ("；" + ",".join(pool_miss[:3])) if pool_miss else "")))
        # G5（R11 幂等）：再 sync 一次必须 0 下载（池外降级仓的持续失败不算下载）
        rc2 = subprocess.run(["repo", "sync", "-j4"], cwd=str(landing),
                             capture_output=True, text=True)
        log2 = (rc2.stdout or "") + (rc2.stderr or "")
        n2 = _network_line_count(log2)
        ok5 = n2 == 0 and (rc2.returncode == 0
                           or not _pool_miss(_failing_repos(log2), landed))
        gates.append(_gate("G5 幂等 0 下载", ok5,
                           "第二次 sync rc=%s 网络行=%d" % (rc2.returncode, n2)))

    # G4 幂等
    try:
        _rp, _pm, _e, tar2 = _pr.fetch_repo_tar(image, meta, repo_key, key=key,
                                                decoder=decoder, out_dir=str(landing))
        head2 = subprocess.run(["git", "--git-dir", str(dest), "rev-parse", "HEAD"],
                               capture_output=True, text=True).stdout.strip()
        gates.append(_gate("G4 幂等重跑", tar2 is None and head2 == head1,
                           "SKIP_RESTORE=%s HEAD 一致=%s" % (tar2 is None, head2 == head1)))
    except Exception as exc:  # noqa: BLE001
        gates.append(_gate("G4 幂等重跑", False, str(exc)[:200]))
    return gates


def _default_decoder():
    """B21/C3：解密器就近解析——cwd/pool-tools 与仓库根 pool-tools（installer 同款布局）。"""
    for base in (Path.cwd(), Path(__file__).resolve().parents[2]):
        cand = base / "pool-tools" / "ctd-decoder"
        if cand.is_file():
            return str(cand)
    return "ctd-decoder"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--image", required=True, help="镜像引用，如 manifests:sample")
    ap.add_argument("--meta", default="", help="meta 镜像（默认 <image>-meta）")
    ap.add_argument("--repo", required=True, help="仓 origin，如 owner/x.git")
    ap.add_argument("--landing", default="", help="落位根（默认临时目录）")
    ap.add_argument("--skip-g2", action="store_true")
    ap.add_argument("--skip-g3", action="store_true")
    ap.add_argument("--key", default="", help="JWE 私钥路径（加密层解密；明文层可省）")
    ap.add_argument("--decoder", default="", help="解密器路径（默认就近找 pool-tools/ctd-decoder）")
    ap.add_argument("--manifest-url", default="")
    ap.add_argument("--manifest-xml", default="default.xml")
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)
    landing = args.landing or tempfile.mkdtemp(prefix="accept-restore-")
    # B21/C3 修复：meta 与桶同包不同 tag（manifests:<桶>-meta），不是独立 manifests-meta 包——
    # 首版推成 ghcr.io/<owner>/manifests-meta:... 导致 ghcr_token 403 DENIED（该包不存在/私有）。
    if args.meta:
        meta = args.meta
    else:
        head, _, tag = args.image.rpartition(":")
        meta = ("%s:%s-meta" % (head, tag)) if tag else (args.image + "-meta")
    gates = run(args.image, meta, args.repo, landing, args.skip_g2, args.skip_g3,
                args.manifest_url, args.manifest_xml,
                args.key or None, args.decoder or _default_decoder())
    failed = [g["gate"] for g in gates if not g["ok"]]
    result = {"image": args.image, "repo": args.repo, "landing": str(landing),
              "gates": gates, "failed": failed}
    if args.json:
        Path(args.json).write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    print("ACCEPT %s（%d/%d 通过）%s"
          % ("OK" if not failed else "FAIL", len(gates) - len(failed), len(gates),
             ("失败: " + ", ".join(failed)) if failed else ""))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
