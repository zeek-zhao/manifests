# LOG-20261211-002 — manifests 组 include 化 + installer 私钥强制化 + kit 双 bundle

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261211-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-11 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 已完成（本地 BDD 全量回归通过） |

## 1. 任务背景（用户裁定，三项）

1. manifests 组管理重构：default.xml / default-local.xml 双 include 化（不展开仓库）；一键还原多次执行=只增不减；manifests 清单仓不再由快照生成，改为 kit 内自带 bundle（dock）解开就地放置。
2. pool-installer 私钥交互强制化：选中含加密仓必询问 key → 空输入回退 pool-restore.env 的 KEY_PATH → 全无则 rc=6 中止（样例加密仓 nas-server.git 无 key 必然失败，不允许半还原）；key 输入为文件全路径；新增 --key <file>（--key-dir 保留兼容）；新增最小 Demo 加密→解密 BDD 用例。
3. DSN-overview 全链路流程图更新（含全部镜像/组名与依赖）入 docs 并随代码提交。

## 2. 改动清单

| 文件 | 改动 |
|---|---|
| tools/consume/pool_mirror.py | F-90：default-local.xml 改 include 化 + 只增不减——新增 `_upsert_local_fragment`（同名 project 不动、缺失才追加）与 `_write_local_union`（每桶分片 include/group-local-<桶>.xml，remote 四原名同 fetch）；分片内 project 行统一走 pool_manifest.render_project |
| tools/consume/pool_manifest_repo.py | F-91：ensure_manifest_repo 优先克隆 kit/manifests.bundle（dock 权威源，解开就地放置）；bundle 缺失回退原快照生成路径 |
| tools/consume/pool-installer.sh | F-92：新增 --key <file>（私钥文件全路径，任意 PEM）；key_dir_probe/check_key_pair 兼容文件直传；交互询问空输入回退 pool-restore.env KEY_PATH，仍无 rc=6 中止（删除"跳过加密仓"降级）；--yes 无 key 同样 rc=6 |
| .github/workflows/consumer-kit.yml | F-91：checkout fetch-depth:0；组装期打包 manifests.bundle（manifests/ 子树快照 git init+commit+bundle HEAD）；generated 白名单两处 + manifests.bundle |
| config/config.yaml | kit.files 新增 manifests.bundle |
| tests/bdd_steps_pool.py | F-92：更新 key 门禁断言（新文案/KEY_PATH/rc=6）；新增 F-92 Demo 五步（openssl 临时密钥对：jwe.pub 加密 → jwe.key 解密一致 → 错误私钥不解原文 → installer --key/KEY_PATH 接线断言） |
| features/pool_f92_demo.feature | 新增 F-92 最小 Demo 场景 SC-F92-1 |
| docs/00-guide/GUIDE-restore-oneclick.md | §3 第 5 步口径同步（回退 KEY_PATH / rc=6） |
| docs/20-design/DSN-overview.md | v1.1：§2 全链路流程图（CI 五工作流调度、14 活跃桶+private-meta、kit 双 bundle、--key 强制化、default-local.xml 只增不减） |

## 3. 验证

- 单元口径：_upsert_local_fragment 幂等性实测（首写 True；二次同 HEAD 不重写、缺失仓追加、已存在仓 revision 不被覆盖）。
- F-92 Demo 场景实测通过（openssl RSA-OAEP 信封）。
- 全量 BDD 回归：253 用例全绿（修复过程中暴露并修复 route KeyError 与错误私钥负例判定两处）。

## 4. 遗留

- SKIP_PRIVATE 变量残留（恒 0，死分支）——后续清理批次处理。
- manifests.bundle 首次由 consumer-kit 构建产出；dock 回退路径兼容旧 kit。

## 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-11 | 初版 |
