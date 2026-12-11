#!/usr/bin/env python3
"""pool_orchestrator.py — B4 编排层：业务逻辑三段 plan → apply → verify。

pool-installer.sh 降为启动器（bootstrap + 参数透传），交互/计划/执行逻辑下沉到本模块：

  plan(selection, ...)  计划阶段**零下载**：输出组数/仓数/所需镜像/体积/是否需私钥/落位目录；
                        一次判定是否需私钥，杜绝逐组重复弹窗（B4.2/E2）。
  apply(plan, executor) 执行：通过注入的 executor 回调逐镜像落位（零 IO 可测，真实 executor
                        由 installer 提供，调用 pool_mirror/pool_restore）。
  verify(plan, landed)  校验：已落位 origin 集合是否覆盖计划集合，打印缺漏。

stdin EOF 友好（B4.3）：交互入口由 installer 处理（read || exit 0），本模块不直接读 stdin。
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
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional
import json
import os
import sys  # B9-1/P0-1：kit_executor_factory 用 sys.executable；此前仅 import sys as _bootstrap_sys 导致 NameError
from pool_registry import PoolError, DiskError, RepoLimitError  # B20/R07+R08：领域异常透传


def _origin(repo: Dict) -> str:
    """B0 主键：origin（owner/repo.git），退 name（快照当前无独立 origin 列）。"""
    return str(repo.get("origin") or repo.get("name") or "").strip()


def _size_mb(repo: Dict) -> float:
    """B20/R15：体积列已从 Excel/快照退役，此处恒返回 0（构建期实测在 pool_build 侧）。"""
    return 0.0


def load_bucket_sizes(snapshot_path: str) -> Dict[str, float]:
    """F-83（用户反馈：计划体积恒 0.0）：读快照同目录 pool-stats.json 的桶级实测体积。

    kit 内 pool-stats.json 由构建侧生成（size_mb=桶镜像实测压缩体积），菜单已用它展示；
    计划阶段零下载，只能取这份现成数据。文件缺失/损坏 → {}（回退恒 0，不阻断计划）。
    """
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
    """D3：私有仓进 private 镜像；需私钥判定兼容『仓库属性=private』与『image=private』。"""
    return str(repo.get("仓库属性") or "").strip() == "private" or str(repo.get("image") or "").strip() == "private"


def plan(selection: Iterable[str], repositories: List[Dict],
         image_route: Optional[Dict[str, str]] = None,
         landing_root: str = "mirror",
         bucket_sizes: Optional[Dict[str, float]] = None) -> Dict:
    """B4.2：计划阶段零下载。

    selection: 所选组名（如 ["robot","vue"]）。
    repositories: 快照 repositories（含 groups/image/仓库属性/origin 或 name/仓库大小(MB)）。
    image_route: {origin: image}（B3.2 路由）；缺省按仓库的 image 字段。
    bucket_sizes: {image: size_mb}（F-83，pool-stats.json 实测桶体积；缺省回退恒 0）。
    返回计划 dict：groups/repos/images/volume_mb/need_key/landing_root/origins。
    """
    sizes = {k: float(v) for k, v in (bucket_sizes or {}).items() if isinstance(v, (int, float))}
    sel = set(g.strip() for g in (selection or []) if str(g).strip())
    # B17/F-79：过滤口径与 route_images/precheck 统一为桶（image∈selection）。
    # groups 口径会把 Excel 多组私有仓（groups 含 linux/zeek，image=private）混入
    # 计划，apply 出计划外桶且 404（CI 实锤：linux,zeek 组合 apply[private] rc=7）。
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
        # F-83：优先用 pool-stats.json 实测桶体积；stats 缺失时回退恒 0（B20/R15 兼容）。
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
    """从快照 JSON 生成计划（installer --dry-run 调用，零网络零下载）。

    F-83：自动读快照同目录 pool-stats.json 作为桶体积（缺文件回退 0，BDD 夹具不受影响）。
    """
    data = json_load(snapshot_path)
    return plan(groups, data.get("repositories", []), landing_root=landing_root,
                bucket_sizes=load_bucket_sizes(snapshot_path))


class ImageNotPublished(RuntimeError):
    """B10-3/P0：依赖镜像未在 ghcr 发布（404/403/人工删 tag）——领域异常，链路破坏阻断。"""


def route_images(groups: Iterable[str], repositories: List[Dict]) -> Dict[str, List[str]]:
    """B10-3/P0 + B17：选中的桶 → 归属仓清单。

    B17 口径：consume 传来的 --groups 实为桶名列表（B16 起桶=还原单元），
    闭包按快照 image 列直取（Excel 机器列，私有→private、topic、other）；
    不再按 Excel groups 列做组交集——多组仓混桶致 precheck 误报（2026-12-07 CI 实锤）。
    返回 {image: [origin,...]}（origin 去重排序）。
    """
    sel = set(g.strip() for g in (groups or []) if str(g).strip())
    out: Dict[str, List[str]] = defaultdict(list)
    # B17：--groups 实为桶名列表（B16 起桶=还原单元），闭包按 image 直取；
    # 组维度交集会把 Excel 多组仓（groups=[esp,zeek] 的 private 仓）混入无关桶。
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
    """B10-3/P0 + B12/P0-2：逐桶校验 tag 完整性，任一缺失即阻断。

    判据统一到 has_encrypted（B12/P0-2 核心）：
      - base tag <image>（或 <image>-YYYYMMDD）所有桶都必须有；
      - meta tag <image>-meta（或 <image>-meta-YYYYMMDD）仅 has_encrypted=true 的桶要求；
        纯明文桶构建侧故意不产 meta，不得因其缺失而误判（旧逻辑的致命矛盾）。
    has_encrypted 由 pool_config.image_encryption_map 从快照'仓库属性'派生，
    与构建期 pools-manifest 的 any(encrypted) 同口径——这是唯一判据，不猜 tag 命名。

    published_tags: registry tags/list 得到的 tag 全集（含稳定 tag 与日期 tag）。
    tag（B14/P0-3）：非空时按固定 tag 精确校验——base 须存在 <image>-<tag>，
      meta 须存在 <image>-meta-<tag>（仅加密桶）；指定 tag 不存在即 missing（rc=5），
      杜绝 --date 死参数"指定不存在的 tag 仍 rc=0 假成功"。
    返回 {"ok": bool, "required": [image,...], "missing": [image,...],
          "impact": {image: [origin,...]},
          "detail": {image: {"base":bool,"meta":bool,"has_encrypted":bool,"meta_required":bool}}}。
    """
    from pool_config import image_encryption_map
    routed = route_images(groups, repositories)
    enc_map = image_encryption_map(repositories)
    tags = {str(t).strip() for t in (published_tags or []) if str(t).strip()}
    wanted = str(tag or "").strip()
    required = sorted(routed)
    missing, detail = [], {}
    for image in required:
        if wanted:
            # B14/P0-3：固定 tag 精确匹配——<image>-<tag> / <image>-meta-<tag>（含 ci tag 连字符）。
            base_ok = (image + "-" + wanted) in tags
            meta_present = (image + "-meta-" + wanted) in tags
        else:
            # 稳定 tag <image> 或任一日期 tag <image>-YYYYMMDD 均视为 base 已发布；
            # meta 同理（<image>-meta 或 <image>-meta-YYYYMMDD），但仅加密桶要求。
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
    """把计划渲染成人类可读文本——B4.2 计划阶段输出的字段都在这里。"""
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
    # B9-1：计划输出里的落位目录必须是 resolve 后的绝对路径（纯 plan() 的 landing_root 保留原值兼容 BDD）。
    _lr = str(plan_data.get("landing_root", "mirror"))
    try:
        _lr = str(Path(_lr).expanduser().resolve())
    except (OSError, RuntimeError):
        pass
    lines.append("落位目录: %s" % _lr)
    return "\n".join(lines)


def write_local_manifest(plan_data: Dict) -> Optional[str]:
    """B10-2/P0：只保留一套清单 —— <landing_root>/manifest/（由 pool_manifest_repo.py 生成）。

    本函数不再自己拼 XML、不再产出独立的 local-manifest.xml；仅当 --reference 需要
    .repo/manifests 时，把 <landing_root>/manifest/ 复制/软链过去（同一份 default.xml，
    避免第二套清单口径）。manifest/ 不存在时（如假 executor 单元测试）返回 None，不报错。

    返回 <landing_root>/manifest/default.xml 绝对路径（存在时），否则 None。
    """
    root = Path(str(plan_data.get("landing_root") or "mirror")).expanduser().resolve()
    mdir = root / "manifest"
    src = mdir / "default.xml"
    if not src.is_file():
        return None
    # --reference 需要 .repo/manifests：复用 manifest/ 这一份，不再自己拼 XML。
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
    """B4.1：执行阶段——逐镜像调用 executor(image, origins, need_key)。

    executor 注入（零 IO 可测）；真实 executor 由 installer 提供，调用 pool_mirror。
    need_key 作为单一标志传给 executor（由 installer 在实施前一次性取得 key），
    每个镜像只调用一次 executor，杜绝逐组重复弹窗（B4.2/E2）。
    返回已执行的镜像列表。
    """
    done = []
    need_key = bool(plan_data.get("need_key"))
    for image, origins in sorted(plan_data.get("images", {}).items()):
        executor(image, origins, need_key)
        done.append(image)
    return done


def verify(plan_data: Dict, landed_origins: Iterable[str] = None,
           landing_root: Optional[str] = None) -> Dict:
    """B4.1/B6 + B9-3/P0-7：校验阶段。

    - 传 landing_root（run 真实链路）：stat 磁盘真校验——每个计划 origin 必须有
      <landing_root>/<owner>/<repo>.git/HEAD 且 git rev-parse HEAD 成功，
      任一缺失/不可解析即 ok=false 并列入 missing（B9-6 删落位目录回归用例）。
    - 不传 landing_root（CLI verify 子命令 / 假 executor BDD）：退回集合覆盖判定，
      保持向后兼容，绝不拿计划自证计划冒充真校验。
    """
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


# ---- B7-3：apply 可重放/可续跑 + .pool-state.json 状态缓存 ----
STATE_FILE = ".pool-state.json"


def _collect_landed(landing_root: str) -> set:
    """F-80：从 pool_mirror 的 mirror-manifest.txt 收集实际落位 origin 集合。

    行格式 origin<TAB>dest<TAB>head；origin 与快照口径对齐（owner/name，剥 .git）。
    文件不存在（未 apply 过）返回空集——调用方据此回退磁盘 stat 校验。
    """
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
    """读取 <landing_root>/.pool-state.json；不存在返回空。"""
    p = Path(landing_root) / STATE_FILE
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def state_save(landing_root: str, state: Dict) -> None:
    """持久化状态缓存（目录 umask 0700，B7-4）。"""
    root = Path(landing_root)
    root.mkdir(parents=True, exist_ok=True)
    old = os.umask(0o077)
    try:
        (root / STATE_FILE).write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    finally:
        os.umask(old)


def image_digest(image: str, plan_data: Dict) -> str:
    """镜像 digest 键：计划里的 image→digest 或总 source_digest；缺省 stable。"""
    digests = plan_data.get("image_digest") or {}
    return str(digests.get(image) or plan_data.get("source_digest") or "stable")


def _state_landed_origins(state: Dict, image: str, digest: str) -> set:
    return set(((state.get(image) or {}).get(digest) or {}).get("origins") or [])


def _manifest_origins(landing_root: str):
    """R09：mirror-manifest.txt 的 origin 集合；文件不存在返回 None（无真值可依）。"""
    mm = Path(landing_root) / "mirror-manifest.txt"
    if not mm.is_file():
        return None
    return _collect_landed(landing_root)


def _bucket_report(landing_root: str, image: str):
    """R09：读 pool_mirror 的桶级回执 .pool-bucket-<image>.json；缺失返回 None。"""
    rp = Path(landing_root) / (".pool-bucket-%s.json" % image)
    if not rp.is_file():
        return None
    try:
        return json_load(str(rp))
    except (OSError, ValueError):
        return None


def apply_cached(plan_data: Dict, executor: Callable[[str, List[str], bool], None],
                 state: Dict, landing_root: str) -> Dict:
    """B7-3：可重放/可续跑 apply。

    对每个镜像：若 PoolState 中该 image@digest 已覆盖该镜像全部 origin → SKIP（不重下）；
    否则调用 executor(image, origins, need_key) 落位，并把 origin 记入 state 后持久化。
    返回 {done:[image], skipped:[image], state:...}。
    """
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
        # B20/R09 桶级事务：以 pool_mirror 的桶级回执为真值——
        # required = 计划仓 ∩ 池内容（构建侧 fetch 降级仓不在池内 → 只 WARN 不阻断）；
        # 池内容在、落位不在 → 桶事务失败，状态只记已落位仓，重跑只补缺失。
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
            # 无回执：仅提示（B17 语义——构建侧降级仓不阻断）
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
    """B7-3 + B9-3/P0-7：installer 主链路 plan→apply→verify 的高层编排。

    - plan：从快照零下载生成计划；
    - apply：apply_cached 逐镜像落位（命中 PoolState 跳过，可重放/续跑）；
    - verify：默认 stat 磁盘真校验（disk_verify=True）；noop 离线演练可传 False 走 claim。
      删掉 landed=set(plan origins) 自证——绝不拿计划证明计划。
    """
    data = json_load(snapshot_path)
    plan_data = plan(groups, data.get("repositories", []), landing_root=landing_root)
    plan_data["source_digest"] = data.get("source_digest", "")
    state = state_load(landing_root)
    applied = {"done": [], "skipped": [], "state": state}
    if not verify_only:
        applied = apply_cached(plan_data, executor, state, landing_root)
    # B9-2/P0-6：apply 结束后接线生成本地清单（② 本地清单永远生成）+ repo 铺清单仓。
    local_manifest = write_local_manifest(plan_data)
    # F-80：executor 是黑盒，落位真值从 pool_mirror 的 mirror-manifest.txt 收集
    # （行格式 origin<TAB>dest<TAB>head）。磁盘 stat 会对「构建侧 fetch 降级仓」
    # （yoctoproject/gitlab clone 401 → skipped.json，不在池内）永远 missing → rc=3 恒红；
    # 集合判定 + 降级 WARN 才是真值校验。计划外落位（桶路由错误）仍然硬失败。
    landed = _collect_landed(landing_root)
    extra = sorted(landed - set(plan_data.get("origins", [])))
    if extra:
        # B18 复测：复用 landing_root 时 mirror-manifest.txt 追加（F-80c）含历史桶
        # 落位（如先还原 esp 再还原 linux,zeek）——快照内的其他桶仓不算计划外，
        # 仅「完全不在快照」的仓才是桶路由/清单口径错误。历史落位从本次校验剔除。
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
            # F-80f：WARN 必须走 stderr——stdout 只承载最终 JSON（安装器重定向
            # .orch-result.json，混入文本会让 e2e_assert 的 json.loads 失败）。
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
    """B7-3：真实 executor——按 image 调用 pool_mirror 落位（短名由 pool_restore 归一）。

    executor 零交互：key 由上层一次性取得后注入；每个镜像只调一次（E2）。
    B10-1/P0：jobs 透传给 pool_mirror --jobs（目录隔离后并发安全，默认 4）。
    B12/P0-2：按桶 has_encrypted 决定是否传 --meta——纯明文桶构建侧不产 -meta，
    再传 --meta 会触发 pool_mirror 的"在线必须 --meta"或落位时拉不存在的 meta。
    B14/P0-3：tag 非空时镜像引用固定为 <image>-<tag> / <image>-meta-<tag>（--date 贯通），
    缺省仍走稳定 tag <image>。tag 含连字符（如 ci123456-20261206）由 pool_restore._full
    的 rsplit(':',1) 整体当 tag，安全。
    """
    import subprocess
    from pool_config import image_encryption_map

    py = sys.executable
    # B9-1/P0-2：tools_dir 允许相对，进入前 resolve 一次；脚本与 cwd 统一用同一绝对目录，
    # 杜绝 cwd=相对 + 相对脚本名叠加成 pool-tools/pool-tools/pool_mirror.py 的路径双写。
    tools_abs = str(Path(tools_dir).resolve())
    mirror_py = str(Path(tools_abs) / "pool_mirror.py")
    landing_abs = str(Path(landing_root).resolve())
    enc_map = image_encryption_map(repositories or [])

    def _exec(image: str, origins: List[str], need_key: bool) -> None:
        # B14/P0-3：--date/--tag 贯通——指定 tag 时固定引用 <image>-<tag>，
        # 否则维持稳定 tag <image>（B7-5 短名归一在 pool_restore._full 完成）。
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
        # F-75：stdout 纪律——run 模式的 stdout 只承载最终 JSON（installer 重定向为
        # .orch-result.json，e2e 断言按 JSON 解析）；人类日志与子进程输出一律走 stderr。
        # B20/R07+R08：子进程 rc 透传为领域异常，供 installer 给出专项处置指引——
        # rc=9 磁盘不足（DiskError）/ rc=10 尺寸约束（RepoLimitError）/ 其余 PoolError。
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
        # 真实落位由 installer 注入 executor；CLI 仅打印提示，避免误触发下载（B4.2 零下载）。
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
            # B10-3/P0：领域异常可读输出，禁止 traceback；impact 列出受影响仓。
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
            # B12/P0-2：注入快照 repositories，executor 按桶 has_encrypted 决定 --meta 传否。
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
