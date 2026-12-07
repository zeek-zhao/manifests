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
    """镜像引用 → registry 内 repo_path（与 fetch_repo_tar 同口径，去掉 host 段）。"""
    head = image.rsplit(":", 1)[0].replace("https://", "")
    return head.split("/", 1)[1] if "/" in head else head


def _gate(name, ok, detail=""):
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, ("：" + detail) if detail else ""),
          file=sys.stdout if ok else sys.stderr)
    return {"gate": name, "ok": bool(ok), "detail": detail}


def run(image, meta, repo, landing, skip_g2=False, skip_g3=False, manifest_url="", manifest_xml="default.xml"):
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
        rp, _pm, entry, tar_p = _pr.fetch_repo_tar(image, meta, repo, work=str(work),
                                                   out_dir=str(landing))
        if tar_p is None:
            gates.append(_gate("G1 层拉取与落位", False, "首跑不应 SKIP_RESTORE（落位目录应为空）"))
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

    # G2/G3 manifest 仓与检出（需 repo 工具）
    if skip_g2:
        gates.append(_gate("G2 manifest 仓 init", True, "SKIP（--skip-g2）"))
    else:
        rc = subprocess.run(["repo", "init", "-u", manifest_url, "-m", manifest_xml,
                             "--mirror"], cwd=str(landing), capture_output=True, text=True)
        gates.append(_gate("G2 manifest 仓 init", rc.returncode == 0,
                           (rc.stderr or rc.stdout or "").strip().splitlines()[-1:] and
                           (rc.stderr or rc.stdout).strip().splitlines()[-1] or "ok"))
    if skip_g3:
        gates.append(_gate("G3 检出", True, "SKIP（--skip-g3）"))
    else:
        rc = subprocess.run(["repo", "sync", "-j4", "--local-only"], cwd=str(landing),
                            capture_output=True, text=True)
        gates.append(_gate("G3 检出", rc.returncode == 0,
                           (rc.stderr or rc.stdout or "").strip().splitlines()[-1] if
                           (rc.stderr or rc.stdout).strip() else "ok"))

    # G4 幂等
    try:
        _rp, _pm, _e, tar2 = _pr.fetch_repo_tar(image, meta, repo, out_dir=str(landing))
        head2 = subprocess.run(["git", "--git-dir", str(dest), "rev-parse", "HEAD"],
                               capture_output=True, text=True).stdout.strip()
        gates.append(_gate("G4 幂等重跑", tar2 is None and head2 == head1,
                           "SKIP_RESTORE=%s HEAD 一致=%s" % (tar2 is None, head2 == head1)))
    except Exception as exc:  # noqa: BLE001
        gates.append(_gate("G4 幂等重跑", False, str(exc)[:200]))
    return gates


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--image", required=True, help="镜像引用，如 manifests:sample")
    ap.add_argument("--meta", default="", help="meta 镜像（默认 <image>-meta）")
    ap.add_argument("--repo", required=True, help="仓 origin，如 owner/x.git")
    ap.add_argument("--landing", default="", help="落位根（默认临时目录）")
    ap.add_argument("--skip-g2", action="store_true")
    ap.add_argument("--skip-g3", action="store_true")
    ap.add_argument("--manifest-url", default="")
    ap.add_argument("--manifest-xml", default="default.xml")
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)
    landing = args.landing or tempfile.mkdtemp(prefix="accept-restore-")
    meta = args.meta or (args.image.rsplit(":", 1)[0] + "-meta"
                         + (":" + args.image.rsplit(":", 1)[1] if ":" in args.image else ""))
    gates = run(args.image, meta, args.repo, landing, args.skip_g2, args.skip_g3,
                args.manifest_url, args.manifest_xml)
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
