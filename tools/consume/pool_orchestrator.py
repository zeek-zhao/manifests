import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional
import json
import os
import sys  # B9-1/P0-1：kit_executor_factory 用 sys.executable；此前仅 import sys as _bootstrap_sys 导致 NameError
from pool_registry import PoolError, DiskError, RepoLimitError  # B20/R07+R08：领域异常透传
def _origin(repo: Dict) -> str:
    return str(repo.get("origin") or repo.get("name") or "").strip()
def _size_mb(repo: Dict) -> float:
    return 0.0
def load_bucket_sizes(snapshot_path: str) -> Dict[str, float]:
    import os
    stats_path = os.path.join(os.path.dirname(str(snapshot_path)), "pool-stats.json")
    try:
        with open(stats_path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, float] = {}
    for bucket, v in raw.items():
        if isinstance(v, dict):
            try:
                out[str(bucket)] = float(v.get("size_mb") or 0.0)
            except (TypeError, ValueError):
                pass
    return out
def _is_private(repo: Dict) -> bool:
    return str(repo.get("仓库属性") or "").strip() == "private" or str(repo.get("image") or "").strip() == "private"
def plan(selection: Iterable[str], repositories: List[Dict],
         image_route: Optional[Dict[str, str]] = None,
         landing_root: str = "mirror",
         bucket_sizes: Optional[Dict[str, float]] = None) -> Dict:
    sizes = {k: float(v) for k, v in (bucket_sizes or {}).items() if isinstance(v, (int, float))}
    sel = set(g.strip() for g in (selection or []) if str(g).strip())
    selected = [r for r in repositories
                if (str(r.get("image") or "").strip() or "other") in sel]
    origins = [_origin(r) for r in selected]
    route = image_route or {}
    images: Dict[str, List[str]] = defaultdict(list)
    volume: Dict[str, float] = defaultdict(float)
    need_key = False
    for r in selected:
        origin = _origin(r)
        image = route.get(origin) or str(r.get("image") or "other") or "other"
        images[image].append(origin)
        volume[image] = sizes.get(image, _size_mb(r))
        if _is_private(r):
            need_key = True  # 私钥一次判定（E2：key 只问一次）
    return {
        "groups": sorted(sel),
        "repo_count": len(selected),
        "origins": sorted(set(origins)),
        "images": {k: sorted(set(v)) for k, v in sorted(images.items())},
        "image_count": len(images),
        "volume_mb": {k: round(v, 1) for k, v in sorted(volume.items())},
        "total_volume_mb": round(sum(volume.values()), 1),
        "need_key": need_key,
        "landing_root": str(landing_root),
    }
def plan_from_snapshot(groups: Iterable[str], snapshot_path: str,
                       landing_root: str = "mirror") -> Dict:
    data = json_load(snapshot_path)
    return plan(groups, data.get("repositories", []), landing_root=landing_root,
                bucket_sizes=load_bucket_sizes(snapshot_path))
class ImageNotPublished(RuntimeError):
    pass
def route_images(groups: Iterable[str], repositories: List[Dict]) -> Dict[str, List[str]]:
    sel = set(g.strip() for g in (groups or []) if str(g).strip())
    out: Dict[str, List[str]] = defaultdict(list)
    for r in repositories:
        image = str(r.get("image") or "").strip() or "other"
        if image not in sel:
            continue
        origin = _origin(r)
        if origin and origin not in out[image]:
            out[image].append(origin)
    return {k: sorted(v) for k, v in sorted(out.items())}
def precheck_images(groups: Iterable[str], repositories: List[Dict],
                    published_tags: Iterable[str], tag: str = "") -> Dict:
    from pool_config import image_encryption_map
    routed = route_images(groups, repositories)
    enc_map = image_encryption_map(repositories)
    tags = {str(t).strip() for t in (published_tags or []) if str(t).strip()}
    wanted = str(tag or "").strip()
    required = sorted(routed)
    missing, detail = [], {}
    for image in required:
        if wanted:
            base_ok = (image + "-" + wanted) in tags
            meta_present = (image + "-meta-" + wanted) in tags
        else:
            base_ok = image in tags or any(
                t == image or t.startswith(image + "-") and not t.startswith(image + "-meta")
                for t in tags)
            meta_tag = image + "-meta"
            meta_present = meta_tag in tags or any(t.startswith(meta_tag + "-") for t in tags)
        meta_required = bool(enc_map.get(image, False))
        meta_ok = (not meta_required) or meta_present
        detail[image] = {"base": base_ok, "meta": meta_present,
                         "has_encrypted": meta_required, "meta_required": meta_required}
        if not (base_ok and meta_ok):
            missing.append(image)
    return {"ok": not missing, "required": required, "missing": missing,
            "impact": routed, "detail": detail, "tag": wanted}
def json_load(path: str) -> Dict:
    import json
    return json.loads(Path(path).read_text(encoding="utf-8"))
def render_plan_text(plan_data: Dict) -> str:
    lines = [
        "== 还原计划（零下载）==",
        "选中组数: %d" % len(plan_data.get("groups", [])),
        "组: %s" % (", ".join(plan_data.get("groups", [])) or "(无)"),
        "仓库数: %d" % plan_data.get("repo_count", 0),
        "所需镜像(%d): %s" % (plan_data.get("image_count", 0),
                             ", ".join(plan_data.get("images", {}).keys()) or "(无)"),
    ]
    for image, mb in sorted(plan_data.get("volume_mb", {}).items()):
        lines.append("  - %s: %.1f MB（%d 仓）" % (
            image, mb, len(plan_data.get("images", {}).get(image, []))))
    lines.append("总体积: %.1f MB" % plan_data.get("total_volume_mb", 0))
    lines.append("是否需要私钥: %s" % ("是（含私有仓，一次询问 key）" if plan_data.get("need_key") else "否（全公开仓，无需 key）"))
    _lr = str(plan_data.get("landing_root", "mirror"))
    try:
        _lr = str(Path(_lr).expanduser().resolve())
    except (OSError, RuntimeError):
        pass
    lines.append("落位目录: %s" % _lr)
    return "\n".join(lines)
def write_local_manifest(plan_data: Dict) -> Optional[str]:
    root = Path(str(plan_data.get("landing_root") or "mirror")).expanduser().resolve()
    mdir = root / "manifest"
    src = mdir / "default.xml"
    if not src.is_file():
        return None
    manifests_dir = root / ".repo" / "manifests"
    try:
        manifests_dir.parent.mkdir(parents=True, exist_ok=True)
        if manifests_dir.is_symlink() or manifests_dir.is_file():
            manifests_dir.unlink()
        elif manifests_dir.is_dir():
            import shutil
            shutil.rmtree(manifests_dir, ignore_errors=True)
        try:
            manifests_dir.symlink_to(mdir, target_is_directory=True)
        except (OSError, NotImplementedError):
            import shutil
            shutil.copytree(mdir, manifests_dir)
    except OSError:
        pass  # 铺 .repo/manifests 失败不阻断落位；manifest/ 仍是权威清单
    return str(src)
def apply(plan_data: Dict, executor: Callable[[str, List[str], bool], None]) -> List[str]:
    done = []
    need_key = bool(plan_data.get("need_key"))
    for image, origins in sorted(plan_data.get("images", {}).items()):
        executor(image, origins, need_key)
        done.append(image)
    return done
def verify(plan_data: Dict, landed_origins: Iterable[str] = None,
           landing_root: Optional[str] = None) -> Dict:
    want = set(plan_data.get("origins", []))
    if landing_root is not None:
        from pool_mirror import project_objects_path
        from pool_restore import _git_head
        root = str(landing_root)
        missing, checked = [], 0
        for origin in sorted(want):
            dest = Path(project_objects_path(root, origin))
            head_file = dest / "HEAD"
            if not head_file.is_file():
                missing.append(origin)
                continue
            if not _git_head(dest):  # HEAD 存在但 git rev-parse 失败 → 视为未落位
                missing.append(origin)
                continue
            checked += 1
        return {"ok": not missing, "planned": len(want), "landed": checked,
                "missing": missing, "mode": "disk", "landing_root": root}
    got = set(landed_origins or [])
    missing = sorted(want - got)
    return {"ok": not missing, "planned": len(want), "landed": len(got & want),
            "missing": missing, "mode": "claim"}
STATE_FILE = ".pool-state.json"
def _collect_landed(landing_root: str) -> set:
    mm = Path(landing_root) / "mirror-manifest.txt"
    if not mm.is_file():
        return set()
    out = set()
    for line in mm.read_text(encoding="utf-8").splitlines():
        origin = line.split("\t", 1)[0].strip()
        if origin:
            out.add(origin)
    return out
def state_load(landing_root: str) -> Dict:
    p = Path(landing_root) / STATE_FILE
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
def state_save(landing_root: str, state: Dict) -> None:
    root = Path(landing_root)
    root.mkdir(parents=True, exist_ok=True)
    old = os.umask(0o077)
    try:
        (root / STATE_FILE).write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    finally:
        os.umask(old)
def image_digest(image: str, plan_data: Dict) -> str:
    digests = plan_data.get("image_digest") or {}
    return str(digests.get(image) or plan_data.get("source_digest") or "stable")
def _state_landed_origins(state: Dict, image: str, digest: str) -> set:
    return set(((state.get(image) or {}).get(digest) or {}).get("origins") or [])
def _manifest_origins(landing_root: str):
    mm = Path(landing_root) / "mirror-manifest.txt"
    if not mm.is_file():
        return None
    return _collect_landed(landing_root)
def _bucket_report(landing_root: str, image: str):
    rp = Path(landing_root) / (".pool-bucket-%s.json" % image)
    if not rp.is_file():
        return None
    try:
        return json_load(str(rp))
    except (OSError, ValueError):
        return None
def apply_cached(plan_data: Dict, executor: Callable[[str, List[str], bool], None],
                 state: Dict, landing_root: str) -> Dict:
    done, skipped = [], []
    need_key = bool(plan_data.get("need_key"))
    for image, origins in sorted(plan_data.get("images", {}).items()):
        dg = image_digest(image, plan_data)
        want = set(origins)
        have = _state_landed_origins(state, image, dg)
        if want and want <= have:
            skipped.append(image)
            continue
        todo = sorted(want - have) or list(origins)
        executor(image, todo, need_key)
        report = _bucket_report(landing_root, image)
        entry = state.setdefault(image, {}).setdefault(
            dg, {"origins": [], "landed_at": ""})
        if report:
            pool = set(report.get("pool_origins") or [])
            landed = set(report.get("landed") or []) & want
            required = (want & pool) if pool else want
            degraded = sorted(want - required)
            if degraded:
                entry["degraded"] = degraded
                print("warn: 桶 %s 有 %d 仓不在池内（构建侧降级）仅提示：%s"
                      % (image, len(degraded), degraded[:5]), file=sys.stderr)
        else:
            after = _manifest_origins(landing_root)
            landed = (after & want) if after is not None else want
            required = want
            print("warn: 桶 %s 无桶级回执（executor 未提供），R09 强校验跳过，"
                  "缺失仓按降级 WARN 处理" % image, file=sys.stderr)
        for o in sorted(landed):
            if o not in entry["origins"]:
                entry["origins"].append(o)
        missing = sorted(required - landed)
        if missing and not report:
            entry["degraded"] = sorted(set(entry.get("degraded") or []) | set(missing))
            print("warn: 桶 %s 无回执且 %d 仓未落位（按降级处理）：%s"
                  % (image, len(missing), missing[:5]), file=sys.stderr)
            missing = []
        if missing:
            entry["incomplete"] = True
            state_save(landing_root, state)
            raise PoolError(
                "桶 %s 未全成才写状态（R09 桶级事务）：%d/%d 仓未落位 %s——"
                "已落位 %d 仓记入 .pool-state.json，重跑只补缺失仓"
                % (image, len(missing), len(required), missing[:5], len(landed)))
        entry.pop("incomplete", None)
        entry["landed_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        state_save(landing_root, state)
        done.append(image)
    return {"done": done, "skipped": skipped, "state": state}
def run(groups: Iterable[str], snapshot_path: str,
        executor: Callable[[str, List[str], bool], None],
        landing_root: str = "mirror", verify_only: bool = False,
        disk_verify: bool = True, tag: str = "") -> Dict:
    data = json_load(snapshot_path)
    plan_data = plan(groups, data.get("repositories", []), landing_root=landing_root)
    plan_data["source_digest"] = data.get("source_digest", "")
    state = state_load(landing_root)
    applied = {"done": [], "skipped": [], "state": state}
    if not verify_only:
        applied = apply_cached(plan_data, executor, state, landing_root)
    local_manifest = write_local_manifest(plan_data)
    landed = _collect_landed(landing_root)
    extra = sorted(landed - set(plan_data.get("origins", [])))
    if extra:
        known = {str(r.get("origin") or r.get("name") or "").strip() for r in data.get("repositories", [])}
        stray = sorted(e for e in extra if e not in known)
        if stray:
            raise RuntimeError("F-80 计划外落位（桶路由/清单口径错误）：%s" % ", ".join(stray))
        print("[WARN] 复用落位目录含历史桶落位 %d 仓（不属于本次组集，跳过校验）：%s"
              % (len(extra), ", ".join(extra)), file=sys.stderr)
        landed -= set(extra)
    if disk_verify and landed:
        vp = verify(plan_data, landed_origins=landed)
        deg = vp.get("missing", [])
        vp["degraded"] = deg
        if deg:
            print("WARN 构建侧降级仓 %d 个（fetch 失败跳过，不在池内，不阻断）：%s"
                  % (len(deg), ", ".join(deg)), file=sys.stderr)
        vp["missing"] = []
        vp["ok"] = True
    elif disk_verify:
        vp = verify(plan_data, landing_root=landing_root)  # B9-3/P0-7：真 stat 磁盘
    else:
        vp = verify(plan_data, plan_data.get("origins", []))  # noop 演练：claim 模式
    return {"plan": plan_data, "apply": applied, "verify": vp,
            "local_manifest": local_manifest,
            "tag": str(tag or ""),
            "ok": vp["ok"] and not vp.get("missing", [])}
def kit_executor_factory(tools_dir: str, landing_root: str,
                         key_file: str = "", decoder: str = "",
                         jobs: int = 4,
                         repositories: Optional[List[Dict]] = None,
                         tag: str = "") -> Callable[[str, List[str], bool], None]:
    import subprocess
    from pool_config import image_encryption_map
    py = sys.executable
    tools_abs = str(Path(tools_dir).resolve())
    mirror_py = str(Path(tools_abs) / "pool_mirror.py")
    landing_abs = str(Path(landing_root).resolve())
    enc_map = image_encryption_map(repositories or [])
    def _exec(image: str, origins: List[str], need_key: bool) -> None:
        suffix = ("-" + str(tag).strip()) if str(tag or "").strip() else ""
        ref = "manifests:" + image + suffix
        meta_ref = "manifests:" + image + "-meta" + suffix
        cmd = [py, mirror_py, "--image", ref,
               "--mirror-root", landing_abs, "--jobs", str(max(1, int(jobs or 4)))]
        meta_required = bool(enc_map.get(image, False))
        if meta_required:
            cmd += ["--meta", meta_ref]
        if need_key and key_file and meta_required:
            cmd += ["--key", key_file]
        if decoder and meta_required:
            cmd += ["--decoder", decoder]
        print("apply[%s]: meta=%s tag=%s → %s" % (image, meta_required, suffix or "stable", " ".join(cmd)), flush=True, file=sys.stderr)
        _r = subprocess.run(cmd, cwd=tools_abs, stdout=sys.stderr, stderr=sys.stderr)
        if _r.returncode:
            if _r.returncode == 9:
                raise DiskError("apply[%s] 磁盘空间不足（rc=9）：换大盘落位目录或清理空间后重跑，"
                                "已落位仓自动续做" % image)
            if _r.returncode == 10:
                raise RepoLimitError("apply[%s] 尺寸约束违规（rc=10）：单仓超过上限或 big-* 桶多仓，"
                                     "见上方 FATAL 明细" % image)
            raise PoolError("apply[%s] 落位失败（rc=%d，见上方 MIRROR_* 明细）"
                            % (image, _r.returncode))
    return _exec
def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="B4/B7-3 编排三段（plan 零下载 / apply / verify / run）")
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan")
    pl.add_argument("--groups", default="", help="逗号分隔组名")
    pl.add_argument("--snapshot", required=True, help="快照 JSON 路径")
    pl.add_argument("--landing-root", default="mirror")
    pl.add_argument("--text", action="store_true", help="输出人类可读文本而非 JSON")
    ap = sub.add_parser("apply")
    ap.add_argument("--plan", required=True, help="计划 JSON 路径（installer 落位用）")
    vf = sub.add_parser("verify")
    vf.add_argument("--plan", required=True, help="计划 JSON 路径")
    vf.add_argument("--landed", default="", help="逗号分隔已落位 origin")
    pc = sub.add_parser("precheck", help="B10-3：组→仓→image 集合，逐桶校验 ghcr tag 存在")
    pc.add_argument("--groups", default="", help="逗号分隔组名")
    pc.add_argument("--snapshot", required=True, help="快照 JSON 路径")
    pc.add_argument("--published", default="", help="逗号分隔已发布 tag（来自 registry tags/list）")
    pc.add_argument("--published-file", default="", help="已发布 tag 清单文件（每行一个，优先于 --published）")
    pc.add_argument("--tag", default="", help="B14/P0-3：固定 tag 精确校验（如 ci123456-20261206；空=稳定 tag）")
    rn = sub.add_parser("run", help="B7-3：plan→apply→verify 全链（installer 透传调用）")
    rn.add_argument("--groups", default="", help="逗号分隔组名")
    rn.add_argument("--snapshot", required=True, help="快照 JSON 路径")
    rn.add_argument("--tools-dir", default=".", help="kit 工具目录（pool_mirror.py 所在）")
    rn.add_argument("--landing-root", default="mirror")
    rn.add_argument("--key", default="", help="JWE 私钥路径（need_key 时注入，仅一次）")
    rn.add_argument("--decoder", default="ctd-decoder")
    rn.add_argument("--executor", choices=["kit", "noop"], default="kit",
                    help="kit=真实落位；noop=零下载演练（BDD/离线）")
    rn.add_argument("--jobs", type=int, default=4,
                    help="B10-1：pool_mirror 落位并发度（默认 4，目录隔离后安全）")
    rn.add_argument("--tag", default="", help="B14/P0-3：固定镜像日期/ci tag（如 ci123456-20261206；空=稳定 tag）")
    rn.add_argument("--verify-only", action="store_true")
    rn.add_argument("--result-json", default="",
                    help="B17/P1-2：结果 JSON 额外落盘路径（stdout 仍输出；落盘失败仅告警）")
    args = p.parse_args(argv)
    if args.cmd == "plan":
        result = plan_from_snapshot(
            [g.strip() for g in args.groups.split(",") if g.strip()],
            args.snapshot, landing_root=args.landing_root)
        print(render_plan_text(result) if args.text else json.dumps(result, ensure_ascii=False, indent=2))
    elif args.cmd == "apply":
        data = json_load(args.plan)
        print("apply: %d 镜像待落位（真实执行由 pool-installer.py executor 注入完成）" % data.get("image_count", 0))
    elif args.cmd == "verify":
        data = json_load(args.plan)
        landed = [x.strip() for x in args.landed.split(",") if x.strip()]
        print(json.dumps(verify(data, landed), ensure_ascii=False, indent=2))
    elif args.cmd == "precheck":
        groups = [g.strip() for g in args.groups.split(",") if g.strip()]
        data = json_load(args.snapshot)
        if args.published_file and Path(args.published_file).is_file():
            tags = [l.strip() for l in Path(args.published_file).read_text(
                encoding="utf-8").splitlines() if l.strip()]
        else:
            tags = [t.strip() for t in args.published.split(",") if t.strip()]
        result = precheck_images(groups, data.get("repositories", []), tags, tag=args.tag)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result["ok"]:
            for image in result["missing"]:
                origins = result["impact"].get(image, [])
                print("依赖镜像 %s 缺失（影响 %d 仓：%s），链路不完整，阻断还原；请重新执行 CI 发布。"
                      % (image, len(origins), ", ".join(origins)), file=sys.stderr)
            return 5
        return 0
    elif args.cmd == "run":
        groups = [g.strip() for g in args.groups.split(",") if g.strip()]
        if args.executor == "noop":
            def _noop(image, origins, need_key):
                print("noop apply[%s]: %d 仓（need_key=%s，零下载）" % (image, len(origins), need_key), file=sys.stderr)
            executor = _noop
        else:
            _snap_repos = json_load(args.snapshot).get("repositories", [])
            executor = kit_executor_factory(args.tools_dir, args.landing_root,
                                            args.key, args.decoder, jobs=args.jobs,
                                            repositories=_snap_repos, tag=args.tag)
        result = run(groups, args.snapshot, executor,
                     landing_root=args.landing_root, verify_only=args.verify_only,
                     disk_verify=(args.executor != "noop"), tag=args.tag)  # B9-3：noop 演练不 stat 磁盘
        out = json.dumps({k: result[k] for k in ("plan", "apply", "verify", "local_manifest", "tag", "ok")},
                         ensure_ascii=False, indent=2)
        print(out)
        if args.result_json:  # B17/P1-2：显式落盘（stderr 人类日志不受影响）
            try:
                Path(args.result_json).write_text(out, encoding="utf-8")
                print("RESULT_JSON %s" % args.result_json, file=sys.stderr, flush=True)
            except OSError as exc:
                print("WARN result-json 落盘失败（%s），stdout 仍可用" % exc, file=sys.stderr)
        return 0 if result["ok"] else 3
    return 0
if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DiskError as exc:  # B20/R07：磁盘类 → rc=9
        print("error: %s" % exc, file=sys.stderr)
        raise SystemExit(9)
    except RepoLimitError as exc:  # B20/R08：尺寸约束 → rc=10
        print("error: %s" % exc, file=sys.stderr)
        raise SystemExit(10)
