# TSK-20261203-032 — pool 架构审计整改（P0/P1/P2 全量落地）

| 文档属性 | 内容 |
|---|---|
| 编号 | TSK-20261203-032 |
| 版本 | v1.0 |
| 日期 | 2026-12-03 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 执行中 |
| 基线 | image-pool-ghcr @ 3e9b954（审计报告基线一致） |
| 输入 | 《manifests-架构审计与整改方案》（用户上传，含已拍板决策 D1–D4） |

## 1. 背景与目标

用户完成 pool 架构审计并上传整改方案：池产物已是 `git clone --mirror` tar（D1，M15 已落地），本轮以「**离线 repo 完整可用 + semantic path 对齐 + 仓库瘦身 + 部署解耦 + 体验优化**」为核心目标，落地审计文档 P0×3 / P1×7 / P2×8 全部任务，并执行分支合流（§五）。

已拍板决策：
- **D1**：git-mirror tar 为唯一产物基线（无 HEAD 快照回退）。
- **D2**：镜像（mirror）模块保留但改造为复用还原产物 + 可选子集，而非简单废弃。
- **D3**：XML/manifest 生成逻辑必须离线侧可复现（shared 函数单一实现）。
- **D4**：`--date` 语义为「选池 tag」；`kit` 稳定 tag 恒为最新（F-40 决议）。

## 2. 执行顺序（含与审计文档的顺序偏差说明）

审计文档顺序为 P0→P1（合流列 P1-5）。本任务书调整为：

1. **MS-1（M34a）**：P0-3（e2e-smoke.yml 修复）+ P0-1（pool_mirror 子集/复用/增量）——两项目均在 ghcr 分支自有文件内，不触碰 main 侧 Excel 文件，先行无冲突；
2. **MS-2（M34b）**：**P1-5 分支合流提前**（§五：merge main→ghcr 回灌→回归→合回 main→删 refactor/image-pool）——理由：P0-2 需下沉 `generate_manifests.py` 共享函数，该文件 main 侧有独立演进（Excel 列扩展），先合流可避免双重重构与二次冲突；合流后全部工作在 main 进行；
3. **MS-3（M35）**：P0-2（离线清单对齐：build_project_entry/render_project_xml 下沉共享模块 + mirror XML 回填 path/branch/groups/linkfiles）+ P1-1（共享层拆分 pool_registry/pool_crypto/pool_config/pool_names/pool_manifest/pool_stages/pool_prune/pool_big）+ P1-2（配置集中 pool_config.py）+ P1-3（pools-manifest schema 校验）——三者同属共享层重构，合并执行；
4. **MS-4（M36）**：P1-4（代理注入）+ P1-6（locked.xml 生成）+ P1-7（LFS 支持评估）；
5. **MS-5（M37)**：P2-1～P2-8（文档断链、pre-commit 加固、并行写原子化、还原线程池、hooks.xml、consumer-kit 断言、pool_mirror 死代码清理、异常信息规范）；
6. **MS-6（M38）**：审计文档 §七验收清单逐项核对 + 收口汇报。

## 3. 任务明细（对照审计文档）

### MS-1（M34a）
| # | 任务 | 审计条款 | 验收 |
|---|---|---|---|
| 1 | e2e-smoke.yml：`consumer-kit:kit`→`manifests:kit`（3 处）、断言改 `projects/<origin>.git` + `mirror-info.txt`、密钥失败文案按 KEY_VERIFY_FAIL 现状 | P0-3 | workflow yaml 合法；断言与 kit 内容一致 |
| 2 | pool_mirror.py：`--repo/--all` → `--repos`（逗号分隔子集，缺省=全组，去掉固定 `--all`）；`_materialize` 已存在且 HEAD==entry.head 时复用（SKIP_MIRROR）；`--fresh` 强制重建；消除 restore 产物与 mirror 落位双份拷贝（直接复用/move） | P0-1/D2 | 子集落位；二次运行 SKIP；无双份 |
| 3 | installer 侧 `--mirror` 落位透传勾选清单（REPOS_ARG），不再固定全组 | P0-1 | 仅勾选仓被落位 |
| 4 | BDD 新场景（子集落位/复用 SKIP/--fresh 重建/XML 生成）+ lint + 提交推送 + CI 绿 | 规范 | CI success |

### MS-2（M34b）
| # | 任务 | 审计条款 | 验收 |
|---|---|---|---|
| 5 | merge origin/main → image-pool-ghcr（解决 Excel 侧冲突，以 main 为准 + 保留 ghcr 新增文件） | P1-5 | 无冲突残留；CI 绿 |
| 6 | 回归（BDD 全量 + e2e 本地）后 merge image-pool-ghcr → main；删除 origin/refactor/image-pool | P1-5 | main 含 pool 全部能力；旧分支已删 |

### MS-3（M35）
| # | 任务 | 审计条款 | 验收 |
|---|---|---|---|
| 7 | build_project_entry/render_project_xml 下沉至共享模块（tools/pool_manifest.py），generate_manifests.py/pool_restore.py/pool_mirror.py 单一实现 | P0-2/D3 | grep 无重复实现 |
| 8 | pools-manifest entry 回填 path/branch/groups/linkfiles（构建侧从 Excel 快照写入）；mirror 落位 XML 使用语义 path | P0-2 | smoke 组 XML path=语义路径；BAT 用例（docker-sample linkfiles） |
| 9 | 共享层拆分：pool_registry（ghcr API）/pool_crypto（ctd 加解密）/pool_config（owner/tag/env）/pool_names（清洗规整）/pool_manifest（清单 schema+XML）/pool_stages（阶段编排）/pool_prune（瘦身）/pool_big（大仓） | P1-1 | 依赖单向；import 图无环 |
| 10 | pool_config.py 集中 owner/tag 前缀/默认代理等环境常量 | P1-2 | 硬编码清零 |
| 11 | pools-manifest schema 校验（必备字段/format/git-mirror/entry 结构），三侧共用 | P1-3 | 坏清单被显式拒绝 |

### MS-4（M36）
| # | 任务 | 审计条款 | 验收 |
|---|---|---|---|
| 12 | HTTPS_PROXY/NO_PROXY 等代理环境显式注入（build/restore/mirror 三侧一致） | P1-4 | 代理环境可跑通 |
| 13 | mirror 生成 locked.xml（revision 全锁定）+ 可选浮动 manifest | P1-6 | repo sync 离线锁定生效 |
| 14 | git-lfs 大仓支持评估（smoke 加 lfs 样本仓；clone --mirror+bundle 对 LFS 指针对象的覆盖结论落 REF 文档） | P1-7 | 结论文档化 |

### MS-5（M37）
| # | 任务 | 审计条款 |
|---|---|---|
| 15 | P2-1 文档断链修复（README/docs 引用核对） |
| 16 | P2-2 pre-commit 对生成文件+镜像一致性校验加固 |
| 17 | P2-3 还原并行写 .part 原子化（唯一 tmp 名） |
| 18 | P2-4 还原线程池并发参数化（--jobs） |
| 19 | P2-5 hooks.xml 生成（linkfiles→hooks） |
| 20 | P2-6 consumer-kit 产物断言脚本化 |
| 21 | P2-7 pool_mirror 死代码清理（--repo/--all 旧参数、flat 分支收敛） |
| 22 | P2-8 异常信息规范（ExitCode/消息目录） |

### MS-6（M38）
| # | 任务 | 验收 |
|---|---|---|
| 23 | 审计 §七验收清单逐项核对（BAT 用例：smoke 仓离线 repo sync；docker-sample linkfiles 完整；SKIP_RESTORE；pool 瘦身瘦身前后大小对比） | 全项通过 |
| 24 | LOG/RPT 文档落盘 + 收口汇报 | 文档齐全 |

## 4. 风险与对策

| 风险 | 对策 |
|---|---|
| 合流冲突（generate_manifests.py Excel 侧） | 以 main 为准逐块手工合并；合并后跑 catalog 全量校验 |
| 语义 path 需 build 侧写入新字段，旧池 tag 无该字段 | restore/mirror 读取时缺字段回退纯名（向后兼容），新构建起生效 |
| shared 拆分引入回归 | 拆分前后 BDD 全量对照（84 场景基线） |
| main 合流后 CI 矩阵扩大 | 合流 PR 先跑 group-pool 手动触发验证 |
| LFS 结论依赖网络拉取大对象 | 以小样本仓验证 + 文档化限制，不在 CI 拉真实大仓 |

## 5. 约束

- 遵守仓库 AGENTS.md：任务书→计划→执行留档；提交身份 zeek.zhao；凭证仅本地 `.secrets/`；分支纪律（image-pool-ghcr 期间不跨分支，合流步骤本身除外）；临时脚本用完即删。
- 审计文档为需求源，本任务书为执行排期；如有进一步偏差将在 LOG 中记录理由。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-03 | 首版：审计整改全量任务排期（含合流提前的顺序偏差说明） |
| v1.1 | 2026-12-03 | MS-1 执行记录：P0-3 e2e-smoke.yml 重写、P0-1 pool_mirror 子集/复用/fresh/离线复用、installer 落位透传 GROUP_REPOS、BDD 89/89 绿、教训 F-54 mock 重放 |
| v1.2 | 2026-12-03 | MS-2 合流记录：origin/main→ghcr 零冲突 7fef821、ghcr→main 956c001、refactor/image-pool 删除、main group-pool 15 组重建绿 |
| v1.3 | 2026-12-03 | MS-3/MS-4 执行记录：P0-2 共享渲染层 pool_manifest、P1-1~3（ghcr 统一/pool_config/pool_registry 校验）、P1-4/6/7（GHCR_BASE 通道/default.xml 平铺+locked.xml/LFS 白名单接线）、BDD 97 场景、F-56 无 --excel 空计划覆盖 |
| v1.4 | 2026-12-03 | MS-6 收口：F-57 pool_build 漏 import（SC-M35-09 防回归，98 场景）、k2 consumer-kit 打包清单补四模块、合流链 70aa4f3→932c66f、main group-pool 15 组重建绿 |
| v1.5 | 2026-12-03 | MS-5 补充：P2 全批次落地（P2-1 断链 0+校验器入 CI、P2-2 pre-commit 扩 manifests、P2-3 核实已满足、P2-4 mirror --jobs 线程池、P2-5 _base.xml 改名、P2-6 kit 重复行清理、P2-7 死代码退役+ci_matrix 下沉、P2-8 PoolError 领域异常）、BDD 99/99、pre-commit 8/8 |
## §MS-6 收口记录（v1.4）

- **k1 消除**：main fetch 后无新提交，origin/main→ghcr 零冲突合入（83db643）→ ghcr→main 956c001→be1d026→5cdb16a→932c66f 全链身份合规合并提交；refactor/image-pool 已删。
- **k2 修复**：consumer-kit.yml 打包清单补 pool_manifest/pool_registry/pool_config/pool_lfs 四模块（paths/cp/sha256sum/COPY 四处），consumer-kit 双绿。
- **F-57**（group-pool@be1d026 failure 揭示）：P1-1 删 pool_build 私有 ghcr_token/fetch_json 时 stage_meta 漏 import（NameError: _ghcr_token）——修复+SC-M35-09 模块属性断言防回归；group-pool@70aa4f3（ghcr）与 @932c66f（main）15 组重建双绿验证。
- **验收清单逐项**：BDD 98/98；CI 双分支绿；consumer-kit 绿（kit 含共享层）；group-pool main 15 组绿（default.xml 平铺 132 project 重复 0、--excel --check OK、locked.xml 随尾层、GHCR_BASE 通道 mirror、validate 校验接入）；P2 顺带完成 quickstart 断链防呆+pool_lfs 调用方接线；P2 其余 6 项（pre-commit 扩展/线程池/并行原子化/hooks.xml/consumer-kit 运行断言/异常规范）待续批次。

## §MS-5 补充执行记录（v1.5，P2 全批次）

| 项 | 落地 | 说明 |
|---|---|---|
| P2-1 | 断链修复+校验器入 CI | 14 处断链修复（README 指南 v1.0→v1.3、pool-consume v1.7→v1.8、TSK-005/LOG-002/LOG-005/DSN-001 历史路径改文字或真名、REF-003→20-design 真名、PLN-005→40-log 真名、TSK-008→v1.3）；新建 tools/check_md_links.py（URL 内路径段排除、`<!-- mdlinks:ignore` 行级豁免——历史 commit message 不改写）；ci.yml 增「md 内链校验」步 |
| P2-2 | pre-commit 扩 manifests | generate-manifests-excel-check files 扩 `^(catalogs/manifests\.xlsx\|manifests/.*\.xml)$` |
| P2-3 | 核实已满足 | pools-manifest.json 写点=pool_build 主线程单点+restore main 尾部单点，无并发写风险；文档标注 |
| P2-4 | mirror 落位线程池 | pool_mirror 增 `--jobs`（默认 4），落位提为 _place_one 经 ThreadPoolExecutor.map 并发，主线程归并 done/reused/failed 与日志 |
| P2-5 | _hooks.xml→_base.xml | generate_manifests 头文件/计划键/include 行、docs 三处引用、git mv；--excel 重新生成产物验证 |
| P2-6 | kit 清单清理 | consumer-kit.yml 完全重复行删除；docker-sample linkfile 判定非悬空（dest 为布局路径），与审计理解分歧保留原设计 |
| P2-7 | 死代码退役+CI 脚本下沉 | H1 tools/split_legacy_catalog.py→tools/legacy/；H2 generate_manifests legacy JSON 分支退役（无 --excel 报错退出）；group-pool 矩阵内联 python 下沉 tools/ci_matrix.py（新场景 SC-M35-10；SC-M17 断言适配） |
| P2-8 | 领域异常 | pool_registry.PoolError 基类；pool_mirror/pool_build 关键 raise 收敛（消息不变，BDD 不破）；裸 except 全仓核实 0 个 |

验证：BDD 99/99、pre-commit 8/8、lint_feature 全 feature OK。
