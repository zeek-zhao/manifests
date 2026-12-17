# manifests 使用一本通（GUIDE-main）

| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-main |
| 版本 | v1.18 → v1.19 |
| 日期 | 2026-12-14 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 生效中 |

本文是活跃期唯一使用手册，覆盖 v2 精简架构下的全部使用流程；历史手册（repo 下载同步/一键还原/Excel 更新/配置参考等 6 本）已冻结归档于 `docs/90-archive/00-guide/`，仅供追溯。逐项配置字典见 `config/config.yaml` 注释与 `tools/common/pool_config.py`；架构细节见 `docs/20-design/DSN-overview.md`。

## 1. 工程是什么

`manifests` 以 `config/data/manifests.xlsx` 为单一事实来源，生成 repo XML 清单，并提供两条消费路径：

- **repos 表七列口径（F-103）**：`name | path | branch | platform | groups | linkfiles | description`。`groups` 双轨制：自有仓（OWNER 前缀）= `public/private`（由 CI 周期任务按 GitHub API 维护），外部仓 = topic 值；`path = <groups>/<仓名去 .git>`；image/topic/groups_manual/仓库属性/标签分类/purpose/note 列已退役（topic 并入 groups、三知识列合并进 description）；动态统计 sheet 的分布公式与图表挂 `groups` 列。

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

## 7. Docker v3 链路（F-100，分支 refactor/docker-v3）

与旧桶链（§3/§4/§5）**过渡期并存**：旧链仍走 ghcr 桶镜像 + installer；v3 把「裸仓镜像 + 工具」整体封进 Docker 镜像，消费侧只需 docker。原理与命令详解见 `docs/60-reference/REF-20261214-002-*-docker-v3*.md`。

```bash
# 私钥（一次；公钥需配成 GitHub Secrets 的 POOL_MIRROR_AGE_PUB）
age-keygen -o .secrets/pool-mirror.key && chmod 600 .secrets/pool-mirror.key
age-keygen -y .secrets/pool-mirror.key > .secrets/pool-mirror.pub

# 维护侧：base 镜像（哈希一致自动 SKIP）→ 按组打包加密镜像
bash tools/ci/build-base.sh                     # → manifests:base-<YYYYMMDDHHmm> + 浮标 base
bash tools/docker/pool-pack.sh public-test --push   # → manifests:public-test-<分钟>；digest 记 pool-digests.txt；同类型保留最新 3 tag
bash tools/docker/pool-pack.sh private-test --push  # 加密组（私有仓，整包 age）
bash tools/docker/pool-tag-cleanup.sh public-test           # 清理旧版本 tag（默认 dry-run；保留浮标+最新1个时间戳）
bash tools/docker/pool-tag-cleanup.sh public-test --apply   # 真删

# 消费侧：解包落位 → 生成检出器 → 离线检出（可 save/load 全离线）
bash tools/consume/pool-unpack.sh public-test /path/mirror -k .secrets/pool-mirror.key   # 有新版 tty 询问 [Y/n]，--yes 自动更新
bash tools/docker/gen-checkout.sh -m /path/mirror/manifests -g public-test --reference /path/mirror/repos -o work
# 或直接用包内自带检出器（F-105，manifest 唯一源=包内 manifests 仓）: GROUP=public-test bash /path/mirror/tools/checkout.sh
bash work/checkout.sh                              # repo init+sync（--reference 吃本地对象）→ 自动切分支 → 幂等
```

- 产物核对：`pool-digests.txt`（仓根，`<类型>\t<tag>\tdigest\t日期`）；落位统计/检出统计逐行可见（[本地对象]/[网络回退]）。
- 密钥只放 `.secrets/`（已 gitignore）；镜像整包 age 加密，私钥错误在 unpack 阶段明确报 `UNPACK_FAIL`。

### 7.1 demo 一键（v3.6 最终形态：一键命令 + 版本自检 + 6 步输出 + 断点重跑）

> ⚠ **测试镜像（`:test`）内嵌的 age 私钥仅限 public-test / private-test 测试链路**（v3.6 起由 GitHub Secret `POOL_MIRROR_AGE_KEY` 构建期注入，不再随机生成）；真实组密钥走 GitHub Secrets（`POOL_MIRROR_AGE_PUB` 公钥）与线下私钥分发，**绝不内嵌镜像**。

**一键命令**（复制即用；宿主机只需 docker，无需自备密钥，产物落当前目录）：

```bash
docker run --rm -v "$PWD":/pd -v /var/run/docker.sock:/var/run/docker.sock \
  -e UID_GID="$(id -u):$(id -g)" ghcr.io/zeek-zhao/manifests:test demo
```

**6 步输出**：入口严格按编号执行并逐段打印详情与耗时，失败即停——

| 步骤 | 内容 |
|---|---|
| [0/6] 版本自检 | 本地 `/opt/build-stamp` 对比 ghcr 最新 `test-<stamp>`：本地旧则拒绝并提示 `docker pull …:test 后重跑`；ghcr 查询失败降级为警告继续；`-e DEMO_SKIP_VERSION_CHECK=1` 可跳过 |
| [1/6] 拉镜像 | 浮标优先 + 时间戳回退（见下），本地已有同 tag 跳过 pull |
| [2/6] 取包 | `docker create`+`docker cp` 取出加密整包，打印体积与 sha256 |
| [3/6] 解密 | `age -d -i /opt/keys/pool-mirror.key`，打印裸仓清单；时间戳包解密失败自动回退浮标重试一次 |
| [4/6] 落位 | 解包到 `/pd/mirror` 单一顶层（repos/ 裸仓增量 fetch + manifests/ ff 更新 + tools/README 刷新；跨组只增不减，已存在内容永不覆盖） |
| [5/6] 检出 | repo init（manifest 唯一源=包内 manifests 仓本体，`-g public-test/private-test` 别名组过滤）+ sync + 自动切 main，逐仓标注 [本地对象]/[网络回退] |
| [6/6] 验证 | 逐仓 `git pull --ff-only` 幂等 + symbolic-ref=refs/heads/main 断言，末尾【DEMO PASS】汇总 |

**回滚方法**：若新镜像有问题，把上一个时间戳 tag 回滚为浮标即可（一条命令，推完即生效）：

```bash
docker tag ghcr.io/zeek-zhao/manifests:test-<上一个stamp> ghcr.io/zeek-zhao/manifests:test \
  && docker push ghcr.io/zeek-zhao/manifests:test
```

**断点重跑（DEMO_FROM_STEP）**：某步失败时中止并保留已完成产物，提示 `DEMO_FROM_STEP=<n>`；在命令上追加 `-e DEMO_FROM_STEP=<n>`（如 `DEMO_FROM_STEP=4`）即从该步继续，前序步骤全部跳过。

**私钥同路径覆盖规则**：脚本统一读容器内固定路径 `/opt/keys/pool-mirror.key`——内置 demo 私钥（仅测试）或 `-v` 挂载覆盖，脚本零分支差异。真实组把线下私钥挂到同一路径即可：

```bash
docker run --rm -v "$PWD":/pd -v /var/run/docker.sock:/var/run/docker.sock \
  -v ~/.pool/pool-mirror.key:/opt/keys/pool-mirror.key:ro \
  -e UID_GID="$(id -u):$(id -g)" -e DEMO_GROUP=<真实组> ghcr.io/zeek-zhao/manifests:test demo
```

**产物属主**：容器默认 root 落盘；务必带 `-e UID_GID="$(id -u):$(id -g)"`，入口在落位/检出/验证各步收尾 `chown -R` 回当前用户，`/pd/mirror` 与 `/pd/work` 属主=宿主当前用户（未设置时提示 root 风险并按 0:0 落盘）。

**demo 产物说明**：检出工作区 `work/.repo` 引用本地镜像用**相对路径**（alternates 相对化，v3.6.2）——整目录 `work/` 拷到宿主后，只要相对结构不变（`work/.repo` 与 `mirror` 同父目录），git 可直接用（pull/log 均正常）；验证完成后 demo 产物可手动删除（`rm -rf pool-demo`）。

**加密组一键测试（private-test，F-105）**：带 `-e DEMO_GROUP=private-test` 即切换到加密组（真私有仓整包 age），落位同一 `mirror` 顶层（与 public-test 增量叠加，只增不减），解密走镜像内置测试私钥（无需自备密钥），其余命令形态完全一致：

```bash
docker pull ghcr.io/zeek-zhao/manifests:test
docker run --rm -v "$PWD":/pd -v /var/run/docker.sock:/var/run/docker.sock \
  -e UID_GID="$(id -u):$(id -g)" -e DEMO_GROUP=private-test ghcr.io/zeek-zhao/manifests:test demo
```

断言集与 public-test 完全相同（形态一致口径：6 步输出、本地命中统计、alternates 相对化、git pull 幂等、落位仓 `git fsck --full`+`rev-parse HEAD`+`log -1` 完整性三连、产物属主）；产物验证完可手动删除。

完整 E2E（CI 与本地同一入口，自动构建/复用 test 镜像，无需自备密钥，含 v3.5 静态断言、demo 一键真跑与产物属主断言）：`bash tools/docker/run-tests.sh`。

> tag 选择：**浮标优先**——先探测 `:<组>` 浮标（与最新 test 镜像密钥一致）；浮标不可用才回退最新 `<组>-<YYYYMMDDHHmm>` 时间戳 tag（debug 行打印「选中: 浮标/时间戳 <tag>」）；时间戳包解密失败时自动改拉浮标重试一次（「时间戳包密钥不一致，回退浮标」）。所有 `test-`/`*-test-` 时间戳 stamp **一律 UTC**（本地与 CI 同口径，字符串比较才可靠）。



## 6. mirror 本地增量同步与代理/镜像源配置（F-99/F-99e）

落位根不是一次性产物：`tools/consume/mirror-sync.sh` 提供日常增量同步与镜像层校验（kit 内随包分发）：

```bash
bash mirror-sync.sh ~/mirror                 # git 裸镜像 fetch --prune（只增不减）+ 镜像层可达校验，both
bash mirror-sync.sh ~/mirror repos-only    # 只同步裸镜像（含 manifests.git），失败仓收集继续，报告 pool-sync-report.txt，有 FAIL exit 1
bash mirror-sync.sh ~/mirror --images-only   # 只校验登记的 image:tag（skopeo 优先，docker 兜底），digest 记录入报告
bash mirror-sync.sh ~/mirror --groups ai,esp # 仅校验指定组
bash mirror-sync.sh ~/mirror --stats <pool-stats.json>  # 显式指定登记表（缺省在 mirror 根 / pool-tools/ 下找）
```

受限网络配置（默认值与直连行为一致；GitHub 代理统一走全局 git insteadOf，F-99e 起 git URL 永不改写）：

> F-99g：GHCR 认证自适应——工具不再硬编码 `/token` 端点：manifest 匿名先试，401 时按 `WWW-Authenticate` 的 `realm` 解析 token 端点换取 token 重试；南大等拉透代理无 token 端点（匿名即可）自动走匿名，已自适应无需配置。

```bash
# GitHub 代理（替代已下线的 GIT_URL_PREFIX）：写 5 条全局 insteadOf（gh/api/raw gist/raw codeload 五域）
bash github-proxy-config.sh set <代理主机> <代理key>   # 也可用 GITHUB_PROXY_HOST/GITHUB_PROXY_KEY 环境变量传参
bash github-proxy-config.sh status                    # 查看生效条目（key 掩码显示，明文不回显、不落盘）
bash github-proxy-config.sh unset                     # 撤销本脚本写入的全部条目（不碰用户自己的 insteadOf）
# 原理：git 传输时自动把 https://github.com/ 等重写为 <代理主机>/gh/<key>/https://github.com/，
# 仓库 URL、checkout.sh、镜像配置一律不感知；旧 pool-restore.env 残留 GIT_URL_PREFIX 字段会被忽略不报错。

GHCR_BASE 镜像源（F-99f 菜单制）：安装器启动列编号菜单——1=ghcr.io 直连（默认，回车即选）、
                  2~6=常用国内代理源（ghcr.nju.edu.cn 南大 / ghcr.m.daocloud.io DaoCloud /
                  docker.1ms.run / hub.rat.dev / ghcrproxy.gotonode.dev，POOL_PROXIES 条目自动追加）；
                  选择写回 pool-restore.env 的 GHCR_BASE 持久化，下次运行菜单默认=上次选择；
                  --registry-base/--mirror 显式指定时跳过菜单；脚本不做连通性探测（直连连通但
                  质量差时探测不可靠）；restore-run.sh 经 --mirror 透传给镜像拉取（只替换主机头，
                  owner/repo 不变）。后期切换直接编辑 pool-restore.env 的 GHCR_BASE 亦可。
GH_PAT=           # 私有仓（如 manifests.git）非交互 fetch 认证：github 源仓 fetch 时以
                  # http.extraHeader 临时注入（Basic x-access-token:<PAT>），token 不写裸仓
                  # config、不落盘；仅 github 源参与注入，gitee 等镜像源不受影响
```

### 6.1 更新代码与分支姿势（repo sync 即分支，F-99b/F-99e）

- **更新** = 先 `mirror-sync.sh` 刷新本地裸镜像 → 再重跑 `checkout.sh`：repo sync 把工作区挪到 manifest 新钉的 revision，**sync 成功后 checkout.sh 自动调用 checkout-branch.sh** 把各仓切上远端默认分支，无需手动二次调用（脚本找不到 checkout-branch.sh 时会提示手动执行）。
- **默认分支解析序**（逐仓）：manifest XML（`.repo/manifests/*.xml`，含 include 递归）里该 project 的 `dest-branch` 优先 → `origin/HEAD` 符号引用 → 回退 `main`/`master`。
- **切分支后逐仓报 ahead/behind**（`git rev-list --count <remote>/<分支>..HEAD`）：已上分支的仓同样报告；detached/异常仓显式标注原因（remote 引用缺失/空仓），不出空值；`checkout-branch.sh <检出根>` 也可独立手动重跑。
- **checkout-branch.sh 查找序**（F-99f）：checkout.sh 同目录 → 同目录 `pool-tools/` → kit 工具目录（生成期记录的绝对路径）；都找不到才提示并列出已查路径。手动用法 `bash pool-tools/checkout-branch.sh <检出根>` 始终有效。
- **开发** = sync 自动上分支后直接 `git pull`；或 `repo start <branch> [--all]` 建工作分支。detached HEAD 只是 repo sync 的中间态，正常流程下不会停留在 detached。
- **排障**：mirror-sync FAIL 行带真实 fetch stderr 摘要，按报错处理——认证类（私有仓缺认证）在 `pool-restore.env` 设 `GH_PAT`；网络受限先 `bash github-proxy-config.sh set <主机> <key>`（全局 insteadOf，五域代理）后重跑；镜像源同理换 `GHCR_BASE`。
- **checkout.sh 失败给结构化报错**（F-99h）：repo init/sync 失败与清单结构自检失败均输出「原因分析 + 建议动作」块（含推荐封装脚本命令），退出码 3；启动打印脚本来源路径与安装器镜像版本，便于自查新旧。
- **旧版落位增量迁移**（F-99h）：安装器检测到旧结构种子（manifests.git 无 `manifests/default.xml`）时提示「检测到旧版落位」并 fetch 真仓增量刷新清单结构，**不删除任何既有裸仓/镜像**；刷新失败仅警告保留路径。
- **不自动删除**（F-99h）：列表类临时文件移入 `pool-tools/.trash/` 保留并提示；清单镜像/种子任何情况下不自动删除（刷新失败保留旧种子并给出手动清理提示）。
- **工具包强制更新与离线复用**（F-99j）：安装器新增 `--force`（无条件重拉 `:kit`，绕过 digest 比对——南大等拉透代理探测失败静默复用旧工具包时用它）与 `--offline`（跳过远端 digest 探测、GHCR 访问与清单镜像 fetch，直接复用本地工具包与已落位镜像/裸仓；两者互斥）。远端 digest 探测失败不再静默：会打印「无法比对远端 digest…本次沿用本地 kit…要强制更新请 --force 或改 ghcr.io 直连」。工具包更新落盘后自动 exec 重启进新版安装器（原参数剔除 --force，防死循环）。
- **桶缓存**（F-99m）：落位/镜像同步会在 `<落位根>/.bucket-cache/<桶>/` 按仓 tar 的 sha256 缓存已下载的仓包——同镜像 digest 重跑安装器/mirror-sync 时命中缓存，大层零网络下载（仅重验清单小请求）。该目录**不会被工具自动清理**，磁盘紧张时手动 `rm -rf <落位根>/.bucket-cache` 即可（下次重跑重新生成）。installer 落位完成后的 plan 会显示当前缓存个数与体积。
- **检出对象本地命中**（F-99n）：checkout.sh 在 repo init 后按清单逐仓直写 `.repo/project-objects/<owner>/<name>.git.git/objects/info/alternates → <mirror>/<owner>/<name>.git/objects`（repo 的 --reference 在本落位布局下不落盘该文件，F-99k 真机实证），并预置协商 refs——**重跑 repo sync 每仓网络从 ~29MB 降到 MB 级**：sync 的网络构成 = 引用协商必联（refs 广告/钉 revision 比对，小流量）+ 对象包下载（修复后仅钉 revision 变化的仓需要）。**自查**：`cat .repo/project-objects/*/*.git.git/objects/info/alternates`（有内容且指向落位根=本地对象生效）；检出完成后脚本输出【检出统计】逐仓标注 [本地对象]/[网络回退]。镜像缺仓自动跳过走网络回退。
- **alternates 相对路径化**（F-101）：上述 alternates 行写为**相对路径**（相对 alternates 文件所在目录解析）——工作区 `.repo` 引用本地 mirror 用相对路径，**mirror 与工作区相对位置不变即可用（两者整目录一起搬家也成立）**，不受宿主路径环境变化影响；旧的绝对路径行仍被统计块兼容识别。镜像根单独移动后重跑 `checkout.sh` 重新检出即可恢复本地命中。
- **mirror-sync 定位声明**（F-102）：`mirror-sync.sh` 手动触发是镜像同步的**唯一正式入口**（还原/检出前按需刷新）；安装器只做「7 天未同步提醒」（读 `<mirror根>/pool-sync-report.txt` 的 mtime，超过 7 天打印一行建议 `bash <mirror根>/mirror-sync.sh --repos-only`），**绝不代跑**；报告不存在（首次落位）不提醒。两轮验收命令示例（WSL，路径按实际落位根替换）：

  ```bash
  bash <mirror根>/mirror-sync.sh --repos-only   # 第 1 轮
  bash <mirror根>/mirror-sync.sh --repos-only   # 第 2 轮（幂等：OK/SKIP 计数应与第 1 轮一致，无 FAIL）
  grep -cE '^(OK|SKIP|FAIL)' <mirror根>/pool-sync-report.txt
  ```
- **FAQ：提示/话术还是旧文案**（F-99j）：说明本地工具包是旧版而探测链路失效。处理：`bash pool-installer.sh --force` 重取一次工具包（更新后自动重启进新版）；网络完全不可用时下次用 `--offline` 直接复用本地落位。
- **永不删清单**（F-99j 明示）：安装器/同步链路任何路径都不删除清单产物——落位裸仓、`:kit` 工具包镜像、`manifests.git` 种子；清理仅限人工（列表类临时文件在 `pool-tools/.trash/`）。
- **话术优先封装脚本**（F-99h）：更新镜像 = `bash <mirror根>/mirror-sync.sh`；检出/更新工作区 = `bash <mirror根>/checkout.sh <工作区>`（自动切分支）；代理 = `bash <kit>/github-proxy-config.sh set`；裸 git/repo 命令仅作附录。
- origin 缺失的落位仓（bundle/本地种子形态）由 `manifests/default.xml`（含 include 递归）的 project name→url 映射兜底注入 origin；XML 也没有的仓报 SKIP 并附原因。
- 落位裸仓自带 origin（F-99c）：落位时把本次同步实际使用的真源 URL 写成 origin（gitee 双源仓 origin 为 gitee URL），mirror-sync 直接用；存量无 origin 仓再跑落位会被补写。
- `pool-stats.json` 随落位复制进 mirror 根（F-99d），`--images-only` 镜像层校验开箱可用；登记表不在候选位置时用 `--stats <路径>` 显式指定。

**工作区 vs 裸镜像对照**：

| | 工作区（checkout.sh 产物） | 裸镜像（落位/mirror-sync 对象） |
|---|---|---|
| HEAD 形态 | 默认分支（sync 后自动切上） | 无 HEAD（bare） |
| 用途 | 日常开发/构建，git pull 直接可用 | 增量同步源、离线 seed（bundle/repo --reference） |
| 更新方式 | mirror-sync 后重跑 checkout.sh（钉新 revision），或仓内 git pull | mirror-sync.sh（fetch 只增不减） |
| ahead/behind | checkout-branch 逐仓报告 | 不适用（bare 无工作分支概念，报告只看 OK/FAIL/digest） |

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-12 | 首版：F-98 P4 按 v2 精简架构重写，合并归档 6 本旧 GUIDE 的活跃内容 |
| v1.1 | 2026-12-12 | F-99：新增 §6 mirror 增量同步与 GIT_URL_PREFIX/GHCR_BASE 前缀开关 |
| v1.2 | 2026-12-12 | F-99b：§6.1 更新代码正确姿势（repo sync/detached HEAD 语义）+ 直连超时排障提示 |
| v1.3 | 2026-12-13 | F-99c：§6.1 落位裸仓自带 origin（真源 URL，gitee 双源仓取 gitee）+ 存量补写说明 |
| v1.13 | 2026-12-15 | F-100：新增 §7 Docker v3 链路（base/pack/unpack/checkout 命令链、age 密钥、与旧桶链并存说明） |
| v1.14 | 2026-12-15 | F-100 v3.5：§7.1 改 demo 一键最终形态（单条 docker run 命令、6 步输出表、DEMO_FROM_STEP 断点、私钥同路径覆盖规则、UID_GID 属主说明） |
| v1.15 | 2026-12-15 | F-100 v3.5 T6：§7.1 tag 选择改浮标优先（时间戳仅回退 + 解密失败自动回退浮标重试） |
| v1.16 | 2026-12-16 | F-100 v3.6：§7.1 新增 [0/6] 版本自检（build-stamp vs ghcr 最新 test tag、pull 提示、DEMO_SKIP_VERSION_CHECK）+ 浮标回滚方法；密钥改 Secret POOL_MIRROR_AGE_KEY 注入；清理策略改浮标+最新 1 个时间戳 |
| v1.17 | 2026-12-16 | F-100 v3.6.1：§7.1 注明 stamp 一律 UTC（本地 CST vs CI UTC 字符串比较错位致 CI 误判旧镜像）；run-tests 新增版本自检两分支断言（伪旧 stamp 拦截 exit10 / 真实 UTC stamp 放行）；清理脚本保护挂浮标的 version 不删 |
| v1.18 | 2026-12-16 | F-101：§6.1 alternates 相对路径化说明（相对 alternates 所在目录解析，镜像+工作区整目录搬家仍有效；旧绝对行统计兼容；镜像根单独移动后重跑 checkout.sh） |
| v1.19 | 2026-12-16 | F-102：§6.1 mirror-sync 定位声明（手动触发=唯一正式同步入口；安装器仅 7 天未同步提醒不代跑）+ WSL 两轮幂等验收命令示例 |
| v1.19 | 2026-12-16 | F-100 v3.6.2/3：§7.1 demo 产物 alternates 相对路径化说明（拷回宿主同结构可直接 git 用，验证完可手动删）+「加密组一键测试」（DEMO_GROUP=demo-enc）+ 落位仓完整性三连固化（fsck/rev-parse/log）
| v1.4 | 2026-12-13 | F-99d：§6 GH_PAT 私有仓认证注入 + --stats；§6.1 一键转分支姿势（checkout-branch.sh）、FAIL 带真实 stderr |
| v1.5 | 2026-12-13 | F-99e：§6 GIT_URL_PREFIX 下线→github-proxy-config.sh 全局 insteadOf 代理；§6.1 sync 即分支（自动切 dest-branch→origin/HEAD→main/master）+ 工作区/裸镜像对照表 |
| v1.6 | 2026-12-13 | F-99f：§6 GHCR 镜像源改编号菜单制（1=直连默认，2~6 国内代理，POOL_PROXIES 追加，写回 env 持久化，取消连通性探测）；§6.1 checkout-branch.sh 三级查找序 |
| v1.7 | 2026-12-13 | F-99g：GHCR 认证自适应（manifest 匿名先试 + WWW-Authenticate realm 解析 token 端点兜底；无 token 端点代理自动匿名，kit_bootstrap/kit_pull/pool_restore 统一生效） |
| v1.8 | 2026-12-13 | F-99h：§6.1 checkout.sh 结构化报错（init/sync 失败点检查 + 清单结构自检 + 版本标识）、旧版落位增量迁移不删除、临时文件 .trash 保留、话术优先推荐封装脚本（裸 git 仅附录） |
| v1.9 | 2026-12-14 | F-99j：§6.1 --force/--offline 工具包更新策略（探测失败可见提示、更新后 exec 重启、互斥）、FAQ「还是旧文案→--force」、checkout.sh 运行时文案不再携带迭代号 |
| v1.10 | 2026-12-14 | F-99m：§6.1 桶缓存（.bucket-cache 按 sha256 缓存仓包，同 digest 重跑零大层下载、不自动清理、手动 rm -rf 说明）；下载透明化（DL_START/DL_DONE/进度心跳）；kit 更新交互 [Y/n]（默认 Y）与 --yes 非交互 |
| v1.11 | 2026-12-14 | F-99n：§6.1 检出对象本地命中——checkout.sh 直写 project-objects alternates（--reference 不落盘的修复）+ 协商 refs 预置（重跑 sync ~29MB/仓→MB 级）+【检出统计】逐仓 [本地对象]/[网络回退] 与 alternates 自查命令；附录裸命令改 file:// 本地镜像为主、github 真仓回退 |
| v1.12 | 2026-12-14 | F-99p：新增交叉引用 REF-20261214-001（桶镜像还原与落位使用全解：registry v2 原理/http_blob 日志/桶缓存/离线复用/FAQ，交接向）；本手册仍为操作唯一入口 |
| v1.20 | 2026-12-16 | F-103：§1 数据源章节增补 repos 表七列口径（groups 双轨制/path=groups/<repo>/退役列清单/动态统计挂 groups） |
