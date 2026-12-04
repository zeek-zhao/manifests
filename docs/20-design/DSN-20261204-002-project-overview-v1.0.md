| 文档属性 | 内容 |
|---|---|
| 编号 | DSN-20261204-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-04 |
| 编制 | AI Agent (zeek.zhao) |
| 状态 | 生效中（整体设计文档，聚合工程定位/数据流/模块边界/扩展点） |

# 整体设计文档 · manifests 多仓库代码分发工程

## 1. 工程定位

`manifests` 解决一个核心问题：**把分散在 GitHub/Gitee/GitLab/yoctoproject 的多仓库代码，按统一清单组织并可靠分发到使用者机器**。

- 事实源：`config/data/manifests.xlsx`（人工维护的仓库属性、分组、可见性）。
- 产出：标准 repo XML 清单 + ghcr 加密镜像池两条分发路径。
- 数据基线（2026-12-04）：132 仓（public 90 / private 42）；平台 github 111 / gitee 9 / gitlab 8 / yoctoproject 4；自有仓（zeek-zhao/ 前缀）63 个。

## 2. 两条消费路径

```
                        ┌─ 路径 A：标准 repo（联网）────────────────┐
Excel → 生成 → manifests XML ─ repo init/sync → 本地代码树
                        └─ 路径 B：镜像池（离线/受限）──────────────┐
   快照 → 构建 → ghcr 加密镜像 → pool-installer 一键 → pool_restore 还原
        → projects/<origin>.git → pool_mirror 落位 → repo XML → 本地代码树
```

- **路径 A（M1）**：适合能访问 GitHub 的用户。按平台/自有仓/可见性/示例维度选清单，`repo init -m <维度>` 即可。
- **路径 B（M2）**：适合离线/受限网络。private 仓内容以 JWE 加密存于公开可拉的镜像，只需 JWE 私钥即可还原，无需 GitHub PAT；落位后仍回到 repo 工作流。

## 3. 数据流

```
config/data/manifests.xlsx（事实源）
   │ generate（tools/generate/）
   ▼
manifests/*.xml + docs/catalog.md + config/data/manifests-excel-snapshot.json
   │ 门禁：generate --check / validate / snapshot-sync / md-links
   │ build（tools/build/）：fetch→build→encrypt→push→meta
   ▼
ghcr.io/zeek-zhao/manifests:<组>[-meta|-big|kit]
   │ consume（tools/consume/）：一键脚本→还原→落位
   ▼
projects/<origin>.git + 本地 mirror + repo XML
```

- **GitHub 事实同步（tools/sync/）**：`sync_self_repos`/`autofill_repos`/`stats_report` 从 GitHub REST 回填 Excel（需 `GH_TOKEN`）。
- **配置单一源**：`config/config.yaml`，经 `tools/common/pool_config.py` 读取；env 覆写只在 pool_config 发生。

## 4. 模块边界（tools/ 五条链 + common）

| 目录 | 职责 | 关键脚本 | 依赖边界 |
|---|---|---|---|
| `tools/generate/` | Excel → XLSX/快照/XML + 门禁 | generate_manifests、validate、catalog_to_markdown、check_*、ci_matrix | 独立，产出被 build 消费 |
| `tools/sync/` | GitHub REST → Excel | sync_self_repos、autofill_repos、stats_report | 依赖 generate 的 load_from_excel |
| `tools/build/` | 快照 → ghcr 镜像 | pool_build、pool_cleanup、pool_kit | 复用 consume 的下载函数（短期跨链，见 §6） |
| `tools/consume/` | 镜像 → 本地代码 | pool_restore、pool_mirror、pool-installer.sh、kit_pull.py | 自包含，可被 kit 扁平分发 |
| `tools/build/` | 快照 → 组池镜像 | pool_build、pool_scan、pool_cleanup | 构建期门禁与镜像编排 |
| `tools/common/` | 共享库 | pool_config、pool_manifest、pool_registry、pool_lfs、pool_installer、_bootstrap | 被各链 import，无反向依赖 |

**import 口径**：脚本一律裸名 import（`from pool_config import ...`），由每个脚本顶部的 bootstrap 注入 tools 根与各 chain 子目录到 `sys.path`。这样仓库内（多目录）与 kit 内（扁平目录）两种布局都能工作——kit 分发要求脚本同目录裸名运行，是硬约束。

## 5. 凭证模型

三类凭证互不替代，详见 [README 凭证口径表](../../README.md) 与 [M4](../../00-guide/GUIDE-20261204-007-config-reference-v1.0.md)：

| 通道 | env | 用途 | 还原是否需要 |
|---|---|---|---|
| JWE 私钥 | 参数 `--key-dir/--key` | 解 ghcr 加密层 | **仅 private 仓需要** |
| ghcr/packages | `GH_PAT` | 构建推送/packages 清理/私有更新兜底 | 默认不需要 |
| GitHub REST | `GH_TOKEN`/`GITHUB_TOKEN` | 仓信息回填/自有仓同步/统计 | 不需要 |

YAML 只存环境变量名与公钥/私钥路径约定，绝不写密钥明文。

## 6. 扩展点与已知边界

- **新增组**：改 `config/config.yaml lists.groups`，CI 自动构建新组矩阵（见 M3）。
- **新增大仓**：`lists.big_repos` 登记，独立 `-big` 浅仓镜像。
- **自有仓维度（狗肉库）**：owner=`self_owner` 筛选，清单 `manifests/generated/by-owner/zeek-zhao.xml` 自动生成（见 M3 §5）。
- **跨链依赖（已知边界）**：`pool_build` 复用 `pool_restore` 的 `ghcr_token/http_json`，`pool_mirror` 复用 `pool_restore` 的下载函数。本轮先平移目录保留该引用；后续可把纯下载/对账函数下沉到 `common/`，彻底解除跨链依赖（D5）。
- **LFS 内容池**：预留能力（stage_lfs 未接入调度），空白名单自动跳过，规划见 DSN-20261129-001。
- **kit 分发边界**：kit 内脚本扁平，bootstrap 自动回退到脚本自身目录，保证裸名 import 与仓库内一致。

## 7. 相关文档

- [M1 repo 下载同步](../../00-guide/GUIDE-20261204-004-repo-download-sync-v1.0.md) / [M2 加密还原](../../00-guide/GUIDE-20261204-005-encrypted-restore-quick-v1.3.md) / [M3 Excel 维护](../../00-guide/GUIDE-20261204-006-excel-manifest-update-v1.0.md) / [M4 配置手册](../../00-guide/GUIDE-20261204-007-config-reference-v1.0.md)
- [跨脚本工具链手册](../../00-guide/GUIDE-20261204-003-toolchain-handbook-v1.0.md) / [架构参考 REF-002](../../60-reference/REF-20261128-002-architecture-v1.0.md)
