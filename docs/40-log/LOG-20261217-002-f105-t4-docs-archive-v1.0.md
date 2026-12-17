# LOG-20261217-002-f105-t4-docs-archive-v1.0.md

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261217-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-17 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待审 |
| 状态 | 已冻结（F-105 T4 完成） |
| 关联 | TSK-20261212-003（F-105）、AGENTS §6、BDD B5 文档门禁 |

## 1. 任务（F-105 T4 文档清理）

按 lead 指令盘点 docs/ 全量 md，活跃人工文档收敛为 GUIDE-main + DSN-overview（60-reference 在册 REF-* 按既有 BDD 门禁口径允许保留），历史 LOG/RPT 归档 docs/90-archive/ 按原子目录分层，重生成 catalog.md，新 LOG 记录全程。

## 2. 归档清单（原路径 → 新路径）

| 原路径（docs/40-log/） | 新路径（docs/90-archive/40-log/） |
|---|---|
| LOG-20261212-004-slim-refactor-f98-v1.0.md | 同名 |
| LOG-20261212-005-mirror-sync-prefix-f99-v1.0.md | 同名 |
| LOG-20261212-006-mirror-sync-xml-hint-f99b-v1.0.md | 同名 |
| LOG-20261213-001-landing-origin-f99c-v1.0.md | 同名 |
| LOG-20261213-002-sync-warn-auth-stats-checkout-f99d-v1.0.md | 同名 |
| LOG-20261213-003-proxy-insteadof-sync-branch-f99e-v1.0.md | 同名 |
| LOG-20261213-004-ghcr-auth-adaptive-f99g-v1.0.md | 同名 |
| LOG-20261213-005-checkout-robust-migrate-f99h-v1.0.md | 同名 |
| LOG-20261214-001-kit-selfupdate-force-offline-f99j-v1.0.md | 同名 |
| LOG-20261214-002-bucket-cache-dl-transparency-f99m-v1.0.md | 同名 |
| LOG-20261214-003-checkout-local-hit-f99n-v1.0.md | 同名 |
| LOG-20261215-001-docker-v3-f100-m1-m4-v1.0.md | 同名 |
| LOG-20261216-001-alternates-relpath-f101-v1.0.md | 同名 |
| LOG-20261216-001-demo-alternates-relpath-v1.0.md | 同名 |
| LOG-20261216-002-sync-reminder-idempotent-f102-v1.0.md | 同名 |
| LOG-20261216-002-triple-fsck-demo-enc-v1.0.md | 同名 |
| LOG-20261216-003-generate-7col-f103c-v1.0.md | 同名 |
| RPT-20261213-001-f99-acceptance-v1.0.md | 同名 |

## 3. 留置与状态行更新

- docs/10-task/TSK-20261212-002-slim-refactor-f98-v1.0.md：状态 P5 待收尾 → 已归档/冻结（F-105 T4）。留置原目录（BDD 门禁 B5「归档目录含 catalog 且仅保留最新任务书」钉住 90-archive/10-task 恰为历史六份，新 TSK 入档会破门禁；10-task/40-log 本就不计入活跃扫描）。
- docs/10-task/TSK-20261212-003-mirror-sync-prefix-f99-v1.0.md：状态 执行中 → 已归档/冻结（F-105 T4）。留置原目录（同上）。
- docs/40-log/LOG-20261217-001-landing-increment-no-overwrite-f105-v1.0.md：状态 生效中 → 已冻结（T1-T3 完成）。留置 40-log（F-105 流水仍在收尾）。
- 活跃保留：docs/00-guide/GUIDE-main.md、docs/20-design/DSN-overview.md、docs/60-reference/REF-20261214-001/002（docker-v3 在用参考，门禁允许 REF-* 在册）。

## 4. F-105 T1-T4 全程摘要

- T1 Excel 测试别名组（demo-plain/demo-enc）入库，7 列口径生成器/校验器适配（36091f5 内）。
- T2b 打包链 manifest 唯一/单一 mirror 落位/落位增量不覆盖/unpack 落位路径归一 + run-tests 51/51（286931f，BDD 314 OK）。
- T3 checkout 本地对象命中统计 + reference 符号链接约定 + checkout -B main 免远端锚（286931f）。
- T4 本 LOG：docs 历史日志归档 18 份、catalog.md 重生成、TSK/LOG 状态行冻结、GUIDE-main 无失效内链（未引用任何被移文件）。

## 5. 校验与提交

- BDD 全量（仓库根 tests.test_bdd_features）后台跑通后提交；文档门禁 B5（活跃文档扫描/归档目录/catalog.md/内链）以门禁代码为准。
- 提交分支 feat/pack-single-manifest，身份 zeek.zhao（仓库局部配置）。
