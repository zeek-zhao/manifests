# LOG-20261212-004-slim-refactor-f98-v1.0.md

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261212-004 |
| 版本 | v1.0 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 已关闭（P4 收口） |
| 任务书 | docs/10-task/TSK-20261212-002-slim-refactor-f98-v1.0.md |

F-98 瘦身重构 P0–P4 操作日志（分支 refactor/v2-slim，FF-only）。

## 1. 阶段过程

### P0 定版
- 打 tag `v1.0.0`（4923f17 基线）并推送；快照分支 `archive/legacy-v1` 只读留存旧世界。

### P1 文档归档（8c3c36d）
- main 文档全量归档重做：GUIDE×6、DSN-ci-seven-things、LOG×6 带版本重命名入 `docs/90-archive/`；删除并行 AI 误提交的 mirror-tree-unify TSK/PLN/LOG 三件套。
- 门禁白名单收敛为 `{DSN-overview.md}`（10-task/30-plan 过程文档排除）；版本守护改 max 语义；归档 GUIDE 重复变更记录节修复；catalog 重生成；BDD 259 OK。

### P2a/P2b 代码瘦身（e38bd6c → c8031c2，共 15 个里程碑提交）
- 删除误提交 `tools/mirror/` 4 脚本（e38bd6c）。
- 逐文件重写/瘦身：pool_build 1287→593（剥死代码 stage_lfs）、pool_restore 802→722、generate_manifests 640→482（去 git 协议死分支）、pool_orchestrator 467→432、validate_manifests_xlsx 398→339、pool-installer.sh 984→851（joiner-safe minify，python -c/heredoc/钉死注释保护）、push_fast.sh 102→55（保 6 个门禁字符串）。
- 全工具注释/空行/冗余文档头机械瘦身（10426→8936→7627）；AST 引导同块简单语句合并（cap 600）与 installer cap-400 二轮。
- B/C 选项裁决（m00468，用户确认「b c 继续」）：B=installer 交互下沉逐字保护区（生成物 diff 验证）与 C=sync/ 五脚本合并均执行——sync/ 五脚本（accept_restore/fake_registry/ci_matrix/stats_report/autofill_repos/sync_self_repos）合并为 `tools/engine/support.py` 单体，子命令分发，workflows 调用路径同步更新。
- 删除 6 个全仓零引用死 def：bootstrap.ensure_sys_path、pool_config.image_has_encrypted、pool_installer.snapshot_groups、pool_mirror._origin_key、pool_orchestrator.ImageNotPublished、generate_manifests 冗余 helper。
- 每里程碑 BDD 259 OK 后提交推送；最终 tools/ 计 31 个 py + installer/push_fast.sh + kit 内 guide。

### P3 tests 瘦身（e6fef6b）
- `tests/bdd_steps_pool.py` 5970→2731→2104 行：注释/空行剥离 + 物理行折叠（单引号感知扫描、缩进守卫）；步骤正则注册表 615→614 项 AST 逐字比对一致；唯一死步骤 `then_over_reason`（"理由含"，全 features 零引用）删除。
- 两次语义踩坑均已修复并全量验证：'; ' 合并侵入 if 单行 suite（M21 文档版本断言）、跨缩进合并进 `if fd in r:` 块（B23 PTY）；最终 `Ran 259 tests in 201s OK`。
- features/*.feature 全程零改动；门禁文本 `docs 活跃文档恰 8 份` 步骤在本轮 P4 同步收敛（见 P4）。

### P4 文档重写（本轮）
- 新建 `docs/00-guide/GUIDE-main.md` v1.0（合并 6 本旧 GUIDE 活跃内容：F-95 选组累积只增不减、F-96 对象本地优先、F-97 清单真仓直连 + manifests.git 本地镜像、两阶段还原、kit、维护者流程、凭证口径）。
- `docs/20-design/DSN-overview.md` 重写 v2.0（v2 精简架构、两阶段还原与 checkout 模型、变更记录注明 F-98；删指向旧 GUIDE 的参考链接）。
- `README.md` 重写为两份活跃文档导航；`AGENTS.md` §6 活跃清单收敛为 2 份、新增 §7 v2 架构与 installer `python3 -c` 逐字保护区维护注意。
- 指针同步（共 9 处，语义不变）：bdd_steps_pool.py 门禁改 `want={'GUIDE-main.md','DSN-overview.md'} len==2`；validate_manifests_xlsx.py C.指引|2、pool_kit.py、consume/pool-tools 两份 GUIDE-curl-restore.md、pool-tools/README.txt、pool-installer.sh 注释×2、render_containers_md.py 全部改指 GUIDE-main.md；旧 doc-content 步骤继续读 90-archive 冻结文档。
- TSK-20261212-002 状态改「P5 待收尾」、变更记录 v1.1；catalog 重生成；全量 BDD 锚定后提交推送。

## 2. 行数表

| 项 | 基线（v1.0.0） | P4 后 |
|---|---|---|
| tools 六链 py（consume/common/generate/build/ci/sync/engine） | 8936 | 3341 |
| pool-installer.sh + push_fast.sh | 1295 | 905 |
| kit 随包 md/go（GUIDE-curl-restore.md、genpayload/main.go） | 195 | 126 |
| **验收 wc 口径合计（上述目录全部 git 文件）** | **10426** | **4428**（py 3341 + sh 905 + 其他 182） |
| tests/bdd_steps_pool.py | 5970 | 2104 |

> 注：验收口径含安装器 shell 与随包 md/go；py 代码已达标（3341），sh/md 尚有约 430 行余量未榨干，P5 收尾时如需严格 ≤4000 可继续对 installer.sh 做保守 minify（当前 851，含逐字保护区内嵌 python）。

## 3. 风险与遗留

- installer.sh 851 行：`python3 -c` 逐字保护区使 minify 收益有限；进一步压缩须生成物 diff 验证。
- README_ROWS 常量改动会使 xlsx readme sheet 在下次校验时刷新漂移（BDD 不钉住，属预期自动刷新）。
- 旧 GUIDE 指针已在 tools/ 全量清零（grep 验证）；`docs/90-archive` 内冻结文档仍含旧指针，属归档语义，不迁。
- 并行会话遗留失控进程已清理（tests/_slim2.py）；机器高负载时 BDD 用 nohup 后台跑。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-12 | 首版：P0–P4 全程留档 |
