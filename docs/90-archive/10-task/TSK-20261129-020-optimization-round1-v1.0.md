# TSK-20261129-020 镜像池优化第一轮（审计整改）

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261129-020 |
| 版本 | v1.0（2026-11-29） |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 用户（审计报告已批准"顺序开工"） |
| 状态 | 执行中 |
| 分支 | image-pool-ghcr |

## 1. 背景与目标

M20 后多方位审计（对话报告，2026-11-29）识别 H/M/L 三级共 12 项。本轮按用户批准顺序实施 H→M→L（L3/L4 除外）。

## 2. 任务清单（顺序执行）

| # | 项 | 内容 | 验收 |
|---|---|---|---|
| 1 | H1 | operations 手册密钥章节补"备份与恢复演练"小节（v1.4）；本地演练：用备份副本解密一个加密层验证可恢复 | 演练输出 PASS |
| 2 | H3 | BDD 新场景 SC-M21-01（版本一致性守护：docs/00-guide 全部 GUIDE 文件名版本==头部版本行==变更记录末行）红灯→修齐 operations 头部 v1.2→v1.3→绿灯 | 29/29 |
| 3 | H2 | excel-sync.yml 加 push(branches main, paths catalogs/manifests.xlsx)+schedule 每周兜底 | YAML 校验过 |
| 4 | M1 | SC-M21-02 红灯：tags_to_prune 扩展 *-big-<date> 与 kit-<date>（同 keep 策略）；实现 prune 扩展；schedule 注释更新（big 不随每周全量重建，仅 dispatch/手动） | 场景绿 |
| 5 | M2 | SC-M21-03：plan job 组清单交叉校验（pool-groups.txt ⊆ Excel snapshot groups）失败即 fail | 场景绿 |
| 6 | M3 | ci.yml 钉版 pre-commit/openpyxl+paths 收窄；SC-M21-04 断言钉版存在 | 场景绿 |
| 7 | M4 | pool_scan 分级门禁场景 2 个（明文层拦/加密层 WARN）；LOG 注记 SC-M17-05 编号空缺说明 | 场景绿 |
| 8 | L2 | consumer-kit.yml 加 workflow_run（group-pool success 触发） | YAML 校验过 |
| 9 | L5 | pool_restore/pool_mirror 401 错误文案补引导（--key/PAT 提示） | 冒烟 |
| 10 | 收尾 | 治理文档（operations v1.4/consume 不动/LOG v1.8/TSK 收口）→提交推送→CI 验证→终检汇报 | 全绿 |

## 3. 边界与不做

- L3 并行拉取、L4 GH_PAT fine-grained（需用户网页操作）本轮不做，汇报提醒。
- big 镜像已有 20261129 一份，保留（prune 策略对未来日期生效）。

## 4. 风险

- excel-sync 自动触发后主表改动会重跑同步链（openpyxl==3.1.5 已钉，M14 已验证链路）。
- workflow_run 触发的 kit 重建消耗 CI 分钟（组构建成功才触发，频率=每周一次，可接受）。
