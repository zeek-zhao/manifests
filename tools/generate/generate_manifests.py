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
CATALOGS_DIR = PROJECT_ROOT / "config" / "data"  # --catalogs-dir 默认值（D2：数据迁入 config/data；旧 catalogs/ 已删除）
DEFAULT_PROTOCOL = "https"

# 审计 P0-2/D3：project 渲染下沉共享层 pool_manifest.py（构建/还原两侧单一实现）
sys.path.insert(0, str(Path(__file__).resolve().parent))
# C-1：路径与数据起始行以 config.yaml 为权威源，经 pool_config 读取；保留 PROJECT_ROOT 绝对化。
from pool_config import (WORKBOOK as _CFG_WORKBOOK, SNAPSHOT as _CFG_SNAPSHOT,
                         MANIFEST_ROOT as _CFG_MANIFEST_ROOT, DATA_START_ROW as _CFG_DATA_ROW,
                         REPO_SYNC_J as _CFG_SYNC_J, retired_images as _cfg_retired_images,
                         OWNER as _CFG_OWNER)  # noqa: E402  (N7：自有仓 groups 收敛)
MANIFEST_ROOT = PROJECT_ROOT / _CFG_MANIFEST_ROOT
DEFAULT_XLSX = PROJECT_ROOT / _CFG_WORKBOOK
DEFAULT_SNAPSHOT = PROJECT_ROOT / _CFG_SNAPSHOT
DATA_START_ROW = _CFG_DATA_ROW
from pool_registry import BIG_PREFIX as _BIG_PREFIX  # noqa: E402  (B20/R08：big-* 人工例外桶)
from pool_manifest import render_manifest as _shared_render_manifest  # noqa: E402
from pool_manifest import render_project as _render_project  # noqa: E402  (B9-1：别名中转，下行显式导出)
render_project = _render_project  # B9-1：显式 re-export 供 BDD/既有调用方；pyflakes 不再告警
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
    "name", "path", "branch", "platform", "仓库属性", "topic",
    "groups_manual", "linkfiles", "description", "purpose", "标签分类", "note",
    "image",  # B7-1/D2：机器列（生成覆盖；人工 big-<仓名> 例外桶保留不覆盖，B20/R08）
]
# B7-1：机器列集合（--writeback 前允许缺失，由 writeback 补齐）。
# B20/R15：size 三级语义列（仓库大小(MB)/size_source/size_reason）与 language /
# contents / relations / suggested_action 已从 Excel 退役，不再作为列存在。
MACHINE_COLUMNS = {"image"}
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


# ---- B0 数据层：image 机器列 / groups 派生 / 数据门禁 ----
# D3/D4：私有仓一律 private；公开仓 image=topic(slug)，无 topic→other。
IMAGE_PRIVATE = "private"
IMAGE_OTHER = "other"


def derive_image(repo: Dict, self_owner: str = "") -> str:
    """D3/D4：派生机器列 image。私有→private；owner=self→zeek（B16 独立桶，用户拍板
    「所有 owner 是 zeek-zhao 的就是 zeek」）；否则 topic slug；否则 other。

    纯函数：不写 Excel/xlsx，返回值经 load_from_excel/export_snapshot 注入快照。
    private 优先于 zeek：私有仓保持专桶（加密面不变），公开 zeek 仓全量入 zeek 桶。
    """
    if str(repo.get("仓库属性") or "").strip() == "private":
        return IMAGE_PRIVATE
    if self_owner and get_owner(str(repo.get("name") or "")) == self_owner:
        return "zeek"
    return slugify(repo.get("topic") or "") or IMAGE_OTHER


def derive_groups(repo: Dict, self_owner: str) -> List[str]:
    """B0.3：保留人工 groups，补 zeek（self_owner 名下）与 other（全空者）。

    D5：owner 组名 ZEEK（slug zeek）为普通组，不再用 owner-<name> / 特殊 0 编号。
    """
    groups = list(repo.get("groups") or [])
    # N7（用户裁定）：自有仓 groups 只保留 public/private 顶层组——不再补 zeek/other；
    # 其余组不得包含 owner 自有仓。
    if self_owner and get_owner(str(repo.get("name") or "")) == self_owner:
        return unique([g for g in groups if g in ("public", "private")])
    if not groups and "other" not in groups:
        groups.append("other")
    return unique(groups)


def data_gate(repositories: List[Dict], build_matrix: List[str]) -> Tuple[List[str], List[str]]:
    """B0.4 / B7-1 / §1 数据门禁。返回 (errors, warnings)。

    B20/R15：体积列已从 Excel 退役，构建期由 pool_build._du_mb 实测（R08）。
    红线：私有仓 image!=private / 公开仓 image==private → error；每仓至少 1 组 / path 重复 /
      origin 重复且 branch 相同 → error。
    """
    errors: List[str] = []
    warnings: List[str] = []
    matrix = set(build_matrix or [])
    seen_origin_branch: Dict[Tuple[str, str], int] = {}
    seen_path: Dict[str, int] = {}
    for i, r in enumerate(repositories):
        origin = str(r.get("name") or "").strip()
        branch = str(r.get("branch") or "").strip()
        path = str(r.get("path") or "").strip()
        image = str(r.get("image") or "").strip()
        groups = r.get("groups") or []
        private = str(r.get("仓库属性") or "").strip() == "private"
        if not origin:
            errors.append("row %d: origin（name）为空" % (i + 1))
        key = (origin, branch)
        if key in seen_origin_branch:
            errors.append("row %d: origin 重复且 branch 相同：%s @ %s（首见 row %d）"
                          % (i + 1, origin, branch, seen_origin_branch[key]))
        else:
            seen_origin_branch[key] = i + 1
        if path in seen_path:
            errors.append("row %d: path 重复：%s（首见 row %d）" % (i + 1, path, seen_path[path]))
        else:
            seen_path[path] = i + 1
        if matrix and image not in matrix:
            errors.append("row %d: image '%s' 不在构建矩阵" % (i + 1, image))
        # feat/ci-seven-things：mirror-* 人工例外桶不受公私规则约束（同 big-* 语义）
        is_mirror = image.startswith("mirror-")
        if private and image != IMAGE_PRIVATE and not is_mirror:
            errors.append("row %d: 私有仓 image 必须为 private（或 mirror-* 例外桶），实际 %s"
                          % (i + 1, image))
        if not private and image == IMAGE_PRIVATE:
            errors.append("row %d: 公开仓 image 不得为 private：%s" % (i + 1, origin))
        # 每仓至少 1 组（derive_groups 保证 all-empty → other，此处防人工清空）
        if not groups:
            errors.append("row %d: 每仓至少 1 组（groups 为空）：%s" % (i + 1, origin))
        # B20/R15：体积列已从 Excel 退役（构建期 pool_build._du_mb 实测，R08）。
    return errors, warnings


def image_bucket_report(repositories: List[Dict], split_threshold_gb: float = 5.0) -> Dict:
    """B0/B1 验收：image 分桶报告（桶数、每桶仓数）。

    B20/R15：体积列已从 Excel 退役，桶体积由构建期 pool_build._du_mb 实测，
    此处只报桶/仓计数（超限判定移至构建侧 R08，rc=10）。
    """
    cnt: Dict[str, int] = defaultdict(int)
    for r in repositories:
        im = str(r.get("image") or "")
        cnt[im] += 1
    return {
        "buckets": dict(sorted(cnt.items())),
        "over_threshold": {},
    }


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


def load_from_excel(xlsx_path: Path, allow_missing_machine_cols: bool = False,
                    skip_gate: bool = False) -> Dict:
    """Load the 4-sheet workbook into the generator's merged-catalog shape.

    Data source per DSN-20261128-001 (D1/D2); validation rules per DSN §9.
    Raises ValueError listing every violation with its Excel row number.

    B7-1：allow_missing_machine_cols=True 时容忍缺少 image 机器列（该列由
    --writeback 补齐；补列前的首次写回需要先读入旧表），缺失列按空串处理。
    skip_gate=True 跳过 B0 数据门禁（--writeback 修数据阶段门禁可能尚未满足，
    写回完成后的正式 --check 才是门禁落点）。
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
        # B20/R15：13 列全为必留列（无可选列；旧表缺列直接报错）。
        missing = [c for c in REPO_COLUMNS if c not in header]
        if missing:
            if allow_missing_machine_cols and all(c in MACHINE_COLUMNS for c in missing):
                # B7-1：仅允许缺 image 机器列（writeback 前首次读入），人工列缺失仍报错
                pass
            else:
                raise ValueError(f"repos 表缺少列: {missing}")
        idx = {name: header.index(name) for name in REPO_COLUMNS if name in header}
        repositories: List[Dict] = []
        seen_paths: Dict[str, int] = {}
        slug_seen: Dict[str, Dict[str, str]] = {"topic": {}}
        row_no = DATA_START_ROW - 1
        for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
            row_no += 1
            cells = {
                name: (_s(row[i]) if i < len(row) and row[i] is not None else "")
                for name, i in idx.items()
            }
            # B7-1：缺 machine 列（writeback 前）补空串，保证后续派生逻辑字段齐全
            for name in REPO_COLUMNS:
                if name not in cells:
                    cells[name] = ""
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
            topic_raw = cells["topic"]
            topic_slug = slugify(topic_raw) if topic_raw else ""
            if topic_raw and topic_slug:
                bucket = slug_seen["topic"]
                if topic_slug in bucket and bucket[topic_slug] != topic_raw:
                    errors.append(
                        f"repos row {row_no}: topic slug 冲突：{topic_raw} 与 {bucket[topic_slug]} 同为 {topic_slug}"
                    )
                bucket[topic_slug] = topic_raw
            repositories.append({
                "name": name,
                "path": path,
                "branch": cells["branch"],
                "platform": cells["platform"],
                "topic": cells["topic"],
                "groups": _split_groups(cells["groups_manual"]),
                "linkfiles": _split_linkfiles(cells["linkfiles"], row_no, errors),
                # B20/R15：contents/relations/suggested_action 已并入 description/note；
                # Excel 只保留合并后的两列（唯一人工源）。
                "description": cells["description"],
                "purpose": cells["purpose"],
                "仓库属性": cells["仓库属性"],
                "标签分类": cells["标签分类"],
                # feat/ci-seven-things：读入人工 image（mirror-* 例外桶在派生处判定保留）
                "image": cells.get("image", ""),
                "note": cells["note"],
                "_row": row_no,
            })
        if errors:
            raise ValueError("Excel 校验失败（DSN §9）:\n" + "\n".join(errors))

        owners: Dict[str, Dict] = {}
        self_owner = config.get("self_owner", "")
        if self_owner and any(r["name"].startswith(self_owner + "/") for r in repositories):
            owners[self_owner] = {}

        # B0：派生 image 机器列 + groups 补组（zeek/other），写回内存 catalog，
        # 供 export_snapshot 落盘到快照 JSON（运行时只读 JSON，D1）。
        # B7-1/D2：image 为纯机器列——无论 Excel 中该列被填了什么，一律用派生值覆盖，
        # 禁止人工修改（下次生成即纠正）。
        for r in repositories:
            _manual_img = str(r.get("image") or "").strip()
            _derived = derive_image(r, self_owner)
            # 用户裁定（feat/ci-seven-things）：人工填 mirror-* 前缀桶与 big-* 同为
            # 人工例外桶，保留不覆盖——mirror 打包每仓只归一个桶，需要人工可指定。
            r["image"] = _manual_img if _manual_img.startswith("mirror-") else _derived
            r["groups"] = derive_groups(r, self_owner)
        # B0.4 数据门禁：image 构建矩阵来自派生结果的唯一集合（D4：topic+other+private）。
        build_matrix = sorted({r["image"] for r in repositories})
        if skip_gate:
            gate_errors, gate_warnings = [], []
        else:
            gate_errors, gate_warnings = data_gate(repositories, build_matrix)
        if gate_errors:
            raise ValueError("B0 数据门禁失败（构建中断）:\n" + "\n".join(gate_errors))
        for w in gate_warnings:
            print("WARN[B0 size]: %s" % w)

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
    # N7（用户裁定）：owner 自有仓 groups 只保留 public/private 两个顶层组，
    # platform/topic 派生组一律不再挂到自有仓（其余组不得包含我的仓库）。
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


def render_remotes_local() -> str:
    """B10/P1-2：本地清单 remote 模板——四个原名（github/gitee/gitlab/yoctoproject）。

    fetch 用 `file://<mirror-root>/` 占位；消费侧 / pool_manifest_repo 生成时注入
    绝对路径（<landing>/）。禁止 remote="pool"（B7-4/B10 红线）。
    与 remotes-public.xml 唯一差异即 fetch 指向本地镜像目录。
    """
    names = ("github_https", "gitee_https", "gitlab_https", "yoctoproject_https")
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<!-- 本地 mirror remote（B10/P1-2）：四原名，fetch 绝对路径由生成时注入，非 remote="pool" -->',
        '<manifest>',
    ]
    for name in names:
        lines.append('    <remote name="%s" fetch="file://<mirror-root>/" />' % name)
    lines.append('    <default remote="%s" sync-j="%d" />' % (names[0], _CFG_SYNC_J))
    lines.append('</manifest>')
    lines.append('')
    return "\n".join(lines)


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
    by_topic: Dict[str, List[Dict]] = defaultdict(list)
    by_owner: Dict[str, List[Dict]] = defaultdict(list)
    by_group: Dict[str, List[Dict]] = defaultdict(list)  # B0.6/D12：选择单位=组

    for repo in config.get("repositories", []):
        project = build_project_entry(config, repo)
        owner = get_owner(repo["name"])
        # N7（用户裁定）：自有仓不进 by-topic/by-platform 主题分片——其余组不得包含
        # 我的仓库；自有仓只出现在 by-owner 与 by-group（public/private）分片。
        is_own = owner == _CFG_OWNER
        if repo["platform"] and not is_own:
            by_platform[repo["platform"]].append(project)
        topic_slug = slugify(repo["topic"])
        if topic_slug and not is_own:
            by_topic[topic_slug].append(project)
        if owner in config.get("owners", {}):
            by_owner[owner].append(project)
        # D6/D12：组是选择单位，每个组一个 include 分片（default.xml 按所选组拼装）。
        # 用户裁定（feat/ci-seven-things）：mirror/docker 打包时每仓只能归一个组分片，
        # 否则同一 path 在 default.xml 重复 → repo init fatal duplicate path。
        # 分片归属取唯一 primary：image 为 mirror 前缀桶优先，否则取 groups 第一个。
        _groups = [str(g).strip() for g in (repo.get("groups") or []) if str(g).strip()]
        _bucket = str(repo.get("image") or "").strip()
        primary = _bucket if _bucket.startswith("mirror") else (_groups[0] if _groups else "other")
        by_group[primary].append(project)

    # B0.6：remotes 拆两版——public（https，拉源码）/ local（file:// mirror，D11 ②）。
    plan["manifests/remotes/remotes-public.xml"] = render_remotes(config)
    plan["manifests/remotes/remotes-local.xml"] = render_remotes_local()
    # 兼容保留旧路径钩子（by-* 分片仍 include 它们；历史消费脚本可能引用）。
    plan["manifests/_remotes.xml"] = render_remotes(config)
    plan["manifests/_base.xml"] = render_hooks()

    # B0.6：每 group 一个 include 分片（无 headers，纯 project 列表）。
    for group, projects in sorted(by_group.items()):
        plan[f"manifests/include/group-{group}.xml"] = _shared_render_manifest(projects, headers=())

    for platform, projects in sorted(by_platform.items()):
        plan[f"manifests/generated/by-platform/{platform}.xml"] = render_xml_manifest(projects)
    for topic, projects in sorted(by_topic.items()):
        plan[f"manifests/generated/by-topic/{topic}.xml"] = render_xml_manifest(projects)
    for owner, projects in sorted(by_owner.items()):
        plan[f"manifests/generated/by-owner/{owner}.xml"] = render_xml_manifest(projects)

    for path, example in _quickstart_examples(config).items():
        try:
            repo = find_repository(config, example["repo_name"])
        except KeyError:
            # P1-6 附加防呆：Excel 演进删除/改名仓后 quickstart 引用断链——跳过并告警，不炸全量生成
            print("WARN: quickstart 示例引用的仓库不在快照中，跳过 %s: %s" % (path, example["repo_name"]))
            continue
        project = build_project_entry(config, repo, example["protocol"])
        plan[path] = render_xml_manifest([project])

    # D12/B0.6：default.xml 仅放 include（remotes-public + 全部 group 分片）；
    # default-local.xml 只差 remotes include 一行（指向 remotes-local）。
    # PLN-20261210-001/TC13b：repo <include> 相对清单仓根解析——清单在 manifests/ 子目录，
    # include 路径必须带 manifests/ 前缀，否则远端 repo init -m manifests/default.xml 报
    # 「include doesn't exist」（存量 bug，实链验证抓出）。
    group_includes = ["manifests/remotes/remotes-public.xml"] + [
        f"manifests/include/group-{g}.xml" for g in sorted(by_group)
    ]
    local_includes = ["manifests/remotes/remotes-local.xml"] + [
        f"manifests/include/group-{g}.xml" for g in sorted(by_group)
    ]
    plan["manifests/default.xml"] = render_index_manifest(group_includes)
    plan["manifests/default-local.xml"] = render_index_manifest(local_includes)
    return plan


SNAPSHOT_REPO_ORDER = [
    "name", "path", "branch", "platform", "仓库属性", "topic",
    "groups", "linkfiles", "description", "purpose", "标签分类", "note", "image",
    # B20/R15：language / contents / relations / suggested_action / 仓库大小(MB) /
    # size_source / size_reason 已随 Excel 列退役，不再进入快照。
]


def compute_source_digest(repositories: List[Dict]) -> str:
    """B0.5：Excel 人工内容摘要（不含 image/generated_at 等机器字段）。

    check_snapshot_sync 只校验本 digest，不再逐字段比对。
    """
    core = []
    for repo in repositories:
        core.append({key: repo.get(key) for key in SNAPSHOT_REPO_ORDER if key != "image"})
    raw = json.dumps(core, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def export_snapshot(merged: Dict, out_path: Path) -> None:
    repositories = []
    for repo in merged.get("repositories", []):
        item = {key: repo.get(key) for key in SNAPSHOT_REPO_ORDER}
        repositories.append(item)
    payload = {
        "source_digest": compute_source_digest(repositories),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repositories": repositories,
        "remotes": {
            platform: {
                key: entry[key]
                for key in ("https", "git", "proxy_https")
                if key in entry
            }
            for platform, entry in merged.get("remotes", {}).items()
        },
        "config": {
            **merged.get("config", {}),
            # B17/D4：退役镜像名单随快照下发（单一源链 config.yaml → 快照 → 消费侧
            # 组菜单过滤）；离线 kit 无 config.yaml 时消费侧回退 pool_config 内置名单。
            "retired_images": _cfg_retired_images(),
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # TSK-007 #1: Chinese characters are written as-is (no \uXXXX escapes);
    # the pretty-format-json hook now runs with --no-ensure-ascii to match.
    out_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def writeback_machine_columns(xlsx_path: Path, merged: Dict,
                              size_overrides: Dict[str, float] = None) -> List[str]:
    """B7-1：把派生 image 列回写进 xlsx 的 repos 表。

    - image 列：机器生成，值=derive_image 结果；表头保持纯 'image'，
      「机器生成，请勿修改」说明写在第 2 行列说明行（避免破坏列名精确匹配）；
      人工填 big-<仓名> 的例外桶保留不覆盖（B20/R08）。
    - size_overrides：B20/R15 已退役（体积列不再存在于 Excel），参数保留仅用于
      兼容旧调用方，实际不做任何写入。
    返回被写入的仓库名列表（供日志/校验）。写回后需重新 export_snapshot 以刷新 digest。
    """
    if _load_xlsx is None:
        raise RuntimeError("openpyxl is required for --writeback (pip install openpyxl)")
    from openpyxl import load_workbook as _lw
    size_overrides = size_overrides or {}
    wb = _lw(xlsx_path)
    try:
        ws = wb["repos"]
        header = [c.value for c in ws[1]]
        # 定位/追加 image 列（放 note 之后，作为最后一列）
        if "image" in header:
            img_col = header.index("image") + 1
        else:
            img_col = ws.max_column + 1
            ws.cell(row=1, column=img_col).value = "image"
        # B7-1：表头保持纯 'image'（load_from_excel 精确匹配列名）；
        # "机器生成"说明写到第 2 行列说明，不改表头（否则重读报缺列）
        ws.cell(row=1, column=img_col).value = "image"
        name_col = header.index("name") + 1 if "name" in header else 1
        # 第 2 行列说明
        ws.cell(row=DOCS_ROW_FALLBACK, column=img_col).value = (
            "机器生成列：private/topic/other，每次生成自动覆盖；"
            "人工填 big-<仓名> 表示大仓例外桶，生成时保留不覆盖（B20/R08）")
        by_name = {str(r.get("name") or "").strip(): r for r in merged.get("repositories", [])}
        touched: List[str] = []
        for row in range(DATA_START_ROW, ws.max_row + 1):
            nm = str(ws.cell(row=row, column=name_col).value or "").strip()
            if not nm or nm == "合计":
                continue
            repo = by_name.get(nm)
            if not repo:
                continue
            current = str(ws.cell(row=row, column=img_col).value or "").strip()
            if current.startswith(_BIG_PREFIX):
                # B20/R08：人工指定的 big-<仓名> 例外桶保留，生成不覆盖（不新增列）。
                touched.append(nm)
                continue
            ws.cell(row=row, column=img_col).value = repo.get("image", "")
            # B20/R15：size_overrides 已退役（无体积列可写），此处忽略。
            touched.append(nm)
        wb.save(xlsx_path)
        return touched
    finally:
        wb.close()


DOCS_ROW_FALLBACK = 2


def write_plan(root: Path, plan: Dict[str, str]) -> None:
    for relative_path, content in plan.items():
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _remove_orphans(root, plan)


def _remove_orphans(root: Path, plan: Dict[str, str]) -> None:
    """N7：删除 plan 之外的退役生成物（by-topic 退役分片 / 桶组变化后的 include 分片）。

    生成器只覆写不删除会留下旧口径文件（如 group-zeek.xml、by-topic/ai.xml），
    消费方 include 它们即回归旧分组。仅清理纯生成目录，不碰人工维护路径。
    """
    generated_dirs = (
        root / "manifests/include",
        root / "manifests/generated/by-topic",
    )
    for directory in generated_dirs:
        if not directory.is_dir():
            continue
        for target in sorted(directory.glob("*.xml")):
            relative = str(target.relative_to(root))
            if relative not in plan:
                target.unlink()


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
        help="read config/data/manifests.xlsx instead of JSON catalogs",
    )
    parser.add_argument(
        "--xlsx", type=Path, default=DEFAULT_XLSX,
        help="Excel workbook path for --excel mode (default: config/data/manifests.xlsx)",
    )
    parser.add_argument(
        "--export-json", nargs="?", const=str(DEFAULT_SNAPSHOT), default=None,
        help="export the Excel data as a JSON snapshot (requires --excel)",
    )
    parser.add_argument(
        "--bucket-report", action="store_true",
        help="B0/B1 验收：输出 origin 唯一性 + image 分桶体积报告（requires --excel）",
    )
    parser.add_argument(
        "--writeback", action="store_true",
        help="B7-1：把派生 image 列（+ --size-overrides 实测值）回写进 xlsx（requires --excel）",
    )
    parser.add_argument(
        "--size-overrides", type=Path, default=None,
        help='B7-1：实测体积 JSON（{"name": mb}），配合 --writeback 写入缺 size 仓',
    )
    parser.add_argument(
        "--skip-deleted", action="store_true",
        help="七件事-④：排除 config/data/deleted-repos.json 中记录的已删除仓库（autofill --mark-deleted 产出）",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.excel:
            # B7-1：--writeback 前 Excel 可能尚无 image 列，容忍读入（缺失列视为空）；
            # 修数据阶段跳过门禁（size 待回填），正式 --check 才是门禁落点
            merged = load_from_excel(args.xlsx, allow_missing_machine_cols=args.writeback,
                                     skip_gate=args.writeback)
            if args.writeback:
                overrides = {}
                if args.size_overrides and args.size_overrides.is_file():
                    payload = json.loads(args.size_overrides.read_text(encoding="utf-8"))
                    overrides = payload.get("sizes", payload)
                touched = writeback_machine_columns(args.xlsx, merged, overrides)
                # 写回后重读，确保快照 digest 基于最终 Excel 内容（含实测 size）；
                # 修数据阶段跳过门禁（size 可能仍缺，正式 --check 才是门禁落点）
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
        else:
            # P2-7/H2：legacy JSON 目录分支已退役（TSK-005），只保留 Excel 模式
            print("必须使用 --excel 模式（legacy JSON 目录分支已退役）")
            return 2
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
