# 配置参考

| 文档属性 | 内容 |
|---|---|
| 编号 | %s |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | {{USER_NAME}} |
| 状态 | 生效中 |

`config/config.yaml` 是运行时唯一权威配置源。所有脚本统一经 `tools/common/pool_config.py` 读取；环境变量覆写**只在 pool_config 发生**，工具内不得重复定义同类常量。PyYAML 不可用时回退内置默认值（离线工具集场景）。

## 1. 逐项字典

### installer — 安装器

| 键 | 默认 | 作用 | 改动影响 |
|---|---|---|---|
| `version` | `v1.3` | 安装器版本号，`--version` 从此处读 | 改版本号只影响显示；禁止脚本内硬编码 |
| `kit_tag` | `kit` | 工具集固定 tag（stable 始终指向最新） | 改 tag 影响安装器拉取的工具集引用 |

### registry — 分发仓库访问

| 键 | 默认 | 作用 | env 覆写 |
|---|---|---|---|
| `base` | `https://ghcr.io` | 仓库基址/代理注入点 | `GHCR_BASE` |
| `timeout_token` | `30` | 令牌交换超时（秒） | — |
| `timeout_json` | `120` | 清单/列表 JSON 拉取超时 | — |
| `timeout_blob` | `600` | 大对象下载超时 | — |
| `timeout_sync` | `300` | 副通道/packages API 超时 | — |

> 分发包全名不在 YAML 写死，由 `registry.base` + `owner.name` 派生（`pool_config.IMAGE_REPO`），避免 owner 覆写时漂移。

### owner / retention / thresholds

| 键 | 默认 | 作用 | 改动影响 |
|---|---|---|---|
| `owner.name` | `zeek-zhao` | 脚本/分发包名/鉴权共用主体（env `POOL_OWNER`） | 改它同时切换分发包名与主体 |
| `retention.keep_versions` | `2` | 每桶保留最新 2 个版本，`stable` 指向最新 | 改大保留更多历史版本，占用更多空间 |
| `thresholds.image_split_gb` | `8` | 桶体积告警阈值（GB，仅告警不自动拆桶） | 调小告警更敏感；只告警，不改变分桶结构 |
| `thresholds.repo_max_gb` | `8` | B20/R08：单仓硬上限（GB），超限构建报错 rc=10；`big-<仓名>` 桶豁免 | 调小更早拦截超大仓；豁免桶不受限 |

### concurrency / retry / build

| 键 | 默认 | 作用 |
|---|---|---|
| `concurrency.restore_jobs` | `4` | 多仓还原并行度 |
| `concurrency.mirror_jobs` | `4` | 本地落位并行度 |
| `concurrency.repo_sync_j` | `4` | `repo sync` 并发（XML `<default sync-j>`） |
| `retry.backoff_seconds` | `[5,15,45,90,120]` | 断连指数退避序列（秒） |
| `build.goproxy` | `https://proxy.golang.org,direct` | 构建期 Go 代理（env `GOPROXY`） |

### lists — 清单

| 键 | 作用 |
|---|---|
| `groups` | 分组清单（构建矩阵枚举，当前 15 组）。`image` 维度由 Excel 派生，不在此列 |
| `big_repos` | 登记的大仓（`组:owner/repo.git`）；拆分时优先独立 |
| `lfs_repos` | LFS 白名单（空=降级预留） |
| `proxy_candidates` | 代理候选 `host` + `desc`（安装器菜单数据源） |

> 已删除 `unpublished_groups`：矩阵内分发包必须存在，缺失即失败。

### paths — 路径

| 键 | 默认 | 作用 |
|---|---|---|
| `workbook` | `config/data/manifests.xlsx` | Excel 事实源 |
| `snapshot` | `config/data/manifests-excel-snapshot.json` | 机器可读快照 |
| `manifest_root` | `manifests` | 生成的清单根目录 |
| `build_ctx` | `out/pool` | 构建上下文目录 |
| `jwe_public_key` | `config/keys/jwe.pub` | 公钥（可入库，构建侧加密用） |
| `jwe_private_key` | `config/keys/jwe.key` | 私钥**路径占位**，不参与运行时读取 |
| `decoder` | `ctd-decoder` | JWE 解密静态二进制 |
| `containerd_socket` | `/run/pool/containerd.sock` | 构建侧 socket |
| `ctr_enc` | `ctr-enc` | JWE 加密工具 |

> `self_owner` / `use_proxy_https` / `quickstart_remote` 的实际值来自 Excel 快照的 config 表，不在 YAML 重复声明。仅 `manifest_gen.data_start_row`（=3）由生成器消费。

### credentials — 凭证（只写环境变量名，不写明文）

| 键 | 值 | 用途 | 访问器 |
|---|---|---|---|
| `github_api_env` | `GH_TOKEN` | REST API（兜底 `GITHUB_TOKEN`）：仓信息回填/统计 | `cred_api_token()` |
| `ghcr_env` | `GH_PAT` | 分发包推拉与清理（需 `delete:packages`） | `cred_ghcr_token()` |

### kit.files — 工具集分发清单

唯一权威源，构建工作流据此生成拷贝/校验/打包列表。含 `pool_restore.py` / `pool_mirror.py` / `pool_installer.py` / `pool-installer.sh` / `pool_orchestrator.py`（编排三段）/ `kit_pull.py` / `pool_config.py` 等，以及快照 JSON 与 `by-owner` XML。

## 2. 密钥与公钥路径约定

- **公钥**（`config/keys/jwe.pub`）：可入库，构建侧加密 private 内容时用。
- **私钥**（`jwe.key` / `key.txt`）：**绝不入库**。由用户通过 `--key-dir` / `--key` 参数传入，只读引用、不复制，权限 600。`config/keys/jwe.key.example` 仅占位说明。
- YAML 的 `paths.jwe_private_key` 只是路径占位声明，不参与运行时读取——实际路径一律以参数为准。

## 3. env 覆写速查

| env | 覆写对象 | 触发环节 |
|---|---|---|
| `GHCR_BASE` | `registry.base` | 直连失败时指定代理 |
| `POOL_OWNER` | `owner.name` | 分发包名/主体切换 |
| `GOPROXY` | `build.goproxy` | 构建期 Go |
| `GH_PAT` | `credentials.ghcr_env` | 构建推送/清理 |
| `GH_TOKEN` / `GITHUB_TOKEN` | `credentials.github_api_env` | REST API 脚本 |

**凭证口径**：还原与更新默认不需要任何访问令牌；公开内容匿名可取，受限内容只需 JWE 私钥。

## 参考

- [repo 下载与同步](GUIDE-repo-download-sync.md)
- [一键还原使用指南](GUIDE-restore-oneclick.md)
- [Excel 到清单的更新流程](GUIDE-excel-to-manifest.md)
- [整体设计](../../20-design/DSN-overview.md)

---

## 变更记录

| 版本 | 日期 | 变更说明 | 编制 |
|---|---|---|---|
| v1.0 | 2026-12-08 | 初始基线化：补 ISO 文档头与变更记录；口径对齐现行配置与活跃分支约定（B23 清理批次） | AI Agent (zeek.zhao) |
