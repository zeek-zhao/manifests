| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261204-007（M4） |
| 版本 | v1.0 |
| 日期 | 2026-12-04 |
| 编制 | AI Agent (zeek.zhao) |
| 状态 | 生效中（工程配置字典，取代跨脚本工具链手册 §0 配置段的入口地位） |

# M4 · 工程配置手册

面向配置者/二次开发者：逐项解释 `config/config.yaml` 的用途、env 覆写方式、密钥路径约定。

**唯一权威源**：[`config/config.yaml`](../../config/config.yaml)。所有脚本统一经 [`tools/common/pool_config.py`](../../tools/common/pool_config.py) 读取；env 覆写**只在 pool_config 发生**，禁止在工具内重复定义同类常量。

## 1. 逐项字典表

### registry — 镜像仓库访问

| 键 | 默认 | 用途 | env 覆写 |
|---|---|---|---|
| `base` | `https://ghcr.io` | registry 基址/代理注入点 | `GHCR_BASE` |
| `timeout_token` | 30 | token 交换超时（秒） | — |
| `timeout_json` | 120 | manifest/list JSON 拉取超时 | — |
| `timeout_blob` | 600 | blob 大对象下载超时 | — |
| `timeout_sync` | 300 | 副通道/packages API 超时 | — |

> `image_repo`（镜像全名）**不在 YAML 写死**，由 `registry.base` + `owner.name` 派生（`pool_config.IMAGE_REPO`），避免 `POOL_OWNER` 覆写时漂移。

### owner — 主体

| 键 | 默认 | 用途 | env 覆写 |
|---|---|---|---|
| `name` | `zeek-zhao` | 脚本/镜像名/basic auth 共用主体 | `POOL_OWNER` |

### retention / thresholds / concurrency / retry / build

| 段.键 | 默认 | 用途 |
|---|---|---|
| `retention.keep_versions` | 3 | 每组保留的版本数（cleanup/prune），pool_cleanup `--keep` 默认 |
| `thresholds.big_repo_mb` | 500 | 超阈值仓独立 `-big` 浅仓镜像 |
| `concurrency.restore_jobs` | 4 | 多仓还原并行度（pool_restore `--jobs` 默认） |
| `concurrency.mirror_jobs` | 4 | mirror 落位并行度 |
| `concurrency.repo_sync_j` | 4 | repo XML `<default sync-j>` |
| `retry.backoff_seconds` | `[5,15,45,90,120]` | ghcr 断连指数退避序列 |
| `build.goproxy` | `https://proxy.golang.org,direct` | genpayload go run 代理（env `GOPROXY` 可覆写） |

### lists — 清单

| 键 | 用途 |
|---|---|
| `groups` | 组清单（CI 构建矩阵定义，当前 15 组）。注意：`--list-groups` 按 ghcr 已发布 tag 动态返回，可能少于此数（实测 10 组）——因部分组尚未发布/构建中，消费侧以动态返回为准 |
| `big_repos` | 大仓白名单，格式 `组:owner/repo.git` |
| `lfs_repos` | LFS 白名单（空=降级预留） |
| `proxy_candidates` | 代理候选 `host` + `desc`（installer 菜单数据源） |

### paths — 路径

| 键 | 默认 | 用途 |
|---|---|---|
| `workbook` | `config/data/manifests.xlsx` | Excel 事实源 |
| `snapshot` | `config/data/manifests-excel-snapshot.json` | 机器可读快照 |
| `manifest_root` | `manifests` | 生成的 repo 清单根目录 |
| `build_ctx` | `out/pool` | 构建上下文目录 |
| `jwe_public_key` | `config/keys/jwe.pub` | 公钥（可入库，构建侧加密用） |
| `jwe_private_key` | `config/keys/jwe.key` | 私钥**路径占位**（仅约定，内容绝不入库；占位说明见 `config/keys/jwe.key.placeholder`） |
| `decoder` | `ctd-decoder` | JWE 解密静态二进制 |
| `containerd_socket` | `/run/pool/containerd.sock` | containerd socket |
| `ctr_enc` | `ctr-enc` | JWE 加密工具 |

> `self_owner` / `use_proxy_https` / `quickstart_remote` 的实际值来自 Excel snapshot 的 config 表，**不在 YAML 重复声明**（避免死配置）。仅 `manifest_gen.data_start_row`（=3）由本模块消费。

### credentials — 凭证（只写环境变量名，绝不写明文）

| 键 | 值 | 用途 | 访问器 |
|---|---|---|---|
| `github_api_env` | `GH_TOKEN` | REST API（兜底 `GITHUB_TOKEN`）：仓信息回填/自有仓同步/统计 | `cred_api_token()` |
| `ghcr_env` | `GH_PAT` | ghcr/packages 推拉与清理（需 `delete:packages`） | `cred_ghcr_token()` / `cred_ghcr_env_name()` |

### kit.files — 消费套件分发文件清单

`pool_restore.py` / `pool_mirror.py` / `pool_installer.py` / `pool-installer.sh` / `ctd-decoder` / `README.txt` / `checksums.txt`。

## 2. 密钥与公钥路径约定

- **公钥**（`config/keys/jwe.pub`）：可入库，构建侧 `ctr-enc` 定向加密 private 层时用。
- **私钥**（`jwe.key` / `key.txt`）：**绝不入库**。由用户通过 `--key-dir` / `--key` 参数传入，只读引用、不复制；权限 600。`config/keys/jwe.key.placeholder` 仅为占位说明文件，不含私钥内容。
- YAML 的 `paths.jwe_private_key` 只是路径占位声明（与公钥对称），**不参与运行时读取**——实际路径一律以参数为准，避免双份配置漂移。

## 3. env 覆写速查

| env | 覆写对象 | 触发环节 |
|---|---|---|
| `GHCR_BASE` | registry.base | 直连失败时指定镜像代理 |
| `POOL_OWNER` | owner.name | 镜像名/主体切换 |
| `GOPROXY` | build.goproxy | genpayload 构建 |
| `GH_PAT` | credentials.ghcr_env | 构建推送/packages 清理/私有更新兜底 |
| `GH_TOKEN` / `GITHUB_TOKEN` | credentials.github_api_env | REST API 脚本 |

**凭证口径**：还原/拉镜像默认不需要任何 PAT（详见 [M2 §2](GUIDE-20261204-005-encrypted-restore-quick-v1.3.md) 与 [README 凭证口径表](../../README.md)）。

## 参考

- [跨脚本工具链手册](GUIDE-20261204-003-toolchain-handbook-v1.0.md)
- [整体设计文档](../../20-design/DSN-20261204-002-project-overview-v1.0.md)
