import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
import argparse
import hashlib
import json
import sys
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Tuple
try:
    from openpyxl import load_workbook as _load_xlsx
except ImportError:  # pragma: no cover - excel mode is optional
    _load_xlsx = None
PROJECT_ROOT = _ROOT
CATALOGS_DIR = PROJECT_ROOT / "config" / "data"  # D2：数据迁入 config/data；旧 catalogs/ 已删除
DEFAULT_PROTOCOL = "https"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pool_config import (WORKBOOK as _CFG_WORKBOOK, SNAPSHOT as _CFG_SNAPSHOT,
                         MANIFEST_ROOT as _CFG_MANIFEST_ROOT, DATA_START_ROW as _CFG_DATA_ROW,
                         REPO_SYNC_J as _CFG_SYNC_J, retired_images as _cfg_retired_images,
                         OWNER as _CFG_OWNER)  # noqa: E402
MANIFEST_ROOT = PROJECT_ROOT / _CFG_MANIFEST_ROOT
DEFAULT_XLSX = PROJECT_ROOT / _CFG_WORKBOOK
DEFAULT_SNAPSHOT = PROJECT_ROOT / _CFG_SNAPSHOT
DATA_START_ROW = _CFG_DATA_ROW
from pool_registry import BIG_PREFIX as _BIG_PREFIX  # noqa: E402  B20/R08：big-* 人工例外桶
from pool_manifest import render_manifest as _shared_render_manifest, render_project as _render_project  # noqa: E402
render_project = _render_project  # B9-1：显式 re-export 供 BDD/既有调用方
INCLUDE_HEADERS = ["manifests/_remotes.xml", "manifests/_base.xml"]
QUICKSTART_EXAMPLES = {
    "manifests/examples/quickstart-https.xml": {"repo_name": "bazelbuild/examples.git", "protocol": "https"},
    "manifests/examples/quickstart-zeek-zhao.xml": {"repo_name": "zeek-zhao/docker-sample.git", "protocol": "https"},
}
REPO_COLUMNS = [
    "name", "path", "branch", "platform", "仓库属性", "topic",
    "groups_manual", "linkfiles", "description", "purpose", "标签分类", "note",
    "image",  # B7-1/D2：机器列（生成覆盖；人工 big-<仓名> 例外桶保留不覆盖，B20/R08）
]
MACHINE_COLUMNS = {"image"}
REMOTE_COLUMNS = ["platform", "https_url", "git_url", "proxy_https_url"]
VALID_PROTOCOLS = {"", "https", "git"}
NAME_RE = re.compile(r"^[^/\s]+(/[^/\s]+)?\.git$")
def slugify(value: str) -> str:
    slug = value.strip().lower()
    for old, new in (("c/c++", "c-cpp"), ("c++", "cpp"), (" ", "-"), ("/", "-"), ("+", "p"), (".", "-")):
        slug = slug.replace(old, new)
    return re.sub(r"-+", "-", slug).strip("-")
def unique(values: Iterable[str]) -> List[str]:
    return list(dict.fromkeys(v for v in values if v))
def get_owner(repo_name: str) -> str:
    return repo_name.partition("/")[0]
IMAGE_PRIVATE = "private"
IMAGE_OTHER = "other"
def derive_image(repo: Dict, self_owner: str = "") -> str:
    if str(repo.get("仓库属性") or "").strip() == "private":
        return IMAGE_PRIVATE
    if self_owner and get_owner(str(repo.get("name") or "")) == self_owner:
        return "zeek"
    return slugify(repo.get("topic") or "") or IMAGE_OTHER
def derive_groups(repo: Dict, self_owner: str) -> List[str]:
    groups = list(repo.get("groups") or [])
    if self_owner and get_owner(str(repo.get("name") or "")) == self_owner:
        return unique([g for g in groups if g in ("public", "private")])
    if not groups:
        groups.append("other")
    return unique(groups)
def data_gate(repositories: List[Dict], build_matrix: List[str]) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    matrix = set(build_matrix or [])
    seen_ob: Dict[Tuple[str, str], int] = {}
    seen_path: Dict[str, int] = {}
    for i, r in enumerate(repositories, 1):
        origin = str(r.get("name") or "").strip()
        branch = str(r.get("branch") or "").strip()
        path = str(r.get("path") or "").strip()
        image = str(r.get("image") or "").strip()
        groups = r.get("groups") or []
        private = str(r.get("仓库属性") or "").strip() == "private"
        if not origin:
            errors.append("row %d: origin（name）为空" % i)
        key = (origin, branch)
        if key in seen_ob:
            errors.append("row %d: origin 重复且 branch 相同：%s @ %s（首见 row %d）" % (i, origin, branch, seen_ob[key]))
        else:
            seen_ob[key] = i
        if path in seen_path:
            errors.append("row %d: path 重复：%s（首见 row %d）" % (i, path, seen_path[path]))
        else:
            seen_path[path] = i
        if matrix and image not in matrix:
            errors.append("row %d: image '%s' 不在构建矩阵" % (i, image))
        if private and image != IMAGE_PRIVATE and not image.startswith("mirror-"):
            errors.append("row %d: 私有仓 image 必须为 private（或 mirror-* 例外桶），实际 %s" % (i, image))
        if not private and image == IMAGE_PRIVATE:
            errors.append("row %d: 公开仓 image 不得为 private：%s" % (i, origin))
        if not groups:
            errors.append("row %d: 每仓至少 1 组（groups 为空）：%s" % (i, origin))
    return errors, []
def image_bucket_report(repositories: List[Dict], split_threshold_gb: float = 5.0) -> Dict:
    cnt: Dict[str, int] = defaultdict(int)
    for r in repositories:
        cnt[str(r.get("image") or "")] += 1
    return {"buckets": dict(sorted(cnt.items())), "over_threshold": {}}
def merge_catalogs(catalogs: List[Dict]) -> Dict:
    merged = {"remotes": {}, "owners": {}, "repositories": []}
    for catalog in catalogs:
        merged["remotes"].update(catalog.get("remotes", {}))
        merged["owners"].update(catalog.get("owners", {}))
        merged["repositories"].extend(catalog.get("repositories", []))
    return merged
def _s(value) -> str:
    return "" if value is None else str(value).strip()
def _split_groups(value: str) -> List[str]:
    return [part.strip() for part in value.split(",") if part.strip()]
def _split_linkfiles(value: str, row_no: int, errors: List[str]) -> List[Dict[str, str]]:
    if not value:
        return []
    items = []
    for part in (p.strip() for p in value.split(";")):
        if not part:
            continue
        if ":" not in part:
            errors.append(f"repos row {row_no}: linkfiles 语法错误（应为 src:dest，分号分隔）：{part}")
            continue
        src, dest = part.split(":", 1)
        items.append({"src": src.strip(), "dest": dest.strip()})
    return items
def load_from_excel(xlsx_path: Path, allow_missing_machine_cols: bool = False,
                    skip_gate: bool = False) -> Dict:
    if _load_xlsx is None:
        raise RuntimeError("openpyxl is required for --excel mode (pip install openpyxl)")
    errors: List[str] = []
    wb = _load_xlsx(xlsx_path, read_only=True, data_only=True)
    try:
        for sheet in ("repos", "remotes", "config", "readme"):
            if sheet not in wb.sheetnames:
                raise ValueError(f"缺少 sheet: {sheet}（实际: {wb.sheetnames}）")
        config: Dict[str, str] = {}
        for row in wb["config"].iter_rows(min_row=DATA_START_ROW, values_only=True):
            if row and _s(row[0]):
                config[_s(row[0])] = _s(row[1]) if len(row) > 1 else ""
        remotes: Dict[str, Dict[str, str]] = {}
        for row in wb["remotes"].iter_rows(min_row=DATA_START_ROW, values_only=True):
            platform = _s(row[0]) if row else ""
            if not platform:
                continue
            remotes[platform] = {
                "https": _s(row[1]) if len(row) > 1 else "",
                "git": _s(row[2]) if len(row) > 2 else "",
                "proxy_https": _s(row[3]) if len(row) > 3 else "",
            }
            if not remotes[platform]["https"] and not remotes[platform]["git"]:
                errors.append(f"remotes 行 {platform}: https_url/git_url 均为空")
        if not remotes:
            errors.append("remotes 表为空")
        ws = wb["repos"]
        header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
        missing = [c for c in REPO_COLUMNS if c not in header]
        if missing and not (allow_missing_machine_cols and all(c in MACHINE_COLUMNS for c in missing)):
            raise ValueError(f"repos 表缺少列: {missing}")
        idx = {name: header.index(name) for name in REPO_COLUMNS if name in header}
        repositories: List[Dict] = []
        seen_paths: Dict[str, int] = {}
        slug_seen: Dict[str, Dict[str, str]] = {"topic": {}}
        row_no = DATA_START_ROW - 1
        for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
            row_no += 1
            cells = {name: (_s(row[i]) if i < len(row) and row[i] is not None else "") for name, i in idx.items()}
            for name in REPO_COLUMNS:
                cells.setdefault(name, "")
            if not any(cells.values()):
                continue
            if cells["name"] == "合计":
                break  # 合计哨兵行之后无数据行
            name, path = cells["name"], cells["path"]
            if not NAME_RE.match(name):
                errors.append(f"repos row {row_no}: name 格式应为 owner/repo.git（或裸 repo.git）：{name}")
            if not path:
                errors.append(f"repos row {row_no}: path 为空")
            elif ".." in path.split("/"):
                errors.append(f"repos row {row_no}: path 不允许包含 ..：{path}")
            elif path.startswith("/"):
                errors.append(f"repos row {row_no}: path 不允许以 / 开头：{path}")
            if path in seen_paths:
                errors.append(f"repos row {row_no}: path 重复（与 row {seen_paths[path]}）：{path}")
            else:
                seen_paths[path] = row_no
            if cells["platform"] not in remotes:
                errors.append(f"repos row {row_no}: platform 不在 remotes 表：{cells['platform']}")
            topic_raw, topic_slug = cells["topic"], slugify(cells["topic"]) if cells["topic"] else ""
            if topic_raw and topic_slug:
                bucket = slug_seen["topic"]
                if topic_slug in bucket and bucket[topic_slug] != topic_raw:
                    errors.append(f"repos row {row_no}: topic slug 冲突：{topic_raw} 与 {bucket[topic_slug]} 同为 {topic_slug}")
                bucket[topic_slug] = topic_raw
            repositories.append({
                "name": name, "path": path, "branch": cells["branch"], "platform": cells["platform"],
                "topic": cells["topic"], "groups": _split_groups(cells["groups_manual"]),
                "linkfiles": _split_linkfiles(cells["linkfiles"], row_no, errors),
                "description": cells["description"], "purpose": cells["purpose"],
                "仓库属性": cells["仓库属性"], "标签分类": cells["标签分类"],
                "image": cells.get("image", ""), "note": cells["note"], "_row": row_no,
            })
        if errors:
            raise ValueError("Excel 校验失败（DSN §9）:\n" + "\n".join(errors))
        owners: Dict[str, Dict] = {}
        self_owner = config.get("self_owner", "")
        if self_owner and any(r["name"].startswith(self_owner + "/") for r in repositories):
            owners[self_owner] = {}
        for r in repositories:
            manual = str(r.get("image") or "").strip()
            r["image"] = manual if manual.startswith("mirror-") else derive_image(r, self_owner)
            r["groups"] = derive_groups(r, self_owner)
        build_matrix = sorted({r["image"] for r in repositories})
        if skip_gate:
            gate_errors, gate_warnings = [], []
        else:
            gate_errors, gate_warnings = data_gate(repositories, build_matrix)
        if gate_errors:
            raise ValueError("B0 数据门禁失败（构建中断）:\n" + "\n".join(gate_errors))
        for w in gate_warnings:
            print("WARN[B0 size]: %s" % w)
        return {"remotes": remotes, "owners": owners, "repositories": repositories, "config": config,
                "_use_proxy_https": config.get("use_proxy_https", "").upper() == "TRUE"}
    finally:
        wb.close()
def get_effective_protocol(config: Dict, repo: Dict, requested_protocol: str = None) -> str:
    return DEFAULT_PROTOCOL
def build_groups(config: Dict, repo: Dict, protocol: str) -> List[str]:
    repo_groups = repo.get("groups", [])
    if str(repo.get("name") or "").startswith(_CFG_OWNER + "/"):
        visibility = (repo.get("仓库属性") or "").strip()
        return unique([visibility] if visibility else repo_groups)
    derived = [repo["platform"], repo["topic"]]
    visibility = (repo.get("仓库属性") or "").strip()
    if visibility:
        derived.append(f"visibility-{visibility}")
    return unique(repo_groups + derived)
def build_project_entry(config: Dict, repo: Dict, requested_protocol: str = None) -> Dict:
    protocol = get_effective_protocol(config, repo, requested_protocol)
    branch = repo["branch"]
    return {"name": repo["name"], "path": repo["path"], "remote": f'{repo["platform"]}_{protocol}',
            "groups": build_groups(config, repo, protocol), "dest_branch": branch,
            "revision": f"refs/heads/{branch}", "linkfiles": repo.get("linkfiles", [])}
def find_repository(config: Dict, repo_name: str) -> Dict:
    for repo in config.get("repositories", []):
        if repo["name"] == repo_name:
            return repo
    raise KeyError(repo_name)
def render_xml_manifest(projects: List[Dict]) -> str:
    return _shared_render_manifest(projects, headers=INCLUDE_HEADERS)
def render_index_manifest(include_paths: Iterable[str]) -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<manifest>']
    lines += [f'    <include name="{p}" />' for p in include_paths]
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"
def render_hooks() -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest>\n'
            '    <include name="manifests/_remotes.xml" />\n</manifest>\n')
def render_remotes(config: Dict) -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<manifest>', '    <!-- 使用 HTTPS 协议 -->']
    remotes = config.get("remotes", {})
    use_proxy = bool(config.get("_use_proxy_https"))
    for platform in sorted(remotes):
        entry = remotes[platform]
        fetch = entry["https"]
        if use_proxy and entry.get("proxy_https") and entry["proxy_https"] != fetch:
            lines.append(f'    <remote name="{platform}_https" fetch="{entry["proxy_https"]}" pushurl="{fetch}" />')
        else:
            lines.append(f'    <remote name="{platform}_https" fetch="{fetch}" />')
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"
def render_remotes_local() -> str:
    names = ("github_https", "gitee_https", "gitlab_https", "yoctoproject_https")
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<!-- 本地 mirror remote（B10/P1-2）：四原名，fetch 绝对路径由生成时注入，非 remote="pool" -->',
             '<manifest>']
    lines += ['    <remote name="%s" fetch="file://<mirror-root>/" />' % n for n in names]
    lines += ['    <default remote="%s" sync-j="%d" />' % (names[0], _CFG_SYNC_J), '</manifest>', '']
    return "\n".join(lines)
def _quickstart_examples(config: Dict) -> Dict[str, Dict[str, str]]:
    cfg = config.get("config") or {}
    https_repo, self_repo = cfg.get("quickstart_https_repo"), cfg.get("quickstart_self_repo")
    if not (https_repo and self_repo):
        return QUICKSTART_EXAMPLES
    return {"manifests/examples/quickstart-https.xml": {"repo_name": https_repo, "protocol": "https"},
            "manifests/examples/quickstart-zeek-zhao.xml": {"repo_name": self_repo, "protocol": "https"}}
def build_render_plan(config: Dict) -> Dict[str, str]:
    plan: Dict[str, str] = {}
    by_platform: Dict[str, List[Dict]] = defaultdict(list)
    by_topic: Dict[str, List[Dict]] = defaultdict(list)
    by_group: Dict[str, List[Dict]] = defaultdict(list)  # B0.6/D12：选择单位=组
    for repo in config.get("repositories", []):
        project = build_project_entry(config, repo)
        is_own = get_owner(repo["name"]) == _CFG_OWNER
        if repo["platform"] and not is_own:
            by_platform[repo["platform"]].append(project)
        topic_slug = slugify(repo["topic"])
        if topic_slug and not is_own:
            by_topic[topic_slug].append(project)
        groups = [str(g).strip() for g in (repo.get("groups") or []) if str(g).strip()]
        bucket = str(repo.get("image") or "").strip()
        primary = bucket if bucket.startswith("mirror") else (groups[0] if groups else "other")
        by_group[primary].append(project)
    plan["manifests/remotes/remotes-public.xml"] = render_remotes(config)
    plan["manifests/remotes/remotes-local.xml"] = render_remotes_local()
    plan["manifests/_remotes.xml"] = render_remotes(config)
    plan["manifests/_base.xml"] = render_hooks()
    for group, projects in sorted(by_group.items()):
        plan[f"manifests/include/group-{group}.xml"] = _shared_render_manifest(projects, headers=())
    for platform, projects in sorted(by_platform.items()):
        plan[f"manifests/generated/by-platform/{platform}.xml"] = render_xml_manifest(projects)
    for topic, projects in sorted(by_topic.items()):
        plan[f"manifests/generated/by-topic/{topic}.xml"] = render_xml_manifest(projects)
    for path, example in _quickstart_examples(config).items():
        try:
            repo = find_repository(config, example["repo_name"])
        except KeyError:
            print("WARN: quickstart 示例引用的仓库不在快照中，跳过 %s: %s" % (path, example["repo_name"]))
            continue
        plan[path] = render_xml_manifest([build_project_entry(config, repo, example["protocol"])])
    group_includes = ["manifests/remotes/remotes-public.xml"] + [
        f"manifests/include/group-{g}.xml" for g in sorted(by_group)]
    plan["manifests/default.xml"] = render_index_manifest(group_includes)
    return plan
SNAPSHOT_REPO_ORDER = [
    "name", "path", "branch", "platform", "仓库属性", "topic",
    "groups", "linkfiles", "description", "purpose", "标签分类", "note", "image",
]
def compute_source_digest(repositories: List[Dict]) -> str:
    core = [{key: repo.get(key) for key in SNAPSHOT_REPO_ORDER if key != "image"} for repo in repositories]
    raw = json.dumps(core, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()
def export_snapshot(merged: Dict, out_path: Path) -> None:
    repositories = [{key: repo.get(key) for key in SNAPSHOT_REPO_ORDER}
                    for repo in merged.get("repositories", [])]
    payload = {
        "source_digest": compute_source_digest(repositories),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repositories": repositories,
        "remotes": {platform: {key: entry[key] for key in ("https", "git", "proxy_https") if key in entry}
                    for platform, entry in merged.get("remotes", {}).items()},
        "config": {**merged.get("config", {}), "retired_images": _cfg_retired_images()},
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
DOCS_ROW_FALLBACK = 2
def writeback_machine_columns(xlsx_path: Path, merged: Dict,
                              size_overrides: Dict[str, float] = None) -> List[str]:
    if _load_xlsx is None:
        raise RuntimeError("openpyxl is required for --writeback (pip install openpyxl)")
    from openpyxl import load_workbook as _lw
    wb = _lw(xlsx_path)
    try:
        ws = wb["repos"]
        header = [c.value for c in ws[1]]
        img_col = header.index("image") + 1 if "image" in header else ws.max_column + 1
        ws.cell(row=1, column=img_col).value = "image"
        name_col = header.index("name") + 1 if "name" in header else 1
        ws.cell(row=DOCS_ROW_FALLBACK, column=img_col).value = (
            "机器生成列：private/topic/other，每次生成自动覆盖；"
            "人工填 big-<仓名> 表示大仓例外桶，生成时保留不覆盖（B20/R08）")
        by_name = {str(r.get("name") or "").strip(): r for r in merged.get("repositories", [])}
        touched: List[str] = []
        for row in range(DATA_START_ROW, ws.max_row + 1):
            nm = str(ws.cell(row=row, column=name_col).value or "").strip()
            repo = by_name.get(nm) if nm and nm != "合计" else None
            if not repo:
                continue
            if str(ws.cell(row=row, column=img_col).value or "").strip().startswith(_BIG_PREFIX):
                touched.append(nm)
                continue
            ws.cell(row=row, column=img_col).value = repo.get("image", "")
            touched.append(nm)
        wb.save(xlsx_path)
        return touched
    finally:
        wb.close()
def write_plan(root: Path, plan: Dict[str, str]) -> None:
    for relative_path, content in plan.items():
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _remove_orphans(root, plan)
def _remove_orphans(root: Path, plan: Dict[str, str]) -> None:
    for directory in (root / "manifests/include", root / "manifests/generated/by-topic"):
        if not directory.is_dir():
            continue
        for target in sorted(directory.glob("*.xml")):
            relative = str(target.relative_to(root))
            if relative not in plan:
                target.unlink()
def check_plan(root: Path, plan: Dict[str, str]) -> Tuple[bool, List[str]]:
    mismatches = [p for p, expected in plan.items()
                  if not (root / p).exists() or (root / p).read_text(encoding="utf-8") != expected]
    return not mismatches, mismatches
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate repo manifests from the Excel workbook (DSN D1/D2).")
    parser.add_argument("--catalogs-dir", type=Path, default=CATALOGS_DIR)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--excel", action="store_true", help="read config/data/manifests.xlsx instead of JSON catalogs")
    parser.add_argument("--xlsx", type=Path, default=DEFAULT_XLSX, help="Excel workbook path for --excel mode")
    parser.add_argument("--export-json", nargs="?", const=str(DEFAULT_SNAPSHOT), default=None,
                        help="export the Excel data as a JSON snapshot (requires --excel)")
    parser.add_argument("--bucket-report", action="store_true",
                        help="B0/B1 验收：输出 origin 唯一性 + image 分桶体积报告（requires --excel）")
    parser.add_argument("--writeback", action="store_true",
                        help="B7-1：把派生 image 列（+ --size-overrides 实测值）回写进 xlsx（requires --excel）")
    parser.add_argument("--size-overrides", type=Path, default=None,
                        help='B7-1：实测体积 JSON（{"name": mb}），配合 --writeback 写入缺 size 仓')
    parser.add_argument("--skip-deleted", action="store_true",
                        help="七件事-④：排除 deleted-repos.json 中记录的已删除仓库（autofill --mark-deleted 产出）")
    return parser.parse_args()
def main() -> int:
    args = parse_args()
    try:
        if not args.excel:
            print("必须使用 --excel 模式（legacy JSON 目录分支已退役）")
            return 2
        merged = load_from_excel(args.xlsx, allow_missing_machine_cols=args.writeback, skip_gate=args.writeback)
        if args.writeback:
            overrides = {}
            if args.size_overrides and args.size_overrides.is_file():
                payload = json.loads(args.size_overrides.read_text(encoding="utf-8"))
                overrides = payload.get("sizes", payload)
            touched = writeback_machine_columns(args.xlsx, merged, overrides)
            merged = load_from_excel(args.xlsx, skip_gate=True)
            if args.export_json:
                export_snapshot(merged, Path(args.export_json))
            print("B7-1 writeback: %d 仓 image 列已回写，size 实测覆盖 %d 仓，快照已刷新"
                  % (len(touched), len(overrides)))
            return 0
        if args.bucket_report:
            repos = merged.get("repositories", [])
            report = image_bucket_report(repos)
            origins = [str(r.get("name") or "") for r in repos]
            dup_origin = sorted({o for o in origins if origins.count(o) > 1})
            print("B0_REPORT origin_total=%d origin_unique=%d dup_origins=%s" %
                  (len(origins), len(set(origins)), dup_origin))
            print("B0_REPORT buckets=%d distribution=%s" %
                  (len(report["buckets"]), json.dumps(report["buckets"], ensure_ascii=False)))
            print("B0_REPORT bucket_mb=%s" % json.dumps(report["mb"], ensure_ascii=False))
            print("B0_REPORT over_threshold=%s" % json.dumps(report["over_threshold"], ensure_ascii=False))
            return 0
        if args.export_json:
            export_snapshot(merged, Path(args.export_json))
        if args.skip_deleted:
            del_path = Path("config/data/deleted-repos.json")
            if del_path.is_file():
                deleted = set(json.loads(del_path.read_text(encoding="utf-8")))
                repos = merged.get("repositories", [])
                before = len(repos)
                merged["repositories"] = [r for r in repos if str(r.get("name") or "") not in deleted]
                print("skip_deleted: %d -> %d 仓（剔除 %d 个已删除候选）"
                      % (before, len(merged["repositories"]), before - len(merged["repositories"])))
            else:
                print("skip_deleted: 无 config/data/deleted-repos.json，跳过")
        plan = build_render_plan(merged)
    except (ValueError, RuntimeError, KeyError, OSError) as exc:  # P2-7：KeyError/OSError 收口
        print(exc)
        return 1
    if args.check:
        valid, mismatches = check_plan(args.output, plan)
        if not valid:
            for mismatch in mismatches:
                print(mismatch)
            return 1
        return 0
    write_plan(args.output, plan)
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
