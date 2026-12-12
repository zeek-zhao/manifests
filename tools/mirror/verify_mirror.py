#!/usr/bin/env python3
"""verify_mirror.py — 校验统一 mirror 树对 manifest_all.xml 的完整性（P3）。

用法:
  python3 verify_mirror.py --xml ~/git-mirror/manifest_all.xml --tree ~/git-mirror [--jobs 16]

校验规则（逐 project）:
  1) <tree>/<name>.git 目录存在
  2) manifest revision（project 级或 default 级）在仓内可达: git rev-parse --verify '<rev>^{commit}'
输出:
  - 控制台 PASS/FAIL 汇总与 FAIL 明细
  - <tree>/verify_mirror_report.txt 报告文件
退出码: 全部 PASS 为 0，否则 1
"""

import argparse
import datetime
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor


def load_projects(xml_path):
    root = ET.parse(xml_path).getroot()
    default_rev = "refs/heads/master"
    d = root.find("default")
    if d is not None and d.get("revision"):
        default_rev = d.get("revision")
    projects = OrderedDict()
    for p in root.findall("project"):
        name = p.get("name")
        rev = p.get("revision") or default_rev
        projects[name] = rev
    return default_rev, projects


def check_one(item, tree):
    name, rev = item
    gitdir = os.path.join(tree, name + ".git")
    if not os.path.isdir(gitdir):
        return (name, rev, False, "missing repo dir")
    r = subprocess.run(
        ["git", "-C", gitdir, "rev-parse", "--verify", "-q", rev + "^{commit}"],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        detail = (r.stderr or "").strip().splitlines()
        return (name, rev, False, "missing ref: " + (detail[0][:100] if detail else rev))
    return (name, rev, True, r.stdout.strip()[:12])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xml", required=True, help="manifest_all.xml 路径")
    ap.add_argument("--tree", required=True, help="统一 mirror 树根（~/git-mirror）")
    ap.add_argument("--jobs", type=int, default=16, help="并发校验数")
    a = ap.parse_args()

    default_rev, projects = load_projects(a.xml)
    print(f"待校验 {len(projects)} 仓（default revision: {default_rev}），树: {a.tree}")

    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        results = list(ex.map(lambda it: check_one(it, a.tree), projects.items()))

    fails = [r for r in results if not r[2]]
    passes = len(results) - len(fails)
    print(f"mirror 校验: {passes}/{len(results)} PASS")
    for name, rev, _ok, msg in fails:
        print(f"  FAIL {name} @ {rev}: {msg}")

    report = os.path.join(a.tree, "verify_mirror_report.txt")
    with open(report, "w", encoding="utf-8") as f:
        f.write(f"# mirror 树校验报告\n")
        f.write(f"- 时间: {datetime.datetime.now().isoformat()}\n")
        f.write(f"- XML: {a.xml}\n")
        f.write(f"- 树: {a.tree}\n")
        f.write(f"- default revision: {default_rev}\n")
        f.write(f"- 结果: {passes}/{len(results)} PASS\n\n")
        f.write("## 明细\n")
        for name, rev, ok, msg in results:
            f.write(f"{'PASS' if ok else 'FAIL'}\t{name}\t{rev}\t{msg}\n")
    print(f"报告: {report}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()