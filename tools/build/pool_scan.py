#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pool_scan.py — 组镜像池门禁扫描（manifests 适配，DSN-20261128-017-v1.0）。

三道检查（exit 0 通过 / exit 2 拦截）：
  1. ctx 原子性审计：构建目录内不得残留裸 clone 目录（红线 3：明文即删）；
  2. manifest 一致性：pools-manifest.json 条目字段齐全、encrypted 标记与快照一致口径
     （private 仓必须 encrypted=true，否则拦截——与 pool_build push 红线自检互为冗余）；
  3. 敏感文件名扫描：tar 内文件路径命中已知敏感模式（.env/id_rsa/*.pem/credentials…）即拦截。

局限（诚实声明）：tar 内容为 git 对象（zlib 压缩二进制），文本级 token 扫描对 bare tar
无效；深度内容审计依赖消费侧解密后对工作树扫描，属 pool_restore 的下游职责。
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
import argparse
import json
import re
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pool_registry import pure_name  # noqa: E402  （P2-6：命名口径单一事实源）

def split_hits(entries):
    """分层门禁判定（SC-M21-06/07）：entries=[(tar, encrypted, hit_name)]。
    明文层命中=FAIL（公开可解包，无例外）；加密层命中=WARN（JWE 保护，记录不拦）。"""
    fails = ["%s :: %s" % (t, n) for t, enc, n in entries if not enc]
    warns = ["%s :: %s" % (t, n) for t, enc, n in entries if enc]
    return fails, warns


SENSITIVE_NAME_RE = re.compile(
    r"(^|/)(\.env|\.env\.[^/]*|id_rsa|id_ed25519|id_ecdsa|.*\.pem$|.*\.key$|"
    r"credentials|credentials\.json|\.npmrc|\.netrc|\.git-credentials|"
    r".*secret[^/]*\.ya?ml$|secrets?\.(json|txt|ini))$", re.IGNORECASE)


def scan(args):
    ctx = Path(args.ctx)
    if not ctx.is_dir():
        raise RuntimeError("ctx 目录不存在：%s" % ctx)
    failures = []
    # 1. ctx 原子性审计
    clones = [p for p in ctx.rglob("*") if p.is_dir() and ("clone" in p.name or p.name.endswith(".git"))]
    if clones:
        failures.append("ctx 残留裸目录（红线 3）: %s" % [str(c) for c in clones])

    man_path = ctx / "pools-manifest.json"
    if not man_path.is_file():
        raise RuntimeError("缺 pools-manifest.json：%s" % man_path)
    man = json.loads(man_path.read_text(encoding="utf-8"))
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    priv_names = {pure_name(r) for r in snapshot["repositories"]
                  if str(r.get("仓库属性", "")).strip() == "private"}
    required = {"name", "layer_index", "path", "encrypted", "sha256"}
    for m in man["repos"]:
        missing = required - set(m)
        if missing:
            failures.append("manifest 条目 %s 缺字段 %s" % (m.get("name"), sorted(missing)))
        elif m["name"] in priv_names and not m["encrypted"]:
            failures.append("manifest 条目 %s 为 private 仓但 encrypted != true（快照口径）" % m["name"])

    # 3. 敏感文件名扫描（按层加密状态分级：
    #    明文层（public 仓）命中=拦截，无例外——公开可解包；
    #    加密层（private 仓）命中=告警记录——内容受 JWE 层保护，可审计不拦构建）
    tars = sorted((ctx / "pools" / man["group"]).glob("*.tar"))
    if not tars:
        failures.append("组 tar 缺失: %s" % (ctx / "pools" / man["group"]))
    hits = []
    warns = []
    enc_by_name = {m["name"]: bool(m.get("encrypted")) for m in man["repos"]}
    entries = []
    for t in tars:
        encrypted = enc_by_name.get(t.stem, False)
        with tarfile.open(t) as tf:
            for name in tf.getnames():
                if SENSITIVE_NAME_RE.search(name):
                    entries.append((t.name, encrypted, name))
    hits_raw, warns_raw = split_hits(entries)
    hits.extend(hits_raw)
    warns.extend("%s（加密层内，记录不拦截）" % w for w in warns_raw)
    if hits:
        failures.append("敏感文件名命中（明文层）:\n  " + "\n  ".join(hits[:20]))
    if warns:
        print("POOL_SCAN_WARN 敏感文件名（加密层内，已记录）:")
        print("  " + "\n  ".join(warns[:20]))

    if failures:
        print("POOL_SCAN_FAIL")
        for f in failures:
            print("  - %s" % f)
        return 2
    print("POOL_SCAN_OK（%d 仓 / %d tar / 审计通过）" % (len(man["repos"]), len(tars)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--ctx", required=True, help="构建目录（out/pool/<group>）")
    p.add_argument("--snapshot", default="config/data/manifests-excel-snapshot.json")
    args = p.parse_args(argv)
    sys.exit(scan(args))


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print("FATAL: %s" % e, file=sys.stderr)
        sys.exit(2)
