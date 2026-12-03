# TSK-20261201-030 pool-installer 优化与历史债清理

| 项 | 内容 |
|---|---|
| 版本 | v1.0（ISO 文档标准） |
| 日期 | 2026-12-01 |
| 分支 | image-pool-ghcr（OWNER=zeek-zhao） |
| 前置 | TSK-20261130-029（M31 六项交互强化）已收口 |
| 授权 | 用户 m05045「全部做完，并且增加清理历史债」；范围确认=每组保留最近 3 版 |

## 1. 里程碑与任务

| 里程碑 | 内容 | 任务 |
|---|---|---|
| MS-1 | 任务书+红灯 | SC-M32-01~08 BDD 红灯 |
| MS-2 | 还原提速与稳定性 | ①restore 增量更新（本地 sha256 一致→SKIP_RESTORE；--fresh 强制全量）②blob 断点续传（Range+.part，200 回退全量） |
| MS-3 | 清理能力与历史债 | ③cleanup 改 GitHub packages API（registry v2 405 不可删）+stray/不成对 tag 全删 ⑦历史债一次性清理至 keep=3（kit stable tag 保护）；CI cleanup 段同步 |
| MS-4 | 安装器体验 | ④组菜单带仓数预览 `ai（8 仓）` ⑤GH_PAT 交互 read -s（owner 含私有仓且无 env 时必问）⑧代理清单 POOL_PROXIES env 注入 |
| MS-5 | CI 冒烟 | ⑥nightly e2e：smoke 组密钥校验→还原→对账全流程（schedule 每日） |
| MS-6 | 收口 | BDD 绿+e2e 实测（增量/续传/清理）+历史债执行+提交推送+CI+汇报 |

## 2. 技术要点与风险

| # | 要点 | 风险与对策 |
|---|---|---|
| 1 | packages API：GET/DELETE /user/packages/container/manifests/versions/{id}，PAT 需 delete:packages scope | 权限不确定→MS-3 先用 smoke 组旧版本小样验证，403 则回报用户补 scope |
| 2 | GITHUB_TOKEN 删除自发布包版本需 permissions packages:write（repo 关联包） | CI 小样验证后再批量 |
| 3 | 版本→组映射：version.metadata.container.tags；保护规则=tags 含精确 "kit" 不删；组-YYYYMMDD/组-meta-YYYYMMDD 按组日期降序 keep=3；不成对/测试 tag 全删 | 删除不可逆→先 dry-run 枚举打印计划，再执行 |
| 4 | 增量比对：本地 pools/<组>/<仓>.tar 的 sha256 == 清单 entry sha256 | 本地文件损坏自然不匹配→走下载；--fresh 兜底 |
| 5 | 续传：dest.part 存在→Range bytes=<size>-；206 追加；200 不支持→重头；完成 rename | Azure blob 支持 Range（pkg-containers）✓；BDD 断言 |
| 6 | nightly e2e 用 GITHUB_TOKEN 匿名拉（公开包）+key 用 secrets | smoke 组最小，勿跑 owner 36 仓 |

## 3. 执行记录

（执行中追加）

## 3. 执行记录（2026-12-01，M32）

| 里程碑 | 结果 |
|---|---|
| MS-1 | BDD 红灯 SC-M32-01~08（78 场景，steps 走 @step 注册） |
| MS-2 | 增量更新（SKIP_RESTORE/--fresh）+ 断点续传（Range/.part/206 追加/200 回退/重试清 part）落地 tools/pool_restore.py |
| MS-3 | tools/pool_build.py 新增 cleanup_history(keep, dry_run, token)——packages API 枚举/删除实测 HTTP 204；**清理执行**：dry-run 460 版本→计划 408（373 stray untagged + 35 keep=3 窗口外）→执行 **408/408 删除成功（失败 0）**，ghcr 瘦身至保留 51+kit 保护 1，策略=每组保留最近 3 版（用户确认）；CI group-pool plan job 集成同函数（dry_run=False，warning 不阻塞） |
| MS-4 | 安装器：POOL_PROXIES env 追加代理；owner 模式无 GH_PAT 时 read -rs 问 PAT（空=仅公开仓）；组菜单仓数预览确认为 M31 已有（断言收紧 GROUP_COUNTS[$g]} 仓） |
| MS-5 | .github/workflows/e2e-smoke.yml（每日 UTC21:00）：kit 完整性→明文还原对账→增量 SKIP_RESTORE 验证→密钥校验失败路径验证（H1：私钥不进 CI） |

风险对账：packages API 删除权经 PAT 实测通过；CI secrets.GH_PAT 删除权由 plan job 清理步骤实测（warning 不阻塞）；版本→组映射正则 ^([a-z]+)-(meta-)?(\d{8})$，kit 稳定 tag（含精确 "kit"）保护。

## 4. CI 验证与收口（2026-12-01）

- CI@f2bfbbe success、group-pool@f2bfbbe success（BDD 门禁 78/78 + plan 清理步骤枚举 52 版/计划删除 0（幂等）+ smoke 组构建还原成功）。
- F-50：M32 步骤初版硬编码 /home/jenkins 绝对路径致 CI BDD 门禁红一轮——已改仓库相对路径（教训：BDD 步骤禁止绝对路径，CI runner 无本地根）。
- 平台约束（F-4 同源）：e2e-smoke 的 schedule/workflow_dispatch 需 workflow 注册于默认分支 main 方可生效，合入 main 后自动启用（当前文件层面就绪）。
- ghcr 终态：78 tags = 15 组×3 日期×2（组+meta，部分新组单日期）+ kit×3，孤儿 0。
