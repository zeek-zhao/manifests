| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261204-004（M1） |
| 版本 | v1.0 |
| 日期 | 2026-12-04 |
| 编制 | AI Agent (zeek.zhao) |
| 状态 | 生效中（取代 GUIDE-20261128-001 的 repo 段与 GUIDE-20261128-002 快速上手） |

# M1 · 常规 repo 下载与同步手册

面向**只走标准 `repo` 流程**的使用者：用 `repo init/sync` 按清单维度下载代码。若你的机器能正常访问 GitHub 且不需要镜像池加密还原，从这本开始即可。

> 离线/受限网络、需要一键脚本还原加密镜像的读者，请看 [M2 加密镜像一键还原手册](GUIDE-20261204-005-encrypted-restore-quick-v1.3.md)。
> 需要改 Excel、重新生成清单的维护者，请看 [M3 Excel 维护与 manifest 自动更新](GUIDE-20261204-006-excel-manifest-update-v1.0.md)。

## 1. 前提准备

1. 安装 `repo` 工具（Google repo，需 Python 3）：

```bash
mkdir -p ~/.bin
curl https://storage.googleapis.com/git-repo-downloads/repo > ~/.bin/repo
chmod a+x ~/.bin/repo
export PATH="$HOME/.bin:$PATH"
```

2. 配置 Git 身份与 HTTPS 凭证（全站 HTTPS remote，SSH 已退役）：

```bash
git config --global user.name "your-name"
git config --global user.email "your-email@example.com"
# HTTPS 凭证用 token 写入 ~/.netrc（权限 600），见 README「配置 Git 凭证管理」
```

## 2. 清单维度（选你要的 URL）

所有清单由 `tools/generate/generate_manifests.py` 从 `config/data/manifests.xlsx` 生成，位于 `manifests/` 下。按维度选一个 `repo init -m` 参数：

| 维度 | 清单文件 | 适用场景 |
|---|---|---|
| 全量（按平台） | `manifests/generated/by-platform/github.xml`、`gitee.xml`、`gitlab.xml`、`yoctoproject.xml` | 只拉某平台仓 |
| 自有仓（狗肉库） | `manifests/generated/by-owner/zeek-zhao.xml` | 只下 `zeek-zhao/` 前缀的自有代码（owner=self_owner 筛选） |
| 可见性 | `repo sync -g visibility-public` / `-g visibility-private` | 派生组，按公开/私有维度过滤（不再单列 by-visibility 文件） |
| 最小示例 | `manifests/examples/quickstart-https.xml`、`quickstart-zeek-zhao.xml` | 单仓首次体验/演示 |

清单分层复用 `manifests/_remotes.xml`（remote 定义）与 `manifests/_base.xml`（公共 hook），不要手工改生成物。

## 3. 标准 init / sync 流程

```bash
tmpdir=$(mktemp -d)
cd "$tmpdir"

# 全量 github 平台
repo init -u https://github.com/zeek-zhao/manifests.git -b main \
  -m manifests/generated/by-platform/github.xml

# 或：只拉自有仓
repo init -u https://github.com/zeek-zhao/manifests.git -b main \
  -m manifests/generated/by-owner/zeek-zhao.xml

# 或：最小示例（单仓）
repo init -u https://github.com/zeek-zhao/manifests.git -b main \
  -m manifests/examples/quickstart-https.xml

repo sync -c -j30                      # 全量同步，-j 按 CPU 调
repo sync -c -j30 sample/docker-sample # 只同步指定项目
```

## 4. 常用命令

```bash
repo sync -j$(nproc)                    # 并行同步
repo sync -c -j30                       # 仅当前 manifest 分支，减少下载量
repo list -f                            # 查看项目与路径
repo manifest -r -o locked.xml          # 导出锁定版本清单（精确到 revision）
repo diffmanifests old.xml new.xml      # 比较两份清单
repo forall -c 'git status'             # 对所有仓执行命令
```

进阶：本地 mirror 后可用 `file://` 清单离线同步（见 [M2](GUIDE-20261204-005-encrypted-restore-quick-v1.3.md) 的落位产物）。

## 5. FAQ

- **`repo sync` 报认证错误**：HTTPS 模式确认 `~/.netrc` token 有效、权限 600；清理旧凭证 `git credential-cache exit && rm -f ~/.git-credentials` 后重试。
- **只想下自己的代码**：用 `manifests/generated/by-owner/zeek-zhao.xml`（自有仓维度），不必拉全量。
- **某仓拉取失败**：先 `repo sync -c --force-sync <project>`；仍失败查该仓 platform/权限，私有仓需 HTTPS 凭证。
- **大仓（>500MB，如 ApolloAuto/apollo）**：不进标准组池，走独立浅仓镜像，见 [M2](GUIDE-20261204-005-encrypted-restore-quick-v1.3.md)。
- **离线/受限网络**：标准 `repo` 流程走不通时，改用**镜像池**加密分发——由 `pool_restore.py` 还原、`pool_mirror.py` 落位后仍可用 repo 同步，详见 [M2](GUIDE-20261204-005-encrypted-restore-quick-v1.3.md)。
- **清单是生成物**：要增删仓库/改维度，改 Excel 后按 [M3](GUIDE-20261204-006-excel-manifest-update-v1.0.md) 重新生成，不要手改 `manifests/*.xml`。

## 参考

- [M4 工程配置手册](GUIDE-20261204-007-config-reference-v1.0.md)
- [整体设计文档](../../20-design/DSN-20261204-002-project-overview-v1.0.md)
- 旧版使用说明已归档至 `docs/10-task/archive/`，编号 GUIDE-20261128-001/002。
