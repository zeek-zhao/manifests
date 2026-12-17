# LOG-20261212-006-mirror-sync-xml-hint-f99b-v1.0.md

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261212-006 |
| 关联 | TSK-20261212-003（F-99b） |
| 日期 | 2026-12-12 |
| 记录 | AI Agent (zeek.zhao) |

## 交付记录

1. **mirror-sync.sh SKIP 修复**：origin 缺失的落位仓（bundle/本地种子形态）不再直接 SKIP——先按落位相对路径（`owner/repo`）或仓名查 `manifests/default.xml`（含 `include/*.xml` 递归合并）的 `<project name= url=>` 映射兜底注入 origin（url 缺 `.git` 补齐、相对 name 补 `https://github.com/` 前缀，经 prefix_join 受 GIT_URL_PREFIX 管控）；XML 无此 project 报 `SKIP …（xml 无此 project）`，无 manifests 目录报 `SKIP …（无 origin 无 xml）`。镜像层逻辑不动。
2. **网络 FAIL hint**：repos 段首个 fetch 失败的 FAIL 行附 `hint: 直连 GitHub 超时可设 GIT_URL_PREFIX=CF 反代后重跑`（每次运行只提示一次）。
3. **文档（不改 checkout.sh 生成物）**：GUIDE-main §6.1「更新代码的正确姿势」（更新=mirror-sync→重跑 checkout.sh，repo sync 挪到新钉 revision；开发=repo start 后 git pull；detached HEAD 是设计使然）+ 直连超时排障；pool_kit.py README 模板第五节与 FAQ Q3 同步增补；GUIDE 变更记录 v1.2。
4. **BDD**：features/pool_f99_mirror_sync.feature 新增 SC-F99-03（沙箱真 git：XML 登记仓 origin 注入+fetch OK / xml 外仓 SKIP 附原因 / 坏 origin 仓 FAIL 行附 hint 且 exit 1）；步骤 tests/bdd_steps_f99.py。旧场景文本零改动，既有断言零改动（hint 只追加在括号后，子串断言不受影响）。

## 验证

- 全量 BDD 262/262 OK（261 旧 + SC-F99-03）；bash -n / python ast 检查过。
- 无 origin 前提下默认行为：有 XML 走推导，无 XML 报 SKIP 原因；不触碰已有 origin。

## 风险与备注

- XML 映射兜底只在「无 origin 且路径不可直接推导」时生效，`projects/*` 布局与 manifests.git 的既有直推优先级不变。
- hint 输出位于 FAIL 行尾，不影响报告逐行解析（现有断言均为子串包含）。
