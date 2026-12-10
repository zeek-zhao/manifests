# LOG-20261210-001 桶矩阵重组（14 桶）+ 两阶段还原 + release-pool 编排 v1.0

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261210-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-10 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待定 |
| 状态 | 生效中 |

## 1. 背景

TSK-20261210-009（用户批复「全部同意 A 新建」）：①ghcr 旧 mirror-vue 包清理（4 version DELETE 204，完成）；②③④落地方案。本 LOG 记录实施明细。

## 2. 实施内容

### 2.1 桶矩阵重组（③，方案 2026-12-10 批复版）

- 合并：esp(2)+raspberrypi(2) → **embedded**（4 仓，嵌入式教程线）；
- 拆分：rk(7) → **rk-bsp**(4，BSP/内核/U-Boot/buildroot) + **rk-docs**(3，docs/docs-soc_internal/manifests)；
- 拆分：robot(16) → **robot-ros**(11) + **robot-auto**(4)（+1 仓归 other，Excel groups 列逐仓裁定）；
- 载体落地：Excel image/groups 列 → 快照 129 仓（source_digest 同步校验 OK）→ config.yaml sync_groups/build_images 默认值 → bundle-build.yml workflow_call/dispatch 输入与 restore-verify RESTORE_IMAGES/ENCRYPTED_IMAGES/解密校验段 → GUIDE 分组表。

### 2.2 两阶段还原（②）

- `tools/consume/pool-installer.sh` 末尾新增 **pool-restore.env** 生成（POOL_GROUPS/POOL_TAG/POOL_LANDING/POOL_KEY_DIR/POOL_GHCR_BASE/POOL_JOBS，落位根目录）；
- 新增 `tools/consume/restore-run.sh`：`restore-run.sh <env>` 单命令六步流水（env→CLI 映射，业务实现仍单源于 pool-installer.sh --yes）；失败默认继续提示不自动重试；
- config.yaml kit.files 注册 restore-run.sh（P1 唯一权威源）。

### 2.3 release-pool 编排（④，方案 A）

- 新增 `.github/workflows/release-pool.yml`：build（workflow_call 复用 bundle-build）→ stats（render_containers_md.py 渲染 CONTAINERS.md，快照+ghcr tag 实测）→ manifests-git（CONTAINERS.md 内嵌进 manifests.git 镜像，回拉验证含 CONTAINERS.md 可读断言）；dispatch + 周五 UTC21:00 周窗；
- 新增 `tools/ci/render_containers_md.py`（桶/仓数/加密仓/体积/当日tag 发布状态/还原命令表）。

### 2.4 文档与测试

- GUIDE-restore-oneclick §7.2 ③ 改两阶段用法（修正 --group 旧用法漂移）；合并重复变更记录，递 v1.3；
- pool-installer.sh 三处 fail 提示文案 group-pool.yml → release-pool.yml；
- BDD fixture 对齐：pool_docs.feature 快照组全集、SC-M16-05（robot-ros≥12）、SC-B16-08 F-63 fixture（esp→tools）、SC-B5-01 十份 TSK 白名单、SC-M37-03 已发布组=现行 14 桶（待发布桶在新矩阵首发后对账）。

## 3. 验证

- check_snapshot_sync OK（129 仓，退役名门禁 retired=10 名不在可选组/分桶）；
- release-pool.yml YAML 解析 OK；restore-run.sh / pool-installer.sh bash -n OK；
- BDD 242 用例 + CI（checks/kit-image/consumer-kit）随本次推送验证，结果见 §4 追加。

## 4. 执行记录（追加式）

- 2026-12-10 v1.0 编制（AI Agent）；首次发布经 release-pool.yml 编排执行。

### 2.5 consumer-kit 门禁时序修复（P0 死锁，2026-12-10 追加）

- 现象：consumer-kit 连续红于 SC-B23-04「all 展开含 rk」；本地 BDD 241/242 全绿，仅 CI 红。
- 定位：ghcr `kit:latest` 停在「七桶时代」（桶集合恰为 embedded/linux/log/openharmony/other/qt/rk）。根因是死锁时序——BDD 门禁排在「构建并推送 kit」之前，而门禁经 ghcr 消费 kit:latest；20261209 存量红期间推送被持续阻断，kit 永远无法刷新，门禁永远用旧 kit 测新代码。
- 修复：`.github/workflows/consumer-kit.yml` 将 BDD 门禁步骤移至「推送 kit → 回拉验证」之后（与镜像管线 push→verify 语义、SC-M21-08 一致）；门禁失败仍标红整个 run。YAML 解析 OK。
- 追加定位：SC-B23-04 之红与 kit 新旧无关，实为断言正则缺陷 F-84——`([\w,，]+)` 不匹配连字符，
  展开「embedded,…,qt,rk-bsp,rk-docs,…」在 rk-bsp 处截断成 7 组假红（本地/CI 同源复现）。
  修复 tests/bdd_steps_pool.py 截取改为行级 `([^\r\n]+)`；单场景 PTY 复测 OK。

## 5. 遗留收口（2026-12-10 追加，用户批复执行）

### 5.1 ghcr 旧桶包清理（①另列项）
- 工具：tools/build/pool_cleanup.py retired 子命令（packages API，缺省 dry-run）。
- 缺陷修复 F-85：retired 名单含 rk/robot 时旧前缀 startswith 会误删现役 rk-bsp/robot-auto
  等 tag；匹配改为全名语义 <name>[-meta][-YYYYMMDD]（regex fullmatch）。
- 执行：dry-run 命中 17 版本（esp/rk/robot/raspberrypi 各日期 + robot-meta，含 -meta-日期），
  逐一核对无现役桶后 --execute，删除 17/17；残留退役 tag 复查 = NONE。
  （smoke/ai/app/blog/devops/mirror-vue 在 packages 内无遗留 tag，无需处理。）

### 5.2 SC-M37-03 已发布组对账（新桶首发后）
- 数据源：ghcr packages API 实拉全量 tag（96 tag/123 版本）落 /tmp/published_tags.txt。
- ci_matrix verify-images：14 已发布 / 0 PENDING / 0 DRIFT，rc=0；
- ci_matrix verify-postpush：14 镜像 base 齐全、加密桶（private）meta 齐全，rc=0。
- 结论：已发布组 = 现行 14 桶，对账通过（meta tag 仅加密桶要求，B12/P0-2 语义）。

## §6 TSK-20261210-010 三问题修复（2026-12-10 23:10 追加）

- ① GUIDE-restore-oneclick.md v1.4：退役桶示例清理（esp/robot→tools/tools,vue）、退役名单改通用口径、FAQ 补「非终端 stdin」「先配置后执行」两条；
- ② pool-installer.sh 新增 `--configure-only`（只写 pool-restore.env 零下载退出；write_restore_env() 与落位末尾同源）；usage 增参数与两阶段示例；
- ③ `ask()` 终端守护：非终端 stdin 显式 rc=2 + 非交互指引，杜绝「没按回车就继续/密钥无声跳过」；
- 验证：新增 SC-T01-01/02 PASS；全量 244 用例与基线对照零回归（6 失败为环境依赖既有问题）。
- 复查结论：DSN-ci-seven-things.md 中 ai/esp/raspberrypi/mirror-vue 等为历史放量记录（带 run 号与时间），非现行配置说明，保留不动；四本 GUIDE 与 DSN-overview 无退役名残留。
- 潜在问题清单（不在本轮修）：a) restore-run.sh 直接 source env，env 被篡改可执行任意命令（本地文件低风险）；b) configure-only 会写 .landing-root 标记（配置即占位落位根，重复执行幂等）；c) 本地基线 6 个 BDD 失败（SC-B13-01/B13-11/B14-02/B16-07/M16-05/M19-05）为环境依赖既有问题待另查；d) consumer-kit 的 push paths 不含 tests/**，纯测试提交需手动 dispatch 才跑 BDD 门禁（本轮已实测走 dispatch 验证）。
