#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
manifest 聚合完整性测试（v2, 2026-12-11）

前置条件（由 create_mirror.sh 产出）：
  output/input_files.txt      输入清单（绝对路径，一行一个）
  output/manifests/           每个输入一份展开产物 <series>_<subdir>_<name>_manifest.xml
  output/manifest_all.xml     合并结果
  output/merge_summary.json   合并汇总（一致性交叉核对）

用例：
  TC1 覆盖完整性   每个展开产物中的每个 project（黑名单除外）必须出现在 manifest_all.xml
  TC2 并集一致性   merged 的 project 集合 == 输入去重并集 - 黑名单；与 merge_summary.json 交叉核对
  TC3 黑名单排除   manifest_all.xml 不含任何黑名单 project
  TC4 path 冲突    merged 中同一 path 多个 name 时，必须是同一仓库（去前缀同名）；
                   且 merged 内 name 不得重复
  TC5 remote 完整  输入 remotes 并集 ⊆ merged remotes
  TC6 输入零丢失   输入数 == 展开产物数；且每个输入都能按命名规则找到对应产物

结果：逐项打印 PASS/FAIL，写 output/test_report.txt；任一 FAIL 退出码 1。
"""

import os
import sys
import json
import xml.etree.ElementTree as ET

# 与 merge_manifests.py 保持同步
BLACKLIST = {"external/qct/sa525m_emmc", "yocto-downloads-3.1", "external/clo/private/"}
AUTO_PREFIXES = ("external/qct/sa5",)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
WORK_DIR = os.path.join(SCRIPT_DIR, "output")
INPUT_LIST = os.path.join(WORK_DIR, "input_files.txt")
EXPAND_DIR = os.path.join(WORK_DIR, "manifests")
MERGED_FILE = os.path.join(WORK_DIR, "manifest_all.xml")
SUMMARY_FILE = os.path.join(WORK_DIR, "merge_summary.json")
REPORT_FILE = os.path.join(WORK_DIR, "test_report.txt")


def norm_repo(name):
    """path 冲突的同仓判定：去掉 external/qct/ 前缀后相同视为同一仓库"""
    if name.startswith("external/qct/"):
        return name[len("external/qct/"):]
    return name


def parse_xml(path):
    try:
        return ET.parse(path).getroot()
    except Exception:
        return None


def load_inputs():
    """返回 [(input_path, expand_path), ...]；展开路径按 v2 命名规则推导"""
    pairs = []
    with open(INPUT_LIST, "r", encoding="utf-8") as f:
        for line in f:
            p = line.strip()
            if not p:
                continue
            # .repo/manifests/<series>/<subdir>/<name>.xml
            parts = p.replace("\\", "/").split("/.repo/manifests/")
            if len(parts) != 2:
                pairs.append((p, None))
                continue
            rel = parts[1]                       # <series>/<subdir>/<name>.xml
            seg = rel.split("/")
            if len(seg) != 3:
                pairs.append((p, None))
                continue
            prefix = seg[0] + "_" + seg[1]
            stem = seg[2][:-4] if seg[2].lower().endswith(".xml") else seg[2]
            expand = os.path.join(EXPAND_DIR, f"{prefix}_{stem}_manifest.xml")
            pairs.append((p, expand))
    return pairs


def collect_projects_and_remotes(root):
    names, remotes = [], set()
    if root is None:
        return names, remotes
    for pr in root.findall("project"):
        n = pr.get("name")
        if n:
            names.append(n)
    for rm in root.findall("remote"):
        n = rm.get("name")
        if n:
            remotes.add(n)
    return names, remotes


def main():
    tcs = []   # (id, title, ok, [detail lines])

    # ---------- 基础加载 ----------
    basic_problems = []
    pairs = []
    merged_root = None
    summary = None

    if not os.path.isfile(INPUT_LIST):
        basic_problems.append(f"缺少输入清单: {INPUT_LIST}")
    else:
        pairs = load_inputs()

    if not os.path.isfile(MERGED_FILE):
        basic_problems.append(f"缺少合并结果: {MERGED_FILE}")
    else:
        merged_root = parse_xml(MERGED_FILE)
        if merged_root is None:
            basic_problems.append(f"合并结果解析失败: {MERGED_FILE}")

    if not os.path.isfile(SUMMARY_FILE):
        basic_problems.append(f"缺少合并汇总: {SUMMARY_FILE}（须由 v2 流水线生成）")
    else:
        try:
            with open(SUMMARY_FILE, "r", encoding="utf-8") as f:
                summary = json.load(f)
        except Exception as e:
            basic_problems.append(f"汇总解析失败: {e}")

    if basic_problems:
        tcs.append(("TC0", "基础文件齐备", False, basic_problems))
        write_report(tcs, aborted=True)
        print_report(tcs, aborted=True)
        return 1

    merged_names, merged_remotes = collect_projects_and_remotes(merged_root)

    input_names_union = set()
    input_remotes_union = set()
    tc1_missing = []
    tc5_missing_remotes = []
    tc6_problems = []
    parse_fail_files = []

    # ---------- 逐输入展开产物检查 ----------
    for src, expand in pairs:
        if expand is None:
            tc6_problems.append(f"无法推导展开产物路径: {src}")
            continue
        if not os.path.isfile(expand):
            tc6_problems.append(f"缺少展开产物: {expand}（输入: {src}）")
            continue
        root = parse_xml(expand)
        if root is None:
            parse_fail_files.append(expand)
            continue

        names, remotes = collect_projects_and_remotes(root)
        for n in names:
            if n in BLACKLIST:
                continue
            input_names_union.add(n)
            if n not in set(merged_names):
                tc1_missing.append((os.path.basename(expand), n))
        input_remotes_union |= remotes

    if parse_fail_files:
        tc6_problems.append(f"展开产物解析失败: {parse_fail_files}")

    # ---------- TC1 覆盖完整性 ----------
    tcs.append(("TC1", "覆盖完整性: 输入 project 全部进入合并结果",
                not tc1_missing,
                [f"{f}: 缺少 {n}" for f, n in tc1_missing[:30]] or ["全部覆盖"]))

    # ---------- TC2 并集一致性 ----------
    tc2_lines = []
    merged_set = set(merged_names)
    union_minus_bl = input_names_union
    ok2 = (merged_set == union_minus_bl)
    if not ok2:
        extra = sorted(merged_set - union_minus_bl)[:10]
        lack = sorted(union_minus_bl - merged_set)[:10]
        if extra:
            tc2_lines.append(f"merged 多出 {len(merged_set - union_minus_bl)} 个: {extra}")
        if lack:
            tc2_lines.append(f"merged 缺少 {len(union_minus_bl - merged_set)} 个: {lack}")
    if summary is not None:
        if summary.get("merged_projects_count") != len(merged_set):
            tc2_lines.append(f"summary.json 记录 {summary.get('merged_projects_count')} != 实际 {len(merged_set)}")
            ok2 = False
        if summary.get("input_count") != len(pairs):
            tc2_lines.append(f"summary input_count={summary.get('input_count')} != input_files.txt 行数 {len(pairs)}")
            ok2 = False
    tc2_lines = tc2_lines or [f"一致: merged {len(merged_set)} == 输入并集 {len(union_minus_bl)}"]
    tcs.append(("TC2", "并集一致性: merged == 输入并集 - 黑名单", ok2, tc2_lines))

    # ---------- TC3 黑名单排除 ----------
    bl_in_merged = [n for n in merged_names if n in BLACKLIST]
    tcs.append(("TC3", "黑名单排除: sa525m_emmc / yocto-downloads-3.1 不在结果中",
                not bl_in_merged, bl_in_merged or ["通过"]))

    # ---------- TC4 path 冲突 ----------
    path_group = {}
    for pr in merged_root.findall("project"):
        n = pr.get("name")
        if not n:
            continue
        path = pr.get("path") or n
        path_group.setdefault(path, []).append(n)

    tc4_lines = []
    ok4 = True
    for path, names in sorted(path_group.items()):
        if len(names) > 1:
            repos = {norm_repo(n) for n in names}
            if len(repos) > 1:
                ok4 = False
                tc4_lines.append(f"真实冲突: path={path} -> {names}")
            else:
                tc4_lines.append(f"同仓多拼名(允许): path={path} -> {names}")

    # TC4 附加：合并器自动改写（.dupN）的 path 必须真实、唯一地存在于 merged
    rewrites = (summary or {}).get("path_rewrites", [])
    merged_path_list = [(pr.get("path") or pr.get("name") or "") for pr in merged_root.findall("project")]
    for rw in rewrites:
        np = rw.get("new_path")
        cnt = merged_path_list.count(np)
        if cnt != 1:
            ok4 = False
            tc4_lines.append(f"改写落空: {rw.get('name')} {rw.get('orig_path')} -> {np}（merged 出现 {cnt} 次）")
    if rewrites:
        tc4_lines.insert(0, "自动去重改写 " + str(len(rewrites)) + " 处: " +
                         ", ".join(f"{r['name']}: {r['orig_path']} -> {r['new_path']}" for r in rewrites))

    name_dup = len(merged_names) - len(set(merged_names))
    if name_dup > 0:
        ok4 = False
        tc4_lines.append(f"merged 内重复 name {name_dup} 个")
    tc4_lines = tc4_lines or [f"无冲突（{len(path_group)} 个 path 唯一）"]
    tcs.append(("TC4", "path 冲突: 多名共路径必须同仓；name 唯一", ok4, tc4_lines))

    # ---------- TC5 remote 完整 ----------
    tc5_missing_remotes = sorted(input_remotes_union - set(merged_remotes))
    tcs.append(("TC5", "remote 完整: 输入 remotes 并集全部保留",
                not tc5_missing_remotes,
                [f"缺少 remote: {r}" for r in tc5_missing_remotes] or
                [f"输入并集 {len(input_remotes_union)} 个全部保留，merged {len(merged_remotes)} 个"]))

    # ---------- TC6 输入零丢失 ----------
    n_in = len(pairs)
    expand_files = [f for f in os.listdir(EXPAND_DIR) if f.endswith("_manifest.xml")] if os.path.isdir(EXPAND_DIR) else []
    if n_in != len(expand_files):
        tc6_problems.append(f"输入 {n_in} 个 != 展开产物 {len(expand_files)} 个")
    tcs.append(("TC6", "输入零丢失: 输入数 == 产物数且一一对应", not tc6_problems,
                tc6_problems or [f"{n_in} 输入 -> {len(expand_files)} 产物，一一对应"]))

    ok_all = all(ok for _, _, ok, _ in tcs)
    write_report(tcs)
    print_report(tcs)
    return 0 if ok_all else 1


def print_report(tcs, aborted=False):
    if aborted:
        print("TC0 基础文件齐备: FAIL")
        for _, _, _, ds in tcs:
            for d in ds:
                print(f"  - {d}")
        print("\n===== TESTS ABORTED =====")
        return
    for tid, title, ok, lines in tcs:
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {tid} {title}")
        for line in lines:
            print(f"       {line}")
    passed = sum(1 for _, _, ok, _ in tcs if ok)
    print(f"\n{passed}/{len(tcs)} 用例通过 -> {'ALL TESTS PASSED' if passed == len(tcs) else 'TESTS FAILED'}")


def write_report(tcs, aborted=False):
    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        f.write("manifest 聚合完整性测试报告\n")
        f.write("=" * 50 + "\n")
        if aborted:
            f.write("TC0 基础文件齐备: FAIL\n")
            for _, _, _, ds in tcs:
                for d in ds:
                    f.write(f"  - {d}\n")
            f.write("\n结果: TESTS ABORTED\n")
            return
        for tid, title, ok, lines in tcs:
            mark = "PASS" if ok else "FAIL"
            f.write(f"[{mark}] {tid} {title}\n")
            for line in lines:
                f.write(f"       {line}\n")
        passed = sum(1 for _, _, ok, _ in tcs if ok)
        f.write(f"\n结果: {passed}/{len(tcs)} 通过 -> {'ALL TESTS PASSED' if passed == len(tcs) else 'TESTS FAILED'}\n")


if __name__ == "__main__":
    sys.exit(main())