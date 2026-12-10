# Excel 到清单的更新流程

| 文档属性 | 内容 |
|---|---|
| 编号 | %s |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | {{USER_NAME}} |
| 状态 | 生效中 |

面向维护者：改 `config/data/manifests.xlsx` → 重新生成清单 → 通过门禁 → 发布更新。

## 1. 单一事实来源

`config/data/manifests.xlsx` 是唯一人工数据源。所有生成物都是它的派生结果：

```
config/data/manifests.xlsx（人工维护）
   → tools/generate/generate_manifests.py --excel
        → manifests/*.xml（default.xml + include/ + remotes/）
        → config/data/manifests-excel-snapshot.json（机器可读快照）
   → 门禁：generate --check / check_snapshot_sync / check_md_links / validate
```

**红线**：不要手改生成物（`manifests/*.xml`、快照 JSON、`docs/90-archive/catalog.md`）——下次生成会覆盖且校验报错。Excel 的知识列（purpose/标签分类/note/groups_manual/linkfiles 等）由人工维护，自动生成永不覆盖。

## 2. 关键列与派生规则

主表关键列（B20/R15 后共 13 列）：`name`（`owner/repo.git`，仓库主键）、`path`、`branch`、`platform`、`仓库属性`（`public`/`private`）、`topic`、`groups_manual`（手工分组，逗号分隔）、`linkfiles`、`description`、`purpose`、`标签分类`、`note`、`image`。

派生规则（生成器自动注入，勿手填）：

| 派生列 | 规则 |
|---|---|
| `image` | **机器列**：`仓库属性=private` → `private`；否则取 `topic`（无 topic → `other`）。决定仓库进入哪个分发包。 |
| `groups_manual` | 仅人工手工分组；派生组（platform/topic/visibility）生成时计算，不回写 Excel（B20/R15 拆分）。 |
| groups 与 `-g` 过滤 | 生成的 `<project>` 元素带 `groups="..."` 属性（人工组+派生组并集），`repo init -g <组>` 按 repo 原生语义过滤，无需按组单独清单入口。 |

`image` 与分组**解耦**：同一分组的仓库可落在多个分发包，同一分发包也可服务多个分组。分发时按 `image` 分桶，选择分组时只取所需分发包并去重。

## 3. 常见维护操作

1. **改仓库属性**（public↔private）：改 Excel「仓库属性」列 → 推送后 CI 自动重建快照与分发包。注意 `private→public` 不自动解密既有加密层，保守处理。
2. **新增仓库**：主表加行，`name`/`仓库属性` 必填，`groups` 标注分组，`image` 留空由生成器派生。
3. **新增分发维度**：分组清单在 `config/config.yaml` 的 `lists.groups`（唯一出处）；`image` 维度由 Excel 的 `topic`/`仓库属性` 决定，不单独维护清单。
4. **超大仓库（B20/R08）**：单仓超过 `thresholds.repo_max_gb`（默认 8GB）时构建侧直接报错（rc=10）；需在 Excel `image` 列人工填 `big-<仓名>` 归入大仓例外桶（仅豁免上限，一桶一仓）。桶整体超 8GB 仅告警不自动拆分；不使用浅克隆。

## 4. 生成与门禁命令

```bash
python3 tools/generate/generate_manifests.py --excel            # 生成清单与快照
python3 tools/generate/generate_manifests.py --excel --check    # 生成一致性门禁
python3 tools/generate/validate_manifests_xlsx.py               # 工作簿结构/规则校验
python3 tools/generate/check_snapshot_sync.py                   # 快照与 Excel 同步（source_digest）
python3 tools/generate/check_md_links.py                        # 文档内链
python3 tools/generate/catalog_to_markdown.py                   # 重生成 docs/90-archive/catalog.md
python3 tools/generate/ci_matrix.py plan                        # 输出 {image:[...]} 构建矩阵
```

`generate --check` 对**缺失或无效的仓库体积**只告警不中断（数据不全时不编造数值）；其它门禁项仍阻断。

## 5. 构建与发布

CI 流程：按 `image` 维度出矩阵 → 逐分发包 fetch（仅 `heads`/`tags`，剥离 PR 引用）→ 确定性打包 → JWE 定向加密 private 内容 → 红线自检 → 发布 → 载荷包 → 历史清理（保留最新 2 版，`stable` 指向最新）。

- 同一 Excel → 同一内容摘要 → 同一产物摘要（可复现）。
- 分发包内容无变化时按内容 key 跳过重建，并打印跳过原因。
- 矩阵内分发包必须存在，缺失即失败（无「待发布」白名单）。
- **子模块仓**：构建时若检测到仓库含 `.gitmodules`，会打印告警并把 `submodule_warning` 写入清单随池分发；子模块内容不在单仓分发范围，检出后需按子模块方式另行获取，不会被静默忽略。

## 6. 触发方式

| 方式 | 触发条件 |
|---|---|
| push 自动 | 现载体为两个工作流：`checks.yml`（数据/格式/代码检验，push 到 main 即触发）与 `consumer-kit.yml`（kit 打包，命中 `.github/workflows/consumer-kit.yml`、`config/**`、`tools/**`、`manifests/generated/**` 时触发） |
| 定时 | 每周一次刷新分发包，只保留最新 2 版 |
| workflow_dispatch | 手动指定分发包与 tag |

## 参考

- [repo 下载与同步](GUIDE-repo-download-sync.md)
- [一键还原使用指南](GUIDE-restore-oneclick.md)
- [配置参考](GUIDE-config-reference.md)
- [整体设计](../../20-design/DSN-overview.md)

---

## 变更记录

| 版本 | 日期 | 变更说明 | 编制 |
|---|---|---|---|
| v1.0 | 2026-12-08 | 初始基线化：补 ISO 文档头与变更记录；口径对齐现行配置与活跃分支约定（B23 清理批次） | AI Agent (zeek.zhao) |
