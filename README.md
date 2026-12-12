# manifests

`manifests` 是**多仓库代码分发工程**：以 `config/data/manifests.xlsx` 为单一事实来源，生成标准 repo XML 清单，并提供两条消费路径——

1. **标准 repo 路径**：直接 `repo init/sync` 拉清单里的仓库（联网、按维度选清单）。
2. **镜像池路径**：把仓库组打包成 ghcr 加密镜像，离线/受限网络下一键脚本还原 + 本地落位后仍可用 repo 同步。

整体定位、数据流、模块边界与扩展点见 [整体设计文档](docs/20-design/DSN-overview.md)。

## 活跃文档（两份）

| 文档 | 受众 | 解决什么 |
|---|---|---|
| [使用一本通](docs/00-guide/GUIDE-main.md) | 全体使用者 | 标准 repo 下载、镜像池一键还原、kit、维护者流程、凭证口径 |
| [整体设计](docs/20-design/DSN-overview.md) | 全体 | 定位/数据流/分桶/两阶段还原/检出流程图 |

> 历史任务书、计划、日志、参考与旧版手册已归入 `docs/90-archive/`（不删除，仅供追溯）。

## 快速使用

```bash
# 标准 repo 路径：按自有仓维度（owner=self_owner）
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/generated/by-owner/zeek-zhao.xml
repo sync -j30
```

## 镜像池（ghcr 公开分发）

全量仓库组已构建为加密容器镜像池：`ghcr.io/zeek-zhao/manifests`（tag = `<组>` 固定 + `<组>-<YYYYMMDD>` 日期 + `<组>-meta` 载荷 + `kit` 消费套件；private 仓库层经 imgcrypt JWE 加密，公开可拉、密文安全）。一键还原（restore-oneclick）脚本与两阶段还原、检出流程详见 [使用一本通 §3/§4](docs/00-guide/GUIDE-main.md)。

## 目录说明

- `config/`：工程配置单一入口——`config.yaml`（运行时唯一权威配置源：registry/owner/并发/退避/阈值/清单/路径/凭证变量名）；`data/`（`manifests.xlsx` 单一事实来源 + `manifests-excel-snapshot.json` 机器可读快照）；`keys/`（`jwe.pub` 构建侧公钥 + `jwe.key.example` 私钥占位说明，私钥内容绝不入库）
- `manifests/generated/`：生成后的 repo XML 清单（`by-platform/`、`by-owner/`、`by-language/`、`by-topic/` 四维；可见性用 `repo sync -g visibility-public/visibility-private` 派生）；`manifests/examples/` 为最小示例；共享 `_remotes.xml`/`_base.xml`
- `tools/`：按五条链分层——`generate/`（生成校验）/ `sync/`（GitHub 事实同步，含 `engine/support.py` 单体）/ `build/`（镜像构建）/ `consume/`（还原落位，入口 `pool-installer.sh`）/ `common/`（共享库）/ `tests/`（单测）；统一配置经 `common/pool_config.py`
- `manifests/`：生成物根目录（repo XML 清单）
- `docs/`：活跃两层——`00-guide/`（GUIDE-main 一本通）+ `20-design/`（DSN-overview）；历史文档全部归档在 `90-archive/`（按原子目录分层存放 + 生成的 catalog.md，不删除仅供追溯），命名 `<类型>-<日期>-<序号>-<主题>-v<版本>.md`

## 生成与校验

```bash
cd /path/to/manifests
python3 tools/generate/generate_manifests.py --excel            # 从 Excel 生成 manifests/
python3 tools/generate/generate_manifests.py --excel --check
python3 tools/generate/validate_manifests_xlsx.py              # Excel 结构与规则校验
python3 tools/generate/catalog_to_markdown.py                  # 重生成 docs/90-archive/catalog.md
GH_TOKEN=<PAT> python3 tools/sync/sync_self_repos.py --dry-run  # 自有仓库事实同步（预览）
GH_TOKEN=<PAT> python3 tools/sync/stats_report.py               # 动态统计 sheet 与图表刷新
GH_TOKEN=<PAT> python3 tools/sync/autofill_repos.py [--repo owner/repo.git]  # 新仓库空字段自动填充
pre-commit run --all-files
```

### 工具链一览

所有可调参数集中在 [`config/config.yaml`](config/config.yaml)，脚本统一经 `tools/common/pool_config.py` 读取；逐项配置说明见 `config.yaml` 内注释。

| 环节（目录） | 关键脚本 | 输入 → 输出 |
|---|---|---|
| 生成校验链 `tools/generate/` | `generate_manifests.py` / `validate_manifests_xlsx.py` / `catalog_to_markdown.py` / `check_snapshot_sync.py` / `check_md_links.py` / `ci_matrix.py` | xlsx/snapshot → `manifests/*.xml` + `docs/90-archive/catalog.md` + 门禁 |
| GitHub 事实同步 `tools/sync/` | `engine/support.py`（sync_self_repos / autofill_repos / stats_report 等子命令） | GitHub REST → xlsx（需 `GH_TOKEN`） |
| 构建链 `tools/build/` | `pool_build.py`（fetch→build→encrypt→push→meta）/ `pool_scan.py`（构建期门禁）/ `pool_cleanup.py` / `pool_kit.py` / `pool-tools/` | 快照 + config → ghcr 组池镜像 |
| 消费链 `tools/consume/` | `pool-installer.sh`（薄壳交互编排）/ `pool_restore.py` / `pool_mirror.py` / `kit_pull.py` | 组镜像 → `projects/<origin>.git` → 本地 mirror + repo XML |
| 共享库 `tools/common/` | `pool_config.py` / `pool_manifest.py` / `pool_registry.py` / `pool_lfs.py` / `pool_installer.py` | 单一实现，被上述脚本复用 |

凭证分层：**JWE 私钥**（`jwe.key`，仅还原 ghcr 加密层时需要）与 **GitHub 凭证**（`GH_PAT` 用于 ghcr/packages 推送与构建清理；`GH_TOKEN`/`GITHUB_TOKEN` 用于 REST API）互不可替代。**零克隆快速安装/还原拉镜像默认不需要任何 PAT**——镜像包匿名可拉，私有仓内容已加密、只需 JWE 私钥。YAML 只存环境变量名与公钥/私钥路径约定，不写任何密钥明文；完整口径表见 [使用一本通 §3.5](docs/00-guide/GUIDE-main.md)。

## .pre-commit-config.yaml 使用方法

当前仓库使用 pre-commit 保证 JSON、XML 和生成结果一致性，包含：pre-commit-hooks（check-xml、check-json、行尾与空白规范）、pretty-format-json（2 空格、中文直出不转义）、本地钩子 generate-manifests-excel-check / validate-manifests-xlsx / catalog-markdown-check。

```bash
python3 -m pip install --user pre-commit
pre-commit install
pre-commit run --all-files      # 手动检查全部文件
```

当 JSON/Markdown 被钩子自动格式化后，重新 git add 再提交即可。

## 配置 Git 凭证管理

> repo 安装/init/sync 流程与常用命令见 [使用一本通 §1/§5](docs/00-guide/GUIDE-main.md)；本节只保留 HTTPS 凭证配置（全站 HTTPS，SSH 已退役）。

如果你使用 HTTPS 拉取仓库，建议配置凭证管理，避免频繁输入用户名密码：

```bash
git config --global credential.helper store
```

> **历史备注**：早期版本曾推荐 SSH 免密，本工程已统一全站 HTTPS remote、SSH 退役；请勿再使用 SSH 地址初始化。

## 参考文档

- [使用一本通](docs/00-guide/GUIDE-main.md)（清单结构/一键还原/kit/维护流程）
- [整体设计](docs/20-design/DSN-overview.md)
- 历史参考（归档）：`docs/90-archive/60-reference/`
- [Git Repo - Google](https://gerrit.googlesource.com/git-repo/)
- [Repo 清单格式文档](https://gerrit.googlesource.com/git-repo/+/HEAD/docs/manifest-format.md)
- [Android 官方 Repo 命令参考资料](https://source.android.com/source/using-repo?hl=zh-cn)
