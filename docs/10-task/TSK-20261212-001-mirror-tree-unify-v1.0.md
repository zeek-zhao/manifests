# TSK-20261212-001 — lstorage mirror 树统一（~/git-mirror）v1.0

| 文档属性 | 内容 |
|---|---|
| 编号 | TSK-20261212-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 批准执行 |

## 1. 背景与目标

构建机 RSZ-ED-SVR146（.213/.214 同机）现有三处 git mirror 资产分散：
`/mnt/nas/mirror`（820G/550 仓，只读不动）、`/home/jenkins/lstorage/git-sa525m-le1.0`（290G/172 仓）、
`git-sa525m-le3.0`（269G/190 仓）。

目标：在 `~/git-mirror` 建立单一统一 mirror 树，覆盖 `manifest_all.xml`（510/525/535
branches+qct 全部一级 manifest 聚合结果，564 仓，剔除上游坏条目）全量清单，
可离线供 `repo init/sync` 消费；新代码可从 `git://10.22.61.53`（gerrit git-daemon，与
10.22.1.102 同源）增量同步。脚本参数化，供其他构建机复用。

## 2. 范围

- 本机（RSZ-ED-SVR146）先行；其他机器后续拷脚本复用
- Jenkins 4h 定时同步 job 本期暂停，仅预留接口
- NAS 树只读不参与

## 3. 关键决策（用户确认）

| 决策点 | 结论 |
|---|---|
| 树位置 | `~/git-mirror`（每台机器同路径） |
| manifest 分支 | master；manifest_all.xml 放树根，使用时替换 .repo/manifest.xml |
| 缺仓补齐 | 直接从 git://10.22.61.53 并发拉取 |
| le1.0 处理 | 合并校验后立即删除（空间约束） |
| 同名仓合并 | git fetch '+refs/*:refs/*' 并集，禁止 rsync 覆盖（防丢 refs） |

## 4. 验收标准

1. manifest_all.xml 564 仓逐项：`~/git-mirror/<name>.git` 存在且 manifest revision ref 可达
2. verify_manifest.py --mirror 模式全绿并出报告
3. le1.0/le3.0 原目录删除，/home 无空间泄漏

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-12 | 首版 |
