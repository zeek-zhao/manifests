# manifests

`manifests` 是**多仓库代码分发工程**：以 `catalogs/manifests.xlsx` 为单一事实来源，生成标准 repo XML 清单，并提供两条消费路径——

1. **标准 repo 路径**：直接 `repo init/sync` 拉清单里的仓库（联网、按维度选清单）。
2. **镜像池路径**：把仓库组打包成 ghcr 加密镜像，离线/受限网络下一键脚本还原 + 本地落位后仍可用 repo 同步。

整体定位、数据流、模块边界与扩展点见 [整体设计文档](docs/20-design/DSN-20261204-002-project-overview-v1.0.md)。

## 四本手册（按角色入口）

| 手册 | 受众 | 解决什么 |
|---|---|---|
| [M1 常规 repo 下载与同步](docs/00-guide/GUIDE-20261204-004-repo-download-sync-v1.0.md) | 标准 repo 用户 | 清单维度选择、init/sync、常用命令、FAQ |
| [M2 加密镜像一键还原（简版）](docs/00-guide/GUIDE-20261204-005-encrypted-restore-quick-v1.0.md) | 离线/受限网络用户 | 一键脚本、参数、产物；不展开加密原理 |
| [M3 Excel 维护与 manifest 自动更新](docs/00-guide/GUIDE-20261204-006-excel-manifest-update-v1.0.md) | 管理者/维护者 | 改表→重新生成→快照门禁；自有仓（狗肉库）筛选 |
| [M4 工程配置手册](docs/00-guide/GUIDE-20261204-007-config-reference-v1.0.md) | 配置者/二次开发者 | config.yaml 逐项字典、env 覆写、密钥路径约定 |

> 另有 [跨脚本工具链手册](docs/00-guide/GUIDE-20261204-003-toolchain-handbook-v1.0.md)（脚本级细节）与 [生产运维手册](docs/00-guide/GUIDE-20261129-001-image-pool-operations-v1.5.md)（密钥全生命周期/触发/巡检）。

## 快速使用

```bash
# 标准 repo 路径：按自有仓维度（owner=self_owner）
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/by-owner/zeek-zhao.xml
repo sync -j30
```

## 镜像池（ghcr 公开分发）

全量仓库组已构建为加密容器镜像池：`ghcr.io/zeek-zhao/manifests`（tag = `<组>` 固定 + `<组>-<YYYYMMDD>` 日期 + `<组>-meta` 载荷 + `kit` 消费套件；private 仓库层经 imgcrypt JWE 加密，公开可拉、密文安全）。一键套件：`docker pull ghcr.io/zeek-zhao/manifests:kit`（含 pool_restore/pool_mirror/ctd-decoder，解包即用）。详见 [M2](docs/00-guide/GUIDE-20261204-005-encrypted-restore-quick-v1.0.md)。

## 目录说明

- `catalogs/`：仓库配置数据源，`manifests.xlsx` 单一事实来源；`manifests-excel-snapshot.json` 为机器可读快照（随 Excel 同步更新）
- `manifests/`：生成后的 repo XML 清单（`by-platform/`、`by-owner/`、`by-visibility/`、`examples/` 等）与共享 `_remotes.xml`/`_base.xml`
- `tools/`：按五条链分层——`generate/`（生成校验）/ `sync/`（GitHub 事实同步）/ `build/`（镜像构建）/ `consume/`（还原落位）/ `common/`（共享库）/ `tests/`（单测）；统一配置经 `common/pool_config.py`
- `config/config.yaml`：运行时唯一权威配置源（registry/owner/并发/退避/阈值/清单/路径/凭证变量名）
- `docs/`：ISO 文档分类（`00-guide` 手册 / `10-task` 任务书含 `archive/` 归档 / `20-design` 设计 / `30-plan` 计划 / `40-log` 日志 / `50-report` 报告 / `60-reference` 参考），命名 `<类型>-<日期>-<序号>-<主题>-v<版本>.md`

## 生成与校验

```bash
cd /path/to/manifests
python3 tools/generate/generate_manifests.py --excel            # 从 Excel 生成 manifests/
python3 tools/generate/generate_manifests.py --excel --check
python3 tools/generate/validate_manifests_xlsx.py              # Excel 结构与规则校验
python3 tools/generate/catalog_to_markdown.py                  # 重生成 docs/catalog.md
GH_TOKEN=<PAT> python3 tools/sync/sync_self_repos.py --dry-run  # 自有仓库事实同步（预览）
GH_TOKEN=<PAT> python3 tools/sync/stats_report.py               # 动态统计 sheet 与图表刷新
GH_TOKEN=<PAT> python3 tools/sync/autofill_repos.py [--repo owner/repo.git]  # 新仓库空字段自动填充
pre-commit run --all-files
```

### 工具链一览（构建链 / 消费链）

所有可调参数（registry、owner、并发、退避、阈值、路径、清单、凭证环境变量名）集中在 [`config/config.yaml`](config/config.yaml)，脚本统一经 `tools/common/pool_config.py` 读取；逐项配置说明见 [M4 工程配置手册](docs/00-guide/GUIDE-20261204-007-config-reference-v1.0.md)，脚本级细节见 [跨脚本工具链手册](docs/00-guide/GUIDE-20261204-003-toolchain-handbook-v1.0.md)。

| 环节（目录） | 关键脚本 | 输入 → 输出 |
|---|---|---|
| 生成校验链 `tools/generate/` | `generate_manifests.py` / `validate_manifests_xlsx.py` / `catalog_to_markdown.py` / `check_snapshot_sync.py` / `check_md_links.py` / `ci_matrix.py` | xlsx/snapshot → `manifests/*.xml` + `docs/catalog.md` + 门禁 |
| GitHub 事实同步 `tools/sync/` | `sync_self_repos.py` / `autofill_repos.py` / `stats_report.py` | GitHub REST → xlsx（需 `GH_TOKEN`） |
| 构建链 `tools/build/` | `pool_build.py`（fetch→build→encrypt→push→meta）/ `pool_cleanup.py` / `pool_kit.py` / `pool-tools/` | 快照 + config → ghcr 组池镜像 |
| 消费链 `tools/consume/` | `pool-installer.sh`（交互编排）/ `pool_restore.py` / `pool_mirror.py` / `pool_scan.py` | 组镜像 → `projects/<origin>.git` → 本地 mirror + repo XML |
| 共享库 `tools/common/` | `pool_config.py` / `pool_manifest.py` / `pool_registry.py` / `pool_lfs.py` / `pool_installer.py` | 单一实现，被上述脚本复用 |

凭证分层（详见下方「凭证口径表」）：**JWE 私钥**（`jwe.key`，仅还原 ghcr 加密层时需要）与 **GitHub 凭证**（`GH_PAT` 用于 ghcr/packages 推送与构建清理；`GH_TOKEN`/`GITHUB_TOKEN` 用于 REST API）互不可替代。**零克隆快速安装/还原拉镜像默认不需要任何 PAT**——镜像包匿名可拉，私有仓内容已加密、只需 JWE 私钥；`GH_PAT` 仅在本地 mirror 后更新/回推私有仓代码、构建推送与 packages 清理时才需要。YAML 只存环境变量名与公钥/私钥路径约定，不写任何密钥明文。

### 凭证口径表（哪个环节需要哪种凭证）

| 环节 | JWE 私钥 | `GH_PAT`（ghcr/packages） | `GH_TOKEN`（REST API） |
|---|---|---|---|
| 拉取/还原镜像（零克隆快速安装） | 仅还原加密层（private 仓）时需要 | **不需要**（镜像包匿名可拉；403 回退仅兜底） | 不需要 |
| 还原 public 仓（明文层） | 不需要 | 不需要 | 不需要 |
| 本地 mirror 落位、`file://` 同步 | 不需要 | 不需要 | 不需要 |
| 本地 mirror 后更新/回推私有仓代码 | 不需要 | **需要**（拉私有更新/回推，需对应 scope） | 按需 |
| 构建推送 / packages 清理 | 不需要 | **需要**（`delete:packages`） | 不需要 |
| 仓信息回填 / 自有仓同步 / 统计图表 | 不需要 | 不需要 | **需要** |

## .pre-commit-config.yaml 使用方法

当前仓库使用 pre-commit 保证 JSON、XML 和生成结果一致性。配置文件是 .pre-commit-config.yaml，包含以下类型检查：

- pre-commit-hooks：check-xml、check-json、行尾与空白规范
- pretty-format-json：统一 JSON 格式（2 空格，保持原 key 顺序，中文直出不转义）
- 本地钩子 generate-manifests-excel-check：Excel 数据源生成一致性检查
- 本地钩子 validate-manifests-xlsx：catalogs/manifests.xlsx 结构与规则校验
- 本地钩子 catalog-markdown-check：docs/catalog.md 与 Excel 数据一致

首次安装与启用：

```bash
python3 -m pip install --user pre-commit
pre-commit install
```

常用命令：

```bash
# 手动检查全部文件
pre-commit run --all-files

# 只执行某一个 hook
pre-commit run generate-manifests-check --all-files

# 更新 hook 版本后回写 .pre-commit-config.yaml
pre-commit autoupdate
```

当 JSON/Markdown 被钩子自动格式化后，重新 git add 再提交即可。

## 常用初始化命令

```bash
# owner 维度：zeek-zhao（全站 HTTPS remote）
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/generated/by-owner/zeek-zhao.xml
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/generated/by-owner/zeek-zhao.xml -g gitee,sample

# 平台维度：仅 github
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/generated/by-platform/github.xml

# 最小示例：单仓快速拉取
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/examples/quickstart-zeek-zhao.xml
```

## repo 环境设置

Linux 环境推荐先安装 repo，再配置镜像与 Git 全局设置。

```bash
# 下载并安装 repo 工具
curl https://mirrors.tuna.tsinghua.edu.cn/git/git-repo -o repo
sudo mv repo /usr/local/bin/repo
sudo chmod +x /usr/local/bin/repo

# 可选：设置 repo 镜像源（国内网络建议）
echo 'export REPO_URL=https://mirrors.tuna.tsinghua.edu.cn/git/git-repo' >> ~/.bashrc
source ~/.bashrc

# 初始化 repo 配置（会写入用户名邮箱）
repo init --config-name
```

建议的 Git 全局配置：

```bash
git config --global pull.rebase true
git config --global fetch.prune true
```

## 配置 Git 凭证管理

如果你使用 HTTPS 拉取仓库，建议配置凭证管理，避免频繁输入用户名密码。

基础方案（跨平台简单可用）：

```bash
git config --global credential.helper store
```

Ubuntu 安全方案（libsecret）：

```bash
sudo apt-get update
sudo apt-get install -y libsecret-1-0 libsecret-1-dev
cd /usr/share/doc/git/contrib/credential/libsecret
sudo make
git config --global credential.helper /usr/share/doc/git/contrib/credential/libsecret/git-credential-libsecret
```

也可以使用 netrc：

```bash
touch ~/.netrc
chmod 600 ~/.netrc
cat >> ~/.netrc <<'EOF'
machine gitee.com
login your-username
password your-token-or-password
EOF
```

> **历史备注**：早期版本曾推荐 SSH 免密（`ssh-keygen` + `git@...`），本工程已统一全站 HTTPS remote、SSH 退役。上述 HTTPS + 凭证管理（`.netrc`）是当前唯一推荐方式，请勿再使用 SSH 地址初始化。

## repo 常用命令

```bash
# 并行同步
repo sync -j30
repo sync -j$(nproc)

# 仅同步当前 manifest 分支，减少下载量
repo sync -c -j30

# 查看项目与路径
repo list -f

# 导出锁定版本清单
repo manifest -r -o locked.xml

# 比较两份清单
repo diffmanifests old.xml new.xml

# 同步失败时强制覆盖本地 .repo/project-objects
repo sync --force-sync

# 保存当前代码状态，生成带有日期的清单文件
repo manifest -o $(date +%Y-%m-%d)_default.xml -r

# 移除清单中的 upstream 属性（可选）
sed -i s/' upstream="[^"]*"'//g $(date +%Y-%m-%d)_default.xml

# 使用本地清单文件
repo init -u file://$(pwd)/default.xml
```

## 常见问题

1) repo: command not found

- 确认 repo 在 PATH 中：which repo
- 如果在 /usr/local/bin/repo，确认 shell 环境加载了该路径

2) HTTPS 拉取反复要求输入密码

- 检查 git credential.helper 是否已配置
- gitee/github 建议使用 Token，不建议长期使用账号密码
- 检查 ~/.netrc 权限是否为 600

3) repo sync 报权限或认证错误

- HTTPS 模式（唯一推荐）：确认 `~/.netrc` 中 token 有效且权限 600，清理旧凭证后重试

```bash
git credential-cache exit
rm -f ~/.git-credentials
```

4) 本地 manifest 与 catalogs 不一致

- 重新生成并检查：

```bash
python3 tools/generate_manifests.py
python3 tools/generate_manifests.py --check
```

5) pre-commit 卡在某个 hook

- 单独运行该 hook 查看详情：pre-commit run <hook-id> --all-files
- 执行 pre-commit clean 后重试

## 参考文档

- [使用说明（清单结构/字段含义/同步流程/统计表）](docs/00-guide/GUIDE-20261204-004-repo-download-sync-v1.0.md)
- [快速上手](docs/00-guide/GUIDE-20261204-004-repo-download-sync-v1.0.md)
- [Repo 清单关键字参考](docs/60-reference/REF-20261128-004-manifest-keywords-v1.0.md)
- [架构与设计](docs/60-reference/REF-20261128-002-architecture-v1.0.md)
- [实现要点](docs/60-reference/REF-20261128-003-implementation-notes-v1.0.md)
- [pre-commit 钩子说明](docs/60-reference/REF-20261128-001-pre-commit-v1.0.md)
- [Git Repo - Google](https://gerrit.googlesource.com/git-repo/)
- [Repo 清单格式文档](https://gerrit.googlesource.com/git-repo/+/HEAD/docs/manifest-format.md)
- [Android 官方 Repo 命令参考资料](https://source.android.com/source/using-repo?hl=zh-cn)
