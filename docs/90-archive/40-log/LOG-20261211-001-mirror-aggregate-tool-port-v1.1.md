# LOG-20261211-001 — mirror 全分支聚合工具移植入库（510/525/535）

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261211-001 |
| 版本 | v1.1 |
| 日期 | 2026-12-11 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 已完成（213 验证 6/6 PASS） |

## 1. 任务背景

sa510m / sa525m / sa535m 三系列的 branches + qct 全部一级 manifest（共 119 份）需要聚合成
单一 manifest（565 项目），供 mirror / repo 建库使用。工具最初在 Windows 工作区
（D:\zeek\AiData\work\work-manifests\todo\mirror）开发完成，本地测试 6/6 通过；
本日志记录其移植入本仓库及在 213 上的验证过程。

## 2. 入库内容（tools/mirror/）

| 文件 | 说明 |
|---|---|
| create_mirror.sh | 主流水线：repo init（manifests 仓 master 分支）→ 逐 manifest 软链展开（repo manifest -o）→ 输出 `<series>_<subdir>_<name>_manifest.xml` → 调 merge |
| merge_manifests.py | 合并 119 份展开产物 → output/manifest_all.xml；同名仓库按 name 去重；黑名单排除；不同仓共 path 自动 `.dupN` 后缀；生成 merge_summary.json |
| verify_manifest.py | 6 个测试用例：TC1 覆盖完整性 / TC2 并集一致性 / TC3 黑名单 / TC4 path 冲突 / TC5 remote 完整 / TC6 输入零丢失；写 output/test_report.txt，任一 FAIL 退出码 1 |
| run_pipeline.bat / run_tests.bat | Windows 侧入口（WSL bash 调用） |
| README.md | 用法、mirror/repo 建库命令、已知上游问题 |
| .gitignore | output/ 与 .repo/ 运行期产物不入库（213 实测生效） |

## 3. 本地（Windows）已完成验证（历史记录）

- 输入 119（sa510m 11 / sa525m 103 / sa535m 5）→ 展开 119/119 → 合并 565 项目；
- TC1–TC6 全部 PASS（2026-12-11，输出 test_report.txt：`6/6 用例通过 -> ALL TESTS PASSED`）；
- 开发期修复 4 项：Windows symlink 物化致 repo 解析失败（WSL 重检出解决）、`repo manifest | tee`
  管道吞退出码（`set -o pipefail`）、失败半截产物清理、`.dupN` 改写需落在合并保留元素上。

## 4. 已知上游数据问题（不阻塞，工具自动处理）

1. `meta-layers/meta-qti/meta-qti-audio`：sa510m `le/meta-qti-audio` 与 sa535m
   `le/platform/vendor/qcom-opensource/meta-audioreach` 共 path → 后者自动 `.dup2`；
2. `poky/meta-selinux`：sa510m `le/meta-selinux` 与 sa535m 换用的
   `ype/external/yoctoproject.org/meta-selinux` 共 path → 后者自动 `.dup2`；
3. sa535m 上游坏条目：`name="external/clo/private/"`（尾斜杠缺库名）与合法的
   `external/clo/private/kernel/build` 共 path → 坏条目自动 `.dup2`；
   台账见 output/merge_summary.json 的 path_rewrites 字段。
4. `nspdev/carrier` 无 fetch 地址告警：该 remote 无任何 project 引用，无害。

## 5. 213 移植与验证结果

- 移植：7 文件上传至 tools/mirror/（2026-12-11 完成），create_mirror.sh 加执行位；
- 环境确认：gerrit git-daemon 9418 可达；repo launcher 2.45 / python3 / git 就绪；
  Linux 原生 symlink，无 Windows 物化问题；
- **流水线：`bash create_mirror.sh` 退出码 0** —— repo init + 119 展开 + 合并一次通过；
- **测试：`python3 verify_manifest.py` 退出码 0，`6/6 用例通过 -> ALL TESTS PASSED`**；
- 结果与 Windows 侧完全一致：119 输入 → 119 产物一一对应，merged 565 项目，
  3 处 `.dupN` 改写位置一致（meta-qti-audio / meta-selinux / external/clo/private/）；
- 产物（tools/mirror/output/，已 gitignore 不入库）：manifest_all.xml、merge_summary.json、
  input_files.txt、manifests/×119、test_report.txt、log.log。

## 6. 提交记录

| 提交 | 内容 |
|---|---|
| `01d9ec9` | feat(mirror): 510/525/535 全分支 manifest 聚合工具入库（8 文件，LOG v1.0） |
| 本次提交 | LOG 升版 v1.1：回填 213 验证结果（6/6 PASS） |

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-11 | 首版：工具入库，213 测试待执行 |
| v1.1 | 2026-12-11 | 回填 213 验证结果：流水线 + 6 用例全部通过，状态改已完成 |
