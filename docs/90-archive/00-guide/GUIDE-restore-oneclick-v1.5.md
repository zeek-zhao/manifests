# 一键还原使用指南

| 文档属性 | 内容 |
|---|---|
| 编号 | %s |
| 版本 | v1.5 |
| 日期 | 2026-12-11 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | {{USER_NAME}} |
| 状态 | 生效中 |

面向使用一键脚本把代码还原到本机的读者。全程只需一个脚本、一次交互选择，不需要了解构建细节。

> 只想用标准 `repo` 工具联网拉取的读者，请看 [repo 下载与同步](GUIDE-repo-download-sync.md)。
> 需要维护数据源的读者，请看 [Excel 到清单的更新流程](GUIDE-excel-to-manifest.md)。

## 1. 一句话流程

运行脚本 → 自动探测分发源 → 自动校验工具包 → **选组（唯一需要人工的一步）** → 看计划并一次确认 → （仅当所选范围含受限内容时）提供私钥 → 得到本机代码副本与可直接使用的本地清单仓。

脚本本身不预先携带任何业务代码；它先获取一套小巧的执行工具，再按你的选择把所需内容取回本机。全程不需要输入任何 URL、不需要手选清单文件。

## 1.1 分发内容的新鲜度（维护节奏）

镜像桶的更新是**每周定时**的：`bundle-build` 工作流每周一自动重建并发布全部桶（周一 11:00 北京时间）。桶内的仓库数量与基础镜像没有变化时，不需要、也不会有其他触发——你任何时候还原拿到的都是最近一次周更的内容。

只有两类变化需要人工触发一次 `bundle-build`（workflow_dispatch）：

1. Excel 增删仓库、调整分桶（桶数量变了）；
2. 基础镜像或加密配置变化（基础镜像变了）。

在这两类变化落地后手动跑一次，随后的周更会自动接管。

## 2. 准备工作

- 一台能运行 `bash` 的机器，装有 `curl`、`python3`；落位为本地仓库副本时还需要 `git`。
- 还原**受限分组**才需要一个 JWE 私钥文件（`jwe.key` 或 `key.txt`）；公开分组不需要任何密钥。
- 还原与更新默认**不需要**任何代码托管平台的访问令牌；只有把本地改动回推到远端时才需要。

> 私钥与访问令牌是两类不同凭证，不可混用。私钥用于解开分发内容的加密层；访问令牌只在回推代码时使用。本脚本不会索取访问令牌。

## 3. 运行入口

先下载脚本再执行（不要直接运行仓库外的旧副本）：

```bash
curl -fsSL -o pool-installer.sh \
  https://raw.githubusercontent.com/zeek-zhao/manifests/main/tools/consume/pool-installer.sh
bash pool-installer.sh
```

首次运行时，脚本会自动补齐执行所需的最小工具集（引导阶段），随后展开完整工具；这一步只需联网一次，之后可离线复用。

## 4. 五步交互说明

1. **[1/5] 环境自检**：检查 `curl`/`python3`（必需）与 `git`（仅落位需要，缺失只警告）。
2. **[2/5] 分发源**：自动探测直连，可用即直连；失败才列出代理编号让你选（回车仍尝试直连）。**无需输入任何 URL**。
3. **[3/5] 工具包**：比对远程工具包摘要，过期则自动重取并打印「已更新到 <前12位>」。
4. **[4/5] 选组**（唯一需要人工的一步）：菜单按行号列出全部活跃桶（编号、组名、仓库数、构建期 ghcr 实测体积（v2-B：来自 pool-stats.json，未重建过桶显示「未知」）、是否含私有仓）。输入 `1 5 9` / `1,5,9` / `all`（仅公开组）；重复编号自动去重，非法编号提示重问，**回车退出**。没有 `owner` 特项——`zeek` 就是普通组（我名下全部仓），可与其他组任意组合。
5. **[5/5] 计划 → 一次确认 → 执行**：先打印计划（组/仓/分发包列表/总体积/是否需私钥/落位目录）；需要私钥时只问一次（回车=回退 pool-restore.env 的 KEY_PATH，仍无则 rc=6 中止——加密仓无私钥不允许半还原）；确认后自动生成清单仓 → 逐仓落位 → 逐仓核对磁盘。

结束后会打印两条可直接复制的命令：① 初次检出（`repo init -u file://...` + `repo sync`）、② 更新（`repo sync`），以及被跳过的仓。

## 5. 三个填写示例

### 示例 A：单组（全公开，无需私钥）

```bash
bash pool-installer.sh --configure-only --group tools --yes  # 阶段一：只生成配置（零下载）
bash pool-installer.sh --group tools --yes                   # 单组直接还原（推荐先跑小桶验证）
bash pool-installer.sh --group tools,vue --yes               # 多组（分片并集已按 origin 去重，B17 多组去重语义）
bash pool-installer.sh --dry-run --group tools               # 先看计划：组数/仓库数/所需分发包与体积/是否需私钥/落位目录
```

**先配置、后执行（TSK-20261210-010，v2 完善为两步直跑）**：`--configure-only` 只生成 `pool-restore.env`、零下载退出；所选桶含加密仓时会在配置期（交互终端）先问 JWE 私钥目录并校验密钥对，非交互则给出 `--key-dir` 预置指引；生成后**无需手工编辑**即可直接 `restore-run.sh <env>` 批量执行（仍可编辑 `POOL_GROUPS` 做子集裁剪）。`POOL_GHCR_BASE` 留空=执行期自动探测直连/代理；显式指定的镜像站若不代理 ghcr 包 API，installer 会在探测阶段以 rc=5 明确报错（v2-D，防 1ms 类站点误导）。

**选组口径（B18/P0-1）**：选组 = 选**可还原桶**（Excel `image` 列维度，活跃桶 = 快照 image 桶 −
`retired_images` − 桶维 0 仓）。菜单、编号映射、非交互校验、并集清单同源；退役桶
（不在菜单中的历史桶）手输将被领域错误拦截（rc=2，提示可选桶），不会走到缺桶阻断。

**进度与失败（B17）**：落位过程实时打印 RESTORE_START / MIRROR_OK / MIRROR_SKIP（含原因）/ DISK_PRECHECK；
`--no-progress` 关闭单层进度行；编排结果落 `<landing>/.orch-result.json`，失败时自动透出 `.orch.err` 失败摘要（含 MIRROR_* 明细与续跑提示，R09 桶级事务口径：桶内全部成功才写清单）。

**磁盘不足（B18/P0-2 → B20/R08 新口径）**：**不做总体积估算**；只有硬闸——下载前 `--min-free-mb`
最低可用空间预检（默认 2048MB，不足 rc=9 阻断并提示「换 --landing-root 到大盘或清理空间」），
落位中途每仓 512MB 水位不足即中止该仓，写满报 DiskError（rc=9）。已落位仓按 HEAD 对账跳过、
重跑自动续做；单仓超 `repo_max_gb`（默认 8GB）在构建侧即报错（rc=10），需在 Excel `image` 列
人工填 `big-<仓名>` 例外桶。

### 示例 B：多组（分发包去重、私钥只问一次）

```bash
bash pool-installer.sh --group tools,vue --yes
```

选中多个组时，脚本会合并所需分发包并去重；若其中包含受限仓库，私钥只在开始前询问一次。

### 示例 C：含受限分组（提供私钥）

```bash
bash pool-installer.sh --group zeek --key-dir ~/.secrets --yes
```

`--key-dir` 指向存放 `jwe.key` / `key.txt` 的目录或文件（只读引用，不复制、不移动）。也可以先跑 `--dry-run` 确认「是否需要私钥」一栏，再决定是否准备密钥。

## 6. 命令与参数

| 参数 | 作用 |
|---|---|
| `-h`, `--help` | 显示用法并退出 |
| `--version` | 显示版本号（版本号取自配置） |
| `--list-only` | 只列出可还原的分组，不做任何下载 |
| `--dry-run` | 计划阶段：输出组数、仓库数、所需分发包与体积、是否需私钥、落位目录（零下载） |
| `--plan-only` | 同上，但输出结构化数据 |
| `--group <g[,g...]>` | 选择分组，多个用逗号分隔；非交互模式必填 |
| `--snapshot <file>` | 指定本地数据快照文件 |
| `--key-dir <dir>` | 私钥目录或文件路径 |
| `--landing-root <dir>` | 裸仓落位根目录（默认 `./.repo-mirror`，落在项目根；须在工具包解包目录之外） |
| `--jobs <n>` | 落位并发度（默认 4；每仓独立临时子目录，并发安全） |
| `--registry-base <prefix>` | 镜像代理前缀（registry API 前缀） |
| `--mirror <prefix>` | `--registry-base` 的兼容别名（代理前缀，非落位目录；落位目录用 `--landing-root`） |
| `--date <YYYYMMDD>` | 指定分发版本日期（v2 起池内构建 tag 升级为分钟级 `<桶>-<YYYYMMDD-HHMM>`；`--date <YYYYMMDD>` 仍按旧日期口径匹配当天最新分钟 tag） |
| `--kit-ref <ref>` | 指定工具集引用 |
| `--yes` | 非交互模式（需配合 `--group`） |
| `--force` | 强制重新获取工具集 |

stdin 无交互输入（如管道、未指定分组的自动化环境）时，脚本打印用法并以 0 退出，不会出现误导性的密钥提示。

## 7. 产物说明

- 落位目录：默认 `./.repo-mirror/`（`--landing-root` 可改）。裸仓真身在 `.repo-mirror/<owner>/<repo>.git`（origin 唯一键，单份拷贝；与 `repo --mirror` 原生布局一致，消费 `--reference` 直接指向落位根）。
- 本地清单仓：`./.repo-mirror/manifest/`，含 `default.xml`（只 include 选中的组）、`include/group-<组>.xml`、`remotes/remotes-local.xml`（四个原名 remote，fetch 绝对路径由生成时注入）。清单仓生成后**立即 commit**（带固定身份 `pool`，可用 `git -C .../manifest log` 与 `git ls-remote file://.../manifest HEAD` 核对版本），因此 `repo init` 可用。再次选组时对 `default.xml` 做并集追加，已有分片不动、幂等不重复 commit。① 命令里的 `-b <分支>` 为清单仓真实分支（回读，非写死 master/main）。

## 7.1 repo 前置准备（首次 repo init 需下载 repo 源码）

`repo init` 第一步会拉取 git-repo 源码；国内直连 `gerrit.googlesource.com` 常报 502 或 `fatal: double check your --repo-rev setting`，易被误认为清单问题。安装器 `[1/5] 环境自检` 会提前检查 `repo` 并给出可直接复制的两行命令：

```bash
curl -sL https://storage.googleapis.com/git-repo-downloads/repo -o ~/bin/repo && chmod +x ~/bin/repo
export PATH=$HOME/bin:$PATH REPO_URL=https://mirrors.tuna.tsinghua.edu.cn/git/git-repo
```

（`REPO_URL` 用清华源，gitee 源需鉴权不可用；repo 源码源不通时不影响本地落位，只影响 ② 检出。）
- 落位标记：`./.repo-mirror/.landing-root`（记录绝对路径与创建时间），防止误指两个位置造成半套 mirror。
- 成功输出：结束语给出两条可复制命令（初次检出 / 更新）与被跳过仓汇总。

## 7.2 全离线 Docker 套件（kit + git 两镜像）

离线机器零外网使用的完整套装（PLN-20261210-001）：

| 镜像 | 内容 | 更新频率 |
|---|---|---|
| `ghcr.io/zeek-zhao/manifests:kit` | repo 启动器 + 消费工具链（pool_restore/pool-installer 等） | 低频（代码演进） |
| `ghcr.io/zeek-zhao/manifests:git` | manifests.git 清单仓快照（`/opt/manifests-git/manifests.git`） | 高频（清单变更即重建，按需重拉） |
| ghcr 组池 | 组镜像数据（restore 按组解包落位） | 按组 |

```bash
# ① 取物（有网侧 docker save / 离线侧 docker load，或 kit_pull）
# ② 激活（挂载清单仓 + source 激活脚本）
docker run -v /srv/manifests-git:/opt/manifests-git ghcr.io/zeek-zhao/manifests:git   # 落清单仓
export MANIFESTS_GIT_DIR=/srv/manifests-git/manifests.git
source ./pool-kit/pool-env.sh                       # REPO_URL=file://$MANIFESTS_GIT_DIR、REPO_REV=main
# ③ 两阶段还原（零网络）：先 --configure-only 生成配置，编辑后批量执行（TSK-20261210-009/010）
bash pool-kit/pool-installer.sh --configure-only --group tools --landing-root /srv/mirror-tools  # 阶段一：只写配置
#   编辑 /srv/mirror-tools/pool-restore.env 的 POOL_GROUPS 为目标桶清单
bash pool-kit/restore-run.sh /srv/mirror-tools/pool-restore.env                  # 阶段二：按配置批量落位
# ④ repo 消费（清单=本地 manifests.git，对象=本地镜像根，全程零网络）
repo init -u file://$MANIFESTS_GIT_DIR -m manifests/default.xml -g tools \
  --reference=/srv/mirror-tools --no-clone-bundle && repo sync -c -j8
```

清单更新 = 重拉 `manifests-git` 镜像；kit 不动。

## 8. 常见问题

- **提示某仓库受限**：向管理员索取私钥后，用 `--key-dir` 重跑即可；只还原公开内容可直接回车跳过。
- **脚本没有等我输入就退出了/密钥没提示就跳过**：说明 stdin 不是交互终端（IDE 内运行、重定向、管道）。请在真实终端直接运行；脚本遇此情况会显式报错并给出非交互命令指引（rc=2），不会静默跳过加密仓。
- **只想看看会下载什么**：用 `--dry-run` 或 `--list-only`，全程不下载。
- **想先规划再执行**：`--configure-only` 生成 `pool-restore.env`（零下载），编辑后用 `restore-run.sh` 执行。
- **落位后在 Windows 挂载盘初始化失败**：在 WSL 原生目录（如 `~`）中从本地清单初始化；这是 `repo` 工具对挂载点的已知限制，与本脚本无关。
- **二次运行**：已落位且内容无变化的仓库会跳过，不重复下载；跳过时会打印原因。
- **把本地改动送回远端**：进入对应仓库后重设远端地址并推送，按代码托管平台的常规凭据方式配置即可。

## 参考

- [repo 下载与同步](GUIDE-repo-download-sync.md)
- [Excel 到清单的更新流程](GUIDE-excel-to-manifest.md)
- [配置参考](GUIDE-config-reference.md)
- [整体设计](../../20-design/DSN-overview.md)

---

## 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.5 | 2026-12-11 | v2 整改（分钟级 tag/体积采集/两步工作流/镜像源探测）：① [4/5] 菜单体积分级为构建期 ghcr 实测（pool-stats.json，未重建桶显示「未知」）；② `--configure-only` 含加密桶时配置期询问私钥、生成后可直接 restore-run 两步直跑；③ `POOL_GHCR_BASE` 留空=自动探测、显式镜像站探测不可用即 rc=5；④ `--date` 兼容分钟级 tag 口径说明 |
| v1.4 | 2026-12-10 | TSK-20261210-010：① 清理退役桶示例（esp/robot/smoke→tools/tools,vue，退役名单改通用口径）；② 新增 `--configure-only` 先配置后执行（示例 A、§7.2 ③）；③ stdin 非终端交互询问显式报错指引（FAQ 补充） |
| v1.3 | 2026-12-10 | TSK-20261210-009：§7.2 ③ 改两阶段还原（pool-installer 交互 + restore-run.sh 批量）；合并变更记录 |
| v1.2 | 2026-12-10 | PLN-20261210-001：§7 产物布局改顶层 <owner>/<repo>.git；新增 §7.2 全离线 Docker 套件（kit + manifests-git） |
