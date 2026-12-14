# REF-20261214-002 Docker 重构方案 v3.1（Docker 化全消费链 + 基础镜像 + 现有小仓试点）

| 文档属性 | 内容 |
|---|---|
| 编号 | REF-20261214-002 |
| 版本 | v1.1 |
| 日期 | 2026-12-14 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（待审） |
| 状态 | 待确认（交互文档，未实施） |
| 关联 | F-100；退役 F-99 系列桶链路（见 §7）；v1.0 变更见文末 |

> 本文档为**方案交互稿**：只设计与评审，不实施。实施必须在**新分支** `refactor/docker-v3` 上进行（§8）。

## 1. 目标与硬性原则（用户裁定，v1.1 更新）

1. **所有消费流一律走 docker**（`docker pull`/`docker run`），**退役 registry HTTP API 直连消费**；
2. **基础镜像唯一**：ubuntu 24.04 + 全套工具；**Dockerfile 哈希不变则不重建**（digest 判定跳过）；
3. **镜像名统一**：全部镜像统一用仓名 `ghcr.io/zeek-zhao/manifests`，**不新建 pool-* 仓**；类型用 tag 前缀区分；
4. **tag 格式 = `<类型>-<YYYYMMDDHHmm>`**（日期精确到分钟）；**每个类型只保留最新 3 个版本 tag**（构建后自动清理更旧的）；
5. **按组生成镜像**：每组独立构建、独立 tag；一键部署用 `kit` 类型；
6. **不新建 fixture 小仓**：直接用现有仓库里的一个小公开仓 + 一个小加密（private）仓做试点（§5）；
7. **manifests 一律拉裸仓库**（`git clone --mirror`）：打进镜像的是 manifests.git 裸仓；需要时解开使用；**裸仓也可直接拷贝到使用主机目录当本地 mirror**（file:// 直用）；
8. **加密工具 = age**（已确认）；
9. 配套脚本套件与测试镜像 **CI 与本地双跑**，功能测试全部通过后，才为真实大组建镜像；**在此之前禁止为真实大组建镜像**（体积太大）；
10. **实施用新分支** `refactor/docker-v3`，不在现 main 直接改。

## 2. 镜像族谱与命名（统一仓：ghcr.io/zeek-zhao/manifests）

```mermaid
flowchart TB
    B["manifests:base-&lt;YYYYMMDDHHmm&gt;<br/>ubuntu 24.04 + git/repo/age/python3/jq<br/>Dockerfile 哈希不变 → 不重建"]
    B --> K1["manifests:kit-&lt;YYYYMMDDHHmm&gt;<br/>= 工具脚本 + manifests.git 裸仓 + 解包器<br/>（一键部署）"]
    B --> K2["manifests:test-&lt;YYYYMMDDHHmm&gt;<br/>模拟拉取/解包/检出的测试镜像<br/>内置 fixture manifest + 现有小仓"]
    B --> K3["manifests:&lt;组&gt;-&lt;YYYYMMDDHHmm&gt;<br/>（试点：demo-plain / demo-enc<br/>验证后再做真实组）"]
    K2 --> V["E2E：普通组+加密组 全功能验证"]
    V -.通过后.-> K3
```

| 类型前缀 | tag 示例 | 内容 | 保留策略 |
|---|---|---|---|
| `base-` | `base-202612141030` | ubuntu 24.04 基础镜像 | 最新 3 个 + 浮标 `base` |
| `kit-` | `kit-202612141045` | 工具脚本 + manifests.git 裸仓 + deploy/unpack 入口 | 最新 3 个 + 浮标 `kit` |
| `test-` | `test-202612141050` | 测试 fixture + 断言脚本 | 最新 3 个 |
| `<组>-` | `embedded-202612141100` | 单组 repo --mirror 整包（age 加密）+ 组片 manifest | 最新 3 个 |

- **浮标 tag**（`base`/`kit`）：指向该类型最新版本——docker 无法"拉最新"，浮标是 `docker pull manifests:kit` 可用的固定入口；版本回退用分钟 tag 或 digest（记录于 `pool-digests.txt`）。
- **清理策略**：CI 每次构建后，按类型删除第 4 个及更旧的版本 tag（ghcr API 删 package version，脚本 `tools/docker/pool-tag-cleanup.sh`，dry-run 默认开）。

## 3. 基础镜像（含重建策略）

- Dockerfile：`tools/docker/Dockerfile.base`（FROM ubuntu:24.04；apt 装 git/ca-certificates/python3/jq；装 repo（清华源 REPO_URL 兜底）；装 age 静态包；`pool-base-info` 打印工具清单）。
- **重建判定**：CI 计算 `sha256(Dockerfile.base + 工具清单)`，与 ghcr 最新 `base-*` 的 annotation（`org.opencontainers.image.version=<hash12>`）比对；一致 → SKIP（log 一行）；不一致 → 构建推 `base-<分钟>` + 浮标 `base`，digest 记入 `pool-digests.txt`。
- 上层镜像一律 `FROM .../manifests@sha256:<base digest>`（钉扎防漂移）。

## 4. kit 镜像（一键部署；manifests 以裸仓分发）

```mermaid
flowchart LR
    A["docker pull zeek-zhao/manifests:kit"] --> B["docker run --rm -v ~/pool:/out manifests:kit deploy"]
    B --> C["/out 得到：tools/ + manifests.git 裸仓 + pool-unpack.sh"]
    C --> D["两种用法：<br/>① 解开裸仓：git clone manifests.git → manifests/ 后 repo init -u file://...<br/>② 直接拷 manifests.git 到主机任意目录当本地 mirror"]
    D --> E["bash ~/pool/pool-unpack.sh &lt;组&gt; ~/pool-mirror -k 私钥<br/>→ docker pull manifests:&lt;组&gt;-&lt;分钟&gt; + 容器内 age 解密解包"]
    E --> F["bash ~/pool/checkout.sh ~/work<br/>repo init -g 组 --reference=~/pool-mirror/ && sync + 自动切分支"]
```

- manifests.git 裸仓即"本地 mirror"形态：可整目录拷贝给其他主机，`repo init -u file:///path/manifests.git` 直接离线可用；需要浏览/修改时 `git clone` 解开（即"需要的时候再解开"）。
- `deploy` 入口命令内置于镜像 ENTRYPOINT。

## 5. 试点（用现有仓库，不建新仓）

| 角色 | 仓库 | 大小 | 说明 |
|---|---|---|---|
| 公开仓 fixture | **product-sample**（public） | 32KB | 组 `demo-plain` |
| 加密仓 fixture | **standard-version**（private） | 37KB | 组 `demo-enc`（整包 age 加密，还原需私钥） |

> 备选（如你不想用这两个）：python-sample（private 420KB）/ vue-sample（private 144KB）/ jenkins-shared-library（public 99KB）。文档按上表推进，可随时换名。

- 测试 manifest：`tools/docker/fixtures/default-test.xml`：`demo-plain` 组含 product-sample、`demo-enc` 组含 standard-version。
- E2E 场景（CI 与本地同一套 `tools/docker/run-tests.sh`）：
  1. build：fixture 组 → `manifests:demo-plain-*` / `manifests:demo-enc-*`；
  2. pull/unpack：拉取 → 容器内解密解包 → 挂载目录得裸仓；
  3. manifests 裸仓通道：deploy 出 manifests.git → file:// repo init 离线可用；
  4. 检出：`repo init -g demo-plain --reference=...` + sync + 自动切分支 + git pull 幂等；
  5. 加密：错私钥必须失败；正确私钥成功；私钥不落镜像/仓库（权限 600）；
  6. 更新/回退：digest 比对询问 [Y/n]；按 pool-digests.txt digest 精确回拉；
  7. 基础镜像：Dockerfile 哈希不变 → SKIP 重建断言。
- 全部通过（CI 绿 + 本地绿）后，才进入真实组建镜像阶段（逐组，用户指定顺序）。

## 6. 使用端统一命令（最终形态）

```bash
# 一键部署
docker pull zeek-zhao/manifests:kit
docker run --rm -v ~/pool:/out zeek-zhao/manifests:kit deploy
# 还原某组（组镜像）
bash ~/pool/pool-unpack.sh <组名> ~/pool-mirror -k ~/.pool/pool-mirror.key
# 检出
bash ~/pool/checkout.sh ~/work
# manifests 裸仓当本地 mirror（免解包直用）
cp -r ~/pool/manifests.git /data/manifests.git && repo init -u file:///data/manifests.git -b main -m manifests/default.xml
# 更新/回退
bash ~/pool/pool-unpack.sh <组名> ...     # digest 比对询问 [Y/n]
docker pull zeek-zhao/manifests:<组>-<YYYYMMDDHHmm>   # 钉具体分钟版本
```

## 7. 退役与 ghcr 清理清单

| 对象 | 处置 |
|---|---|
| 旧桶 tag：`manifests:<13组名>` / `-meta` / 日期版 | pool-mirror 类型 tag 全量替代后，ghcr 页面删除 |
| `manifests-git:main` / 日期 tag | 删除（真仓直连已稳定） |
| pool_restore.py / kit_pull.py API 直下链、.bucket-cache、imgcrypt 分层加密 | 代码退役（age 整包替代） |
| `:testenv` CI 镜像 | **保留**（内部 CI），后续可选并入 base 类型 |
| manifests 仓 / checkout.sh / github-proxy-config.sh / GH_PAT 认证 / pool-groups.txt | **保留不动** |

## 8. 分支与实施顺序

- **分支**：`refactor/docker-v3`（自 main 切出；本文档先行提交在 main，不属实施）；
- M1：Dockerfile.base + 重建判定 + pool-digests.txt；M2：fixture manifest + test 镜像 + run-tests.sh（CI+本地双绿）；M3：pool-pack.sh（按组 build/push/清理旧 tag）+ pool-unpack.sh + kit deploy；M4：E2E 全过 → 用户验收；M5：真实组逐组建镜像 + ghcr 旧 tag 清理 + main 合并。

## 9. 待确认决策点

1. fixture 仓库选择：product-sample（public）+ standard-version（private）是否可用？（备选见 §5）
2. `pool-digests.txt` 放 manifests 仓根（推荐）还是 docs/？
3. tag 保留 3 个 + 每类型 1 个浮标（base/kit），是否符合你"只保留最新三个"的预期（浮标不算在 3 个内）？
4. kit 内 manifests.git 裸仓由 CI 时 `git clone --mirror` 快照生成——确认？

## 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-14 | 首版交互稿（未实施） |
| v1.1 | 2026-12-14 | 按用户裁定更新：镜像名统一 manifests + tag=类型-日期到分钟且每类留最新 3 个；不建小仓改用现有 product-sample/standard-version；加密定 age；manifests 裸仓分发（可直拷当本地 mirror） |
