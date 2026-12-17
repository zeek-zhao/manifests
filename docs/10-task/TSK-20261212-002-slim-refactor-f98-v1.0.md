# TSK-20261212-002-slim-refactor-f98-v1.0.md

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261212-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（已确认，m07037：①-64%≤4000行 ②tests≤2500 ③tools/mirror 误提交删除 ④忽略并行任务） |
| 状态 | 已归档/冻结（F-105 T4） |
| 分支 | refactor/v2-slim（FF 回 main） |

## 1. 任务目标（F-98 瘦身重构）

1. 定版：`v1.0.0` tag（4923f17 基线）；快照分支 `archive/legacy-v1` 只读留存旧世界。
2. 代码：工具代码 11125 行 → **≤4000 行（≥-64%）**；功能零变化（259 BDD 场景文本冻结为验收锚，只重写步骤实现）。
3. 测试：tests ≤2500 行（场景文本不动，删重复步骤/fixture）。
4. 文档：基于当前需求重写 `GUIDE-main.md`（合并 6 本旧 GUIDE）+ `DSN-overview.md` v2 架构 + README；旧文档全量归档 `docs/90-archive/`。
5. 清理：删除误提交（并行 AI）`tools/mirror/` 4 脚本及 TSK/PLN/LOG-20261212-001 mirror-tree-unify 三份文档。
6. 收尾：FF 回 main，tag `v2.0.0`，重发 `:kit`。

## 2. 硬约束

- main 唯一基线；合并提交身份 `zeek.zhao <zeek.zhao@foxmail.com>`（仓库局部配置）。
- 生成物零接触：config/data/*、kit 打包清单（config.yaml kit.files）、checksums 逻辑、workflows 触发面。
- CLI 对外行为逐字兼容：pool-installer.sh 参数、pool-restore.env、checkout.sh 生成内容。
- 每阶段 CI（checks full BDD + consumer-kit）保持绿，允许仅在阶段切换点短暂红并当轮修复。
- 临时脚本用完即删。

## 3. 阶段计划

| Phase | 内容 | 验收 |
|---|---|---|
| P0 | tag v1.0.0 + 双分支 | tag/分支已推送 |
| P1 | 文档归档（GUIDE×6/DSN-ci-seven-things/LOG×6 → 90-archive；删 mirror-tree-unify 三件套）；门禁白名单收敛 {DSN-overview.md}；catalog 重生成 | full BDD 绿 |
| P2 | 代码重构：单入口 tools/pool.py + tools/engine/{landing,restore,verify,mirror}.py；installer 薄壳化；删 tools/mirror/；清单工具合并 | 工具代码 ≤4000 行；full BDD 绿 |
| P3 | tests 瘦身 ≤2500 行 | 场景数不减（259）；绿 |
| P4 | 文档重写 GUIDE-main/DSN-overview/README；门禁白名单 {GUIDE-main.md, DSN-overview.md} | full BDD 绿 |
| P5 | FF 回 main；v2.0.0；重发 :kit；验证 ghcr | consumer-kit 绿 |

## 4. 风险

| 风险 | 对策 |
|---|---|
| 行为回归 | features 场景冻结；删除任何场景须用户单独批准 |
| kit 打包敏感 | kit.files 不动；consumer-kit 为合并门槛 |
| 归档路径引用散落 | bdd 步骤统一改 `90-archive/00-guide`，生成器文案 Phase 4 一并处理 |

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.1 | 2026-12-12 | P0-P4 完成（P4 文档重写落地：GUIDE-main/DSN v2.0/README/指针与门禁收敛）；状态改「P5 待收尾」 |
| v1.0 | 2026-12-12 | 首版，用户四点确认后生效 |
