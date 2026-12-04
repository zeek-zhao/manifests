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
import sys
import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

try:
    from openpyxl import load_workbook as _load_xlsx
except ImportError:  # pragma: no cover - excel mode is optional
    _load_xlsx = None


PROJECT_ROOT = _ROOT
CATALOGS_DIR = PROJECT_ROOT / "catalogs"  # --catalogs-dir 默认值（C4：MANIFEST_ROOT/DEFAULT_XLSX/DEFAULT_SNAPSHOT/SNAPSHOT_NAME 旧定义已删，统一由下方 config 注入）
DEFAULT_PROTOCOL = "https"

# 审计 P0-2/D3：project 渲染下沉共享层 pool_manifest.py（构建/还原两侧单一实现）
sys.path.insert(0, str(Path(__file__).resolve().parent))
# C-1：路径与数据起始行以 config.yaml 为权威源，经 pool_config 读取；保留 PROJECT_ROOT 绝对化。
from pool_config import (WORKBOOK as _CFG_WORKBOOK, SNAPSHOT as _CFG_SNAPSHOT,
                         MANIFEST_ROOT as _CFG_MANIFEST_ROOT, DATA_START_ROW as _CFG_DATA_ROW)  # noqa: E402
MANIFEST_ROOT = PROJECT_ROOT / _CFG_MANIFEST_ROOT
DEFAULT_XLSX = PROJECT_ROOT / _CFG_WORKBOOK
DEFAULT_SNAPSHOT = PROJECT_ROOT / _CFG_SNAPSHOT
DATA_START_ROW = _CFG_DATA_ROW
from pool_manifest import render_manifest as _shared_render_manifest  # noqa: E402
from pool_manifest import render_project  # noqa: E402,F401  (re-export 供既有调用方)
INCLUDE_HEADERS = ["manifests/_remotes.xml", "manifests/_base.xml"]  # P2-5：_hooks 名实不符改 _base
QUICKSTART_EXAMPLES = {
    "manifests/examples/quickstart-https.xml": {
        "repo_name": "bazelbuild/examples.git",
        "protocol": "https",  # TSK-015: 协议列已删除，全站统一 https
    },
    "manifests/examples/quickstart-zeek-zhao.xml": {
        "repo_name": "zeek-zhao/docker-sample.git",
        "protocol": "https",  # TSK-015: git 协议退役，统一 https
    },
}
REPO_COLUMNS = [
    "name", "path", "branch", "platform", "仓库属性", "topic", "language",
    "groups", "linkfiles", "description", "purpose", "contents", "relations",
    "标签分类", "仓库大小(MB)", "suggested_action", "note",
]
# 三行结构（TSK-009 D-2）：第 1 行表头、第 2 行列说明、第 3 行起数据。
# DATA_START_ROW 已由 config.yaml 经 pool_config 注入（C-1）。
REMOTE_COLUMNS = ["platform", "https_url", "git_url", "proxy_https_url"]
VALID_PROTOCOLS = {"", "https", "git"}
NAME_RE = re.compile(r"^[^/\s]+(/[^/\s]+)?\.git$")


def slugify(value: str) -> str:
    slug = value.strip().lower()
    replacements = {
        "c/c++": "c-cpp",
        "c++": "cpp",
        " ": "-",
        "/": "-",
        "+": "p",
        ".": "-",
    }
    for old, new in replacements.items():
        slug = slug.replace(old, new)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-")


def unique(values: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def get_owner(repo_name: str) -> str:
    owner, _, _ = repo_name.partition("/")
    return owner


def merge_catalogs(catalogs: List[Dict]) -> Dict:
    merged = {
        "remotes": {},
        "owners": {},
        "repositories": [],
    }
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
    for part in value.split(";"):
        part = part.strip()
        if not part:
            continue
        if ":" not in part:
            errors.append(f"repos row {row_no}: linkfiles 语法错误（应为 src:dest，分号分隔）：{part}")
            continue
        src, dest = part.split(":", 1)
        items.append({"src": src.strip(), "dest": dest.strip()})
    return items


def load_from_excel(xlsx_path: Path) -> Dict:
    """Load the 4-sheet workbook into the generator's merged-catalog shape.

    Data source per DSN-20261128-001 (D1/D2); validation rules per DSN §9.
    Raises ValueError listing every violation with its Excel row number.
    """
    if _load_xlsx is None:
        raise RuntimeError("openpyxl is required for --excel mode (pip install openpyxl)")
    errors: List[str] = []
    wb = _load_xlsx(xlsx_path, read_only=True, data_only=True)
    try:
        for sheet in ("repos", "remotes", "config", "readme"):
            if sheet not in wb.sheetnames:
                raise ValueError(f"缺少 sheet: {sheet}（实际: {wb.sheetnames}）")

        config: Dict[str, str] = {}
        ws = wb["config"]
        for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
            key = _s(row[0]) if row else ""
            if key:
                config[key] = _s(row[1]) if len(row) > 1 else ""

        remotes: Dict[str, Dict[str, str]] = {}
        ws = wb["remotes"]
        for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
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
        if missing:
            raise ValueError(f"repos 表缺少列: {missing}")
        idx = {name: header.index(name) for name in REPO_COLUMNS}
        repositories: List[Dict] = []
        seen_paths: Dict[str, int] = {}
        slug_seen: Dict[str, Dict[str, str]] = {"topic": {}, "language": {}}
        row_no = DATA_START_ROW - 1
        for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
            row_no += 1
            cells = {
                name: (_s(row[i]) if i < len(row) and row[i] is not None else "")
                for name, i in idx.items()
            }
            if not any(cells.values()):
                continue
            if cells["name"] == "合计":
                break  # TSK-015: 合计哨兵行之后无数据行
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
            size_raw = cells["仓库大小(MB)"]
            if size_raw:
                try:
                    size_val = float(size_raw)
                    if size_val < 0:
                        raise ValueError
                except ValueError:
                    errors.append(f"repos row {row_no}: 仓库大小(MB) 应为非负数（MB，保留 1 位小数）或留空：{size_raw}")
            for field in ("topic", "language"):
                raw = cells[field]
                slug = slugify(raw) if raw else ""
                if raw and slug:
                    bucket = slug_seen[field]
                    if slug in bucket and bucket[slug] != raw:
                        errors.append(
                            f"repos row {row_no}: {field} slug 冲突：{raw} 与 {bucket[slug]} 同为 {slug}"
                        )
                    bucket[slug] = raw
            repositories.append({
                "name": name,
                "path": path,
                "branch": cells["branch"],
                "platform": cells["platform"],
                "topic": cells["topic"],
                "language": cells["language"],
                "groups": _split_groups(cells["groups"]),
                "linkfiles": _split_linkfiles(cells["linkfiles"], row_no, errors),
                "description": cells["description"],
                "purpose": cells["purpose"],
                "contents": cells["contents"],
                "relations": cells["relations"],
                "仓库属性": cells["仓库属性"],
                "标签分类": cells["标签分类"],
                "仓库大小(MB)": cells["仓库大小(MB)"],
                "suggested_action": cells["suggested_action"],
                "note": cells["note"],
                "_row": row_no,
            })
        if errors:
            raise ValueError("Excel 校验失败（DSN §9）:\n" + "\n".join(errors))
        owners: Dict[str, Dict] = {}
        self_owner = config.get("self_owner", "")
        if self_owner and any(r["name"].startswith(self_owner + "/") for r in repositories):
            owners[self_owner] = {}
        return {
            "remotes": remotes,
            "owners": owners,
            "repositories": repositories,
            "config": config,
            "_use_proxy_https": config.get("use_proxy_https", "").upper() == "TRUE",
        }
    finally:
        wb.close()




def get_effective_protocol(config: Dict, repo: Dict, requested_protocol: str = None) -> str:
    """TSK-015: 协议列已删除，全站统一 https。保留签名以兼容既有调用。"""
    return DEFAULT_PROTOCOL


def build_groups(config: Dict, repo: Dict, protocol: str) -> List[str]:
    """手填 groups + platform + topic + visibility 派生组（TSK-008 #2）。

    visibility 组为生成时派生（不入 Excel 手填列，避免与 仓库属性 列双写失同步），
    组名直接跟随 仓库属性 列值（TSK-009 起值域为 public/private）：visibility-public /
    visibility-private；空值跳过。
    """
    repo_groups = repo.get("groups", [])
    derived = [repo["platform"], repo["topic"]]
    visibility = (repo.get("仓库属性") or "").strip()
    if visibility:
        derived.append(f"visibility-{visibility}")
    return unique(repo_groups + derived)


def build_project_entry(config: Dict, repo: Dict, requested_protocol: str = None) -> Dict:
    protocol = get_effective_protocol(config, repo, requested_protocol)
    branch = repo["branch"]
    return {
        "name": repo["name"],
        "path": repo["path"],
        "remote": f'{repo["platform"]}_{protocol}',
        "groups": build_groups(config, repo, protocol),
        "dest_branch": branch,
        "revision": f"refs/heads/{branch}",
        "linkfiles": repo.get("linkfiles", []),
    }


def find_repository(config: Dict, repo_name: str) -> Dict:
    for repo in config.get("repositories", []):
        if repo["name"] == repo_name:
            return repo
    raise KeyError(repo_name)


def render_xml_manifest(projects: List[Dict]) -> str:
    """清单头 + projects（渲染实现在共享层 pool_manifest.render_project）。"""
    return _shared_render_manifest(projects, headers=INCLUDE_HEADERS)


def render_index_manifest(include_paths: Iterable[str]) -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<manifest>']
    for include_path in include_paths:
        lines.append(f'    <include name="{include_path}" />')
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"


def render_hooks() -> str:
    return "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<manifest>',
            '    <include name="manifests/_remotes.xml" />',
            '</manifest>',
            '',
        ]
    )


def render_remotes(config: Dict) -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<manifest>']
    protocol_comments = {
        "git": "使用 Git over SSH 协议",
        "https": "使用 HTTPS 协议",
    }
    remotes = config.get("remotes", {})
    use_proxy_https = bool(config.get("_use_proxy_https"))
    for protocol in ["https"]:  # TSK-015: 仅 https remote
        lines.append(f'    <!-- {protocol_comments[protocol]} -->')
        for platform in sorted(remotes):
            entry = remotes[platform]
            fetch = entry[protocol]
            attrs = [f'name="{platform}_{protocol}"', f'fetch="{fetch}"']
            if protocol == "git":
                attrs.append(f'pushurl="{fetch}"')
            elif use_proxy_https and entry.get("proxy_https") and entry["proxy_https"] != fetch:
                # DSN §7.1 / K4: proxy only rewrites the https fetch URL;
                # pushurl always stays on the real address.
                attrs[1] = f'fetch="{entry["proxy_https"]}"'
                attrs.append(f'pushurl="{fetch}"')
            lines.append(f'    <remote {" ".join(attrs)} />')
        lines.append("")
    if lines[-1] == "":
        lines.pop()
    lines.append("</manifest>")
    return "\n".join(lines) + "\n"


def _quickstart_examples(config: Dict) -> Dict[str, Dict[str, str]]:
    cfg = config.get("config") or {}
    https_repo = cfg.get("quickstart_https_repo")
    self_repo = cfg.get("quickstart_self_repo")
    if https_repo and self_repo:
        return {
            "manifests/examples/quickstart-https.xml": {
                "repo_name": https_repo,
                "protocol": "https",  # TSK-015: 协议列已删除，全站统一 https
            },
            "manifests/examples/quickstart-zeek-zhao.xml": {
                "repo_name": self_repo,
                "protocol": "https",  # TSK-015: git 协议退役，统一 https
            },
        }
    return QUICKSTART_EXAMPLES


def build_render_plan(config: Dict) -> Dict[str, str]:
    plan: Dict[str, str] = {}
    by_platform: Dict[str, List[Dict]] = defaultdict(list)
    by_language: Dict[str, List[Dict]] = defaultdict(list)
    by_topic: Dict[str, List[Dict]] = defaultdict(list)
    by_owner: Dict[str, List[Dict]] = defaultdict(list)

    for repo in config.get("repositories", []):
        project = build_project_entry(config, repo)
        owner = get_owner(repo["name"])
        # by-protocol 维度已移除（TSK-009 D-6/REF-006）：协议是 remote 配置属性，
        # 不是选仓维度，default.xml 已含全部仓库。
        if repo["platform"]:
            by_platform[repo["platform"]].append(project)
        language_slug = slugify(repo["language"])
        if language_slug:
            by_language[language_slug].append(project)
        topic_slug = slugify(repo["topic"])
        if topic_slug:
            by_topic[topic_slug].append(project)
        if owner in config.get("owners", {}):
            by_owner[owner].append(project)

    plan["manifests/_remotes.xml"] = render_remotes(config)
    plan["manifests/_base.xml"] = render_hooks()

    include_index: List[str] = []
    for platform, projects in sorted(by_platform.items()):
        path = f"manifests/generated/by-platform/{platform}.xml"
        plan[path] = render_xml_manifest(projects)
        include_index.append(f"generated/by-platform/{platform}.xml")

    for language, projects in sorted(by_language.items()):
        path = f"manifests/generated/by-language/{language}.xml"
        plan[path] = render_xml_manifest(projects)
        include_index.append(f"generated/by-language/{language}.xml")

    for topic, projects in sorted(by_topic.items()):
        path = f"manifests/generated/by-topic/{topic}.xml"
        plan[path] = render_xml_manifest(projects)
        include_index.append(f"generated/by-topic/{topic}.xml")

    for owner, projects in sorted(by_owner.items()):
        path = f"manifests/generated/by-owner/{owner}.xml"
        plan[path] = render_xml_manifest(projects)
        include_index.append(f"generated/by-owner/{owner}.xml")

    for path, example in _quickstart_examples(config).items():
        try:
            repo = find_repository(config, example["repo_name"])
        except KeyError:
            # P1-6 附加防呆：Excel 演进删除/改名仓后 quickstart 引用断链——跳过并告警，不炸全量生成
            print("WARN: quickstart 示例引用的仓库不在快照中，跳过 %s: %s" % (path, example["repo_name"]))
            continue
        project = build_project_entry(config, repo, example["protocol"])
        plan[path] = render_xml_manifest([project])

    # P1-6：default.xml 改全量平铺（按 path 去重），消费者 repo init 直出全部仓，
    # 消除 include 索引间接层与历史重复 path；同仓重名（同 name 不同行）直接报错防呆。
    _seen = {}
    _flat: List[Dict] = []
    for repo in config.get("repositories", []):
        project = build_project_entry(config, repo)
        if project["path"] in _seen:
            raise ValueError("default.xml 平铺去重冲突：path 重复 %s（%s / %s）"
                             % (project["path"], _seen[project["path"]], repo["name"]))
        _seen[project["path"]] = repo["name"]
        _flat.append(project)
    plan["manifests/default.xml"] = render_xml_manifest(_flat)
    return plan


SNAPSHOT_REPO_ORDER = [
    "name", "path", "branch", "platform", "仓库属性", "topic", "language",
    "groups", "linkfiles", "description", "purpose", "contents", "relations",
    "标签分类", "仓库大小(MB)", "suggested_action", "note",
]


def export_snapshot(merged: Dict, out_path: Path) -> None:
    repositories = []
    for repo in merged.get("repositories", []):
        item = {key: repo.get(key) for key in SNAPSHOT_REPO_ORDER}
        repositories.append(item)
    payload = {
        "repositories": repositories,
        "remotes": {
            platform: {
                key: entry[key]
                for key in ("https", "git", "proxy_https")
                if key in entry
            }
            for platform, entry in merged.get("remotes", {}).items()
        },
        "config": merged.get("config", {}),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # TSK-007 #1: Chinese characters are written as-is (no \uXXXX escapes);
    # the pretty-format-json hook now runs with --no-ensure-ascii to match.
    out_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def write_plan(root: Path, plan: Dict[str, str]) -> None:
    for relative_path, content in plan.items():
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def check_plan(root: Path, plan: Dict[str, str]) -> Tuple[bool, List[str]]:
    mismatches = []
    for relative_path, expected in plan.items():
        target = root / relative_path
        actual = target.read_text(encoding="utf-8") if target.exists() else None
        if actual != expected:
            mismatches.append(relative_path)
    return not mismatches, mismatches


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate repo manifests from the Excel workbook (DSN D1/D2)."
    )
    parser.add_argument("--catalogs-dir", type=Path, default=CATALOGS_DIR)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--excel", action="store_true",
        help="read catalogs/manifests.xlsx instead of JSON catalogs",
    )
    parser.add_argument(
        "--xlsx", type=Path, default=DEFAULT_XLSX,
        help="Excel workbook path for --excel mode (default: catalogs/manifests.xlsx)",
    )
    parser.add_argument(
        "--export-json", nargs="?", const=str(DEFAULT_SNAPSHOT), default=None,
        help="export the Excel data as a JSON snapshot (requires --excel)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.excel:
            merged = load_from_excel(args.xlsx)
            if args.export_json:
                export_snapshot(merged, Path(args.export_json))
        else:
            # P2-7/H2：legacy JSON 目录分支已退役（TSK-005），只保留 Excel 模式
            print("必须使用 --excel 模式（legacy JSON 目录分支已退役）")
            return 2
        plan = build_render_plan(merged)
    except (ValueError, RuntimeError, KeyError, OSError) as exc:  # P2-7：KeyError/OSError 收口，不抛 traceback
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
