<!-- 生成产物：docs/90-archive/catalog.md（B18/P1-4 归档取舍规则说明，手工维护） -->

# docs/90-archive 归档取舍规则（B18 起）

本目录只存两类内容：**跨版本仍有效的经验性参考**与**现行决策链的任务书**。
`docs/00-guide/` 只放现行有效操作手册；被新决策取代的方案稿一律删除（git 历史可恢复），不再堆积。

## 保留规则

1. **经验性 GUIDE/REF**：工具链手册、密钥生命周期口径、gitee/外部镜像坑点、已确认 404 的退役仓清单、体积覆盖口径、架构总览（excel-manifest v1.4 / image-pool-ghcr / LFS 池方案）。
2. **现行决策链 TSK**：20261130 起的池时代任务书（TSK-029 及之后）——是现行架构（桶拆分、mirror 化还原、BDD 门禁、红线 8 条）的决策记录。
3. `10-task/archive/`：被 00-guide 现行版取代的历史 GUIDE（v1.x 终版留档）。

## 删除规则（B18/2026-12-07 已执行，共 63 份）

- **TSK-20261128/1129 系列（001–028，28 份）**：Excel 治理时代任务书与 installer 早期演进稿——其有效教训已并入 `00-guide/` 现行手册与 config 注释；浅仓、owner 特殊编号、`--repo/--flat/--repos`、JSON 数据源、big 白名单等已退役特性的方案稿不再保留。
- **PLN-001–017（17 份）**：对应 TSK 的落地计划，任务书已删则一并删。
- **LOG-001–017（17 份）**：早期操作日志，重复性过程记录；现行 LOG 在各 TSK 附录 A。
- **RPT-001（1 份）**：早期状态报告，信息已被现行任务书覆盖。

## 有效性索引

- 工具链安装与国内镜像口径：`00-guide/GUIDE-20261204-003-toolchain-handbook-v1.0.md`
- 密钥生命周期（jwe.pub/jwe.key 职责边界）：`00-guide/GUIDE-20261204-008-key-lifecycle-v1.8.md`
- Excel→manifest 现行架构：`20-design/DSN-20261128-001-excel-manifest-design-v1.4.md`
- ghcr 池架构总览：`20-design/DSN-20261128-017-image-pool-ghcr-v1.0.md`
- LFS 白名单机制：`20-design/DSN-20261129-001-lfs-pool-plan-v1.0.md`
- manifest 语法关键字：`60-reference/REF-20261128-004-manifest-keywords-v1.0.md`
- 仓体积覆盖/404 退役仓口径：`60-reference/REF-20261128-008-repo-size-coverage-v1.0.md`
- gitee/外部镜像坑点：`60-reference/REF-20261128-009-gitee-mirror-report-v1.0.md`
