#!/usr/bin/env python3
"""P2-7：CI 组矩阵与 tag 生成（group-pool.yml plan 步原内联 python 下沉）。

用法：GROUPS=<组列表|空> TAG_IN=<tag|空> python3 tools/ci_matrix.py plan
输出 GitHub Actions output 行：matrix={"group":[...]} / tag=YYYYMMDD
组清单唯一出处：dispatch inputs GROUPS > config/pool-groups.txt > app
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUPS_FILE = ROOT / "config" / "pool-groups.txt"


def parse_groups(text):
    """组文本解析：按行、按逗号，# 注释段忽略，空段丢弃。"""
    return [
        g.strip()
        for line in text.splitlines()
        for g in line.split("#", 1)[0].strip().split(",")
        if g.strip()
    ]


def plan(groups_env, tag_env):
    groups = (groups_env or "").strip() or (
        GROUPS_FILE.read_text(encoding="utf-8").strip() if GROUPS_FILE.is_file() else ""
    ) or "app"
    tag = (tag_env or "").strip() or datetime.now(timezone.utc).strftime("%Y%m%d")
    return {"group": parse_groups(groups)}, tag


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    if cmd != "plan":
        print("用法: ci_matrix.py plan（读取环境变量 GROUPS / TAG_IN）", file=sys.stderr)
        return 2
    matrix, tag = plan(os.environ.get("GROUPS"), os.environ.get("TAG_IN"))
    print("matrix=" + json.dumps(matrix, ensure_ascii=False))
    print("tag=" + tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
