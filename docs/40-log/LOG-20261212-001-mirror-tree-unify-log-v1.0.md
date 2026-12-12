# LOG-20261212-001 — mirror 树统一执行日志 v1.0

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261212-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 记录中 |

对应任务：TSK-20261212-001 / PLN-20261212-001 v1.1（主机 RSZ-ED-SVR146）

## P0 预检（10:37–10:41）

1. **37 缺仓探测**：`comm` 求差（names.txt 565 − tall.txt 551 = 38 项）后对
   `git://10.22.61.53` 并发 `git ls-remote`（-P 12）：**37/37 OK，唯一 MISS 为坏条目
   `external/clo/private/`**（已入黑名单）。
2. **坏条目黑名单**：merge_manifests.py 与 verify_manifest.py 的 BLACKLIST 同步增加
   `"external/clo/private/"`（535 上游 name 尾斜杠缺库名，gerrit 无此仓）。
3. **create_mirror.sh 参数化**：`GERRIT_HOST="${GERRIT_HOST:-10.22.61.53}"`，
   GIT_LINK 与 --repo-url 均引用该变量。
4. **重生成**：`GERRIT_HOST=10.22.61.53 bash create_mirror.sh` →
   **manifest_all.xml 564 项目**（565 − 1 坏条目），119 输入零丢失，黑名单命中 20，
   path 冲突自动去重 2 处（.dup2），`verify_manifest.py` **6/6 ALL TESTS PASSED**。

## P1 建树合并（10:38–10:43）

- 执行 `merge_mirror.sh`（nohup 脱离运行；首跑被 DSH 后台 20s 超时机制中断后加续传模式重跑）。
- 结果：le3.0 整树 mv 为主体；le1.0 **17 仓整仓移入 + 155 仓 fetch 并集，fetch 失败 0**；
  ref 数单调性对账通过后删除 le1.0。
- 终态：**统一树 /home/jenkins/git-mirror 共 207 仓**（与 t1∪t2 并集 207 精确一致）；
  lstorage 两源树均不存在；/home 可用 684G → **974G**（回收 le1.0 约 290G）。

## P2 并发同步（10:43 启动，进行中）

- manifest_all.xml 已落树根；`mirror_sync.sh` nohup 运行（pid 2280429）。
- 清单 565（564 项目 + manifest.git），源 `git://10.22.61.53`，并发 -P 8，
  缺仓 clone --mirror / 已有仓增量 fetch '+refs/*:refs/*'，失败自动重试 1 次。
- 结果：待回填

## P3 校验

- 结果：待回填

## 事项与偏差

- DSH 远端命令默认 20s 超时且后台任务同样受限：长任务一律 `nohup … &` 脱离 + 日志轮询。
- merge_mirror.sh 首版续传模式将 LS3 存在性校验误置于前置分支，已修正（校验挪入非续传分支）。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-12 | 首版：P0/P1 完成，P2 进行中 |
