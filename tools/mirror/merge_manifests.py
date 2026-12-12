#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
合并多个 manifest.xml 文件（v2, 2026-12-11）

功能：
  - 按 name 去重（正确语义）
  - 自动 path 重写（PATH_MAP + 通用规则：external/qct/sa5xxx 系列全部生效）
  - 黑名单集中定义（BLACKLIST）
  - 检测 path 冲突
  - 按 name 排序输出（稳定）
  - 生成 output/merge_summary.json 供 verify_manifest.py 做一致性核对

v2 变更：
  - 自动重写规则从 sa525m 泛化到 sa510m/sa525m/sa535m（前缀 external/qct/sa5）
  - 黑名单集中为 BLACKLIST 常量
  - 新增 merge_summary.json（输入清单/每文件 project 数/黑名单命中/冲突明细）
"""

import os
import sys
import json
import datetime
import xml.etree.ElementTree as ET
from collections import OrderedDict


# 手动规则（路径重写的特例覆盖）
PATH_MAP = {
    "external/qct/sa525m": "sa525m",
    "external/qct/sa525m-emmc": "sa525m-emmc",
    "external/qct/sa525mle31-emmc": "sa525mle31-emmc",
    "yocto-downloads-4.0": "yocto-downloads-4.0",
    "yocto-downloads-5.0": "yocto-downloads-5.0",
    "external/clo/private/kernel-platform-2-0/kernel/devicetree": "sa525m/SA525M_apps/apps_proc/src/kernel-5.15/kernel_platform/qcom/proprietary/devicetree-private",
}

# 黑名单：这些 project 不进入合并结果（与 create_mirror.sh 的 sed 兜底配合）
BLACKLIST = {
    "external/qct/sa525m_emmc",
    "yocto-downloads-3.1",
    "external/clo/private/",  # 535 上游坏条目：name 尾斜杠缺库名，gerrit 无此仓
}

# 自动重写规则：name 以这些前缀开头时，path 重写为 name 的最后一段
AUTO_REWRITE_PREFIXES = ("external/qct/sa5",)  # 覆盖 sa510m/sa515m/sa525m/sa535m 全系列


def norm_repo(name):
    """path 冲突的同仓判定（与 verify_manifest.py 保持一致）：
    去掉 external/qct/ 前缀后相同视为同一仓库"""
    if name.startswith("external/qct/"):
        return name[len("external/qct/"):]
    return name


def parse_manifest(file_path):
    try:
        tree = ET.parse(file_path)
        return tree.getroot()
    except Exception as e:
        print(f"错误: 解析 {file_path} 失败: {e}")
        return None


def rewrite_path(project, name, old_path):
    """统一 path 重写入口"""

    # 1) 优先命中 PATH_MAP
    if name in PATH_MAP:
        new_path = PATH_MAP[name]
        if new_path != old_path:
            print(f"PATH_MAP重写: {old_path} -> {new_path} ({name})")
            project.set("path", new_path)
        return project.get("path")

    # 2) 自动规则（sa5 全系列兜底）
    if name.startswith(AUTO_REWRITE_PREFIXES):
        new_path = name.split("/")[-1]
        if new_path != old_path:
            print(f"自动重写: {old_path} -> {new_path} ({name})")
            project.set("path", new_path)
        return project.get("path")

    return old_path


def merge_manifests(input_dir, output_file, summary_file):

    manifest_files = sorted(
        f for f in os.listdir(input_dir) if f.endswith('_manifest.xml')
    )

    if not manifest_files:
        print(f"错误: 在 {input_dir} 中没有找到 manifest 文件")
        return False

    print(f"找到 {len(manifest_files)} 个 manifest 文件")

    merged_root = ET.Element('manifest')

    remotes = OrderedDict()
    defaults = []
    projects = OrderedDict()     # key = name
    path_map = {}                # path -> name

    duplicate_count = 0
    path_conflict_count = 0
    path_conflicts = []          # [path, existing_name, current_name, source_file]
    path_rewrites = []           # 自动 .dupN 改写台账 {file,name,orig_path,new_path}
    dup_counter = {}             # orig_path -> 已分配 dup 序号
    blacklist_hits = OrderedDict()   # name -> count
    parse_failures = []
    inputs = OrderedDict()       # file -> [project names]

    for idx, file in enumerate(manifest_files, 1):
        file_path = os.path.join(input_dir, file)

        print(f"[{idx}/{len(manifest_files)}] 处理: {file}")

        root = parse_manifest(file_path)
        if root is None:
            parse_failures.append(file)
            inputs[file] = []
            continue

        file_projects = []

        # ---------- remote ----------
        for remote in root.findall('remote'):
            name = remote.get('name')
            if name and name not in remotes:
                remotes[name] = remote

        # ---------- default ----------
        for default in root.findall('default'):
            defaults.append(default)

        # ---------- project ----------
        for project in root.findall('project'):
            name = project.get('name')
            if not name:
                continue

            file_projects.append(name)

            # 黑名单
            if name in BLACKLIST:
                blacklist_hits[name] = blacklist_hits.get(name, 0) + 1
                print(f"跳过黑名单项目: {name}")
                continue

            path = project.get('path') or name

            # path 重写
            new_path = rewrite_path(project, name, path)
            path = new_path

            # name 去重
            if name not in projects:
                projects[name] = project
            else:
                duplicate_count += 1
                existing = projects[name]

                print(f"重复仓库(name): {name}")
                print(f"  - existing: path={existing.get('path')} rev={existing.get('revision')}")
                print(f"  - current : path={project.get('path')} rev={project.get('revision')}")
                print(f"  - 来源: {file}")
                print()


        inputs[file] = file_projects

    # ---------- 第二遍：path 冲突去重（对 projects 中最终保留的元素） ----------
    # 不同仓共路径时，后到者自动加 .dupN 后缀：
    #   mirror 按 name 同步本不受影响；workspace 模式下 merged 也不撞路径。
    # 必须在第一遍结束后做：同名重复时仅首元素入 merged，改写只能落在保留元素上。
    path_map = {}
    print("\n--- path 冲突去重（第二遍）---")
    for name, project in projects.items():
        path = project.get('path') or name
        owner = path_map.get(path)
        if owner is not None and norm_repo(owner) != norm_repo(name):
            n = dup_counter.get(path, 1) + 1
            dup_counter[path] = n
            new_path = f"{path}.dup{n}"
            while path_map.get(new_path) is not None and norm_repo(path_map[new_path]) != norm_repo(name):
                n += 1
                dup_counter[path] = n
                new_path = f"{path}.dup{n}"
            print(f"PATH冲突自动去重: {path} -> {new_path}")
            print(f"  - {owner}（保留原 path）  vs  {name}（改写）")
            print()
            path_conflict_count += 1
            path_conflicts.append([path, owner, name, file])
            path_rewrites.append({
                "name": name, "orig_path": path, "new_path": new_path,
            })
            project.set("path", new_path)
            path_map[new_path] = name
        else:
            path_map[path] = name

    # ---------- 构建 XML ----------

    comment = ET.Comment(
        f' 合并 manifest 共 {len(manifest_files)} 个文件 '
    )
    merged_root.append(comment)
    merged_root.text = '\n  '

    for remote in remotes.values():
        merged_root.append(remote)
        remote.tail = '\n  '

    if defaults:
        merged_root.append(defaults[0])
        defaults[0].tail = '\n\n  '

    # 按 name 排序输出（稳定）
    for name, project in sorted(projects.items(), key=lambda x: x[0].lower()):
        merged_root.append(project)
        project.tail = '\n  '

    if projects:
        list(projects.values())[-1].tail = '\n'

    tree = ET.ElementTree(merged_root)
    indent(merged_root)

    try:
        with open(output_file, 'wb') as f:
            f.write(b'<?xml version="1.0" encoding="UTF-8"?>\n')
            tree.write(f, encoding='utf-8', xml_declaration=False)
            f.write(b'\n')
    except Exception as e:
        print(f"错误: 写入失败: {e}")
        return False

    # ---------- 生成 merge_summary.json ----------
    summary = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "input_dir": input_dir,
        "input_files": manifest_files,
        "input_count": len(manifest_files),
        "parse_failures": parse_failures,
        "blacklist": sorted(BLACKLIST),
        "blacklist_hits": blacklist_hits,
        "inputs": inputs,
        "merged_projects_count": len(projects),
        "merged_remotes": list(remotes.keys()),
        "duplicates": duplicate_count,
        "path_conflict_count": path_conflict_count,
        "path_conflicts": path_conflicts,
        "path_rewrites": path_rewrites,
    }
    with open(summary_file, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print("\n合并完成")
    print(f"输出文件: {output_file}")
    print(f"汇总文件: {summary_file}")
    print(f"  - Remotes : {len(remotes)}")
    print(f"  - Projects: {len(projects)}")
    print(f"  - 重复仓库: {duplicate_count}")
    print(f"  - path冲突(已自动去重): {path_conflict_count}")
    print(f"  - 黑名单命中: {sum(blacklist_hits.values())}")

    return True


def indent(elem, level=0):
    i = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = i + "  "
        if not elem.tail or not elem.tail.strip():
            elem.tail = i
        for child in elem:
            indent(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = i
    else:
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = i


def main():
    work_dir = os.path.join(os.getcwd(), "output")
    input_dir = os.path.join(work_dir, "manifests")
    output_file = os.path.join(work_dir, "manifest_all.xml")
    summary_file = os.path.join(work_dir, "merge_summary.json")

    print("=" * 60)
    print("合并 Manifest（v2）")
    print("=" * 60)
    print(f"输入目录: {input_dir}")
    print(f"输出文件: {output_file}")
    print("=" * 60)
    print()

    if merge_manifests(input_dir, output_file, summary_file):
        print("\n完成")
        return 0
    else:
        print("\n失败")
        return 1


if __name__ == '__main__':
    sys.exit(main())