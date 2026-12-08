| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261204-003 |
| 版本 | v1.0 |
| 日期 | 2026-12-04 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | {{USER_NAME}} |
| 状态 | 已归档（历史文档，仅供追溯） |

# 跨脚本工具链手册

本手册把分散在 `tools/`（按 generate/sync/build/consume/common 五条链分层）的生成、同步、构建、消费脚本串成两条链（构建链 / 消费链），并给出每个脚本的输入输出与关键命令。所有可调参数集中在 [`config/config.yaml`](../../../config/config.yaml)，脚本统一经 `tools/common/pool_config.py` 读取——**禁止在脚本内重复定义同类常量**。

> **精简说明**：配置字典表见 [配置参考](../../00-guide/GUIDE-config-reference.md)（原 GUIDE-20261204-007 已归档并由现行配置参考取代）；凭证分层口径见 [README](../../README.md)。本手册只讲脚本级命令链。

## 1. 生成校验链（Excel → XML）

```bash
python3 tools/generate/generate_manifests.py --excel [--check] [--xlsx F] [--export-json F]
python3 tools/generate/validate_manifests_xlsx.py [--normalize] [--export-json]
python3 tools/generate/catalog_to_markdown.py [--check]
python3 tools/generate/check_snapshot_sync.py [--snapshot F]
python3 tools/generate/check_md_links.py
```

| 脚本 | 职责 | 关键命令 |
|---|---|---|
| `generate_manifests.py` | 从工作簿生成 repo XML；`--check` 一致性校验；`--export-json` 导快照 | `--excel [--check] [--xlsx F] [--export-json F]` |
| `validate_manifests_xlsx.py` | 工作簿结构/规则校验；`--normalize` 重排版/下拉 | `[--normalize] [--export-json]` |
| `catalog_to_markdown.py` | 工作簿渲染为 `docs/90-archive/catalog.md`；`--check` 校验是否过期 | `[--check]` |
| `check_snapshot_sync.py` | 快照与工作簿仓名集合/条数一致性门禁 | `[--snapshot F]` |
| `check_md_links.py` | 校验 README 与 docs 内链路径存在 | 无参 |

数据流：`config/data/manifests.xlsx`（单一事实来源）→ `manifests/*.xml` + `docs/90-archive/catalog.md`，快照 `config/data/manifests-excel-snapshot.json` 与工作簿经门禁对齐。

## 2. GitHub 事实同步链

| 脚本 | 职责 | 关键命令 |
|---|---|---|
| `sync_self_repos.py` | 自有仓事实同步：branch/description/visibility/size/path（历史口径：size 列已退役）；消失仓删行，新知识列不覆盖 | `[--xlsx F] [--dry-run]`，需 `GH_TOKEN` |
| `autofill_repos.py` | 新仓空字段自动填充 | `[--repo owner/repo.git] [--xlsx F] [--dry-run]` |
| `stats_report.py` | 拉 GitHub 指标刷新动态统计 sheet 与图表 | `[--xlsx F]`，需 `GH_TOKEN` |

## 3. 构建链（快照 → ghcr 组池镜像）

| 脚本 | 职责 | 关键命令 |
|---|---|---|
| `pool_build.py` | 组池五阶段编排：fetch→build→encrypt→push→meta；大仓独立镜像 | `--group G [--stage S] [--tag T] [--big-mb N] [--ctx D]` |
| `pool_scan.py` | 构建目录门禁：原子性/清单一致性/敏感文件名扫描 | `--ctx D [--snapshot F]` |
| `pool_cleanup.py` | ghcr 历史版本 / 构建后清理 CLI（dry-run 缺省） | `history / after-build` 子命令 |
| `ci_matrix.py` | CI 组矩阵与 tag 生成（读 GROUPS / config.yaml） | `plan` |

数据流：`config/data/manifests-excel-snapshot.json` + `config/config.yaml` → 每组 OCI 镜像（`manifests:<组>` / `:<组>-meta` / `:<组>-<仓>-big`）。private 层经 `ctr-enc`（imgcrypt JWE）定向加密，公钥 `config/keys/jwe.pub`（可入库），私钥绝不入库（占位说明见 `config/keys/jwe.key.placeholder`）。

## 4. 消费链（组镜像 → 本地 mirror）

| 脚本 | 职责 | 关键命令 |
|---|---|---|
| `pool-installer.sh` | 交互安装器：选组(含 owner)/密钥门禁/还原/mirror 落位编排；清单读本地快照 | `[--group G] [--key-dir D] [--mirror P] [--yes] [--list-only]`（T2：不暴露 `--repos`，整组还原） |
| `pool_restore.py` | 拉组镜像还原仓；明文直拉 / 加密解密；增量 HEAD 对账；清单查询 | `--image I [--repo/--repos R] [--key K] [--out D] [--fresh] [--list/--list-groups/--check-key]` |
| `pool_mirror.py` | 池内 bare 仓落位本地 mirror 并生成 repo XML；在线拉取或 `--from-restore` 零下载复用 | `--image I --meta M` 或 `--from-restore D`；`--mirror-root D [--repos R] [--flat] [--fresh]` |

> Q3/T2：`pool_restore.py --repo/--repos` 与 `pool_mirror.py --repos` 保留供 CI 与脚本直调；仅 `pool-installer.sh` 不向终端用户暴露仓级子集参数。

数据流：组镜像 → `projects/<origin>.git`（M33 新布局，与线上 manifest 语义 path 一致）→ 本地 mirror + `pool-manifest.xml`（repo `file://` 可用）。缺 key 时按还原范围降级：跳过加密仓、公开仓照常还原；`--check-key` 退出码 `0`=通过/全 public 跳过、`2`=密钥不可用、`3`=缺 key 降级。

## 5. 共享模块边界

| 模块 | 职责 |
|---|---|
| `pool_config.py` | 集中配置访问口（读 config.yaml；env 覆写唯一发生处） |
| `pool_manifest.py` | repo manifest XML 渲染单一实现 + `locked.xml` 生成（构建/还原共用） |
| `pool_registry.py` | 池清单 schema 校验 + `PoolError` 领域异常 + `pure_name` |
| `pool_lfs.py` | LFS OID 清单/对账（当前降级预留，白名单驱动） |
| `pool_kit.py` | kit 离线 README 渲染 |
| `pool_installer.py` | installer 纯函数库（解析镜像/清单/选择/密钥提示文案，无网络调用） |
