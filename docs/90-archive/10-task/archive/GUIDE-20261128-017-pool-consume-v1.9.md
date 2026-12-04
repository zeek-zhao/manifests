> **已归档 · 已被取代**：本文历史留档，内容已并入 M2 加密镜像一键还原手册·简版（GUIDE-20261204-005）。请优先阅读新版手册；本文件仅在追溯历史时使用。

# GUIDE-20261128-017-pool-consume-v1.9

| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261128-017-pool-consume-v1.9 |
| 版本 | v1.9（2026-12-04）：LFS 行口径修正（TSK-034 N2 方案 A 降级，纠正不存在的 --lfs 参数表述）；文件名/标题/编号三处版本归一。原 v1.8（2026-11-29）：4.5 零克隆快速安装章（M23）+D3 大仓独立镜像消费节（M20）；v1.7 版本号归一 |
| 编制 / 审核 | AI Agent (zeek.zhao) / 待用户审核 |
| 状态 | 生效中 |
| 适用 | manifests 组镜像池消费侧（DSN-20261128-017-v1.0） |

## 0. 消费套件（kit 镜像，推荐入口）

`ghcr.io/zeek-zhao/manifests:kit` 是离线消费的一体化套件（FROM scratch，四个文件）：

| 文件 | 作用 |
|---|---|
| `pool_restore.py` | 还原工具（纯标准库，Python 3.10+） |
| `ctd-decoder` | 解密器静态二进制（linux-amd64，imgcrypt v2.0.3） |
| `README.txt` | 离线速查（同本文档精简版） |
| `checksums.txt` | 完整性校验（`sha256sum -c`） |

**国内网络/完全离线场景**（连 manifests 仓库都无法访问时）：

```bash
# ①（有网机器，一次性）拉取并导出三个镜像为离线文件
docker pull ghcr.io/zeek-zhao/manifests:kit
docker pull ghcr.io/zeek-zhao/manifests:<组>-<YYYYMMDD>
docker pull ghcr.io/zeek-zhao/manifests:<组>-meta-<YYYYMMDD>
docker save ghcr.io/zeek-zhao/manifests:kit -o pool-kit.tar
docker save ghcr.io/zeek-zhao/manifests:<组>-<YYYYMMDD> -o pool-<组>.tar
docker save ghcr.io/zeek-zhao/manifests:<组>-meta-<YYYYMMDD> -o pool-<组>-meta.tar
# ②（U 盘/内网传输这三个 .tar 文件）
# ③（离线机器）导入
docker load -i pool-kit.tar && docker load -i pool-<组>.tar && docker load -i pool-<组>-meta.tar
```

此后所有步骤只依赖本地 docker 与（还原 private 仓时）一份 JWE 私钥。

## 0.1 消费全流程（每步命令与预期结果）

```bash
# 步骤 1：解包 kit 套件
docker pull ghcr.io/zeek-zhao/manifests:kit
docker create --name kit --entrypoint /bin/true ghcr.io/zeek-zhao/manifests:kit
docker cp kit:/kit ./pool-kit && docker rm kit
# 预期：./pool-kit/ 下有 pool_restore.py、ctd-decoder、README.txt、checksums.txt

# 步骤 2：完整性校验
cd pool-kit && sha256sum -c checksums.txt && cd ..
# 预期：四个文件全部输出 OK

# 步骤 3：拉取目标组镜像（离线场景已由 docker load 提供，跳过）
docker pull ghcr.io/zeek-zhao/manifests:smoke

# 步骤 4：还原 public 仓库（无需私钥）
GH_PAT=<可选> python3 pool-kit/pool_restore.py \
  --image ghcr.io/zeek-zhao/manifests:smoke \
  --meta  ghcr.io/zeek-zhao/manifests:smoke-meta \
  --repo CThreadPool \
  --decoder ./pool-kit/ctd-decoder --out restore/
# 预期：RESTORE_OK CThreadPool -> projects/<owner>/CThreadPool.git（HEAD_OK 与池清单 head 对账一致）

# 步骤 5：还原 private 仓库（需 JWE 私钥）
python3 pool-kit/pool_restore.py \
  --image ghcr.io/zeek-zhao/manifests:smoke \
  --meta  ghcr.io/zeek-zhao/manifests:smoke-meta \
  --repo database-sample \
  --key /path/to/jwe.key --decoder ./pool-kit/ctd-decoder --out restore/
# 预期：RESTORE_OK database-sample -> projects/<owner>/database-sample.git（HEAD_OK 与池清单 head 对账一致）
# 私钥误缺时预期：FATAL: 仓库 database-sample 位于加密层，还原需 --key <JWE 私钥>

# 步骤 6：核对产物（M33 新布局：projects/<origin>.git 裸仓）
ls restore/projects/<owner>/   # 预期：各 <仓库>.git 裸仓目录
git -C restore/projects/<owner>/<仓库>.git rev-parse HEAD   # 预期：与池清单 head 一致（HEAD_OK）
cat restore/pools-manifest.json   # 工具自动落盘，供二次对账
```

**实测矩阵**（run-27/smoke 组，2026-11-29）：6/6 对账一致——public 2 仓（product-sample、CThreadPool）无 key 匿名路径；private 4 仓（standard-version、database-sample、docker-sample、vue-sample）带 key 解密；缺 key 保护文案验证。

## 1. 你将得到什么

每个 topic 组一个公开 OCI 镜像（ghcr.io/zeek-zhao/manifests:<组名>-<日期>（固定 tag :<组名> 自动跟随））：

- **public 仓库**：明文层，`docker pull` 后解包即得（`projects/<origin>.git`，bare 裸仓）；
- **private 仓库**：imgcrypt(JWE) 加密层，任何人可拉到**密文**，持私钥者用 `tools/pool_restore.py` 还原；
- **-meta 镜像**（同名 tag + `-meta`）：明文小镜像，只含解密 payload（公钥参数+摘要，无机密），还原工具自动取用。

镜像内布局（M33 新布局，每仓一层，层内路径统一——与线上 manifest 语义 path 完全一致）：

```
projects/<origin>.git          # bare 裸仓（origin 如 zeek-zhao/CThreadPool.git）
projects/pools-manifest.json   # 条目：name/layer_index/encrypted/sha256/head
```

## 2. 前提准备（一次性）

| 项 | 说明 |
|---|---|
| ctd-decoder | containerd 解密工具（imgcrypt v2.0.3 `cmd/ctd-decoder` 编译产物；无 release 二进制，可用 go 构建或向管理员索取） |
| JWE 私钥 | 与构建公钥（仓库 `keys/jwe.pub`）配对的私钥，本机存放 `.secrets/jwe-pool.key`（600） |
| Python 3.10+ | 仅标准库 |
| token（可选） | 镜像公开后匿名可拉；若镜像仍为 private，导出 `GH_PAT` |

## 3. 还原命令

### 3.1 还原 private 仓库（加密层）

```bash
python3 tools/pool_restore.py \
  --image ghcr.io/zeek-zhao/manifests:app \
  --meta  ghcr.io/zeek-zhao/manifests:app-meta \
  --repo kuaidian \
  --key ~/.secrets/jwe-pool.key \
  --decoder ./ctd-decoder \
  --out restore/
# 成功输出：RESTORE_OK kuaidian -> projects/<owner>/kuaidian.git（HEAD_OK 与池清单 head 对账一致）
```

### 3.2 还原 public 仓库（明文层）

```bash
docker pull ghcr.io/zeek-zhao/manifests:app
docker create --name t ghcr.io/zeek-zhao/manifests:app
docker cp t:projects/zeek-zhao/WorthTrack.git .   # 新布局：镜像层内为 projects/<origin>.git 裸仓
docker rm t
```

（或直接 `pool_restore.py`——public 层不加密，工具同样按 sha256 对账输出。）

### 3.3 批量还原

对 `pools-manifest.json` 中目标条目循环调用 3.1（`--repo` 换名即可；工具每次独立对账）。

## 3.5 仓库本体落位（git-mirror 布局，M15 起）

池内容自 run-31 起为 **git mirror 裸仓本体**（tar 内为 `./HEAD ./objects ./refs ./config` 等，pools-manifest `format: "git-mirror"`）。除"还原为 tar"外，可直接落位为可用裸仓，供 `repo`/`git clone file://` 离线使用：

```bash
# 落位命令（kit 解包目录内执行；pool_mirror.py 随 kit 分发）
python3 pool_mirror.py --image <池镜像:tag> --meta <池镜像:tag-meta> \
  --repo database-sample --key jwe.key --decoder ctd-decoder \
  --mirror-root ./mirror           # 分组布局 ./mirror/<组>/<仓>.git
  # 加 --flat                      # 平铺布局 ./mirror/<仓>.git
  # 加 --all                       # 全部落位（替代多次 --repo）

# 全部落位 + 生成 repo manifest（fetch 指向本地路径，可自定义）
python3 pool_mirror.py --image <池镜像:tag> --meta <池镜像:tag-meta> --all \
  --key jwe.key --decoder ctd-decoder --mirror-root ./mirror --flat \
  --fetch-base file:///data/mirror/
# 预期：逐仓打印 MIRROR_OK <仓> -> ./mirror/<仓>.git；
#       生成 mirror-manifest.txt（仓<TAB>路径<TAB>HEAD 三列）与 pool-manifest.xml

# repo 消费（离线）：
repo init -u ./mirror/pool-manifest.xml && repo sync --local-only
# 预期：各工程从 file:// 落位路径拉取，revision 与 mirror-manifest.txt 一致

# 单仓 git 消费：
git clone file://$(pwd)/mirror/<仓>.git
```

落位校验：`pool_mirror` 自动 `git rev-parse HEAD` 与池清单 `head` 字段比对（不一致拒绝落位），mirror 侧无需再手工校验哈希。sha256 对账在下载/解密阶段已内置。

### 3.6 大仓独立镜像（D3，浅仓）

超过 500MB 的仓库不进组池，按 `config/config.yaml` 的 `lists.big_repos` 单独构建为
`manifests:<组>-<仓>-big[-<YYYYMMDD>]`（如 `manifests:robot-apollo-big`）。

浅仓语义：仅含 default 分支当前版本（depth-1 单分支），**无历史、无其他分支**；
仓库本体格式与组池一致（git-mirror 裸仓），还原/落位工具完全相同，
只是镜像内没有加密层（当前白名单仓均为 public），因此无需 --key/--decoder/--meta：

    python3 pool_mirror.py --image ghcr.io/zeek-zhao/manifests:robot-apollo-big \
      --repo apollo --mirror-root ~/mirror
    预期：MIRROR_OK apollo -> ~/mirror/robot/apollo.git（manifest 标注 shallow:true）

## 4. 安全须知

1. **密文公开 ≠ 明文公开**：加密层可被任何人下载，但没有 JWE 私钥无法解开（RFC 5652/JWE，RSA-2048）；私钥一旦泄漏，42 个私有仓的快照全部暴露——按最高等级保管（`.secrets/` 600，不落日志、不入库、不进聊天）；
2. 私钥轮换 = 全量重推（轮换前与 OWNER 确认）；
3. `pools-manifest.json` 与 `-meta` 镜像公开无害（只有公钥参数与摘要）；
4. 还原产物含完整 git 快照，还原后按原仓库的密级管理，勿再分发。

## 4.5 零克隆快速安装（pool-installer.sh，M23）

不克隆 manifests 仓库，一条命令完成拉取/解包/列仓/还原：

```bash
# 只看清单（不还原）
curl -fsSL https://raw.githubusercontent.com/zeek-zhao/manifests/image-pool-ghcr/tools/pool-installer.sh | bash -s -- --list-only

# 完整安装（交互选择组与仓库；仓库勾选回车=全选）
curl -fsSL https://raw.githubusercontent.com/zeek-zhao/manifests/image-pool-ghcr/tools/pool-installer.sh | bash
```

交互要点与预期行为：
1. 环境自检：docker/curl/git/python3 缺失即提示（git 仅落位需要）；
2. 代理探测：ghcr.io 直连失败时弹出候选菜单（ghcr.nju.edu.cn / docker.m.daocloud.io / ghfast.top / docker.1ms.run，与 `config/config.yaml` 的 `lists.proxy_candidates` 同源）。**实测结论（诚实标注）**：API 直拉通道对 ghcr 代理站为"尽力而为"（daocloud ghcr 域（ghcr.m.daocloud.io）对本项目镜像当前回源 500、nju 不支持 owner 路径），**直连为首选**；代理菜单保留作尝试入口，亦可 `GHCR_BASE=https://<mirror>` 显式指定（token realm 自动发现已支持）；
3. 动态列仓：`pool_restore.py --list` 输出组/仓/用途/加密标记（用途=构建时 manifest `purpose` 字段，旧构建显示"（用途未登记）"）；
4. 勾选：回车=全选"我的仓库"（zeek-zhao 命名空间）；支持 `1,3-5` 选段；
5. 密钥：加密仓提示密钥来源=**管理者的备份仓库**（带外获取 jwe.key 后置于 pool-tools/ 目录）；
6. 还原+落位：完成后询问是否落位裸仓（`pool_mirror --flat`，file:// 可被 repo/git clone 使用）。

升级：镜像与 kit 均为 `latest` 浮动 tag（最新功能保证）；重跑安装器加 `--force` 即更新。

## 5. 已知限制（与 DSN 风险表对应）

| 限制 | 说明 | 状态 |
|---|---|---|
| F-19 | containerd pull 自动解密管线 payload TypeUrl 为空，`ctr images pull` 的 unpack 路径不可用 | 消费侧统一走 `pool_restore.py`（ctd-decoder 手动路径，实测双样本 PASS）；待 containerd/imgcrypt 版本对齐后可复评 |
| F-20 | user-owned 包可见性无 API，公开化需 UI（Settings→Packages→Change visibility→Public） | 待 OWNER UI 操作 |
| 超大仓 | >500MB（apollo、qtkaifajingyan）不入组镜像（D3 决策），按需单独构建 | 待需求 |

## 6. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-11-28 | 首版（A8 治理，随 image-pool-ghcr 分支交付） |
| v1.1 | 2026-11-29 | 占位符表述规范化，状态更新 |
| v1.2 | 2026-11-29 | 离线消费工作流重写（kit 套件为主线）；smoke 组 6 仓实测矩阵；public 明文还原免 key |
| v1.3 | 2026-11-29 | 新增「3.5 仓库本体落位」：git-mirror 布局 + pool_mirror 落位/repo XML 工作流（M15） |
| v1.7 | 2026-11-29 | 版本号归一
| v1.8 | 2026-11-29 | 新增「4.5 零克隆快速安装」：pool-installer.sh 六步交互、GHCR_BASE+realm 通道、密钥来源提示、落位询问（M23） |（v1.3 后文件名已递进至 v1.6 但头/变更记录未同步——治理漂移修正）；新增「3.6 大仓独立镜像（D3 浅仓）」：big 镜像消费方式与 shallow 语义（M20） |
| v1.9 | 2026-12-04 | LFS 行口径修正（TSK-034 N2 方案 A）：明确「仅指针随池，不含对象」，-lfs 镜像与 --lfs 回填（该参数并不存在）改为预留能力表述；文件名同步递增至 v1.9（本轮归一） |
## 可用镜像清单（与 kit 内 README 一致，M19）

- 镜像池唯一包：`ghcr.io/zeek-zhao/manifests`（tag = `<组>` 固定 + `<组>-<YYYYMMDD>` 日期 + `<组>-meta*` 载荷 + `kit` 套件）。
- 组全集（15 组，M19 起全量）：ai app blog devops esp linux log openharmony qt raspberrypi rk robot smoke tools vue。
  查询方式：①kit 内 README「可用镜像清单」节（构建时自 ghcr 实时生成）；②`curl https://ghcr.io/v2/zeek-zhao/manifests/tags/list`（需 token 交换）；③还原/落位后读 `pools-manifest.json`（各组内仓清单）。
- LFS 内容：**仅指针随池，不含对象**（TSK-034 N2 方案 A 降级）。`manifests:<组>-<仓>-lfs` 对象镜像与 `pool_restore.py --lfs` 回填为**预留能力**（构建侧 stage_lfs 未接入调度，当前不产出；消费侧白名单对账逻辑已就绪，空白名单自动跳过）。规划见 DSN-20261129-001；白名单 `config/config.yaml` 的 `lists.lfs_repos`。
