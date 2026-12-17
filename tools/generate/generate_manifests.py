import sys as _bootstrap_sys; from pathlib import Path as _BootstrapPath; _HERE = _BootstrapPath(__file__).resolve().parent; _CHAINS = ('common', 'generate', 'sync', 'build', 'consume'); _TOOLS_ROOT = _HERE.parent if _HERE.name in _CHAINS and (_HERE.parent / 'common').is_dir() else _HERE
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path: _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == 'tools' else _TOOLS_ROOT; import argparse; import hashlib; import json; import sys; import re; from collections import defaultdict; from datetime import datetime, timezone; from pathlib import Path; from typing import Dict, Iterable, List, Tuple
try: from openpyxl import load_workbook as _load_xlsx
except ImportError: _load_xlsx = None
PROJECT_ROOT = _ROOT
CATALOGS_DIR = PROJECT_ROOT / 'config' / 'data'
DEFAULT_PROTOCOL = 'https'
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pool_config import WORKBOOK as _CFG_WORKBOOK, SNAPSHOT as _CFG_SNAPSHOT, MANIFEST_ROOT as _CFG_MANIFEST_ROOT, DATA_START_ROW as _CFG_DATA_ROW, REPO_SYNC_J as _CFG_SYNC_J, retired_images as _cfg_retired_images, OWNER as _CFG_OWNER
MANIFEST_ROOT = PROJECT_ROOT / _CFG_MANIFEST_ROOT
DEFAULT_XLSX = PROJECT_ROOT / _CFG_WORKBOOK
DEFAULT_SNAPSHOT = PROJECT_ROOT / _CFG_SNAPSHOT
DATA_START_ROW = _CFG_DATA_ROW
from pool_manifest import render_manifest as _shared_render_manifest, render_project as _render_project
render_project = _render_project
INCLUDE_HEADERS = ['manifests/_remotes.xml', 'manifests/_base.xml']
QUICKSTART_EXAMPLES = {'manifests/examples/quickstart-https.xml': {'repo_name': 'bazelbuild/examples.git', 'protocol': 'https'}, 'manifests/examples/quickstart-zeek-zhao.xml': {'repo_name': 'zeek-zhao/docker-sample.git', 'protocol': 'https'}}
# F-103c：repos 表 7 列（groups 双轨制：自有仓=public/private 由 CI 周期任务维护；外部仓=topic 值）
REPO_COLUMNS = ['name', 'path', 'branch', 'platform', 'groups', 'linkfiles', 'description']
KNOWN_GROUPS = {'public', 'private', '100askTeam', 'QT', 'Robotics', 'UI', 'apollo', 'base', 'linux', 'log', 'tools', 'firefly-linux'}
# F-105：测试别名组（复合 groups 主段,别名段；别名只允许依附同源主组）
TEST_ALIAS = {'public': 'public-test', 'private': 'private-test'}
def groups_segments(groups) -> List[str]:
    return [s.strip() for s in str(groups).split(',') if s.strip()]
REMOTE_COLUMNS = ['platform', 'https_url', 'git_url', 'proxy_https_url']
VALID_PROTOCOLS = {'', 'https', 'git'}
NAME_RE = re.compile('^[^/\\s]+(/[^/\\s]+)?\\.git$')
def slugify(value: str) -> str:
    slug = value.strip().lower()
    for (old, new) in (('c/c++', 'c-cpp'), ('c++', 'cpp'), (' ', '-'), ('/', '-'), ('+', 'p'), ('.', '-')): slug = slug.replace(old, new)
    return re.sub('-+', '-', slug).strip('-')
def unique(values: Iterable[str]) -> List[str]: return list(dict.fromkeys((v for v in values if v)))
def get_owner(repo_name: str) -> str: return repo_name.partition('/')[0]
def _s(value) -> str: return '' if value is None else str(value).strip()
def _split_linkfiles(value: str, row_no: int, errors: List[str]) -> List[Dict[str, str]]:
    if not value: return []
    items = []
    for part in (p.strip() for p in value.split(';')):
        if not part: continue
        if ':' not in part: errors.append(f'repos row {row_no}: linkfiles 语法错误（应为 src:dest，分号分隔）：{part}'); continue
        (src, dest) = part.split(':', 1); items.append({'src': src.strip(), 'dest': dest.strip()})
    return items
def data_gate(repositories: List[Dict], self_owner: str='') -> List[str]:
    errors: List[str] = []; seen_ob: Dict[Tuple[str, str], int] = {}; seen_path: Dict[str, int] = {}
    for (i, r) in enumerate(repositories, 1):
        origin = str(r.get('name') or '').strip(); branch = str(r.get('branch') or '').strip(); path = str(r.get('path') or '').strip(); groups = str(r.get('groups') or '').strip(); is_own = self_owner and get_owner(origin) == self_owner
        if not origin: errors.append('row %d: origin（name）为空' % i)
        key = (origin, branch)
        if key in seen_ob: errors.append('row %d: origin 重复且 branch 相同：%s @ %s（首见 row %d）' % (i, origin, branch, seen_ob[key]))
        else:
            seen_ob[key] = i
        if path in seen_path: errors.append('row %d: path 重复：%s（首见 row %d）' % (i, path, seen_path[path]))
        else:
            seen_path[path] = i
        if not groups: errors.append('row %d: groups 为空：%s' % (i, origin))
        elif is_own:
            segs = groups_segments(groups)
            if not segs or segs[0] not in ('public', 'private'): errors.append('row %d: 自有仓 groups 主段必须为 public/private，实际 %s：%s' % (i, groups, origin))
            elif len(segs) != len(set(segs)): errors.append('row %d: groups 段重复：%s：%s' % (i, groups, origin))
            else:
                for extra in segs[1:]:
                    if extra != TEST_ALIAS.get(segs[0]): errors.append("row %d: groups 别名段 '%s' 不合法（只允许 %s 依附 %s）：%s" % (i, extra, TEST_ALIAS.get(segs[0]), segs[0], origin))
        elif not is_own and (groups not in KNOWN_GROUPS or ',' in groups): errors.append("row %d: groups '%s' 不在值域（自有 public/private[,别名] + 外部 topic 单值）：%s" % (i, groups, origin))
    return errors
def load_from_excel(xlsx_path: Path, skip_gate: bool=False) -> Dict:
    if _load_xlsx is None: raise RuntimeError('openpyxl is required for --excel mode (pip install openpyxl)')
    errors: List[str] = []; wb = _load_xlsx(xlsx_path, read_only=True, data_only=True)
    try:
        for sheet in ('repos', 'remotes', 'config', 'readme'):
            if sheet not in wb.sheetnames: raise ValueError(f'缺少 sheet: {sheet}（实际: {wb.sheetnames}）')
        config: Dict[str, str] = {}
        for row in wb['config'].iter_rows(min_row=DATA_START_ROW, values_only=True):
            if row and _s(row[0]): config[_s(row[0])] = _s(row[1]) if len(row) > 1 else ''
        remotes: Dict[str, Dict[str, str]] = {}
        for row in wb['remotes'].iter_rows(min_row=DATA_START_ROW, values_only=True):
            platform = _s(row[0]) if row else ''
            if not platform: continue
            remotes[platform] = {'https': _s(row[1]) if len(row) > 1 else '', 'git': _s(row[2]) if len(row) > 2 else '', 'proxy_https': _s(row[3]) if len(row) > 3 else ''}
            if not remotes[platform]['https'] and (not remotes[platform]['git']): errors.append(f'remotes 行 {platform}: https_url/git_url 均为空')
        if not remotes: errors.append('remotes 表为空')
        ws = wb['repos']; header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]; missing = [c for c in REPO_COLUMNS if c not in header]
        if missing: raise ValueError(f'repos 表缺少列: {missing}')
        idx = {name: header.index(name) for name in REPO_COLUMNS}; repositories: List[Dict] = []; seen_paths: Dict[str, int] = {}; row_no = DATA_START_ROW - 1
        for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=True):
            row_no += 1; cells = {name: _s(row[i]) if i < len(row) and row[i] is not None else '' for (name, i) in idx.items()}
            if not any(cells.values()): continue
            if cells['name'] == '合计': break
            (name, path, groups) = (cells['name'], cells['path'], cells['groups'])
            if not NAME_RE.match(name): errors.append(f'repos row {row_no}: name 格式应为 owner/repo.git（或裸 repo.git）：{name}')
            if not path: errors.append(f'repos row {row_no}: path 为空')
            if '..' in path.split('/'): errors.append(f'repos row {row_no}: path 不允许包含 ..：{path}')
            if path.startswith('/'): errors.append(f'repos row {row_no}: path 不允许以 / 开头：{path}')
            if path in seen_paths: errors.append(f'repos row {row_no}: path 重复（与 row {seen_paths[path]}）：{path}')
            else:
                seen_paths[path] = row_no
            if cells['platform'] not in remotes: errors.append(f"repos row {row_no}: platform 不在 remotes 表：{cells['platform']}")
            repositories.append({'name': name, 'path': path, 'branch': cells['branch'], 'platform': cells['platform'], 'groups': groups, 'linkfiles': _split_linkfiles(cells['linkfiles'], row_no, errors), 'description': cells['description'], '_row': row_no})
        if errors: raise ValueError('Excel 校验失败（DSN §9）:\n' + '\n'.join(errors))
        self_owner = config.get('self_owner', '')
        if skip_gate: gate_errors = []
        else: gate_errors = data_gate(repositories, self_owner)
        if gate_errors: raise ValueError('B0 数据门禁失败（构建中断）:\n' + '\n'.join(gate_errors))
        return {'remotes': remotes, 'owners': {}, 'repositories': repositories, 'config': config, '_use_proxy_https': config.get('use_proxy_https', '').upper() == 'TRUE'}
    finally:
        wb.close()
def get_effective_protocol(config: Dict, repo: Dict, requested_protocol: str=None) -> str: return DEFAULT_PROTOCOL
def build_groups(repo: Dict) -> List[str]: return groups_segments(repo['groups'])
def project_name(repo: Dict) -> str:
    # yoctoproject remote fetch=git.yoctoproject.org，官方仓在 org 根下：name 剥掉 yoctoproject/ 前缀
    name = repo['name']
    if repo['platform'] == 'yoctoproject' and name.startswith('yoctoproject/'): return name.split('/', 1)[1]
    return name
def build_project_entry(config: Dict, repo: Dict, requested_protocol: str=None) -> Dict:
    protocol = get_effective_protocol(config, repo, requested_protocol); branch = repo['branch']; return {'name': project_name(repo), 'path': repo['path'], 'remote': f"{repo['platform']}_{protocol}", 'groups': build_groups(repo), 'dest_branch': branch, 'revision': f'refs/heads/{branch}', 'linkfiles': repo.get('linkfiles', [])}
def find_repository(config: Dict, repo_name: str) -> Dict:
    for repo in config.get('repositories', []):
        if repo['name'] == repo_name: return repo
    raise KeyError(repo_name)
def render_xml_manifest(projects: List[Dict]) -> str: return _shared_render_manifest(projects, headers=INCLUDE_HEADERS)
def render_index_manifest(include_paths: Iterable[str]) -> str: lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<manifest>']; lines += [f'    <include name="{p}" />' for p in include_paths]; lines.append('</manifest>'); return '\n'.join(lines) + '\n'
def render_hooks() -> str: return '<?xml version="1.0" encoding="UTF-8"?>\n<manifest>\n    <include name="manifests/_remotes.xml" />\n</manifest>\n'
def render_remotes(config: Dict) -> str:
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<manifest>', '    <!-- 使用 HTTPS 协议 -->']; remotes = config.get('remotes', {}); use_proxy = bool(config.get('_use_proxy_https'))
    for platform in sorted(remotes):
        entry = remotes[platform]; fetch = entry['https']
        if use_proxy and entry.get('proxy_https') and (entry['proxy_https'] != fetch): lines.append(f'''    <remote name="{platform}_https" fetch="{entry['proxy_https']}" pushurl="{fetch}" />''')
        else:
            lines.append(f'    <remote name="{platform}_https" fetch="{fetch}" />')
    lines.append('</manifest>'); return '\n'.join(lines) + '\n'
def render_remotes_local() -> str:
    names = ('github_https', 'gitee_https', 'gitlab_https', 'yoctoproject_https'); lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<!-- 本地 mirror remote（B10/P1-2）：四原名，fetch 绝对路径由生成时注入，非 remote="pool" -->', '<manifest>']; lines += ['    <remote name="%s" fetch="file://<mirror-root>/" />' % n for n in names]; lines += ['    <default remote="%s" sync-j="%d" />' % (names[0], _CFG_SYNC_J), '</manifest>', '']; return '\n'.join(lines)
def _quickstart_examples(config: Dict) -> Dict[str, Dict[str, str]]:
    cfg = config.get('config') or {}; (https_repo, self_repo) = (cfg.get('quickstart_https_repo'), cfg.get('quickstart_self_repo'))
    if not (https_repo and self_repo): return QUICKSTART_EXAMPLES
    return {'manifests/examples/quickstart-https.xml': {'repo_name': https_repo, 'protocol': 'https'}, 'manifests/examples/quickstart-zeek-zhao.xml': {'repo_name': self_repo, 'protocol': 'https'}}
def build_render_plan(config: Dict) -> Dict[str, str]:
    plan: Dict[str, str] = {}; by_group: Dict[str, List[Dict]] = defaultdict(list)
    for repo in config.get('repositories', []):
        project = build_project_entry(config, repo)
        by_group[groups_segments(repo['groups'])[0]].append(project)
    plan['manifests/remotes/remotes-public.xml'] = render_remotes(config); plan['manifests/remotes/remotes-local.xml'] = render_remotes_local(); plan['manifests/_remotes.xml'] = render_remotes(config); plan['manifests/_base.xml'] = render_hooks()
    for (group, projects) in sorted(by_group.items()): plan[f'manifests/include/group-{group}.xml'] = _shared_render_manifest(projects, headers=())
    for (path, example) in _quickstart_examples(config).items():
        try: repo = find_repository(config, example['repo_name'])
        except KeyError: print('WARN: quickstart 示例引用的仓库不在快照中，跳过 %s: %s' % (path, example['repo_name'])); continue
        plan[path] = render_xml_manifest([build_project_entry(config, repo, example['protocol'])])
    group_includes = ['manifests/remotes/remotes-public.xml'] + [f'manifests/include/group-{g}.xml' for g in sorted(by_group)]; plan['manifests/default.xml'] = render_index_manifest(group_includes); return plan
SNAPSHOT_REPO_ORDER = ['name', 'path', 'branch', 'platform', 'groups', 'linkfiles', 'description']
def compute_source_digest(repositories: List[Dict]) -> str:
    core = [{key: repo.get(key) for key in SNAPSHOT_REPO_ORDER} for repo in repositories]; raw = json.dumps(core, sort_keys=True, ensure_ascii=False, separators=(',', ':')); return 'sha256:' + hashlib.sha256(raw.encode('utf-8')).hexdigest()
def export_snapshot(merged: Dict, out_path: Path) -> None:
    repositories = [{key: repo.get(key) for key in SNAPSHOT_REPO_ORDER} for repo in merged.get('repositories', [])]
    payload = {'source_digest': compute_source_digest(repositories), 'generated_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'repositories': repositories, 'remotes': {platform: {key: entry[key] for key in ('https', 'git', 'proxy_https') if key in entry} for (platform, entry) in merged.get('remotes', {}).items()}, 'config': {**merged.get('config', {}), 'retired_images': _cfg_retired_images()}}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
def write_plan(root: Path, plan: Dict[str, str]) -> None:
    for (relative_path, content) in plan.items(): target = root / relative_path; target.parent.mkdir(parents=True, exist_ok=True); target.write_text(content, encoding='utf-8')
    _remove_orphans(root, plan)
def _remove_orphans(root: Path, plan: Dict[str, str]) -> None:
    # F-103c：by-topic/by-platform 派生维度退役——manifests/generated 整目录按孤儿清理
    for directory in (root / 'manifests/include', root / 'manifests/generated'):
        if not directory.is_dir(): continue
        for target in sorted(directory.rglob('*.xml')):
            relative = str(target.relative_to(root))
            if relative not in plan: target.unlink()
def check_plan(root: Path, plan: Dict[str, str]) -> Tuple[bool, List[str]]: mismatches = [p for (p, expected) in plan.items() if not (root / p).exists() or (root / p).read_text(encoding='utf-8') != expected]; return (not mismatches, mismatches)
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Generate repo manifests from the Excel workbook (DSN D1/D2).')
    parser.add_argument('--catalogs-dir', type=Path, default=CATALOGS_DIR)
    parser.add_argument('--output', type=Path, default=PROJECT_ROOT)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--excel', action='store_true', help='read config/data/manifests.xlsx instead of JSON catalogs')
    parser.add_argument('--xlsx', type=Path, default=DEFAULT_XLSX, help='Excel workbook path for --excel mode')
    parser.add_argument('--export-json', nargs='?', const=str(DEFAULT_SNAPSHOT), default=None, help='export the Excel data as a JSON snapshot (requires --excel)')
    parser.add_argument('--skip-deleted', action='store_true', help='七件事-④：排除 deleted-repos.json 中记录的已删除仓库（autofill --mark-deleted 产出）')
    return parser.parse_args()
def main() -> int:
    args = parse_args()
    try:
        if not args.excel: print('必须使用 --excel 模式（legacy JSON 目录分支已退役）'); return 2
        merged = load_from_excel(args.xlsx)
        if args.export_json: export_snapshot(merged, Path(args.export_json))
        if args.skip_deleted:
            del_path = Path('config/data/deleted-repos.json')
            if del_path.is_file():
                deleted = set(json.loads(del_path.read_text(encoding='utf-8'))); repos = merged.get('repositories', []); before = len(repos); merged['repositories'] = [r for r in repos if str(r.get('name') or '') not in deleted]; print('skip_deleted: %d -> %d 仓（剔除 %d 个已删除候选）' % (before, len(merged['repositories']), before - len(merged['repositories'])))
            else:
                print('skip_deleted: 无 config/data/deleted-repos.json，跳过')
        plan = build_render_plan(merged)
    except (ValueError, RuntimeError, KeyError, OSError) as exc: print(exc); return 1
    if args.check:
        (valid, mismatches) = check_plan(args.output, plan)
        if not valid:
            for mismatch in mismatches: print(mismatch)
            return 1
        return 0
    write_plan(args.output, plan); return 0
if __name__ == '__main__': raise SystemExit(main())

def writeback_machine_columns(xlsx_path, merged, col=3):
    """B20 兼容（F-103c 七列化后保留）：legacy 3 列夹具（name/仓库属性/image）的机器列回写。

    merged['repositories'] 每行 {name, image}；规则：已有值以 big- 开头视为人工
    覆盖保留，其余按派生值覆盖；返回覆盖行数。"""
    from openpyxl import load_workbook
    wb = load_workbook(xlsx_path)
    ws = wb.active
    m = {str(r.get('name', '')).strip(): str(r.get('image', '')).strip() for r in merged.get('repositories', [])}
    touched = 0
    for row in range(3, ws.max_row + 1):
        name = str(ws.cell(row=row, column=1).value or '').strip()
        if not name or name == '说明' or name not in m:
            continue
        cur = str(ws.cell(row=row, column=col).value or '').strip()
        if cur.startswith('big-'):
            continue
        ws.cell(row=row, column=col).value = m[name]
        touched += 1
    wb.save(xlsx_path)
    wb.close()
    return touched
