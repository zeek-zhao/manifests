# repo 下载与同步指南

| 文档属性 | 内容 |
|---|---|
| 编号 | %s |
| 版本 | v1.1 |
| 日期 | 2026-12-10 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | {{USER_NAME}} |
| 状态 | 生效中 |

面向只走标准 `repo` 流程的使用者：用 `repo init/sync` 按清单维度下载代码。若机器能正常访问代码托管平台且不需要一键还原，从这本开始即可。

> 离线/受限网络、需要用一键脚本还原的读者，请看 [一键还原使用指南](GUIDE-restore-oneclick.md)。
> 需要改 Excel、重新生成清单的维护者，请看 [Excel 到清单的更新流程](GUIDE-excel-to-manifest.md)。

## 1. 安装 repo 工具

```bash
mkdir -p ~/.bin
curl https://storage.googleapis.com/git-repo-downloads/repo > ~/.bin/repo
chmod a+x ~/.bin/repo
export PATH="$HOME/.bin:$PATH"
```

若 `storage.googleapis.com` 不可达，改用镜像源：

```bash
curl https://mirrors.tuna.tsinghua.edu.cn/git-repo/download/repo > ~/.bin/repo
# 或
curl https://aosp.tuna.tsinghua.edu.cn/tools/repo > ~/.bin/repo
chmod a+x ~/.bin/repo
```

也可通过系统包管理器安装（版本可能偏旧，能用即可）：`apt install repo`（Ubuntu/Debian）、`brew install repo`（macOS）。安装后 `repo --version` 有输出即可。若安装遇到 Python 依赖问题，优先用上面的单文件 `repo` 脚本（自带 Python 3 运行环境即可）。

配置 Git 身份与 HTTPS 凭证（全站 HTTPS remote，SSH 已退役）：

```bash
git config --global user.name "your-name"
git config --global user.email "your-email@example.com"
# HTTPS 凭证写入 ~/.netrc（权限 600），见 README「配置 Git 凭证管理」
```

## 2. 清单维度

所有清单由 `tools/generate/generate_manifests.py` 从 `config/data/manifests.xlsx` 生成，位于 `manifests/` 下。清单采用 include 化结构：`manifests/default.xml` 只放 include，各分组在 `manifests/include/group-<g>.xml`，远端定义在 `manifests/remotes/`。

| 维度 | 清单文件 | 适用场景 |
|---|---|---|
| 默认（全量 include） | `manifests/default.xml` | 拉全部分组 |
| 自有仓 | `manifests/generated/by-owner/zeek-zhao.xml` | 只下 `zeek-zhao/` 前缀的自有代码 |
| 按平台 | `manifests/generated/by-platform/*.xml` | 只拉某平台仓 |
| 最小示例 | `manifests/examples/quickstart-*.xml` | 单仓首次体验 |

不手工改生成物；要增删仓库或改维度，改 Excel 后按 [Excel 到清单的更新流程](GUIDE-excel-to-manifest.md) 重新生成。

## 3. 标准 init / sync（远端清单；含 --mirror 建镜像）

```bash
tmpdir=$(mktemp -d); cd "$tmpdir"

# 默认全量（确认 manifest）
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/default.xml

# 或：按组过滤（repo 原生 -g，组名见 manifests/include/group-<组>.xml）
repo init -u https://github.com/zeek-zhao/manifests.git -b main   -m manifests/default.xml -g tools

repo sync -c -j30                       # 全量同步，-j 按 CPU 调
repo sync -c -j30 sample/docker-sample  # 只同步指定项目
```

### 3a. 建本地镜像（repo --mirror 原生三步）

目录 A 即镜像：裸仓真身落 `<A>/<owner>/<repo>.git`（与一键还原落位布局完全一致），消费可直接 `--reference=A`。

```bash
repo init -u https://github.com/zeek-zhao/manifests.git -b main   -m manifests/default.xml -g tools --mirror   # ① 确认 manifest（-g 组过滤）
repo init --mirror                             # ② 切换为镜像模式
repo sync -c -j8                                    # ③ 同步 → ./<owner>/<repo>.git 裸仓
```

## 4. 本地镜像离线同步（F-96：manifest 直指真仓）

一键还原（选组一次、零 URL）后，落位根默认是项目根的 `./.repo-mirror/`（`--landing-root` 可改，须在 kit 解包目录之外）。落位布局与 `repo --mirror` 原生一致：裸仓真身在 `./.repo-mirror/<owner>/<repo>.git`。选组信息累积在 `./.repo-mirror/pool-groups.txt`（多次安装并集、只增不减）。**manifest 不再生成本地版本**——直接使用真仓 `zeek-zhao/manifests`（`manifests/default.xml`）；安装器会在落位根生成一键脚本 `checkout.sh`。

`repo init` **必须**带 `--no-clone-bundle`，避免 `repo` 尝试下载 bundle：

```bash
cd "$tmpdir"
bash $PWD/.repo-mirror/checkout.sh ./workspace   # 一键：init 真仓 + -g 组参数 + --reference 本地对象优先 + sync
# 等价手工：
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/default.xml \
  -g "$(tr '\n' ',' < $PWD/.repo-mirror/pool-groups.txt | sed 's/,$//')" \
  --reference=$PWD/.repo-mirror --no-clone-bundle     # --reference 直接指向镜像根
repo sync -c -j$(nproc)

# 单仓也可直接本地克隆（裸仓真身在 .repo-mirror/<owner>/<repo>.git）
git clone file://$PWD/.repo-mirror/<owner>/<repo>.git
```

> manifest 恒为真仓 `default.xml`（单一口径，无本地变体）；`--reference` 让对象先查本地镜像、镜像缺失的仓自动回退网络拉取。

## 5. 常用命令

## 5a. 测试环境镜像（B16/MS-2：零依赖起容器跑还原链）

`ghcr.io/zeek-zhao/manifests:testenv` = ubuntu 24.04 基座 + 消费链系统依赖（git / python3 / openssl / uuidgen / curl / jq），kit 由使用时 `kit_pull` 拉取（不内置，保证随 `ci` tag 最新）。测试环境无需手工装任何依赖：

```bash
docker pull ghcr.io/zeek-zhao/manifests:testenv
docker run -it --rm -v "$PWD:/work" ghcr.io/zeek-zhao/manifests:testenv
# 容器内（/opt/testenv/welcome.txt 有同款引导）：
#   docker login ghcr.io -u <user>                       # GH_PAT（read:packages）
#   python3 kit_pull.py ghcr.io/zeek-zhao/manifests:kit ./kit
#   bash ./kit/pool-installer.sh
```

- 加密仓还原需把 JWE 私钥挂进容器（`-v /path/to/jwe.key:/work/jwe.key`），密钥不进镜像（见 GUIDE-20261129-002 生产手册）。
- 镜像随 `testenv.yml` 触发更新（Dockerfile/welcome/workflow 变更或手动 dispatch），双 tag：`testenv`（稳定）+ `testenv-<日期>`（可回溯）。

## 5b. 还原进度与磁盘保护（B17）

- **实时进度**：安装器编排段 stderr 双写（终端+`.orch.err`），逐仓输出
  `RESTORE_START <仓名>` / `RESTORE_PROGRESS n/N` / `RESTORE_OK|HEAD_OK`，
  大 blob 下载按 64MiB 步进打印 `DL <仓> n%（已传/总量）`；长跑不再黑屏。
- **结果落盘**：`pool_orchestrator.py run --result-json <路径>` 额外落盘
  （stdout 的 JSON 不变）；安装器自动存 `.orch-result.json`（落位根+kit 目录各一份）。
- **磁盘水位**：落位盘可用 <2GB 直接拒启（`--min-free-mb` 可调，0=关闭）；
  每仓落位前 <512MB、还原解压前 <1GB 拦截该仓。磁盘类失败**独立退出码 rc=9**，
  安装器给出 `df -h` 现值与「换大盘/续跑」指引（已落位仓重跑自动续做，不回滚）。

## 6. FAQ

```bash
repo sync -j$(nproc)                    # 并行同步
repo sync -c -j30                       # 仅当前 manifest 分支，减少下载
repo list -f                            # 查看项目与路径
repo diffmanifests old.xml new.xml      # 比较两份清单
repo forall -c 'git status'             # 对所有仓执行命令
```

- **认证错误**：HTTPS 模式确认 `~/.netrc` token 有效、权限 600；清理旧凭证 `git credential-cache exit && rm -f ~/.git-credentials` 后重试。
- **只想下自己的代码**：用 `manifests/generated/by-owner/zeek-zhao.xml`，不必拉全量。
- **某仓拉取失败**：先 `repo sync -c --force-sync <project>`；仍失败查该仓 platform/权限。
- **离线/受限网络**：标准流程走不通时改用镜像池加密分发——由 `pool_restore.py` 还原、`pool_mirror.py` 落位（见 [一键还原使用指南](GUIDE-restore-oneclick.md)），落位后仍回到 `repo` 工作流。
- **大仓与超大仓**：构建侧按体积分桶，超过阈值摘出最大仓独立成分发包，不使用浅克隆。

## 参考

- [一键还原使用指南](GUIDE-restore-oneclick.md)
- [Excel 到清单的更新流程](GUIDE-excel-to-manifest.md)
- [配置参考](GUIDE-config-reference.md)
- [整体设计](../../20-design/DSN-overview.md)

---

## 变更记录

| 版本 | 日期 | 变更说明 | 编制 |
|---|---|---|---|
| v1.0 | 2026-12-08 | 初始基线化：补 ISO 文档头与变更记录；口径对齐现行配置与活跃分支约定（B23 清理批次） | AI Agent (zeek.zhao) |


## 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.1 | 2026-12-10 | PLN-20261210-001：新增 §3a repo --mirror 原生三步；§4 落位布局改顶层 <owner>/<repo>.git（--reference 指镜像根） |
| v1.0 | 2026-12-08 | 首版 |
