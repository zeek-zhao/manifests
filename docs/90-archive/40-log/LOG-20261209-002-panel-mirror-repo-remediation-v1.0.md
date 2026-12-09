# LOG-20261209-002 — 面板/mirror/repo 远程拉取问题修复与工作流测试接入

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261209-002-panel-mirror-repo-remediation-v1.0 |
| 版本 | v1.0 |
| 日期 | 2026-12-09 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 生效中（执行记录） |
| 依据 | 用户审核确认的问题清单（面板未适配/私有仓归属/jwe 交互未生效/mirror 形态/repo 拉远程） |

## 1. 问题定位结论（审核阶段）

1. N 系列功能已落地（b1ec983），用户侧未生效根因=3 份过期拷贝（code/ 两份 + manifests-review 快照，Dec 2/3/8）。
2. 私有仓归属：41 私有仓 groups 全为 private，数据层零违规；面板按镜像桶（还原单元）展示私有计数，无图例致「未归组」误读。
3. jwe 指纹校验：check_key_pair 仅 --key-dir 分支接线，交互分支（key_dir_probe 后）未调用。
4. mirror 形态：落位仅裸仓池+清单仓，工作检出全靠手工提示；REPO_URL 仅安装器进程内 export，新 shell repo init 仍拉 googleapis/清华。
5. BDD 基线本身 13 errors + 15 failures（cleanup 删除 group-pool.yml 等被引用文件所致，另行处理）。

## 2. 修复内容（F1–F6 + CI + 文档）

| # | 内容 | 落点 |
|---|---|---|
| F1 | 交互分支 probe 后调用 check_key_pair，FAIL exit 2（与 --key-dir 同语义） | tools/consume/pool-installer.sh（选组后密钥询问段） |
| F2 | 落位生成 repo-env.sh：REPO_URL 持久化 + GH_TOKEN 条件注入 insteadOf（token 不落盘） | 同上（完成段） |
| F4 | 交互菜单加桶语义图例：菜单按镜像桶展示，私有仓 groups 已归 private | 同上 |
| F6 | 落位生成 checkout.sh：repo init -u file://本地清单 --reference 本地对象 + repo sync --local-only 全离线优先，失败回落在线 | 同上 |
| F3 | 面板纳入工作流测试：features/n_series_remediation.feature 5 场景（SC-N8-01…05：归属审计/菜单计数一致/桶图例/交互接线/repo-env+checkout），步骤落 tests/bdd_steps_pool.py | features/ + tests/ |
| F5 | 删除 code/ 下两份过期使用拷贝（pool-installer.sh + pool-tools/；保留 jwe.key） | zeek_work/code/ |
| CI | 新增 remediation-verify.yml：归属审计 job + 面板回归 job（bash -n/SC-N8/--list-only 退役桶剔除冒烟）+ 交互接线静态验证 job；push(main)/PR paths/dispatch 触发 | .github/workflows/ |
| 文档 | GUIDE-curl-restore.md v1.0（curl 下载→逐步还原全流程），入 kit.files 随 manifests:kit 打包 | tools/consume/ + config.yaml kit.files |

## 3. 实施中发现并修复

- repo-env.sh heredoc 未加引号致 `${GH_TOKEN:-}` 生成期被 set -u 展开（GH_TOKEN: unbound variable）——SC-B23-01 PTY 全流程用例抓到；改为 `\${GH_TOKEN:-}` 字面写入。BDD 回归网价值实证。

## 4. 验证

- bash -n OK；yaml parse OK。
- SC-N8-01…05 全绿；全套 BDD 与基线 diff 为空（零新增失败；基线 13E+15F 为存量问题，见 §1.5）。
- --list-only 冒烟：退役桶（smoke 等）不出现在可选列表。
- kit.files ↔ paths 覆盖校验（consumer-kit 内置）预期通过（GUIDE 位于 tools/** 覆盖面）。
- kit 镜像将由 consumer-kit 自动重建（kit.files 变更），curl 指引随之分发。
