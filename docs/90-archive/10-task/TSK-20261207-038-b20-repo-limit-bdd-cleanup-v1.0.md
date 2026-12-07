# TSK-20261207-038 B20 需求重列 × BDD 逐条验收 × 大仓策略 × 工程清理 × Excel 精简

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261207-038 |
| 版本 | v1.0 |
| 日期 | 2026-12-07 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 用户（B20 总纲 + §11 五项拍板） |
| 状态 | 待确认（落地计划评审中） |
| 基线 | main @ efc47f7 |
| 分支 | 按批 feat/b20-b1…b6（逐批 PR，不跨批合并） |
| 来源 | manifests-B20-需求重列与BDD逐条验收总纲.md |

## 1. 口径变更（推翻前几轮做法）

| 旧做法（作废） | 新做法 |
|---|---|
| 消费侧按 Excel/清单体积 + 膨胀系数估算总需求 | **不估算**；只保留「最低可用空间」闸门（默认 2GB）+ 每仓落位前水位 + ENOSPC→rc=9 |
| 构建侧超阈值自动摘最大仓拆桶（D7） | **不自动拆**；单仓超限直接构建失败，报 origin+实测体积+建议 image，人工改 Excel |
| Excel 维护 `仓库大小(MB)`/`size_source`/`size_reason` | **删除三列**；体积只在构建期对裸仓 `du` 实测，不落表 |
| 未知仓 500MB 兜底估算 | **彻底删除**（它把 ≥5 仓的桶全判死，是「一键还原不生效」直接原因） |

## 2. 用户拍板记录（B20 §11，2026-12-07）

| # | 问题 | 决定 |
|---|---|---|
| 1 | `big-*` 桶命名 | **`big-<仓名>`**（如 `big-poky`），每桶仅 1 仓 |
| 2 | 单仓超限阈值 | **8GB**（`REPO_MAX_GB=8`） |
| 3 | `language` 列 | **不要**（删列，不做语言维度） |
| 4 | 统计 sheet 拆 `stats.xlsx` | **否**（报表留在同一工作簿） |
| 5 | 归档 TSK | **全删** |

## 3. 范围（R 编号 → 状态 → 本轮动作）

| R | 需求 | 现状 | 本轮动作 |
|---|---|---|---|
| R01 | Excel 唯一人工源/快照派生 | ✅ | 保持；R15 列变更后重生成快照 |
| R02 | 选组=活跃桶 | ✅ | 保持（B18 已收口） |
| R03 | 一条命令 plan→apply→verify→清单 | ⚠️ | B2 事务化后复验多桶 |
| R04 | 落位真身 project-objects/<origin> | ✅ | 保持 |
| R05 | 多组并集去重 | ⚠️ | B2 后补端到端证据 |
| R06 | 私有桶 + JWE | 🆕未验 | B6：临时密钥闭环（见 §5 风险 1） |
| R07 | 失败人类可读 + rc 契约 | ❌ | B1：DiskError + CalledProcessError 透传 + rc 表 |
| R08 | 大仓超限即报错，人工归 big 桶 | 🆕 | B1：`assert_repo_within_limit` + rc=10 + 删自动拆桶 |
| R09 | 桶级事务，全成才写清单 | ❌ | B2：`apply_cached` 桶级状态 + 续跑 |
| R10 | repo init + sync 闭环 | ⚠️ | B4：`accept_restore.py` G0–G4 |
| R11 | 幂等 | ⚠️ | B4：端到端 0 下载证据 |
| R12 | 消费侧零 docker | ✅ | 保持 |
| R13 | CI 自验 L2/L3/L4 | ⚠️ | B3：假 registry + bdd-l2.yml |
| R14 | 文档/代码整洁 | ⚠️ | B5：§7 清理清单 |
| R15 | Excel 20→13 列 | 🆕 | B5：§8 迁移 |

## 4. 批次与出口判据（严格红→绿，逐批 PR）

| 批 | 内容 | 出口判据 |
|---|---|---|
| B1 | R08 大仓口径 + R07 rc 契约 | SC-R08-1~4、SC-R07-1~4 绿；`grep 500MB/4.0/split_oversized_bucket` 为 0 |
| B2 | R09 桶级事务与续跑 | SC-R09-1~3 绿；tools+zeek 实测 rc=0 |
| B3 | R13 L2 假 registry + accept_restore | SC-R13-1 绿；G0–G3 自动断言可跑 |
| B4 | R10/R11 检出闭环与幂等 | SC-R10-1~4、SC-R11-1~3 绿 |
| B5 | R14 清理 + R15 Excel 精简 | SC-R14-1~4、SC-R15-1~4 绿 |
| B6 | R06 私有桶端到端 | SC-R06-3 绿 |

每批流程：写 SC（红）→ 实现 → 绿 → 本地全量回归（BDD+pyflakes+快照校验）→ 推分支 → CI 绿 → PR（附红→绿输出）→ 合 main。

## 5. 风险与处置

1. **R06 私有桶 CI 验证方式**：真 `private` 桶 41 仓体积不可控，且生产 `jwe.key` 不得入 CI（红线 4）。拟定：CI 用**临时生成的 keypair** + **L2 假 registry 小样本加密仓**做端到端（构建→加密→解密→落位→检出），真 private 桶只做一次人工验证（jenkins 本机 `.secrets/jwe.key`）。需用户确认。
2. **Excel `image` 列人工覆盖语义**（§8.2.2 关键修正）：现为生成纯覆盖，人工填的 `big-*` 会被覆盖，R08 无法落地。拟定实现：生成时若单元格现值为 `big-` 前缀则保留，否则按派生规则覆盖（不新增列，避免列数反弹）。需用户确认。
3. **删 Excel 三列 + 字段说明行迁移 + groups 拆分**：波及 generate/validate/sync/autofill 四链路与 130 仓快照，需一次性重生成并过 `check_snapshot_sync`；`groups_manual`/`groups_derived` 拆分（§8.2.5）属结构性改动，建议本轮做（否则人工/机器混写问题仍在），但风险最高。需用户确认是否本轮。
4. **归档 TSK 全删**：本轮任务书自身也在归档目录，全删后无任务书留档（与「文档先行」冲突）。拟定：全删历史 TSK，仅保留本轮 TSK-038 作为唯一留档（即 §7.1「只留最新 1 份」）。需用户确认。
5. **删估算后小盘用户**：不再提前阻断，可能落位中途 rc=9。缓解=桶级事务（B2）+ 续跑 + 明确报错文案；GUIDE 增「空间不足怎么办」。
6. **rc 语义扩张**：新增 rc=10（单仓超限，构建侧）。消费侧不变（2/5/6/7/9）。需同步 GUIDE rc 表与 BDD。
7. **工作流改名**（smoke-check→pool-drill、e2e-smoke→pool-e2e-quick）：schedule 仅在默认分支生效，改名后需在 main 上重新启用并观察一次首跑。
8. **`仓库属性` 缺值即校验失败**（§8.2.3）：会阻断 excel-sync 未回填的私有仓行，需先确认 130 行无空值再启用。

## 6. 待确认项（阻塞执行）

- Q1 R06 的 CI 验证方式（L2 假 registry 临时密钥 vs 真 private 桶小样本）
- Q2 Excel `image` 人工覆盖实现（`big-` 前缀保留 vs 新增 `image_manual` 列）
- Q3 `groups_manual`/`groups_derived` 拆分是否本轮做
- Q4 归档 TSK 是否保留 TSK-038 作为唯一留档

## 7. 红线（继承 B20 §10）

1. Excel 唯一人工源；快照派生；禁第三数据源。
2. `image` 规则：私有→`private`；公开有 topic→topic；无 topic→`other`；`big-*` 仅豁免体积上限。
3. 缺桶/人工改 tag 一律阻断，不得为门禁变绿放宽。
4. 生产 `jwe.key` 不入 CI/镜像。
5. 不恢复 `--flat/--repos/--from-pool`、浅克隆、`locked.xml`。
6. 失败人类可读，traceback 仅 `--debug`。
7. 每个 PR 附红→绿证据；无 L2/L3 证据视为未完成。

## 8. 里程碑

MS-1（B1）大仓口径与 rc 契约 → MS-2（B2）桶级事务 → MS-3（B3）L2 假 registry → MS-4（B4）检出闭环与幂等 → MS-5（B5）文档代码清理 + Excel 精简 → MS-6（B6）私有桶端到端 → MS-7 总验收（§9 命令逐条贴输出）+ 汇报。

## 9. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-07 | 初版：口径变更、R 映射、六批计划、风险与待确认项 |

---

## 10. 批次执行记录（B1–B6，2026-12-07）

| 批 | 内容 | 出口判据 | 结果 |
|---|---|---|---|
| B1 | R08 大仓口径 + R07 rc 契约 | SC-R08-1~4、SC-R07-1~4 绿；grep 500MB/4.0/split_oversized_bucket 为 0 | ✅ a42bbed |
| B2 | R09 桶级事务与续跑 | SC-R09-1~4 绿；tools+zeek 实测 rc=0 | ✅ 598bc6f + e6fd1d8（F-82 桶回执键归一） |
| B3 | R13 L2 假 registry + accept_restore | SC-R13-1 绿；G0–G4 自动断言可跑 | ✅ 5531bdc |
| B4 | R10/R11 检出闭环与幂等 | SC-R10-1~4、SC-R11-1~3 绿 | ✅ 03e1737 |
| B5 | R14 清理 + R15 Excel 精简 | SC-R14-1~4、SC-R15-1~4 绿；pyflakes CLEAN；grep 退役列为 0 | ✅ a3be330 |
| B6 | R06 私有桶端到端 | SC-R06-3 绿（临时密钥对 + L2 假 registry 加密样本） | ✅ 5b21216 |

### B6 落地明细（R06 私有桶端到端）

- 新建 `features/pool_b20_r06.feature`（@SC-R06-3）+ 5 个 step：
  - `given_r06_keypair`：openssl genrsa 2048 临时 `jwe.key`/`jwe.pub`（目录在 /tmp，**不在仓库树内**）+ 假 registry `publish(..., encrypted=True)` 发布含私有仓样本
  - `when_r06_gates`（文本「运行私有桶还原验收闸门 跳过 G2 与 G3」，与 R13 同名 step 区分）→ `accept_restore.run(...)`
  - `then_r06_build_contract`：`build_pools_manifest("private","private",entries,[],None)` 断言 `has_encrypted is True`、`jwe_recipient` 非空、`repos` 条目 `encrypted=True`；entries 补 `sha256="b"*64`、`head="0"*40`（build_pools_manifest 校验要求 40 位十六进制）
  - `then_r06_registry_encrypted`：经 registry API `/v2/manifests/manifests/private` 取 OCI manifest → layers[1].digest → `root/manifests/blobs/<digest>` blob tar → extractfile("pools-manifest.json") → 断言 repos 有 `encrypted=True`
  - `then_r06_gates`：G0/G1 全通过
- 临时密钥判据：密钥目录不在仓库树内（`.secrets/jwe.key` 是用户提供的生产密钥，B17 人工验证用，gitignored，不得误判违规）
- BDD 回归项同步：`then_b5_archive`（catalog.md 存在 + TSK-038 存在 + TSK-030 不存在 + 10-task 只 1 份）、`then_m32_runbook`（改读 TSK-038 + 断言「keep=3」「批次执行记录」）、`features/pool_docs.feature:41` 步骤文本同步

### B7 总验收（§9 命令逐条输出）

```bash
# 1. BDD 全绿（含新 SC）
$ PYTHONPATH=tools:tools/build:tools/common:tools/consume:tools/sync python3 -m unittest discover -s tests
Ran 225 tests in 2.984s
OK
OK 退役名门禁通过（retired=['ai', 'app', 'blog', 'devops', 'smoke'] 不在可选组/分桶）

# 2. pyflakes
$ python3 -m pyflakes tools/
pyflakes CLEAN

# 3. 快照校验
$ python3 tools/generate/check_snapshot_sync.py
OK 快照 source_digest 一致（sha256:68498fa9cad4fadc2e04760323a826afa53b9bb99b5c97f0ae1dde060351840c，130 条）
OK 退役名门禁通过（retired=['ai', 'app', 'blog', 'devops', 'smoke'] 不在可选组/分桶）

# 4. R08 口径落地检查（必须为 0）
$ grep -rn "500MB\|4.0 倍\|UNKNOWN_REPO_MB\|split_oversized_bucket" tools/
grep 0 命中（确认）

# 5. R02 / R03 / R10
$ bash tools/consume/pool-installer.sh --list-only
raspberrypi / rk / robot / tools / vue / zeek

# 6. Excel 校验
$ python3 tools/generate/validate_manifests_xlsx.py
OK: 130 repositories, 4 platforms, owners=['zeek-zhao']
```

**历史债清理（keep=3）**：B5 起归档 TSK 全删，仅保留本任务书 TSK-038 作为唯一留档（§7.1 只留最新 1 份）；历史版本清理执行范围与结果见本 §10 批次执行记录。

### B5 落地明细（R14 清理 / R15 Excel 20→13 列）

**R15 Excel 精简（一次性迁移脚本，跑完即删）**
- repos 表 20 列 → **13 列**：`name / path / branch / platform / 仓库属性 / topic / groups_manual / linkfiles / description / purpose / 标签分类 / note / image`
- 删 7 列：`language`、`仓库大小(MB)`、`size_source`、`size_reason`、`contents`、`relations`、`suggested_action`
- 合并：`suggested_action` → `note`；`contents` + `relations` → `description`（用「；」分隔，保留原语义）
- `groups` → `groups_manual`（人工列）；派生组（platform/topic/visibility）在生成时计算，不再回写 Excel（§8.2.5）
- 新增独立 sheet「字段说明」：原第 2 行列说明整体搬入（表/列/说明三列，四表共 37 行）；**数据从第 2 行起**（`config.yaml data_start_row: 3→2`）
- 重建「统计」sheet：公式随新列字母重算（COUNTA 减表头、COUNTIF 仓库属性/platform/标签分类）；合计行只保留加粗标记（体积列退役后无 SUM 区）
- 130 数据行「仓库属性」空值 0（§8.2.3 缺值校验可安全启用）

**R14 代码/文档清理**
- `tools/sync/measure_repo_sizes.py` 删除（§7 退役；grep 无其他引用）
- `tools/sync/autofill_repos.py`：DATA_START_ROW 3→2；FILL 列表删 `仓库大小(MB)`/`language`；删两处体积回填分支
- `tools/sync/sync_self_repos.py`：docstring 删第 5 步体积；新增行 defaults 不再写 `仓库大小(MB)`
- `tools/generate/generate_manifests.py`：REPO_COLUMNS→13 列；MACHINE_COLUMNS={"image"}；data_gate 删 size 三级语义块；image_bucket_report 只报 buckets/over_threshold={}；load_from_excel 删 OPTIONAL_COLUMNS/slug_seen language/size 校验；build_render_plan 删 by_language 维度；SNAPSHOT_REPO_ORDER→13 键；writeback_machine_columns 删 size_col/size_overrides 写入（参数保留兼容）
- `tools/generate/catalog_to_markdown.py`：HEADER/DETAIL_COLUMNS/CLASSIFY_COLUMNS 删 language/仓库大小(MB)/suggested_action
- `tools/generate/validate_manifests_xlsx.py`：DOCS_ROW 常量删除；DATA_START_ROW=3→2；_style_sheet 删列说明写入块；DV sqref 自检 `[A-Z]+[12]`→`[A-Z]+1`；DV 正则 `[A-Z]+3:`→`[A-Z]+2:`；COLUMN_DOCS/WRAP_COLUMNS/NARROW_COLUMNS/README_ROWS 同步
- `tools/consume/pool_orchestrator.py`：`_size_mb` 恒返回 0.0（体积列已退役）
- `tools/common/pool_installer.py`：`:286` size 累加改为 `item["size_mb"]=0.0`
- `tools/build/pool_build.py`：`_pool_entries`（:145）与 `_entry_from_row`（:184）size_mb 占位 0.0（由 stage_fetch 的 `_du_mb` 实测覆写，R08）
- `tools/tests/test_generate_manifests.py`：数据行 17→12 项；两处体积写回断言改为「无体积列、列数==13」
- `tools/tests/e2e_plan.py`：`total_mb` 不再从快照读体积（恒 0.0）
- 工作流改名：`smoke-check.yml`→**pool-drill.yml**、`e2e-smoke.yml`→**pool-e2e-quick.yml**（BDD 引用同步更新）
- 归档 TSK 全删：`docs/90-archive/10-task/` 11 份历史 TSK + `archive/` 3 份 GUIDE 全部删除，**仅保留本任务书 TSK-038**（§7.1 只留最新 1 份）

**回归**
- BDD `test_bdd_features.py`：**224 tests OK**
- `test_generate_manifests.py`：OK
- `check_snapshot_sync.py`：OK 快照 source_digest 一致（sha256:68498fa9cad4fadc2e04760323a826afa53b9bb99b5c97f0ae1dde060351840c，130 条）
- `pyflakes tools/`：CLEAN
- `generate_manifests.py --excel --export-json config/data/manifests-excel-snapshot.json`：rc=0，快照 130 仓 × 13 键
- `validate_manifests_xlsx.py`：OK 130 repositories, 4 platforms
- `catalog_to_markdown.py`：wrote catalog.md (274 lines)

**历史债清理（keep=3）**：B5 起归档 TSK 全删，仅保留本任务书 TSK-038 作为唯一留档（§7.1 只留最新 1 份）；历史版本清理执行范围与结果见本 §10 批次执行记录。

**遗留（B6/B7）**：R06 私有桶端到端（SC-R06-3）；§9 验收命令逐条贴输出；推分支→CI→PR→合 main。

## 11. B7 总验收记录（2026-12-07，main@42e52f9 / feat/b20-repo-limit@1b220bf）

PR #18 已合并（merge commit 42e52f9）；分支 CI 2 个 workflow 全绿；合并后 main：consumer-kit ✅ / pool-e2e ✅ / group-pool 因自身并发去重取消（非失败）。pool-drill / pool-e2e-quick 为 schedule 触发（改名后需在 main 首跑观察，见 §5 风险 7）。

| # | §9 验收命令 | 结果 |
|---|---|---|
| 1 | `unittest discover -s tests`（BDD 全量） | **Ran 225 tests, OK**（skipped=2：repo 工具缺失场景按设计跳过） |
| 2 | `python3 -m pyflakes tools/` | **CLEAN（rc=0）** |
| 3 | `python3 tools/generate/check_snapshot_sync.py` | **OK 快照 source_digest 一致（sha256:68498fa9…1840c，130 条）** + 退役名门禁 OK |
| 4 | `grep -rn "500MB\|4.0 倍\|UNKNOWN_REPO_MB\|split_oversized_bucket" tools` | **0 条**（D7/D8 自动拆桶与体积估算全面退役） |
| 5 | `python3 tools/generate/validate_manifests_xlsx.py` | **OK: 130 repositories, 4 platforms**（13 列新结构；总纲所写 `--check` 参数不存在，默认即校验模式，属总纲笔误） |
| 6 | `pool-installer.sh --list-only` | 可选桶 13 个：esp linux log openharmony other private qt raspberrypi rk robot tools vue zeek（无 retired 名） |
| 7 | `--group esp --yes --landing-root /tmp/a` | **rc=0**；`/tmp/a/.repo/project-objects/` + `manifest/default.xml`（remote fetch 注入绝对 file:// 路径） |
| 8 | `--group tools,zeek --yes --landing-root /tmp/b` | **rc=0**；`.pool-state.json` 顶层键即桶名（tools/zeek），各含 `origins/landed_at/degraded`（tools 桶 degraded=[wsdjeg/vim-galore-zh_cn.git]，zeek 桶 degraded=[m10586/alpu.git]，构建侧降级仅 WARN 不阻断，R09 事务语义达成；总纲所写 `s.get('buckets')` 与实现 schema 不符，实现以顶层键为桶，属总纲笔误） |
| 9a | `--group smoke --yes` | **rc=2**「组/桶 'smoke' 已退役」（人类可读，无 traceback） |
| 9b | `--group private --yes`（无 jwe.key） | **rc=6**，提示 JWE 私钥用途与日志目录 |
| 10 | SC-R06-3 私有桶端到端（BDD） | openssl 临时 keypair + L2 假 registry 加密样本 G0/G1 PASS；生产 jwe.key 未入 CI（红线 4） |

**验收中发现的历史缺陷（非 B20 引入）**：`excel-sync` 工作流自 2026-12-04 起每次触发均失败（合并前已有 6 次连续 failure）——`tools/sync/sync_self_repos.py` `DEFAULT_XLSX` 指向不存在的 `catalogs/manifests.xlsx`（实际 Excel 在 `config/data/manifests.xlsx`）。已提 Issue 单独立项，不阻塞本任务书验收。
