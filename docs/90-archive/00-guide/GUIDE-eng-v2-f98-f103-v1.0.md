# v2 工程架构与维护者流程（原 GUIDE-main §1/§2/§5/§6，F-106 起冻结归档）

| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-eng-v2-f98-f103 |
| 版本 | v1.0 |
| 日期 | 2026-12-18 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 已冻结（F-106 GUIDE 瘦身，内容自 v1.20 迁出；架构细节另见 docs/20-design/DSN-overview.md） |

## 1. 工程是什么


`manifests` 以 `config/data/manifests.xlsx` 为单一事实来源，生成 repo XML 清单，并提供两条消费路径：

- **repos 表七列口径（F-103）**：`name | path | branch | platform | groups | linkfiles | description`。`groups` 双轨制：自有仓（OWNER 前缀）= `public/private`（由 CI 周期任务按 GitHub API 维护），外部仓 = topic 值；`path = <groups>/<仓名去 .git>`；image/topic/groups_manual/仓库属性/标签分类/purpose/note 列已退役（topic 并入 groups、三知识列合并进 description）；动态统计 sheet 的分布公式与图表挂 `groups` 列。

1. **标准 repo 路径**（联网）：`repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/generated/by-owner/<owner>.xml && repo sync -j30`。
2. **镜像池路径**（离线/受限网络）：仓库组打包为 ghcr 加密容器镜像池，curl 一个脚本即可交互选组、批量还原为本地裸仓池并一键检出。
## 2. v2 精简架构速览（F-98 后）


- 工具代码收敛为单体：`tools/engine/support.py`（sync/accept_restore/ci_matrix/stats/autofill 等支撑逻辑）；消费链入口为 `tools/consume/pool-installer.sh`（薄壳启动器，交互与编排）；构建链 `tools/build/pool_build.py` + `pool_scan.py` + `pool_cleanup.py`；生成链 `tools/generate/*`；共享库 `tools/common/*`（config/manifest/registry/lfs/installer/kit）。
- 全部可调参数集中于 `config/config.yaml`，脚本统一经 `tools/common/pool_config.py` 读取；BDD 场景（features/ + tests/bdd_steps_pool.py）是行为验收锚。
## 3. 维护者流程（生成/校验/构建）


```bash
python3 tools/generate/generate_manifests.py --excel [--check]   # Excel → manifests XML
python3 tools/generate/validate_manifests_xlsx.py                # Excel 结构规则校验
python3 tools/generate/catalog_to_markdown.py                    # 重生成 docs/90-archive/catalog.md
GH_TOKEN=<PAT> python3 tools/sync/sync_self_repos.py --dry-run   # GitHub 事实同步
GH_TOKEN=<PAT> python3 tools/sync/stats_report.py                # 统计 sheet 与图表
python3 tools/build/pool_build.py --group <g>                    # fetch→build→encrypt→push→meta
```

日常改动入口：CI 人工触发 `excel-validate`（excel/update-<时间戳> 分支，单提交）→ 合并 → `excel-sync` 自动刷新与重建（差异才提交）。周更分发走 `bundle-build` 手动 dispatch；`release-pool` 周六定时全量构建、`restore-pool` 抽验、`mirror-use` 工具行为验证。
## 4. 文档与门禁


- 活跃文档仅两份：本手册 + `docs/20-design/DSN-overview.md`；命名与文档头规范见 `AGENTS.md` §6。
- `docs/90-archive/` 冻结历史文档（含旧 GUIDE，带三处版本一致性门禁）；任务书在 `docs/10-task/`，操作日志在 `docs/40-log/`。
- 行为验收：`cd tests && python3 -m unittest test_bdd_features`（259 场景）；静态门禁见 `.github/workflows/checks.yml`。
## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-18 | 自 GUIDE-main v1.20 迁出工程章节（§1/§2/§5/§6），冻结归档 |
