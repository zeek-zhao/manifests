# TSK-20261207-037 restore-cleanup 一键还原收口与文档代码瘦身

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261207-037 |
| 版本 | v1.0 |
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
