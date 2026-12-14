# REF-20261214-002 Docker 重构方案 v3.2（Docker 化全消费链 + 基础镜像 + 现有小仓试点）

| 文档属性 | 内容 |
|---|---|
| 编号 | REF-20261214-002 |
| 版本 | v1.2 |
| 日期 | 2026-12-14 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（待审） |
| 状态 | 待确认（交互文档，未实施） |
| 关联 | F-100；退役 F-99 系列桶链路（§7）；历史需求合规对照见附录 A |

> 本文档为**方案交互稿**：只设计与评审，不实施。实施必须在**新分支** `refactor/docker-v3` 上进行（§8）。

## 1. 目标与硬性原则（用户裁定）

1. **所有消费流一律走 docker**（`docker pull`/`docker run`），退役 registry HTTP API 直连消费；
2. **基础镜像唯一**：ubuntu 24.04 + 全套工具；**Dockerfile 哈希不变则不重建**；
3. **镜像名统一** `ghcr.io/zeek-zhao/manifests`，类型用 tag 前缀区分；
4. **tag = `<类型>-<YYYYMMDDHHmm>`**，每类型只保留最新 3 个版本 tag（构建后自动清理）+ 每类型 1 个浮标（`base`/`kit`，docker pull 固定入口，不计入 3 个）；
5. **按组生成镜像**：每组独立构建独立 tag；一键部署用 `kit` 类型；
6. **fixture 用现有 4 个小仓**（不建新仓）：公开组 2 仓 + 私有组 2 仓（§5），组间独立构建（"拉两次"）；
7. **整包加密**：组镜像内容一律 age 加密（公私钥本地生成使用，**不提交仓库、不进镜像**）；
8. **manifests 一律裸仓分发**（`git clone --mirror`）；
9. **基础镜像内置 manifests.git 裸仓**，并设环境变量（`MANIFESTS_MIRROR=/opt/manifests.git`）指向它——容器内/本地取 manifests **不再走网络**；kit deploy 同样把裸仓解到挂载目录，本地同款用法；
10. **增量多次还原策略延续**（附录 A 合规对照）：落位只增不减、已落位仓复用不重下、多次还原幂等；
11. CI 与本地**同一套测试脚本双跑**；全过且用户验收后，才为真实大组建镜像（此前禁建）；
12. **实施用新分支** `refactor/docker-v3`。

## 2. 镜像族谱与命名（统一仓：ghcr.io/zeek-zhao/manifests）

```mermaid
flowchart TB
    B["manifests:base-&lt;YYYYMMDDHHmm&gt;<br/>ubuntu 24.04 + git/repo/age/python3/jq<br/>+ 内置 manifests.git 裸仓<br/>ENV MANIFESTS_MIRROR=/opt/manifests.git"]
    B --> K1["manifests:kit-&lt;YYYYMMDDHHmm&gt;<br/>= 工具脚本 + manifests.git 裸仓 + deploy/unpack<br/>（一键部署；deploy 解裸仓到挂载目录）"]
    B --> K2["manifests:test-&lt;YYYYMMDDHHmm&gt;<br/>fixture：demo-plain(2公开仓)/demo-enc(2私有仓)"]
    B --> K3["manifests:demo-plain-&lt;分钟&gt;<br/>manifests:demo-enc-&lt;分钟&gt;<br/>（试点：公开组/私有组各一，整包 age 加密）"]
    K2 --> V["E2E：拉两次（两组各自构建）+ 加解密 + 增量多次还原"]
    V -.通过后.-> R["真实组逐个：&lt;组&gt;-&lt;YYYYMMDDHHmm&gt;"]
```

| 类型前缀 | tag 示例 | 内容 | 保留策略 |
|---|---|---|---|
| `base-` | `base-202612141030` | 基础镜像 + manifests.git 裸仓 | 最新 3 个 + 浮标 `base` |
| `kit-` | `kit-202612141045` | 工具脚本 + manifests.git 裸仓 + deploy/unpack | 最新 3 个 + 浮标 `kit` |
| `test-` | `test-202612141050` | 测试 fixture + 断言脚本 | 最新 3 个 |
| `<组>-` | `demo-enc-202612141100` | 单组整包（age 加密）+ 组片 manifest | 最新 3 个 |

- 清理：CI 构建后按类型删第 4 个及更旧版本 tag（`tools/docker/pool-tag-cleanup.sh`，默认 dry-run）。
- 版本回退：分钟 tag 或 pool-digests.txt 中的 digest。

## 3. 基础镜像（含重建策略与内置裸仓）

- `tools/docker/Dockerfile.base`：FROM ubuntu:24.04；apt git/ca-certificates/python3/jq；repo（清华 REPO_URL 兜底）；age 静态包。
- **构建期直接拉 manifests.git 裸仓进镜像**（CI 内 `git clone --mirror` 快照 → /opt/manifests.git），并设 **ENV MANIFESTS_MIRROR=/opt/manifests.git**；容器内一切取 manifests 的动作优先 `file://$MANIFESTS_MIRROR`，**不再网络下载**（仅重建镜像时随 CI 更新快照）。
- 重建判定：`sha256(Dockerfile.base + 工具清单)` vs 最新 base tag annotation；一致 SKIP；不一致重建并记录 digest。
- 上层镜像 `FROM .../manifests@sha256:<base digest>` 钉扎。

## 4. kit 镜像（一键部署；裸仓解到本地）

```mermaid
flowchart LR
    A["docker pull manifests:kit"] --> B["docker run --rm -v ~/pool:/out manifests:kit deploy"]
    B --> C["/out 得到：tools/ + manifests.git 裸仓 + pool-unpack.sh"]
    C --> D["本地 MANIFESTS_MIRROR=~/pool/manifests.git<br/>（与容器内同款环境变量语义）"]
    D --> E["bash ~/pool/pool-unpack.sh &lt;组&gt; ~/pool-mirror -k 私钥<br/>→ docker pull manifests:&lt;组&gt;-&lt;分钟&gt; + 容器内解密解包"]
    E --> F["bash ~/pool/checkout.sh ~/work<br/>repo init -u file://~/pool/manifests.git（离线）或真仓回退<br/>-g 组 --reference=~/pool-mirror/ && sync + 自动切分支"]
```

## 5. 试点：4 个公共小仓（公开组/私有组各 2；镜像全部公共，私有语义由整包 age 加密承载）

| 分组（tag） | 仓库 | 属性 | 大小 |
|---|---|---|---|
| `demo-plain-*`（公开组） | product-sample | public | 32KB |
| | jenkins-shared-library | public | 99KB |
| `demo-enc-*`（私有组，整包 age 加密模拟私有还原路径） | yp-distro | public | ~2MB |
| | manifests | public | ~4.5MB |

- 测试 manifest：`tools/docker/fixtures/default-test.xml`（两组各含 2 仓）。
- age 密钥对：**本地生成使用，不提交**（`.secrets/pool-mirror.pub` / `.key`，600；CI 侧公钥经 GitHub Secrets 注入，私钥仅测试环境挂载）。
- "拉两次"：`demo-plain` 与 `demo-enc` 各自独立 build/push（两条镜像，两次 pull），验证按组独立构建与增量。
- E2E（CI+本地同一套 `tools/docker/run-tests.sh`）：build×2 → pull×2 → 解密解包 → checkout（离线 file:// manifests + --reference）→ 自动切分支 + git pull → **二次还原：已落位仓复用、只增不减（零重复下载）** → 错私钥失败/对私钥成功 → digest 更新询问 [Y/n] → base 哈希 SKIP 断言 → 清理脚本留 3 断言。
- 全过后才进真实组（逐个，用户定顺序）。

## 6. 使用端统一命令（最终形态）

```bash
docker pull zeek-zhao/manifests:kit
docker run --rm -v ~/pool:/out zeek-zhao/manifests:kit deploy   # 解出 tools+manifests.git
export MANIFESTS_MIRROR=~/pool/manifests.git        # 本地同款语义（可选，checkout.sh 自动识别）
bash ~/pool/pool-unpack.sh demo-plain ~/pool-mirror -k ~/.pool/pool-mirror.key   # 可多次跑，增量
bash ~/pool/checkout.sh ~/work                      # 离线优先，真仓回退
docker pull zeek-zhao/manifests:demo-plain-202612141100      # 钉版本回退
```

## 7. 退役与 ghcr 清理清单

| 对象 | 处置 |
|---|---|
| 旧桶 tag `manifests:<13组名>`/`-meta`/日期版 | pool-mirror 类型全量替代后删 ghcr tag |
| `manifests-git:main`/日期 tag | 删除 |
| pool_restore.py / kit_pull.py API 直下链、.bucket-cache、imgcrypt 分层加密 | 代码退役（age 整包替代） |
| `:testenv` | 保留（可选并入 base 类型） |
| manifests 仓 / checkout.sh / github-proxy-config.sh / GH_PAT 认证 / pool-groups.txt | 保留不动 |

## 8. 分支与实施顺序

- 分支 `refactor/docker-v3`（自 main 切出；本文档先行在 main）；
- M1 Dockerfile.base（内置裸仓+ENV）+ 重建判定 + pool-digests.txt；M2 fixture manifest + test 镜像 + run-tests.sh（CI+本地双绿）；M3 pool-pack.sh（按组 build/push/清理）+ pool-unpack.sh（增量复用）+ kit deploy；M4 E2E 全过 → 用户验收；M5 真实组逐个 + 旧 tag 清理 + main 合并。

## 9. 决策点确认状态

| # | 决策点 | 状态 |
|---|---|---|
| 1 | fixture 4 仓（全公共镜像，加密由整包 age 承载） | ✅ 已确认 |
| 2 | pool-digests.txt 放仓根 | ✅ 已确认 |
| 3 | 每类留 3 个版本 tag + 1 个浮标 | ✅ 已确认（无需再议） |
| 4 | kit 内 manifests.git = CI clone --mirror 快照 | ✅ 已确认 |
| 5 | age 密钥对本地生成、不提交 | ✅ 已确认 |

## 10. 实施方案（落地计划，确认后切 `refactor/docker-v3` 施工）

| 里程碑 | 内容 | 交付物 | 验收 |
|---|---|---|---|
| M1 基础镜像 | Dockerfile.base（ubuntu 24.04 + git/repo/age/python3/jq + CI 内置 manifests.git 裸仓 + ENV MANIFESTS_MIRROR=/opt/manifests.git）；pool-digests.txt 机制；哈希判定 SKIP | `manifests:base-<分钟>` + 浮标 `base` | 本地 docker run 验证裸仓 file:// 可 repo init；SKIP 断言 |
| M2 试点测试 | fixtures/default-test.xml（demo-plain/demo-enc 各 2 仓）；test 镜像 + run-tests.sh（CI+本地同套）；age 密钥本地生成流程 | `manifests:test-<分钟>`；run-tests.sh | CI 绿 + 本地绿 |
| M3 打包/解包 | pool-pack.sh（按组：repo sync --mirror → tar → age 加密 → docker build/push → 清理旧 tag 留 3）；pool-unpack.sh（digest 比对 [Y/n]、增量落位只增不减、--registry-base 换源、私钥交互/回退）；kit deploy 入口 | pack/unpack 脚本 + `kit-<分钟>` 镜像 | 拉两次（两组独立）+ 二次还原零重复下载 |
| M4 E2E 验收 | §5 全场景清单跑通（CI+本地）；GUIDE/README 更新新命令链 | E2E 报告 + 文档 | 用户验收 |
| M5 真实组+清理 | 真实组逐个建镜像（用户定顺序）；ghcr 旧桶 tag/manifests-git 清理；main 合并 | 全量组镜像；清理记录 | 用户确认 |

## 附录 A：历史需求合规对照（供你核对）

| # | 历史需求（出处） | v3.2 方案中的落实 |
|---|---|---|
| 1 | -g 组名（非序号）+ 组清单累积并集只增不减（F-95/97） | checkout.sh 不动；组清单 pool-groups.txt 继续用；按组镜像天然组名 |
| 2 | 本地 mirror 缓存优先、缺失回退 HTTPS（F-95/97 约定） | manifests 走 file:// 内置裸仓/本地拷贝优先；组对象 --reference 本地 mirror 优先 |
| 3 | repo sync 后自动切分支（F-99e/n，含 dest-branch 解析、ahead/behind） | checkout.sh 原样保留 |
| 4 | checkout.sh 友好报错（原因+建议动作）与结构自检（F-99h） | 原样保留 |
| 5 | 更新时询问要不要下最新（F-99m） | pool-unpack.sh digest 比对 [Y/n]，n 沿用本地 |
| 6 | 下载过程透明（URL/体积/进度/心跳，不静默卡住）（F-99m） | 解包/构建日志打印 docker pull 层进度 + digest 比对行 |
| 7 | 拉的产物本地保存不删，删代码后可再还原（F-99m） | 组镜像在 ghcr（留 3 版）+ 落位裸仓只增不减；多次还原增量复用 |
| 8 | 多次还原=只增不减（F-97 里程碑裁定） | pool-unpack 重复执行：已落位仓复用（fetch 增量），不覆盖删除 |
| 9 | 私有仓加密 + 还原需私钥（F-95 起） | age 整包加密，私钥本地 600，错钥阻断 |
| 10 | 私钥强制交互/回退 env（F-99 系列） | pool-unpack.sh 沿用同款交互与 KEY_PATH 回退语义 |
| 11 | GitHub 直连不稳定→代理（F-99b/e insteadOf） | github-proxy-config.sh 保留；docker 层网络由环境代理/镜像站覆盖（GHCR_BASE 语义保留） |
| 12 | 镜像源可选（ghcr/南大等）（F-99f） | docker 层：可用 registry 镜像站点前缀（unpack 支持 --registry-base 换源） |
| 13 | GH_PAT 认证私有仓（F-99d） | 保留；docker pull 登录（echo PAT \| docker login ghcr.io）封装进脚本 |
| 14 | 镜像/产物 docker 可见（F-100 本源需求） | 全部真 docker 镜像，image ls/run/save/load 原生可用 |
| 15 | docker save/load 离线分发 | 天然支持（镜像即交付物），GUIDE 补用法 |
| 16 | 版本可复现/回退 | 分钟 tag + digest 记录 pool-digests.txt |
| 17 | 基础环境不重复构建 | Dockerfile 哈希判定 SKIP |
| 18 | manifests 裸仓可直拷当本地 mirror（v1.1 新增） | deploy 解出裸仓 + MANIFESTS_MIRROR 环境变量（容器/本地同语义） |
| 19 | 不自动删除任何镜像产物 | 清理仅删"同一类型的第 4 个及更旧 tag"，dry-run 默认；落位目录永不自动删 |
| 20 | 提示优先封装脚本（F-99h） | deploy/unpack 输出均为脚本命令，裸命令为附录 |

## 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-14 | 首版交互稿（未实施） |
| v1.1 | 2026-12-14 | 镜像名统一 manifests + 分钟 tag 留 3；现有小仓 fixture；age；manifests 裸仓分发 |
| v1.2 | 2026-12-14 | 4 小仓两组（公开/私有各 2，拉两次）；age 密钥本地生成不提交；base/kit 内置 manifests.git 裸仓 + MANIFESTS_MIRROR 环境变量；增量多次还原策略延续；新增附录 A 历史需求合规对照 |
| v1.3 | 2026-12-14 | 决策点全确认：fixture 改 4 个公共仓；新增 §10 实施方案（M1-M5） |
