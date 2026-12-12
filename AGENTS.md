# AGENTS.md — 仓库开发规范（面向 AI/人类协作者）

| 文档属性 | 内容 |
|---|---|
| 版本 | v1.0 |
| 日期 | 2026-11-28 |
| 编制 | AI Agent (zeek.zhao) |
| 状态 | 生效中 |
| 适用仓库 | zeek-zhao/manifests（OWNER=zeek-zhao） |
| 当前分支 | main（唯一基线；历史开发分支均已合并删除） |

## 1. 工作流（强制）

1. 任务先出《任务书》，再制定《落地计划》；
2. 计划中的问题与风险须与用户交流确认后，方可实际执行；
3. 文档先行：所有问题、解决方案、AI 操作记录均写入 `docs/`（编号规则见第 6 节）；
4. 里程碑驱动：里程碑拆解为任务，逐一执行并留档；
5. 临时脚本用完即删，不得留在仓库或工作区。

## 2. 提交身份（强制）

- 所有提交（含合并 PR 的合并提交）提交人必须且只能是 `zeek.zhao <zeek.zhao@foxmail.com>`；
- 身份只允许仓库局部配置（`git config user.name / user.email`，不带 `--global`），禁止修改全局配置；
- 每次提交前自检：`git config user.name && git config user.email`。

## 3. 分支规范（强制）

- 本仓库为多分支开发：
  - 提 Issue 时必须标注所属分支；
  - 仅在当前分支上工作，不得跨分支操作；
  - 允许基于当前分支创建加后缀的变体分支（如 `feat/catalog-add-15-repos-xxx`）。
- 当前基线分支：`main`（单一基线；历史分支 image-pool-ghcr、feat/catalog-add-15-repos、refactor/image-pool 等均已合并删除）。

## 4. 凭证与安全（强制）

- 凭证不得写入仓库，不得配置为全局；
- GitHub 明文密钥仅存放于仓库外的本地文件（本机约定：工作区 `.secrets/` 目录，权限 600），需要时临时读取使用；
- 提交前确认变更中不含任何 token、密钥或占位符明文。

## 5. 上下文压缩

- 开发过程使用 RTK 做上下文压缩；当执行环境未安装 rtk 时，采用「本地侧 RTK 自动改写 + 远端输出精简 + 对话侧压缩」的等效方案，并在 LOG 文档中如实记录。

## 6. 文档编号规则

- `docs/` 按类别目录组织：`00-guide`（使用说明 GUIDE）、`10-task`（任务书 TSK）、`20-design`（设计文档 DSN）、`30-plan`（落地计划 PLN）、`40-log`（操作日志 LOG）、`50-report`（报告 RPT）、`60-reference`（参考文档 REF）；
- 活跃人工文档仅 2 份（`docs/00-guide/GUIDE-main.md` 一本通 + `docs/20-design/DSN-overview.md`）；其余历史 md 归入 `docs/90-archive/`（按原子目录分层，不删除）。
- 命名（ISO 风格）：历史文档沿用 `<类型>-<YYYYMMDD>-<序号>-<slug>-v<major>.<minor>.md`（如 `TSK-20261128-007-excel-template-docs-rev-v1.0.md`）；生成产物 `docs/90-archive/catalog.md` 由工具路径固定，随归档目录存放，不参与编号；
- 类型：`TSK`=任务书，`PLN`=落地计划，`LOG`=AI 操作日志，`RPT`=报告，`DSN`=设计文档（方案类，须含设计决策点与待确认项，审核通过后方可实施），`GUIDE`=使用说明，`REF`=参考文档；
- 每份文档须含文档头（编号/版本/日期/编制/审核/状态），符合 ISO 质量记录风格；内容实质变更须递增版本号并在文末（或文头）维护变更记录。
- 活跃 GUIDE 命名不带日期前缀（`GUIDE-main.md`）；旧 GUIDE 与旧 DSN 内容已冻结归档 `90-archive/`，仅供追溯，不随代码更新。

## 7. F-98 后的 v2 架构与维护注意

- 工具代码已收敛（tools/ 约 4000 行）：消费链入口 `tools/consume/pool-installer.sh`（薄壳）+ `tools/pool-tools/` 打包副本；sync/ 支撑逻辑单体 `tools/engine/support.py`；行为验收锚为 `features/*.feature`（259 场景冻结）+ `tests/bdd_steps_pool.py`。
- `tools/pool-tools/pool-installer.sh` 内含大段 `python3 -c '...'` 单引号字符串：安装器交互/组装逻辑以**逐字节字面量**嵌入，任何改动必须保持其中代码逐字不变（缩进、引号、换行）；修改安装器逻辑时优先改 consume 侧源文件，再整体同步 pool-tools 副本，并跑全量 BDD 验证。
- 对外逐字兼容面（BDD 钉住，不可随意改）：安装器全部 CLI 参数与交互流程、`pool-restore.env` 字段、`checkout.sh` 生成内容、kit 打包清单（config.yaml kit.files / consumer-kit.yml / checksums / README.txt 生成）。
