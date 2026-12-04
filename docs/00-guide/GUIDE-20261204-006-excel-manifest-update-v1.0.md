| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261204-006（M3） |
| 版本 | v1.0 |
| 日期 | 2026-12-04 |
| 编制 | AI Agent (zeek.zhao) |
| 状态 | 生效中（整合原 image-pool-operations 场景 A/B 与跨脚本工具链手册生成段；原场景已从 key-lifecycle 手册迁出） |

# M3 · Excel 维护与 manifest 自动更新手册

面向**管理者/维护者**：改 Excel 清单 → 自动重新生成 manifest → 快照门禁；支持按自有仓（owner=self_owner）筛选单独出清单。

## 1. 数据源与生成链

```
config/data/manifests.xlsx（事实源，人工维护）
   → tools/generate/generate_manifests.py --excel  → manifests/*.xml + docs/catalog.md
   → config/data/manifests-excel-snapshot.json（机器可读快照，CI 自动重建）
   → 门禁：validate / check_snapshot_sync / check_md_links / generate --check
```

红线：**不要手改生成物**（`manifests/*.xml`、`docs/catalog.md`、快照 JSON）——下次生成会覆盖且校验报错。Excel 知识列（purpose/contents/relations/标签分类等）永不自动生成。

## 2. Excel 表结构要点

主表关键列：`name`（owner/repo.git）、`path`、`branch`、`platform`、`仓库属性`（public/private，加密判定依据）、`groups`（所属组，逗号分隔）、`topic`、`language`、`仓库大小(MB)` 等。三行结构：第 1 行表头、第 2 行列说明、第 3 行起数据。

自有仓 = `name` 以 `self_owner`（config 表配置，`zeek-zhao`）开头。

## 3. 常见维护操作

### A1 改既有仓属性（如 public→private）

1. 编辑 `config/data/manifests.xlsx` 目标行「仓库属性」列。
2. 推送 `main` → `excel-sync` 工作流自动重建快照并校验。
3. 注意：`private`→`public` 的仓，已推送加密层不会自动解密（保守策略）；确需明文化按新 tag 重跑组构建并人工核对。

### A2 新增仓入池

主表加行：`name`、`path`、**「仓库属性」必填**、`groups` 标组名；推送后自动同步（同 A1）。

### A3 新增组

编辑 `config/config.yaml` 的 `lists.groups`（组清单唯一出处，YAML 序列），追加如 `- devops`；推送后 CI 自动构建新组矩阵。

## 4. 手动生成与门禁命令

```bash
# 生成（生成链脚本在 tools/generate/）
python3 tools/generate/generate_manifests.py --excel
python3 tools/generate/catalog_to_markdown.py

# 门禁预检（CI 自动执行，本地可手动跑）
python3 tools/generate/generate_manifests.py --excel --check
python3 tools/generate/validate_manifests_xlsx.py --check
python3 tools/generate/check_snapshot_sync.py
python3 tools/generate/check_md_links.py
```

预期全部通过（validate 输出仓数统计，snapshot-sync 输出"仓名集合相等"）。

## 5. 自有仓（狗肉库）筛选与单独出清单

"狗肉库" = **自有仓筛选维度**：只下载/列出 `owner = self_owner`（`zeek-zhao/` 前缀）的仓，不拉全量。

- 使用现成清单：`manifests/generated/by-owner/zeek-zhao.xml`（`repo init -m` 指定，见 [M1](GUIDE-20261204-004-repo-download-sync-v1.0.md)）。
- 重新生成时清单由 `generate_manifests.py` 按 snapshot 的 `self_owner` 配置自动产出，无需手工维护。
- 统计自有仓：`sync_self_repos.py`（GitHub REST 同步自有仓属性，需 `GH_TOKEN`）。

## 6. 触发构建的三种方式

| 方式 | 触发条件 | 谁操作 |
|---|---|---|
| push 自动 | 推送命中 paths：`group-pool.yml`、`config/config.yaml`、`tools/build/**`、`tools/common/**`、`config/keys/jwe.pub` | 自动 |
| workflow_dispatch | `gh workflow run group-pool.yml --ref main -f groups=app,qt -f tag=my-tag` | 手动 |
| workflow_call | 被其他工作流调用 | 编排 |

CI 流程：plan（读组清单出矩阵）→ pool(matrix)：原子 fetch → build → pool_scan 门禁 → JWE 定向加密 private 层 → 红线自检 → push ghcr → -meta 载荷镜像 → 清理。

## 参考

- [M1 常规 repo 下载与同步](GUIDE-20261204-004-repo-download-sync-v1.0.md)
- [M4 工程配置手册](GUIDE-20261204-007-config-reference-v1.0.md)
- [跨脚本工具链手册](GUIDE-20261204-003-toolchain-handbook-v1.0.md)
