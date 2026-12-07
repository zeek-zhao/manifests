# TSK-20261207-037 restore-cleanup 一键还原收口与文档代码瘦身

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261207-037 |
| 版本 | v1.1 |
| 日期 | 2026-12-07 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 用户（B18 执行稿+三点确认） |
| 状态 | 生效中 |
| 基线 | main @ 978fd8f |
| 分支 | feat/restore-cleanup |
| 来源 | manifests-B18-一键还原收口与文档代码瘦身AI执行稿.md |

## 1. 范围

P0-1 选组菜单同源口径（image 桶−retired−0 仓为唯一可选集合）；P0-2 磁盘预检做实（4.0 倍膨胀+未知仓保守 500MB 计入，用户确认）；P1-3 config/GUIDE 退役名清理+门禁；P1-4 归档瘦身（用户确认删 ~70 份+catalog.md）；P1-5 big_mb 死参数移除+退役 CLI 扫描；工作流改名 esp-check.yml/esp-e2e.yml（用户确认，BDD/docs 引用同步）。

## 2. 不在范围

私有桶 jwe.key 分发/端到端解密；testenv 镜像内部依赖复核；16 桶 nightly 与全量 e2e；Excel/快照仓记录删改（仅报告建议）。

## 3. 红线

执行稿 §5 八条全量继承（落位真身 project-objects/<origin>、私有仓单一 private 桶、四原名 remote、缺桶阻断、生产 jwe.key 不进 CI、正式 tag 只允许 main、不恢复退役 CLI、不擅自删仓记录）。

## 4. 里程碑

MS-1 选组同源 / MS-2 预检做实 / MS-3 一致性 / MS-4 文档瘦身 / MS-5 代码清理 / MS-6 BDD(SC-B18-01~05)+验收+PR+合 main。

## 5. 验收

执行稿 §4 全条真实输出；基线不退化（BDD ≥199、pyflakes 零输出、check_snapshot_sync OK）。


---

## 附录 A：执行记录（v1.1，2026-12-07）

### A.1 里程碑与验收

| 里程碑 | 内容 | 结果 |
|---|---|---|
| MS-1 选组同源 | snapshot_active_buckets 唯一口径 + AVAILABLE/POOL 分离 + 非交互校验前移 | ✔ --group smoke/bogus rc=2；--list-only 13 桶 |
| MS-2 预检做实 | factor 4.0 + UNKNOWN_REPO_MB=500 + size_mb 入快照条目 | ✔ 4 场景本地实测 |
| MS-3 一致性 | config lists.groups 13 桶 + retired_gate（digest 双路径）+ GUIDE | ✔ rc=0 |
| MS-4 文档瘦身 | git rm 63 份归档 + docs/90-archive/catalog.md 经验索引 | ✔ |
| MS-5 big_mb 退役 | load_group 去 big_mb；D7 split_oversized_bucket 统一；BDD 适配 | ✔ BDD 204 全绿 + pyflakes CLEAN |
| MS-6 收口 | §4 验收 + CI + PR 合并 | 见 A.3 |

### A.2 关键修复

1. **verify_groups 桶口径**（SC-M16-05）：private 等属性桶在 groups 字段不存在，校验须同时按 image 列计数（tools/generate/ci_matrix.py）。
2. **pipefail 陷阱**（F-80k）：`_mline=$(... | head)` 无匹配 rc=1 触发 set -e 退出，全部赋值加 `|| true`。
3. **retired_gate 双路径**：digest 快路径 return 0 前也须过门禁（初版只挂在慢路径）。
4. **feature 头**：新 feature 文件缺「功能:」行直接 BddError。
5. **kit 重取时序**：首跑可能用旧 kit 的消费脚本（快照函数缺失），二次运行自愈；独立安装形态 pool_config.groups() 恒空列表（kit 无 config.yaml），快照链正常时不触发。

### A.3 §4 验收实测

- esp 组独立安装端到端（/tmp/esp18，kit 安装 + `--group esp --yes`）：落位 2 仓（weidongshan/esp32_100ask_project.git=7def4a14、AngelLiang/ESP8266-Demos.git=7873fdef），mirror-manifest.txt B10 三列，manifest/{default.xml,include/,remotes/}，default-local.xml 2 project。
- linux,zeek 组合去重：见 A.3.1（分片并集无重复 project）。
- BDD 204 场景全绿（SC-B18-01~05 新增）；pyflakes CLEAN。

### A.4 遗留

- 退役仓是否从 Excel 数据源移除（当前仅派生层退役，Excel 仍登记 ai/app/blog/devops 组）——待产品决策。
- 私有桶（private,41 仓）消费需 JWE 密钥分发通道，见 GUIDE-repo-download-sync §密钥。
