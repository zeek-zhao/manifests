#!/usr/bin/env python3
"""快照-工作簿一致性校验（TSK-033 MS-2，报告 P1-1 BAT3）。

比对 catalogs/manifests-excel-snapshot.json 与当前工作簿导出口径：
条数一致且仓名集合相等；漂移时打印差集并返回非零码。
用法：python3 tools/check_snapshot_sync.py [--snapshot <路径>]
接入：.pre-commit-config.yaml（snapshot-sync-check 钩子）与 ci.yml。
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def _names(data):
    return sorted(r["name"] for r in data["repositories"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--snapshot", default="catalogs/manifests-excel-snapshot.json")
    args = ap.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    snap = json.loads((root / args.snapshot).read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "workbook-now.json"
        subprocess.run(
            [sys.executable, str(root / "tools" / "generate_manifests.py"),
             "--excel", "--export-json", str(out)],
            check=True, stdout=subprocess.DEVNULL)
        now = json.loads(out.read_text(encoding="utf-8"))
    a, b = _names(snap), _names(now)
    if len(a) != len(b) or a != b:
        print("FAIL 快照与工作簿漂移：快照 %d 条 / 工作簿 %d 条" % (len(a), len(b)))
        only_snap = sorted(set(a) - set(b))
        only_now = sorted(set(b) - set(a))
        if only_snap:
            print("  仅快照残留：%s" % only_snap)
        if only_now:
            print("  仅工作簿新增：%s" % only_now)
        return 1
    print("OK 快照与工作簿一致（%d 条，仓名集合相等）" % len(a))
    return 0


if __name__ == "__main__":
    sys.exit(main())
