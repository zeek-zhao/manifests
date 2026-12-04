# manifests

`manifests` 是多仓库 repo manifest 管理工程。它基于 `catalogs/manifests.xlsx`（Excel 单一事实来源）生成标准 XML 清单，支持按平台、语言、主题和 owner 维度拆分使用。

## 快速使用

```bash
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/generated/by-owner/zeek-zhao.xml
repo sync -j30
```

## 镜像池（ghcr 公开分发）

全量仓库组已构建为加密容器镜像池：`ghcr.io/zeek-zhao/manifests`（tag = `<组>` 固定 + `<组>-<YYYYMMDD>` 日期 + `<组>-meta` 载荷 + `kit` 消费套件；private 仓库层经 imgcrypt JWE 加密，公开可拉、密文安全）。

- 消费入口：`docs/00-guide/GUIDE-20261128-017-pool-consume-v1.9.md`（离线消费/还原/落位全流程）
- 一键套件：`docker pull ghcr.io/zeek-zhao/manifests:kit`（含 pool_restore/pool_mirror/ctd-decoder，解包即用）
- 生产运维：`docs/00-guide/GUIDE-20261129-001-image-pool-operations-v1.5.md`（密钥全生命周期/触发/巡检）

## 目录说明

- `catalogs/`：仓库配置数据源，`manifests.xlsx` 为单一事实来源（19 列主表 + 统计 sheet，详见使用说明）；`manifests-excel-snapshot.json` 为生成器导出的机器可读快照（中文直出，随 Excel 同步更新，便于 PR 审阅）
- `manifests/`：生成后的清单目录
- `manifests/generated/`：按维度拆分的清单
- `manifests/examples/`：面向 `repo init` 的最小示例清单
- `tools/`：生成、校验、Excel 数据源与自有仓库同步脚本
- `docs/`：按 ISO 文档规范分类（`00-guide` 使用说明 / `10-task` 任务书 / `20-design` 设计 / `30-plan` 计划 / `40-log` 日志 / `50-report` 报告 / `60-reference` 参考），命名 `<类型>-<日期>-<序号>-<主题>-v<版本>.md`，详见 [使用说明](docs/00-guide/GUIDE-20261128-001-manifest-usage-guide-v1.3.md)

## 生成与校验

```bash
cd /path/to/manifests
python3 tools/generate_manifests.py --excel            # 从 Excel 生成 manifests/
python3 tools/generate_manifests.py --excel --check
python3 tools/validate_manifests_xlsx.py              # Excel 结构与规则校验
python3 tools/catalog_to_markdown.py                  # 重生成 docs/catalog.md
GH_TOKEN=<PAT> python3 tools/sync_self_repos.py --dry-run  # 自有仓库事实同步（预览）
GH_TOKEN=<PAT> python3 tools/stats_report.py               # 动态统计 sheet 与图表刷新
GH_TOKEN=<PAT> python3 tools/autofill_repos.py [--repo owner/repo.git]  # 新仓库空字段自动填充（TSK-015）
pre-commit run --all-files
```

### 工具链一览（构建链 / 消费链）

所有可调参数（registry、owner、并发、退避、阈值、路径、清单、凭证环境变量名）集中在 [`config/config.yaml`](config/config.yaml)，脚本统一经 `tools/pool_config.py` 读取；完整命令与数据流见 [跨脚本工具链手册](docs/00-guide/GUIDE-20261204-003-toolchain-handbook-v1.0.md)。

| 环节 | 关键脚本 | 输入 → 输出 |
|---|---|---|
| 生成校验链 | `generate_manifests.py` / `validate_manifests_xlsx.py` / `catalog_to_markdown.py` / `check_snapshot_sync.py` / `check_md_links.py` | xlsx/snapshot → `manifests/*.xml` + `docs/catalog.md` + 门禁 |
| GitHub 事实同步 | `sync_self_repos.py` / `autofill_repos.py` / `stats_report.py` | GitHub REST → xlsx（需 `GH_TOKEN`） |
| 构建链 | `pool_build.py`（fetch→build→encrypt→push→meta）/ `pool_scan.py` / `pool_cleanup.py` / `ci_matrix.py` | 快照 + config → ghcr 组池镜像 |
| 消费链 | `pool-installer.sh`（交互编排）/ `pool_restore.py` / `pool_mirror.py` | 组镜像 → `projects/<origin>.git` → 本地 mirror + repo XML |
| 共享模块 | `pool_config.py` / `pool_manifest.py` / `pool_registry.py` / `pool_lfs.py` / `pool_kit.py` / `pool_installer.py` | 单一实现，被上述脚本复用 |

凭证分层：**JWE 私钥**（`jwe.key`，还原 ghcr 加密层）与 **GitHub PAT**（`GH_TOKEN`/`GH_PAT`，拉私有包/克隆 manifest/回推）互不可替代；YAML 只存环境变量名与公钥路径，不写任何密钥明文。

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

长期推荐使用 SSH 免密：

```bash
ssh-keygen -t ed25519 -C "your-email@example.com"
cat ~/.ssh/id_ed25519.pub
```

将公钥添加到对应 Git 平台后，可直接使用 git@... 地址初始化。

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

- SSH 模式：确认公钥已上传平台，ssh -T git@github.com 或 ssh -T git@gitee.com 验证
- HTTPS 模式：清理旧凭证后重试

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

- [使用说明（清单结构/字段含义/同步流程/统计表）](docs/00-guide/GUIDE-20261128-001-manifest-usage-guide-v1.3.md)
- [快速上手](docs/00-guide/GUIDE-20261128-002-quickstart-v1.0.md)
- [Repo 清单关键字参考](docs/60-reference/REF-20261128-004-manifest-keywords-v1.0.md)
- [架构与设计](docs/60-reference/REF-20261128-002-architecture-v1.0.md)
- [实现要点](docs/60-reference/REF-20261128-003-implementation-notes-v1.0.md)
- [pre-commit 钩子说明](docs/60-reference/REF-20261128-001-pre-commit-v1.0.md)
- [Git Repo - Google](https://gerrit.googlesource.com/git-repo/)
- [Repo 清单格式文档](https://gerrit.googlesource.com/git-repo/+/HEAD/docs/manifest-format.md)
- [Android 官方 Repo 命令参考资料](https://source.android.com/source/using-repo?hl=zh-cn)
