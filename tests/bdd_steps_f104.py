"""F-104：ghcr 版本 tag 清理策略（浮标 + 最新 1 个时间戳）步骤。"""
import json
import re
from pathlib import Path

import bdd_runner

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / 'tools' / 'docker' / 'pool-tag-cleanup.sh'


def _plan(versions, typ, keep):
    """镜像 pool-tag-cleanup.sh 内嵌 python 的分类逻辑（同口径重实现便于无网测试）。"""
    rows = []
    for v in versions:
        all_tags = v.get('tags') or []
        tags = [t for t in all_tags if re.fullmatch(re.escape(typ) + r'-(\d{12})', t)]
        if not tags:
            continue
        if typ in all_tags:
            continue  # 挂浮标的 version 永不删除
        rows.append((max(tags), v['id'], sorted(tags)))
    rows.sort(reverse=True)
    return [(int(t[len(typ) + 1:]), vid) for t, vid, _ in rows[keep:]]


@bdd_runner.MODULE_STEPS.given('pool-tag-cleanup 脚本已就位且 ghcr version 集合 (.*?) 类型 "([^"]+)" 保留 (\d+)')
def given_f104_versions(ctx, payload, typ, keep):
    assert _SCRIPT.is_file(), 'pool-tag-cleanup.sh 缺失'
    src = _SCRIPT.read_text(encoding='utf-8')
    assert '--apply' in src or '--yes' in src, '缺真删开关'
    assert 'dry' in src.lower(), '缺 dry-run 默认'
    ctx['f104_plan'] = _plan(json.loads(payload), typ, int(keep))


@bdd_runner.MODULE_STEPS.then('可删清单为 "(\\[.*\\])"')
def then_f104_plan(ctx, want):
    got = [[t, v] for t, v in ctx['f104_plan']]
    assert got == json.loads(want), (got, want)
