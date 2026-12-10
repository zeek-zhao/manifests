# TSK-20261210-010 一键还原三问题修复（配置先行/终端守护/文档退役桶清理）

| 文档属性 | 内容 |
|---|---|
| 编号 | TSK-20261210-010 |
| 版本 | v1.0 |
| 日期 | 2026-12-10 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 已完成 |
| 分支 | main |

## 1. 背景（用户实测反馈三问题）

1. 指南仍示例退役桶（esp/robot/smoke），选组口径残留旧退役名单；
2. 「先配置、后生成脚本执行」未落实：现实现必须先完整跑一遍安装器（真实下载），末尾才生成 pool-restore.env；
3. 交互模式实测「没按回车就继续了」、私钥未提示即跳过——`ask()` 在 stdin 非终端时 `read` 立即 EOF → usage+exit 0 静默退出，密钥询问被 EOF 短路成"跳过加密仓"。

## 2. 方案（用户确认后执行）

| # | 修复 | 落点 |
|---|---|---|
| ① | 文档退役桶示例清理：esp/robot→tools/tools,vue；退役名单改通用口径「不在菜单中的历史桶」；v1.4 变更记录；FAQ 补两条 | docs/00-guide/GUIDE-restore-oneclick.md |
| ② | 新增 `--configure-only`：选组+落位参数后**只写 pool-restore.env、零下载退出**；env 写入抽成 `write_restore_env()` 与落位成功后同源复用；usage 增参数与两阶段示例 | tools/consume/pool-installer.sh |
| ③ | `ask()` 终端守护：stdin 非终端先验（`[ ! -t 0 ]`）→ 显式报错 rc=2 + 非交互命令指引，绝不静默继续/跳过；交互终端 Ctrl-D 仍 usage 友好退出 | tools/consume/pool-installer.sh |

用户工作流（新）：`pool-installer.sh --configure-only` 生成配置 → 手工编辑 POOL_GROUPS → `restore-run.sh <env>` 执行。配置阶段不触碰还原流程。

## 3. 验证

- BDD 新增 SC-T01-01（configure-only 零下载生成 env、不落位）、SC-T01-02（非终端加密组询问显式 rc=2 且不跳过），均 PASS；
- 全量 244 用例：6 失败与改动前基线（git stash 对照）完全一致，属环境依赖既有问题，本次零回归；
- 本地实跑：`--configure-only --group tools` RC=0、env 六字段齐全；`--group private` 非终端 → 显式报错。

## 4. 遗留

- 基线 6 个 BDD 失败（SC-B13-01/B13-11/B14-02/B16-07/M16-05/M19-05）为本地环境依赖，另行排查，不在本任务范围。
