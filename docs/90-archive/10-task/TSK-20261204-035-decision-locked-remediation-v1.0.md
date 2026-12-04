| 文档属性 | 内容 |
|---|---|
| 编号 | TSK-20261204-035 |
| 版本 | v1.0 |
| 日期 | 2026-12-04 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待用户审核 |
| 状态 | 已执行（基线 main @ 09f8316） |
| 依据 | 飞书「manifests 整改总单（决策已锁定 · 可直接投喂 AI 执行）」 |

# TSK-20261204-035 · 决策锁定整改（D1~D5）

## 1. 背景与口径

基线 `main @ 09f8316`（BDD 104 + 生成器 5 全绿）。总单锁定五条决策，本任务按批次执行，不扩面、不留第二份实现。

## 2. 决策落地

### D1 消费侧彻底去 docker
- `tools/consume/pool-installer.sh`：删 docker 检测与 `docker pull/create/cp` 分支，kit 解包统一走内嵌自包含 registry-API 函数（首次 bootstrap）；新增 `kit_pull.py` 纳入 kit 分发（config.yaml `kit.files`）。
- `tools/consume/kit_pull.py`：解包唯一路径，短名补全从 `IMAGE_REPO` 派生 owner（不再写死 ghcr.io/zeek-zhao）。
- `tools/common/pool_kit.py` README 模板、`tools/common/pool_installer.py`、`README.md`、GUIDE-005/008：去 docker 消费指引，改 kit_pull.py / registry API。
- 构建侧（group-pool.yml / consumer-kit.yml / pool_build.py）的 docker build/push 保留，为全仓唯一允许出现 docker 的位置；consumer-kit 回拉验证改 kit_pull.py。

### D2 全部迁入 config/
- `keys/jwe.pub` → `config/keys/jwe.pub`；新增 `config/keys/jwe.key.placeholder`（私钥占位说明，内容绝不入库）。
- `catalogs/manifests.xlsx`、`catalogs/manifests-excel-snapshot.json` → `config/data/`；删除 `catalogs/` 与旧 `keys/` 目录。
- 路径引用同步：config.yaml、pool_config.py、generate_manifests.py、validate_manifests_xlsx.py、check_snapshot_sync.py、catalog_to_markdown.py、stats_report.py、pool_scan.py、excel-sync/excel-validate/group-pool workflow、pre-commit 四个 files 正则、README、GUIDE-003/004/006/007/008、DSN-002、docs/90-archive/catalog.md、BDD 断言。

### D3 诊断并补齐 5 个未发布组
- **根因**：`stage_fetch` 对所有平台无条件注入 GitHub PAT（`x-access-token:<tok>@`），gitee（esp/openharmony/raspberrypi）与 gitlab（rk）不认 GitHub token → clone 失败降级跳过 → 组从未产出。5 组全 public、体量可控（max openharmony 279MB < 500MB 阈值），应发布不删。
- **修复**：`pool_build.clone_url_with_auth()` 按平台注入凭证——仅 github 平台注入 PAT，其余公开仓匿名 clone。
- **CI 兜底**：`ci_matrix.py verify-groups` 校验 config.yaml 每组在快照登记 ≥1 仓，接入 group-pool.yml plan 步；空组即红。
- 新增 BDD SC-M16-04（跨平台凭证注入）/ SC-M16-05（组覆盖校验）。

### D4 环境口径统一到 vars/secrets 与 IMAGE_REPO
- pool_build.py 6 处内联 `https://ghcr.io` → `GHCR_BASE` 拼端点；`OWNER+"/manifests"` → `_manifest_repo_path()`（从 `IMAGE_REPO` 派生）。
- kit_pull.py 短名补全、pool_kit.py README 模板 → `IMAGE_REPO` 渲染。
- consumer-kit / group-pool / smoke-check / e2e-smoke workflow：owner/registry/镜像名经 `vars.GHCR_OWNER`/`vars.GHCR_BASE`/`vars.IMAGE_NAME` 注入（回退默认值保证开箱可跑），workflow 内不再有第二份环境口径；Python 侧经 `POOL_OWNER`/`GHCR_BASE` env 读同一口径。
- `pool_installer.py DEFAULT_MIRROR_FIRST` → `proxy_candidates()[0]`。

### D5 两条端到端用例
- `e2e-smoke.yml` matrix 两条：`docker=present`（CI 侧有 docker）/ `docker=absent`（移除 docker 命令，纯 registry 兜底），各跑一遍 installer 全链（kit 解包→完整性→还原对账→增量→mirror 复用→密钥失败路径）。
- 新增 BDD SC-M22-06 守护两条路径与消费侧无 docker。

## 3. 验证（全量门禁全绿）

| 门禁 | 结果 |
|---|---|
| py_compile（compileall tools + tests） | OK |
| bash -n（全仓 .sh） | OK |
| BDD（unittest discover -s tests） | 107 OK |
| 生成器单测（tools/tests） | 5 OK |
| generate_manifests --excel --check | OK |
| validate_manifests_xlsx | OK: 132 repositories |
| check_snapshot_sync | OK（132 条一致） |
| check_md_links | OK |
| catalog_to_markdown --check | up to date |
| ci_matrix plan | 15 组 |
| ci_matrix verify-groups | 15 组均登记有仓 |
| pool_kit render | OK |

## 4. 版本与交付

- GUIDE-005 v1.0→v1.1、GUIDE-008 v1.6→v1.7（正文实质变更，文件名/头部/变更记录三处一致，全局引用同步）。
- 本地提交 → `git push origin main`（token 临时注入 push URL，remote 保持干净）。

## 5. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-04 | 决策锁定整改 D1~D5 执行与全量验证记录 |
