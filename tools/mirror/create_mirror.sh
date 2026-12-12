#!/bin/bash

# 脚本用途（v2, 2026-12-11）：
# 1. 按 SERIES × SUBDIRS 配置扫描全部一级 manifest（现配置：sa510m/sa525m/sa535m × branches/qct）
# 2. 对每个 XML 软链到 .repo/manifest.xml 后 repo manifest -o 展开
#    输出文件名带来源前缀 <series>_<subdir>_<name>_manifest.xml —— 修复 v1 同名互相覆盖 bug
# 3. 生成 output/input_files.txt（输入清单，供 verify_manifest.py 核对输入零丢失）
# 4. 调用 merge_manifests.py 合并为 output/manifest_all.xml，并做黑名单 sed 兜底
#
# 运行环境：WSL（repo launcher + python3）
# 注意：manifest 仓必须检出 master 分支（origin/default 没有 sa535m）

set -ex
set -o pipefail   # 管道退出码取 repo 而非 tee，修复失败被吞的问题

# 定义路径
PROJECT_ROOT="$(pwd)"
REPO_DIR="${PROJECT_ROOT}/.repo"
MANIFEST_LINK="${REPO_DIR}/manifest.xml"
OUTPUT_DIR="${PROJECT_ROOT}/output/manifests"
LOG_FILE="${PROJECT_ROOT}/output/log.log"
DEFAULT_XML="sa525m/branches/sa525mr30_4.0_afp_rn93xx.r0.xml"
MANIFEST_BRANCH="master"
GERRIT_HOST="${GERRIT_HOST:-10.22.61.53}"   # gerrit git-daemon 地址，可环境变量覆盖
GIT_LINK="git://${GERRIT_HOST}"

# ======== 配置区：系列 × 子目录（只扫描一级，不递归） ========
SERIES=(sa510m sa525m sa535m)
SUBDIRS=(branches qct)
# ==========================================================

SEARCH_DIRS=()
for s in "${SERIES[@]}"; do
    for d in "${SUBDIRS[@]}"; do
        SEARCH_DIRS+=("${REPO_DIR}/manifests/${s}/${d}")
    done
done

mkdir -p "${OUTPUT_DIR}"
# 清空旧展开产物：v1 产物无系列前缀，残留会污染新一轮合并
rm -rf "${OUTPUT_DIR:?}/"* 2>/dev/null || true
mkdir -p "${OUTPUT_DIR}"

repo init -u "${GIT_LINK}/manifest" -m "${DEFAULT_XML}" -b "${MANIFEST_BRANCH}" --repo-url=git://${GERRIT_HOST}/external/repo

echo "开始处理 manifest 文件 - $(date)" > "${LOG_FILE}"
echo "系列配置: ${SERIES[*]} x ${SUBDIRS[*]}" | tee -a "${LOG_FILE}"

# 存储原始的 manifest.xml 链接
ORIGINAL_MANIFEST=$(readlink -f "${MANIFEST_LINK}" 2>/dev/null || echo "")
echo "原始 manifest: ${ORIGINAL_MANIFEST}" >> "${LOG_FILE}"

INPUT_LIST="${PROJECT_ROOT}/output/input_files.txt"
: > "${INPUT_LIST}"

# 计数器
count=0
success_count=0

for dir in "${SEARCH_DIRS[@]}"; do
    if [ ! -d "${dir}" ]; then
        echo "WARN 目录不存在，跳过: ${dir}" | tee -a "${LOG_FILE}"
        continue
    fi

    # 来源前缀：manifests/<series>/<subdir> -> <series>_<subdir>
    rel="${dir#"${REPO_DIR}/manifests/"}"
    prefix="${rel//\//_}"

    for xml_file in $(find "${dir}" -maxdepth 1 -type f -name "*.xml" | sort); do
        count=$((count + 1))
        echo "${xml_file}" >> "${INPUT_LIST}"
        xml_basename=$(basename "${xml_file}")
        xml_name="${xml_basename%.xml}"

        # 输出文件带来源前缀，杜绝不同系列同名互相覆盖（v1 bug：le-1.0-bb 丢一份）
        output_file="${OUTPUT_DIR}/${prefix}_${xml_name}_manifest.xml"

        echo "----------------------------------------" | tee -a "${LOG_FILE}"
        echo "[$count] 处理: ${rel}/${xml_basename}" | tee -a "${LOG_FILE}"

        # 创建软链接到 manifest.xml
        rm -f "${MANIFEST_LINK}"
        ln -sf "${xml_file}" "${MANIFEST_LINK}"

        # 检查链接是否成功
        if [ ! -L "${MANIFEST_LINK}" ]; then
            echo "错误: 无法创建软链接" | tee -a "${LOG_FILE}"
            continue
        fi

        echo "已链接: ${xml_file} -> ${MANIFEST_LINK}" >> "${LOG_FILE}"

        # 运行 repo manifest 生成完整的 manifest
        cd "${PROJECT_ROOT}"
        if repo manifest -o "${output_file}" 2>&1 | tee -a "${LOG_FILE}"; then
            success_count=$((success_count + 1))
            echo "OK 成功生成: ${output_file}" | tee -a "${LOG_FILE}"
        else
            # 失败时删除半截/空产物，防止污染合并输入
            rm -f "${output_file}"
            echo "FAILED: ${xml_basename}" | tee -a "${LOG_FILE}"
        fi
    done
done

# 恢复原始的 manifest.xml 链接
if [ -n "${ORIGINAL_MANIFEST}" ] && [ -e "${ORIGINAL_MANIFEST}" ]; then
    rm -f "${MANIFEST_LINK}"
    ln -sf "${ORIGINAL_MANIFEST}" "${MANIFEST_LINK}"
    echo "已恢复原始 manifest 链接" | tee -a "${LOG_FILE}"
fi

echo "========================================" | tee -a "${LOG_FILE}"
echo "处理完成！" | tee -a "${LOG_FILE}"
echo "总计: ${count} 个文件" | tee -a "${LOG_FILE}"
echo "成功: ${success_count} 个文件" | tee -a "${LOG_FILE}"
echo "输出目录: ${OUTPUT_DIR}" | tee -a "${LOG_FILE}"
echo "日志文件: ${LOG_FILE}" | tee -a "${LOG_FILE}"
echo "完成时间 - $(date)" | tee -a "${LOG_FILE}"

if [ "${success_count}" -ne "${count}" ]; then
    echo "WARN 存在失败项，请检查日志后再运行测试" | tee -a "${LOG_FILE}"
fi

# 合并 + 黑名单兜底
python3 "${PROJECT_ROOT}/merge_manifests.py" >> "${LOG_FILE}" 2>&1
sed -i '/yocto-downloads-3.1/d' "${PROJECT_ROOT}/output/manifest_all.xml"

exit 0

# ---------- 以下为预留的 mirror 初始化/同步流程，当前不执行（v1 原样保留，补 -b） ----------
rm ${PROJECT_ROOT}/.repo -rf
echo "初始化 repo mirror..."
repo init -u ${GIT_LINK}/manifest -m ${DEFAULT_XML} --mirror -b ${MANIFEST_BRANCH}
sync
cp ${PROJECT_ROOT}/output/manifest_all.xml ${PROJECT_ROOT}/.repo/manifest.xml
echo "同步仓库..."
repo sync -j$(nproc)
exit 0
echo "使用mirror同步代码..."
mkdir -p ${PROJECT_ROOT}/../project_mirror && cd ${PROJECT_ROOT}/../project_mirror
repo init -u ${GIT_LINK}/manifest -m ${DEFAULT_XML} --reference=${PROJECT_ROOT} -b ${MANIFEST_BRANCH}
repo sync -j$(nproc)