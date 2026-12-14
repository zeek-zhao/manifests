# REF-20261214-002 Docker 重构方案 v3（Docker 化全消费链 + 基础镜像 + 小仓试点）

| 文档属性 | 内容 |
|---|---|
| 编号 | REF-20261214-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-14 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（待审） |
| 状态 | 待确认（交互文档，未实施） |
| 关联 | F-100；退役 F-99 系列桶链路（见 §7） |

> 本文档为**方案交互稿**：只设计与评审，不实施。用户确认各项决策点（§9）后才派工，实施必须在**新分支** `refactor/docker-v3` 上进行（§8）。

## 1. 目标与硬性原则（用户裁定）

1. **所有消费流一律走 docker**（`docker pull`/`docker run`），**退役 registry HTTP API 直连消费**（pool_restore.py / kit_pull.py 的 blob 直下路径全部下线）；
2. **基础镜像唯一**：ubuntu 24.04 + 全套工具；**Dockerfile 内容哈希不变则不重建**（digest 判定跳过）；
3. **按组生成镜像**：tag = 组名；**一键部署固定用 tag `kit`**；禁止 all、禁止日期 tag；
4. **kit 镜像默认把整个 manifests（含 default.xml/include）打包进镜像**，使用方开箱即用；
5. **小仓试点先行**：先用 GitHub 上一个小仓库 fixture（普通组 + 加密组各一）生成测试 manifest，全链路功能验证通过后，**才**为 WSL/Excel 大清单的真实分组生成镜像；**在此之前禁止为真实大组建镜像**（体积太大）；
6. 配套脚本套件与测试镜像 **CI 与本地双跑**，功能测试全部通过才算完成；
7. **实施用新分支** `refactor/docker-v3`，不在现 main 直接改。

## 2. 镜像族谱与命名

```mermaid
flowchart TB
    B["pool-base:stable<br/>ubuntu 24.04 + git/repo/age/skopeo/python3<br/>Dockerfile 哈希不变 → 不重建"]
    B --> K1["pool-kit:kit<br/>= 工具脚本 + manifests 全量 + 解包器<br/>（一键部署入口，tag 固定 kit）"]
    B --> K2["pool-test:test<br/>模拟拉取/解包/检出的测试镜像<br/>内置 fixture manifest + 小仓"]
    B --> K3["pool-mirror:&lt;组名&gt;<br/>（试点：demo-plain / demo-enc<br/>验证后再做真实组）"]
    K2 --> V["E2E：普通组+加密组 全功能验证"]
    V -.通过后.-> K3
```

| 镜像 | tag 规则 | 内容 | 谁用 |
|---|---|---|---|
| `zeek-zhao/pool-base` | `stable`（digest 记录于 pool-digests.txt） | ubuntu 24.04 + git/repo/age/python3/skopeo/jq | 全部上层镜像的 FROM |
| `zeek-zhao/pool-kit` | `kit`（浮标，唯一部署入口） | 工具脚本套件 + **manifests 仓全量** + pool-unpack 入口 | 一键部署用户 |
| `zeek-zhao/pool-test` | `test` | 测试 fixture：GitHub 小仓（普通+加密各一）+ 测试 manifest + 断言脚本 | CI 与本地功能验证 |
| `zeek-zhao/pool-mirror` | `<组名>`（试点 `demo-plain`/`demo-enc`，后接真实组） | 单组 repo --mirror 整包（age 加密）+ manifests 该组片 | 还原用户 |

## 3. 基础镜像 pool-base（含重建策略）

- Dockerfile：`tools/docker/Dockerfile.base`（FROM ubuntu:24.04；apt 装 git/ca-certificates/python3/jq；装 repo（清华源 REPO_URL 兜底）；装 age（GitHub release 静态包）；工具清单打印脚本 `pool-base-info`）。
- **重建判定**：CI 计算 `sha256(Dockerfile.base + 工具清单文件)`，与 ghcr 上 `pool-base:stable` 的镜像 annotation（`org.opencontainers.image.version=<hash12>`）比对；一致 → `SKIP`（log 一行，不 build 不 push）；不一致 → 重建并推 `stable`，新 digest 追加 `pool-digests.txt`。
- 上层镜像 Dockerfile 一律 `FROM .../pool-base@sha256:<digest>`（digest 钉扎，防浮标漂移）。

## 4. kit 镜像（一键部署）

```mermaid
flowchart LR
    A["docker pull zeek-zhao/pool-kit:kit"] --> B["docker run --rm -v ~/pool:/out pool-kit:kit deploy"]
    B --> C["/out 得到：tools/ + manifests/ + pool-unpack.sh"]
    C --> D["bash ~/pool/pool-unpack.sh <组> ~/pool-mirror -k 私钥<br/>→ docker pull pool-mirror:组 + 容器内解密解包"]
    D --> E["bash ~/pool/checkout.sh ~/work<br/>repo init -g 组 --reference=~/pool-mirror/ && sync + 自动切分支"]
```

- manifests 全量随镜像分发：解包即得 default.xml/include，**离线也能 repo init**（`-u file:///out/manifests` 或真仓回退双通道）。
- `deploy` 入口命令内置于镜像 ENTRYPOINT。

## 5. 测试镜像与小仓试点（先于真实组）

- fixture：新建 **2 个 GitHub 小仓库**（如 `demo-plain-fixture`（public）、`demo-enc-fixture`（private）），各含几个小文件；命名与位置待用户确认（§9）。
- 测试 manifest：`tools/docker/fixtures/default-test.xml`：`demo-plain` 组含普通仓、`demo-enc` 组含加密仓。
- E2E 场景（CI 与本地同一套脚本 `tools/docker/run-tests.sh`）：
  1. build：fixture 组 → `pool-mirror:demo-plain` / `pool-mirror:demo-enc`（整包 age 加密）；
  2. pull/unpack：拉取 → 容器内解密解包 → 挂载目录得裸仓；
  3. 检出：`repo init -g demo-plain --reference=...` + sync + 自动切分支 + git pull 幂等；
  4. 加密：错私钥必须失败；正确私钥解密成功；私钥不落镜像/仓库（权限 600）；
  5. 更新：digest 比对询问 [Y/n]；回退：按 pool-digests.txt digest 精确拉取；
  6. 基础镜像：Dockerfile 哈希不变 → SKIP 重建断言。
- 全部通过后（CI 绿 + 本地绿），才进入真实组建镜像阶段。

## 6. 使用端统一命令（最终形态）

```bash
# 一键部署
docker pull zeek-zhao/pool-kit:kit
docker run --rm -v ~/pool:/out zeek-zhao/pool-kit:kit deploy
# 还原某组
bash ~/pool/pool-unpack.sh <组名> ~/pool-mirror -k ~/.pool/pool-mirror.key
# 检出
bash ~/pool/checkout.sh ~/work
# 更新/回退
bash ~/pool/pool-unpack.sh <组名> ...          # digest 比对询问
docker pull zeek-zhao/pool-mirror:<组>@sha256:<digest>   # 钉版本
```

## 7. 退役与 ghcr 清理清单

| 对象 | 处置 |
|---|---|
| `manifests:<13组名>` / `-meta` 桶镜像 | pool-mirror 全量替代后，ghcr 页面删除 tag（含版本 tag） |
| `manifests-git:main` / 日期 tag | 删除（真仓直连已稳定） |
| pool_restore.py / kit_pull.py 的 API 直下链、.bucket-cache、imgcrypt 分层加密 | 代码退役（age 整包替代）；kit_pull 仅保留"用 docker 拉 kit"薄壳 |
| `:testenv` CI 镜像 | **保留**（内部 CI 用），后续可选并入 pool-base |
| manifests 仓 / checkout.sh / github-proxy-config.sh / GH_PAT 认证 / pool-groups.txt | **保留不动** |

## 8. 分支与实施顺序

- **分支**：`refactor/docker-v3`（自 main 切出；文档先行提交不受此限）；
- M1：pool-base + 重建判定 + pool-digests.txt；M2：fixture 小仓 + 测试 manifest + pool-test + run-tests.sh（CI+本地双绿）；M3：pool-pack.sh（按组 build/push）+ pool-unpack.sh + pool-kit deploy；M4：E2E 全过 → 用户验收；M5：真实组建镜像（逐组，用户指定顺序）+ ghcr 旧 tag 清理 + main 合并。

## 9. 待确认决策点

1. 加密工具：**age**（推荐，一行加解密、密钥普通文件）还是 gpg？
2. fixture 小仓名与位置（建议 `zeek-zhao/demo-plain-fixture`、`demo-enc-fixture`，public/private 各一）？
3. `pool-digests.txt` 放 manifests 仓根还是 `docs/`？（建议仓根，脚本读写方便）
4. kit 镜像里 manifests 用真仓拉取快照还是 manifests-git bundle？（建议 CI 时 git clone 快照）

## 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-14 | 首版交互稿（未实施） |
