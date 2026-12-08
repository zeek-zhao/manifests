# GUIDE-20261204-008-key-lifecycle-v1.8

| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261204-008-key-lifecycle-v1.8 |
| 版本 | v1.8（2026-12-04）：交互收敛与手册清理——解码器提取走 kit_pull.py（registry API），去除容器相关字样。原 v1.7：密钥/数据路径迁入 config/；v1.6：更名 key-lifecycle，场景 A/B/C 迁至 M3/M2 手册，聚焦密钥生命周期与运维排障；v1.5：GitHub 凭证变量说明节（TSK-034 N8）/ locked.xml 双层锁留档（N7）；v1.4：密钥备份与恢复演练（H1）；v1.2：git-mirror 布局与 pool_mirror（M15） |
| 编制 / 审核 | AI Agent (zeek.zhao) / 待用户审核 |
| 状态 | 生效中 |
| 适用 | manifests 仓库组镜像池全流程（使用者 / 管理者操作手册；分支 image-pool-ghcr 为历史口径，该分支已合入 main 并删除） |
| 关联 | DSN-20261128-017（方案）、GUIDE-20261204-005（M2 加密还原速查）、DSN-20261129-001（LFS 规划，暂缓实施） |


## 0-. 密钥全生命周期（管理者视角，逐步命令与预期）

| 环节 | 命令 / 操作 | 预期结果 |
|---|---|---|
| 生成 | `openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out /home/jenkins/zeek_work/.secrets/jwe.key && openssl pkey -in .secrets/jwe.key -pubout -out config/keys/jwe.pub` | 私钥 PKCS8（600）；公钥 SPKI（可公开入库） |
| 存放 | 私钥仅存工作区 `.secrets/`（权限 600）；提交前 `git status` 确认 `.secrets` 不在跟踪 | `ls -l .secrets/jwe.key` = `-rw-------` |
| 公钥入库 | `git add config/keys/jwe.pub && git commit -m "feat(pool): JWE 公钥入册" && git push` | CI 加密只读仓库内公钥，私钥永不进 CI/secret |
| 分发 | 带外渠道（加密压缩+另通道告知口令）交授权消费者；台账记录分发对象/日期 | 消费者 `.secrets/jwe.key`（600）与公钥配对可用（对账一致即验证） |
| 验证配对 | 消费者对任意 private 仓跑还原（consume 手册步骤 5） | `RESTORE_OK … sha256 … 对账一致` |
| 轮换 | ①生成新对（新文件名 jwe-v2.key/jwe-v2.pub）②公钥替换入库+推 CI 重建组镜像（新 tag 层用新钥）③新旧私钥并存窗口：旧 tag 用旧钥解、新 tag 用新钥解④通知消费者换钥⑤旧私钥冷存归档后销毁 | 新 tag 解密用新钥通过；旧钥从工作区移除（`.secrets/jwe.key.old` 归档或删除） |
| 泄漏处置 | 视同全量重推：立即轮换（上一步骤）+评估泄漏窗口内被下载的镜像，必要时组镜像下架（ghcr 包 settings） | 新私钥仅新分发名单持有 |

注意：轮换=新 tag 全量重推（旧 tag 仍绑旧公钥 annotations），不改动已发布 tag。

### GitHub 凭证变量说明（TSK-034 N8：两套变量名，语义不同勿混用）

| 变量 | 用途 | 使用方 |
|---|---|---|
| `GH_PAT` | ghcr 镜像拉取/推送/清理（registry token 交换、basic auth、packages API 删除） | pool_build、pool_restore、pool-installer.sh、group-pool.yml |
| `GH_TOKEN` / `GITHUB_TOKEN` | GitHub REST API（仓库清单 autofill、自同步、统计） | autofill_repos、sync_self_repos、stats_report |

两者均为 PAT，但权限集不同（ghcr write:packages vs repo 读）；配错变量时症状为 401/403 且报错域不同（ghcr.io vs api.github.com）。

### 密钥备份与恢复演练（审计 H1，季度一次）
私钥单点=全部 private 池永久不可解（密文公开可下载）。备份至少 2 份离线介质并按季演练：

```bash
# 1. 备份（演练用宿主副本模拟；真实备份=离线 U 盘/密码管理器附件，登记台账）
mkdir -p /tmp/key-bak && cp /home/jenkins/zeek_work/.secrets/jwe.key /tmp/key-bak/jwe.key
chmod 600 /tmp/key-bak/jwe.key
sha256sum /home/jenkins/zeek_work/.secrets/jwe.key /tmp/key-bak/jwe.key   # 预期：两行哈希一致

# 2. 提取消费侧解码器（kit 镜像自带，无需编译；经 registry API 解包）
python3 tools/consume/kit_pull.py ghcr.io/zeek-zhao/manifests:kit /tmp/kit && cp /tmp/kit/ctd-decoder /tmp/ctd-decoder

# 3. 用备份副本还原一仓（--meta 为载荷镜像 tag，必填——演练实测抓出）（预期输出含「对账一致」）
python3 tools/pool_restore.py --image manifests:smoke --meta manifests:smoke-meta --repo vue-sample \
  --key /tmp/key-bak/jwe.key --decoder /tmp/ctd-decoder --out /tmp/restore-drill

# 4. 清理演练产物；将真实离线介质备份登记台账（介质/位置/日期/经手人）
rm -rf /tmp/key-bak /tmp/restore-drill /tmp/ctd-decoder
```


## 0--. 消费套件（kit）构建与维护

- workflow：`.github/workflows/consumer-kit.yml`（push 到自身/pool_restore.py 触发；dispatch 可手动）。
- 产物：`ghcr.io/zeek-zhao/manifests:kit`（pool_restore.py+ctd-decoder 静态二进制+README+checksums.txt；构建后回拉校验 KIT_VERIFY_OK）。
- 更新语义：`tools/consume/pool_restore.py` 每次变更合入即自动重建 latest；消费者重跑 `kit_pull.py` 拉新 kit 即升级（checksums 变化属预期）。
- 冒烟组 `smoke`（6 仓 ≤10MB，2 public+4 private）专为消费链路演练而设：`config/config.yaml` 的 `lists.groups` 含 smoke，每次改动还原工具后建议跑一轮全流程（consume 手册 §0.1）。

## 0. 体系总览

> **说明（v1.6）**：原「场景 A 修改清单 / 场景 B 触发同步 / 场景 C 产物还原」已分别迁至 [Excel 到清单的更新流程](../../00-guide/GUIDE-excel-to-manifest.md) 与 [一键还原使用指南](../../00-guide/GUIDE-restore-oneclick.md)（原 M3/M2 手册已归档并由现行活跃手册取代）；本文聚焦**密钥全生命周期、kit 维护与运维排障**（key-lifecycle）。

**一句话**：`manifests` 仓库（Excel 清单=事实源）驱动 GitHub Actions（`group-pool.yml`）把仓库按 topic 组打包成公开 OCI 镜像推到 ghcr.io；public 仓库层明文、private 仓库层 JWE 加密；持私钥者在本地一键解密还原。

**参与方与职责**：

| 角色 | 职责 | 需要手动做的事 |
|---|---|---|
| OWNER（管理者） | 清单裁决、密钥持有与分发、触发策略 | 改 Excel 清单、分发私钥、（可选）手动触发、包公开化 UI |
| CI（GitHub Actions） | 拉取/打包/加密/红线校验/推送/对账/清理 | —— 全自动，无需操作 |
| 使用者 | 拉取镜像、解密还原 | 准备 ctd-decoder 与私钥，跑还原命令 |

**两仓联动（详见场景 G）**：`manifests` 仓库决定"打什么"，`ghcr.io/zeek-zhao/manifests`（单一镜像，tag 区分类型与日期）承载"打好的包"；两者以 `pools-manifest.json`（随镜像分发）对账。

**当前状态（2026-11-29）**：试点三组 `app`（4 仓）/ `qt`（3 仓）/ `robot`（19 仓）全绿，最新产物 tag `run-26`；>500MB 大仓（apollo、qtkaifajingyan）按决策不入组池；LFS 内容暂以指针语义入池（规划见 DSN-20261129-001）。

## 4. 场景 D：密钥管理

### D1 生成（一次性，已完成）

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out .secrets/jwe-pool.key     # PKCS#8 私钥
openssl pkey -in .secrets/jwe-pool.key -pubout -out config/keys/jwe.pub                            # SPKI 公钥
chmod 600 .secrets/jwe-pool.key
```
当前密钥对已生成并在用：公钥入库 `config/keys/jwe.pub`，私钥仅存本机 `.secrets/`。

### D2 存放

| 密钥 | 存放位置 | 谁持有 |
|---|---|---|
| JWE 公钥 | 仓库 `config/keys/jwe.pub`（公开无妨） | 所有人 |
| JWE 私钥 | `.secrets/`（600），**不入库、不进日志/聊天/CI** | OWNER 与获授权使用者 |
| GH_PAT | GitHub 仓库 **Secrets**（`MIRROR_SCAN_TOKEN` 同源管理；绝不可放 Variables——public 仓库 Variables 任何人可读） | GitHub 平台 |

### D3 分发（=授权）

- 私钥只走**离线通道**（当面/加密文件传输），收到方自检 `openssl pkey -in jwe.key -noout && chmod 600 jwe.key`；
- 分发即授权：给谁私钥，谁就能还原全部 42 个 private 仓快照——按人授权，登记在案。

### D4 轮换（私钥疑似泄漏或定期）

1. **【手动】** 按新 D1 生成新密钥对；新公钥替换 `config/keys/jwe.pub` 提交（push 会自动触发全组重建）。
2. **【自动】** CI 用新公钥重新加密推送，新 tag 即新密钥产物。
3. **【手动】** 通知全部持有者换发新私钥；旧镜像 tag（旧密钥加密）删除；旧私钥销毁记 LOG。
- 成本提示：轮换=全量重推（三组约数分钟）+全部持有者换钥；无泄漏场景建议年度轮换。

### D5 泄漏应急

立即执行 D4，并：确认泄漏范围（谁/多久）→ LOG 记录 → 评估是否需要审计还原产物扩散面。

## 5. 场景 E：加密解密方案详述

| 项 | 内容 |
|---|---|
| 加密对象 | **镜像内的 private 仓库层**（粒度=每仓一层；判定依据=快照「仓库属性」列） |
| 技术体系 | OCI 镜像层加密（containerd imgcrypt v2.0.3 / ocicrypt） |
| 算法 | 信封加密：内容层 AES-256-GCM/CTR，层密钥经 **JWE（RSA-OAEP-256，RSA-2048）** 封装给公钥持有者；加密层 mediaType 带 `+encrypted` 后缀，密钥参数存于层 annotation `org.opencontainers.image.enc.keys.jwe` |
| 工具 | 加密 `ctr-enc images encrypt --layer <n> --recipient jwe:config/keys/jwe.pub`；解密 `ctd-decoder`（payload 走 fd3，由 `tools/pool-tools/genpayload-ci` 生成） |
| 密钥来源 | 构建 CI **只用公钥**（私钥永不上 CI）；消费侧用管理员分发的私钥 |
| 红线 | private 层未加密即拒绝推送（CI 红线自检）；明文 ctx 不出构建机；clone 即删 |

**解密全流程（pool_restore.py 已封装）**：
① 拉镜像 manifest → ② 按 `pools-manifest.json` 找目标仓层 → ③ 拉 `-meta` 镜像取该层解密 payload（.bin）→ ④ `ctd-decoder --decryption-keys-path <私钥目录>` 解出层 tar → ⑤ sha256 对账后落盘。

> 已知限制 F-19：containerd `ctr images pull` 的自动解密路径当前有 payload 兼容缺陷，统一走上述 ctd-decoder 手动路径（实测全部样本 PASS）。

## 6. 场景 F：手动操作 vs 自动化清单

| 环节 | 谁做 | 操作 |
|---|---|---|
| 修改仓库清单/属性 | **手动** | Excel 改后推 main（A1/A2） |
| 快照重建与校验 | 自动 | excel-sync 工作流 |
| 新增组 | **手动** | 改 `config/config.yaml` 的 `lists.groups` 推送（A3） |
| 触发组构建 | 自动为主 | push 命中 paths 即跑；手动 dispatch 可选（合 main 后） |
| fetch/打包/加密/红线/推送/meta/对账/清理 | **自动** | group-pool.yml 全链（含失败降级跳过与 skipped 留痕） |
| 产物下载与解密 | **手动** | 场景 C 命令 |
| 包公开化（首次） | **手动** | GitHub UI：Packages→对应包→Change visibility→Public（user 包无 API，F-20；已执行完毕） |
| 私钥生成/分发/轮换 | **手动** | 场景 D |
| 密钥进入 CI | 自动 | 公钥随仓库走；CI 无需私钥 |

## 7. 场景 G：两仓联动机制（manifests ↔ ghcr）

**关联链**：`config/data/manifests.xlsx`（事实源）→excel-sync→`config/data/manifests-excel-snapshot.json`（机器可读清单，含仓库属性/groups）→`config/config.yaml` 的 `lists.groups`（选组）→`group-pool.yml` run→**ghcr 包** `manifests`（tag=<类型>-<YYYYMMDD> 日期版 + <类型> 固定 tag 随最新同步；回滚=拉旧日期 tag）。

**同步语义**：每次 run 对该组**全量重建**（取各仓当次 HEAD 快照），非增量；清单变更在下次 run 生效。

**对账三查**（任一不符即差异，按场景 B2 处理）：
1. **加密对账**：ghcr manifest 各层 annotation（`enc.keys.jwe`）↔ `pools-manifest.json repos[].encrypted`——CI 的 pool_scan 门禁每次 run 强制（不一致直接构建失败）；
2. **内容对账**：层内 tar sha256 ↔ manifest `repos[].sha256`——消费侧 `pool_restore.py` 每次还原自动执行；
3. **覆盖对账**：组内仓清单 ↔ snapshot `groups` 列 + `skipped` 列表——镜像随附 manifest 可见"哪些仓在池里、哪些被跳过及原因"。

## 8. 故障排查

| 现象 | 原因 | 处置 |
|---|---|---|
| pool_restore 报 401 | 包仍为 private（匿名） | 导出 GH_PAT 或请 OWNER UI 公开化 |
| 红线步骤失败 | private 层加密校验未过 | 属保护性拦截，查 encrypt 步骤日志，勿绕过 |
| fetch 步骤出现"降级跳过" | 上游 LFS 404/网络断流 | 接受（skipped 留痕）或修复上游后重跑 |
| archive 128 | LFS clean filter（已在 CI 修复） | 确认工具版本含 `-c filter.lfs.*` bypass |
| 解密报 payload 错误 | F-19，勿用 `ctr pull` 解密路径 | 统一 pool_restore.py |

## 9. 附录：命令速查与当前状态

```bash
# 触发（合 main 后）：gh workflow run group-pool.yml --ref main -f groups=app -f tag=
# 还原 private / 取明文：见 M2 加密还原手册；对账：pool_restore 自动输出
# 密钥轮换：见 D4
```

当前产物：`run-26`（app/qt/robot）与 `run-31（全量四组后更新至最新 tag；布局自 run-31 起为 git-mirror）`（smoke 冒烟组 6 仓）+ 各组 `-meta`；app 包 public 匿名可拉，其余包待 OWNER UI 公开化（F-20）；扩展组/LFS 内容池规划见 DSN-20261129-001。

## 池内容布局（git-mirror，M15 起）

- 池内 tar = git mirror 裸仓本体（pools-manifest `format: "git-mirror"`，repos[] 含 `head` 字段）；
- 消费侧 `pool_mirror.py`（随 consumer-kit 分发）直接落位裸仓并生成 `mirror-manifest.txt` / `pool-manifest.xml`（`--fetch-base` 自定义 remote fetch）；
- D3 大仓（>500MB）仍不入池，另行按需构建；
- 旧 HEAD 快照布局（run-30 及之前）由 pool_restore 还原为 tar 后手工 `git init` 导入，仍兼容。

## 6. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-11-29 | 首版：A~G 全场景操作手册（清单/触发/还原/密钥/加密解密/联动对账） |
| v1.1 | 2026-11-29 | 密钥全生命周期（生成/存放/分发/轮换/泄漏处置）；kit 构建维护；smoke 冒烟组 |
| v1.2 | 2026-11-29 | git-mirror 布局与 pool_mirror 落位工具（M15） |
| v1.3 | 2026-11-29 | 单一 manifests 镜像+类型+日期双 tag 体系（M17）；旧 manifests-pool-* 五包删除 |
| v1.4 | 2026-11-29 | 密钥备份与恢复演练小节（审计 H1）；变更表漂移修正（本表补记 v1.2/v1.3） |
| v1.5 | 2026-12-04 | GitHub 凭证变量说明节（TSK-034 N8：GH_PAT vs GH_TOKEN/GITHUB_TOKEN）；locked.xml 双层锁留档（N7）；文件名同步递增至 v1.5（本轮归一） |
| v1.6 | 2026-12-04 | 更名 key-lifecycle：场景 A/B/C 迁至 M3/M2 手册，本文聚焦密钥生命周期与运维排障 |
| v1.7 | 2026-12-04 | 公钥/数据路径迁入 config/（config/keys、config/data），解码器提取与 kit 解包改走 kit_pull.py（registry API） |
| v1.8 | 2026-12-04 | 交互收敛与手册清理：解码器提取走 kit_pull.py（registry API），去除容器相关字样 |
