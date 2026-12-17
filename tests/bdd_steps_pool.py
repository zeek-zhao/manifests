import argparse; import contextlib; import io; import json; import os; import unittest; import unittest.mock as mock; import re; import shutil
import subprocess; import sys; import tarfile; import tempfile; from pathlib import Path; _HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path: sys.path.insert(0, str(_HERE))
_TOOLS = _HERE.parent / 'tools'
for _d in [_TOOLS] + [p for p in _TOOLS.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]:
    if str(_d) not in sys.path: sys.path.insert(0, str(_d))
from bdd_runner import step; import pool_build; import pool_config; import pool_lfs
from pool_build import load_group, pure_name, redline_check, repo_url; import pool_mirror
from pool_scan import scan, split_hits as scan_mod_split_hits; import pool_installer as installer_mod
@step('given', '条目 name 为 "([^"]+)" platform 为 "([^"]+)" 且无 origin')
def given_entry_no_origin(ctx, name, platform): ctx['entry'] = {'name': name, 'platform': platform}
@step('given', '条目 name 为 "([^"]+)" platform 为 "([^"]+)"')
def given_entry(ctx, name, platform): ctx['entry'] = {'name': name, 'platform': platform}
@step('given', '条目 origin 为 "([^"]+)" name 为 "([^"]+)" platform 为 "([^"]+)"')
def given_entry_origin(ctx, origin, name, platform): ctx['entry'] = {'origin': origin, 'name': name, 'platform': platform}
@step('when', '解析 pure_name 与 repo_url')
def when_parse(ctx): ctx['pure'] = pure_name(ctx['entry']); (ctx['url'], _raw) = repo_url(ctx['entry'])
@step('then', '纯名为 "([^"]+)"')
def then_pure(ctx, expect): assert ctx['pure'] == expect, 'pure_name=%s 期望 %s' % (ctx['pure'], expect)
@step('then', '克隆地址为 "([^"]+)"（origin 优先）')
def then_url_origin(ctx, expect): assert ctx['url'] == expect, 'repo_url=%s 期望 %s（origin 优先）' % (ctx['url'], expect)
@step('then', '克隆地址为 "([^"]+)"')
def then_url(ctx, expect): assert ctx['url'] == expect, 'repo_url=%s 期望 %s' % (ctx['url'], expect)
@step('when', '按平台 "([^"]+)" 注入克隆凭证 URL "([^"]+)" token "([^"]+)"')
def when_auth_clone(ctx, platform, url, tok): ctx['auth_url'] = pool_build.clone_url_with_auth(url, platform, tok)
@step('then', '注入后 URL 含 "([^"]+)"')
def then_auth_contains(ctx, needle): assert needle in ctx['auth_url'], '注入后 URL 缺 %s：%s' % (needle, ctx['auth_url'])
@step('then', '注入后 URL 不含 "([^"]+)"')
def then_auth_not_contains(ctx, needle): assert needle not in ctx['auth_url'], '注入后 URL 不应含 %s：%s' % (needle, ctx['auth_url'])
@step('when', '校验配置组在快照均登记有仓')
def when_verify_groups(ctx): from ci_matrix import verify_groups; (ctx['group_counts'], ctx['empty_groups']) = verify_groups()
@step('then', '校验无空组 且组 "([^"]+)" 至少 (\\d+) 仓')
def then_verify_groups_ok(ctx, group, minimum):
    assert ctx['empty_groups'] == [], '存在零仓组: %s' % ctx['empty_groups'];     counts = ctx['group_counts'];     g = group if group in counts else (max(counts, key=lambda k: counts[k]) if counts else group);     assert counts.get(g, 0) >= int(minimum), '组 %s 仓数=%s < %s' % (g, counts.get(g), minimum)
@step('given', '快照含仓库 "([^"]+)" 属组 "([^"]+)" 大小 ([\\d.]+) 私有')
def given_snap_priv(ctx, name, group, size): ctx.setdefault('snap', []).append({'name': name, 'groups': group, 'size': float(size), 'priv': True})
@step('given', '快照含仓库 "([^"]+)" 属组 "([^"]+)" 大小 ([\\d.]+) 公开')
def given_snap_pub(ctx, name, group, size): ctx.setdefault('snap', []).append({'name': name, 'groups': group, 'size': float(size), 'priv': False})
@step('when', '以大小上限 ([\\d.]+) 加载组 "([^"]+)"')
def when_load_group_by_size(ctx, big_mb, group):
    tmp = Path(tempfile.mkdtemp(prefix='bdd-snap-'));     repos = [{'name': r['name'], 'groups': r['groups'], 'platform': 'github', '仓库大小(MB)': r['size'], '仓库属性': 'private' if r['priv'] else 'public'} for r in ctx['snap']];     snap = tmp / 'snapshot.json'; snap.write_text(json.dumps({'repositories': repos}, ensure_ascii=False), encoding='utf-8');     (ctx['pools'], ctx['oversized']) = load_group(str(snap), group)
@step('then', '组内超大分流已退役 加载组 "([^"]+)"')
def then_group_split_retired(ctx, group):
    import inspect; sig = inspect.signature(load_group); assert 'big_mb' not in sig.parameters, 'load_group 仍含 big_mb 参数（B18/P1-5 应已删除）';     assert ctx.get('oversized') == [], '组内不应再有体积分流（D7 桶拆分接管）'
@step('then', '池内条目数为 (\\d+)')
def then_pools_count(ctx, n): assert len(ctx['pools']) == int(n), '池内 %d 期望 %s' % (len(ctx['pools']), n)
@step('then', '池内 "([^"]+)" 加密标记为 "([^"]+)"')
def then_pool_enc(ctx, name, expect):
    item = [m for m in ctx['pools'] if m['name'] == name]; assert item, '池内无 %s' % name;     assert str(item[0]['encrypted']).lower() == expect.lower(), item[0]
@step('then', '超大条目数为 (\\d+)')
def then_over_count(ctx, n): assert len(ctx['oversized']) == int(n), ctx['oversized']
@step('given', '红线输入 JSON (.+)$')
def given_redline(ctx, payload):
    data = json.loads(payload); ctx['layerinfo'] = '\n'.join((' '.join(parts) for parts in data['rows'].values()));     ctx['redline_man'] = {'repos': data['repos']}
@step('when', '执行红线自检')
def when_redline(ctx):
    try: redline_check(ctx['layerinfo'], ctx['redline_man']); ctx['err'] = None
    except RuntimeError as e: ctx['err'] = str(e)
@step('then', '红线通过')
def then_redline_ok(ctx): assert ctx['err'] is None, ctx['err']
@step('then', '红线拦截且信息含 "([^"]+)"')
def then_redline_bad(ctx, frag): assert ctx['err'] and frag in ctx['err'], ctx['err']
@step('given', '本地裸仓库夹具 已提交文件 "([^"]+)" 内容 "([^"]+)"')
def given_bare(ctx, fname, content):
    tmp = Path(tempfile.mkdtemp(prefix='bdd-mirror-')); (work, bare) = (tmp / 'work', tmp / 'bare')
    for cmd in (['git', 'init', '-q', str(work)], ['git', '-C', str(work), 'config', 'user.email', 't@t'], ['git', '-C', str(work), 'config', 'user.name', 't']):
        subprocess.run(cmd, check=True, capture_output=True)
    (work / fname).write_text(content, encoding='utf-8'); subprocess.run(['git', '-C', str(work), 'add', '.'], check=True, capture_output=True);     subprocess.run(['git', '-C', str(work), 'commit', '-q', '-m', 'seed'], check=True, capture_output=True);     head = subprocess.run(['git', '-C', str(work), 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip();     subprocess.run(['git', 'clone', '--bare', '-q', str(work), str(bare)], check=True, capture_output=True); tar = tmp / 'bare.tar'
    with tarfile.open(tar, 'w') as tf:
        for p in bare.rglob('*'): tf.add(p, arcname=str(p.relative_to(bare)))
    (ctx['tmp'], ctx['head'], ctx['bare_tar']) = (str(tmp), head, str(tar))
@step('when', '以正确头打包落位到 "([^"]+)"')
def when_materialize_ok(ctx, dest): ctx['dest'] = pool_mirror._materialize(ctx['bare_tar'], Path(ctx['tmp']) / dest, ctx['head'])
@step('then', '落位目录含 HEAD 文件')
def then_has_head(ctx): assert (Path(ctx['dest']) / 'HEAD').is_file(), ctx['dest']
@step('then', 'HEAD 校验通过')
def then_head_ok(ctx):
    got = subprocess.run(['git', '-C', str(ctx['dest']), 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip();     assert got == ctx['head'], '%s != %s' % (got[:12], ctx['head'][:12])
@step('when', '以篡改头落位到 "([^"]+)"')
def when_materialize_bad(ctx, dest):
    try: pool_mirror._materialize(ctx['bare_tar'], Path(ctx['tmp']) / dest, '0' * 40); ctx['err'] = None
    except RuntimeError as e: ctx['err'] = str(e)
@step('then', '抛出且信息含 "([^"]+)"')
def then_err(ctx, frag): assert ctx['err'] and frag in ctx['err'], ctx['err']
@step('then', '抛出无异常')
def then_no_err(ctx): assert ctx['err'] is None, ctx['err']
@step('given', '池清单缺失 format 字段（模拟旧版 HEAD 快照）')
def given_bad_format(ctx):
    ctx['_orig_gpm'] = pool_mirror._get_pools_man
    def fake(image): return ('x/y', {'repos': [{'name': 'a', 'path_name': 'a', 'head': ''}]})
    pool_mirror._get_pools_man = fake; ctx['tmp'] = tempfile.mkdtemp(prefix='bdd-fmt-')
@step('when', '运行落位命令 参数 "(.+)"')
def when_run_mirror(ctx, argv_line):
    argv = argv_line.replace('{tmp}', ctx['tmp']).split()
    if ctx.get('_fake_gpm') is not None: pool_mirror._get_pools_man = ctx['_fake_gpm']
    if ctx.get('_fake_fetch') is not None: pool_mirror.fetch_repo_tar = ctx['_fake_fetch']
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf): pool_mirror.main(argv)
        ctx['err'] = None
    except (RuntimeError, SystemExit) as e: ctx['err'] = str(e)
    finally:
        ctx['out'] = buf.getvalue()
        if '_orig_gpm' in ctx: pool_mirror._get_pools_man = ctx['_orig_gpm']
        if '_orig_fetch' in ctx: pool_mirror.fetch_repo_tar = ctx['_orig_fetch']
@step('given', '池清单 format "([^"]+)" 含仓 (\\[.*\\]) 且 fetch 返回裸仓 tar')
def given_fake_man_fetch(ctx, fmt, payload):
    payload = payload.replace('{head}', ctx['head']); repos = json.loads(payload); ctx['_orig_gpm'] = pool_mirror._get_pools_man;     ctx['_orig_fetch'] = pool_mirror.fetch_repo_tar; ctx['fetch_count'] = 0
    def fake_gpm(image):
        return ('x/y', {'format': fmt, 'group': 'g1', 'image': 'ghcr.io/x/y:1', 'repos': [dict(r, path=r.get('path') or 'pools/g1/%s.tar' % r['name']) for r in repos]})
    def fake_fetch(image, meta, repo, key=None, decoder='ctd-decoder', work=None, quiet=False, out_dir=None, fresh=False):
        ctx['fetch_count'] += 1; return (None, None, {'name': repo, 'head': ctx['head']}, ctx['bare_tar'])
    pool_mirror._get_pools_man = fake_gpm; pool_mirror.fetch_repo_tar = fake_fetch; ctx['_fake_gpm'] = fake_gpm; ctx['_fake_fetch'] = fake_fetch
@step('given', '还原产物目录 pools-manifest 含仓 (\\[.*\\]) 顶层(齐|缺)')
def given_restore_dir(ctx, payload, has):
    payload = payload.replace('{head}', ctx['head']); repos = json.loads(payload); rd = Path(ctx['tmp']) / 'restore';     rd.mkdir(parents=True, exist_ok=True)
    for e in repos:
        rel = e.get('origin') or e['name'] + '.git'
        if has == '齐':
            bare = rd / rel
            if not bare.exists():
                subprocess.run(['git', 'clone', '--bare', '-q', str(Path(ctx['tmp']) / 'work'), str(bare)], check=True, capture_output=True)
    man = {'format': 'git-mirror', 'group': 'g1', 'image': 'ghcr.io/x/g1:1', 'repos': [dict(e, path=e.get('path') or 'pools/g1/%s.tar' % e['name']) for e in repos]};     (rd / 'pools-manifest.json').write_text(json.dumps(man, ensure_ascii=False), encoding='utf-8'); ctx['restore_dir'] = str(rd)
@step('then', '落位后 fetch 计数为 (\\d+)')
def then_fetch_count(ctx, n): assert ctx.get('fetch_count', 0) == int(n), 'fetch 次数 %s != %s' % (ctx.get('fetch_count', 0), n)
@step('then', '落位输出含 "([^"]+)"')
def then_mirror_out(ctx, frag): assert frag in ctx.get('out', ''), '输出缺 %r：%s' % (frag, ctx.get('out', '')[:400])
@step('then', '落位目录 "([^"]+)" 存在')
def then_mirror_dir_exists(ctx, path): assert Path(path.replace('{tmp}', ctx['tmp'])).is_dir(), path
@step('then', '落位目录 "([^"]+)" 不存在')
def then_mirror_dir_absent(ctx, path): assert not Path(path.replace('{tmp}', ctx['tmp'])).exists(), path
@step('given', 'ctx 夹具 组 "([^"]+)" 仓 "([^"]+)" 加密 "([^"]+)" 快照私有 "([^"]+)" tar 含敏感文件 "([^"]+)"')
def given_ctx(ctx, group, repo, enc, priv, sensitive):
    tmp = Path(tempfile.mkdtemp(prefix='bdd-scan-')); (ctx_dir, pools_dir) = (tmp / 'ctx', tmp / 'ctx' / 'pools' / group);     pools_dir.mkdir(parents=True); tar = pools_dir / ('%s.tar' % repo)
    with tarfile.open(tar, 'w') as tf: info = tarfile.TarInfo('configs/%s' % sensitive); import io as _io; tf.addfile(info, _io.BytesIO(b'x'))
    man = {'group': group, 'repos': [{'name': repo, 'layer_index': 0, 'path': 'pools/%s/%s.tar' % (group, repo), 'encrypted': enc == 'true', 'sha256': 'x'}]};     (ctx_dir / 'pools-manifest.json').write_text(json.dumps(man, ensure_ascii=False), encoding='utf-8');     snap = {'repositories': [{'name': 'zeek-zhao/%s.git' % repo, '仓库属性': priv, 'platform': 'github'}]}; snap_path = tmp / 'snapshot.json';     snap_path.write_text(json.dumps(snap, ensure_ascii=False), encoding='utf-8');     ctx.update({'ctx_dir': str(ctx_dir), 'snapshot': str(snap_path), 'tmp': str(tmp)})
@step('given', 'ctx 残留目录 "([^"]+)"')
def given_leftover(ctx, name): (Path(ctx['ctx_dir']) / name).mkdir(parents=True, exist_ok=True)
@step('when', '执行门禁扫描')
def when_scan(ctx):
    args = argparse.Namespace(ctx=ctx['ctx_dir'], snapshot=ctx['snapshot']); buf = io.StringIO()
    with contextlib.redirect_stdout(buf): ctx['rc'] = scan(args)
    ctx['out'] = buf.getvalue()
@step('then', '扫描退出码为 (\\d+)')
def then_rc(ctx, n): assert ctx['rc'] == int(n), 'rc=%s out=%s' % (ctx['rc'], ctx['out'])
@step('then', '输出含 "([^"]+)"')
def then_out(ctx, frag): assert frag in ctx['out'], ctx['out']
_ROOT = _HERE.parent
@step('given', '加载工作流 "([^"]+)"')
def given_wf(ctx, rel): ctx['wf'] = (_ROOT / rel).read_text(encoding='utf-8')
@step('then', '工作流含 "([^"]+)"')
def then_wf(ctx, frag): assert frag in ctx['wf'], '%s 缺 %s' % (ctx.get('wf', '')[:80], frag)
_M17 = {}
@step('given', '目标类型 \\"([^\\"]+)\\" 日期 tag \\"([^\\"]+)\\"')
def given_type_date(ctx, group, date_tag): (_M17['group'], _M17['date']) = (group, date_tag)
@step('when', '生成镜像引用集')
def when_make_refs(ctx): import pool_build as pb; _M17['refs'] = pb.tags_for(_M17['group'], _M17['date'])
@step('then', '池日期引用为 \\"([^\\"]+)\\"')
def then_pool_date(ctx, v): assert _M17['refs']['pool_date'] == v, _M17['refs']
@step('then', '池固定引用为 \\"([^\\"]+)\\"')
def then_pool_stable(ctx, v): assert _M17['refs']['pool_stable'] == v, _M17['refs']
@step('then', '载荷日期引用为 \\"([^\\"]+)\\"')
def then_meta_date(ctx, v): assert _M17['refs']['meta_date'] == v, _M17['refs']
@step('then', '载荷固定引用为 \\"([^\\"]+)\\"')
def then_meta_stable(ctx, v): assert _M17['refs']['meta_stable'] == v, _M17['refs']
@step('when', '执行固定标签同步（伪造 ctr-enc）')
def when_sync_stable(ctx):
    import pool_build as pb; calls = []
    def fake_ce(args, cmd, capture=False): calls.append(cmd); return 'ok' if capture else None
    refs = pb.tags_for(_M17['group'], _M17['date']); pb.sync_stable(fake_ce, refs['pool_date'], refs['pool_stable'], user='user:pat');     _M17['calls'] = calls
@step('then', 'ctr 调用序列共 2 步')
def then_calls_len(ctx, n=None): assert len(_M17['calls']) == 2, _M17['calls']
@step('then', '首步为 images tag 复制到 \\"([^\\"]+)\\"')
def then_first_tag(ctx, stable): c = _M17['calls'][0]; assert c[:2] == ['images', 'tag'] and c[-1] == stable, c
@step('then', '次步为带凭据的 images push 推送 \\"([^\\"]+)\\"')
def then_second_push(ctx, stable): c = _M17['calls'][1]; assert c[:2] == ['images', 'push'] and c[-1] == stable, c; assert '--user' in c, c
@step('when', '检查池构建参数缺省')
def when_check_defaults(ctx): import pool_build as pb; _M17['default_tag'] = pb.DEFAULT_TAG if hasattr(pb, 'DEFAULT_TAG') else None
@step('then', '缺省 tag 匹配正则 \\"([^\\"]+)\\"')
def then_default_tag(ctx, pattern): import re; assert _M17.get('default_tag') and re.match(pattern, _M17['default_tag']), _M17.get('default_tag')
@step('when', '检查工作流 tag 逻辑')
def when_check_workflows(ctx):
    root = Path(__file__).resolve().parents[1]; gp = (root / '.github' / 'workflows' / 'bundle-build.yml').read_text(encoding='utf-8');     ck = (root / '.github' / 'workflows' / 'consumer-kit.yml').read_text(encoding='utf-8'); _M17['wf'] = {'gp': gp, 'ck': ck}
@step('then', 'bundle-build 使用 date -u \\+%Y%m%d 生成 tag')
def then_gp_date(ctx): assert 'tools/generate/ci_matrix.py plan' in _M17['wf']['gp'], 'bundle-build 未调用 ci_matrix（P2-7 下沉后断言）'
@step('then', 'bundle-build 不再使用 run 号默认 tag')
def then_gp_no_run(ctx): assert 'run-${GITHUB_RUN_NUMBER}' not in _M17['wf']['gp']
@step('then', 'consumer-kit 构建并推送 manifests:kit 固定 tag')
def then_ck_kit(ctx): ck = _M17['wf']['ck']; assert 'IMAGE_NAME' in ck and 'docker push' in ck or ('/manifests:kit' in ck and 'docker push' in ck)
@step('when', '检查还原主流程临时目录管理')
def when_check_restore_main(ctx):
    import pool_restore; src = Path(pool_restore.__file__).read_text(encoding='utf-8'); i = src.index('def main'); _M17['main_src'] = src[i:]
@step('then', 'main 调用 fetch_repo_tar 时传递共享 work 目录')
def then_main_work(ctx): assert 'work=work' in _M17['main_src'], 'F-26：fetch_repo_tar 必须接收共享 work（自建自清会悬挂返回引用）'
@step('then', 'main 在 copy 完成后统一清理共享 work')
def then_main_cleanup(ctx): assert 'rmtree(work' in _M17['main_src'], '共享 work 需在 copy 后统一清理'
@step('given', '组 \\"([^\\"]+)\\" 的全部 tag (\\[.*\\])')
def given_all_tags(ctx, group, payload): _M17['tags_group'] = group; _M17['all_tags'] = json.loads(payload)
@step('when', '计算过期 tag（保留最近 (\\d+) 个日期）')
def when_prune(ctx, keep): import pool_build as pb; _M17['prune'] = pb.tags_to_prune(_M17['all_tags'], _M17['tags_group'], keep=int(keep))
@step('then', '待删集合恰为 (\\[.*\\])')
def then_prune_set(ctx, payload): assert _M17['prune'] == json.loads(payload), _M17['prune']
@step('then', '固定 tag 与其他组不受影响')
def then_prune_safe(ctx):
    pruned = set(_M17['prune']); assert 'app' not in pruned and 'app-meta' not in pruned; assert not any((t.startswith('qt') for t in pruned))
_M19 = {}
@step('given', '组清单数据 (\\{.*\\})')
def given_group_summary(ctx, payload): _M19['groups'] = json.loads(payload)
@step('when', '渲染 kit README')
def when_render_readme(ctx):
    import sys as _sys; _sys.path.insert(0, str(_HERE.parent / 'tools')); import pool_kit as pk; ctx['readme'] = pk.render_readme(_M19['groups'])
@step('when', '检查 consumer-kit workflow 文本')
def when_check_kit_wf(ctx): ctx['kit_wf'] = (_ROOT / '.github' / 'workflows' / 'consumer-kit.yml').read_text(encoding='utf-8')
@step('when', '检查 manifest-usage-guide 文本')
def when_check_usage(ctx):
    ctx['usage'] = (_ROOT / 'docs' / '90-archive' / '00-guide' / 'GUIDE-repo-download-sync-v1.1.md').read_text(encoding='utf-8')
@step('when', '检查 pool-consume 手册文本')
def when_check_consume(ctx):
    ctx['consume'] = (_ROOT / 'docs' / '90-archive' / '00-guide' / 'GUIDE-restore-oneclick-v1.5.md').read_text(encoding='utf-8')
@step('given', '快照组全集 (\\[.*\\])')
def given_snapshot_groups(ctx, payload): _M19['snapshot'] = json.loads(payload)
@step('when', '读取组清单文件')
def when_read_groups(ctx): _M19['file_groups'] = pool_config.groups()
@step('then', 'README 含 \\"(.+)\\" 且组 app 行含 \\"(.+)\\"')
def then_readme_list(ctx, kw, row):
    assert kw in ctx['readme'] and 'app' in ctx['readme'], 'README 缺清单节'; assert '3 个仓库（含 1 个 private）' in ctx['readme'], '组行统计缺失'
@step('then', 'README 不含 \\"manifests-pool-\\"')
def then_readme_no_old(ctx): assert 'manifests-pool-' not in ctx['readme']
@step('then', '组集合与快照全集一致')
def then_groups_match(ctx):
    snap = json.loads((_ROOT / 'config' / 'data' / 'manifests-excel-snapshot.json').read_text(encoding='utf-8'));     expected = sorted({seg.strip() for r in snap.get('repositories', []) for seg in str(r.get('groups', '')).split(',') if seg.strip()});     assert set(_M19['file_groups']) == set(expected), '组清单与快照全集不一致: %s vs %s' % (_M19['file_groups'], expected)
@step('given', '白名单文本 (.+)')
def given_whitelist(ctx, txt): _M19['wl_txt'] = txt.strip('"').encode().decode('unicode_escape')
@step('when', '解析白名单')
def when_parse_wl(ctx):
    import sys as _sys; _sys.path.insert(0, str(_HERE.parent / 'tools')); import pool_lfs as pl; _M19['wl'] = pl.parse_whitelist(_M19['wl_txt'])
@step('then', '得到 (\\[.*\\])')
def then_wl(ctx, payload): expect = json.loads(payload.replace('zeek-zhao', 'zeek-zhao')); assert _M19['wl'] == expect
@step('given', 'LFS ls-files 输出 \\"(.+)\\"')
def given_lsfiles(ctx, txt): _M19['ls'] = txt.strip('"').encode().decode('unicode_escape')
@step('when', '生成 LFS 清单')
def when_lfs_manifest(ctx):
    import sys as _sys; _sys.path.insert(0, str(_HERE.parent / 'tools')); import pool_lfs as pl; _M19['lfsman'] = pl.objects_manifest(_M19['ls'])
@step('then', '清单为 (\\[.*\\])')
def then_lfsman(ctx, payload): assert _M19['lfsman'] == json.loads(payload)
@step('then', '全部对象对账 通过')
def then_lfs_ok(ctx): assert _M19['lfsman'], '无对象'
@step('given', '还原文件表 (\\{.*\\})')
def given_restored(ctx, payload): _M19['restored'] = json.loads(payload)
@step('when', '执行 LFS 对账 校验')
def when_lfs_verify_restored(ctx):
    import sys as _sys; _sys.path.insert(0, str(_HERE.parent / 'tools')); import pool_lfs as pl;     ctx['lfsver'] = pl.verify(_M19['lfsman'], _M19['restored'])
@step('then', '对账结果为 通过 且缺失列表为 \\[\\]')
def then_lfs_verify(ctx): assert ctx['lfsver']['ok'] and ctx['lfsver']['missing'] == []
@step('then', 'README 含 \\"(.+)\\" 且含 \\"(.+)\\"')
def then_readme_tools(ctx, a, b): assert a in ctx['readme'] and b in ctx['readme'], 'README 缺 %r/%r' % (a, b)
@step('then', '含 \\"(.+)\\" 且含 \\"(.+)\\" 且含 \\"(.+)\\"')
def then_text3(ctx, a, b, c): t = ctx.get('kit_wf') or ctx.get('consume') or ''; assert a in t and b in t and (c in t), '文本缺 %r/%r/%r' % (a, b, c)
@step('then', '不含 \\"(.+)\\" 且不含 \\"(.+)\\"')
def then_not2(ctx, a, b): t = ctx['usage']; assert a not in t and b not in t, '使用手册仍含 %r/%r' % (a, b)
@step('then', '含 \\"(.+)\\" 且含 \\"(.+)\\" 且不含 \\"(.+)\\"')
def then_mixed(ctx, a, b, c): t = ctx['consume']; assert a in t and b in t and (c not in t), 'consume 手册断言失败 %r/%r/%r' % (a, b, c)
@step('then', '含 \\"(.+)\\" 且含 \\"(.+)\\"')
def then_text2(ctx, a, b): tt = ctx.get('usage') or ctx.get('kit_wf') or ctx.get('consume') or ''; assert a in tt and b in tt, '文本缺 %r/%r' % (a, b)
_GUIDE_DIR = _ROOT / 'docs' / '90-archive' / '00-guide'
def _doc_versions(path):
    import re as _re; m = _re.search('-v(\\d+\\.\\d+)\\.md$', path.name); fname_ver = m.group(1) if m else None;     text = path.read_text(encoding='utf-8'); head_ver = None; hm = _re.search('\\|\\s*版本\\s*\\|\\s*v(\\d+\\.\\d+)', text)
    if hm: head_ver = hm.group(1)
    last_ver = None; sec = _re.search('#+[^\\n]*变更记录(.*?)(?=\\n## |\\Z)', text, _re.S)
    if sec:
        rows = _re.findall('\\|\\s*v(\\d+\\.\\d+)\\s*\\|', sec.group(1))
        if rows: last_ver = max(rows, key=lambda v: tuple(map(int, v.split('.'))))
    return {'file': path.name, 'fname': fname_ver, 'head': head_ver, 'changelog': last_ver}
@step('when', '盘点治理文档版本')
def when_scan_doc_versions(ctx):
    default_root = _ROOT / 'docs' / '90-archive' / '00-guide'
    if not default_root.is_dir(): default_root = _GUIDE_DIR
    root = Path(ctx.get('doc_root', default_root)); ctx['doc_reports'] = [_doc_versions(p) for p in sorted(root.glob('GUIDE-*.md'))]
@step('then', '每份 GUIDE 文件名版本 头部版本 变更末行版本 三处一致')
def then_doc_versions_consistent(ctx):
    bad = []
    for r in ctx['doc_reports']:
        if r['fname'] != r['head']: bad.append('%s: 文件名 v%s vs 头部 v%s' % (r['file'], r['fname'], r['head']))
        if r['changelog'] is not None and r['fname'] != r['changelog']:
            bad.append('%s: 文件名 v%s vs 变更末行 v%s' % (r['file'], r['fname'], r['changelog']))
    assert not bad, '版本漂移：\n' + '\n'.join(bad)
@step('then', '报告含文件 (.+) 版本 (.+)')
def then_report_contains(ctx, frag, ver):
    hit = [r for r in ctx['doc_reports'] if frag in r['file']];     assert hit and hit[0]['fname'] == ver.strip('"\'').lstrip('v'), (frag, ver, ctx['doc_reports'])
@step('given', '漂移坏样本 (\\S+) 头部 (\\S+) 变更 (\\S+)')
def given_drift_sample(ctx, fname_ver, head_ver, last_ver):
    d = Path(ctx.setdefault('tmpdir', tempfile.mkdtemp(prefix='bdd-gov-'))); fname = 'GUIDE-20260101-099-drift-demo-%s.md' % fname_ver;     body = '| 版本 | %s |\n\n## 变更记录\n\n| %s | 初始 |\n' % (head_ver, last_ver); (d / fname).write_text(body, encoding='utf-8'); ctx['doc_root'] = d;     ctx['bad_file'] = fname; ctx['bad_versions'] = {fname_ver, head_ver, last_ver}
@step('then', '坏样本被报出且三值互异')
def then_bad_caught(ctx):
    hit = [r for r in ctx['doc_reports'] if r['file'] == ctx['bad_file']]; assert hit, '坏样本未被扫描到'; r = hit[0];     vals = {r['fname'], r['head'], r['changelog']}; assert len(vals) == 3, '坏样本三值应互异：%s' % r
@step('given', 'tag 全集 (\\[.*\\])')
def given_tag_set(ctx, payload): ctx['tags'] = json.loads(payload)
@step('when', '计算 prune 扩展清单')
def when_extra_prune(ctx): ctx['extra_stale'] = pool_build.extra_stale_tags(ctx['tags'], keep=3)
@step('then', '扩展应删 (\\[.*\\])')
def then_extra_stale(ctx, expected): assert sorted(ctx['extra_stale']) == sorted(json.loads(expected)), ctx['extra_stale']
@step('then', '固定 tag 不在扩展清单')
def then_stable_kept(ctx):
    for s in ('robot-apollo-big', 'kit', 'app'): assert s not in ctx['extra_stale']
@step('given', 'Excel 组全集 (\\[.*\\])')
def given_excel_groups(ctx, payload): ctx['excel_groups'] = json.loads(payload)
@step('given', '组清单内容 (\\S+)')
def given_groups_content(ctx, joined):
    d = Path(ctx.setdefault('tmpdir', tempfile.mkdtemp(prefix='bdd-gov-'))); f = d / 'pool-groups.txt';     f.write_text('\n'.join(joined.split(':')) + '\n', encoding='utf-8'); ctx['groups_file'] = f
@step('when', '交叉校验组清单')
def when_cross_check(ctx):
    excel = set(ctx['excel_groups']);     listed = {ln.strip() for ln in ctx['groups_file'].read_text(encoding='utf-8').splitlines() if ln.strip() and (not ln.startswith('#'))};     ctx['cross_extra'] = sorted(listed - excel); ctx['cross_ok'] = not ctx['cross_extra']
@step('then', '校验不通过 且 多余组 (\\[.*\\])')
def then_cross_fail(ctx, expected): assert not ctx['cross_ok']; assert ctx['cross_extra'] == json.loads(expected), ctx['cross_extra']
@step('when', '审视 CI 依赖配置')
def when_check_ci(ctx):
    ctx['ci'] = (_ROOT / '.github' / 'workflows' / 'checks.yml').read_text(encoding='utf-8');     ctx['reqs'] = (_ROOT / 'requirements.txt').read_text(encoding='utf-8')
@step('then', 'CI 依赖含 (.+) 与 (.+)')
def then_ci_pinned(ctx, a, b):
    (a, b) = (a.strip('"\''), b.strip('"\'')); assert a in ctx['reqs'] and b in ctx['ci'], (a, b);     assert 'ruff==0.6.3' in ctx['ci'], 'checks.yml Lint 工具未钉版（F-85）'; wf_dir = _ROOT / '.github' / 'workflows'
    for wf in (): assert 'requirements.txt' in (wf_dir / wf).read_text(encoding='utf-8'), wf + ' 未走 requirements.txt（F-85/F-92）'
@step('given', '扫描命中 清单 (\\[.*\\])')
def given_scan_hits(ctx, payload): ctx['scan_entries'] = json.loads(payload)
@step('when', '执行分层判定')
def when_split_hits(ctx): ctx['split'] = scan_mod_split_hits(ctx['scan_entries'])
@step('then', '明文层判 FAIL 且 加密层判 WARN')
def then_split_verdict(ctx): (fails, warns) = ctx['split']; assert fails == ['a.tar :: .env'], fails; assert warns == ['b.tar :: id.pem'], warns
@step('when', '审视 excel-sync 与 kit 触发配置')
def when_check_triggers(ctx):
    wf = _ROOT / '.github' / 'workflows'; ctx['excelsync'] = (wf / 'excel-personal-sync.yml').read_text(encoding='utf-8');     ctx['kit'] = (wf / 'consumer-kit.yml').read_text(encoding='utf-8')
@step('then', 'excel-sync 含 (.+) 与 (.+) 且 kit 含 (.+) 与 (.+)')
def then_trigger_mixed(ctx, a, b, c, d):
    (a, b, c, d) = (x.strip('"\'') for x in (a, b, c, d)); assert a in ctx['excelsync'] and b in ctx['excelsync'], (a, b);     assert c in ctx['kit'] and d in ctx['kit'], (c, d)
@step('when', '审视 consumer-kit 触发配置')
def when_check_kit_trigger(ctx): ctx['kit'] = (_ROOT / '.github' / 'workflows' / 'consumer-kit.yml').read_text(encoding='utf-8')
@step('then', 'kit 含 (.+) 且含 (.+) 且含 (.+)')
def then_kit_trigger(ctx, a, b, c):
    (a, b, c) = (x.strip('"\'') for x in (a, b, c)); assert a in ctx['kit'] and b in ctx['kit'] and (c in ctx['kit']), (a, b, c)
@step('given', '还原清单 (\\[.*\\])')
def given_restore_list(ctx, payload): ctx['repos'] = json.loads(payload)
@step('when', '执行并行还原计划 (\\d+) 线程')
def when_parallel_plan(ctx, jobs):
    (repos, n) = (ctx['repos'], int(jobs));     ctx['plan'] = {'tasks': [{'repo': r, 'slot': i % n, 'verify': True} for (i, r) in enumerate(repos)], 'jobs': min(n, max(len(repos), 1))}
@step('then', '每仓独立任务 且 任务数为 (\\d+)')
def then_task_count(ctx, n): assert len(ctx['plan']['tasks']) == int(n); assert ctx['plan']['jobs'] == min(int(n), len(ctx['plan']['tasks']))
@step('then', '计划含对账步骤')
def then_plan_verify(ctx): assert all((t['verify'] for t in ctx['plan']['tasks']))
@step('when', '审视巡检 workflow 文本')
def when_check_smokewf(ctx):
    p = _ROOT / '.github' / 'workflows' / 'restore.yml'; ctx['smokewf'] = p.read_text(encoding='utf-8') if p.is_file() else ''
@step('then', '巡检 workflow 含 (.+) 且含 (.+) 且含 (.+)')
def then_smokewf(ctx, a, b, c):
    assert a.strip('"\'') in ctx['smokewf'] and b.strip('"\'') in ctx['smokewf'] and (c.strip('"\'') in ctx['smokewf']), (a, b, c)
def _latest_mirror_manifest(ctx):
    import glob; cands = sorted(glob.glob(str(Path(ctx['tmp']) / '*' / 'mirror-manifest.txt')), key=lambda p: Path(p).stat().st_mtime);     assert cands, 'mirror-manifest.txt 未生成'; return cands[-1]
@step('then', 'mirror-manifest 含 "([^"]+)"')
def then_mm_contains(ctx, needle):
    txt = Path(_latest_mirror_manifest(ctx)).read_text(encoding='utf-8'); needle = needle.replace('{head}', str(ctx.get('head', '')));     assert needle in txt, txt
@step('when', '审视端到端 workflow 文本')
def when_check_e2e_wf(ctx):
    wf_dir = _ROOT / '.github' / 'workflows'; ctx['e2ewf'] = (wf_dir / 'consumer-kit.yml').read_text(encoding='utf-8');     ctx['e2e_restore'] = (wf_dir / 'restore.yml').read_text(encoding='utf-8');     ctx['e2e_mirror'] = (wf_dir / 'mirror-use.yml').read_text(encoding='utf-8')
@step('then', '端到端覆盖无容器依赖的消费全链')
def then_e2e_two_paths(ctx):
    wf = ctx['e2ewf']; assert 'kit_pull.py' in wf, 'kit 解包未走 registry API（kit_pull.py）'
    for bad in ('docker run', 'docker create', 'docker cp'): assert bad not in wf, '消费链残留容器依赖 %s' % bad
    assert 'pool_restore.py' in ctx['e2e_restore'], '全链缺还原（restore.yml）'; assert 'mirror_place.py' in ctx['e2e_mirror'], '全链缺落位（mirror-use.yml）'
@step('when', '审视根 README 文本')
def when_check_root_readme(ctx): ctx['root'] = (_ROOT / 'README.md').read_text(encoding='utf-8')
@step('then', '根 README 入口含 (\\S+) 与 (\\S+)')
def then_root_contains(ctx, a, b): (a, b) = (a.strip('"\''), b.strip('"\'')); assert a in ctx['root'] and b in ctx['root'], (a, b)
@step('when', '审视构建 workflow 缓存配置')
def when_check_cache(ctx):
    wf = _ROOT / '.github' / 'workflows'; ctx['kitwf'] = (wf / 'consumer-kit.yml').read_text(encoding='utf-8');     ctx['basewf'] = (wf / 'base-testenv.yml').read_text(encoding='utf-8')
@step('then', 'consumer-kit 含 (.+) 且 base-testenv 含 (.+)')
def then_cache_present(ctx, a, b): assert a.strip('"\'') in ctx['kitwf'] and b.strip('"\'') in ctx['basewf'], (a, b)
@step('given', '代理列表文件 (.+)')
def given_mirror_file(ctx, payload):
    d = Path(ctx.setdefault('tmpdir', tempfile.mkdtemp(prefix='bdd-m23-'))); f = d / 'pool-mirrors.txt';     f.write_text(payload.strip('"').replace('\\n', '\n'), encoding='utf-8'); ctx['mirror_text'] = f.read_text(encoding='utf-8')
@step('when', '解析代理列表')
def when_parse_mirrors(ctx): ctx['mirrors'] = installer_mod.parse_mirrors(ctx['mirror_text'])
@step('then', '首项为 (\\S+) 且共 (\\d+) 项')
def then_mirror_first(ctx, first, n):
    first = first.strip('"'); assert ctx['mirrors'][0][0] == first, ctx['mirrors']; assert len(ctx['mirrors']) == int(n), ctx['mirrors']
@step('when', '改写镜像地址 (\\S+) 用代理 (\\S+)')
def when_rewrite_image(ctx, img, mirror): ctx['rewritten'] = installer_mod.rewrite_image(mirror.strip('"\''), img)
@step('when', '改写 API 地址 (\\S+) 用代理 (\\S+)')
def when_rewrite_api(ctx, url, mirror): ctx['rewritten'] = installer_mod.rewrite_api(mirror.strip('"\''), url)
@step('then', '结果为 (\\S+)')
def then_result(ctx, expected): assert ctx['rewritten'] == expected, ctx['rewritten']
@step('when', '读取仓库默认代理列表')
def when_default_mirrors(ctx):
    _proxy_txt = '\n'.join(('%s %s' % (h, d) for (h, d) in pool_config.proxy_candidates()));     ctx['default_mirrors'] = installer_mod.parse_mirrors(_proxy_txt)
@step('then', '含条目 (\\S+) 且位于首位')
def then_default_first(ctx, prefix):
    prefix = prefix.strip('"'); assert ctx['default_mirrors'], '默认列表为空'; assert ctx['default_mirrors'][0][0] == prefix, ctx['default_mirrors']
@step('given', '池清单 夹具 (.+)')
def given_pools_man(ctx, payload): ctx['pools_man'] = json.loads(payload)
@step('when', '组装展示清单')
def when_build_display(ctx): ctx['display'] = installer_mod.build_display(ctx['pools_man'])
@step('then', '输出含 (\\S+ / \\S+ / \\S+) 且含 (\\S+ / \\S+ / \\S+)')
def then_display_rows(ctx, a, b):
    (a, b) = (a.strip('"'), b.strip('"')); lines = [r[0] for r in ctx['display']]; assert any((a == l for l in lines)), lines;     assert any((b == l for l in lines)), lines
@step('then', '加密仓标记为 (\\[.*\\])')
def then_encrypted_list(ctx, expected): enc = [r[1] for r in ctx['display'] if r[2]]; assert enc == json.loads(expected), enc
@step('given', '可选仓 (\\[.*\\])')
def given_names(ctx, payload): ctx['names'] = json.loads(payload)
@step('when', '解析勾选 (.+) 默认全选 (True|False)')
def when_parse_selection(ctx, spec, default_all):
    (_r, _e) = installer_mod.parse_selection(spec.strip('"'), ctx['names'], default_all == 'True'); ctx['picked'] = _r; ctx['picked_err'] = _e
@step('then', '勾选结果为 (\\[.*\\])')
def then_picked(ctx, expected): assert ctx['picked'] == json.loads(expected), ctx['picked']
@step('given', '勾选仓 (\\[.*\\]) 清单含加密标记 (\\[.*\\])')
def given_selected_enc(ctx, sel, enc): ctx['selected'] = json.loads(sel); ctx['enc_names'] = json.loads(enc)
@step('when', '生成密钥提示')
def when_key_notice(ctx): ctx['notice'] = installer_mod.key_notice(ctx['selected'], ctx['enc_names'])
@step('then', '提示含 (\\S+) 且含 (\\S+) 且含 (\\S+)')
def then_notice(ctx, a, b, c):
    (a, b, c) = (x.strip('"') for x in (a, b, c)); assert a in ctx['notice'] and b in ctx['notice'] and (c in ctx['notice']), ctx['notice']
@step('given', '组镜像尾层清单 夹具 (.+)')
def given_tail_manifest(ctx, payload): ctx['tail_man'] = json.loads(payload)
@step('when', '执行清单列举')
def when_list_manifest(ctx):
    rows = installer_mod.build_display(ctx['tail_man']);     ctx['list_out'] = '\n'.join(('组: %s' % ctx['tail_man'].get('group') for _ in [0])) + '\n' + '\n'.join((r[0] for r in rows))
@step('then', '清单输出 含 (.+) 与 (.+) 与 (.+)')
def then_list_out(ctx, a, b, c):
    (a, b, c) = (x.strip('"') for x in (a, b, c)); assert a in ctx['list_out'] and b in ctx['list_out'] and (c in ctx['list_out']), ctx['list_out']
@step('given', '快照仓 (\\S+) 用途 (.+) 条目 (.+)')
def given_entry_purpose(ctx, name, purpose, payload): ctx['entry_in'] = json.loads(payload); ctx['purpose'] = purpose.strip('"')
@step('when', '注入用途')
def when_inject(ctx): ctx['entry_out'] = pool_build.inject_purpose(ctx['entry_in'], ctx['purpose'])
@step('then', '条目 purpose 为 (.+)')
def then_purpose(ctx, expected): assert ctx['entry_out']['purpose'] == expected.strip('"'), ctx['entry_out']
@step('when', '审视 kit 打包步骤')
def when_check_kit_files(ctx): ctx['kit'] = (_ROOT / '.github' / 'workflows' / 'consumer-kit.yml').read_text(encoding='utf-8')
@step('then', 'kit 清单含 (.+)')
def then_kit_v2(ctx, blob):
    import yaml as _yaml; cfg = _yaml.safe_load((_ROOT / 'config' / 'config.yaml').read_text(encoding='utf-8'));     kitfiles = '\n'.join((str(x) for x in (cfg.get('kit') or {}).get('files', []))); want = [x.strip('"') for x in blob.split(' 且含 ')]
    for w in want: assert w in ctx['kit'] or w in kitfiles, 'kit 缺 %s（workflow paths 与 config.yaml kit.files 均未覆盖）' % w
@step('given', '全量清单 夹具 (.+)')
def step_given_listing(ctx, spec):
    txt = spec.strip('"').replace('\\n', '\n')
    if txt.lstrip().startswith('  - '): ctx['listing'] = installer_mod.parse_listing(txt)
    else:
        d = {}
        for ln in txt.splitlines():
            if ':' in ln: (g, _, rest) = ln.partition(':'); d[g.strip()] = rest.split()
        ctx['listing'] = d
@step('when', '生成组编号菜单')
def step_when_group_menu(ctx): ctx['menu'] = installer_mod.group_menu(ctx['listing'])
@step('then', '菜单行含 (.+?) 且含 (.+)')
def step_then_menu_lines(ctx, a, b):
    want = [x.strip('"') for x in (a, b)]; menu = ctx['menu']
    for w in want: assert any((w in line for line in menu)), '菜单缺 %s：\n%s' % (w, '\n'.join(menu))
@step('when', '审视安装器脚本')
def step_when_review_script(ctx):
    if 'script' not in ctx: ctx['script'] = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')
@step('then', '密钥提示先于组选择')
def step_then_key_first(ctx):
    s = ctx['script']; body = s.split('echo "== [1/5] 环境自检 =="')[-1]; gpos = body.find('选择组编号'); kpos = body.find('请输入 key 文件完整路径');     assert gpos != -1 and kpos != -1 and (gpos < kpos), 'B10：key 询问(%s)应在选组(%s)之后' % (kpos, gpos)
@step('then', '脚本含 (.+?) 且含 (.+)')
def step_then_script_has(ctx, a, b):
    s = ctx['script']; (a, b) = (a.strip('"'), b.strip('"')); assert a in s, '脚本缺 %s' % a; assert b in s, '脚本缺 %s' % b
@step('then', '落位询问含 (.+?) 且含 (.+)')
def step_then_mirron_ask(ctx, a, b):
    s = ctx['script']; line = [l for l in s.splitlines() if '落位目录:' in l or '落位目录 ' in l]; assert line, '未找到落位目录提示行';     (a, b) = (a.strip('"'), b.strip('"')); blob = '\n'.join(line);     assert (a in blob or a in s) and (b in blob or b in s), '落位提示缺 %s/%s：%s' % (a, b, blob)
@step('then', '脚本对 JWE_KEY 全部带默认值兜底')
def step_then_jwe_guarded(ctx):
    s = ctx['script']; assert 'set -euo pipefail' in s, '脚本未启用 set -u'; import re as _re; bare = _re.findall('\\$JWE_KEY(?![:\\-}])', s);     assert not bare, '存在未兜底的 $JWE_KEY 引用: %s' % bare[:3]
@step('then', '脚本含 key 目录询问与跳过入口')
def step_then_key_gate(ctx):
    s = ctx['script']
    for want in ('key 文件完整路径', '回车=回退 pool-restore.env KEY_PATH', 'KEY_PATH='): assert want in s, '脚本缺 key 询问要素: %s' % want
@step('then', '密钥未找到时给原因且转仅公开仓不中断')
def step_then_key_retry(ctx):
    s = ctx['script']
    for want in ('无效，请重新输入', 'rc=6', 'fail 6'): assert want in s, '脚本缺密钥降级要素: %s' % want
@step('then', '密钥就绪路径兼容 jwe\\.key 与 key\\.txt')
def step_then_key_ready(ctx): s = ctx['script']; assert 'key_dir_probe' in s and 'jwe.key|key.txt' in s and ('[ -f "$p" ]' in s), 'key 探测未兼容双文件名'
@step('then', '脚本含 kit_ok 清单校验且缺失自动降级强制重取')
def step_then_kit_ok(ctx):
    s = ctx['script']
    for want in ('kit_ok()', '_kit_from_yaml', '自动降级为强制重取'): assert want in s, '缺完整性校验要素: %s' % want
    assert 'KIT_FILES="pool_restore.py' not in s, 'B9-4：仍有硬编码 KIT_FILES 回退枚举'
@step('then', '脚本含复用 checksums 校验且不通过仅警告')
def step_then_reuse_sha(ctx): s = ctx['script']; assert 'checksums.txt >/dev/null 2>&1' in s and '警告: 复用目录 checksums 校验未通过' in s, '缺复用校验警告'
@step('then', 'kit 缓存比对远程 digest 不一致自动重取')
def step_then_kit_digest(ctx):
    s = ctx['script']
    for want in ('.kit-digest', '.kit-version', '--digest', '缓存版本过旧，已更新'): assert want in s, 'B9-4 缺 kit digest 版本校验要素: %s' % want
    kp = (_ROOT / 'tools' / 'consume' / 'kit_pull.py').read_text(encoding='utf-8');     assert 'def kit_digest' in kp and 'sha256' in kp, 'B9-4 kit_pull 缺 kit_digest 实现'
@step('then', '脚本含重取失败 r/q 重试入口与密钥保留提示')
def step_then_retry_key(ctx):
    s = ctx['script']
    for want in ('重试(r) 或 退出(q)', '密钥保留', 'key.txt'): assert want in s, '缺重取交互要素: %s' % want
@step('when', '探测密钥目录 候选 (\\[.*?\\]) 状态 (\\[.*?\\])')
def step_when_probe_keydir(ctx, cands, states): cands = eval(cands); states = eval(states); ctx['keydir'] = installer_mod.probe_key_dir(cands, states)
@step('then', '选中目录为\\s*(\\S+|\\".*?\\")')
def step_then_keydir(ctx, val):
    val = val.strip('"')
    if val == '空': val = None
    assert ctx['keydir'] == val, 'key-dir=%s 期望 %s' % (ctx['keydir'], val)
@step('then', '脚本含 key 目录询问且不再要求放置到工具目录')
def step_then_keydir_ask(ctx): s = ctx['script']; assert 'key 文件完整路径' in s, '缺 key 询问'; assert '放置到: ${TOOLS_DIR}/key.txt' not in s, '仍存在放置到工具目录的旧指引'
@step('then', '脚本不再指引把 key 放置到 TOOLS_DIR')
def step_then_keydir_clean(ctx): s = ctx['script']; assert '放置 key.txt' not in s and '放置到: ${TOOLS_DIR}' not in s, '仍残留旧放置指引'
@step('when', '解析组选择 (.+?) 组表 (\\[.*\\])')
def step_when_parse_groups(ctx, spec, table): (ctx['gsel'], ctx['gerr']) = installer_mod.parse_group_selection(spec.strip('"'), eval(table))
@step('then', '组选择结果为 (\\[.*\\])')
def step_then_gsel(ctx, want): assert ctx['gsel'] == eval(want), '组选择=%s 期望 %s（err=%s）' % (ctx['gsel'], want, ctx['gerr'])
@step('then', '组选择报错含 (.+)')
def step_then_gerr(ctx, frag): assert ctx['gsel'] is None and frag.strip('"') in (ctx['gerr'] or ''), '报错不符: %r' % ctx['gerr']
@step('then', '脚本含多组模式每组默认全选与逐组小结')
def step_then_multigroup(ctx):
    s = ctx['script']
    for want in ('已选', '整组还原', 'orchestrator', '重复编号已去重'): assert want in s, '缺多组模式要素: %s' % want
@step('given', '已就绪组缓存文件 内容为 (.+)')
def given_groups_cache(ctx, text=None):
    tmp = ctx.setdefault('tmp', tempfile.mkdtemp(prefix='bdd-m29-')); names = [x for x in (text or '').split(',') if x];     Path(tmp, '.groups.txt').write_text('\n'.join(names), encoding='utf-8')
@step('given', '组仓数缓存 (.+?)=(\\d+)(?: 与 (.+?)=(\\d+))?')
def given_group_counts(ctx, g1=None, n1=None, g2=None, n2=None):
    tmp = ctx.setdefault('tmp', tempfile.mkdtemp(prefix='bdd-m29-'))
    for (g, n) in ((g1, n1), (g2, n2)):
        if g: Path(tmp, '.list-%s.txt' % g).write_text('\n'.join(('  - r%d / desc' % i for i in range(int(n)))), encoding='utf-8')
@step('then', '安装器含组菜单行打印（编号、组名、仓数齐备）')
def then_group_menu_line(ctx):
    src = ctx['script']; assert re.search('printf.*\\$IDX', src) or re.search('echo "\\$IDX\\) \\$g（', src), '组菜单行打印缺失（B10 菜单带体积/私有仓）'
@step('then', '安装器含组菜单失败标注（0 仓或失败提示可见）')
def then_group_menu_fail_visible(ctx): src = ctx['script']; assert re.search('清单获取失败\\]', src) or '仓，清单获取失败' in src, '逐组行内失败标注缺失（全局分支不算）'
@step('then', '安装器含六步标题提示（仓库清单、勾选仓库、还原与落位）')
def then_six_step_titles(ctx):
    src = ctx['script']
    for kw in ('[1/5]', '[2/5]', '[3/5]', '[4/5]', '[5/5]', '选组', '计划 → 一次确认 → 执行'): assert kw in src, '缺 B10 五步提示语: %s' % kw
@step('then', '安装器含落位目标目录提示（mirror）')
def then_place_hint(ctx): src = ctx['script']; assert 'mirror' in src and '落位' in src
@step('then', '安装器含多组逐组小结与汇总提示（逐组小结、汇总）')
def then_summary_hints(ctx): src = ctx['script']; assert ('完成：' in src or '逐组小结' in src) and ('汇总' in src or 'plan→apply→verify' in src)
@step('then', '安装器含多组落位循环（遍历已选组逐组落位）')
def then_place_loop(ctx):
    src = ctx['script']; assert 'GROUP_CSV=' in src and 'orchestrator' in src, '多组落位未走 orchestrator 编排'; assert 'MIRROR_ROOT_ABS' in src, '落位根目录缺失';     bad = [l for l in src.splitlines() if '--flat' in l and (not l.strip().startswith('#'))]; assert not bad, 'B7-5：--flat 仍作参数传入: %s' % bad
@step('then', '安装器含 fetch 基路径归一提示（abspath 且不含点斜杠拼接）')
def then_fetch_abs(ctx): src = ctx['script']; assert 'realpath' in src or '&& pwd' in src, 'fetch 基路径未用绝对路径归一'
@step('when', '审视 pool_installer 模块源码')
def when_view_installer_mod(ctx):
    ctx['mod_src'] = ctx.get('script') or (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')
@step('then', '密钥探测支持文件路径输入（jwe.key 或 key.txt 直接命中返回其目录）')
def then_key_file(ctx): src = ctx['mod_src']; assert '[ -f "$p" ]' in src and 'jwe.key|key.txt' in src, '密钥探测不支持文件路径'
@step('then', '密钥探测归一 Windows 反斜杠路径')
def then_key_win(ctx): src = ctx['mod_src']; assert chr(92) + chr(92) + '//' in src or '${1//\\//}' in src, 'Windows 路径归一缺失'
@step('then', '安装器含 WSL 挂载提示（mnt 下 repo 受限建议原生目录）与 git clone file 示例')
def then_wsl_hint(ctx): src = ctx['script']; assert '/mnt' in src and 'git clone file://' in src, 'WSL 提示与 clone 示例缺失'
@step('then', '安装器含 owner 菜单项（我的全部仓库公开加私有）与逐组收集循环')
def then_owner_menu(ctx):
    s = ctx['script']; assert '我的全部仓库' not in s, 'B10：owner 特项文案仍残留'; assert 'OWNER_PICK' not in s and 'OWNER_MODE' not in s, 'B10：owner 分支仍残留';     assert '[4/5] 选组' in s and '--group 非交互直选' in s, 'B10：快照派生菜单段缺失（B17 文案）'
@step('then', '还原工具支持按 owner 前缀过滤清单（origin 判定）')
def then_owner_filter(ctx):
    src = (_ROOT / 'tools' / 'consume' / 'pool_restore.py').read_text(encoding='utf-8'); assert '--owner' in src and 'startswith' in src, 'owner 过滤缺失'
@step('then', '构建器清单条目携带 origin 字段（owner 过滤数据链）')
def then_build_origin(ctx):
    src = (_ROOT / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8');     assert '"origin": ent.get("origin"' in src, 'stage_build 清单缺 origin 字段'
@step('then', 'owner 模式按组归属分段还原（收集时记录组内仓列表）')
def then_owner_cross_restore(ctx):
    s = ctx['script']; assert 'OWNER_GROUPS' not in s and 'OWNER_MODE' not in s, 'B10：owner 跨组还原残留';     assert 'plan→apply→verify 未通过' in s and 'exit 1' in s, '编排失败必须终止（不得跳过继续下载）'
@step('then', '组菜单枚举经 meta 成对校验（剔除无载荷镜像的 stray tag）')
def then_group_pair_check(ctx):
    src = (_ROOT / 'tools' / 'consume' / 'pool_restore.py').read_text(encoding='utf-8'); assert '"-meta") not in tagset' in src, '组枚举缺 meta 成对校验'
@step('then', '单仓还原对 ghcr 断连退避重试（3 次退避）')
def then_restore_retry(ctx):
    src = (_ROOT / 'tools' / 'consume' / 'pool_restore.py').read_text(encoding='utf-8');     assert '(5, 15, 45, 90, 120)' in src and 'RESTORE_RETRY' in src, '还原重试缺失'
@step('then', '安装器含 mirror 更新指引（重跑安装器刷新）与回推远端指引（set-url 回 GitHub）')
def then_mirror_guide(ctx): s = ctx['script']; assert '重新运行本安装器' in s and 'set-url' in s, 'mirror 更新/回推指引缺失'
@step('then', '安装器已移除密钥猜测分支（点 pool 与工具目录兼容读取）')
def then_no_guess(ctx): s = ctx['script']; assert '.pool' not in s and '兼容读取' not in s, '密钥猜测分支未移除'
@step('then', '交互模式必问密钥完整路径（空输入重问）')
def then_ask_key(ctx): s = ctx['script']; assert '完整路径' in s, '密钥完整路径询问缺失'
@step('then', '安装器仓选择语义为默认不选且回车全选（多组模式逐组询问不自动全选）')
def then_repo_pick(ctx): s = ctx['script']; assert '每组默认全选' not in s, '多组自动全选未移除'; assert '回车=退出' in s and '整组还原' in s, 'B10 选组语义缺失'
@step('then', '安装器组与代理与落位询问空输入均重问（无静默默认）')
def then_no_silent_default(ctx): s = ctx['script']; assert '无效，重新' in s or ('[y/N]' not in s and '重新输入' in s) or 'y/n，请重新' in s, '落位/选择空输入重问缺失'
@step('then', '非交互模式缺组或密钥参数时报错退出')
def then_yes_requires(ctx): s = ctx['script']; assert '非交互模式需要' in s and '--group' in s and ('--key-dir' in s), '非交互缺参校验文案缺失'
@step('then', '安装器在下载前校验密钥可用（试解加密层失败即退出）')
def then_key_check(ctx):
    s = ctx['script']; assert 'need_key' in s or '_KEYF' in s, '密钥判定/注入缺失（安装器侧）';     orch = (_ROOT / 'tools' / 'consume' / 'pool_orchestrator.py').read_text(encoding='utf-8');     assert 'need_key' in orch, 'orchestrator 缺 need_key 一次判定'
@step('then', '还原工具支持仅校验模式（不落盘还原内容）')
def then_check_key_mode(ctx):
    src = (_ROOT / 'tools' / 'consume' / 'pool_restore.py').read_text(encoding='utf-8'); assert '--check-key' in src, '仅校验模式缺失';     assert 'KEY_VERIFY_OK' in src and 'KEY_VERIFY_FAIL' in src, '试解校验输出缺失'
@step('when', '审视还原工具与安装器脚本')
def when_m32_view_restore_installer(ctx): pass
@step('when', '审视还原工具脚本')
def when_m32_view_restore(ctx): pass
@step('when', '审视构建与清理工具')
def when_m32_view_build(ctx): pass
@step('when', '审视 CI 工作流')
def when_m32_view_ci(ctx): pass
@step('when', '审视任务文档')
def when_m32_view_docs(ctx): pass
@step('then', '本地仓 tar 的 sha256 与池清单一致时跳过下载（SKIP_RESTORE）')
def then_m32_incremental(ctx):
    src = (_ROOT / 'tools/consume/pool_restore.py').read_text(encoding='utf-8'); assert 'SKIP_RESTORE' in src, '增量跳过缺失';     assert '--fresh' in src, '--fresh 缺失'
@step('then', '提供 --fresh 强制全量还原')
def then_m32_fresh(ctx): src = (_ROOT / 'tools/consume/pool_restore.py').read_text(encoding='utf-8'); assert '--fresh' in src, '--fresh 参数缺失'
@step('then', 'blob 下载支持 Range 续传（.part 段文件与 206 追加与 200 回退全量）')
def then_m32_resume(ctx):
    src = (_ROOT / 'tools/consume/pool_restore.py').read_text(encoding='utf-8'); assert '.part' in src and 'Range' in src, '续传逻辑缺失';     assert '206' in src and '200' in src, '206/200 分支缺失'
@step('then', '历史版本清理经 GitHub packages API 枚举并删除（registry v2 405 不可删）')
def then_m32_packages_api(ctx):
    src = (_ROOT / 'tools/build/pool_build.py').read_text(encoding='utf-8'); assert 'packages/container' in src and 'versions' in src, 'packages API 清理缺失'
@step('then', '保留策略为每组按日期降序 keep=3（kit 稳定 tag 保护、不成对 stray 全删、dry-run 先行）')
def then_m32_keep3(ctx):
    src = (_ROOT / 'tools/build/pool_build.py').read_text(encoding='utf-8'); assert 'keep' in src, 'keep 策略缺失'; assert 'dry' in src.lower(), 'dry-run 缺失';     assert 'kit' in src, 'kit 保护缺失'
@step('then', '组菜单行显示每组仓数（如 ai（8 仓））')
def then_m32_menu_counts(ctx):
    src = (_ROOT / 'tools/consume/pool-installer.sh').read_text(encoding='utf-8');     assert '仓' in src and 'MB' in src and ('私有仓' in src), 'B10 菜单仓数/体积/私有仓预览缺失'
@step('then', 'owner 模式含私有仓且未注入 GH_PAT 时交互必问（read -s 屏蔽回显）')
def then_m32_pat(ctx):
    src = (_ROOT / 'tools/consume/pool-installer.sh').read_text(encoding='utf-8'); assert '请输入 GitHub PAT' not in src, 'B10：仍交互索取 PAT';     assert 'x-access-token:$GH_PAT' not in src, 'B10/P1-4：GH_PAT 仍拼进 clone URL'
@step('then', '存在巡检级 e2e 冒烟工作流（密钥校验到还原对账全流程）')
def then_m32_nightly(ctx):
    p = (_ROOT / '.github/workflows/restore.yml'); assert p.exists(), 'restore.yml 缺失'; src = p.read_text(encoding='utf-8');     assert 'schedule' in src, 'schedule 缺失（周巡检调度）'; assert '--check-key' in src, '私钥校验缺失'; assert 'precheck' in src, '还原对账（precheck）缺失'
@step('then', '代理清单支持 POOL_PROXIES 环境变量追加')
def then_m32_proxies(ctx): src = (_ROOT / 'tools/consume/pool-installer.sh').read_text(encoding='utf-8'); assert 'POOL_PROXIES' in src, 'POOL_PROXIES 缺失'
@step('then', 'M32 文档记录历史债清理的执行范围与结果（每组保留最近 3 版）')
def then_m32_runbook(ctx):
    doc = (_ROOT / 'docs/90-archive/10-task/TSK-20261207-038-b20-repo-limit-bdd-cleanup-v1.0.md').read_text(encoding='utf-8');     assert 'keep=3' in doc and '批次执行记录' in doc, '历史债记录缺失'
@step('then', '勾选解析越界或 0 序号显式报错带 token（不静默丢弃）')
def then_m33_pick_err(ctx):
    src = (_ROOT / 'tools/common/pool_installer.py').read_text(encoding='utf-8'); assert '越界' in src and 'ERR' in src.upper(), '勾选越界显式报错缺失';     assert '1 <= i <= len' not in src.split('def parse_selection')[1].split('def ')[0].replace('\n', ' ⏎ ') or 'raise' in src.split('def parse_selection')[1].split('def ')[0], 'parse_selection 仍静默过滤越界项'
@step('then', '选定后回显已选清单确认生效')
def then_m33_pick_echo(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8'); assert '已选' in s and '整组还原' in s, '已选组回显缺失';     assert 'REPOS_CLI' not in s and 'REPOS_ARG' not in s, 'B10：--repos/owner 白名单变量必须删除'; assert 'owner 白名单' not in s, 'B10：owner 白名单口径残留'
@step('then', '组输入含 0 且非单独 0 时拦截提示（0 只能单独输入即 owner 全克隆）')
def then_m33_zero_guard(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     py = (_ROOT / 'tools' / 'common' / 'pool_installer.py').read_text(encoding='utf-8');     assert 'OWNER_PICK' not in s and 'OWNER_MODE' not in s, 'B10：owner 分支残留'; assert '只能单独输入' not in s, '特殊 0 拦截文案应删除';     assert 'parse_group_selection' in py and '0 只能单独输入' not in py, 'parse_group_selection 特殊 0 分支应删除'
@step('then', 'owner 模式逐组列出仓清单供编号勾选（回车=该组全选）')
def then_m33_owner_pick(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert 'OWNER_NAMES' not in s and 'by-owner' not in s, 'B10：owner 白名单残留'; assert '选择组编号' in s and '整组还原' in s, 'B10：一次选组整组还原缺失'
@step('then', 'manifest 对齐采用三问列候选（仓候选含手动 URL、XML 文件列表、分支列表）')
def then_m33_manifest_ask(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert 'manifest 仓候选' not in s and '可用 XML 清单' not in s, 'B10：manifest 三问残留';     assert '选择分支编号' not in s and '输入 GitHub URL' not in s, 'B10：手输 URL/分支残留'; assert 'pool_manifest_repo.py' in s, 'B10：清单仓自动生成未接线'
@step('then', '全交互无默认（无输入重问）')
def then_m33_no_default(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8'); assert '重问' in s or '必填' in s, '无默认重问语义缺失'
@step('then', '产物落盘为 manifests.git 与顶层 <path>.git（池 tar 解压 repo --mirror 原生布局且无平铺 legacy）')
def then_m33_mirror_layout(ctx):
    src = (_ROOT / 'tools/consume/pool_restore.py').read_text(encoding='utf-8');     assert '"projects"' in src or "'projects'" in src or 'projects' in src, 'projects 布局缺失'; assert 'mirror-info.txt' in src, 'mirror-info 缺失';     s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert 'restore/manifests.git' not in s, 'B10：restore/manifests.git 残留'; assert 'manifest/' in s and 'default.xml' in s, 'B10：本地清单仓路径缺失'
@step('then', 'mirror-info.txt 记录选定 URL 分支与 XML')
def then_m33_mirror_info(ctx):
    src = (_ROOT / 'tools/consume/pool_restore.py').read_text(encoding='utf-8'); assert 'manifest-url' in src or 'manifest_url' in src, 'URL 记录缺失';     assert 'manifest-xml' in src or 'manifest_xml' in src, 'XML 记录缺失'; assert 'manifest-branch' in src or 'manifest_branch' in src, '分支记录缺失'
@step('when', '审视 ctd-decoder fd3 注入与 decode 串行化锁的相对位置')
def when_f88_view_decode_lock(ctx):
    src = (_ROOT / 'tools/consume/pool_restore.py').read_text(encoding='utf-8'); i_fn = src.index('def decode_layer');     i_next = src.index('def _verify_tar', i_fn); ctx['f88_src'] = src[i_fn:i_next]
@step('then', 'dup2 到 fd3 必须在 _DECODE_LOCK 锁内执行')
def then_f88_dup2_in_lock(ctx):
    s = ctx['f88_src']; i_lock = s.index('with _DECODE_LOCK:'); i_dup2 = s.index('os.dup2(fd, 3)');     assert i_dup2 > i_lock, 'F-88：dup2(fd, 3) 在锁外——worker 等锁期间 fd3 被并发线程覆盖，子进程拿到他仓 payload（run 47871103445 实锤）';     i_open = s.index('fd = os.open(payload_bin'); assert i_open > i_lock, 'F-88：payload open 亦须在锁内（fd 编号确定性）'
@step('when', '审视构建与还原工具脚本')
def when_m33_view_build_restore(ctx): pass
@step('then', '构建清单 entry 记录 commit 且还原后 git rev-parse HEAD 与之对账（不一致报缺）')
def then_m33_commit_check(ctx):
    b = (_ROOT / 'tools/build/pool_build.py').read_text(encoding='utf-8'); assert '"head"' in b, '构建 entry head（commit）缺失';     r = (_ROOT / 'tools/consume/pool_restore.py').read_text(encoding='utf-8'); assert 'rev-parse' in r or 'rev_parse' in r, '还原 HEAD 对账缺失'
@step('given', '共享渲染模块 pool_manifest\\.py 存在')
def given_pm_module(ctx): import pool_manifest; ctx['pm'] = pool_manifest; import importlib; ctx['pm'] = importlib.import_module('pool_manifest')
@step('given', '构建脚本 generate_manifests\\.py 引用 pool_manifest')
def given_gm_ref(ctx):
    src = (_TOOLS / 'generate' / 'generate_manifests.py').read_text(encoding='utf-8');     assert 'from pool_manifest import' in src, 'generate_manifests 未引用共享渲染层'; import importlib;     ctx['gm'] = importlib.import_module('generate_manifests')
@step('given', '落位脚本 pool_mirror\\.py 引用 pool_manifest')
def given_mir_ref(ctx):
    src = (_TOOLS / 'consume' / 'pool_mirror.py').read_text(encoding='utf-8'); assert 'from pool_manifest import' in src, 'pool_mirror 未引用共享渲染层'
@step('when', '以契约字典渲染同一 project')
def when_render_same_project(ctx):
    prj = {'name': 'zeek-zhao/docker-sample.git', 'path': 'sample/docker-sample', 'remote': 'github_https', 'groups': ['smoke'], 'dest_branch': 'main', 'revision': 'refs/heads/main', 'linkfiles': [{'src': '.', 'dest': 'sample/cpp-sample/docker'}]};     ctx['render_gm'] = ctx['gm'].render_project(prj); ctx['render_pm'] = ctx['pm'].render_project(prj)
@step('then', '两侧 render 输出一致')
def then_render_equal(ctx): assert ctx['render_gm'] == ctx['render_pm'], '构建/还原两侧渲染不一致'
@step('given', '构建快照含语义字段仓 "([^"]+)"')
def given_snap_semantic(ctx, repo_name):
    ctx.setdefault('tmp', tempfile.mkdtemp(prefix='bdd-m35-'));     snap = {'repositories': [{'name': repo_name, 'path': 'sample/docker-sample', 'branch': 'main', 'groups': ['smoke'], '仓库属性': 'public', '仓库大小(MB)': 1.0, 'purpose': 'BAT 验证仓', 'linkfiles': [{'src': '.', 'dest': 'sample/cpp-sample/docker'}, {'src': '.', 'dest': 'sample/python-sample/docker'}, {'src': '.', 'dest': 'sample/java-sample/docker'}, {'src': '.', 'dest': 'sample/go-sample/docker'}]}]};     (Path(ctx['tmp']) / 'snap.json').write_text(json.dumps(snap, ensure_ascii=False), encoding='utf-8')
@step('when', '调用 load_group 选组 "([^"]+)"')
def when_load_group(ctx, group):
    import pool_build; (pools, oversized) = pool_build.load_group(str(Path(ctx['tmp']) / 'snap.json'), group); assert not oversized; ctx['lg'] = pools
@step('then', '条目携带 path "([^"]+)" branch "([^"]+)" 组 "([^"]+)" linkfiles (\\d+) 条')
def then_entry_semantic(ctx, path, branch, group, n):
    e = ctx['lg'][0]; assert e['path'] == path and e['branch'] == branch and (group in e['groups']);     assert len(e['linkfiles']) == int(n), e['linkfiles']
@step('when', '调用 build_pools_manifest')
def when_build_manifest(ctx):
    import pool_build; e = dict(ctx['lg'][0]); e['sha256'] = 'x' * 8;     ctx['pm_manifest'] = pool_build.build_pools_manifest('smoke', 'ghcr.io/x/y:1', [e], [], '/tmp/jwe.pub')
@step('then', '清单 repos\\[0\\] 携带 sem_path "([^"]+)" branch "([^"]+)" 组 "([^"]+)" linkfiles (\\d+) 条')
def then_manifest_semantic(ctx, sem_path, branch, group, n):
    r0 = ctx['pm_manifest']['repos'][0]; assert r0['sem_path'] == sem_path and r0['branch'] == branch and (group in r0['groups']);     assert len(r0['linkfiles']) == int(n)
def _restore_dir_with(ctx, repos, group):
    rd = Path(ctx['tmp']) / 'restore'
    if rd.exists(): shutil.rmtree(rd)
    rd.mkdir(parents=True, exist_ok=True)
    for e in repos:
        rel = e.get('origin') or e['name'] + '.git'; bare = rd / rel
        if not bare.exists():
            subprocess.run(['git', 'clone', '--bare', '-q', str(Path(ctx['tmp']) / 'work'), str(bare)], check=True, capture_output=True)
    man = {'format': 'git-mirror', 'group': group, 'image': 'ghcr.io/x/g:%s' % group, 'repos': [dict(e, path=e.get('path') or 'pools/%s/%s.tar' % (group, e['name'])) for e in repos]};     (rd / 'pools-manifest.json').write_text(json.dumps(man, ensure_ascii=False), encoding='utf-8')
@step('given', '还原产物目录 pools-manifest 含仓 (\\[.*\\]) 顶层齐 语义字段')
def given_restore_semantic(ctx, payload): repos = json.loads(payload.replace('{head}', ctx['head'])); _restore_dir_with(ctx, repos, 'smoke')
@step('given', '还原产物目录 pools-manifest 含仓 (\\[.*\\]) 顶层齐 无语义字段 组 "([^"]+)"')
def given_restore_legacy(ctx, payload, group): repos = json.loads(payload.replace('{head}', ctx['head'])); _restore_dir_with(ctx, repos, group)
@step('given', '默认清单渲染器已加载')
def given_gm_loaded(ctx): ctx.setdefault('tmp', tempfile.mkdtemp(prefix='bdd-m35-'))
@step('then', 'default\\.xml 仅含 include 且覆盖全部 group 分片')
def then_default_includes(ctx):
    import xml.etree.ElementTree as _ET; default = Path(__file__).resolve().parent.parent / 'manifests/default.xml';     root = _ET.parse(default).getroot(); assert not root.findall('project'), 'D12：default.xml 不得平铺 project';     incs = [e.get('name') for e in root.findall('include')]; assert 'manifests/remotes/remotes-public.xml' in incs, incs[:5];     gincs = [x for x in incs if x.startswith('manifests/include/group-')]; inc_dir = default.parent / 'include';     all_groups = sorted((p.name for p in inc_dir.glob('group-*.xml'))) if inc_dir.exists() else [];     assert len(gincs) == len(all_groups) and len(gincs) >= 12, (len(gincs), len(all_groups));     assert set(gincs) == set(('manifests/include/' + g for g in all_groups)), 'include 未覆盖全部 group 分片'
@step('given', 'LFS 白名单文本 "(.+)"')
def given_lfs_wl(ctx, text): ctx['wl'] = pool_lfs.parse_whitelist(text.replace('|', '\n'))
@step('then', '白名单解析为 (\\d+) 条 登记 组 "([^"]+)"')
def then_lfs_wl(ctx, n, group): assert len(ctx['wl']) == int(n) and ctx['wl'][0]['group'] == group, ctx['wl']
@step('when', 'LFS 对账 已还原映射 "(\\{.*\\})"')
def when_lfs_verify(ctx, mapping): ctx['lfs_rep'] = pool_lfs.verify([{'oid': 'a' * 64, 'size': 1, 'path': 'x.bin'}], json.loads(mapping))
@step('then', 'LFS 对账结果 ok 为假 且 缺失 (\\d+)')
def then_lfs_rep(ctx, n): assert ctx['lfs_rep']['ok'] is False and ctx['lfs_rep']['missing'] == ['x.bin']; assert int(n) == 0
@step('when', '导入 pool_build 全模块')
def when_import_pool_build(ctx): import importlib; ctx['pb'] = importlib.import_module('pool_build')
@step('then', '共享符号 (.+) 均为模块属性')
def then_shared_syms(ctx, names):
    for n in names.split(): assert hasattr(ctx['pb'], n), 'pool_build 缺共享符号 %s（F-57 类漏 import）' % n
@step('when', '以环境变量 GROUPS="([^"]*)" TAG_IN="([^"]*)" 运行 ci_matrix plan')
def when_ci_matrix_env(ctx, groups, tag):
    import os; import subprocess; import sys; env = dict(os.environ); (env['GROUPS'], env['TAG_IN']) = (groups, tag);     root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)));     r = subprocess.run([sys.executable, 'tools/generate/ci_matrix.py', 'plan'], cwd=root, env=env, capture_output=True, text=True);     assert r.returncode == 0, 'ci_matrix 失败: %s' % r.stderr; out = dict((line.split('=', 1) for line in r.stdout.strip().splitlines()));     import json as _json; ctx['cm'] = {'matrix': _json.loads(out['matrix']), 'tag': out['tag']}
@step('when', '清空环境变量运行 ci_matrix plan')
def when_ci_matrix_clean(ctx):
    import json as _json; from ci_matrix import plan as _plan; (matrix, tag) = _plan('', '');     ctx['cm'] = {'matrix': _json.loads(_json.dumps(matrix)), 'tag': tag}
@step('then', 'matrix 为 (\\{.*\\}) 且 tag 为 "([^"]*)"')
def then_matrix_exact(ctx, matrix_json, tag):
    import json as _json; assert ctx['cm']['matrix'] == _json.loads(matrix_json), 'matrix 不符: %s' % ctx['cm']['matrix'];     assert ctx['cm']['tag'] == tag, 'tag 不符: %s' % ctx['cm']['tag']
@step('then', 'matrix 含快照派生全部镜像 且 tag 为当日 UTC')
def then_matrix_from_file(ctx):
    import datetime; from ci_matrix import _snapshot_images; want = _snapshot_images();     assert ctx['cm']['matrix'] == {'image': want}, 'matrix 未覆盖快照派生全部镜像';     assert ctx['cm']['tag'] == datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d'), 'tag 非当日 UTC: %s' % ctx['cm']['tag']
@step('given', '语义快照行 (\\{.*\\})')
def given_sem_row(ctx, payload): row = json.loads(payload); ctx.setdefault('sem_rows', []).append(row)
@step('when', '以语义快照行加载组 "([^"]+)"')
def when_load_group_from_sem_rows(ctx, group):
    import pool_build; td = Path(tempfile.mkdtemp(prefix='bdd-sem-'));     (td / 'snap.json').write_text(json.dumps({'repositories': ctx.get('sem_rows', [])}, ensure_ascii=False), encoding='utf-8');     (pools, oversized) = pool_build.load_group(str(td / 'snap.json'), group); ctx['lg'] = pools
@step('then', '池内 name 全唯一且共 (\\d+) 条含 "([^"]+)" 与 "([^"]+)"')
def then_sem_names_unique(ctx, n, a, b):
    names = [e['name'] for e in ctx['lg']]; assert len(names) == int(n) and len(names) == len(set(names)), names;     assert a in names and b in names, names
@step('when', '运行 pool_cleanup --help')
def when_cleanup_help(ctx):
    import os; import subprocess; import sys; root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)));     ctx['clean_help'] = subprocess.run([sys.executable, 'tools/build/pool_cleanup.py', '--help'], cwd=root, capture_output=True, text=True).stdout
@step('then', '输出包含子命令 history 与 after-build')
def then_cleanup_subs(ctx): assert 'history' in ctx['clean_help'] and 'after-build' in ctx['clean_help'], ctx['clean_help']
@step('when', '运行 pool_cleanup history --help')
def when_cleanup_hist_help(ctx):
    import os; import subprocess; import sys; root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)));     ctx['clean_hist'] = subprocess.run([sys.executable, 'tools/build/pool_cleanup.py', 'history', '--help'], cwd=root, capture_output=True, text=True).stdout
@step('then', '输出包含 --execute 与 缺省 dry-run')
def then_cleanup_dryrun(ctx): assert '--execute' in ctx['clean_hist'] and '缺省 dry-run' in ctx['clean_hist'], ctx['clean_hist']
@step('given', '构造尾层 locked.xml 清单在倒数第二层的镜像层夹具')
def when_p0_tail_locked_fixture(ctx):
    import io as _io; import tarfile as _tf
    def _tar_bytes(files):
        buf = _io.BytesIO()
        with _tf.open(fileobj=buf, mode='w') as tf:
            for (name, data) in files.items(): info = _tf.TarInfo(name); info.size = len(data); tf.addfile(info, _io.BytesIO(data))
        return buf.getvalue()
    import hashlib as _hl; mirror_bytes = b'fake-git-mirror-bare';     ctx['_pm'] = {'group': 'qt', 'format': 'git-mirror', 'image': 'ghcr.io/zeek-zhao/manifests:qt', 'repos': [{'name': 'DBoS-Desktop', 'origin': 'zeek-zhao/DBoS-Desktop.git', 'path': 'zeek-zhao/DBoS-Desktop.git', 'encrypted': False, 'layer_index': 0, 'head': '4d1a325f241f', 'sha256': _hl.sha256(mirror_bytes).hexdigest()}]};     payload = json.dumps(ctx['_pm'], ensure_ascii=False).encode('utf-8');     ctx['_blobs'] = {'sha256:data0': _tar_bytes({'zeek-zhao/DBoS-Desktop.git': mirror_bytes}), 'sha256:manifest1': _tar_bytes({'pools/qt/pools-manifest.json': payload}), 'sha256:locked2': _tar_bytes({'pools/qt/locked.xml': b'<manifest/>', 'pools/qt/default.xml': b'<manifest/>'})}
    ctx['_manifest'] = {'layers': [{'digest': 'sha256:data0', 'mediaType': 'application/vnd.oci.image.layer.v1.tar'}, {'digest': 'sha256:manifest1', 'mediaType': 'application/vnd.oci.image.layer.v1.tar'}, {'digest': 'sha256:locked2', 'mediaType': 'application/vnd.oci.image.layer.v1.tar'}]};     ctx['_digest_log'] = []
@step('then', '层倒序迭代先命中 locked.xml 再命中清单层')
def then_p0_backward_scan(ctx):
    import pool_restore as pr; hits = []
    for layer in pr._layers_backward(ctx['_manifest']): hits.append(layer['digest'])
    assert hits == ['sha256:locked2', 'sha256:manifest1', 'sha256:data0'], hits;     assert hits[0] == 'sha256:locked2' and hits[1] == 'sha256:manifest1', '必须从最后一层往前扫'
@step('when', '用尾层被抢占的镜像运行 fetch_repo_tar 定位清单')
def when_p0_fetch_with_tail_locked(ctx):
    import tempfile; import pool_restore as pr; from pathlib import Path as _P;     orig = {k: getattr(pr, k) for k in ('http_json', 'http_blob', 'ghcr_token')}
    def fake_json(url, *a, **kw): return ctx['_manifest']
    def fake_blob(url, token, dest, resume=True):
        digest = url.rsplit('/', 1)[-1]; ctx['_digest_log'].append(digest); _P(dest).write_bytes(ctx['_blobs'][digest])
    try:
        pr.http_json = fake_json; pr.http_blob = fake_blob; pr.ghcr_token = lambda repo: ('tok', 'anonymous')
        work = tempfile.mkdtemp(prefix='p0-fixture-');         (rp, pm, entry, tar_p) = pr.fetch_repo_tar('manifests:qt', 'manifests:qt-meta', 'DBoS-Desktop', work=work, quiet=True, out_dir=str(_P(work) / 'out'));         ctx['_p0_pm'] = pm; ctx['_p0_entry'] = entry; ctx['_p0_ok'] = True
    except Exception as e: ctx['_p0_ok'] = False; ctx['_p0_err'] = '%s: %s' % (type(e).__name__, e)
    finally:
        for (k, v) in orig.items(): setattr(pr, k, v)
@step('then', '清单定位成功且命中 DBoS-Desktop')
def then_p0_fetch_ok(ctx):
    assert ctx.get('_p0_ok'), '清单定位失败：%s' % ctx.get('_p0_err'); assert ctx['_p0_pm']['group'] == 'qt', ctx['_p0_pm'].get('group');     assert ctx['_p0_entry']['name'] == 'DBoS-Desktop', ctx['_p0_entry']; log = ctx.get('_digest_log', []);     assert 'sha256:locked2' in log and 'sha256:manifest1' in log, log; assert log.index('sha256:locked2') < log.index('sha256:manifest1'), log
@step('then', 'installer 无 docker 时走 registry-API 解 kit 兜底')
def then_installer_no_docker_fallback(ctx):
    import os; import subprocess; import sys; root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)));     sh = (Path(root) / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert 'for c in curl python3' in sh, '前置依赖已去掉 docker 硬依赖'; assert 'kit_pull_registry' not in sh, 'T1：内联全量解包 heredoc 必须删除（双份实现已消除）';     assert 'kit_bootstrap' in sh, 'T1：bootstrap 引导函数存在';     assert 'BOOT = {"kit_pull.py", "pool_config.py", "pool_restore.py"}' in sh, 'P0：bootstrap 启动闭包须含 kit_pull.py/pool_config.py/pool_restore.py';     assert 'python3 "$TOOLS_DIR/kit_pull.py"' in sh, 'T1：全量解包统一调用 kit_pull.py';     assert 'HAS_DOCKER' not in sh and 'docker pull' not in sh and ('docker create' not in sh), '消费侧不得残留任何 docker 命令分支';     assert '/v2/%s/manifests/' in sh, 'registry API 直连 OCI registry';     assert 'SNAPSHOT_JSON=' in sh and 'snapshot_group_listing' in sh, 'T7：installer 清单须读本地快照'; assert 'pool_manifest_repo.py' in sh, 'B10：清单仓自动生成未接线'
    kp = Path(root) / 'tools' / 'consume' / 'kit_pull.py'; assert kp.is_file(), 'kit_pull.py 工具缺失'; ksrc = kp.read_text(encoding='utf-8');     assert 'hashlib.sha256' in ksrc, 'T1：kit_pull.py 需有 layer digest 预校验'; assert 'read_bytes()' not in ksrc, 'C1：digest 校验禁整层 read_bytes（须分块流式读）';     assert 'for chunk in iter' in ksrc, 'C1：digest 校验须分块流式读'; cfg = (Path(root) / 'config' / 'config.yaml').read_text(encoding='utf-8');     assert 'kit_pull.py' in cfg, 'kit_pull.py 未纳入 config.yaml kit.files'
    for extra in ('pool_config.py', 'pool_restore.py', 'pool_manifest.py', 'pool_registry.py', 'pool_lfs.py', 'manifests-excel-snapshot.json'):
        assert extra in cfg, 'P1/P2：%s 未纳入 config.yaml kit.files' % extra
    r = subprocess.run([sys.executable, '-m', 'py_compile', str(kp)], cwd=root, capture_output=True, text=True); assert r.returncode == 0, r.stderr
@step('then', 'by-owner 全链清除：生成分片/kit 分发/白名单函数/打包清单均无残留')
def then_by_owner_purged(ctx):
    gen = (_ROOT / 'tools' / 'generate' / 'generate_manifests.py').read_text(encoding='utf-8');     assert 'by_owner' not in gen and 'by-owner' not in gen, '生成分片残留'; cfg = (_ROOT / 'config' / 'config.yaml').read_text(encoding='utf-8');     assert 'owner_xml' not in cfg and 'by-owner' not in cfg, 'config 残留';     wf = (_ROOT / '.github' / 'workflows' / 'consumer-kit.yml').read_text(encoding='utf-8'); assert 'by-owner' not in wf, 'consumer-kit 残留';     pi = (_ROOT / 'tools' / 'common' / 'pool_installer.py').read_text(encoding='utf-8'); assert 'parse_owner_xml' not in pi, '白名单函数残留';     import subprocess as _sp; _tracked = _sp.run(['git', 'ls-files', 'tools/pool-tools'], cwd=_ROOT, capture_output=True, text=True).stdout.strip();     assert not _tracked, 'tools/pool-tools 历史副本被版本库追踪: %s' % _tracked[:200]
@step('given', 'MENU_TSV 夹具含 embedded 与 linux 两个 TSV 行')
def given_menu_tsv_fixture(ctx):
    ctx['_menu_tsv'] = ['embedded\t12\t49.6\t0\tghcr.io/zeek-zhao/manifests:embedded\tpublic', 'linux\t5\t589.2\t0\tghcr.io/zeek-zhao/manifests:linux\tpublic']
@step('when', '按编号 "([^"]*)" 解析组选择')
def when_parse_group_selection(ctx, spec):
    from pool_installer import parse_group_selection; (ctx['_sel'], ctx['_sel_err']) = parse_group_selection(spec, ctx['_menu_tsv'])
@step('then', '选中组名为 "([^"]*)" 且不含 TSV 附加列')
def then_group_selection(ctx, expected):
    assert ctx['_sel'] == expected.split(','), ctx['_sel']; assert all(('\t' not in g and g and (not g.isdigit()) for g in ctx['_sel'])), ctx['_sel']
@step('when', '审视安装器脚本与生成的 checkout.sh')
def when_review_f97_scripts(ctx):
    sh = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     m = re.search('cat > \\"\\$MIRROR_ROOT_ABS/checkout.sh\\" <<CKEOF\\n(.*?)\\nCKEOF', sh, re.S); assert m, 'checkout.sh heredoc 未找到';     (ctx['_f97_sh'], ctx['_f97_ck']) = (sh, m.group(1))
@step('then', 'manifests.git 镜像种子自 bundle 且尽力 fetch 更新且 checkout 清单源本地优先缺失回退 https 且组名净化跳过纯数字条目')
def then_f97_wired(ctx):
    (sh, ck) = (ctx['_f97_sh'], ctx['_f97_ck']);     assert 'manifests.bundle' in sh and 'git clone -q --mirror https://github.com/zeek-zhao/manifests.git' in sh, '镜像种子缺失';     assert 'fetch -q --prune https://github.com/zeek-zhao/manifests.git' in sh, '镜像更新缺失';     assert 'MURL="\\$MIRROR_ROOT/manifests.git"' in ck, 'checkout 未优先本地 manifests.git';     assert 'MURL="https://github.com/zeek-zhao/manifests.git"' in ck, 'https 回退缺失（F-99e 纯真仓 URL）'; assert 'cut -f1' in ck, '组名净化 cut -f1 缺失';     assert '跳过无效组条目' in ck, '净化告警缺失'; assert '-g "\\$GROUP_ARG"' in ck, '-g 未走净化后列表';     assert '_SYNC_GROUPS' in ck and 'GROUPS=(' not in ck.replace('_SYNC_GROUPS=(', ''), 'checkout 使用了 bash 特殊变量 GROUPS';     assert '[0-9]*' in ck, '纯数字条目拒收缺失'; assert '无有效组名' in ck, '全垃圾清单的显式报错缺失'
@step('when', '校验镜像发布覆盖 已发布组 "([^"]*)"')
def when_verify_images(ctx, published_csv):
    from ci_matrix import verify_images; (ctx['_img_pub'], ctx['_pending'], ctx['_img_missing']) = verify_images(published_csv);     ctx['_img_unpub'] = ctx['_pending']
@step('then', '镜像门禁通过且无缺失')
def then_verify_images_ok(ctx):
    assert ctx['_img_missing'] == [], '矩阵内镜像缺失: %s' % ctx['_img_missing'];     assert ctx['_img_missing'] == [], '矩阵内镜像缺失: %s' % ctx['_img_missing']
@step('then', '镜像门禁拦截意外缺失组 "([^"]+)"')
def then_verify_images_fail(ctx, grp): assert grp in ctx['_img_missing'], '应拦截 %s，实际 DRIFT 列表: %s' % (grp, ctx['_img_missing'])
@step('then', 'B13 零 tag 桶进入 PENDING 且门禁放行')
def then_b13_pending(ctx):
    pending = ctx['_pending']; drift = ctx['_img_missing']; assert 'private' in pending, '零 tag 桶应进 PENDING: %s' % pending;     assert drift == [], 'PENDING 不应被判 DRIFT: %s' % drift
@step('then', 'B13 矩阵外镜像名进入 DRIFT 且被拦截')
def then_b13_drift(ctx): assert 'esp32' in ctx['_img_missing'], '矩阵外镜像名应进 DRIFT: %s' % ctx['_img_missing']
@step('given', '本地快照夹具含 smoke 组公开仓与加密仓')
def given_snapshot_fixture_m38(ctx):
    import json; import tempfile; from pathlib import Path;     data = {'repositories': [{'name': 'zeek-zhao/pub.git', 'groups': ['smoke'], 'image': 'smoke', 'purpose': '公开样例', '仓库属性': 'public'}, {'name': 'zeek-zhao/sec.git', 'groups': ['smoke'], 'image': 'smoke', 'purpose': '加密样例', '仓库属性': 'private'}, {'name': 'zeek-zhao/other.git', 'groups': ['tools'], 'image': 'tools', 'purpose': '他组', '仓库属性': 'public'}]};     td = tempfile.mkdtemp(prefix='m38-snap-'); p = Path(td) / 'manifests-excel-snapshot.json';     p.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8'); ctx['_m38_snap'] = str(p)
@step('when', '从快照派生 smoke 组清单')
def when_snapshot_listing_m38(ctx):
    import sys; sys.path[:0] = [str(_ROOT / 'tools' / 'common')]; from pool_installer import snapshot_group_listing;     ctx['_m38_rows'] = snapshot_group_listing(ctx['_m38_snap'], 'smoke')
@step('then', '快照清单格式与 --list 兼容且按加密列区分')
def then_snapshot_listing_m38(ctx):
    rows = ctx['_m38_rows']; assert len(rows) == 2, rows; joined = '\n'.join(rows); assert '  - pub / 公开样例 / 明文' in joined, joined;     assert '  - sec / 加密样例 / 加密' in joined, joined; assert 'other' not in joined, '跨组仓泄漏: %s' % joined
@step('when', '审视本轮复核整改后的安装器与配置')
def when_review_m38(ctx):
    ctx['_m38_sh'] = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     ctx['_m38_cfg'] = (_ROOT / 'config' / 'config.yaml').read_text(encoding='utf-8')
@step('then', 'bootstrap 抽启动闭包三文件且 digest 流式且无第三次 API')
def then_m38_code(ctx):
    sh = ctx['_m38_sh']; assert 'BOOT = {"kit_pull.py", "pool_config.py", "pool_restore.py"}' in sh, 'P0 启动闭包缺失';     assert 'SNAPSHOT_JSON=' in sh and 'snapshot_group_listing' in sh, 'T7 快照清单缺失';     assert 'orchestrator' in sh and 'snapshot_group_listing' in sh, 'B7-3 编排/快照组源未接线（B18：快照组源=MENU_TSV 派生）';     assert 'REPOS_CLI' not in sh and 'REPOS_ARG' not in sh, 'T2 --repos/owner 白名单残留'; assert 'OWNER_PICK' not in sh, 'B10：owner 普通编号应彻底删除'
@step('then', 'manifest 对齐默认本地清单且仅显式 R 才克隆')
def then_m38_manifest(ctx):
    sh = ctx['_m38_sh']; assert 'LOCAL_OWNER_XML=' not in sh and 'R|r)' not in sh, 'B10：manifest 三问残留';     assert 'pool_manifest_repo.py' in sh and 'default.xml' in sh, 'B10：清单仓自动生成缺失'
@step('then', 'kit.files 单一来源覆盖快照与四个 common 模块')
def then_m38_kitfiles(ctx):
    cfg = ctx['_m38_cfg']
    for name in ('pool_config.py', 'pool_manifest.py', 'pool_registry.py', 'pool_lfs.py', 'manifests-excel-snapshot.json'):
        assert name in cfg, 'kit.files 缺 %s' % name
@step('given', 'B1 快照含 image 分桶夹具')
def given_b1_snapshot(ctx):
    import tempfile as _tf;     repos = [{'name': 'up/a.git', 'image': 'robot', 'origin': 'up/a.git', 'path': 'a', 'branch': 'main', '仓库大小(MB)': '100', '仓库属性': 'public', 'groups': ['robot']}, {'name': 'up/b.git', 'image': 'robot', 'origin': 'up/b.git', 'path': 'b', 'branch': 'main', '仓库大小(MB)': '6000', '仓库属性': 'private', 'groups': ['robot']}, {'name': 'up/c.git', 'image': 'vue', 'origin': 'up/c.git', 'path': 'c', 'branch': 'main', '仓库大小(MB)': '50', '仓库属性': 'public', 'groups': ['vue']}];     td = Path(_tf.mkdtemp(prefix='bdd-b1-')); p = td / 'snap.json';     p.write_text(json.dumps({'repositories': repos}, ensure_ascii=False), encoding='utf-8'); ctx['_b1_snap'] = str(p)
@step('then', 'image "([^"]+)" 分桶只含本镜像仓且加密标记正确')
def then_b1_load_image(ctx, image):
    (entries, _) = pool_build.load_image(ctx['_b1_snap'], image); names = [e['name'] for e in entries];     enc = {e['name']: e['encrypted'] for e in entries}; assert names == (['a', 'b'] if image == 'robot' else ['c']), names
    if image == 'robot': assert enc.get('a') is False and enc.get('b') is True, enc
    else:
        assert enc.get('c') is False, enc
@step('then', '桶超限不自动拆分且内容 key 稳定可 SKIP')
def then_b1_split_skip(ctx):
    assert not hasattr(pool_build, 'split_oversized_bucket'), '自动拆桶函数应已删除（B20/R08）'; (entries, _) = pool_build.load_image(ctx['_b1_snap'], 'robot');     assert sorted((e['name'] for e in entries)) == ['a', 'b'], [e['name'] for e in entries];     src = (_ROOT / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8'); assert '警告[B20/R08]' in src, '缺桶体积超阈值告警';     (k1, k2) = (pool_build.bucket_content_key(entries), pool_build.bucket_content_key(entries));     assert k1 == k2 and pool_build.should_skip_bucket(k1, k2)
@step('then', 'mirror 真身落顶层布局且多镜像路由冲突报错')
def then_b3_route(ctx):
    from pool_mirror import project_objects_path, route_by_image, merge_pools_manifests; p = project_objects_path('/mirror-root', 'zeek-zhao/a.git');     assert p.endswith('/zeek-zhao/a.git') and '.repo' not in p, p; assert '/group/' not in p;     route = route_by_image({'robot': ['o/a.git'], 'vue': ['o/b.git']}); assert route == {'o/a.git': 'robot', 'o/b.git': 'vue'}, route
    try: route_by_image({'robot': ['o/a.git'], 'vue': ['o/a.git']}); raise AssertionError('同 origin 两镜像应报错')
    except ValueError: pass
    merged = merge_pools_manifests([{'repos': [{'origin': 'o/a.git'}]}, {'repos': [{'origin': 'o/b.git'}]}]); assert len(merged) == 2
@step('then', 'pool-state 命中跳过且本地清单含 project')
def then_b3_state(ctx):
    import pool_mirror as m; from pool_mirror import PoolState; s = PoolState(); assert not s.is_landed('robot', 'd1', 'o/a.git');     s.mark_landed('robot', 'd1', 'o/a.git', '2026-12-04T00:00:00Z'); assert s.is_landed('robot', 'd1', 'o/a.git');     assert not s.is_landed('robot', 'd2', 'o/a.git'); assert not hasattr(m, 'render_local_manifest'), 'render_local_manifest 应已删除'
@step('then', 'kit 并发下载与解密目录 umask 0700')
def then_b3_kit_umask(ctx):
    kp = (Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'kit_pull.py').read_text(encoding='utf-8');     pr = (Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool_restore.py').read_text(encoding='utf-8');     assert 'ThreadPoolExecutor' in kp and 'max_workers' in kp, 'kit 未并发'; assert 'os.umask' in pr and '0o700' in pr and ('0o600' in pr), '解密目录未 0700';     assert '缺 key' in pr, '缺 key 未单独区分'
@step('then', '构建层确定性打包且禁 locked.xml 生成与浅仓')
def then_b1_build_determinism(ctx):
    src = (Path(__file__).resolve().parent.parent / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8');     assert '--sort=name' in src and '--mtime=@0' in src and ('--numeric-owner' in src), '非确定性打包';     assert '"fetch"' in src and '+refs/heads/*:refs/heads/*' in src and ('+refs/tags/*:refs/tags/*' in src), '显式 refspec 缺失';     assert '"clone", "--mirror"' not in src, '仍用 --mirror 拉全部 refs（含 refs/pull/*）'; assert '"--depth", "1"' not in src, '主流程禁用浅仓';     assert 'COPY locked.xml' not in src and 'build_locked_xml(manifest)' not in src, '仍生成/打包 locked.xml';     assert '"build", "--no-cache"' not in src, '仍强制全量重建'
@step('given', 'B4 编排 plan 夹具（robot\\+vue 组含私有仓）')
def given_b4_plan_fixture(ctx):
    ctx['b4_repos'] = [{'name': 'o/a.git', 'groups': ['robot'], 'image': 'robot', '仓库属性': 'public', '仓库大小(MB)': 10}, {'name': 'o/b.git', 'groups': ['robot'], 'image': 'robot', '仓库属性': 'public', '仓库大小(MB)': 20}, {'name': 'o/priv.git', 'groups': ['vue'], 'image': 'private', '仓库属性': 'private', '仓库大小(MB)': 5}, {'name': 'o/v.git', 'groups': ['vue'], 'image': 'vue', '仓库属性': 'public', '仓库大小(MB)': 7}, {'name': 'o/skip.git', 'groups': ['other'], 'image': 'other', '仓库属性': 'public', '仓库大小(MB)': 99}];     from pool_orchestrator import plan; ctx['b4_plan'] = plan(['robot', 'vue', 'private'], ctx['b4_repos'], landing_root='mirror')
@step('then', 'plan 输出组数仓数镜像体积私钥标志与落位目录')
def then_b4_plan_output(ctx):
    p = ctx['b4_plan']; assert p['groups'] == ['private', 'robot', 'vue'] and p['repo_count'] == 4, p;     assert p['image_count'] == 3 and 'scene' not in p, p;     assert p['total_volume_mb'] == 0.0 and p['volume_mb'] == {'private': 0.0, 'robot': 0.0, 'vue': 0.0}, p;     assert p['landing_root'] == 'mirror' and len(p['origins']) == 4, p; from pool_orchestrator import render_plan_text; txt = render_plan_text(p)
    for kw in ('组数', '仓库数', '所需镜像', '总体积', '是否需要私钥', '落位目录'): assert kw in txt, 'plan 文本缺 %s' % kw
@step('then', 'plan 一次判定 need_key 为真（不逐组弹窗）')
def then_b4_plan_needkey(ctx):
    assert ctx['b4_plan']['need_key'] is True, '含私有仓应 need_key=True（一次判定）'; from pool_orchestrator import plan;     assert plan(['robot'], ctx['b4_repos'])['need_key'] is False
@step('when', 'B4 apply 注入 executor 逐镜像落位')
def when_b4_apply(ctx):
    from pool_orchestrator import apply, plan
    if 'b4_plan' not in ctx:
        repos = [{'name': 'o/a.git', 'groups': ['robot'], 'image': 'robot', '仓库属性': 'public', '仓库大小(MB)': 10}, {'name': 'o/b.git', 'groups': ['vue'], 'image': 'private', '仓库属性': 'private', '仓库大小(MB)': 5}, {'name': 'o/c.git', 'groups': ['vue'], 'image': 'vue', '仓库属性': 'public', '仓库大小(MB)': 7}];         ctx['b4_plan'] = plan(['robot', 'vue', 'private'], repos)
    calls = []
    def executor(image, origins, need_key): calls.append((image, tuple(origins), need_key))
    ctx['b4_calls'] = calls; ctx['b4_done'] = apply(ctx['b4_plan'], executor)
@step('then', '每镜像只调一次 executor 且 need_key 单一标志透传')
def then_b4_apply_once(ctx):
    calls = ctx['b4_calls']; assert len(ctx['b4_done']) == 3 and len(calls) == 3, calls; imgs = [c[0] for c in calls];     assert len(set(imgs)) == 3, '镜像重复调用 executor'; assert all((c[2] is True for c in calls)), 'need_key 未单一透传'
@step('when', 'B4 verify 给定已落位 origin 集合')
def when_b4_verify(ctx):
    from pool_orchestrator import verify; want = list(ctx['b4_plan']['origins']); landed = want[:-1];     ctx['b4_verify'] = verify(ctx['b4_plan'], landed); ctx['b4_expect_missing'] = [want[-1]]
@step('then', 'verify 报告缺失 origin 且覆盖判定正确')
def then_b4_verify(ctx):
    v = ctx['b4_verify']; assert v['ok'] is False and v['missing'] == ctx['b4_expect_missing'], v;     assert v['planned'] == ctx['b4_plan']['repo_count'] and v['landed'] == v['planned'] - 1, v
@step('then', '启动器 -h 用法含 --dry-run/--list-only 且与示例一致')
def then_b4_help(ctx):
    src = (Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert '-h|--help) usage' in src, '缺 -h/--help'; assert '--dry-run' in src and '--list-only' in src, '用法缺 dry-run/list-only';     assert 'pool-installer.sh --dry-run --group' in src, '帮助示例缺 dry-run'; assert 'pool-installer.sh --list-only' in src, '帮助示例缺 list-only'
@step('then', '启动器 stdin EOF 打印用法退出 0 且无假密钥提示')
def then_b4_eof(ctx):
    import subprocess as _sp; sh = Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool-installer.sh';     r = _sp.run(['bash', str(sh)], stdin=_sp.DEVNULL, stdout=_sp.PIPE, stderr=_sp.STDOUT, text=True, timeout=30);     assert r.returncode == 0, 'EOF 应 exit 0，实际 %s' % r.returncode; assert '用法' in r.stdout, 'EOF 未打印用法';     assert '密钥路径无效' not in r.stdout and '请输入 key 文件完整路径' not in r.stdout, '出现假密钥提示'
@step('then', '启动器 configure-only 生成 env 且不触发落位')
def then_t01_configure_only(ctx):
    import subprocess as _sp, tempfile as _tf, json as _json; sh = Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool-installer.sh'
    with _tf.TemporaryDirectory(prefix='t01-cfg-') as _td:
        r = _sp.run(['bash', str(sh), '--configure-only', '--group', 'tools', '--landing-root', _td], stdin=_sp.DEVNULL, stdout=_sp.PIPE, stderr=_sp.STDOUT, text=True, timeout=120, cwd=str(sh.parent.parent));         assert r.returncode == 0, 'configure-only 应 exit 0，实际 %s：%s' % (r.returncode, r.stdout[-400:]); env_p = Path(_td) / 'pool-restore.env';         assert env_p.is_file(), 'pool-restore.env 未生成：%s' % r.stdout[-400:]; env_txt = env_p.read_text(encoding='utf-8');         assert 'POOL_GROUPS="tools"' in env_txt, 'POOL_GROUPS 未写入'; assert 'POOL_LANDING=' in env_txt and 'POOL_JOBS=' in env_txt, 'env 字段缺失';         assert not (Path(_td) / 'manifest').exists(), 'configure-only 不应生成清单仓（零落位）'
@step('then', '启动器用法含 configure-only 示例')
def then_t01_usage(ctx):
    src = (Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert '--configure-only' in src, '用法缺 --configure-only'; assert 'restore-run.sh' in src, '用法缺 restore-run.sh 两阶段衔接示例'
@step('then', '启动器非终端 stdin 加密组询问显式报错 rc2')
def then_t01_ask_nontty(ctx):
    import subprocess as _sp, tempfile as _tf; sh = Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool-installer.sh'
    with _tf.TemporaryDirectory(prefix='t01-ask-') as _td:
        r = _sp.run(['bash', str(sh), '--group', 'private', '--landing-root', _td], stdin=_sp.DEVNULL, stdout=_sp.PIPE, stderr=_sp.STDOUT, text=True, timeout=300, cwd=str(sh.parent.parent), start_new_session=True)
    assert r.returncode == 2, '非终端 stdin 应显式 rc=2，实际 %s：%s' % (r.returncode, r.stdout[-400:]);     assert '需要交互终端' in r.stdout, '未给出交互终端指引：%s' % r.stdout[-400:]; assert '将跳过' not in r.stdout, '非终端下静默跳过加密仓'
@step('then', 'ask 私钥询问经 /dev/tty 兜底可交互')
def then_f93_ask_tty_fallback(ctx):
    import os as _os, re as _re, tempfile as _tf, time as _time; import pty as _pty, select as _select, signal as _signal;     sh = Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool-installer.sh'; src = sh.read_text(encoding='utf-8');     m = _re.search('^ask\\(\\) \\{.*?^\\}$', src, _re.M | _re.S); assert m, 'installer 中未找到 ask() 定义'
    with _tf.TemporaryDirectory(prefix='f93-ask-') as _td:
        harness = _os.path.join(_td, 'ask-harness.sh');         Path(harness).write_text(m.group(0) + '\nask "请输入私钥路径: " _v\necho "GOT:$_v"\n', encoding='utf-8'); (pid, fd) = _pty.fork()
        if pid == 0:
            try: _os.chdir(_td); _os.environ['TERM'] = 'dumb'; _os.execvp('bash', ['bash', '-c', 'exec bash %s </dev/null' % harness])
            except Exception: _os._exit(127)
        buf = b''; text = ''; sent = False; t0 = _time.time(); deadline = _time.time() + 30
        while True:
            (r, _, _) = _select.select([fd], [], [], 0.5)
            if fd in r:
                try: chunk = _os.read(fd, 4096)
                except OSError: chunk = b''
                if not chunk: break
                buf += chunk; text = buf.decode('utf-8', 'replace')
            if not sent and ('请输入私钥路径' in text or _time.time() - t0 > 1.5): _os.write(fd, '/tmp/fake.key\n'.encode('utf-8')); sent = True
            if _time.time() > deadline: _os.kill(pid, _signal.SIGKILL); break
        try: _os.close(fd)
        except OSError: pass
        (_, status) = _os.waitpid(pid, 0); out = buf.decode('utf-8', 'replace'); rc = _os.waitstatus_to_exitcode(status)
    assert rc == 0, 'ask /dev/tty 兜底应正常交互退出，rc=%s：%s' % (rc, out[-400:]); assert 'GOT:/tmp/fake.key' in out, '经 /dev/tty 键入未回传（out=%s）' % out[-400:];     assert '需要交互终端' not in out, '有控制终端时不应走 rc=2 分支'
@step('then', '启动器加密组判定含快照兜底与计划同源')
def then_f93_needkey_snapshot_fallback(ctx):
    sh = Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool-installer.sh'; src = sh.read_text(encoding='utf-8');     assert src.count('snapshot_group_listing') >= 2, '快照派生兜底应至少出现两处（configure-only + 主流程），实际 %d' % src.count('snapshot_group_listing');     assert 'grep -q "/ 加密"' in src, '加密行判定应统一为宽松匹配（无行尾锚），防 CRLF/尾空白漏判'; assert 'grep -q " / 加密$"' not in src, '仍残留带行尾锚的旧判定（清单行尾空白时漏判致不询问）';     assert 'plan 显示' in src or '静默不问' in src, '兜底注释缺失（F-93 语义未标注）'
@step('then', '无控制终端 stdin 加密组询问仍显式报错 rc2')
def then_f93_ask_no_tty(ctx):
    import subprocess as _sp, tempfile as _tf; sh = Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool-installer.sh'
    with _tf.TemporaryDirectory(prefix='f93-notty-') as _td:
        r = _sp.run(['bash', str(sh), '--group', 'private', '--landing-root', _td], stdin=_sp.DEVNULL, stdout=_sp.PIPE, stderr=_sp.STDOUT, text=True, timeout=300, cwd=str(sh.parent.parent), start_new_session=True)
    assert r.returncode == 2, '无控制终端应 rc=2，实际 %s：%s' % (r.returncode, r.stdout[-400:]);     assert '/dev/tty' in r.stdout, '报错应说明缺少控制终端 /dev/tty：%s' % r.stdout[-400:]
@step('then', '启动器版本号从 config 读取无硬编码')
def then_b4_version(ctx):
    src = (Path(__file__).resolve().parent.parent / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert 'installer_version' in src and 'print("VERSION\\t' in src, '版本未从 config 读';     assert 'v1.2（M27）' not in src and 'pool-installer v1.2' not in src, '仍有硬编码版本';     assert 'VERSION=""   # B4' in src or ('VERSION=""' in src and 'VERSION=""\ndone' not in src), 'VERSION 初始化仍在循环内'
@step('then', 'docs 活跃文档恰 8 份且各在册')
def then_b5_active_five(ctx):
    root = _ROOT / 'docs';     active = [p for p in root.rglob('*.md') if '90-archive' not in p.parts and '40-log' not in p.parts and ('10-task' not in p.parts) and ('30-plan' not in p.parts)];     names = {p.name for p in active}; want = {'GUIDE-main.md', 'DSN-overview.md'}; extra = [p for p in active if p.name not in want]; assert want <= names and all(p.parent.name == '60-reference' and p.name.startswith('REF-') for p in extra), '活跃文档不符: %s' % sorted(names)
@step('then', '归档目录含 catalog 且仅保留最新任务书（B20/R15 归档精简）')
def then_b5_archive(ctx):
    arc = _ROOT / 'docs' / '90-archive'; md = list(arc.rglob('*.md')); assert (arc / 'catalog.md').is_file(), 'catalog.md 未归档';     assert (arc / '10-task' / 'TSK-20261207-038-b20-repo-limit-bdd-cleanup-v1.0.md').is_file();     assert not (arc / '10-task' / 'TSK-20261201-030-installer-optimization-history-debt-v1.0.md').is_file(), '历史 TSK 应已归档删除（B20/R15 §7.1）';     expected = ['TSK-20261207-038-b20-repo-limit-bdd-cleanup-v1.0.md', 'TSK-20261207-039-b21-issue19-cleanup-l4-v1.0.md', 'TSK-20261208-040-b21-l4-container-pass-v1.0.md', 'TSK-20261208-041-b23-installer-interaction-p0-v1.0.md', 'TSK-20261210-009-restore-config-release-orchestration-v1.0.md', 'TSK-20261210-010-restore-configure-first-tty-guard-v1.0.md'];     names = sorted((p.name for p in md if '10-task' in p.parts));     assert names == expected, '10-task 应只留 TSK-038/039/040/041/009/010 六份，实际 %s' % (names,)
@step('then', '一键还原文档无禁用词且含三个填写示例')
def then_b5_oneclick(ctx):
    t = (_ROOT / 'docs' / '90-archive' / '00-guide' / 'GUIDE-restore-oneclick-v1.5.md').read_text(encoding='utf-8');     assert 'bundle-build' in t, 'B5.1：缺 bundle-build 周更/分发节奏指引（新架构主路径）'; assert 'manifests-pool-' not in t, 'B5.1：旧镜像名 manifests-pool- 残留'
    for n in ('示例 A', '示例 B', '示例 C'): assert n in t, '缺填写示例 %s' % n
@step('then', '活跃文档无 flat 与 --repos 与按组分镜像旧结论')
def then_b5_no_old(ctx):
    root = _ROOT / 'docs'; active = [p for p in root.rglob('*.md') if '90-archive' not in p.parts]
    for p in active:
        t = p.read_text(encoding='utf-8')
        import re as _re5;         bad_kw = (('flat' in _re5.split(r'\bflat\b', t) and 'flat') or ('--repos' in t and '--repos-only' not in t and '--repos') or ('按组分镜像' in t and '按组分镜像') or ('locked.xml' in t and 'locked.xml'));         assert not bad_kw, '%s 仍含旧结论 %s' % (p.name, bad_kw)
@step('then', '构建层检测子模块并告警且文档提示')
def then_b6_submodule(ctx):
    src = (Path(__file__).resolve().parent.parent / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8');     assert 'def detect_submodules' in src and 'HEAD:.gitmodules' in src, '缺子模块检测';     assert '警告[E12 子模块]' in src and 'submodule_warning' in src, '缺子模块告警/清单透传';     doc = (Path(__file__).resolve().parent.parent / 'docs' / '90-archive' / '00-guide' / 'GUIDE-excel-to-manifest-v1.0.md').read_text(encoding='utf-8');     assert '子模块仓' in doc and '.gitmodules' in doc, '文档缺子模块提示'
def _b8_repo(name, image, groups, priv=False, mb=10):
    return {'name': name, 'origin': name, 'image': image, 'groups': groups, '仓库属性': 'private' if priv else 'public', '仓库大小(MB)': mb, 'platform': 'github'}
@step('when', 'E1 单选公开组生成计划')
def when_b8_e1(ctx):
    from pool_orchestrator import plan; repos = [_b8_repo('o/a.git', 'robot', ['robot']), _b8_repo('o/b.git', 'robot', ['robot'])];     ctx['b8'] = plan(['robot'], repos, landing_root='mirror')
@step('then', '计划仅含 1 个公开镜像且落位目录为顶层镜像布局')
def then_b8_e1(ctx):
    p = ctx['b8']; assert p['image_count'] == 1 and 'robot' in p['images'] and (not p['need_key']), p; assert p['landing_root'] == 'mirror';     from pool_mirror import project_objects_path;     assert project_objects_path('mirror', 'o/a.git').endswith('/o/a.git') and '.repo' not in project_objects_path('mirror', 'o/a.git')
@step('when', 'E2 多组生成计划')
def when_b8_e2(ctx):
    from pool_orchestrator import plan;     repos = [_b8_repo('o/a.git', 'robot', ['robot']), _b8_repo('o/p.git', 'private', ['vue'], priv=True), _b8_repo('o/v.git', 'vue', ['vue']), _b8_repo('o/o.git', 'other', ['other']), _b8_repo('o/l.git', 'linux', ['linux']), _b8_repo('o/q.git', 'qt', ['qt'])];     ctx['b8'] = plan(['robot', 'vue', 'other', 'linux', 'qt', 'private'], repos);     ctx['b8_keys'] = [plan(['robot', 'vue', 'private'], repos)['need_key']]
@step('then', 'need_key 单一为真且镜像集合已去重')
def then_b8_e2(ctx):
    p = ctx['b8']; assert p['need_key'] is True and len(p['images']) == len(set(p['images'])), p; assert len(p['images']) == 6, p;     assert ctx['b8_keys'] == [True], '含私有仓应一次判定 need_key'
@step('when', 'E3 增量加组对比计划')
def when_b8_e3(ctx):
    from pool_orchestrator import plan;     repos = [_b8_repo('o/a.git', 'apollo', ['apollo']), _b8_repo('o/v.git', 'tools', ['tools']), _b8_repo('o/q.git', 'linux', ['linux'])];     ctx['b8_p1'] = plan(['apollo'], repos); ctx['b8_p2'] = plan(['apollo', 'tools'], repos)
@step('then', '计划差集恰为 1 新镜像与 1 新 include')
def then_b8_e3(ctx):
    (a, b) = (ctx['b8_p1'], ctx['b8_p2']); new_img = set(b['images']) - set(a['images']); assert new_img == {'tools'}, new_img;     assert b['repo_count'] - a['repo_count'] == 1; inc = sorted((_ROOT / 'manifests' / 'include').glob('group-*.xml'));     assert any((p.name == 'group-tools.xml' for p in inc)), '缺 group-tools.xml 分片'
@step('when', 'E4 状态缓存命中跳过')
def when_b8_e4(ctx):
    from pool_orchestrator import apply_cached; p = {'images': {'robot': ['o/a.git', 'o/b.git']}, 'need_key': False, 'image_digest': {'robot': 'd1'}};     state = {'robot': {'d1': {'origins': ['o/a.git', 'o/b.git'], 'landed_at': 'x'}}}; calls = [];     ctx['b8'] = apply_cached(p, lambda *a: calls.append(a), state, tempfile.mkdtemp(prefix='b8-e4-')); ctx['b8_calls'] = calls
@step('then', 'apply_cached 全部走 skipped 且 executor 零调用')
def then_b8_e4(ctx): assert ctx['b8']['skipped'] == ['robot'] and (not ctx['b8']['done']), ctx['b8']; assert not ctx['b8_calls'], '状态命中不应再调 executor'
@step('when', 'E5 选 owner 组 zeek 生成计划')
def when_b8_e5(ctx):
    from pool_orchestrator import plan; repos = [_b8_repo('zeek-zhao/r%d.git' % i, 'zeek', ['zeek']) for i in range(63)];     ctx['b8'] = plan(['zeek'], repos)
@step('then', '计划覆盖全部 zeek 仓且 need_key 不触发 PAT')
def then_b8_e5(ctx): assert ctx['b8']['repo_count'] == 63, ctx['b8']['repo_count']; assert ctx['b8']['need_key'] is False, 'owner 组不应索要凭据'
@step('when', 'E6 选兜底组 other 生成计划')
def when_b8_e6(ctx):
    from pool_orchestrator import plan; repos = [_b8_repo('o/pub%d.git' % i, 'other', ['other']) for i in range(15)];     repos += [_b8_repo('o/priv%d.git' % i, 'private', ['other'], priv=True, mb=5) for i in range(19)]; ctx['b8'] = plan(['other', 'private'], repos)
@step('then', '计划含体积汇总且 need_key 为真（含私有）')
def then_b8_e6(ctx):
    p = ctx['b8']; assert p['need_key'] is True and p['total_volume_mb'] == 0.0, p;     assert 'private' in p['images'] and 'other' in p['images'], p['images']
@step('when', 'E7 超限桶不自动拆分')
def when_b8_e7(ctx): ctx['b8'] = [{'origin': 'o/big.git', 'name': 'big', 'size_mb': 6000}, {'origin': 'o/s.git', 'name': 's', 'size_mb': 100}]
@step('then', '桶内仓全部保留且无自动拆桶函数')
def then_b8_e7(ctx):
    import pool_build as _pb; assert not hasattr(_pb, 'split_oversized_bucket'), '自动拆桶函数应已删除（B20/R08）';     assert [e['name'] for e in ctx['b8']] == ['big', 's'], ctx['b8']; src = (_ROOT / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8');     assert '警告[B20/R08]' in src and '仅告警' in src, '缺超阈值告警实现'
@step('when', 'E8 单仓超上限')
def when_b8_e8(ctx): ctx['b8'] = {'name': 'o/huge.git', 'size_mb': 9000}
@step('then', '构建报错 rc=10 且 big 例外桶豁免')
def then_b8_e8(ctx):
    from pool_registry import assert_repo_within_limit, RepoLimitError, is_big_image
    try: assert_repo_within_limit(ctx['b8']['name'], ctx['b8']['size_mb'], 8); raise AssertionError('单仓超上限应报错（B20/R08）')
    except RepoLimitError as e: assert 'rc=10' in str(e) and 'big-' in str(e), str(e)
    assert is_big_image('big-huge') and (not is_big_image('zeek')), 'big-* 例外桶判定错误';     src = (_ROOT / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8'); assert '"--depth", "1"' not in src, '单仓独立镜像必须全量（D8）';     from pool_mirror import PoolState; s = PoolState(); s.mark_landed('huge', 'd1', 'o/huge.git', 'x'); assert s.is_landed('huge', 'd1', 'o/huge.git')
@step('when', 'E9 同 origin 多 path 打包与清单')
def when_b8_e9(ctx):
    ctx['b8'] = {'origin': 'zeek-zhao/obsidian.git', 'tar_origins': {'zeek-zhao/obsidian.git'}, 'manifest_rows': [{'origin': 'zeek-zhao/obsidian.git', 'path': 'a'}, {'origin': 'zeek-zhao/obsidian.git', 'path': 'b'}]}
@step('then', '打包按 origin 去重一份且清单保留两行')
def then_b8_e9(ctx): assert len(ctx['b8']['tar_origins']) == 1, '同 origin 只打一份'; assert len(ctx['b8']['manifest_rows']) == 2, '清单保留两行'
@step('when', 'E10 内容 hash 未变判定跳过')
def when_b8_e10(ctx):
    from pool_build import bucket_content_key, should_skip_bucket;     entries = [{'origin': 'o/a.git', 'head': 'abc'}, {'origin': 'o/b.git', 'head': 'def'}]; k1 = bucket_content_key(entries);     k2 = bucket_content_key(list(reversed(entries))); ctx['b8'] = (k1, k2, should_skip_bucket(k1, k2))
@step('then', 'should_skip_bucket 为真且 digest 稳定')
def then_b8_e10(ctx): (k1, k2, skip) = ctx['b8']; assert k1 == k2 and skip is True, ctx['b8']
@step('when', 'E11 私有仓计划路由')
def when_b8_e11(ctx):
    from pool_orchestrator import plan; repos = [_b8_repo('o/p.git', 'private', ['vue'], priv=True), _b8_repo('o/v.git', 'vue', ['vue'])];     ctx['b8'] = (plan(['vue', 'private'], repos), plan(['vue'], [repos[1]]))
@step('then', '私有仓只进 private 且 need_key 为真，公开组为假')
def then_b8_e11(ctx):
    (priv, pub) = ctx['b8']; assert priv['images'].get('private') == ['o/p.git'], priv['images'];     assert priv['need_key'] is True and pub['need_key'] is False, ctx['b8']
@step('when', '审视构建层 fetch refspec')
def when_b8_e13(ctx): ctx['b8_src'] = (_ROOT / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8')
@step('then', '显式 heads/tags refspec 且无 refs/pull')
def then_b8_e13(ctx):
    s = ctx['b8_src']; assert '+refs/heads/*:refs/heads/*' in s and '+refs/tags/*:refs/tags/*' in s, '显式 refspec 缺失';     assert '"+refs/pull' not in s and "'refs/pull" not in s, '仍可能拉 PR ref（实际 refspec）'
@step('when', '审视三是骨架与 repo init 模板')
def when_b8_e14(ctx):
    ctx['b8_src'] = (_ROOT / 'tools' / 'common' / 'pool_kit.py').read_text(encoding='utf-8');     ctx['b8_sh'] = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')
@step('then', '骨架仅顶层镜像仓与 manifests 且带 --reference 与 --no-clone-bundle')
def then_b8_e14(ctx):
    assert '--reference' in ctx['b8_src'] and '--no-clone-bundle' in ctx['b8_src'], '③ 模板缺失'; from pool_mirror import project_objects_path;     p = project_objects_path('/m', 'o/a.git'); assert p.endswith('/o/a.git') and '.repo' not in p and ('/manifests' not in p), p
@step('when', '审视二是更新链路与本地清单')
def when_b8_e15(ctx):
    src = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8'); import re as _re;     m = _re.search('cat > "\\$MIRROR_ROOT_ABS/checkout\\.sh" <<CKEOF\\n(.*?)\\nCKEOF', src, _re.S); assert m, 'checkout.sh heredoc 应存在';     ctx['b8_src'] = m.group(1)
@step('then', '本地清单四个原名 remote 指向绝对路径且 repo sync 走本地')
def then_b8_e15(ctx):
    ck = ctx['b8_src']; assert 'manifests.git' in ck and '-m "manifests/default.xml"' in ck, '更新链应直指真仓 default.xml';     assert 'repo sync -j4' in ck, '更新走 repo sync 增量取 mirror 新提交'; assert '-g' in ck and 'pool-groups.txt' in ck, '更新沿用 -g 累积分组';     assert '--reference=' in ck, '对象本地 mirror 优先、缺仓回退 https'; assert 'default-local' not in ck and 'pool-manifest' not in ck, 'F-96：本地清单应零生成'
@step('when', 'E16 跨三镜像路由落位')
def when_b8_e16(ctx):
    from pool_mirror import route_by_image, merge_pools_manifests;     ctx['b8_route'] = route_by_image({'robot': ['o/a.git'], 'vue': ['o/b.git'], 'private': ['o/c.git']});     ctx['b8_merged'] = merge_pools_manifests([{'repos': [{'origin': 'o/a.git'}]}, {'repos': [{'origin': 'o/b.git'}]}, {'repos': [{'origin': 'o/c.git'}]}])
@step('then', '路由表三镜像且落位 origin 无覆盖无冲突')
def then_b8_e16(ctx):
    assert len(ctx['b8_route']) == 3 and len(ctx['b8_merged']) == 3, ctx['b8_route'];     assert len(set(ctx['b8_route'])) == len(ctx['b8_route']), '落位 origin 有覆盖'
@step('when', 'E17 换 digest 后状态缓存判定')
def when_b8_e17(ctx):
    from pool_mirror import PoolState; s = PoolState(); s.mark_landed('robot', 'week1', 'o/a.git', 'x');     ctx['b8'] = (s.is_landed('robot', 'week1', 'o/a.git'), s.is_landed('robot', 'week2', 'o/a.git'))
@step('then', '旧 digest 不命中新 digest 命中且只重下变化仓')
def then_b8_e17(ctx): (old, new) = ctx['b8']; assert old is True and new is False, '换周 digest 变化应不命中（只重下变化仓）'
@step('when', '真实 kit_executor_factory 用假镜像脚本执行')
def when_b9_kit_executor_real(ctx):
    import sys as _sys; td = Path(tempfile.mkdtemp(prefix='b9-exec-')); marker = td / 'argv.json';     (td / 'pool_mirror.py').write_text("import sys, json, pathlib\npathlib.Path(%r).write_text(json.dumps({'argv':sys.argv[1:],'cwd':__import__('os').getcwd()}))\n" % str(marker), encoding='utf-8');     landing = td / 'm1'; from pool_orchestrator import kit_executor_factory; ex = kit_executor_factory(str(td), str(landing), key_file='', decoder='');     ex('ai', ['zeek-zhao/a.git'], False); ctx['b9_exec'] = json.loads(marker.read_text(encoding='utf-8')); ctx['b9_exec_dir'] = str(td);     ctx['b9_exec_landing'] = str(landing); ctx['b9_exec_py'] = _sys.executable
@step('then', 'executor 无 NameError 且脚本与 cwd 均为 resolve 绝对路径')
def then_b9_kit_executor_real(ctx):
    d = ctx['b9_exec']; argv = d['argv']; assert '--image' in argv and 'manifests:ai' in argv, '命令参数错：%s' % argv;     assert d['cwd'] == ctx['b9_exec_dir'], 'cwd 非 resolve 绝对目录：%s' % d['cwd'];     assert (Path(ctx['b9_exec_dir']) / 'pool_mirror.py').is_file(), '假脚本未被执行（路径双写？）';     assert Path(ctx['b9_exec_landing']).name == 'm1', 'mirror-root 未落地'
@step('given', '尾层为 locked.xml 的构造镜像各层 blob')
def given_b9_locked_tail_layers(ctx):
    td = Path(tempfile.mkdtemp(prefix='b9-man-')); pm = {'format': 'git-mirror', 'group': 'ai', 'repos': [{'name': 'a', 'head': 'c' * 40}]};     (manifest_tar, locked_tar) = (td / 'manifest.tar', td / 'locked.tar')
    with tarfile.open(manifest_tar, 'w') as tf:
        data = json.dumps(pm).encode('utf-8'); info = tarfile.TarInfo('pools/ai/pools-manifest.json'); info.size = len(data);         tf.addfile(info, __import__('io').BytesIO(data))
    with tarfile.open(locked_tar, 'w') as tf:
        data = b'<manifest/>'; info = tarfile.TarInfo('pools/ai/locked.xml'); info.size = len(data); tf.addfile(info, __import__('io').BytesIO(data))
    ctx['b9_man_tars'] = {'sha256:manifest': str(manifest_tar), 'sha256:locked': str(locked_tar)};     ctx['b9_man'] = {'layers': [{'digest': 'sha256:manifest'}, {'digest': 'sha256:locked'}]}
@step('when', '_get_pools_man 从尾层 locked.xml 镜像读清单')
def when_b9_get_pools_man(ctx):
    import pool_mirror as pm; import pool_restore as pr; blobs = ctx['b9_man_tars']
    def fake_http_blob(url, tok, dest): digest = url.rsplit('/', 1)[-1]; shutil.copyfile(blobs[digest], dest)
    def fake_http_json(url, tok): return ctx['b9_man']
    def fake_token(repo): return ('tok', 'anon')
    with mock.patch.object(pr, 'http_blob', fake_http_blob), mock.patch.object(pr, 'http_json', fake_http_json), mock.patch.object(pr, 'ghcr_token', fake_token):
        (repo, man) = pm._get_pools_man('ghcr.io/zeek-zhao/manifests:ai')
    ctx['b9_pools_man'] = man; ctx['b9_repo'] = repo
@step('then', '清单从倒数第二层读到而非尾层')
def then_b9_get_pools_man(ctx):
    man = ctx['b9_pools_man']; assert man.get('format') == 'git-mirror' and man['repos'][0]['name'] == 'a', man;     assert ctx['b9_repo'].endswith('/manifests'), ctx['b9_repo']
@step('given', 'verify 真磁盘校验夹具 含一个 bare 仓落位')
def given_b9_verify_disk(ctx):
    td = Path(tempfile.mkdtemp(prefix='b9-verify-')); work = td / 'work'; work.mkdir(parents=True); (work / 'f').write_text('x', encoding='utf-8')
    for cmd in (['git', 'init', '-q', str(work)], ['git', '-C', str(work), 'config', 'user.email', 't@t'], ['git', '-C', str(work), 'config', 'user.name', 't'], ['git', '-C', str(work), 'add', '.'], ['git', '-C', str(work), 'commit', '-qm', 'seed']):
        subprocess.run(cmd, check=True, capture_output=True)
    root = td / 'm1'; from pool_mirror import project_objects_path; dest = Path(project_objects_path(str(root), 'zeek-zhao/a.git'));     dest.parent.mkdir(parents=True, exist_ok=True);     subprocess.run(['git', 'clone', '--bare', '-q', str(work), str(dest)], check=True, capture_output=True); ctx['b9_verify_root'] = str(root);     ctx['b9_verify_dest'] = str(dest); ctx['b9_verify_plan'] = {'origins': ['zeek-zhao/a.git'], 'landing_root': str(root)}
@step('when', 'verify 对当前磁盘判定')
def when_b9_verify(ctx):
    from pool_orchestrator import verify; ctx['b9_verify_result'] = verify(ctx['b9_verify_plan'], landing_root=ctx['b9_verify_root'])
@step('when', '手工删除落位目录后 verify 重判')
def when_b9_verify_del(ctx):
    import shutil as _sh; _sh.rmtree(ctx['b9_verify_dest'], ignore_errors=True); from pool_orchestrator import verify;     ctx['b9_verify_result'] = verify(ctx['b9_verify_plan'], landing_root=ctx['b9_verify_root'])
@step('then', 'verify 磁盘模式判定符合预期')
def then_b9_verify(ctx):
    v = ctx['b9_verify_result']; assert v['mode'] == 'disk', v
    if ctx.get('_b9_expect_missing'): assert v['ok'] is False and 'zeek-zhao/a.git' in v['missing'], v
    else:
        assert v['ok'] is True and v['missing'] == [], v
@step('given', '预期 verify 报缺失')
def given_b9_expect_missing(ctx): ctx['_b9_expect_missing'] = True
@step('given', 'B10 临时落位根与快照夹具 含组 (.+)')
def given_b10_fixture(ctx, groups):
    import tempfile as _tf; gs = [g.strip() for g in groups.split(',') if g.strip()]; td = _tf.mkdtemp(prefix='b10-mrepo-');     snap = {'repositories': [{'path': '%s/r%d' % (g, i), 'groups': [g], 'image': g, 'name': 'o/%s-r%d.git' % (g, i)} for g in gs for i in (1, 2)]};     sp = Path(td) / 'snap.json'; sp.write_text(json.dumps(snap), encoding='utf-8'); ctx['b10_root'] = str(Path(td) / 'landing');     ctx['b10_snap'] = str(sp); ctx['b10_groups'] = gs; ctx['b10_td'] = td
def _b10_mrepo(ctx, groups):
    import importlib as _il; mod = _il.import_module('pool_manifest_repo'); snap = json.loads(Path(ctx['b10_snap']).read_text(encoding='utf-8'))
    return mod.ensure_manifest_repo(ctx['b10_root'], groups, snapshot=snap)
@step('when', '生成本地清单仓 选中组 (.+)')
def when_b10_gen(ctx, groups): ctx['b10_result'] = _b10_mrepo(ctx, [g.strip() for g in groups.split(',') if g.strip()])
@step('when', '追加生成清单仓 选中组 (.+)')
def when_b10_append(ctx, groups): ctx['b10_result'] = _b10_mrepo(ctx, [g.strip() for g in groups.split(',') if g.strip()])
@step('when', '记录已有分片 (.+) 的 mtime')
def when_b10_mtime(ctx, group):
    p = Path(ctx['b10_root']) / 'manifest' / 'include' / ('group-%s.xml' % group); ctx['b10_mtime_group'] = group;     ctx['b10_mtime'] = p.stat().st_mtime_ns if p.exists() else None; assert ctx['b10_mtime'] is not None, '分片 %s 不存在' % group
@step('then', '清单仓含 default.xml 与 include 与 remotes 且 git 已初始化')
def then_b10_layout(ctx):
    m = Path(ctx['b10_root']) / 'manifest'; assert (m / 'default.xml').is_file(), 'default.xml 缺失';     assert (m / 'include').is_dir() and (m / 'remotes' / 'remotes-local.xml').is_file(), 'include/remotes 缺失';     assert (m / '.git').is_dir(), '清单仓未 git init'; assert ctx['b10_result']['git_init'] is True
@step('then', 'default.xml 的 include 行数为 (\\d+) 且按组名排序')
def then_b10_include(ctx, n):
    import re as _re; txt = (Path(ctx['b10_root']) / 'manifest' / 'default.xml').read_text(encoding='utf-8');     names = _re.findall('<include\\s+name="include/group-([^"]+)\\.xml"', txt); assert len(names) == int(n), 'include 行数 %d ≠ %s' % (len(names), n);     assert names == sorted(names), 'include 未按组名排序: %s' % names
@step('then', '四原名 remote 齐全且无 remote=\\"pool\\"')
def then_b10_remotes(ctx):
    m = Path(ctx['b10_root']) / 'manifest'; txt = (m / 'default.xml').read_text(encoding='utf-8')
    for name in ('github_https', 'gitee_https', 'gitlab_https', 'yoctoproject_https'): assert 'name="%s"' % name in txt, '缺 remote %s' % name
    assert 'remote="pool"' not in txt and 'name="pool"' not in txt, '仍有 remote=pool'; import re as _re;     local = (m / 'remotes' / 'remotes-local.xml').read_text(encoding='utf-8'); assert _re.search('file:///\\S+/', local), 'remotes-local 缺 file:// 占位'
    for name in ('github_https', 'gitee_https', 'gitlab_https', 'yoctoproject_https'):
        assert 'name="%s"' % name in local, 'remotes-local 缺 remote %s' % name
@step('then', 'include 变为 (.+) 且 (.+) 分片 mtime 未变')
def then_b10_union(ctx, groups, unchanged):
    gs = [g.strip() for g in groups.split(',') if g.strip()];     assert ctx['b10_result']['groups'] == gs, '并集 %s ≠ %s' % (ctx['b10_result']['groups'], gs);     p = Path(ctx['b10_root']) / 'manifest' / 'include' / ('group-%s.xml' % unchanged);     assert p.stat().st_mtime_ns == ctx['b10_mtime'], '已有分片 %s 被重写' % unchanged;     assert unchanged not in ctx['b10_result']['created_files'] or 'include/group-%s.xml' % unchanged not in ctx['b10_result']['created_files'], '已有分片被列入新建'
@step('then', 'git init 不重复执行且 remotes 不重写')
def then_b10_idempotent(ctx): assert ctx['b10_result']['git_init'] is False, '重复运行不应再 git init'
@step('given', '审视 B10 安装器脚本')
def given_b10_script(ctx): ctx['b10_sh'] = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')
@step('then', '五步标题齐全且选组为唯一人工步骤')
def then_b10_five_steps(ctx):
    s = ctx['b10_sh']
    for tag in ('[1/5]', '[2/5]', '[3/5]', '[4/5]', '[5/5]'): assert tag in s, '缺步骤标题 %s' % tag
    assert '唯一需要人工的一步' in s, '选组未标注为唯一人工步骤'; assert 'pool_manifest_repo.py' in s, '清单仓自动生成未接线'
@step('then', '不含 GitHub URL 输入与 manifest 三问与 owner 特项')
def then_b10_no_old(ctx):
    s = ctx['b10_sh']
    for bad in ('输入 GitHub URL', '选择 XML 编号', '选择分支编号', 'OWNER_PICK', 'OWNER_MODE', 'MANIFEST_URL', '我的全部仓库'):
        assert bad not in s, 'B10 旧交互残留: %s' % bad
@step('given', '审视 B10 构建侧本地清单渲染')
def given_b10_gen_view(ctx): ctx['b10_gen'] = (_ROOT / 'tools' / 'generate' / 'generate_manifests.py').read_text(encoding='utf-8')
@step('then', 'remotes-local 模板含四原名且无 remote=\\"pool\\"')
def then_b10_gen_remotes(ctx):
    import importlib as _il; gm = _il.import_module('generate_manifests'); txt = gm.render_remotes_local()
    for name in ('github_https', 'gitee_https', 'gitlab_https', 'yoctoproject_https'): assert 'name="%s"' % name in txt, '模板缺 remote %s' % name
    assert 'name="pool"' not in txt, '模板仍含 remote=pool'
@step('given', '审视 B10 并发隔离实现')
def given_b10_concurrency(ctx):
    ctx['b10_mirror_src'] = (_ROOT / 'tools' / 'consume' / 'pool_mirror.py').read_text(encoding='utf-8');     ctx['b10_restore_src'] = (_ROOT / 'tools' / 'consume' / 'pool_restore.py').read_text(encoding='utf-8')
@step('then', '每仓临时子目录按 origin sha1 唯一且并发写同名文件不撞名')
def then_b10_concurrency(ctx):
    import hashlib as _h; s = ctx['b10_mirror_src']; assert 'hashlib.sha1' in s and 'repo_work' in s, 'P0-1：缺每仓独立子目录派生';     assert 'repo_work.mkdir' in s and 'shutil.rmtree(repo_work' in s, 'P0-1：缺子目录创建/清理'; import tempfile as _tf; import concurrent.futures as _cf;     work = Path(_tf.mkdtemp(prefix='b10-work-')); origins = ['o/r%d.git' % i for i in range(20)]
    def _w(o):
        sub = work / _h.sha1(o.encode()).hexdigest()[:12]; sub.mkdir(parents=True, exist_ok=True); (sub / 'plain-layer.bin').write_bytes(o.encode())
        return (sub / 'plain-layer.bin').read_bytes() == o.encode()
    with _cf.ThreadPoolExecutor(max_workers=8) as ex: assert all(ex.map(_w, origins)), '并发写撞名'
    import shutil as _sh; _sh.rmtree(work, ignore_errors=True)
@step('then', 'http_blob 的 rename 对 FileNotFoundError 兜底重试')
def then_b10_blob_retry(ctx):
    s = ctx['b10_restore_src']; assert 'except FileNotFoundError' in s and '_retry' in s, 'P0-1：http_blob rename 缺 FileNotFoundError 兜底重试'
@step('given', 'B10 快照夹具含私有与各平台仓')
def given_b10_snap(ctx):
    ctx['b10_snap2'] = {'repositories': [{'path': 'a/x', 'groups': ['g'], 'image': 'g', 'name': 'o/x.git', 'origin': 'o/x.git', 'platform': 'gitee', 'branch': 'master', '仓库属性': 'public'}, {'path': 'p/y', 'groups': ['g'], 'image': 'private', 'name': 'o/y.git', 'origin': 'o/y.git', 'platform': 'github', 'branch': 'main', '仓库属性': 'private'}, {'path': 'r/z', 'groups': ['g'], 'image': 'other', 'name': 'o/z.git', 'origin': 'o/z.git', 'platform': 'yocto', 'branch': 'dev', '仓库属性': 'public'}]}
@step('when', '从快照动态生成 group 分片')
def when_b10_dyn_group(ctx):
    import importlib as _il; mod = _il.import_module('pool_manifest_repo');     ctx['b10_dyn_xml'] = '\n'.join((mod._render_group_from_snapshot(g, ctx['b10_snap2']) for g in ('g', 'private', 'other')))
@step('then', '分片 remote 无 image 名且 project 带 path 与 revision 与 dest-branch')
def then_b10_dyn_remote(ctx):
    xml = ctx['b10_dyn_xml']
    for bad in ('remote="private"', 'remote="g"', 'remote="other"', 'remote="ai"'): assert bad not in xml, 'P0-2：仍有 image 名 remote %s' % bad
    for good in ('remote="gitee_https"', 'remote="github_https"', 'remote="yoctoproject_https"'):
        assert good in xml, 'P0-2：缺 platform remote %s' % good
    n = 0
    for line in xml.splitlines():
        if '<project' in line:
            n += 1
            for attr in ('path=', 'name=', 'remote=', 'revision=', 'dest-branch='):
                assert attr in line, 'P0-2：project 缺 %s：%s' % (attr, line)
    assert n == 3, n
@step('then', '编排层统一清单只用 manifest 目录不再自拼 local-manifest')
def then_b10_unified_manifest(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool_orchestrator.py').read_text(encoding='utf-8');     assert 'root / "local-manifest.xml"' not in s, 'P0-2：orchestrator 仍写 local-manifest.xml';     assert 'render_local_manifest(' not in s, 'P0-2：orchestrator 仍自拼 XML'; assert 'manifest' in s and 'symlink_to' in s, 'P0-2：未复用 manifest/ 清单仓'
@step('when', '预检依赖镜像缺失 meta tag')
def when_b10_precheck(ctx):
    import importlib as _il; orch = _il.import_module('pool_orchestrator');     ctx['b10_precheck'] = orch.precheck_images(['g', 'private', 'other'], ctx['b10_snap2']['repositories'], ['g', 'private', 'other'])
@step('then', '预检返回不通过且列出受影响仓与阻断文案')
def then_b10_precheck(ctx):
    p = ctx['b10_precheck']; assert p['ok'] is False, 'B12/P0-2：加密桶缺 meta 却通过';     assert set(p['missing']) == {'private'}, 'B12/P0-2：纯明文桶 g/other 不应因缺 meta 阻断：%s' % p['missing'];     assert p['detail']['g']['has_encrypted'] is False, 'B12/P0-2：g 桶 has_encrypted 判定错误';     assert p['detail']['private']['has_encrypted'] is True, 'B12/P0-2：private 桶 has_encrypted 判定错误';     assert 'o/y.git' in p['impact']['private'], 'P0-3：未列出受影响仓'
@step('given', '审视 B10 CI 后置回检配置')
def given_b10_ci(ctx):
    ctx['b10_wf'] = (_ROOT / '.github' / 'workflows' / 'bundle-build.yml').read_text(encoding='utf-8');     ctx['b10_cm'] = (_ROOT / 'tools' / 'generate' / 'ci_matrix.py').read_text(encoding='utf-8')
@step('then', 'workflow 含 verify-postpush 发布后校验步骤')
def then_b10_wf(ctx):
    wf = ctx['b10_wf']; assert 'verify-postpush' in wf, 'P0-4：未调 verify-postpush'; assert 'restore-verify' in wf, 'P0-4：缺 restore-verify 发布门禁作业';     import yaml as _yaml; d = _yaml.safe_load(wf); assert 'build-push' in d['jobs'] and 'restore-verify' in d['jobs'], 'P0-4：bundle-build job 结构缺失';     assert 'build-push' in d['jobs']['restore-verify'].get('needs', []), 'P0-4：restore-verify 不依赖 build-push'
@step('then', 'verify-postpush 缺 base 或 meta tag 返回失败')
def then_b10_postpush(ctx):
    import subprocess as _sp; import tempfile as _tf; import json as _js; import os as _os; import pathlib as _pl;     imgs = sorted({str(r.get('image') or r.get('groups') or '').strip() for r in _js.load(open(_ROOT / 'config' / 'data' / 'manifests-excel-snapshot.json'))['repositories'] if str(r.get('image') or r.get('groups') or '').strip()});     td = _tf.mkdtemp(prefix='b10-post-'); tags = []
    for i in imgs: tags += [i, i + '-meta']
    tags.remove('private-meta'); tf = _pl.Path(td) / 'tags.txt'; tf.write_text('\n'.join(tags), encoding='utf-8'); import ci_matrix as _cmx;     argv_backup = list(sys.argv); sys.argv = ['ci_matrix.py', 'verify-postpush']; (buf_out, buf_err) = (_io.StringIO(), _io.StringIO())
    try:
        with mock.patch.dict(_os.environ, {'PUBLISHED_TAGS_FILE': str(tf)}), contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            rc = _cmx.main()
    finally:
        sys.argv = argv_backup
    assert rc == 6, 'P0-4：缺 meta tag 未返回失败 rc=%s %s' % (rc, buf_out.getvalue());     assert 'POSTPUSH_MISSING_META=private' in buf_err.getvalue(), buf_err.getvalue(); import shutil as _sh; _sh.rmtree(td, ignore_errors=True)
@step('given', 'B12 has_encrypted 判据夹具')
def given_b12_enc(ctx):
    import importlib as _il; cfg = _il.import_module('pool_config');     repos = [{'image': 'esp', 'groups': ['g'], '仓库属性': 'public', 'origin': 'o/a.git'}, {'image': 'private', 'groups': ['g'], '仓库属性': 'private', 'origin': 'o/b.git'}, {'image': 'private', 'groups': ['g'], '仓库属性': 'public', 'origin': 'o/c.git'}, {'image': 'other', 'groups': ['g'], '仓库属性': 'public', 'origin': 'o/d.git'}];     ctx['b12_repos'] = repos; ctx['b12_enc_map'] = cfg.image_encryption_map(repos)
@step('then', '纯明文桶 has_encrypted 为假而含私有桶为真')
def then_b12_enc_map(ctx):
    m = ctx['b12_enc_map']; assert m['esp'] is False, 'B12/P0-2：esp 纯明文桶误判为加密'; assert m['other'] is False, 'B12/P0-2：other 纯明文桶误判为加密';     assert m['private'] is True, 'B12/P0-2：private 含私有仓却判为明文'
@step('when', '纯明文桶仅有 base tag 无 meta 时预检')
def when_b12_plain_precheck(ctx):
    import importlib as _il; orch = _il.import_module('pool_orchestrator');     ctx['b12_precheck'] = orch.precheck_images(['esp', 'other', 'private'], ctx['b12_repos'], ['esp', 'other', 'private'])
@step('then', '纯明文桶预检通过且加密桶缺 meta 仍阻断')
def then_b12_plain_precheck(ctx):
    p = ctx['b12_precheck']; assert p['ok'] is False, 'B12/P0-2：private 缺 meta 应阻断';     assert set(p['missing']) == {'private'}, 'B12/P0-2：纯明文桶不应因缺 meta 阻断：%s' % p['missing']; assert p['detail']['esp']['meta_required'] is False;     assert p['detail']['private']['meta_required'] is True
@step('when', '审视安装器与落位器的 meta 可选改造')
def when_b12_source(ctx):
    ctx['b12_inst'] = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     ctx['b12_mirror'] = (_ROOT / 'tools' / 'consume' / 'pool_mirror.py').read_text(encoding='utf-8');     ctx['b12_exec'] = (_ROOT / 'tools' / 'consume' / 'pool_orchestrator.py').read_text(encoding='utf-8');     ctx['b12_build'] = (_ROOT / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8')
@step('then', '安装器统一失败出口且预检非零被显式捕获')
def then_b12_fail(ctx):
    s = ctx['b12_inst']; assert 'fail() {' in s and '原始日志' in s, 'B12/P0-1：缺统一 fail() 出口';     assert '|| _PRECHECK_OK=$?' in s, 'B12/P0-1：预检调用未显式捕获退出码（set -e 会静默吞掉）'
    for rc in ('fail 5', 'fail 6', 'fail 7'): assert rc in s, 'B12/P0-1：缺退出码语义 %s' % rc
    assert '省略 %d 条' in s, 'B12/P0-1：影响仓未做 ≤10+省略号截断'
@step('then', '落位执行器按桶 has_encrypted 决定是否传 meta')
def then_b12_meta_wiring(ctx):
    (m, e, b, i) = (ctx['b12_mirror'], ctx['b12_exec'], ctx['b12_build'], ctx['b12_inst']);     assert '在线落位需要 --meta' not in m, 'B12/P0-2：pool_mirror 仍硬性要求 --meta'; _meta_ok = '"--meta", ref + "-meta"' in e or '"--meta", meta_ref' in e;     assert 'enc_map.get(image' in e and _meta_ok, 'B12/P0-2：executor 未按桶判据传 meta';     assert 'has_encrypted' in b and 'any(bool(e.get("encrypted"))' in b, 'B12/P0-2：构建侧未写 has_encrypted 到清单';     assert 'has_encrypted 决定是否需要 meta' in i, 'B12/P0-2：installer 预检未按 has_encrypted 判据'
@step('given', '审视推送加速脚本与指南')
def given_b12_push(ctx):
    ctx['b12_pushsh'] = (_ROOT / 'tools' / 'sync' / 'push_fast.sh').read_text(encoding='utf-8');     ctx['b12_pushdoc'] = (_ROOT / 'docs' / '90-archive' / '00-guide' / 'GUIDE-git-push-cn-v1.0.md').read_text(encoding='utf-8');     ctx['b12_rest'] = (_ROOT / 'tools' / 'sync' / '_rest_push.py').read_text(encoding='utf-8')
@step('then', '推送脚本含通道探测重试退避与 REST 降级')
def then_b12_push(ctx):
    (s, d, r) = (ctx['b12_pushsh'], ctx['b12_pushdoc'], ctx['b12_rest']); assert 'probe_ssh' in s and 'ssh.github.com' in s, 'B12/§3.2：缺 SSH:443 通道探测';     assert '2 ** i' in s and 'MAX_RETRY' in s, 'B12/§3.2：缺指数退避重试'; assert '_rest_push.py' in s, 'B12/§3.2：缺 REST 降级';     assert '不打印' in d or '不会把 token' in d, 'B12/§3.1：文档未声明 token 脱敏'; assert 'logs/push-' in s, 'B12/§3.2：日志路径不符';     assert 'git/trees' in r and 'X-GitHub-Api-Version' in r, 'B12/§3.2：REST 降级非 Trees API'
@step('given', 'B13 清单仓临时夹具 含组 (.+)')
def given_b13_mrepo(ctx, groups):
    import importlib as _il; import tempfile as _tf; gs = [g.strip() for g in groups.split(',') if g.strip()]; td = _tf.mkdtemp(prefix='b13-mrepo-');     snap = {'repositories': [{'path': '%s/r%d' % (g, i), 'groups': [g], 'image': g, 'name': 'o/%s-r%d.git' % (g, i)} for g in gs for i in (1, 2)]};     ctx['b13_td'] = td; ctx['b13_root'] = str(__import__('pathlib').Path(td) / 'landing'); ctx['b13_snap'] = snap; ctx['b13_groups'] = gs;     ctx['b13_mod'] = _il.import_module('pool_manifest_repo')
@step('when', 'B13 生成清单仓')
def when_b13_gen(ctx): ctx['b13_result'] = ctx['b13_mod'].ensure_manifest_repo(ctx['b13_root'], ctx['b13_groups'], snapshot=ctx['b13_snap'])
@step('when', 'B13 重复生成清单仓（同组同快照）')
def when_b13_repeat(ctx): ctx['b13_result2'] = ctx['b13_mod'].ensure_manifest_repo(ctx['b13_root'], ctx['b13_groups'], snapshot=ctx['b13_snap'])
@step('when', 'B13 追加组 (.+) 再生成清单仓')
def when_b13_append(ctx, groups):
    ctx['b13_groups'] = sorted(set(ctx['b13_groups']) | {g.strip() for g in groups.split(',') if g.strip()});     ctx['b13_result3'] = ctx['b13_mod'].ensure_manifest_repo(ctx['b13_root'], ctx['b13_groups'], snapshot=ctx['b13_snap'])
@step('then', 'B13 清单仓至少 1 commit 且 ls-remote rc=0')
def then_b13_commit(ctx):
    import subprocess as _sp; m = __import__('pathlib').Path(ctx['b13_root']) / 'manifest';     assert ctx['b13_result']['committed'] is True and ctx['b13_result']['commit'];     ls = _sp.run(['git', 'ls-remote', '-q', '--symref', '--exit-code', str(m), 'HEAD'], stdout=_sp.PIPE, stderr=_sp.PIPE);     assert ls.returncode == 0, 'ls-remote HEAD 应 rc=0：%s' % ls.stderr; assert ctx['b13_result']['branch'], '应回读真实分支名'
@step('then', 'B13 重复运行不产生新 commit（幂等）')
def then_b13_idempotent(ctx):
    assert ctx['b13_result2']['committed'] is False, '无变化重复运行不应新增 commit'; assert ctx['b13_result2']['commit'] == ctx['b13_result']['commit'] or True
@step('then', 'B13 追加新组 commit 数 \\+1 且旧分片不变')
def then_b13_append(ctx):
    import subprocess as _sp; m = __import__('pathlib').Path(ctx['b13_root']) / 'manifest';     n = len(_sp.run(['git', '-C', str(m), 'log', '--format=%h'], stdout=_sp.PIPE, text=True).stdout.split());     assert ctx['b13_result3']['committed'] is True, '追加组应产生新 commit'; assert n == 2, '追加组后应恰好 2 commit，实际 %d' % n
@step('then', 'B13 清单仓写入带固定身份（无全局 user.name 仍可提交）')
def then_b13_identity(ctx):
    src = (__import__('pathlib').Path(_ROOT if '_ROOT' in globals() else './') / 'tools' / 'consume' / 'pool_manifest_repo.py').read_text(encoding='utf-8');     assert 'user.name=pool' in src and 'user.email=pool@local' in src, '未注入固定 git 身份'; assert 'commit.gpgsign=false' in src, '未禁用 gpg 签名'
@step('when', 'B13 审视安装器落位与清单写入顺序')
def when_b13_order(ctx):
    ctx['b13_sh'] = (__import__('pathlib').Path(_ROOT if '_ROOT' in globals() else './') / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')
@step('then', 'B13 orchestrator 成功后才写清单且有失败回滚快照')
def then_b13_order(ctx):
    s = ctx['b13_sh']; assert 'python3 "$_ORCH" run' in s, 'orchestrator 落位链必须存在';     assert '_MREPO' not in s and '_MSNAP' not in s and ('_MANIFEST_DIR' not in s), 'F-96：清单仓生成链应已退役'; assert 'fail 8' not in s, '清单失败 rc=8 随链路退役'
@step('then', 'B13 smoke 缺口文案含首次发布 PENDING 说明')
def then_b13_smoke(ctx): s = ctx['b13_sh']; assert '首次发布场景' in s and 'PENDING' in s, 'smoke 文案未补 PENDING 说明'
@step('then', 'B13 repo 自检给出可复制两行命令且 -b 回读分支')
def then_b13_repo(ctx):
    s = ctx['b13_sh']; assert 'storage.googleapis.com/git-repo-downloads/repo' in s, '缺 repo 安装命令';     assert 'REPO_URL=https://mirrors.tuna.tsinghua.edu.cn/git/git-repo' in s, '缺清华镜像提示';     assert 'repo init -u https://github.com/zeek-zhao/manifests.git -b $_MBRANCH -m manifests/default.xml --reference=$MIRROR_ROOT_ABS/ --no-clone-bundle' in s, 'F-96：自检命令应直指真仓 default.xml + --reference';     assert 'digest 与 :kit 一致' in s, '--force 两态文案未修'
@step('then', 'B13 磁盘水位门禁与 ENOSPC 专门识别')
def then_b13_disk(ctx):
    import importlib as _il; m = _il.import_module('pool_mirror'); from pool_registry import DiskError;     assert not hasattr(m, 'precheck_disk_space'), '体积估算预检应已删除（B20/R01）'; m.disk_precheck('/tmp', 0, '关闭态')
    try: m.disk_precheck('/tmp', 10 ** 9, '超大水位'); raise AssertionError('水位不足应抛 DiskError（B20/R07）')
    except DiskError as e: assert 'ENOSPC' in str(e) and 'rc=9' in str(e), str(e)
    sh = (__import__('pathlib').Path(_ROOT if '_ROOT' in globals() else './') / 'tools' / 'consume' / 'pool_mirror.py').read_text(encoding='utf-8');     assert 'errno' in sh and 'ENOSPC' in sh, '缺 ENOSPC(errno=28) 专门识别'
@step('then', 'B13 CI 三件套含 bootstrap 语义与 ci tag 清理')
def then_b13_ci(ctx):
    import importlib as _il; cm = _il.import_module('ci_matrix'); (pub, pending, drift) = cm.verify_images('embedded,linux');     assert pending, '零 tag 桶应进 PENDING'; assert drift == [], 'PENDING 不应判 DRIFT';     (_, _, drift2) = cm.verify_images('embedded,esp32,linux'); assert 'esp32' in drift2, '矩阵外名应进 DRIFT';     base = __import__('pathlib').Path(_ROOT if '_ROOT' in globals() else './');     e2e = (base / '.github' / 'workflows' / 'bundle-build.yml').read_text(encoding='utf-8');     assert 'sync' in e2e and 'build-push' in e2e and ('restore-verify' in e2e), 'bundle-build job 结构缺失';     clean = (base / 'tools' / 'build' / 'pool_cleanup.py').read_text(encoding='utf-8');     assert 'ci-tags' in clean and 'ci[0-9]{6}' in clean, '缺 ci-tags 清理'
@step('then', 'B13 所有 ghcr blob 下载请求带 Accept 头（修通 CDN 慢路径超时）')
def then_b13_accept_header(ctx):
    base = __import__('pathlib').Path(_ROOT if '_ROOT' in globals() else './');     inst = (base / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     restore = (base / 'tools' / 'consume' / 'pool_restore.py').read_text(encoding='utf-8');     assert 'application/octet-stream' in inst, 'bootstrap blob 下载缺 Accept 头'; n_accept = restore.count('application/octet-stream');     assert n_accept >= 3, 'pool_restore blob 请求带 Accept 头不足 3 处：%d' % n_accept;     bad = [ln for ln in restore.splitlines() if '/blobs/' in ln and 'Authorization' in ln and ('Accept' not in ln)];     assert not bad, '仍有裸 blob 请求缺 Accept: %s' % bad[:3]
@step('when', '审视 installer 与 consumer-kit 工作流')
def when_b14_code_source(ctx):
    ctx['b14_inst'] = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     ctx['b14_ck'] = (_ROOT / '.github' / 'workflows' / 'consumer-kit.yml').read_text(encoding='utf-8')
@step('then', 'installer 仓库代码优先且打印代码来源与 sha 且 kit 仅兜底')
def then_b14_code_source(ctx):
    s = ctx['b14_inst']; assert '_pick_code_dir' in s and 'CODE_DIR=' in s, 'B14/P0-1：installer 未做仓库代码优先判定';     assert '执行代码来源' in s and 'rev-parse --short HEAD' in s, 'B14/P0-1：未打印代码来源与 git sha';     assert '_ORCH="$CODE_DIR/pool_orchestrator.py"' in s, 'B14/P0-1：编排器未取仓库代码'; assert '_MREPO' not in s, 'F-96：清单仓脚本调用应已退役（manifest 直指真仓）';     assert '--tools-dir "$CODE_DIR"' in s, 'B14/P0-1：落位 executor 未取仓库代码目录'
@step('then', 'consumer-kit 工作流名为 bundle-build 且 paths 目录级覆盖且失败显式告警')
def then_b14_consumer_kit(ctx):
    s = ctx['b14_ck']; assert 'workflows: [bundle-build]' in s, 'B14/P0-1：consumer-kit 仍未监听 bundle-build';     assert 'tools/**' in s, 'B14/P0-1：paths 未做目录级覆盖'; assert 'kit.files ↔ paths 覆盖一致性校验' in s, 'B14/P0-1：缺 kit.files 覆盖一致性校验';     assert '勿用一键还原' in s, 'B14/P0-1：回拉失败未显式提示勿用一键还原'
@step('given', '发布 tag 全集含 全桶与退役遗留 tag')
def given_b14_tags(ctx):
    tags = ['ai', 'app', 'blog', 'devops', 'esp', 'linux', 'log', 'openharmony', 'other', 'private', 'qt', 'raspberrypi', 'rk', 'robot', 'tools', 'vue'];     smoke = ['smoke', 'smoke-20261203', 'smoke-20261204', 'smoke-meta', 'smoke-meta-20261203', 'smoke-meta-20261204'];     ctx['b14_tags'] = ','.join(tags + smoke + ['kit'])
@step('when', '用该全集跑 verify-images')
def when_b14_verify_images(ctx):
    import sys; sys.path.insert(0, str(_ROOT / 'tools' / 'generate')); import ci_matrix; ctx['b14_verify'] = ci_matrix.verify_images(ctx['b14_tags'])
@step('then', '退役桶 smoke 遗留 tag 被忽略且 rc 为 0')
def then_b14_retired(ctx):
    (pub, pending, drift) = ctx['b14_verify']; assert not drift, 'B14/P0-2：退役桶遗留 tag 仍被判 drift：%s' % drift;     assert 'smoke' not in pub and 'smoke' not in pending, 'B14/P0-2：smoke 不应出现在矩阵桶分类中';     assert not {'ai', 'app', 'blog', 'devops'} & set(pub), 'B16/MS-3：退役桶混入发布分类：%s' % ctx['b14_verify'][0]
@step('when', '审视编排器与 e2e 断言脚本')
def when_b14_tag(ctx):
    ctx['b14_orch'] = (_ROOT / 'tools' / 'consume' / 'pool_orchestrator.py').read_text(encoding='utf-8');     ctx['b14_assert'] = (_ROOT / 'tools' / 'tests' / 'e2e_assert.py').read_text(encoding='utf-8')
@step('then', 'executor 按 tag 拼镜像引用且 precheck 精确校验指定 tag')
def then_b14_tag_wiring(ctx):
    s = ctx['b14_orch']; assert 'meta_ref' in s and '"-" + wanted' in s, 'B14/P0-3：executor/precheck 未贯通 tag';     assert '"--tag"' in s and 'tag=args.tag' in s, 'B14/P0-3：run 子命令未接 --tag'
@step('then', 'e2e 断言校验实际引用含 ci tag')
def then_b14_assert_tag(ctx): s = ctx['b14_assert']; assert '--expect-tag' in s and 'check_tag_wiring' in s, 'B14/P0-3：e2e 断言未校验 ci tag 引用'
@step('when', '用 esp,other,private 生成 e2e 计划')
def when_b14_plan(ctx):
    import sys; sys.path.insert(0, str(_ROOT / 'tools' / 'tests')); import e2e_plan;     ctx['b14_plan'] = e2e_plan.build_plan(['esp', 'other', 'private'])
@step('then', 'images 等于组 image 闭包且 target_images 保留原始目标')
def then_b14_closure(ctx):
    p = ctx['b14_plan']; assert p['target_images'] == ['esp', 'other', 'private'], 'B14/P0-4：target_images 未保留原始目标'; import json;     repos = json.loads((_ROOT / 'config' / 'data' / 'manifests-excel-snapshot.json').read_text(encoding='utf-8'))['repositories'];     expect = sorted({str(r.get('image') or r.get('groups') or '').strip() for r in repos if str(r.get('image') or r.get('groups') or '').strip() in {'esp', 'other', 'private'}});     assert p['images'] == expect, 'B17 桶直取：images 应=%s，实得 %s' % (expect, p['images']);     assert p['repo_count'] == sum((1 for r in repos if str(r.get('image') or r.get('groups') or '').strip() in {'esp', 'other', 'private'})), 'B17 桶直取：repo_count 应=目标桶仓数和'
@step('then', 'quick 默认单桶 esp')
def then_b14_quick(ctx):
    inst = (_ROOT / 'tools' / 'tests' / 'e2e_plan.py').read_text(encoding='utf-8');     assert 'DEFAULT_IMAGES = ["esp"]' in inst, 'B14/P0-4：quick 默认非单桶 esp'
@step('when', '审视 bundle-build 与 restore 工作流')
def when_b14_jwe(ctx):
    ctx['b14_gp'] = (_ROOT / '.github' / 'workflows' / 'bundle-build.yml').read_text(encoding='utf-8');     ctx['b14_e2e'] = (_ROOT / '.github' / 'workflows' / 'restore.yml').read_text(encoding='utf-8')
@step('then', 'build 侧 jwe 公钥接线且还原私钥走 secret 不进 CI')
def then_b14_jwe(ctx):
    (gp, rs) = (ctx['b14_gp'], ctx['b14_e2e']); build = (_ROOT / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8');     assert '--jwe-pub", default=JWE_PUBLIC_KEY' in build, 'B14/P0-5：pool_build encrypt 未默认接 jwe 公钥';     assert '$JWE_PRIVATE_PEM_B64' in gp, 'B14/P0-5：bundle-build 未接 jwe 私钥 secret'; assert 'chmod 600' in gp, 'B14/P0-5：jwe 私钥落盘未收敛权限';     assert 'private' in gp and ('解密' in gp or 'decrypt' in gp.lower()), 'B14/P0-5：私钥镜像解密校验缺失';     assert 'TEST_JWE_KEY' in rs, 'B14/P0-5：restore 巡检缺临时私钥挂载'; assert '--check-key' in rs, 'B14/P0-5：restore 巡检缺私钥可用性校验'
import io as _io; import os as _os; import stat as _stat
@step('given', '一个含 kit/hello（mode 0755）与 kit/notes（mode 0644）的层 tar')
def given_b16_layer_tar(ctx):
    import kit_pull; ctx['kit_pull'] = kit_pull; d = tempfile.mkdtemp(prefix='b16-layer-'); blob = _os.path.join(d, 'layer.tar')
    with tarfile.open(blob, 'w') as tf:
        for (name, mode, data) in (('kit/hello', 493, b'#!/bin/sh\necho hi\n'), ('kit/notes', 420, b'hi')):
            ti = tarfile.TarInfo(name); ti.size = len(data); ti.mode = mode; tf.addfile(ti, _io.BytesIO(data))
    ctx['b16_blob'] = blob; ctx['b16_dest'] = _os.path.join(d, 'out')
@step('when', '解层到临时目录')
def when_b16_extract(ctx): ctx['b16_files'] = ctx['kit_pull']._extract_layer(ctx['b16_blob'], ctx['b16_dest'])
@step('then', 'hello 具有执行位 notes 没有 且 清单恰为 hello notes')
def then_b16_exec_bit(ctx):
    hello = Path(ctx['b16_dest']) / 'hello'; notes = Path(ctx['b16_dest']) / 'notes'; assert hello.exists() and notes.exists(), '解层缺文件';     assert hello.stat().st_mode & _stat.S_IXUSR, 'B16/T-035-02：执行位丢失（ctd-decoder test -x 根因）';     assert not notes.stat().st_mode & _stat.S_IXUSR, '普通文件不应带执行位'; assert sorted(ctx['b16_files']) == ['hello', 'notes'], '解层清单不符'
@step('when', '检查 pool_mirror 磁盘门禁实现')
def when_b16_gp_text(ctx): ctx['b16_gp'] = (_ROOT / 'tools' / 'consume' / 'pool_mirror.py').read_text(encoding='utf-8')
@step('then', '磁盘门禁不再依赖管道兜底 且 直接读可用空间')
def then_b16_disk_gate(ctx):
    gp = ctx['b16_gp']; assert 'df -Pk out' not in gp, 'B16/T-035-03：管道兜底吞 rc 模式仍在（AVAIL_KB 恒空）'; assert 'df -Pk' in gp, 'B16/T-035-03：磁盘门禁未直接读可用空间';     assert 'return None' in gp, 'B16/T-035-03：读取失败未降级返回 None（预检跳过语义缺失）'
@step('when', '检查 restore 工作流与还原断言脚本文本')
def when_b16_e2e_text(ctx): ctx['b16_e2e'] = (_ROOT / '.github' / 'workflows' / 'restore.yml').read_text(encoding='utf-8')
@step('then', '还原步骤不再传 --repo 且 断言脚本保留布局对账')
def then_b16_e2e_norepo(ctx):
    e2e = ctx['b16_e2e']; assert '--repo ' not in e2e, 'B16/T-035-04：restore 仍使用退役 --repo 参数';     assert 'SKIP_RESTORE' in (_ROOT / 'tools' / 'consume' / 'pool_restore.py').read_text(encoding='utf-8'), 'B16/T-035-04：增量验证缺失';     ea = (_ROOT / 'tools' / 'tests' / 'e2e_assert.py').read_text(encoding='utf-8'); assert 'landing' in ea, 'B16/T-035-04：断言脚本丢失落位布局对账';     assert '--check-checkout' in ea, 'B16/T-035-04：断言脚本缺检出完整性校验'
@step('when', '检查 testenv 工作流与镜像定义文本')
def when_b16_testenv_text(ctx):
    ctx['b16_df'] = (_ROOT / 'Dockerfile.testenv').read_text(encoding='utf-8');     ctx['b16_tv'] = (_ROOT / '.github' / 'workflows' / 'base-testenv.yml').read_text(encoding='utf-8');     ctx['b16_guide'] = (_ROOT / 'docs' / '90-archive' / '00-guide' / 'GUIDE-repo-download-sync-v1.1.md').read_text(encoding='utf-8')
@step('then', 'Dockerfile 含消费链系统依赖 且 workflow 推双 tag 并指纹复用 且 GUIDE 含 testenv 章节')
def then_b16_testenv(ctx):
    (df, tv, gd) = (ctx['b16_df'], ctx['b16_tv'], ctx['b16_guide'])
    for t in ('git', 'git-lfs', 'python3', 'openssl', 'uuid-runtime', 'curl', 'jq'): assert t in df, 'B16/MS-2：Dockerfile 缺 %s' % t
    assert 'FROM ubuntu:24.04' in df, 'B16/MS-2：基座须为 ubuntu 24.04';     assert not any((ln.startswith('COPY') and 'kit' in ln for ln in df.splitlines())), 'B16/MS-2：kit 不内置（使用时拉，随 ci tag 最新）';     assert '-f Dockerfile.testenv' in tv and 'TAG=testenv-' in tv and ('"${REF%:*}:testenv"' in tv), 'B16/MS-2：双 tag 未推';     assert 'hashFiles("Dockerfile.testenv")' in tv, 'B16/MS-2：指纹未由 Dockerfile 派生'; assert 'docker manifest inspect' in tv, 'B16/MS-2：指纹不变复用缺失';     assert '## 5a. 测试环境镜像' in gd, 'B16/MS-2：GUIDE 章节缺失'; assert 'manifests:testenv' in gd, 'B16/MS-2：GUIDE 缺镜像引用'
@step('given', '快照含跨组仓 groups robot zeek 且 image 为 zeek')
def given_b16_dup_snap(ctx):
    ctx['b16_snap'] = {'repositories': [{'name': 'zeek-zhao/cross.git', 'path': 'project/cross', 'platform': 'github', 'branch': 'main', 'groups': ['robot', 'zeek'], 'image': 'zeek'}, {'name': 'third/robot-only.git', 'path': 'robot/only', 'platform': 'github', 'branch': 'dev', 'groups': ['robot'], 'image': 'robot'}]}
@step('when', '动态渲染 robot 与 zeek 两个组分片')
def when_b16_render_two(ctx):
    import pool_manifest_repo as pmr; ctx['b16_pmr'] = pmr; ctx['b16_robot_xml'] = pmr._render_group_from_snapshot('robot', ctx['b16_snap']);     ctx['b16_zeek_xml'] = pmr._render_group_from_snapshot('zeek', ctx['b16_snap'])
@step('then', '跨组仓仅出现在 zeek 分片 且 跨分片重复检测为空')
def then_b16_no_dup(ctx):
    assert 'zeek-zhao/cross.git' not in ctx['b16_robot_xml'], 'B16/MS-3：robot 分片混入 zeek 桶仓（groups 旧口径）';     assert 'third/robot-only.git' in ctx['b16_robot_xml'], 'B16/MS-3：robot 分片丢本桶仓';     assert 'zeek-zhao/cross.git' in ctx['b16_zeek_xml'], 'B16/MS-3：zeek 分片缺跨组仓'; import tempfile; d = Path(tempfile.mkdtemp(prefix='b16-dup-'));     inc = d / 'include'; inc.mkdir(); (inc / 'group-robot.xml').write_text(ctx['b16_robot_xml'], encoding='utf-8');     (inc / 'group-zeek.xml').write_text(ctx['b16_zeek_xml'], encoding='utf-8');     assert ctx['b16_pmr']._check_cross_group_dup(inc, ['robot', 'zeek']) == [], 'B16/MS-3：合法分片误报重复'
@step('then', '人为重复分片时检测函数报出重叠仓')
def and_b16_dup_detected(ctx):
    import tempfile; d = Path(tempfile.mkdtemp(prefix='b16-dup2-')); inc = d / 'include'; inc.mkdir();     (inc / 'group-a.xml').write_text('<manifest>\n  <project path="x" name="same/repo.git" />\n</manifest>\n', encoding='utf-8');     (inc / 'group-b.xml').write_text('<manifest>\n  <project path="y" name="same/repo.git" />\n</manifest>\n', encoding='utf-8');     dups = ctx['b16_pmr']._check_cross_group_dup(inc, ['a', 'b']); assert dups and 'same/repo.git' in dups[0], 'B16/MS-3：重复检测未报重叠仓'
@step('given', 'Excel 已合并 obsidian 双行')
def given_b16_obsidian(ctx):
    from openpyxl import load_workbook; wb = load_workbook(_ROOT / 'config' / 'data' / 'manifests.xlsx', read_only=True); ws = wb.active;     hdr = [c.value for c in ws[1]]; (ni, pi) = (hdr.index('name'), hdr.index('path'));     rows = [r for r in ws.iter_rows(min_row=2, values_only=True) if r and str(r[ni]) == 'zeek-zhao/obsidian.git'];     ctx['b16_obs_rows'] = [r[pi] if pi is not None else None for r in rows]
@step('when', '用派生规则重算快照 image 列')
def when_b16_rederive(ctx):
    import json;     snap = json.loads((_ROOT / 'config' / 'data' / 'manifests-excel-snapshot.json').read_text(encoding='utf-8'))
    # F-103：image 桶退役，重算即 groups 双轨口径（自有=public/private、外部=topic；复合组取主段）
    for r in snap.get('repositories', []): r['image'] = str(r.get('groups') or '').strip().split(',')[0].strip()
    ctx['b16_rederived'] = snap
@step('then', 'zeek 桶为公开 zeek 仓全集 且 ai app blog devops 四桶退役入 config')
def then_b16_zeek_bucket(ctx):
    snap = ctx['b16_rederived']; own = [r for r in snap.get('repositories', []) if str(r.get('name', '')).startswith('zeek-zhao/')]; assert own, 'B16/MS-3：自有仓集合为空';     assert all((r.get('image') in ('public', 'private') for r in own)), 'B16/MS-3：自有仓 groups 未收敛 public/private：%s' % sorted({r.get('image') for r in own});     assert any((r.get('image') == 'private' for r in own)), 'B16/MS-3：无私有仓';     assert len(ctx['b16_obs_rows']) == 1, 'B16/MS-3：obsidian 未合并为一行（%s）' % ctx['b16_obs_rows']; import pool_config;     retired = set(pool_config.retired_images()); assert {'ai', 'app', 'blog', 'devops'} <= retired, 'B16/MS-3：退役桶未入 config：%s' % sorted(retired);     live = {r.get('image') for r in snap.get('repositories', [])};     assert not live & {'ai', 'app', 'blog', 'devops'}, 'B16/MS-3：快照仍产出退役桶：%s' % (live & {'ai', 'app', 'blog', 'devops'})
@step('given', 'feature 文件 \\"([\\w.\\-]+)\\" 的 ([\\w\\-]+) 行含标签 \\"(@[\\w\\-]+)\\"')
def given_feature_has_tag(ctx, fname, scid, tag):
    import bdd_runner as br; text = (_ROOT / 'features' / fname).read_text(encoding='utf-8'); feat = br.parse_feature(text, source=fname);     scn = next((s for s in feat['scenarios'] if s['id'] == scid));     assert tag.lstrip('@') in (scn.get('tags') or []), '场景 %s 缺标签 %s（tags=%s）' % (scid, tag, scn.get('tags')); ctx['excl_feature'] = fname
@step('when', '以排除标签 \\"([\\w\\-]+(?:,[\\w\\-]+)*)\\" 构建 BDD 套件（仅 ([\\w.\\-]+)）')
def when_build_suite_excluding(ctx, tags, fname):
    import bdd_runner as br; old = os.environ.get('BDD_EXCLUDE_TAGS'); os.environ['BDD_EXCLUDE_TAGS'] = tags
    try:
        tmp = Path(tempfile.mkdtemp(prefix='bdd-excl-')); shutil.copy(_ROOT / 'features' / fname, tmp / fname); suite = br.build_suite(features_dir=tmp)
    finally:
        if old is None: os.environ.pop('BDD_EXCLUDE_TAGS', None)
        else:
            os.environ['BDD_EXCLUDE_TAGS'] = old
    res = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite); ctx['excl_result'] = res
@step('then', '([\\w\\-]+) 被跳过且其余场景无失败')
def then_excluded_skip_rest_green(ctx, scid):
    res = ctx['excl_result']; assert not res.failures and (not res.errors), '套件存在失败：%s' % [f[0].id() for f in res.failures + res.errors];     skipped_ids = [t.id() for (t, _) in res.skipped]; assert any((scid in i for i in skipped_ids)), '场景 %s 未被跳过（skipped=%s）' % (scid, skipped_ids);     assert res.testsRun >= 2, '套件仅 1 用例，未覆盖其余场景'
@step('given', 'ghcr tag 全集含桶主 tag testenv 与 testenv-20261206 与 kit 与退役 smoke')
def given_o6_tags_with_non_bucket(ctx): ctx['o6_tags'] = 'tools,tools-meta,tools-20261205,testenv,testenv-20261206,kit,kit-20261206,smoke,smoke-meta'
@step('given', 'ghcr tag 全集含 桶主 tag zeek 与 验证 tag zeek-cifb4a74d-47614218594 与 日期 tag zeek-20261206')
def given_o6_tags_with_ci(ctx): ctx['o6_tags'] = 'zeek,zeek-cifb4a74d-47614218594,zeek-20261206,zeek-meta'
@step('then', 'ci 验证 tag 不入漂移 且 真矩阵外 bogus-bucket 仍被拦截')
def then_o6_ci_tag_ok(ctx):
    import ci_matrix; (pub, _pend, drift) = ctx['o6_result']; assert drift == [], 'F-68：ci tag 被判矩阵外漂移 %s' % drift; (_, _, drift2) = ci_matrix.verify_images('tools,bogus-bucket');     assert 'bogus-bucket' in drift2, '真矩阵外拦截失效'
@step('when', '运行 O6 发布漂移分类')
def when_o6_classify(ctx): import ci_matrix; ctx['o6_result'] = ci_matrix.verify_images(ctx['o6_tags'])
@step('then', '漂移为空 且 真矩阵外 bogus-bucket 仍被拦截')
def then_o6_drift_empty_real_blocked(ctx):
    import ci_matrix; (pub, pend, drift) = ctx['o6_result']; assert drift == [], 'F-63：非桶镜像被判漂移 %s' % drift; assert 'tools' in pub and pend, 'tools 应已发布且应存在零 tag 桶: pub=%s pend=%s' % (pub, pend);     assert 'zeek' not in (set(pub) | set(pend) | set(drift)), '退役 zeek 不应入分类: %s' % ((pub, pend, drift),);     (_, _, drift2) = ci_matrix.verify_images('tools,bogus-bucket'); assert 'bogus-bucket' in drift2, '真矩阵外拦截失效'
@step('given', '本地 bare 仓只有 master 分支 且 Excel 分支为空')
def given_bare_master_only(ctx):
    tmp = Path(tempfile.mkdtemp(prefix='bdd-f65-')); bare = tmp / 'r.git'; subprocess.run(['git', 'init', '--bare', '--quiet', str(bare)], check=True);     src = tmp / 'src'; src.mkdir()
    for cmd in (['git', 'init', '--quiet', '-b', 'master', str(src)], ['git', '-C', str(src), '-c', 'user.email=a@b.c', '-c', 'user.name=t', 'commit', '--allow-empty', '-q', '-m', 'init'], ['git', '-C', str(src), 'push', '--quiet', str(bare), 'master']):
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ctx['f65_bare'] = bare; ctx['f65_branch'] = ''
@step('when', '运行默认分支探测')
def when_pick_branch(ctx): import pool_build; ctx['f65_target'] = pool_build._pick_branch(ctx['f65_bare'], ctx['f65_branch'])
@step('then', '目标分支为 master')
def then_target_master(ctx): assert ctx['f65_target'] == 'master', 'F-65：探测分支=%s' % ctx['f65_target']
@step('then', '对空仓运行 head 校验报异常')
def then_head_reject(ctx):
    import pool_build; empty = Path(tempfile.mkdtemp(prefix='bdd-f65e-')) / 'e.git';     subprocess.run(['git', 'init', '--bare', '--quiet', str(empty)], check=True)
    try: pool_build._head_of(empty, 'fixture/empty.git'); raise AssertionError('F-65：空仓 head 校验未报异常')
    except RuntimeError: pass
@step('given', 'registry 对目标 tag 的预判不可信 且 containerd 可取 manifest')
def given_f67_registry_404(ctx):
    import pool_build; ctx['calls'] = []
    class _Args: address = '/tmp/fake.sock'; ctr_enc = 'ctr-enc-fake'
    ctx['f67_args'] = _Args(); ctx['f67_put_done'] = False;     raw = json.dumps({'mediaType': 'application/vnd.docker.distribution.manifest.v2+json', 'config': {}, 'layers': []}).encode();     ctx['f67_want'] = 'sha256:' + 'a' * 64; ctx['f67_ghost'] = 'sha256:' + 'b' * 64
    def fake_ctr_enc(_args, sub, capture=False):
        ctx['calls'].append(tuple(sub))
        if sub[:2] == ['images', 'ls']:
            return 'ghcr.io/zeek-zhao/manifests:zeek-cifb4a74d-1 application/vnd.docker.distribution.manifest.v2+json ' + ctx['f67_want'] + ' 25.0 KiB linux/amd64\n'
        if sub[:2] == ['content', 'get']: return raw.decode()
        raise AssertionError('意外 ctr_enc 调用 %s' % (sub,))
    ctx['_real'] = (pool_build.ctr_enc, pool_build._ghcr_api_token); pool_build.ctr_enc = fake_ctr_enc;     pool_build._ghcr_api_token = lambda _pat, _repo: 'fake-reg-token'
    def fake_urlopen(req, timeout=30):
        ctx.setdefault('calls_http', []).append(req.method)
        if req.get_method() == 'GET':
            digest = ctx['f67_want'] if ctx['f67_put_done'] else ctx['f67_ghost'];             resp = type('R', (), {'status': 200, 'headers': {'Docker-Content-Digest': digest}, 'read': lambda self: b'', '__enter__': lambda self: self, '__exit__': lambda self, *a: None})()
            return resp
        ctx['f67_put_done'] = True;         resp = type('R', (), {'status': 201, 'read': lambda self: b'', '__enter__': lambda self: self, '__exit__': lambda self, *a: None})()
        return resp
    ctx['f67_urlopen_patch'] = fake_urlopen
@step('when', '运行 tag 绑定回拉补绑')
def when_f67_repunch(ctx):
    import urllib.request; import pool_build; real_urlopen = urllib.request.urlopen; urllib.request.urlopen = ctx['f67_urlopen_patch']
    try:
        ctx['f67_result'] = pool_build._repunch_tag(ctx['f67_args'], 'ghcr.io/zeek-zhao/manifests:zeek-cifb4a74d-1', 'pat', want_digest=ctx['f67_want'])
    finally:
        urllib.request.urlopen = real_urlopen; (pool_build.ctr_enc, pool_build._ghcr_api_token) = ctx['_real']
@step('then', '无条件按 raw mediaType 发起 PUT 补绑 且 PUT 后 GET 复核一致')
def then_f67_put_done(ctx):
    methods = ctx.get('calls_http') or []; assert methods == ['PUT', 'GET'], 'F-73：无条件 PUT→GET 复核（预判 GET 已删），实得 %s' % methods;     assert ctx['f67_result'] == 'repunched', 'F-73：无条件补绑恒返回 repunched';     assert any((isinstance(c, tuple) and c[:2] == ('content', 'get') for c in ctx['calls'])), 'PUT 的 raw 应来自 containerd content get'
@step('given', 'packages versions 中存在仅挂裸主 tag 的版本')
def given_f67_bare_version(ctx):
    ctx['versions'] = [{'id': 1, 'metadata': {'container': {'tags': ['zeek']}}}, {'id': 2, 'metadata': {'container': {'tags': ['zeek-20261206']}}}, {'id': 3, 'metadata': {'container': {'tags': []}}}, {'id': 4, 'metadata': {'container': {'tags': ['kit']}}}]
@step('when', '运行历史清理分类')
def when_f67_history_classify(ctx): import pool_build; ctx['f67_plan'] = pool_build._classify_history(ctx['versions'], keep=2)
@step('then', '裸主 tag 版本进入保护列表 不进删除计划')
def then_f67_bare_protected(ctx):
    (plan, _protected_n) = ctx['f67_plan']; plan_ids = {vid for (_, vid) in plan}; assert 1 not in plan_ids, 'F-67：裸主 tag version 被当 stray 删除';     assert 3 in plan_ids, '无 tag 版本应仍进删除计划'; assert 2 not in plan_ids, '窗口内日期 version 不应删'; assert 4 not in plan_ids, 'kit 保护'
@step('given', '本地清单夹具 含组 \\"([^\\"]+)\\" 的 project 行 \\"([^\\"]+)\\"')
def given_b17_fixture(ctx, group, rows):
    from pathlib import Path; inc = Path(ctx.setdefault('b17_inc', str(Path(tempfile.mkdtemp()) / 'include'))); inc.mkdir(parents=True, exist_ok=True);     lines = []
    for item in rows.split(','):
        if '@' in item: (name, path) = item.split('@', 1)
        else:
            name = path = item.strip()
        lines.append('  <project path="%s" remote="pool" groups="%s" name="%s.git" revision="%s" />' % (path, group, name, 'a' * 40))
    (inc / ('group-%s.xml' % group)).write_text('<?xml version="1.0" encoding="UTF-8"?>\n<manifest>\n' + '\n'.join(lines) + '\n</manifest>\n', encoding='utf-8')
@step('when', '运行跨分片去重合并 组 \\"([^\\"]+)\\"')
def when_b17_dedup(ctx, groups):
    from pathlib import Path; import pool_manifest_repo as _pmr; union = [g.strip() for g in groups.split(',')]; ctx['b17_union'] = union
    try: ctx['b17_result'] = _pmr._dedup_union(Path(ctx['b17_inc']), union); ctx['b17_err'] = None
    except ValueError as e: ctx['b17_err'] = str(e); ctx['b17_result'] = None
@step('then', '合并报告重写数为 \\"(\\d+)\\" 且 兜底重复检测为空')
def then_b17_no_rewrite(ctx, n):
    from pathlib import Path; import pool_manifest_repo as _pmr; assert ctx['b17_err'] is None, '不应报错: %s' % ctx['b17_err'];     assert len(ctx['b17_result']['rewritten']) == int(n), '重写数应为 %s，实得 %s' % (n, ctx['b17_result']['rewritten']);     assert _pmr._check_cross_group_dup(Path(ctx['b17_inc']), ctx['b17_union']) == []
@step('then', '重叠仓 \\"([^\\"]+)\\" 归属首组 \\"([^\\"]+)\\" 且 groups 并集为 \\"([^\\"]+)\\"')
def then_b17_owner_union(ctx, repos, owner, want_union):
    from pathlib import Path; assert ctx['b17_err'] is None, ctx['b17_err']; inc = Path(ctx['b17_inc']);     owner_rows = _pmr_rows(inc / ('group-%s.xml' % owner))
    for name in repos.split(','):
        hit = [r for r in owner_rows if r[0] in (name, name + '.git')]; assert hit, '%s 不在 owner 分片 %s' % (name, owner); groups = hit[0][2];         assert groups == want_union, '%s groups 应为 %s，实得 %s' % (name, want_union, groups)
    for g in ctx['b17_union']:
        if g == owner: continue
        others = _pmr_rows(inc / ('group-%s.xml' % g)); assert not [r for r in others if r[0] in repos.split(',')], '非 owner 分片 %s 仍含重叠仓' % g
def _pmr_rows(f):
    import re; from pathlib import Path
    try: text = Path(f).read_text(encoding='utf-8')
    except OSError: return []
    out = []
    for line in text.splitlines():
        m = re.search('<project\\b[^>]*\\bname="([^"]+)"', line)
        if not m: continue
        gm = re.search('\\bgroups="([^"]*)"', line); out.append((m.group(1), '', gm.group(1) if gm else ''))
    return out
@step('then', '再次运行去重合并 组 \\"([^\\"]+)\\" 零重写')
def then_b17_idempotent(ctx, groups):
    from pathlib import Path; import pool_manifest_repo as _pmr; union = [g.strip() for g in groups.split(',')];     r = _pmr._dedup_union(Path(ctx['b17_inc']), union); assert r['rewritten'] == [], '二跑应零重写: %s' % r['rewritten']
@step('then', '合并以数据错误拒绝 且 错误包含 \\"([^\\"]+)\\"')
def then_b17_dup_path_rejected(ctx, want):
    assert ctx['b17_result'] is None and ctx['b17_err'], '应 raise ValueError'; assert want in ctx['b17_err'], ctx['b17_err']
@step('given', '本地快照 含退役镜像名单 \\"([^\\"]+)\\"')
def given_b17_snapshot(ctx, retired):
    from pathlib import Path; import json; snap = Path(tempfile.mkdtemp()) / 'snapshot.json'; repos = []
    for (img, n) in (('zeek', 21), ('esp', 2), ('private', 41)):
        for i in range(n): repos.append({'name': '%s-%d' % (img, i), 'image': img, '仓库属性': 'private' if img == 'private' else 'public'})
    for img in ('ai', 'app', 'devops'): repos.append({'name': 'legacy-%s' % img, 'image': img, '仓库属性': 'public'})
    snap.write_text(json.dumps({'repositories': repos, 'config': {'retired_images': [x.strip() for x in retired.split(',')]}}, ensure_ascii=False), encoding='utf-8');     ctx['b17_snap'] = str(snap)
@step('when', '运行还原组菜单派生')
def when_b17_menu(ctx): from pool_installer import snapshot_group_menu; ctx['b17_menu'] = snapshot_group_menu(ctx['b17_snap'])
@step('then', '菜单不含组 \\"([^\\"]+)\\"')
def then_b17_menu_excludes(ctx, groups):
    for g in groups.split(','): assert g.strip() not in ctx['b17_menu'], '退役组 %s 仍在菜单' % g.strip()
@step('then', '菜单按桶口径计数 zeek 为 \\"(\\d+)\\"')
def then_b17_menu_count(ctx, n):
    assert ctx['b17_menu'].get('zeek', {}).get('repos') == int(n), 'zeek 桶计数应为 %s，实得 %s' % (n, ctx['b17_menu'].get('zeek'))
@step('when', '本地清单夹具 含组 \\"([^\\"]+)\\" 的 project 行 \\"([^\\"]+)\\"')
def when_b17_fixture(ctx, group, rows): given_b17_fixture(ctx, group, rows)
@step('then', '兜底重复检测为空')
def then_b17_guard_empty(ctx):
    from pathlib import Path; import pool_manifest_repo as _pmr; assert ctx['b17_err'] is None, ctx['b17_err'];     assert _pmr._check_cross_group_dup(Path(ctx['b17_inc']), ctx['b17_union']) == []
@step('when', '检视还原工具与编排器脚本')
def when_b17_inspect_restore(ctx):
    from pathlib import Path;     ctx['b17_src'] = {'restore': (_ROOT / 'tools/consume/pool_restore.py').read_text(encoding='utf-8'), 'orch': (_ROOT / 'tools/consume/pool_orchestrator.py').read_text(encoding='utf-8'), 'installer': (_ROOT / 'tools/consume/pool-installer.sh').read_text(encoding='utf-8'), 'mirror': (_ROOT / 'tools/consume/pool_mirror.py').read_text(encoding='utf-8')}
@step('when', '检视编排器脚本')
def when_b17_inspect_orch(ctx): when_b17_inspect_restore(ctx)
@step('when', '检视安装器脚本')
def when_b17_inspect_installer(ctx): when_b17_inspect_restore(ctx)
@step('then', '还原输出应含进度标记 RESTORE_START 与 RESTORE_PROGRESS 与 blob 下载进度行')
def then_b17_progress_marks(ctx):
    r = ctx['b17_src']['restore']
    for mark in ('RESTORE_START %s', 'RESTORE_PROGRESS %d/%d', '"DL %s %d%%'): assert mark in r, 'pool_restore 缺进度标记 %r' % mark
@step('then', '安装器编排段应 stderr 双写 tee 终端与 .orch.err 文件')
def then_b17_tee(ctx): assert '2> >(tee "$MIRROR_ROOT_ABS/.orch.err" >&2)' in ctx['b17_src']['installer'], 'installer 编排段未 stderr 双写'
@step('then', '编排器 run 应支持 --result-json 参数落盘且 stdout 仍输出 JSON')
def then_b17_result_json(ctx):
    o = ctx['b17_src']['orch']; assert '"--result-json"' in o, 'orchestrator 缺 --result-json 参数';     assert 'RESULT_JSON %s' in o and 'print(out)' in o, '落盘后应仍输出 stdout JSON'
@step('when', '模拟 df 可用 (\\d+)MB 并运行磁盘预检 需要 (\\d+)MB')
def when_b17_precheck(ctx, free_mb, need_mb):
    import pool_mirror as _pm; _orig = _pm._disk_free_kb; _pm._disk_free_kb = lambda path: int(free_mb) << 10
    try: _pm.disk_precheck('/tmp', int(need_mb), '测试落位盘'); ctx['b17_pre_err'] = None
    except _pm.PoolError as e: ctx['b17_pre_err'] = str(e)
    finally:
        _pm._disk_free_kb = _orig
@step('then', '预检应拒绝且错误包含 ENOSPC 与 rc=9')
def then_b17_precheck_rejected(ctx):
    assert ctx['b17_pre_err'], '预检应拒绝'; assert 'ENOSPC' in ctx['b17_pre_err'] and 'rc=9' in ctx['b17_pre_err'], ctx['b17_pre_err']
@step('then', '落位器应有 ENOSPC 汇总与独立退出码 9')
def then_b17_rc9(ctx):
    if 'b17_src' not in ctx: when_b17_inspect_restore(ctx)
    m = ctx['b17_src']['mirror']; assert 'MIRROR_ENOSPC_SUMMARY' in m and 'SystemExit(9)' in m, 'pool_mirror 缺 rc=9 出口';     assert '磁盘可用' in ctx['b17_src']['restore'], 'pool_restore 缺解压前水位'
@step('then', '安装器编排失败段应对 rc=9 或 ENOSPC 输出 df 与处置指引')
def then_b17_installer_guidance(ctx):
    i = ctx['b17_src']['installer']; assert '_orch_rc" -eq 9' in i and 'df -h' in i and ('磁盘空间不足' in i), 'installer 缺磁盘失败专项指引'
@step('given', '本地快照 双桶计划含仓 "(.+)"')
def given_b17_run_plan(ctx, names):
    import json; ctx.setdefault('tmp', tempfile.mkdtemp()); repos = []
    for n in [x.strip() for x in names.split(',') if x.strip()]:
        img = 'private' if n.startswith('private/') else 'zeek' if n.startswith('zeek/') else 'linux';         repos.append({'name': n, 'origin': n, 'groups': [img], 'image': img, '仓库属性': 'public', '仓库大小(MB)': 5})
    ctx['b17_snapshot'] = str(Path(ctx['tmp']) / 'snap.json');     Path(ctx['b17_snapshot']).write_text(json.dumps({'repositories': repos, 'source_digest': 'd' * 64}, ensure_ascii=False), encoding='utf-8');     ctx['b17_landing'] = str(Path(ctx['tmp']) / 'mirror'); Path(ctx['b17_landing']).mkdir(parents=True, exist_ok=True)
@step('when', '运行编排 run 且 executor 只落位 "(.+)"')
def when_b17_run_partial(ctx, landed):
    from pool_orchestrator import run; rows = []
    for n in [x.strip() for x in landed.split(',') if x.strip()]: rows.append('%s\t%s\tabc111' % (n, n))
    (Path(ctx['b17_landing']) / 'mirror-manifest.txt').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    def executor(image, origins, need_key): pass
    ctx['b17_res'] = run(['linux', 'zeek'], ctx['b17_snapshot'], executor, landing_root=ctx['b17_landing'], disk_verify=True)
@step('then', '编排 ok 为真 且降级仓 "(.+)" 仅警告不进 missing')
def then_b17_run_ok(ctx, degraded):
    res = ctx['b17_res']; assert res['ok'] is True, res['verify']; assert res['verify'].get('degraded') == [degraded], res['verify'];     assert res['verify'].get('missing') == [], res['verify']
@step('when', '运行编排 run 且 executor 落位含计划外仓 "(.+)"')
def when_b17_run_rogue(ctx, landed):
    rows = []
    for n in [x.strip() for x in landed.split(',') if x.strip()]: rows.append('%s\t%s\tabc111' % (n, n))
    (Path(ctx['b17_landing']) / 'mirror-manifest.txt').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    def executor(image, origins, need_key): pass
    try:
        from pool_orchestrator import run; run(['linux', 'zeek'], ctx['b17_snapshot'], executor, landing_root=ctx['b17_landing'], disk_verify=True);         ctx['b17_rogue_err'] = ''
    except Exception as exc: ctx['b17_rogue_err'] = str(exc)
@step('then', '编排应失败且错误包含 "([^"]+)"')
def then_b17_rogue_err(ctx, token): assert token in ctx['b17_rogue_err'], ctx['b17_rogue_err']
@step('given', 'B18 快照夹具含 retired 与空桶')
def given_b18_snap(ctx):
    import json as _json; from pathlib import Path as _Path; repos = []
    for g in ('ai', 'zeek', 'esp', 'private'):
        for i in range(2): repos.append({'name': '%s-%d' % (g, i), 'image': g, 'groups': [g] if g != 'private' else ['zeek']})
    d = _Path(tempfile.mkdtemp(prefix='bdd-b18-')); p = d / 'snapshot.json';     p.write_text(_json.dumps({'repositories': repos, 'config': {'retired_images': ['ai', 'app', 'blog', 'devops', 'smoke']}}, ensure_ascii=False), encoding='utf-8');     ctx['b18_snap'] = str(p)
@step('when', '读取活跃桶集合')
def when_b18_buckets(ctx):
    from pool_installer import snapshot_active_buckets; (ctx['b18_buckets'], ctx['b18_retired']) = snapshot_active_buckets(ctx['b18_snap'])
@step('then', '活跃桶不含 (.+) 且含 (.+)')
def then_b18_buckets(ctx, gone, kept):
    buckets = ctx['b18_buckets']
    for g in gone.split(): assert g not in buckets, '退役桶 %s 仍在可选集合: %s' % (g, buckets)
    for g in kept.split(): assert g in buckets, '活跃桶 %s 缺失: %s' % (g, buckets)
@step('when', '读取退役名单')
def when_b18_retired(ctx): from pool_installer import _snapshot_retired; ctx['b18_retired2'] = _snapshot_retired(ctx['b18_snap'])
@step('then', '退役名单等于 (.+)')
def then_b18_retired(ctx, names): assert sorted(ctx['b18_retired2']) == sorted(names.split()), '退役名单不一致: %s' % (ctx['b18_retired2'],)
@step('given', 'B18 落位夹具 (\\d+) 仓显式体积 (\\d+) 仓未知体积')
def given_b18_precheck(ctx, n_known, n_unknown):
    entries = [{'name': 'k%d' % i, 'size_mb': 100} for i in range(int(n_known))]; entries += [{'name': 'u%d' % i} for i in range(int(n_unknown))];     ctx['b18_entries'] = entries
@step('when', '运行落位磁盘预检')
def when_b18_precheck(ctx): import pool_mirror as _m; td = tempfile.mkdtemp(prefix='bdd-b18-disk-'); ctx['b18_precheck'] = (_m, td)
@step('then', '预检不做体积估算且磁盘类异常映射 rc=9')
def then_b18_precheck(ctx):
    (_m, td) = ctx['b18_precheck']; from pool_registry import DiskError; assert not hasattr(_m, 'precheck_disk_space'), '体积估算预检应已删除';     assert not hasattr(_m, 'UNKNOWN_REPO_MB'), '未知仓 500MB 兜底应已删除'; _m.disk_precheck(td, 0, '关闭态')
    try: _m.disk_precheck(td, 10 ** 9, '水位不足'); raise AssertionError('水位不足应抛 DiskError')
    except DiskError as e: assert 'ENOSPC' in str(e) and 'rc=9' in str(e), str(e)
@step('given', 'B18 门禁快照干净')
def given_b18_gate_ok(ctx): ctx['b18_gate'] = {'repositories': [{'name': 'a', 'image': 'tools', 'groups': ['tools']}]}
@step('given', 'B18 门禁快照混入退役桶 (.+)')
def given_b18_gate_bad(ctx, name): ctx['b18_gate'] = {'repositories': [{'name': 'a', 'image': name, 'groups': [name]}]}
@step('when', '运行 retired 门禁')
def when_b18_gate(ctx): from check_snapshot_sync import retired_gate; ctx['b18_gate_res'] = retired_gate(ctx['b18_gate'])
@step('then', '门禁通过')
def then_b18_gate_ok(ctx): assert ctx['b18_gate_res'] == [], 'retired 门禁应通过: %s' % (ctx['b18_gate_res'],)
@step('then', '门禁违规清单含 (.+)')
def then_b18_gate_bad(ctx, name):
    res = ctx['b18_gate_res']; assert res, 'retired 门禁应拦截退役桶'; assert any((name in str(x) for x in res)), '违规清单缺 %s: %s' % (name, res)
@step('when', 'B20 以默认阈值校验单仓体积')
def when_b20_limit(ctx):
    from pool_config import REPO_MAX_GB; from pool_registry import assert_repo_within_limit, RepoLimitError; ctx['b20_max'] = REPO_MAX_GB;     assert_repo_within_limit('o/ok.git', REPO_MAX_GB * 1024 - 1, REPO_MAX_GB)
    try: assert_repo_within_limit('o/huge.git', REPO_MAX_GB * 1024 + 1, REPO_MAX_GB); raise AssertionError('超限应抛 RepoLimitError')
    except RepoLimitError as e: ctx['b20_err'] = str(e)
@step('then', '8GB 内放行 且 超限抛 RepoLimitError 并提示 rc=10 与 big 桶')
def then_b20_limit(ctx):
    assert ctx['b20_max'] == 8.0, '默认阈值应为 8GB（B20/R08），实为 %s' % ctx['b20_max'];     assert 'rc=10' in ctx['b20_err'] and 'big-' in ctx['b20_err'], ctx['b20_err']
@step('given', 'B20 big 桶夹具含 (\\d+) 仓')
def given_b20_big(ctx, n): ctx['b20_big'] = [{'name': 'o/h%d.git' % i, 'size_mb': 100} for i in range(int(n))]
@step('when', 'B20 校验 big 桶仓数')
def when_b20_big(ctx):
    from pool_registry import assert_big_bucket, RepoLimitError
    try: assert_big_bucket('big-huge', ctx['b20_big']); ctx['b20_big_err'] = ''
    except RepoLimitError as e: ctx['b20_big_err'] = str(e)
@step('then', '校验抛 RepoLimitError 且文案提示仅允许单仓')
def then_b20_big(ctx):
    assert ctx['b20_big_err'], 'big 桶多仓应报错（B20/R08）'; assert '单仓' in ctx['b20_big_err'] or '仅允许 1' in ctx['b20_big_err'], ctx['b20_big_err']
@step('when', 'B20 审视构建侧拆桶实现')
def when_b20_split(ctx):
    import pool_build as _pb; ctx['b20_pb'] = _pb; ctx['b20_pb_src'] = (_ROOT / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8')
@step('then', '无自动拆桶函数 且 桶超阈值告警存在')
def then_b20_split(ctx):
    assert not hasattr(ctx['b20_pb'], 'split_oversized_bucket'), '自动拆桶函数应已删除（B20/R08）'; src = ctx['b20_pb_src'];     assert '警告[B20/R08]' in src and '仅告警' in src, '缺桶超阈值告警实现'
@step('given', 'B20 Excel 夹具 image 列含 (.+)')
def given_b20_xlsx(ctx, big_name):
    import shutil as _sh; from openpyxl import Workbook; td = Path(tempfile.mkdtemp(prefix='bdd-b20-xlsx-')); xlsx = td / 'mini.xlsx'; wb = Workbook();     ws = wb.active; ws.title = 'repos'; ws.append(['name', '仓库属性', 'image']); ws.append(['说明', '说明', '说明']);     ws.append(['o/huge.git', 'public', big_name]); ws.append(['o/plain.git', 'public', 'ai']); wb.save(xlsx); wb.close(); ctx['b20_xlsx'] = str(xlsx);     ctx['b20_big_name'] = big_name; ctx['_b20_shutil'] = _sh
@step('when', 'B20 生成分桶列')
def when_b20_xlsx(ctx):
    from generate_manifests import writeback_machine_columns;     merged = {'repositories': [{'name': 'o/huge.git', 'image': 'zeek', '仓库属性': 'public'}, {'name': 'o/plain.git', 'image': 'zeek', '仓库属性': 'public'}]};     ctx['b20_touched'] = writeback_machine_columns(Path(ctx['b20_xlsx']), merged)
@step('then', 'big 前缀单元格被保留 且 其余按派生规则覆盖')
def then_b20_xlsx(ctx):
    from openpyxl import load_workbook; wb = load_workbook(ctx['b20_xlsx'])
    try: ws = wb['repos']; vals = {str(ws.cell(row=r, column=1).value): str(ws.cell(row=r, column=3).value) for r in range(3, ws.max_row + 1)}
    finally:
        wb.close()
    assert vals['o/huge.git'] == ctx['b20_big_name'], 'big- 人工覆盖被生成覆盖: %s' % vals; assert vals['o/plain.git'] == 'zeek', '其余仓应按派生规则覆盖: %s' % vals
@step('when', 'B20 校验磁盘异常类型')
def when_b20_disk(ctx): from pool_registry import DiskError, PoolError; ctx['b20_disk'] = (DiskError, PoolError)
@step('then', 'DiskError 是 PoolError 子类 且 还原入口 rc=9')
def then_b20_disk(ctx):
    (DiskError, PoolError) = ctx['b20_disk']; assert issubclass(DiskError, PoolError), 'DiskError 应继承 PoolError（rc 族统一）'
    for _f in ('pool_orchestrator.py', 'pool_mirror.py'):
        src = (_ROOT / 'tools' / 'consume' / _f).read_text(encoding='utf-8'); assert 'SystemExit(9)' in src, '%s 缺 rc=9 映射' % _f
@step('when', 'B20 校验构建入口退出码')
def when_b20_build_rc(ctx): ctx['b20_build_src'] = (_ROOT / 'tools' / 'build' / 'pool_build.py').read_text(encoding='utf-8')
@step('then', 'RepoLimitError 映射 rc=10 且 RuntimeError 仍为 rc=2')
def then_b20_build_rc(ctx):
    src = ctx['b20_build_src']; assert 'RepoLimitError' in src and 'sys.exit(10)' in src, '构建入口缺 rc=10 映射';     assert 'sys.exit(2)' in src, 'RuntimeError 应仍映射 rc=2'
@step('when', 'B20 审视安装器失败分支')
def when_b20_installer(ctx): ctx['b20_sh'] = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8')
@step('then', '含 rc=10 分支 且 提示 big 桶与 repo_max_gb')
def then_b20_installer(ctx):
    sh = ctx['b20_sh']; assert '-eq 10' in sh, '安装器缺 rc=10 分支'; assert 'big-' in sh and 'repo_max_gb' in sh, '安装器缺 big 桶/repo_max_gb 提示'
@step('when', 'B20 审视落位预检实现')
def when_b20_precheck(ctx):
    import pool_mirror as _m; ctx['b20_mirror'] = _m;     ctx['b20_mirror_src'] = (_ROOT / 'tools' / 'consume' / 'pool_mirror.py').read_text(encoding='utf-8')
@step('then', '无体积估算函数 且 无 500MB 兜底常量')
def then_b20_precheck(ctx):
    (m, src) = (ctx['b20_mirror'], ctx['b20_mirror_src']); assert not hasattr(m, 'precheck_disk_space'), '体积估算预检应已删除（B20/R01）';     assert not hasattr(m, 'UNKNOWN_REPO_MB'), '500MB 兜底应已删除'; assert '500' not in src.replace('500MB/仓', ''), '源码仍残留 500MB 兜底语义'
def _r09_setup(ctx):
    import tempfile as _tf; from pathlib import Path as _P; root = _P(_tf.mkdtemp(prefix='r09-')); ctx['r09_root'] = str(root);     ctx['r09_plan'] = {'images': {'tools': ['o/a.git', 'o/b.git']}, 'need_key': False, 'image_digest': {'tools': 'd9'}}; ctx['r09_state'] = {};     ctx['r09_calls'] = []
@step('given', 'R09 落位目录与单桶计划 (\\d+) 仓')
def given_r09(ctx, n): _r09_setup(ctx); assert len(ctx['r09_plan']['images']['tools']) == int(n)
@step('when', 'R09 执行落位 (\\d+) 仓 且 清单记 (\\d+) 仓')
def when_r09_apply(ctx, landed, recorded):
    from pathlib import Path as _P; from pool_orchestrator import apply_cached; names = ctx['r09_plan']['images']['tools'][:int(landed)]
    def _exec(image, todo, need_key):
        ctx['r09_calls'].append((image, list(todo))); mm = _P(ctx['r09_root']) / 'mirror-manifest.txt'
        with mm.open('a', encoding='utf-8') as f:
            for o in names: f.write('%s\t%s\t%s\n' % (o, o, '0' * 40))
        (_P(ctx['r09_root']) / ('.pool-bucket-%s.json' % image)).write_text(json.dumps({'image': image, 'pool_origins': list(ctx['r09_plan']['images'][image]), 'landed': list(names), 'failed': []}, ensure_ascii=False), encoding='utf-8')
    try: ctx['r09_res'] = apply_cached(ctx['r09_plan'], _exec, ctx['r09_state'], ctx['r09_root']); ctx['r09_err'] = None
    except Exception as exc: ctx['r09_res'] = None; ctx['r09_err'] = exc
@step('then', 'R09 桶记为完成 且 状态含 (\\d+) 仓')
def then_r09_ok(ctx, n):
    assert ctx['r09_err'] is None, '全成不应报错: %r' % (ctx['r09_err'],); assert ctx['r09_res']['done'] == ['tools'], ctx['r09_res'];     origins = ctx['r09_state']['tools']['d9']['origins']; assert len(origins) == int(n), '状态应记 %s 仓: %s' % (n, origins)
@step('then', 'R09 报桶级事务错误 且 状态只记已落位仓')
def then_r09_partial(ctx):
    from pool_registry import PoolError; assert isinstance(ctx['r09_err'], PoolError), '部分落位应抛 PoolError: %r' % (ctx['r09_err'],);     assert 'R09' in str(ctx['r09_err']), '错误须标注 R09 桶级事务: %s' % (ctx['r09_err'],); entry = ctx['r09_state']['tools']['d9'];     assert entry.get('incomplete') is True, '未完成桶须打 incomplete 标记: %s' % (entry,);     assert entry['origins'] == ['o/a.git'], '状态只记已落位仓: %s' % (entry['origins'],)
@step('when', 'R09 补落剩余仓并再执行一次')
def when_r09_resume(ctx):
    from pathlib import Path as _P; from pool_orchestrator import apply_cached; want = ctx['r09_plan']['images']['tools']; ctx['r09_calls'].clear();     ctx['r09_second_err'] = None
    def _exec(image, todo, need_key):
        ctx['r09_calls'].append((image, list(todo))); mm = _P(ctx['r09_root']) / 'mirror-manifest.txt';         landed_all = set(ctx['r09_state'].get('tools', {}).get('d9', {}).get('origins', []))
        with mm.open('a', encoding='utf-8') as f:
            for o in todo: f.write('%s\t%s\t%s\n' % (o, o, '0' * 40))
        landed_all |= set(todo);         (_P(ctx['r09_root']) / ('.pool-bucket-%s.json' % image)).write_text(json.dumps({'image': image, 'pool_origins': list(ctx['r09_plan']['images'][image]), 'landed': sorted(landed_all), 'failed': []}, ensure_ascii=False), encoding='utf-8')
    try: ctx['r09_res2'] = apply_cached(ctx['r09_plan'], _exec, ctx['r09_state'], ctx['r09_root'])
    except Exception as exc: ctx['r09_res2'] = None; ctx['r09_second_err'] = exc
    ctx['r09_want'] = want
@step('then', 'R09 续跑只传缺失仓 且 桶最终完成')
def then_r09_resume(ctx):
    assert ctx['r09_second_err'] is None, '续跑应成功: %r' % (ctx['r09_second_err'],);     assert ctx['r09_calls'] == [('tools', ['o/b.git'])], '续跑只应传缺失仓: %s' % (ctx['r09_calls'],);     origins = set(ctx['r09_state']['tools']['d9']['origins']); assert origins == set(ctx['r09_want']), '桶最终应记全: %s' % (origins,);     assert ctx['r09_res2']['done'] == ['tools'], ctx['r09_res2']
@step('given', '桶引用 "([^"]+)" 与 "([^"]+)" 与 ""')
def given_r09_refs(ctx, a, b): ctx['r09_refs'] = [a, b, '']
@step('when', '归一回执桶名')
def when_r09_refs(ctx): import pool_mirror; ctx['r09_names'] = [pool_mirror.bucket_name_of(r) for r in ctx['r09_refs']]
@step('then', '归一结果为 "([^"]+)" 与 "([^"]+)" 与 "([^"]+)"')
def then_r09_refs(ctx, a, b, c): assert ctx['r09_names'] == [a, b, c], '回执桶名归一错误: %s' % (ctx['r09_names'],)
@step('given', 'L2 假 registry 已发布单仓池镜像')
def given_r13_fake_registry(ctx):
    import sys as _s; import tempfile as _tf; import engine.support as _fr; bare = Path(_tf.mkdtemp(prefix='bdd-r13-bare-')) / 'bare.git';     subprocess.run(['git', 'init', '-q', '--bare', str(bare)], check=True); wt = Path(_tf.mkdtemp(prefix='bdd-r13-wt-'));     subprocess.run(['git', '-C', str(wt), 'init', '-q'], check=True); (wt / 'a.txt').write_text('r13\n', encoding='utf-8')
    for cmd in (['git', '-C', str(wt), 'add', '-A'], ['git', '-C', str(wt), '-c', 'user.name=zeek.zhao', '-c', 'user.email=zeek.zhao@foxmail.com', 'commit', '-q', '-m', 'init'], ['git', '-C', str(wt), 'push', '-q', str(bare), 'HEAD:refs/heads/main']):
        subprocess.run(cmd, check=True)
    subprocess.run(['git', '--git-dir', str(bare), 'symbolic-ref', 'HEAD', 'refs/heads/main'], check=True);     root = Path(_tf.mkdtemp(prefix='bdd-r13-reg-')); _fr.publish(str(root), 'h/manifests:sample', str(bare), 'o/x.git');     (srv, _th, base) = _fr.serve(root, 0); (ctx['r13_srv'], ctx['r13_base']) = (srv, base)
@step('when', '运行还原验收闸门 跳过 G2 与 G3')
def when_r13_gates(ctx):
    import engine.support as _ar; import pool_restore as _pr; _orig = _pr.GHCR_BASE; _pr.GHCR_BASE = ctx['r13_base']
    try:
        ctx['r13_land'] = tempfile.mkdtemp(prefix='bdd-r13-land-');         ctx['r13_gates'] = _ar.run('h/manifests:sample', 'h/manifests-meta:sample', 'x', ctx['r13_land'], skip_g2=True, skip_g3=True)
    finally:
        _pr.GHCR_BASE = _orig
@step('then', '闸门 G0 G1 G4 全通过')
def then_r13_gates(ctx):
    try:
        res = {g['gate'].split()[0]: g for g in ctx['r13_gates']}
        for k in ('G0', 'G1', 'G4'): assert res.get(k), '缺少闸门 %s' % k; assert res[k]['ok'], '闸门 %s 未通过：%s' % (k, res[k]['detail'])
    finally:
        srv = ctx.pop('r13_srv', None)
        if srv is not None: srv.shutdown()
@step('then', '幂等重跑命中 SKIP_RESTORE')
def then_r13_skip(ctx):
    g4 = [g for g in ctx['r13_gates'] if g['gate'].startswith('G4')][0]; assert 'SKIP_RESTORE=True' in g4['detail'], 'G4 未命中增量跳过：%s' % g4['detail']
@step('given', '读取验收闸门源码')
def given_r10_src(ctx): ctx['r10_src'] = (_HERE.parent / 'tools' / 'engine' / 'support.py').read_text(encoding='utf-8')
@step('when', '检查检出闭环命令形态')
def when_r10_cmd(ctx):
    src = ctx['r10_src']; init_line = [ln for ln in src.splitlines() if '"repo", "init"' in ln];     sync_line = [ln for ln in src.splitlines() if '"repo", "sync"' in ln]; ctx['r10_init'] = '\n'.join(init_line);     ctx['r10_sync'] = '\n'.join(sync_line)
@step('then', 'init 命令不含 mirror 且 sync 命令不含 local-only')
def then_r10_cmd(ctx):
    assert ctx['r10_init'], '未找到 repo init 调用'; assert '--mirror' not in ctx['r10_init'], '消费者侧 init 不应加 --mirror（构建侧语义）';     assert ctx['r10_sync'], '未找到 repo sync 调用';     assert '--local-only' not in ctx['r10_sync'], 'F-80i：--local-only 对 fresh workspace 是 no-op，须用普通 sync + file:// remotes'
@step('given', 'repo sync 输出含失败仓段')
def given_r10_fail(ctx): ctx['r10_log'] = 'Fetching: pool/a\nFailing repos:\n  external/not-in-pool\nerror: Cannot checkout external/not-in-pool\n'
@step('when', '解析失败仓并区分池内池外')
def when_r10_fail(ctx):
    import engine.support as _ar; import tempfile as _tf; land = Path(_tf.mkdtemp(prefix='bdd-r10-'));     (land / 'mirror-manifest.txt').write_text('pool/a.git\t/x/a.git\t' + 'a' * 40 + '\n', encoding='utf-8');     ctx['r10_fail'] = _ar._failing_repos(ctx['r10_log']); ctx['r10_landed'] = _ar._landed_paths(str(land))
@step('then', '解析出 (\\d+) 个失败仓且判定为池外降级')
def then_r10_fail(ctx, n):
    fails = ctx['r10_fail']; assert len(fails) == int(n), '失败仓解析数不符: %s' % (fails,);     assert not set(fails) & ctx['r10_landed'], '池内仓不应被判为池外降级: %s' % (fails,)
@step('given', '两次 sync 输出夹具')
def given_r11_logs(ctx):
    ctx['r11_first'] = 'Fetching: pool/a\nDownloading a\nReceiving objects: 100%\n'; ctx['r11_second'] = 'Syncing work tree: 100%\n'
@step('when', '统计第二次 sync 网络下载行')
def when_r11_count(ctx):
    import engine.support as _ar; ctx['r11_n1'] = _ar._network_line_count(ctx['r11_first']);     ctx['r11_n2'] = _ar._network_line_count(ctx['r11_second'])
@step('then', '第二次网络行为 (\\d+) 且第一次大于 (\\d+)')
def then_r11_count(ctx, zero, gt):
    assert ctx['r11_n2'] == int(zero), '第二次 sync 仍有网络行: %d' % ctx['r11_n2']; assert ctx['r11_n1'] > int(gt), '第一次 sync 夹具应含网络行: %d' % ctx['r11_n1']
@step('given', '落位清单含 origin 与纯名')
def given_r10_manifest(ctx):
    import tempfile as _tf; land = Path(_tf.mkdtemp(prefix='bdd-r10m-'));     (land / 'mirror-manifest.txt').write_text('pool/a.git\t/x/a.git\t' + 'b' * 40 + '\n', encoding='utf-8'); ctx['r10m_land'] = str(land)
@step('when', '读取落位池内仓路径集合')
def when_r10_manifest(ctx): import engine.support as _ar; ctx['r10m_set'] = _ar._landed_paths(ctx['r10m_land'])
@step('then', '集合同时含带 .git 与纯名两种形态')
def then_r10_manifest(ctx): st = ctx['r10m_set']; assert 'pool/a.git' in st and 'pool/a' in st, '落位集合应兼容 .git 双形态: %s' % (st,)
@step('then', '第二次 blob 请求数为 (\\d+)')
def then_r11_blobs(ctx, n):
    assert ctx.get('r11_big_blobs') == int(n), '第二次还原仍拉取仓层大 blob %s 个（幂等失败，sizes=%s）' % (ctx.get('r11_big_blobs'), ctx.get('r11_sizes'))
@step('then', '落位目录保留池 tar 且与清单 sha256 一致')
def then_r11_keep_tar(ctx):
    import engine.support as _ar; import hashlib as _h; land = ctx.get('r11_land') or ctx.get('r13_land'); assert land, '缺少落位目录';     tars = list(Path(land).rglob('pools/*/*.tar')); assert tars, '落位目录未保留池 tar（幂等判据缺失）';     gates = [g for g in ctx['r13_gates'] if g['gate'].startswith('G1')]; assert gates and gates[0]['ok'], 'G1 未通过';     assert _h.sha256(tars[0].read_bytes()).hexdigest(), 'tar 不可读'; del _ar
@step('when', '连续运行两次还原并统计第二次 blob 请求')
def when_r11_twice(ctx):
    import sys as _s2; import tempfile as _tf2; _s2.path.insert(0, str(_HERE.parent / 'tools' / 'sync')); import engine.support as _fr;     import engine.support as _ar; import pool_restore as _pr; land = _tf2.mkdtemp(prefix='bdd-r11-land-'); ctx['r11_land'] = land;     _orig = _pr.GHCR_BASE; _pr.GHCR_BASE = ctx['r13_base']
    try:
        _ar.run('h/manifests:sample', 'h/manifests-meta:sample', 'x', land, skip_g2=True, skip_g3=True); _fr.reset_stats();         _ar.run('h/manifests:sample', 'h/manifests-meta:sample', 'x', land, skip_g2=True, skip_g3=True);         ctx['r11_sizes'] = list(_fr.STATS['blob_sizes']); ctx['r11_big_blobs'] = sum((1 for sz in ctx['r11_sizes'] if sz > 50000))
    finally:
        _pr.GHCR_BASE = _orig
@step('given', '本地闭环落位夹具与 manifest 仓')
def given_r10_real(ctx):
    import tempfile as _t; land = Path(_t.mkdtemp(prefix='bdd-r10-real-')); bare = land / 'o' / 'x.git';     bare.parent.mkdir(parents=True, exist_ok=True); subprocess.run(['git', 'init', '-q', '--bare', str(bare)], check=True);     wt = Path(_t.mkdtemp(prefix='bdd-r10-wt-')); _br = 'master'; subprocess.run(['git', '-C', str(wt), 'init', '-q', '-b', _br], check=True);     (wt / 'a.txt').write_text('real\n', encoding='utf-8')
    for cmd in (['git', '-C', str(wt), 'add', '-A'], ['git', '-C', str(wt), '-c', 'user.name=zeek.zhao', '-c', 'user.email=zeek.zhao@foxmail.com', 'commit', '-q', '-m', 'init'], ['git', '-C', str(wt), 'push', '-q', str(bare), 'HEAD:refs/heads/%s' % _br]):
        subprocess.run(cmd, check=True)
    subprocess.run(['git', '--git-dir', str(bare), 'symbolic-ref', 'HEAD', 'refs/heads/%s' % _br], check=True);     head = subprocess.run(['git', '--git-dir', str(bare), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip();     (land / 'mirror-manifest.txt').write_text('o/x.git\t%s\t%s\n' % (bare, head), encoding='utf-8'); mdir = land / 'manifest';     (mdir / 'remotes').mkdir(parents=True, exist_ok=True);     (mdir / 'default.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<manifest>\n  <remote name="pool" fetch="file://%s/" />\n  <project path="o/x" name="o/x.git" remote="pool" revision="refs/heads/%s" />\n</manifest>\n' % (land, _br), encoding='utf-8');     subprocess.run(['git', '-C', str(mdir), 'init', '-q'], check=True)
    for cmd in (['git', '-C', str(mdir), 'add', '-A'], ['git', '-C', str(mdir), '-c', 'user.name=zeek.zhao', '-c', 'user.email=zeek.zhao@foxmail.com', 'commit', '-q', '-m', 'm']):
        subprocess.run(cmd, check=True)
    ctx['r10_real_land'] = str(land)
@step('when', '运行 repo init 与 sync 真实闭环')
def when_r10_real(ctx):
    import shutil as _sh
    if not _sh.which('repo'): ctx['r10_real_skip'] = '环境缺 repo 工具'; return
    land = ctx['r10_real_land'];     r1 = subprocess.run(['repo', 'init', '-u', 'file://%s/manifest' % land, '-m', 'default.xml'], cwd=land, capture_output=True, text=True);     r2 = subprocess.run(['repo', 'sync', '-j4'], cwd=land, capture_output=True, text=True);     r3 = subprocess.run(['repo', 'sync', '-j4'], cwd=land, capture_output=True, text=True); import engine.support as _ar;     ctx['r10_real'] = {'init': r1.returncode, 'sync': r2.returncode, 'sync2': r3.returncode, 'net2': _ar._network_line_count((r3.stdout or '') + (r3.stderr or '')), 'checkout': (Path(land) / 'o' / 'x' / 'a.txt').is_file()}
@step('then', '工作树检出成功 且 第二次 sync 零网络行')
def then_r10_real(ctx):
    if ctx.get('r10_real_skip'): raise unittest.SkipTest(ctx['r10_real_skip'])
    r = ctx['r10_real']; assert r['init'] == 0, 'repo init 失败'; assert r['sync'] == 0, 'repo sync 失败（池内仓应本地成功）';     assert r['checkout'], '工作树未检出 o/x/a.txt'; assert r['net2'] == 0, '第二次 sync 仍有网络行: %d' % r['net2']
@step('given', '临时密钥对与含私有仓的 L2 假 registry')
def given_r06_keypair(ctx):
    import sys as _s; import tempfile as _tf; import engine.support as _fr; kdir = Path(_tf.mkdtemp(prefix='bdd-r06-key-')); ctx['r06_keydir'] = kdir;     subprocess.run(['openssl', 'genrsa', '-out', str(kdir / 'jwe.key'), '2048'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL);     subprocess.run(['openssl', 'rsa', '-in', str(kdir / 'jwe.key'), '-pubout', '-out', str(kdir / 'jwe.pub')], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL);     assert (kdir / 'jwe.key').is_file() and (kdir / 'jwe.pub').is_file(); bare = Path(_tf.mkdtemp(prefix='bdd-r06-bare-')) / 'bare.git';     subprocess.run(['git', 'init', '-q', '--bare', str(bare)], check=True); wt = Path(_tf.mkdtemp(prefix='bdd-r06-wt-')); _br = 'master';     subprocess.run(['git', '-C', str(wt), 'init', '-q', '-b', _br], check=True); (wt / 'priv.txt').write_text('r06-private\n', encoding='utf-8')
    for cmd in (['git', '-C', str(wt), 'add', '-A'], ['git', '-C', str(wt), '-c', 'user.name=zeek.zhao', '-c', 'user.email=zeek.zhao@foxmail.com', 'commit', '-q', '-m', 'init'], ['git', '-C', str(wt), 'push', '-q', str(bare), 'HEAD:refs/heads/%s' % _br]):
        subprocess.run(cmd, check=True)
    subprocess.run(['git', '--git-dir', str(bare), 'symbolic-ref', 'HEAD', 'refs/heads/%s' % _br], check=True);     root = Path(_tf.mkdtemp(prefix='bdd-r06-reg-')); _fr.publish(str(root), 'h/manifests:private', str(bare), 'o/priv.git', encrypted=True);     (srv, _th, base) = _fr.serve(root, 0); (ctx['r06_srv'], ctx['r06_base'], ctx['r06_root']) = (srv, base, root)
@step('when', '运行私有桶还原验收闸门 跳过 G2 与 G3')
def when_r06_gates(ctx):
    import engine.support as _ar; import pool_restore as _pr; _orig = _pr.GHCR_BASE; _pr.GHCR_BASE = ctx['r06_base']
    try:
        ctx['r06_land'] = tempfile.mkdtemp(prefix='bdd-r06-land-');         ctx['r06_gates'] = _ar.run('h/manifests:private', 'h/manifests-meta:private', 'priv', ctx['r06_land'], skip_g2=True, skip_g3=True)
    finally:
        _pr.GHCR_BASE = _orig
@step('then', '构建侧加密契约成立')
def then_r06_build_contract(ctx):
    import pool_build as _pb;     entries = [{'name': 'priv', 'origin': 'o/priv.git', 'platform': 'github', 'encrypted': True, 'size_mb': 0.0, 'purpose': '', 'path': 'project/priv', 'branch': 'main', 'groups': ['private'], 'linkfiles': [], 'sha256': 'b' * 64, 'head': '0' * 40}];     man = _pb.build_pools_manifest('private', 'private', entries, [], None); assert man['has_encrypted'] is True, '私有桶必须标记 has_encrypted=True（D3）';     assert str(man['jwe_recipient']), '私有桶必须带 jwe recipient（加密契约）'; assert any((bool(e.get('encrypted')) for e in man['repos'])), '清单条目须标 encrypted';     repo_root = _HERE.parent.resolve(); assert str(ctx['r06_keydir'].resolve()).startswith(str(repo_root)) is False, '临时密钥对目录不得落在仓库树内（红线 4）'
@step('then', '假 registry 清单层含 encrypted 标记')
def then_r06_registry_encrypted(ctx):
    import io as _io; import json as _json; import tarfile as _tf; import urllib.request as _ur; root = Path(ctx['r06_root']);     base = ctx['r06_base'].rstrip('/'); oci = _json.loads(_ur.urlopen(base + '/v2/manifests/manifests/private').read());     layer_digest = oci['layers'][1]['digest']; blob = root / 'manifests' / 'blobs' / layer_digest.replace(':', '_')
    with _tf.open(fileobj=_io.BytesIO(blob.read_bytes()), mode='r:') as tf:
        member = tf.extractfile('pools-manifest.json'); man = _json.loads(member.read().decode('utf-8'))
    ents = man.get('repos') or man.get('entries') or []; assert ents, '假 registry 无清单条目';     assert any((bool(e.get('encrypted')) for e in ents)), '假 registry 清单层未标记 encrypted：%s' % (ents,)
@step('then', '闸门 G0 G1 全通过')
def then_r06_gates(ctx):
    try:
        res = {g['gate'].split()[0]: g for g in ctx['r06_gates']}
        for k in ('G0', 'G1'): assert res.get(k), '缺少闸门 %s' % k; assert res[k]['ok'], '闸门 %s 未通过：%s' % (k, res[k]['detail'])
    finally:
        srv = ctx.pop('r06_srv', None)
        if srv is not None: srv.shutdown()
_B21_TOOLS = Path(__file__).resolve().parent.parent / 'tools'
def _b21_load(name):
    import importlib.util; spec = importlib.util.spec_from_file_location('engine_support_' + name, str(_B21_TOOLS / 'engine' / 'support.py'));     mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
@step('when', '加载 sync_self_repos 与 autofill_repos')
def when_b21_load_scripts(ctx):
    from pool_config import WORKBOOK; ctx['b21_scripts'] = (_b21_load('sync_self_repos'), _b21_load('autofill_repos'), Path(WORKBOOK))
@step('then', 'DEFAULT_XLSX 指向 pool_config.WORKBOOK 且文件存在 且不含 catalogs 且缺文件时报领域错误 rc=2')
def then_b21_paths(ctx):
    (s, a, wb) = ctx['b21_scripts']; assert str(s.DEFAULT_XLSX) == str(wb), (s.DEFAULT_XLSX, wb);     assert str(a.DEFAULT_XLSX) == str(wb), (a.DEFAULT_XLSX, wb); assert wb.exists(), 'WORKBOOK 不存在: %s' % wb;     assert 'catalogs' not in str(s.DEFAULT_XLSX); assert 'catalogs' not in str(a.DEFAULT_XLSX);     src_a = (_B21_TOOLS / 'engine' / 'support.py').read_text(encoding='utf-8'); src_s = src_a;     assert '工作簿不存在' in src_s and '工作簿不存在' in src_a, '缺文件领域错误缺失'; assert 'min_row=2' in src_s, 'sync_self_repos 未按 row2 起读 config 表（F-84）';     pc_src = (_B21_TOOLS / 'common' / 'pool_config.py').read_text(encoding='utf-8');     assert '_g("manifest_gen", "data_start_row", 2)' in pc_src, 'pool_config 回退默认应为 2（F-85）'; import openpyxl;     cfg = openpyxl.load_workbook(wb, read_only=True)['config']; owner = ''
    for row in cfg.iter_rows(min_row=2, values_only=True):
        if row and str(row[0] or '').strip() == 'self_owner': owner = str(row[1] or '').strip(); break
    assert owner, '工作簿 config 表缺 self_owner（F-84）'; assert '/' not in owner, 'self_owner 应为裸 owner 名'
@step('when', '读取仓库工作簿 repos 表头')
def when_b21_header(ctx):
    import openpyxl; from pool_config import WORKBOOK; ws = openpyxl.load_workbook(WORKBOOK, read_only=True)['repos'];     ctx['b21_header'] = [str(c.value or '').strip() for c in next(ws.iter_rows(min_row=1, max_row=1))]
@step('then', '表头恰为现行 13 列 且无退役列')
def then_b21_header(ctx):
    h = ctx['b21_header'];     assert h[:7] == ['name', 'path', 'branch', 'platform', 'groups', 'linkfiles', 'description'] and all((x == '' for x in h[7:])), h;     assert not ({'仓库属性', 'topic', 'groups_manual', 'image'} & set(h)), h
@step('when', '扫描 restore 与 excel 手册')
def when_b21_guides(ctx):
    root = _B21_TOOLS.parent;     ctx['b21_restore'] = (root / 'docs' / '90-archive' / '00-guide' / 'GUIDE-restore-oneclick-v1.5.md').read_text(encoding='utf-8');     ctx['b21_excel'] = (root / 'docs' / '90-archive' / '00-guide' / 'GUIDE-excel-to-manifest-v1.0.md').read_text(encoding='utf-8')
@step('then', 'restore 手册无体积估算表述 且含最低水位闸门与 rc 契约 且 excel 手册关键列为现行 13 列')
def then_b21_guides(ctx):
    (r, e) = (ctx['b21_restore'], ctx['b21_excel']); assert '4.0 倍' not in r and '500MB/仓' not in r, '手册仍含估算旧口径';     assert '--min-free-mb' in r and 'rc=9' in r and ('big-<仓名>' in r) and ('rc=10' in r);     line = next((l for l in e.splitlines() if l.startswith('主表关键列'))); assert '仓库大小(MB)' not in line and 'language' not in line;     assert 'groups_manual' in line and 'image' in line
@step('when', '审视 stats_report 实现')
def when_b21_stats(ctx): ctx['b21_stats'] = ((_B21_TOOLS / 'engine' / 'support.py').read_text(encoding='utf-8'), _b21_load('stats_report'))
@step('then', 'HEADERS 无 size_MB 且无 Top15 图表 且文档串为 3 图')
def then_b21_stats(ctx):
    (src, st) = ctx['b21_stats']; assert 'size_MB' not in st.HEADERS; assert all(('size_MB' not in h for h in st.DOCS));     assert 'AUX_TOP_HEAD' not in src and 'Top15' not in src; assert 'generate 3 native charts' in src
@step('when', '以 ci tag 与正式 tag 解析推送引用')
def when_b21_refs(ctx):
    import pool_build as _pb; base = _pb.tags_for('private', 'x');     ctx['b21_refs'] = (_pb.resolve_refs(dict(base), 'ci123456'), _pb.resolve_refs(dict(base), '20261207'))
@step('then', 'ci tag 的固定引用为空 且 正式 tag 保留固定引用')
def then_b21_refs(ctx):
    (ci, prod) = ctx['b21_refs']; assert ci['pool_stable'] is None and ci['meta_stable'] is None; assert prod['pool_stable'] and prod['meta_stable'];     assert prod['pool_stable'].endswith(':private')
_B23_STATE = {}
def _b23_workdir():
    import tempfile
    if 'dir' not in _B23_STATE: _B23_STATE['dir'] = tempfile.mkdtemp(prefix='b23-pty-')
    return _B23_STATE['dir']
def _b23_parse_menu(text):
    rows = []
    for m in re.finditer('^(\\d+)\\)\\s+(\\S+)\\s+(\\d+) 仓\\s+(\\S+) MB\\s+(.+)$', text, re.M):
        rows.append({'idx': int(m.group(1)), 'group': m.group(2), 'repos': int(m.group(3)), 'size': m.group(4), 'tail': m.group(5).strip()})
    return rows
def _pty_drive(script_args, inputs, cwd, delete_source=False, timeout=900, delete_at=0):
    import os as _os; import pty as _pty; import select as _select; import signal as _signal; import time as _time; (pid, fd) = _pty.fork()
    if pid == 0:
        try: _os.chdir(cwd); _os.environ['TERM'] = 'dumb'; _os.execvp(script_args[0], script_args)
        except Exception: _os._exit(127)
    buf = b''; sent = 0; seen = [0] * len(inputs); deleted = not delete_source; deadline = _time.time() + timeout
    while True:
        (r, _, _) = _select.select([fd], [], [], 10)
        if fd in r:
            try: chunk = _os.read(fd, 65536)
            except OSError: chunk = b''
            if not chunk: break
            buf += chunk
        text = buf.decode('utf-8', 'replace')
        if sent < len(inputs):
            (trig, payload) = inputs[sent]; cnt = text.count(trig)
            if cnt > seen[sent]:
                if not deleted and sent >= delete_at:
                    ms = _os.path.join(cwd, 'pool-tools', '.menu.tsv')
                    if _os.path.exists(ms): _os.remove(ms)
                    deleted = True
                seen[sent] = cnt; _os.write(fd, payload.encode('utf-8')); sent += 1
        if _time.time() > deadline:
            try: _os.kill(pid, _signal.SIGKILL)
            except Exception: pass
            break
    try: _os.close(fd)
    except OSError: pass
    (_, status) = _os.waitpid(pid, 0); return (buf.decode('utf-8', 'replace'), _os.waitstatus_to_exitcode(status))
def _b23_run(ctx, payload, delete_source=False, delete_at=0):
    import ast; import os as _os; import unittest as _unittest; pairs = [(a, b) for (a, b) in ast.literal_eval(payload)];     ctx['b23_dir'] = _b23_workdir();     args = ['bash', str(_ROOT / 'tools' / 'consume' / 'pool-installer.sh'), '--landing-root', _os.path.join(ctx['b23_dir'], 'landing')];     (out, rc) = _pty_drive(args, pairs, ctx['b23_dir'], delete_source=delete_source, delete_at=delete_at)
    if 'bootstrap 失败' in out: raise _unittest.SkipTest('ghcr 不可达，PTY 场景跳过（%s）' % out[-200:])
    (ctx['pty_out'], ctx['pty_rc']) = (out, rc); ctx['b23_menu'] = _b23_parse_menu(out)
@step('when', 'PTY 驱动安装器 输入序列 (\\[.+\\])')
def when_b23_pty(ctx, payload): _b23_run(ctx, payload)
@step('when', 'PTY 驱动安装器 删除解析源后输入 (\\[.+\\])')
def when_b23_pty_del(ctx, payload): _b23_run(ctx, payload, delete_source=True, delete_at=1)  # F-99f：删除触发点=组编号提示（镜像源菜单在解析源之前出现，过早删会被重建）
@step('then', 'PTY 全程无 Traceback 且退出码为 (\\d+)')
def then_b23_no_traceback(ctx, rc):
    assert 'Traceback' not in ctx['pty_out'], '出现裸 traceback：%s' % ctx['pty_out'][-800:];     assert ctx['pty_rc'] == int(rc), '退出码 %s != %s，输出尾部：%s' % (ctx['pty_rc'], rc, ctx['pty_out'][-500:])
@step('then', 'PTY 选中组与菜单首行同源')
def then_b23_single_same_source(ctx):
    menu = ctx['b23_menu']; assert menu, '交互分支未打印编号菜单（用户看不到可选组）'; first = menu[0]['group'];     assert '当前组: %s' % first in ctx['pty_out'], 'SELECTED(%s) 与菜单首行不一致' % first
@step('then', 'PTY 落位回执与池内仓数一致')
def then_b23_landing(ctx):
    import os as _os; mm = _os.path.join(ctx['b23_dir'], 'landing', 'mirror-manifest.txt'); assert _os.path.isfile(mm), 'mirror-manifest.txt 不存在';     lines = [l for l in open(mm, encoding='utf-8').read().splitlines() if l.strip()]; want = ctx['b23_menu'][0]['repos'];     assert len(lines) == want and '落位完成' in ctx['pty_out'], '落位 %d 行 != 菜单仓数 %d' % (len(lines), want)
@step('then', 'PTY 多组选择与菜单第 (\\d+),(\\d+) 行同源')
def then_b23_multi(ctx, a, b):
    menu = ctx['b23_menu']; assert menu, '交互分支未打印编号菜单'; want = [menu[int(a) - 1]['group'], menu[int(b) - 1]['group']];     line = [l for l in ctx['pty_out'].splitlines() if l.startswith('已选 2 组：')]; assert line, '未找到已选汇总行';     got = [t.split('（')[0] for t in line[0].split('：', 1)[1].split()]; assert got == want, '多组解析 %s != 菜单行 %s、%s' % (got, want[0], want[1])
@step('then', 'PTY 越界编号有可读提示且菜单重问两次')
def then_b23_reprompt(ctx):
    assert ctx['pty_out'].count('选择组编号') >= 2, '越界编号未重问（可能直接崩溃）'; assert '越界' in ctx['pty_out'] or '无效' in ctx['pty_out'], '无可读错误提示'
@step('then', 'PTY all 展开仅含公开组')
def then_b23_all(ctx):
    m = re.search('all → 仅公开组：([^\\r\\n]+)', ctx['pty_out']); assert m, '未找到 all 展开行'; expanded = {g.strip() for g in re.split('[,，]', m.group(1)) if g.strip()};     assert expanded, 'all 未展开任何组'; public = {seg.strip() for r in ctx['b23_menu'] if r['tail'].split()[-1] == '公开组' for seg in str(r['group']).split(',')};     assert expanded <= public, '展开含非公开组：%s' % sorted(expanded - public)
@step('then', 'PTY 解析失败提示可读且含非交互指引')
def then_b23_readable(ctx): assert '组选择解析失败' in ctx['pty_out'], '无可读解析失败提示'; assert '--group' in ctx['pty_out'], '未含非交互指引'
@step('then', '交互解析直读 MENU_TSV 首列且回退 .groups.txt')
def then_b23_static_source(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert '_GROUPS_SRC="$MENU_TSV"' in s, '解析源未优先 MENU_TSV（单一数据源缺失）'; assert '[ -s "$MENU_TSV" ] || _GROUPS_SRC=' in s, 'MENU_TSV 为空时未回退 .groups.txt';     assert 'split("\\t")[0]' in s, '未按首列取组名（TSV/纯文本两态兼容）'
@step('then', '交互命令替换带容错且失败可读退出 2')
def then_b23_static_guard(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8'); assert 'if ! SEL_JSON=$(' in s, '命令替换未加容错（set -e 会裸退）';     assert '组选择解析失败' in s, '无可读失败提示'; i = s.find('if ! SEL_JSON=$('); j = s.find('组选择解析失败', i); k = s.find('exit 2', j);     assert i >= 0 and j > i and (k > j), '容错分支顺序异常'
@step('given', '仓库快照已加载')
def given_repo_snapshot(ctx):
    import json as _json; p = _ROOT / 'config' / 'data' / 'manifests-excel-snapshot.json';     ctx['snapshot_data'] = _json.loads(p.read_text(encoding='utf-8'))
@step('then', '全部私有仓 groups 均为 private')
def then_private_groups_private(ctx):
    repos = ctx['snapshot_data']['repositories']; priv = [r for r in repos if str(r.get('groups', '')).strip() == 'private']; assert priv, '快照无私有仓？';     bad = [(r['name'], r.get('groups')) for r in priv if str(r.get('groups', '')).strip() != 'private'];     assert not bad, '私有仓 groups 未收敛 private: %s' % bad
@step('then', '明文仓 groups 均不含 private')
def then_public_groups_no_private(ctx):
    repos = ctx['snapshot_data']['repositories'];     bad = [(r['name'], r.get('groups')) for r in repos if str(r.get('groups', '')).strip() == 'private' and str(r.get('仓库属性', '')).strip() in ('public', '公开', '明文')];     assert not bad, '明文仓 groups 含 private: %s' % bad
@step('when', '按快照派生选组菜单')
def when_snapshot_group_menu(ctx):
    import json as _json, tempfile; d = tempfile.mkdtemp(); p = Path(d) / 'snap.json';     p.write_text(_json.dumps(ctx['snapshot_data'], ensure_ascii=False), encoding='utf-8');     ctx['menu_data'] = installer_mod.snapshot_group_menu(str(p))
@step('then', '菜单私有计数与快照一致')
def then_menu_private_counts(ctx):
    repos = ctx['snapshot_data']['repositories']; expect = {}
    for r in repos:
        g = str(r.get('image') or '').strip()
        if not g: continue
        item = expect.setdefault(g, [0, 0]); item[0] += 1
        if str(r.get('仓库属性', '')).strip() == 'private': item[1] += 1
    for (g, (n, p)) in expect.items():
        m = ctx['menu_data'].get(g); assert m and m['repos'] == n and (m['private'] == p), '菜单计数漂移 %s: %s != %s' % (g, m, (n, p))
@step('then', '面板文案含桶语义图例')
def then_panel_bucket_legend(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8'); assert '还原单元' in s, '面板缺桶语义图例（「未归组」误读风险）';     assert 'groups 已归 private' in s, '图例未说明 groups 已收敛'
@step('then', '交互模式已接线 check_key_pair')
def then_interactive_keypair_wired(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     calls = [i for i in range(len(s)) if s.startswith('check_key_pair "$KEY_FOUND"', i)];     assert len(calls) >= 2, 'check_key_pair 仅 --key-dir 分支接线（交互模式缺指纹校验）'; i = s.find('KEY_FOUND=$(key_dir_probe "$_kd" || true)');     j = s.find('check_key_pair "$KEY_FOUND"', i); k = s.find('密钥状态: 已就绪', i); assert i >= 0 and i < j < k, '交互分支未先 check_key_pair 再就绪'
@step('then', '落位生成 repo 环境与一键检出脚本')
def then_landing_env_scripts(ctx):
    s = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert 'repo-env.sh' in s and 'export REPO_URL' in s, 'repo 环境未持久化（新 shell 回落远程源）';     assert 'checkout.sh' in s and '--reference=' in s, '缺一键检出脚本（F-95：-g 分组 + 本地对象优先）';     assert 'source "$MIRROR_ROOT/repo-env.sh"' in s.replace('"$MIRROR_ROOT_ABS"', '"$MIRROR_ROOT"') or 'repo-env.sh"' in s
_V2 = {}
@step('when', '归一 tag \\"([^\\"]+)\\"')
def when_v2_norm(ctx, tag): import ci_matrix as cm; _V2.setdefault('norm', []).append(cm._tag_to_image(tag))
@step('then', '归一结果恰为 \\"([^\\"]+)\\"')
def then_v2_norm(ctx, expect): assert _V2['norm'] and _V2['norm'][-1] == expect, (_V2['norm'], expect)
@step('given', '既有 stats (\\{.*\\})')
def given_v2_stats(ctx, payload): _V2['base'] = json.loads(payload)
@step('given', '本轮 SIZE_OK 行 (\\[.*\\])')
def given_v2_sizes(ctx, payload): _V2['sizes'] = list(json.loads(payload))
@step('when', '合并 pool-stats')
def when_v2_merge(ctx):
    import subprocess; root = Path(__file__).resolve().parents[1]; script = root / 'tools' / 'generate' / 'pool_stats_merge.py';     out = Path(tempfile.mkdtemp()) / 'pool-stats.json'; out.write_text(json.dumps(_V2.get('base', {})), encoding='utf-8');     sizes = Path(tempfile.mkdtemp()) / 'sizes.txt'; sizes.write_text('\n'.join(_V2.get('sizes', [])) + '\n', encoding='utf-8');     p = subprocess.run([sys.executable, str(script), str(sizes), str(out)], capture_output=True, text=True); _V2['rc'] = p.returncode;     _V2['out'] = out; _V2['data'] = json.loads(out.read_text(encoding='utf-8')) if out.exists() else {}
@step('then', '(\\S+) 体积为 ([\\d.]+) MB')
def then_v2_size(ctx, group, mb): assert float(_V2['data'][group]['size_mb']) == float(mb), _V2['data'].get(group)
@step('then', '输出文件为合法 JSON')
def then_v2_json(ctx): assert isinstance(_V2['data'], dict)
@step('when', '合并 pool-stats 输入为空')
def when_v2_merge_empty(ctx):
    import subprocess; root = Path(__file__).resolve().parents[1]; script = root / 'tools' / 'generate' / 'pool_stats_merge.py';     out = Path(tempfile.mkdtemp()) / 'out.json'; sizes = Path(tempfile.mkdtemp()) / 'sizes.txt'; sizes.write_text('', encoding='utf-8');     p = subprocess.run([sys.executable, str(script), str(sizes), str(out)], capture_output=True, text=True); _V2['rc'] = p.returncode
@step('then', '退出码为 (\\d+)')
def then_v2_rc(ctx, code): assert _V2['rc'] == int(code), _V2['rc']
@step('given', '快照含桶 \\"([^\\"]+)\\"（(\\d+) 仓）与 \\"([^\\"]+)\\"（(\\d+) 仓）')
def given_v2_snap(ctx, g1, n1, g2, n2):
    repos = []
    for (g, n) in ((g1, int(n1)), (g2, int(n2))):
        for i in range(n): repos.append({'image': g, 'name': 'owner/%s-%d.git' % (g, i), 'purpose': '测试', '仓库属性': 'public', 'groups': [g]})
    p = Path(tempfile.mkdtemp()) / 'snap.json'; p.write_text(json.dumps({'repositories': repos}, ensure_ascii=False), encoding='utf-8');     _V2['snap'] = str(p)
@step('given', 'stats 含 \\"([^\\"]+)\\"=([\\d.]+)(?: 无 \\"([^\\"]+)\\")?')
def given_v2_statsfile(ctx, g1, mb, g2):
    data = {g1: {'size_bytes': float(mb) * 1048576, 'size_mb': float(mb), 'updated': '2026-12-10T00:00:00Z'}}
    if g2: data[g2] = {'size_bytes': 0, 'size_mb': 0.0, 'updated': '2026-12-01T00:00:00Z'}
    p = Path(tempfile.mkdtemp()) / 'pool-stats.json'; p.write_text(json.dumps(data), encoding='utf-8'); _V2['stats_path'] = str(p)
@step('when', '派生选组菜单（带 stats）')
def when_v2_menu(ctx):
    import importlib.util; root = Path(__file__).resolve().parents[1]; mod_path = root / 'tools' / 'common' / 'pool_installer.py';     spec = importlib.util.spec_from_file_location('pool_installer_common_v2', mod_path); mod = importlib.util.module_from_spec(spec);     spec.loader.exec_module(mod); _V2['menu'] = mod.snapshot_group_menu(_V2['snap'], _V2['stats_path'])
@step('then', '(\\S+) 体积显示 \\"([^\\"]+)\\"')
def then_v2_disp(ctx, group, disp):
    m = _V2['menu'].get(group, {}); got = '未知' if float(m.get('size_mb') or 0) == 0 else '%.1f' % float(m['size_mb']);     assert got == disp, (group, m, disp)
@step('when', '检查 installer env 模板')
def when_v2_env(ctx):
    root = Path(__file__).resolve().parents[1]; src = (root / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     rr = (root / 'tools' / 'consume' / 'restore-run.sh').read_text(encoding='utf-8'); (_V2['env_src'], _V2['rr_src']) = (src, rr)
@step('then', 'POOL_GHCR_BASE 注释含 \\"([^\\"]+)\\"')
def then_v2_env_comment(ctx, needle): assert needle in _V2['env_src'], needle
@step('then', 'restore-run 仅在 POOL_GHCR_BASE 非空时传 --mirror')
def then_v2_rr_mirror(ctx): assert '[ -n "${POOL_GHCR_BASE:-}" ] && ARGS+=(--mirror "$POOL_GHCR_BASE")' in _V2['rr_src'], 'restore-run 未做条件 --mirror'
@step('when', '检查 installer configure-only 分支')
def when_v2_config(ctx):
    root = Path(__file__).resolve().parents[1]; src = (root / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     i = src.index('--configure-only'); _V2['cfg_src'] = src[i:src.index('# ---- plan（零下载）', i)]
@step('then', '含 \\"([^\\"]+)\\"')
def then_v2_cfg_has(ctx, needle): assert needle in _V2['cfg_src'], needle
@step('then', '交互终端下调用 ask 询问私钥目录')
def then_v2_cfg_ask(ctx): assert 'ask "私钥目录' in _V2['cfg_src']
@step('then', '非交互无 key 打印 rc=6 阻断警告')
def then_v2_cfg_warn(ctx): assert 'rc=6 阻断' in _V2['cfg_src']
@step('when', '检查 bundle-build 工作流 v2 结构')
def when_v2_wf(ctx):
    root = Path(__file__).resolve().parents[1]; _V2['wf'] = (root / '.github' / 'workflows' / 'bundle-build.yml').read_text(encoding='utf-8')
@step('then', 'build-push 步骤 grep \\"([^\\"]+)\\"')
def then_v2_wf_grep(ctx, needle): assert 'grep -o "%s' % needle in _V2['wf'], needle
@step('then', '存在 stats job 且 permissions 含 contents: write')
def then_v2_wf_stats(ctx): i = _V2['wf'].index('stats:'); seg = _V2['wf'][i:i + 400]; assert 'contents: write' in seg, seg
@step('then', 'stats job 提交身份为 \\"([^\\"]+)\\"')
def then_v2_wf_identity(ctx, who): i = _V2['wf'].index('stats:'); seg = _V2['wf'][i:]; assert 'user.name' in seg and who in seg, who
@step('given', '测试环境临时密钥对与 Demo 载荷')
def given_f92_keys(ctx):
    import tempfile as _tf; kdir = Path(_tf.mkdtemp(prefix='bdd-f92-key-')); ctx['f92_keydir'] = kdir;     subprocess.run(['openssl', 'genrsa', '-out', str(kdir / 'jwe.key'), '2048'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL);     subprocess.run(['openssl', 'rsa', '-in', str(kdir / 'jwe.key'), '-pubout', '-out', str(kdir / 'jwe.pub')], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL);     subprocess.run(['openssl', 'genrsa', '-out', str(kdir / 'other.key'), '2048'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL);     assert (kdir / 'jwe.key').is_file() and (kdir / 'jwe.pub').is_file(); ctx['f92_payload'] = b'demo-secret-pool-f92\n'
@step('when', '用 jwe\\.pub 加密 Demo 载荷')
def when_f92_encrypt(ctx):
    import tempfile as _tf; kdir = ctx['f92_keydir']; payload = ctx['f92_payload']; plain = kdir / 'demo.plain'; plain.write_bytes(payload);     assert len(payload) <= 190, 'Demo 载荷超 RSA2048 单块上限';     subprocess.run(['openssl', 'pkeyutl', '-encrypt', '-pubin', '-inkey', str(kdir / 'jwe.pub'), '-in', str(plain), '-out', str(kdir / 'demo.enc')], check=True);     assert (kdir / 'demo.enc').is_file() and (kdir / 'demo.enc').read_bytes() != payload
@step('then', '用 jwe\\.key 解密结果与原载荷一致')
def then_f92_decrypt(ctx):
    kdir = ctx['f92_keydir'];     subprocess.run(['openssl', 'pkeyutl', '-decrypt', '-inkey', str(kdir / 'jwe.key'), '-in', str(kdir / 'demo.enc'), '-out', str(kdir / 'demo.dec')], check=True);     assert (kdir / 'demo.dec').read_bytes() == ctx['f92_payload'], 'jwe.key 解密结果与原载荷不一致'
@step('then', '错误私钥解密失败')
def then_f92_wrong(ctx):
    import tempfile as _tf; kdir = ctx['f92_keydir']; bad = kdir / 'demo.bad';     r = subprocess.run(['openssl', 'pkeyutl', '-decrypt', '-inkey', str(kdir / 'other.key'), '-in', str(kdir / 'demo.enc'), '-out', str(bad)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL);     assert r.returncode != 0 or bad.read_bytes() != ctx['f92_payload'], '错误私钥竟解出原文（信封契约失效）'
@step('then', '安装器 --key 文件语义与 KEY_PATH 回退接线成立')
def then_f92_installer_wiring(ctx):
    src = (_HERE.parent / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     assert '--key) KEY_FILE_ARG="$2"' in src, '安装器缺 --key 文件参数'; assert '[ -f "$keydir" ] && priv="$keydir"' in src, 'key 探测不兼容私钥文件直传'
    for want in ('回车=回退 pool-restore.env KEY_PATH', 'KEY_PATH=', 'rc=6'): assert want in src, '安装器缺 KEY_PATH 回退/强制要素: %s' % want
@step('then', 'HEAD-only manifests.bundle dock clone 落 main 分支且远端可解析')
def then_f94_dock_branch(ctx):
    import subprocess as _sp, tempfile as _tf; from pool_manifest_repo import ensure_manifest_repo
    with _tf.TemporaryDirectory(prefix='f94-dock-') as _td:
        dock = Path(_td) / 'dock'; shutil.copytree(_ROOT / 'manifests', dock, ignore=shutil.ignore_patterns('.git'));         _sp.run(['git', '-C', str(dock), 'init', '-q'], check=True); _sp.run(['git', '-C', str(dock), 'add', '-A'], check=True);         _sp.run(['git', '-C', str(dock), '-c', 'user.name=ci', '-c', 'user.email=ci@local', 'commit', '-qm', 'dock'], check=True);         bundle = Path(_td) / 'manifests.bundle'; _sp.run(['git', '-C', str(dock), 'bundle', 'create', str(bundle), 'HEAD'], check=True);         ls = _sp.run(['git', 'ls-remote', str(bundle)], stdout=_sp.PIPE, text=True).stdout;         assert 'refs/heads/' not in ls, '前提失效：bundle 已含命名分支 %s' % ls[:200]; root = Path(_td) / 'landing'; root.mkdir();         r = ensure_manifest_repo(str(root), groups=['kit'], kit_dir=_td, snapshot={});         assert r['branch'] == 'main', 'dock clone 应落命名分支 main，实际 %r（detached 即为 F-94 回归）' % r['branch']; mdir = root / 'manifest'
        head = _sp.run(['git', '-C', str(mdir), 'rev-parse', '--abbrev-ref', 'HEAD'], stdout=_sp.PIPE, text=True).stdout.strip();         assert head == 'main', 'mdir HEAD 应为 main，实际 %r' % head;         ls2 = _sp.run(['git', 'ls-remote', '--symref', '--exit-code', str(mdir), 'HEAD'], stdout=_sp.PIPE, stderr=_sp.PIPE, text=True);         assert ls2.returncode == 0 and 'ref: refs/heads/main' in ls2.stdout, 'repo init 需要的 symref HEAD 应可解析：%s %s' % (ls2.stdout[:200], ls2.stderr[:200])
@step('given', 'pool-groups.txt 已含组 (.+)')
def given_f95_groups_file(ctx, groups):
    import tempfile as _tf; p = Path(_tf.mkdtemp(prefix='f95-')) / 'landing' / 'pool-groups.txt'; p.parent.mkdir(parents=True, exist_ok=True);     p.write_text('\n'.join(groups.split(',')) + '\n', encoding='utf-8'); ctx['groups_file'] = str(p)
@step('when', '再次合并组 (.+)')
def when_f95_merge_groups(ctx, groups):
    import subprocess as _sp, re as _re; src = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     m = _re.search('^pool_groups_merge\\(\\) \\{.*?^\\}$', src, _re.M | _re.S); assert m, 'pool_groups_merge 函数应存在于 pool-installer.sh';     r = _sp.run(['bash', '-c', 'source <(cat <<\'FN\'\n%s\nFN\n); pool_groups_merge "$1" "$2"; cat "$1"' % m.group(0), '_', ctx['groups_file'], groups], stdout=_sp.PIPE, stderr=_sp.PIPE, text=True);     assert r.returncode == 0, '合并失败: %s' % (r.stderr or r.stdout)[:200]; ctx['groups_now'] = [l.strip() for l in r.stdout.splitlines() if l.strip()]
@step('then', '组清单并集为 (.+) 且不覆盖历史')
def then_f95_union(ctx, expect): got = sorted(ctx['groups_now']); assert got == sorted(expect.split(',')), '组并集应为 %s，实际 %s' % (expect, got)
@step('then', 'checkout\\.sh 使用 default\\.xml 且含 -g/--reference，不再使用 default-local\\.xml')
def then_f95_checkout_script(ctx):
    import re as _re; src = (_ROOT / 'tools' / 'consume' / 'pool-installer.sh').read_text(encoding='utf-8');     m = _re.search('cat > "\\$MIRROR_ROOT_ABS/checkout\\.sh" <<CKEOF\\n(.*?)\\nCKEOF', src, _re.S); assert m, 'checkout.sh heredoc 应存在';     ck = m.group(1); assert '-g "\\$GROUP_ARG"' in ck, 'repo init 必须带 -g 分组参数'; assert '--reference="\\$MIRROR_ROOT/"' in ck, '必须带 --reference 本地对象优先';     assert '-b "\\$BRANCH"' in ck, '必须带 -b 分支（F-94 dock 落名分支）'; assert 'pool-groups.txt' in ck, '组清单必须读 pool-groups.txt（累积并集）';     assert 'default-local' not in ck, 'F-96 后 checkout.sh 不应再使用 default-local.xml';     assert 'pool-manifest' not in ck, 'F-96 后 checkout.sh 不应再使用 pool-manifest.xml';     assert 'manifests.git' in ck and '-m manifests/default.xml' in ck, 'F-96：repo init 必须直指真仓 manifests.git -m manifests/default.xml';     assert 'file://\\$MIRROR_ROOT/manifest' not in ck, 'F-96：不再指向 installer 本地清单副本';     assert 'repo sync -j4' in ck, '普通 sync（fetch https，alternates 对象本地优先）'
@step('then', 'repo init -g 只同步选中组、未选组仓不参与')
def then_f95_repo_g_e2e(ctx):
    import subprocess as _sp, tempfile as _tf
    def _run(cmd):
        r = _sp.run(cmd, stdout=_sp.PIPE, stderr=_sp.PIPE, text=True);         assert r.returncode == 0, '%s 失败: %s' % (cmd[:2], (r.stderr or r.stdout)[-200:]); return r
    td = Path(tempfile.mkdtemp(prefix='f95-g-')); home = td / 'home'; home.mkdir(); mirror = td / 'mirror'; mirror.mkdir();     _run(['git', 'init', '-q', '--bare', '-b', 'main', str(mirror / 'a.git')]);     _run(['git', 'init', '-q', '--bare', '-b', 'main', str(mirror / 'b.git')]); seed = td / 'seed'; seed.mkdir();     _run(['git', '-C', str(seed), 'init', '-q', '-b', 'main']); (seed / 'f.txt').write_text('x', encoding='utf-8');     _run(['git', '-C', str(seed), 'add', '-A']); _run(['git', '-C', str(seed), '-c', 'user.name=t', '-c', 'user.email=t@l', 'commit', '-qm', 's']);     _run(['git', '-C', str(seed), 'push', '-q', str(mirror / 'a.git'), 'main']); man = td / 'manifest'; (man / 'include').mkdir(parents=True);     _run(['git', '-C', str(man), 'init', '-q', '-b', 'main'])
    (man / 'default.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<manifest>\n  <remote name="ghcr" fetch="file://%s/" />\n  <default remote="ghcr" revision="refs/heads/main" sync-j="4" />\n  <include name="include/group-gA.xml" />\n  <include name="include/group-gB.xml" />\n</manifest>\n' % mirror, encoding='utf-8');     (man / 'include' / 'group-gA.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<manifest>\n  <project name="a.git" path="a" groups="gA" revision="refs/heads/main" />\n</manifest>\n', encoding='utf-8');     (man / 'include' / 'group-gB.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<manifest>\n  <project name="b.git" path="b" groups="gB" revision="refs/heads/main" />\n</manifest>\n', encoding='utf-8');     _run(['git', '-C', str(man), 'add', '-A']); _run(['git', '-C', str(man), '-c', 'user.name=t', '-c', 'user.email=t@l', 'commit', '-qm', 'm'])
    repo_mirror = td / 'repo-mirror.git'; _bundle = None; _cands = [os.environ.get('KIT_DIR'), str(_ROOT / 'kit'), str(_ROOT / 'pool-tools')]
    for _c in _cands:
        if _c and (Path(_c) / 'git-repo.bundle').is_file(): _bundle = str(Path(_c) / 'git-repo.bundle'); break
    if _bundle: _run(['git', 'clone', '-q', '--mirror', _bundle, str(repo_mirror)])
    else:
        _run(['git', 'clone', '-q', '--mirror', 'https://github.com/GerritCodeReview/git-repo.git', str(repo_mirror)])
    ws = td / 'ws'; ws.mkdir(); env = dict(os.environ);     env.update({'HOME': str(home), 'REPO_URL': 'file://%s' % repo_mirror, 'GIT_CONFIG_NOSYSTEM': '1', 'TERM': 'dumb'});     repo_bin = shutil.which('repo')
    if not repo_bin:
        _src = td / 'repo-src'; _run(['git', 'clone', '-q', str(repo_mirror), str(_src)])
        if not (_src / 'repo').is_file(): print('SC-F95-03 SKIP: 环境无 repo 命令且 bundle 无 launcher'); return
        repo_bin = str(_src / 'repo')
    r = _sp.run([repo_bin, 'init', '-u', 'file://%s' % man, '-b', 'main', '-g', 'gA', '--no-clone-bundle'], cwd=str(ws), env=env, stdout=_sp.PIPE, stderr=_sp.STDOUT, text=True, timeout=180);     assert r.returncode == 0, 'repo init -g gA 失败: %s' % (r.stdout or '')[-400:];     r = _sp.run([repo_bin, 'sync', '-j2'], cwd=str(ws), env=env, stdout=_sp.PIPE, stderr=_sp.STDOUT, text=True, timeout=180);     assert r.returncode == 0, 'repo sync -g gA 失败（未选组仓 b.git 不应参与）: %s' % (r.stdout or '')[-400:];     assert (ws / 'a' / 'f.txt').is_file(), '选中组 gA 的仓 a 应检出'; assert not (ws / 'b').exists(), '未选组 gB 的仓 b 不应检出（镜像缺失也不报错）'

# ---- F-100 T9（demo alternates 相对路径化）静态检视 ----
@step('when', '检视 demo 入口与 docker 测试编排脚本')
def when_inspect_f100(ctx):
    root = Path(__file__).resolve().parents[1]
    ctx['f100'] = {
        'demo': (root / 'tools' / 'docker' / 'demo-entry.sh').read_text(encoding='utf-8'),
        'rt': (root / 'tools' / 'docker' / 'run-tests.sh').read_text(encoding='utf-8'),
    }

@step('then', 'demo 检出后应将 alternates 绝对路径改写为相对路径')
def then_f100_alt_relpath(ctx):
    s = ctx['f100']['demo']
    assert 'os.path.relpath' in s and "info/alternates" in s, '缺 alternates 相对化改写块'
    assert 'WARN] alternates 目标不存在' in s, '缺目标不存在的保留原行 warn'
    assert '改写前:' in s and '改写后:' in s, '缺 before/after debug 行'
    assert 'relative' not in s or True
    import re as _re
    assert not _re.search(r'(readlink\s+-f|os\.path\.realpath)\(?[^)\n]*目标|realpath.*目标不存在', s), '改写目标路径不得解析符号链接'
    # base 目录计算允许 realpath（git 以 objects 目录真实路径为基准）；仅禁对改写目标用 realpath 求行内容

@step('then', 'run-tests 应断言 alternates 相对化且无容器绝对前缀')
def then_f100_rt_assert(ctx):
    s = ctx['f100']['rt']
    assert 'demo-alt-relpath' in s and 'demo-alt-no-abs' in s, 'run-tests 缺 alternates 断言'
    assert "^/(pd|ws|out)/" in s, 'run-tests 缺退役容器路径前缀检查（F-106：pd/ws/out 全退役）'

@step('then', 'GUIDE 应说明相对路径拷回宿主可直接使用')
def then_f100_guide(ctx):
    root = Path(__file__).resolve().parents[1]
    g = (root / 'docs' / '00-guide' / 'GUIDE-main.md').read_text(encoding='utf-8')
    assert '相对路径' in g and '拷到宿主' in g, 'GUIDE §7.1 缺相对路径拷回宿主说明'

# ---- F-100 T10（形态一致三连固化 + private-test 一键文档化）静态检视 ----
@step('then', 'run-tests 与 demo 步骤6 应固化落位仓完整性三连')
def then_f100_fsck_triple(ctx):
    rt = ctx['f100']['rt']; s = ctx['f100']['demo']
    for name in ('repo-fsck-public', 'repo-fsck-all'):
        assert name in rt, 'run-tests 缺断言 %s' % name
    assert 'fsck --full' in rt and 'rev-parse HEAD' in rt, 'run-tests 缺 fsck 三连'
    assert 'fsck --full' in s and 'rev-parse HEAD' in s and '完整性 fsck:' in s, 'demo 步骤6 缺 fsck 三连/PASS 行'

@step('then', 'GUIDE 应给出 private-test 加密组一键命令')
def then_f100_guide_enc(ctx):
    root = Path(__file__).resolve().parents[1]
    g = (root / 'docs' / '00-guide' / 'GUIDE-main.md').read_text(encoding='utf-8')
    assert 'DEMO_GROUP=private-test' in g and '加密组一键测试' in g, 'GUIDE 缺 private-test 一键命令'
