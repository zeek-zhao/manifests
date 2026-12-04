| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261204-003 |
| 版本 | v1.0 |
| 日期 | 2026-12-04 |
| 编制 | AI Agent (zeek.zhao) |
| 状态 | 生效中 |

# 跨脚本工具链手册

本手册把分散在 `tools/`（按 generate/sync/build/consume/common 五条链分层）的生成、同步、构建、消费脚本串成两条链（构建链 / 消费链），并给出每个脚本的输入输出与关键命令。所有可调参数集中在 [`config/config.yaml`](../../../config/config.yaml)，脚本统一经 `tools/common/pool_config.py` 读取——**禁止在脚本内重复定义同类常量**。

## 0. 配置单一来源（C-1~C-3）

`config/config.yaml` 是运行时唯一权威配置源，`pool_config.py` 是唯一读取口（env 覆写仅在此发生）：

| YAML 键 | 暴露的 pool_config 常量 | 用途 |
|---|---|---|
| `registry.base` / `timeout_*` | `GHCR_BASE` / `TIMEOUT_*` | ghcr 访问前缀（代理注入点）与请求超时 |
| `owner.name` | `OWNER` / `IMAGE_REPO` | 脚本/镜像名/basic auth 共用主体 |
| `retention.keep_versions` | `KEEP_VERSIONS` | 每组保留 tag 数 |
| `thresholds.big_repo_mb` | `BIG_REPO_MB` | 超大仓独立镜像阈值 |
| `concurrency.restore_jobs` / `mirror_jobs` / `repo_sync_j` | `RESTORE_JOBS` / `MIRROR_JOBS` / `REPO_SYNC_J` | 还原/落位并行度与 repo sync 并发 |
| `retry.backoff_seconds` | `BACKOFF_SECONDS` | 断连指数退避序列 |
| `lists.*` | `groups()` / `big_repos()` / `lfs_repos()` / `proxy_candidates()` | 组清单/大仓/LFS/代理候选（原 4 txt 并入） |
| `paths.*` | `WORKBOOK` / `SNAPSHOT` / `MANIFEST_ROOT` / `BUILD_CTX` / `JWE_PUBLIC_KEY` 等 | 工作簿/快照/输出/工具路径 |
| `credentials.*_env` | `CRED_GITHUB_API_ENV` / `CRED_GHCR_ENV` | 凭证环境变量名（不写明文） |
| `kit.files` | `kit_files()` | 随 kit 分发的脚本/二进制清单 |

env 覆写：`GHCR_BASE`、`POOL_OWNER`、`POOL_PROXIES`、`GH_TOKEN`/`GITHUB_TOKEN`、`GH_PAT`。PyYAML 钉版见 `requirements.txt`；离线 kit 场景 PyYAML 不可用时回退内置默认值。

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
| `catalog_to_markdown.py` | 工作簿渲染为 `docs/catalog.md`；`--check` 校验是否过期 | `[--check]` |
| `check_snapshot_sync.py` | 快照与工作簿仓名集合/条数一致性门禁 | `[--snapshot F]` |
| `check_md_links.py` | 校验 README 与 docs 内链路径存在 | 无参 |

数据流：`catalogs/manifests.xlsx`（单一事实来源）→ `manifests/*.xml` + `docs/catalog.md`，快照 `catalogs/manifests-excel-snapshot.json` 与工作簿经门禁对齐。

## 2. GitHub 事实同步链

| 脚本 | 职责 | 关键命令 |
|---|---|---|
| `sync_self_repos.py` | 自有仓事实同步：branch/description/visibility/size/path；消失仓删行，新知识列不覆盖 | `[--xlsx F] [--dry-run]`，需 `GH_TOKEN` |
| `autofill_repos.py` | 新仓空字段自动填充 | `[--repo owner/repo.git] [--xlsx F] [--dry-run]` |
| `stats_report.py` | 拉 GitHub 指标刷新动态统计 sheet 与图表 | `[--xlsx F]`，需 `GH_TOKEN` |

## 3. 构建链（快照 → ghcr 组池镜像）

| 脚本 | 职责 | 关键命令 |
|---|---|---|
| `pool_build.py` | 组池五阶段编排：fetch→build→encrypt→push→meta；大仓独立镜像 | `--group G [--stage S] [--tag T] [--big-mb N] [--ctx D]` |
| `pool_scan.py` | 构建目录门禁：原子性/清单一致性/敏感文件名扫描 | `--ctx D [--snapshot F]` |
| `pool_cleanup.py` | ghcr 历史版本 / 构建后清理 CLI（dry-run 缺省） | `history / after-build` 子命令 |
| `ci_matrix.py` | CI 组矩阵与 tag 生成（读 GROUPS / config.yaml） | `plan` |

数据流：`catalogs/manifests-excel-snapshot.json` + `config/config.yaml` → 每组 OCI 镜像（`manifests:<组>` / `:<组>-meta` / `:<组>-<仓>-big`）。private 层经 `ctr-enc`（imgcrypt JWE）定向加密，公钥 `keys/jwe.pub`（可入库），私钥绝不入库。

## 4. 消费链（组镜像 → 本地 mirror）

| 脚本 | 职责 | 关键命令 |
|---|---|---|
| `pool-installer.sh` | 交互式安装器：选组/选仓/密钥门禁/还原/mirror 落位编排 | `[--group G] [--repos R] [--key-dir D] [--mirror P] [--yes] [--list-only]` |
| `pool_restore.py` | 拉组镜像还原仓；明文直拉 / 加密解密；增量 HEAD 对账；清单查询 | `--image I [--repo/--repos R] [--key K] [--out D] [--fresh] [--list/--list-groups/--check-key]` |
| `pool_mirror.py` | 池内 bare 仓落位本地 mirror 并生成 repo XML；在线拉取或 `--from-restore` 零下载复用 | `--image I --meta M` 或 `--from-restore D`；`--mirror-root D [--repos R] [--flat] [--fresh]` |

数据流：组镜像 → `projects/<origin>.git`（M33 新布局，与线上 manifest 语义 path 一致）→ 本地 mirror + `pool-manifest.xml`（repo `file://` 可用）。缺 key 时按勾选子集降级：跳过加密仓、公开仓照常还原；`--check-key` 退出码 `0`=通过/全 public 跳过、`2`=密钥不可用、`3`=缺 key 降级。

## 5. 共享模块边界

| 模块 | 职责 |
|---|---|
| `pool_config.py` | 集中配置访问口（读 config.yaml；env 覆写唯一发生处） |
| `pool_manifest.py` | repo manifest XML 渲染单一实现 + `locked.xml` 生成（构建/还原共用） |
| `pool_registry.py` | 池清单 schema 校验 + `PoolError` 领域异常 + `pure_name` |
| `pool_lfs.py` | LFS OID 清单/对账（当前降级预留，白名单驱动） |
| `pool_kit.py` | kit 离线 README 渲染 |
| `pool_installer.py` | installer 纯函数库（解析镜像/清单/选择/密钥提示文案，无网络调用） |

## 6. 凭证分层（K-5）

| 环节 | JWE 私钥 | GitHub PAT |
|---|---|---|
| 拉取 kit / public 组镜像 | 不需要 | 公开包不需要 |
| 还原 public 仓（明文层） | 不需要 | 不需要 |
| 还原 private 仓（加密层） | 需要 | 拉私有包可能需要 |
| mirror 落位（复用 restore 产物） | public 不需要，private 已在还原步解密 | 不需要 |
| 克隆 manifest 仓 / 回推 GitHub | 不需要 | 需要 |

JWE 私钥（`jwe.key`/`key.txt`，PKCS8）从管理者备份仓库获取；YAML 只存其路径占位与 PAT 的环境变量名，不写任何密钥明文。
