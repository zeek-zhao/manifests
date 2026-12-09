# DSN-20261208-001 工程全功能 CI 工作流并发设计方案 v1.0

| 文档属性 | 内容 |
|---|---|
| 编号 | DSN-20261208-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待审（审核通过后方可实施） |
| 状态 | 草稿（**已过时**：本 ci.yml 全套设计未落地，被《DSN-ci-seven-things》CI 七件事设计取代） |
| 审查基线 | 新拉代码目录 /home/jenkins/zeek_work/manifests-review-20261208（main @ 385fe47，只读未改） |
| 关联 | 健康检查报告（reports-manifests-health-review-20261208.md）、WF-0 设计（reports-ci-excel-generate-and-local-sync-v1.md）、并发套件初版（reports-ci-validation-design-v1.md） |

## 1. 功能盘点（现状，只读审查结论）

### 1.1 现有 10 个 workflow

| workflow | 触发 | 覆盖功能 | 缺口 |
|---|---|---|---|
| ci.yml | push/PR 全分支 | pre-commit 钩子集 + pyflakes + 内链 + BDD（排除 publish-state） | 单 job 串行，慢；未显式跑 ruff/单测 |
| consumer-kit.yml | dispatch + push main 路径 | kit 打包（ctd-decoder/pool_restore/kit_pull）+ 推 ghcr :kit | kit checksums 校验缺失 |
| excel-autofill.yml | dispatch | autofill_repos.py 回填 GitHub 事实 | — |
| excel-sync.yml | push main + 周六 cron | 快照再生成 + [skip ci] 提交 | 绕过主门禁（P1） |
| excel-validate.yml | dispatch | validate_manifests_xlsx --normalize → excel/update-* 分支 | 不支持定期 |
| group-pool.yml | 周一 cron + dispatch + workflow_call | image 矩阵构建/加密/推送/回拉校验 | 与 pool-e2e 共用 concurrency 互 cancel（P0） |
| pool-drill.yml | 周日 cron | kit_pull + checksums + esp 桶还原抽验 | 匿名拉取无 GH_PAT 回退 |
| pool-e2e-quick.yml | 每日 cron | kit_pull → installer 活跃桶 → mirror → 断言 | 无重入保护 |
| pool-e2e.yml | 周一 cron + dispatch | 全链 L2/L4（含 private 加密）+ e2e_assert | 无 timeout/concurrency |
| testenv.yml | dispatch + push 临时分支 | testenv 镜像构建推送 | 分支白名单过期 |

### 1.2 未被任何 workflow 覆盖的工具功能

| 工具 | 功能 | 现状 |
|---|---|---|
| tools/sync/stats_report.py | 动态拉 GitHub 指标写 Excel 动态统计 sheet | 无 workflow |
| tools/sync/sync_self_repos.py | 自有仓事实同步（dry-run 可用） | 无 workflow |
| tools/build/pool_cleanup.py | ghcr 版本清理（keep_versions=2） | 无 workflow（只有手动） |
| tools/generate/check_md_links.py | 仅在 pre-commit 内联 | 无独立入口 |
| tools/tests/test_generate_manifests.py | 生成器单测 | ci.yml 未跑 |
| tools/sync/fake_registry.py + accept_restore.py | 离线 L2 假 registry E2E | 仅 pool-e2e L2 内嵌，无独立免 ghcr 快速链 |
| tools/consume/pool_orchestrator.py | plan/verify/run 编排 | 仅 L2 内嵌 |

### 1.3 BDD 资产（并发切分依据）

23 个 feature 文件、248 个场景；tag 前缀分布：SC-M16(13)、SC-B13(13)、SC-B16(12)、SC-M35(11)、SC-B17(11)、SC-M32/M23/M21/M19/B10(各8)、SC-M33(7)、SC-M31/M22/M17/B23(各6)、SC-M34/M24/B18/B14/B12(各5)、其余 2-4 个；`@publish-state` 2 个（发布态，需 GH_PAT）。

## 2. 设计原则

1. **一切可并发**：门禁按工具切 job（matrix），BDD 按 feature 分片（matrix shard），互不依赖。
2. **并发不互踩**：每个 workflow 独立 `concurrency.group`（含 ref/run_id），被调用方（workflow_call）用独立 key，杜绝 group-pool 与 pool-e2e 互 cancel（P0-I3）。
3. **全部 timeout**：每个 job 显式 timeout-minutes（门禁 10 / E2E 60 / 构建 120）。
4. **零假绿**：门禁 fail-closed；`@publish-state` 与写操作一律走 dispatch + GH_PAT，不混入 PR 门禁。
5. **离线优先**：优先用 fake_registry.py（L2）做无 ghcr 依赖的快速 E2E，每日巡检才碰真 ghcr（规避封禁 P1-O4）。
6. **文档先行**：每个 workflow 落地时配 LOG，提交身份 zeek.zhao（AGENTS.md §2/§6）。

## 3. 工作流全景（16 条，含并发分组）

### 第一组：PR 门禁（并发矩阵，PR/push 即跑，总时长 ≈ 最慢单 job）

**WF-A `gate-pr.yml`**（新建，替代/补充 ci.yml 的串行单 job）
matrix 8 个并行 job，全部 timeout 10：
| job | 内容 | 对应功能 |
|---|---|---|
| lint | ruff check（F/E4 → 渐进 B/S）+ pyflakes | 代码静态 |
| fs-hygiene | check-xml / check-json / pretty-format-json / eof / trailing-ws / mixed-eol | 文件卫生 |
| excel-generate | generate_manifests.py --excel --check | Excel→manifests |
| excel-validate | validate_manifests_xlsx.py（不带 --normalize，只校验） | Excel 规则 |
| catalog | catalog_to_markdown.py --check | catalog.md 一致 |
| snapshot | check_snapshot_sync.py | 快照同步 |
| links | check_md_links.py | 文档内链 |
| unittest | unittest tools/tests/test_generate_manifests.py + BDD 快子集（bdd_gate/pool_docs/pool_governance/pool_tags，无网络） | 单测+轻 BDD |

concurrency: `gate-pr-${{ github.ref }}`；paths 过滤减少空跑。

**WF-B `bdd-shard.yml`**（新建，PR 标签 `bdd-full` 或 dispatch 触发）
matrix 按 feature 文件分 6 片并行（每片 ≈40 场景）：build 类 / consume 类 / mirror+lfs / installer+ops / restore_p0 / 其余；timeout 30；`BDD_EXCLUDE_TAGS=publish-state`（publish-state 归 WF-H）。

### 第二组：生成/同步链（写 Excel 侧，均可独立并发）

| WF | 文件 | 触发 | 内容 |
|---|---|---|---|
| WF-0 | excel-generate-local-sync.yml（已设计，见关联文档） | PR/push main/dispatch | 生成 + 两 sample 仓本地同步（只读） |
| WF-C | excel-stats.yml（新建） | 周日 cron + dispatch | stats_report.py（动态统计 sheet）→ 生成 excel/update-* 分支（同 excel-validate 模式，不直推 main） |
| WF-D | excel-selfsync.yml（新建） | dispatch | sync_self_repos.py --dry-run 输出报告 artifact；真跑需 dispatch 确认参数 |
| WF-E | excel-validate 定期化（改造现有） | 加 weekly cron | 归一化 → excel/update-* 分支 |

### 第三组：构建链（ghcr 侧，重度并发）

**WF-F `group-pool`（改造）**：矩阵 job 按 image 并行已具备；修复项：
- concurrency key 改 `group-pool-${{ github.run_id }}`（schedule/dispatch 各自独立），**workflow_call 时改 `group-pool-called-${{ github.event.workflow_run.id || github.run_id }}`**，与 pool-e2e 解耦（P0-I3 修复）；
- 每 job timeout 120；action pin SHA（P0-I1）。

**WF-G `pool-cleanup.yml`**（新建）：周六 cron `pool_cleanup.py --execute --keep 2`（先 dry-run 输出再 execute 两 job，dry-run 红灯则不删）；concurrency `pool-cleanup`（全局单飞，防并发删除）。

**WF-H `publish-state.yml`**（新建，dispatch only + GH_PAT）：跑 `@publish-state` 2 个场景 + ci_matrix verify-images / verify-postpush 发布态断言；这是唯一允许碰发布态的 workflow。

### 第四组：消费链（E2E，离线优先分级）

| WF | 级别 | 依赖 | 触发 | 内容 |
|---|---|---|---|---|
| WF-I `e2e-offline` | L2 假 registry | 无网络 | PR 标签 e2e / dispatch | fake_registry.py publish+serve → accept_restore.py → e2e_assert --check-encryption（临时密钥）；**免 ghcr、免疫封禁**；timeout 30 |
| WF-J `pool-e2e-quick`（改造） | L3 真 ghcr | ghcr | 每日 cron + dispatch | 现链 + GH_PAT 回退 + concurrency + timeout 45 |
| WF-K `pool-e2e`（改造） | L4 全链 | ghcr | 周一 cron + dispatch | 现链；concurrency 独立 `pool-e2e-${{ github.run_id }}`；与 WF-F 解耦 |
| WF-L `pool-drill`（改造） | 巡检 | ghcr | 周日 cron | 现链 + GH_PAT 回退 |
| WF-M `kit-verify.yml`（新建） | 套件完整性 | ghcr :kit | consumer-kit 推送后 workflow_run 触发 | kit_pull → sha256sum -c checksums.txt → pool_restore.py --list/--list-groups/--check-key 三断言；补 checksums 缺口 |
| WF-N `installer-noninteractive.yml`（新建） | 非交互套件 | ghcr | dispatch + push tools/consume/** | installer `--yes --group esp` / `--list-only` / `--plan-only` / 无 key 加密仓阻断路径 四个并行 step；即初版设计的 WF-2/WF-4 合并 |

### 第五组：基建

| WF | 内容 |
|---|---|
| WF-O `testenv`（改造） | 分支白名单收敛 main；镜像 pin digest |
| WF-P `ci-self.yml`（新建） | workflow 自检：所有 yml actionlint + pin-SHA 检查 + concurrency/timeout 存在性断言（防新增 workflow 退化） |

## 4. 并发关系图（谁和谁真并行）

```
PR/push ──┬─ gate-pr (8 matrix jobs 并行)          ←─ 互相无依赖
          ├─ bdd-shard (6 shards 并行, 按需)
          ├─ WF-0 excel-generate-local-sync
          └─ e2e-offline (L2, 免网络)

定时 ──────┬─ pool-e2e-quick(每日05:00)             ← 各自独立 concurrency
          ├─ pool-drill(周日) / excel-stats(周日)
          ├─ group-pool(周一19:00) ──workflow_run──→ kit-verify
          └─ pool-e2e(周一21:00, 与 group-pool 已错峰+解耦)

dispatch ── excel-autofill / excel-selfsync / publish-state /
           installer-noninteractive / pool-cleanup(全局单飞)
```

互斥点仅两处（按设计保留）：`pool-cleanup` 全局单飞；`excel-validate/stats` 写同一 `excel/update-*` 分支族（靠时间戳分支名天然错开）。

## 5. 设计决策点（待确认）

1. **WF-A 是否替换 ci.yml**：建议保留 ci.yml 作为兜底（all-branch push），WF-A 只挂 PR + main；两套并存或合并，需用户定。
2. **bdd-shard 触发策略**：每个 PR 都跑全量 248 场景（约 +10 分钟）还是仅标签/dispatch？建议默认轻子集，标签 `bdd-full` 跑全量。
3. **stats_report 定期写分支**是否接受（会创建 excel/update-* 分支族，和 excel-validate 同模式）。
4. **pool-cleanup --execute 自动化**涉及真删 ghcr 版本，建议先 dry-run 周报一个月再启用 execute。
5. **改造现有 workflow**（group-pool/pool-e2e/pool-drill/testenv 的 concurrency/timeout/PAT 回退）属于对现有文件的修改，按 AGENTS.md §1 需要用户确认后再动。
6. 新 workflow 是否沿用「每条一个独立变体分支」交付（同 WF-0 模式），还是合并到一个 `ci/full-suite` 分支分批提交。

## 6. 实施顺序建议

1. WF-A gate-pr（收益最大：PR 门禁从串行 → 8 并行）
2. WF-I e2e-offline（免疫 ghcr 封禁，补离线快速回归）
3. WF-M kit-verify + WF-N installer-noninteractive（补功能缺口）
4. WF-C/D excel-stats/selfsync（补 sync 链缺口）
5. 改造类（WF-F/J/K/L/O 修复项）——涉及现有文件，待第 5 节确认
6. WF-P ci-self（防退化护栏）最后收尾

## 7. 声明

本方案基于只读审查（未修改任何代码/workflow）；所有「新建/改造」均为待执行项，未声称已落地或已验证。审查中发现的 P0/P1 问题（密钥入库、F-88 副本不一致、action 未 pin、无 timeout 等）已融入上述各 WF 的修复项，完整清单见关联的健康检查报告。
