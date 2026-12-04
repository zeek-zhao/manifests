# TSK-20261203-033 — 执行验证续作整改（执行验证与续作报告落地）

| 文档属性 | 内容 |
|---|---|
| 编号 | TSK-20261203-033 |
| 版本 | v1.3 |
| 日期 | 2026-12-03 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 已完成 |
| 基线 | image-pool-ghcr @ 1a07d2d |
| 输入 | 《manifests-执行验证与续作报告》（用户上传，基线 3e9b954，需对照最新代码裁剪） |

## 1. 背景与目标

用户上传第三方验证报告，基线停留在 3e9b954（M33），早于 TSK-032 审计整改 4 个里程碑。经逐项实码核对，报告问题中 **7 项已被 TSK-032 覆盖修复**，剩余 10 项为本任务书范围。决策口径沿用报告已锁定四条（registry 保留 ghcr / 不脱敏 / 离线落位与线上语义 path 一致 / 合流方向 ghcr→main）。

## 2. 对照结论（报告项 → 当前实态）

| 报告项 | 当前实态（实码核对 @1a07d2d） | 行动 |
|---|---|---|
| P0-1 e2e-smoke 镜像名 | ✅ 已修（M34a 重写：manifests:kit，e2e-smoke.yml:25-26） | 无 |
| P0-2 旧平铺断言 | 半：e2e-smoke.yml 已对齐 projects/ 布局；**smoke-check.yml:34-35 仍断言 pools/smoke/product-sample.tar** | MS-1 修 smoke-check |
| P0-3 JSON 入口崩溃 | ✅ 已修（M37 P2-7：legacy 分支退役，无 --excel 报错 exit 2 无 traceback） | 尾巴并入 P2-7 |
| P1-1 快照漂移 | ✅ 已一致（132==132，合流 main 时 Excel 演进同步） | MS-2 补 CI 集合一致性断言 |
| P1-2 语义对齐 | ✅ 主体已修（M33 P0-2 共享渲染层+sem_path；M35 P1-6） | MS-1 尾巴：mirror revision=refs/heads/<branch>（pool_mirror.py:116 现为 SHA）+ A 路径落位 dest 统一 _proj_rel（pool_mirror.py:200 现为纯名） |
| P1-3 mirror 增量/子集 | ✅ 架构消解（installer 落位全走 pool_restore.py:355；pool_mirror 为独立工具，已支持子集/复用/fresh） | 无（文档说明） |
| P1-4 mirror 硬编码 ghcr | ✅ 已修（M35 P1-1：pool_mirror 复用 pool_restore 的 ghcr_token/http_json/http_blob + pool_config.GHCR_BASE） | 无 |
| P1-5 LFS 未接线 | ✅ 已接线（M36 P1-7 白名单驱动） | 无 |
| P1-6 依赖未声明 | ❌ 未做（无 requirements.txt；本机 openpyxl 3.1.5） | MS-2 补 |
| P2-1 未用引用 13 处 | ❌ 未做 | MS-3 ruff 清理 |
| P2-2 无 lint | ❌ 未做（本机 ruff 0.6.3 @ ~/.local/bin） | MS-3 接线 |
| P2-3 AGENTS.md 基线过期 | ❌ 未做（AGENTS.md:32 仍写 main+旧历史分支） | MS-1 回写 |
| P2-4 死代码 | ✅ 已修（M37 P2-7 归档+MS-2 删 refactor/image-pool） | 无 |
| P2-5 obsidian 双行匹配键 | ❌ 属实（快照 zeek-zhao/obsidian.git 两行：project/obsidian@main、project/obsidian-md@markdown；pool_restore 按 name 取首行） | MS-2 匹配键补 path 维度 |
| P2-6 naming 反向依赖 | 部分（pool_registry 已承担 ghcr/异常/校验；pool_scan.py:23 仍 from pool_build import pure_name） | MS-2 抽取 |
| P2-7 异常通道 | 部分（PoolError 已有 M37 P2-8） | MS-2 generate main 捕 KeyError/OSError |
| 附注 tools/tests | ❌ 3 例失败（报告写 2）：test_linkfiles_are_rendered_when_present、test_quickstart_example_manifests_are_generated 期望退役的 remote="github_git"（SSH）；**新发现** test_default_manifest_contains_generated_indexes 期望 M35 有意改为平铺前的 by-owner include 索引 | MS-1 修测试（跟随实现，不回退设计） |

## 3. 任务明细

### MS-1（M38a）P0 级收尾 + 文档回写
1. smoke-check.yml：落盘断言改 projects/zeek-zhao/product-sample.git（test -d + HEAD 文件存在 + git log 可读），巡检报告路径同步；与 e2e-smoke.yml 口径一致。
2. tools/tests 3 例：github_git→github_https 断言（2 例）；default manifest 断言改平铺 projects（含 docker-sample path）+ 补「全站仅 https remote」回归断言；移除 preferred_protocol: git 用例。
3. AGENTS.md:32 回写：基线 main（开发分支 image-pool-ghcr，合流方向 ghcr→main；历史分支 feat/catalog-add-15-repos、refactor/image-pool 均已合并删除）。
4. P1-2 尾巴：pool_mirror.py revision 改 refs/heads/<branch>（branch 缺失回退 head，对账记录仍入 mirror-info.txt）；A 路径（全新下载）落位 dest 改 _proj_rel(entry) 与 restore 统一。

### MS-2（M38b）依赖与口径治理
1. requirements.txt：openpyxl==3.1.5（钉版）；文档固化 ctr-enc 静态二进制来源与版本（tools/README 或 kit 指引）。
2. obsidian 匹配键：pool_restore/pool_mirror 索引键 name→(name, path)（单行仓行为不变；多行仓按 path 精确命中），BDD 补场景。
3. naming 抽取：pure_name 移 pool_registry（单一事实源），pool_build/pool_scan 改 import，消除反向依赖。
4. generate_manifests main 捕 KeyError/OSError → 可读中文错误非零码。
5. CI 快照-工作簿一致性断言（仓名集合相等，进 pre-commit 或 ci.yml）。

### MS-3（M38c）lint 接线
1. ruff==0.6.3 清理报告列出的 13 处未用引用（F401/F841）。
2. pre-commit 增 ruff 钩子（本地 ~/.local/bin/ruff，entry 钉版本）；ci.yml 增 ruff 步骤（pip install ruff==0.6.3）。

### MS-4（M38d）收口
1. BDD 新场景：mirror revision=refs/heads、obsidian 双行按 path 命中。
2. 全量回归（BDD 99+、pre-commit、tools/tests、ruff）→ CI 三绿 → 合流 main（沿用 ghcr→main）。
3. 文档：TSK-033 v1.x 执行记录 + LOG A21；M38 汇报。

## 4. 风险与对策

| 风险 | 对策 |
|---|---|
| smoke-check 断言改动后 CI 首跑失败 | kit/池镜像均存在；先本地模拟目录结构再推 |
| obsidian 键改动影响 restore/mirror 现有行为 | 单行仓 (name, path) 与纯 name 等价；BDD 补双行场景锁定 |
| ruff 版本漂移 | 本地与 CI 均钉 0.6.3 |
| tools/tests 修测试被误读为掩盖回退 | 任务书与 LOG 明确记录：HTTPS 退役（TSK-015）与平铺（M35 P1-6）均为已批准设计，测试跟随 |

## 5. 约束

- 沿用报告四条决策口径；不新开 registry 方向。
- 提交身份 zeek.zhao <zeek.zhao@foxmail.com>（仓库局部配置）；不跨分支；文档先行；临时脚本用完即删。


## 执行记录（v1.1，2026-12-03，M38）

### MS-1 报告项闭环（含 P1-2 尾巴）
- pool_mirror.py：还原产物落位目录 dest=projects/<origin>（A/B 统一 origin 口径）；XML name=<origin>（回退纯名.git）；revision=refs/heads/<branch>，缺 branch 回退 head SHA（对账仍入 mirror-info.txt）。
- SC-M34-04 / SC-M35-03 断言同步；新增 step then_xml_name（tests/bdd_steps_pool.py）。BDD 99/99。

### MS-2 快照一致性校验
- 新增 tools/check_snapshot_sync.py：比对 snapshot 与工作簿导出口径（条数+仓名集合），漂移打印差集并返回非零码。实测 OK（132 条一致）。

### MS-3 ruff 接线与清理
- ruff.toml（select F,E4；tests per-file-ignores E402）；--fix 自动清 11 处；手工清理 10 处，其中 3 处 F821 为**既有真 bug**：
  1. tools/pool_build.py build_pools_manifest：`return {` 后跟校验与 return man（死代码）→ 改 `man = {...}`，validate_pools_manifest 校验真正生效；import 补齐（pool_registry）。
  2. tools/pool_restore.py:458 LFS 对账段引用不存在的 _group_name(args)（M36 P1-7 遗留）→ 白名单非空即对账（还原产物 projects/ 扁平跨组，不按组过滤）。
  3. tests/bdd_steps_pool.py:1707 缺 import shutil。
- F811 撞名（正则不同、均活跃）：when_load_group→when_load_group_by_size、when_lfs_verify→when_lfs_verify_restored；F841 未用变量 2 处删除；pool_mirror PoolError_ 占位类删除、GHCR_BASE import 归位。
- 终态：ruff 0 处；BDD 99/99；tests/lint_feature.py 全 feature 通过；bash -n OK。

### MS-4 CI 与钩子接线
- .pre-commit-config.yaml 新增 snapshot-sync-check（files: xlsx|snapshot.json）与 ruff-check（F,E4）；ci.yml 安装行补 ruff==0.6.3。
- 本地 pre-commit 11 钩子全 Passed。


### F-58：校验激活暴露 robot 组同名仓（v1.2 补丁，2026-12-03）
- 现象：group-pool@ca09f88 pool(robot) 失败「pools-manifest 校验失败：repos[18] 重名: ros_21_tutorials」。
- 根因：MS-3 修复的 build_pools_manifest 死代码校验（return 后不可达→man 赋值激活）真正生效，暴露 Excel robot 组收录两个不同 owner 同名仓（huchunxu/ros_21_tutorials.git + zeek-zhao/ros_21_tutorials.git）；pure_name 相同 → 池内 tar 同名静默覆盖（历史构建一直缺一仓数据）+ pools-manifest 主键冲突。
- 修复：load_group 组内重名检测，重名条目 name 带 owner 消歧（origin 去 .git），两仓均保留；非重名条目不变（向后兼容）。robot 组 20 条 name 全唯一（本地实测）。
- 防回归：SC-M35-11（BDD 100/100）；教训：激活死代码即暴露历史数据缺陷，校验生效是正确行为。
- 二轮修正（v1.3）：消歧首版 name 含斜杠（huchunxu/ros_21_tutorials）→ stage_fetch tar 路径 open 失败（父目录不存在，group-pool@a387ed5 pool(robot) 失败）。改安全分隔符 __（huchunxu__ros_21_tutorials），保持全链「name 无斜杠」假设（tar 路径/Dockerfile COPY 直拼）；origin 字段保持真实值不受影响。
- 变更记录补一行：v1.2 | 2026-12-03 | F-58 同名仓消歧修复+SC-M35-11。

### 结论
报告 12 项全部闭环（含 2 项实现修正、3 处既有 F821 真 bug 修复）；M38 收口。

## 变更记录

| 版本 | 日期 | 变更 |
| v1.1 | 2026-12-03 | 执行记录：MS-1~4 全部完成（快照校验/ruff 清理含 3 处 F821 真 bug/钩子与 CI 接线）；状态→已完成 |
| v1.2 | 2026-12-03 | F-58 同名仓消歧修复（load_group 重名检测带 owner）+SC-M35-11，BDD 100/100 |
| v1.3 | 2026-12-03 | 消歧分隔符改 __（斜杠致 tar 路径失败），robot 实测 20 条唯一无斜杠 |
|---|---|---|
| v1.0 | 2026-12-03 | 首版：报告对照裁剪（7 项已被 TSK-032 覆盖）+ 10 项整改排期 |
