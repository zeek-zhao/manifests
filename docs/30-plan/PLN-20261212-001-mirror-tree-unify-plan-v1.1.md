# PLN-20261212-001 — mirror 树统一落地计划 v1.1

| 文档属性 | 内容 |
|---|---|
| 编号 | PLN-20261212-001 |
| 版本 | v1.1 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 批准执行 |

对应任务书：TSK-20261212-001

## P0 预检
1. 37 个三源都缺的仓对 git://10.22.61.53:9418 并发 ls-remote 探测 → 可拉/gerrit 缺失两张清单
2. merge_manifests.py 黑名单增加上游坏条目 `external/clo/private/`（尾斜杠坏 name）；
   create_mirror.sh 的 GIT_LINK 参数化（默认 10.22.61.53）→ 重跑聚合 → manifest_all.xml 564 仓
3. 改动提交 manifests 仓 tools/mirror/

## P1 建树合并（后台）
1. `mv lstorage/git-sa525m-le3.0 → ~/git-mirror`（同盘 rename）
2. le1.0 并入：目标树无该仓 → 整仓 mv；已有 → git fetch '+refs/*:refs/*' refs 并集
3. 快速校验（564 名单存在性 + refs 计数对账）→ 通过后 `rm -rf lstorage/git-sa525m-le1.0`

## P2 并发同步新代码（后台）
- merge_mirror.sh 产物按 manifest_all.xml 清单：缺仓 clone --mirror、已有仓增量 fetch，
  全部指向 git://10.22.61.53；并发度参数化（默认 -P 8）；/home du 水位监控（80% 停）
- manifest.git mirror 自 .53 master；manifest_all.xml 落树根

## P3 校验
- verify_manifest.py --mirror 模式：逐仓「存在 + revision ref 可达」564/564 全绿出报告
- LOG-20261212-001 回填结果

## P4 Jenkins 4h 定时（本期暂停）
- mirror_sync.sh 预留 GERRIT_HOST/MIRROR_ROOT/JOBS 参数，后续挂 job

## 风险与对策

| 风险 | 对策 |
|---|---|
| 缺仓体积未知（57 个疑似大块头） | 分批并发 + du 水位 80% 停下报告 |
| le1.0 删除不可回退 | 删除前先跑快速校验对账 |
| 同名仓 rsync 覆盖丢 refs | 强制 git fetch 并集，脚本禁止 rsync 合并路径 |
| 上游坏条目 | 黑名单剔除，57 项探测发现新坏条目同法处理 |

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-12 | 首版（v1 方案） |
| v1.1 | 2026-12-12 | 按用户确认修订：树落 ~/git-mirror、master 分支、缺仓直拉 .53 并发、le1.0 即删、Jenkins 暂停 |
