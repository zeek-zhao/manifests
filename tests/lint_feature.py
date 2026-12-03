"""usage: python3 tests/lint_feature.py <feature 文件>  # 校验步骤关键字后必须有空格（D-27）"""
import re
import sys
bad = []
for i, ln in enumerate(open(sys.argv[1], encoding="utf-8"), 1):
    if re.match(r"^    (?:假如|假设|Given|当|When|那么|Then|而且|并且|但是|And|同时)\S", ln):
        bad.append((i, ln.rstrip()))
for i, ln in bad:
    print("L%d 关键字后缺空格: %s" % (i, ln))
sys.exit(1 if bad else 0)
