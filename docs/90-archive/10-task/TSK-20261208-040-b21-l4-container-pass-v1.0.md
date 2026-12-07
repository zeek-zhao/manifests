# TSK-20261208-040 — B21 收尾：动态统计重建 / Issue #19 关闭 / L4 容器链全绿（F-84~F-92）

| 项 | 内容 |
|---|---|
| 文档编号 | TSK-20261208-040 |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 依据 | TSK-20261207-039 §5 凭证缺口跟进：用户轮换 API PAT（新凭证生效）并指令「继续」；收尾三件事（excel-sync 重建动态统计 / Issue #19 关闭 / L4 容器链首跑） |
| 分支 | 逐缺陷修复分支 → FF main（详见 §2） |
| 所属分支标注 | main（多分支规范） |

## 1. 范围与决策

- 收尾事①：excel-sync 全绿并重建动态统计（依赖 F-84/F-85 两层修复）。
- 收尾事②：Issue #19 附绿 run 证据评论后关闭（completed）。
- 收尾事③：pool-e2e `l4=true` 容器链全链（落位→解密→断言→整表检出→幂等）跑通至 `L4_CONTAINER_PASS`，过程中发现的缺陷逐个修复（F-86~F-92）。

## 2. 实施与证据

| 缺陷/事项 | 根因 | 修复（提交→main） | 验证 |
|---|---|---|---|
| F-84 excel-sync rc=2 self_owner missing | `tools/sync/sync_self_repos.py` config 表 `iter_rows(min_row=3)` 沿用三行结构假设，跳过 row2 的 self_owner | min_row=2 + SC-R14-1 功能性断言 | 4290009 |
| F-85 stats 步骤 repos 不在 remotes 表 | excel 家族工作流未装 requirements（PyYAML 缺失→DATA_START_ROW 静默回退 3）；pool_config 回退默认 3→2 对齐两段结构 | 四工作流统一 `pip install -r requirements.txt` + SC-M21-05 钉版断言 | 3c43552 |
| 收尾① | — | excel-sync run 47845564183 success，落 e2457fe（动态统计+图表重建） | 绿 |
| 收尾② | — | Issue #19 评论（comment 7485891346，附 F-84/F-85 根因与绿 run 链）后 closed(completed) | 绿 |
| F-86 consume-l4 二次断言相对路径 | cwd 切至 /pool-run/ws 后相对路径失效 | 断言改 /ws 绝对路径 + SC-R13-2 断言 | 6ade7db |
| F-87 整表 sync 未做 | 池外降级仓缺 reference 连带跳过池内仓 | workspace 阶段只 sync 落位仓 | 7cdd691 |
| F-87b awk 单引号嵌套炸外层 bash -c | 容器脚本内层禁单引号 | 落位仓枚举改 `cut -f2`（零引号） | c2310a0 |
| F-88 fd3 竞态 | `pool_restore.py` decode_layer 的 open/dup2 在锁外，并发 worker 互相覆盖 fd3 | open+dup2+close 移入锁内 + SC-M33-07 | c78da8d |
| F-89 selective 枚举取错列 | mirror-manifest 第 2 列是 dest 裸仓路径而非项目路径（112 个 project not found） | 废除 selective，改整表 `repo sync -j4`（B10 清单 fetch=file:// 落位绝对路径） | 2a07c2f |
| F-90 诊断+重试布线 | 检出失败需区分「对象缺失」与「物化失败」 | 缺工作区仓 `read-tree -n` 干跑判别；干跑通过者自动重试一次；host 侧释放 toolcache 留磁盘余量 | 83e5a73 |
| F-91 autoware2020-course 检出即死（run#2/#6/#7/#9 连续同一仓） | testenv 缺 git-lfs：池内仓 .gitattributes 声明 LFS filter，repo 写 skip-smudge 配置但 `git-lfs` 命令不存在 → filter 进程即死 → repo 报 Cannot initialize work tree（宿主机有 git-lfs 故此前复现通过，证据链误导） | Dockerfile.testenv 增装 git-lfs + `git lfs install --skip-smudge --system`；回拉验证补 `git lfs version`；F-90 注释语义如实化 | a7ac8bd |
| F-92 testenv 门禁误报 | testenv.yml 门禁裸跑 unittest（F-85 漏配第四处），runner 无 openpyxl/PyYAML → 5 errors + 退役名 ai 误报（清单回退默认值） | 门禁与 ci.yml 对齐（requirements+PYTHONPATH+BDD_EXCLUDE_TAGS+discover）+ SC-M21-05 白名单补 testenv.yml | c0f5cc4 |

## 3. 端到端验收（真实输出）

1. **L4 容器链全绿（run 47922170426，main@c0f5cc4，21:22→21:51Z）**：17 桶 build 全 success → consume-l4：41/41 池内仓解密落位（MIRROR_OK）、首轮断言 `E2E_ASSERT: 23 通过 / 0 失败`（含 `--check-encryption`）、整表 `repo sync -j4`（112 项目，池外 9 仓按设计 WARN 容错）、二次断言 `22 通过 / 0 失败`（含 `PASS repo sync 路径一致性`）、幂等复跑通过 → **`L4_CONTAINER_PASS`**。
2. **本地 before/after 对照（F-91）**：旧 ：testenv（无 git-lfs）复现 `Cannot initialize work tree`；同容器装 git-lfs 后 `repo sync has finished successfully`（HEAD=877bb261）。
3. **excel-sync**：run 47845564183 全步骤绿，动态统计与图表已重建入库。
4. **本地门禁**：BDD 232 tests OK；pyflakes 全绿；md 内链校验 OK。

## 4. 过程偏离与备注

- 期间用户旧 PAT 失效段（TSK-039 §5）以 FF 推 main 维持进度；新 PAT 下发后恢复常规节奏（分支 CI 绿→FF）。
- GH push 事件延迟投递（6~13 分钟）曾使 dispatch 触发的 run 被同组先建 run 挤占取消（run#8）；处置：dispatch 前确认全链静默。
- main 历史含 1 个空提交（75bbaee，重推触发用），无害保留。
- run#7 前 ENOSPC 假设为取证过程中的中间假设，已被 df 取证证伪并以 F-91 取代；相关注释已如实化。

## 5. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-08 | 初版：收尾三事全达成；F-84~F-92 九缺陷修复链与 L4 全链验收记录 |
