# REF-20261214-001 桶镜像还原与落位使用全解（原理+交接向）

| 属性 | 内容 |
|---|---|
| 编号 | REF-20261214-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-14 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 完成 |

面向后续接手的同事/客户，完整讲清「桶镜像」从生成（ghcr registry 拉取）到落位（本地 bare 仓）到检出（checkout.sh）的全链路原理、命令与交接约束。日常操作步骤以 [GUIDE-main](../00-guide/GUIDE-main.md)（操作手册）为准，本文不重复操作细节，只做原理与排障深挖；两文档交叉引用。

---

## 1. 生成与拉取：pool_restore 的 registry v2 全流程

### 1.1 架构总览

```mermaid
flowchart LR
    subgraph 源头
        GH[github.com<br/>真仓 owner/repo] -->|打包打桶| GHCR[ghcr.io<br/>OCI 镜像仓库]
    end
    subgraph 消费机 本流程
        TOK[token 交换] --> MAN[manifest 解析<br/>digest/体积/层清单]
        MAN --> BLOB[逐层 blob 下载<br/>http_blob]
        BLOB --> GZ[GUNZIP 解层<br/>得 owner/repo.git tar]
        GZ --> SHA[sha256 对账]
        SHA --> CACHE[.bucket-cache 缓存]
        CACHE --> PLACE[pool_mirror 落位<br/>bare 仓 + 清单]
        PLACE --> CK[checkout.sh<br/>repo 检出]
    end
    GHCR -.HTTPS/镜像站.-> TOK
    CACHE -.零网络重跑.-> PLACE
```

一次「桶」= 一个组（embedded/other/…）对应的 OCI 镜像 `ghcr.io/<owner>/manifests:<组名>[-<日期>]`，外加加密桶才需要的 `-meta` 伴随镜像。镜像的**层（layer）内容是 gzip 压缩的 tar，解开就是 `<owner>/<repo>.git` 裸仓 tar + pools-manifest.json 清单**。

### 1.2 token 交换（匿名 / GH_PAT / 镜像站自适应）

- 首访 `<GHCR_BASE>/v2/<owner>/manifests`，registry 返回 401 + `WWW-Authenticate: Bearer realm="…" scope="…"`；工具按 realm 地址请求匿名 token。
- 私有桶需 GH_PAT：以 Basic（`用户名任意:PAT`）向 token 端点换取 pull token（`_ghcr_pat_token`）。
- 镜像站适配（F-99g）：`ghcr.nju.edu.cn` 等拉透代理**没有 /token 端点**——manifest 先匿名拉，仅当 401 且带 Bearer realm 头才换 token 重试，否则直接匿名继续，最终失败时提示「该镜像源不支持 token 端点，匿名拉取失败」。
- `GHCR_BASE` 环境变量或 `--mirror` 参数切换 ghcr.io ↔ 镜像站。

### 1.3 manifest 解析与逐层下载（http_blob）

- `http_json` 拉 manifest（OCI index → 唯一非 unknown 架构子 manifest），得到每仓 layer 的 `digest` 与体积。
- `http_blob` 下载 blob，日志行为：
  - `DL_START <文件名> <url>` → `DL_HEARTBEAT <已收/总量>（10s 心跳）` → `DL_DONE <文件名>（N MiB，Ns）`；
  - 断点续传：中断后按已收字节 `Range:` 续拉（tail.tar 机制校验尾部）；
  - 失败 5 次指数退避（config.yaml `retry.backoff_seconds`，默认 5/15/45/90/120）。
- 明文仓：blob 即 `plain-layer.bin`（gzip tar）→ `GUNZIP_LAYER <repo>` 解层 → 解包得 `<owner>/<repo>.git`，`sha256 对账失败` 即中止（清单 entry sha256 vs 实解产物）。
- 加密仓：先拉 `-meta` 镜像得 payload，再 JWE 解密（需 `--key` PKCS8 私钥）。

### 1.4 桶缓存与回执（F-99m）

- 落位成功后写 `<落位根>/.bucket-cache/<桶>/<entry-sha256 前 32 位>.tar`（原子写：临时文件 + `os.replace`）。
- 命中判定：按 entry sha256 找缓存文件 → sha256 复验 → 命中则**零网络**落位（`桶缓存命中 N 仓（零网络下载）`）；损坏则 `WARN 桶缓存条目损坏（sha256 不符），回退重新下载`。
- 回执：`.pool-bucket-<桶>.json`（`pool_origins`/`landed`/`failed`）与 `mirror-manifest.txt`（落位/复用/失败行）。
- **缓存永不自动删除**（设计+SC-F99M-05 钉住）；手动清理：`rm -rf <落位根>/.bucket-cache`；体积统计：`du -sh <落位根>/.bucket-cache`。

### 1.5 原始 curl 等价命令（调试用）

```bash
BASE=https://ghcr.nju.edu.cn          # 或 https://ghcr.io
OWNER=<owner>; GRP=embedded
# 1) 匿名 token（真 ghcr 才有；镜像站可能 404，跳过即可）
TOK=$(curl -s "https://ghcr.io/token?service=ghcr.io&scope=repository:${OWNER}/manifests:pull" | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
# 2) manifest（拿层 digest/体积）
curl -s -H "Authorization: Bearer $TOK" \
  -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json' \
  "$BASE/v2/$OWNER/manifests/tags/list"   # tag 列表
curl -s -H "Authorization: Bearer $TOK" -H 'Accept: application/vnd.oci.image.manifest.v1+json' \
  "$BASE/v2/$OWNER/manifests/manifests/$GRP" | python3 -m json.tool
# 3) blob 下载（把 <digest> 换成上一步 layers[].digest）
curl -L -H "Authorization: Bearer $TOK" "$BASE/v2/$OWNER/manifests/blobs/<digest>" -o layer.tgz
# 4) 解层
mkdir -p out && tar -xzf layer.tgz -C out && ls out/*/*/*.git
```

---

## 2. 下载 / 还原：一键流程与关键参数

### 2.2 还原 / 更新决策图

```mermaid
flowchart TD
    S[开始: installer plan→apply→verify] --> P{plan: 选组/镜像源<br/>零下载出计划}
    P --> A{apply: 逐桶处理}
    A --> C{.bucket-cache<br/>有同 sha256 缓存?}
    C -->|有且 sha256 复验过| H[桶缓存命中<br/>零网络落位]
    C -->|无/损坏| D[DL_START 逐层下载<br/>对账→CACHE_STORE]
    D --> H2[落位]
    H --> H2
    H2 --> L{远端 digest vs 本地<br/>PoolState 命中?}
    L -->|一致| R[复用: 复用 N 失败 0]
    L -->|不一致| U{交互 [Y/n] 桶更新<br/>--yes 默认 Y / --fresh 强制}
    U -->|Y| D
    U -->|n| SKIP[沿用本地, 提示 --force/--fresh]
    R --> V{verify: planned=landed?}
    SKIP --> V
    V -->|OK| DONE[镜像清单+回执+检出就绪]
    V -->|缺| FIX[按「下一步」处置重跑]
```

### 2.2 installer 一键流程（六步流水）

`pool-installer.sh` 交互依次：①镜像源菜单（ghcr.io/镜像站，编号选择或 `--mirror`）②选组（`--group embedded,other`）③**plan**（零下载计划：组/仓数/体积/是否需 key/桶缓存统计行）④**apply**（真实下载落位，走 `pool_orchestrator run --executor kit` → `pool_mirror.py`）⑤**verify**（planned=landed 校验，`missing` 列表）⑥生成 `pool-restore.env`（含 `POOL_GROUPS/POOL_TAG/POOL_LANDING/POOL_KEY_DIR/POOL_GHCR_BASE/POOL_JOBS`）与 `checkout.sh`。
`restore-run.sh <pool-restore.env>` = 用 env 一键重跑同一流水（失败不自动重试，已落位仓幂等续做）。

### 2.3 关键参数（pool_mirror.py / installer）

| 参数 | 作用 |
|---|---|
| `--image ghcr.io/<owner>/manifests:<组>[-<日期>]` | 桶镜像引用（与 `--from-restore` 二选一） |
| `--from-restore <dir>` | 复用 pool_restore 产物目录（含 pools-manifest.json + owner/repo.git）——**离线零下载落位**入口 |
| `--mirror-root <dir>` | 本地 mirror 池根（如 `/home/zeek.zhao/test/.repo-mirror`） |
| `--jobs N` | 并行落位线程（默认 4） |
| `--origin-urls <json>` | F-99c：origin→真源 URL 映射（落位后 `git remote add origin` 写死真源，幂等） |
| `--yes` | 非交互：桶更新询问默认 Y |
| `--fresh` | 强制重建，忽略 PoolState/HEAD 命中 |
| `--min-free-mb N` | 盘最低水位预检（默认 2048，不足 rc=9） |
| `--key / --decoder` | 加密桶 JWE 私钥与 ctd-decoder 路径 |
| installer `--mirror <base>` | 镜像站切换（等效 `GHCR_BASE`） |
| installer `--date <tag>` | 固定镜像日期 tag（空=稳定 tag） |

缓存命中与更新检测：apply 时按 entry sha256 查缓存（命中零网络）；远端桶 digest 与本地 PoolState 不一致时交互询问 `[Y/n]` 是否更新（`--yes` 默认更新、`--fresh` 无视状态强制重建）。

### 2.4 检出链路与【检出统计】解读（F-99n）

`checkout.sh` = `repo init`（manifests 来自 mirror 内 `manifests.git`）→ `repo sync` → **sync 后修复 alternates**（repo 自写指针为 `<mirror>/<name>.git.git/objects`，多拼 `.git` 是死指针；工具追加正确真身行 `<mirror>/<owner>/<name>/objects`，不删原行）→ 预置协商 refs（`projects/<path>.git/refs/mirror-seed/head`，fetch 协商把镜像提交当本地 have）→ 输出【检出统计】。

【检出统计】逐仓标记：
- `[本地对象]`：该仓 alternates 存在指向 mirror 的行**且目标目录真实存在**——对象命中本地镜像，sync 网络用量≈仅引用协商；
- `[网络回退]`：镜像缺该仓或指针未建——对象走 https。
- 自查命令：`cat .repo/project-objects/*/*.git.git/objects/info/alternates`（正确行应以 `/objects` 结尾且目录存在；repo 原生行带 `.git.git` 可忽略）。
- 开发分支：`repo start <branch> [--all]` 后正常 `git pull`；detached HEAD 是 manifest 钉 revision 的设计使然。
- 直连 GitHub 超时：设 `GIT_URL_PREFIX=CF`（反代）后重跑。

---

## 3. 交付复用：离线还原与交接约束

拿到产物（`.bucket-cache` + `pool-tools/` + `pool-restore.env` + 本文档）后：

1. **离线还原**：`pool_mirror.py --from-restore <pool_restore 产物目录> --mirror-root <落位根>` 零下载落位；或直接把旧落位根整体拷贝到新机，`checkout.sh` 照跑（file:// 本地清单镜像）。
2. **代码/工作区删除后重还原**：只要落位根（含 `.bucket-cache`）还在，`restore-run.sh`/installer 重跑即秒级复用；`.bucket-cache` 与 `pool-tools/` **必须保留，不得删除**（工具无自动清理路径，BDD 钉住）。
3. **磁盘占用统计**：`du -sh <落位根>`（池总体积）、`du -sh <落位根>/.bucket-cache`（缓存体积）、`ls <落位根>/<owner>/`（仓数）。
4. **手动清理**：仅 `rm -rf <落位根>/.bucket-cache`（会失去零网络能力，下次全量下载）；仓池清理用 `--fresh` 重建单仓/整桶。
5. **私有仓**：加密桶需管理者备份仓库的 `jwe.key`（`--key`/`POOL_KEY_DIR`）+ `GH_PAT`（`cred_ghcr_token`）；公开桶匿名即可。

### 3.1 常见问题（FAQ）

- **`docker image ls` 找不到下载的镜像**：**设计行为**。拉取走 registry HTTP API（token→manifest→blob，纯 HTTPS+urllib），不经过 docker daemon，不产生本地 docker 镜像/容器层；产物是裸 git 仓（`<落位根>/<owner>/<repo>.git`）与 `.bucket-cache` tar。
- **plain-layer.bin 46MiB「拉了但产物没体现」**：它是**明文仓主层 blob 的临时工作文件名**（`work/plain-layer.bin`），下载→`GUNZIP_LAYER`→sha256 对账→写缓存/落位后在 `finally` 中随临时目录删除。产物体现为 `.bucket-cache/<桶>/<sha32>.tar` + `<owner>/<repo>.git`（F-99o 实证：11/11 缓存 tar sha256 与桶清单 entry 全对账 OK；二次重跑 `桶缓存命中 4/7 仓（零网络下载）`）。
- **落位统计与磁盘对不上？** 口径：`落位 N=mirror-manifest 行数=.pool-bucket json landed 数=磁盘 <owner>/<repo>.git 个数`；`复用 0` 是首次还原的正常值（PoolState 无命中）。盘上多出的体积 = `.bucket-cache`（约等于清单预估总体积）。
- **apply 提示 skipped 但 verify missing？** `.pool-state.json`（snapshot digest 幂等标记）已记「已应用」而磁盘仓被手动删除所致；删除该文件重跑即可（F-99o 排查实录）。
- **manifests.git 拉取 FAIL**：多为直连 GitHub 超时，设 `GIT_URL_PREFIX=CF` 重跑。

## 4. 相关文档

- 操作手册：[GUIDE-main](../00-guide/GUIDE-main.md)（还原/检出日常步骤，§6 镜像与更新）
- 任务链：TSK-20261212-003（F-99 系列 v1.10）、LOG-20261214-001~003（F-99e 桶缓存透明化 / F-99n 检出本地命中 / F-99o 本文档三问取证）
