# manifests 使用一本通（GUIDE-main）

| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-main |
| 版本 | v1.0 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 生效中 |

本文是活跃期唯一使用手册，覆盖 v2 精简架构下的全部使用流程；历史手册（repo 下载同步/一键还原/Excel 更新/配置参考等 6 本）已冻结归档于 `docs/90-archive/00-guide/`，仅供追溯。逐项配置字典见 `config/config.yaml` 注释与 `tools/common/pool_config.py`；架构细节见 `docs/20-design/DSN-overview.md`。

## 1. 工程是什么

`manifests` 以 `config/data/manifests.xlsx` 为单一事实来源，生成 repo XML 清单，并提供两条消费路径：

1. **标准 repo 路径**（联网）：`repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/generated/by-owner/<owner>.xml && repo sync -j30`。
2. **镜像池路径**（离线/受限网络）：仓库组打包为 ghcr 加密容器镜像池，curl 一个脚本即可交互选组、批量还原为本地裸仓池并一键检出。

## 2. v2 精简架构速览（F-98 后）

- 工具代码收敛为单体：`tools/engine/support.py`（sync/accept_restore/ci_matrix/stats/autofill 等支撑逻辑）；消费链入口为 `tools/consume/pool-installer.sh`（薄壳启动器，交互与编排）；构建链 `tools/build/pool_build.py` + `pool_scan.py` + `pool_cleanup.py`；生成链 `tools/generate/*`；共享库 `tools/common/*`（config/manifest/registry/lfs/installer/kit）。
- 全部可调参数集中于 `config/config.yaml`，脚本统一经 `tools/common/pool_config.py` 读取；BDD 场景（features/ + tests/bdd_steps_pool.py）是行为验收锚。

## 3. 镜像池一键还原（主路径，F-95/96/97 语义）

### 3.1 下载与运行

```bash
mkdir -p ~/pool && cd ~/pool
curl -sL https://raw.githubusercontent.com/zeek-zhao/manifests/main/tools/consume/pool-installer.sh -o pool-installer.sh
bash pool-installer.sh                       # 交互模式：编号菜单选组
bash pool-installer.sh --group tools,vue --yes   # 非交互
bash pool-installer.sh --list-only           # 仅列组
bash pool-installer.sh --dry-run [--plan-only]   # 零下载出计划
```

前置：Linux/WSL 原生目录（Windows 挂载盘会 PermissionError）、`curl`/`python3`/`git`，建议 `openssl`；还原 private 仓需 JWE 私钥（`--key <file>`，离线分发，不在 kit 内）。管道/CI 无输入（stdin EOF）时打印用法并退出 0。

### 3.2 选组：交互菜单与 -g/--group 累积只增不减（F-95）

- 交互菜单按桶口径列出活跃组（快照 image − retired），支持多选编号、`all`、越界重问。
- `-g/--group` 与菜单选择写入 `pool-groups.txt`，**多次安装取累积并集、只增不减**（合法组保留；无效条目跳过并告警，不再流入 `repo -g`）。想缩小范围须手工编辑 `pool-groups.txt` 后重跑。

### 3.3 两阶段还原

1. **阶段一（配置）**：`bash pool-installer.sh --configure-only --group tools` —— 选组 + 落位参数写入 `<landing-root>/pool-restore.env`（零下载退出）。
2. **阶段二（落位）**：`bash pool-tools/restore-run.sh .repo-mirror/pool-restore.env` —— 按 POOL_GROUPS 批量：ghcr 拉组镜像 →（private 层 JWE 解密）→ 解包为本地裸仓 `projects/<origin>.git`，本地 mirror 可直接 `file://` 同步。

交互模式 = 两阶段一次跑完。`--fresh` 强制全量重还原；断连退避重试；`--registry-base/--mirror` 可指定 registry 代理前缀；`--date` 指定池镜像日期 tag。

### 3.4 检出：真仓清单直连 + 本地镜像优先（F-96/97）

还原完成后生成 `<landing-root>/checkout.sh`：

- `repo init -u <清单源> -b <branch> -m manifests/default.xml -g <组列表> --reference=<mirror-root>/ --no-clone-bundle && repo sync -j4`；
- **清单源（F-97）**：优先本地镜像 `<landing-root>/manifests.git`（安装时 `git clone --mirror` GitHub 真仓得到，离线可用）；缺失时回退 `https://github.com/zeek-zhao/manifests.git` 真仓直连；
- **对象本地优先（F-96）**：fetch URL 保持 https 真仓（保证可更新），`--reference`（git alternates）让对象先查本地裸仓池，缺仓自动回退 https 下载；
- 组策略：`-g` 只同步 pool-groups.txt 中的累积组；重复执行 `checkout.sh` 幂等（已检出仓不重写）。

更新已有工作区：`bash <landing-root>/checkout.sh <目标目录>` 或手动 `repo sync`（加 `--reference` 加速）。

### 3.5 凭证口径

| 环节 | JWE 私钥 | GH_PAT | GH_TOKEN |
|---|---|---|---|
| 拉取/还原镜像（零克隆） | 仅 private 加密层 | 不需要（匿名可拉） | 不需要 |
| 落位/本地 file:// 同步 | 不需要 | 不需要 | 不需要 |
| mirror 后更新/回推私有仓 | 不需要 | 需要 | 按需 |
| 构建推送 / packages 清理 | 不需要 | 需要（delete:packages） | 不需要 |
| REST 回填/统计 | 不需要 | 不需要 | 需要 |

## 4. kit 消费套件

ghcr `manifests:kit`（+ `:kit-YYYYMMDD` 日期 tag）打包消费工具（清单见 `config.yaml kit.files`，随包 checksums 与 README.txt）：

```bash
python3 kit_pull.py ghcr.io/zeek-zhao/manifests:kit ./pool-kit   # registry API 解包
```

离线分步：先 curl 安装器 → 安装器自动从 `:kit` 解包 pool-tools（pool_restore/pool_mirror/kit_pull 等）→ 按上面 §3 流程走。kit 内自带 `GUIDE-curl-restore.md` 与镜像清单 README.txt。

## 5. 维护者流程（生成/校验/构建）

```bash
python3 tools/generate/generate_manifests.py --excel [--check]   # Excel → manifests XML
python3 tools/generate/validate_manifests_xlsx.py                # Excel 结构规则校验
python3 tools/generate/catalog_to_markdown.py                    # 重生成 docs/90-archive/catalog.md
GH_TOKEN=<PAT> python3 tools/sync/sync_self_repos.py --dry-run   # GitHub 事实同步
GH_TOKEN=<PAT> python3 tools/sync/stats_report.py                # 统计 sheet 与图表
python3 tools/build/pool_build.py --group <g>                    # fetch→build→encrypt→push→meta
```

日常改动入口：CI 人工触发 `excel-validate`（excel/update-<时间戳> 分支，单提交）→ 合并 → `excel-sync` 自动刷新与重建（差异才提交）。周更分发走 `bundle-build` 手动 dispatch；`release-pool` 周六定时全量构建、`restore-pool` 抽验、`mirror-use` 工具行为验证。

## 6. 文档与门禁

- 活跃文档仅两份：本手册 + `docs/20-design/DSN-overview.md`；命名与文档头规范见 `AGENTS.md` §6。
- `docs/90-archive/` 冻结历史文档（含旧 GUIDE，带三处版本一致性门禁）；任务书在 `docs/10-task/`，操作日志在 `docs/40-log/`。
- 行为验收：`cd tests && python3 -m unittest test_bdd_features`（259 场景）；静态门禁见 `.github/workflows/checks.yml`。

## 6. mirror 本地增量同步与前缀开关（F-99）

落位根不是一次性产物：`tools/consume/mirror-sync.sh` 提供日常增量同步与镜像层校验（kit 内随包分发）：

```bash
bash mirror-sync.sh ~/mirror                 # git 裸镜像 fetch --prune（只增不减）+ 镜像层可达校验，both
bash mirror-sync.sh ~/mirror repos-only    # 只同步裸镜像（含 manifests.git），失败仓收集继续，报告 pool-sync-report.txt，有 FAIL exit 1
bash mirror-sync.sh ~/mirror --images-only   # 只校验登记的 image:tag（skopeo 优先，docker 兜底），digest 记录入报告
bash mirror-sync.sh ~/mirror --groups ai,esp # 仅校验指定组
bash mirror-sync.sh ~/mirror --stats <pool-stats.json>  # 显式指定登记表（缺省在 mirror 根 / pool-tools/ 下找）
```

受限网络两个开关（写在 `pool-restore.env`，环境变量同名优先；默认值与直连行为逐字节一致）：

```bash
GIT_URL_PREFIX=   # 留空=直连 github（默认）；CF 反代填完整前缀，拼在原 URL 前：
                  #   https://cloudflare-github-proxy.<账户>.workers.dev/https://github.com
                  # 生效方式：repo-env.sh 用 insteadOf 把 https://github.com/ 整体重写为 <prefix>https://github.com/（owner/repo 不变）
GHCR_BASE=ghcr.io # registry 主机头，默认 ghcr.io；南大镜像填 ghcr.nju.edu.cn（只替换主机头，owner/repo 不变）；
                  # restore-run.sh 经 --mirror 透传给镜像拉取
GH_PAT=           # 私有仓（如 manifests.git）非交互 fetch 认证：github 源仓 fetch 时以
                  # http.extraHeader 临时注入（Basic x-access-token:<PAT>），token 不写裸仓
                  # config、不落盘；仅 github 源参与注入，gitee 等镜像源不受影响
```

### 6.1 更新代码的正确姿势（repo sync 语义，F-99b/F-99d）

- **更新** = 先 `mirror-sync.sh` 刷新本地裸镜像 → 再重跑 `checkout.sh`：repo sync 把工作区挪到 manifest 新钉的 revision。落位仓保持 detached HEAD 是 manifest 钉版本的设计使然，不是异常（即使 manifest revision 写的是分支名，repo sync 也会 detach）。
- **一键转分支** = repo sync 之后跑 `bash checkout-branch.sh <检出根>`：逐仓 `git checkout -B <远端默认分支> --track origin/<同名>`（默认分支经 origin/HEAD 符号引用解析，取不到回退 main/master），之后 `git pull` 直接可用；逐仓报告 OK/FAIL，失败仓不影响其余。
- **开发** = `checkout-branch.sh` 转到默认分支后正常 `git pull`；或 `repo start <branch> [--all]` 建工作分支。
- **排障**：mirror-sync FAIL 行带真实 fetch stderr 摘要，按报错处理——认证/超时类（私有仓缺认证）在 `pool-restore.env` 设 `GH_PAT`，直连超时设 `GIT_URL_PREFIX=CF 反代前缀` 后重跑；镜像源同理换 `GHCR_BASE`。
- origin 缺失的落位仓（bundle/本地种子形态）由 `manifests/default.xml`（含 include 递归）的 project name→url 映射兜底注入 origin；XML 也没有的仓报 SKIP 并附原因。
- 落位裸仓自带 origin（F-99c）：落位时把本次同步实际使用的真源 URL 写成 origin（gitee 双源仓 origin 为 gitee URL），mirror-sync 直接用；存量无 origin 仓再跑落位会被补写。
- `pool-stats.json` 随落位复制进 mirror 根（F-99d），`--images-only` 镜像层校验开箱可用；登记表不在候选位置时用 `--stats <路径>` 显式指定。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-12 | 首版：F-98 P4 按 v2 精简架构重写，合并归档 6 本旧 GUIDE 的活跃内容 |
| v1.1 | 2026-12-12 | F-99：新增 §6 mirror 增量同步与 GIT_URL_PREFIX/GHCR_BASE 前缀开关 |
| v1.2 | 2026-12-12 | F-99b：§6.1 更新代码正确姿势（repo sync/detached HEAD 语义）+ 直连超时排障提示 |
| v1.3 | 2026-12-13 | F-99c：§6.1 落位裸仓自带 origin（真源 URL，gitee 双源仓取 gitee）+ 存量补写说明 |
| v1.4 | 2026-12-13 | F-99d：§6 GH_PAT 私有仓认证注入 + --stats；§6.1 一键转分支姿势（checkout-branch.sh）、FAIL 带真实 stderr |
