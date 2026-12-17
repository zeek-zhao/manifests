# 工具速查（REF-tools-guide，F-106）

| 文档属性 | 内容 |
|---|---|
| 编号 | REF-tools-guide |
| 版本 | v1.0 |
| 日期 | 2026-12-18 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 生效中 |

工具级参考（参数/依赖/坑）；操作流程主线见 GUIDE-main。分支 refactor/docker-v3 的 docker 链设计细节见 `REF-20261214-002`。

## 1. 打包侧（维护者）

| 脚本 | 用途 | 关键参数 | 依赖与坑 |
|---|---|---|---|
| `tools/ci/build-base.sh` | 构建/推送 base 镜像（哈希一致自动 SKIP） | 无（ENV REPO_URL 可选清华源兜底） | 需 docker 登录 ghcr；annotation 前 12 位比对 |
| `tools/docker/pool-pack.sh <组>` | 组镜像打包：repo sync --mirror → tar → age 加密 → docker build/push → tag 清理 → digest 记账 | `--push`；组名任意；`*-test` 组自动用 demo 公钥（.secrets/pool-mirror.pub），其余组用 `config/keys/pool-real.pub`；私钥 `POOL_MIRROR_AGE_KEY` 挂 `/opt/keys/` | pool-real 私钥线下保管（默认占位 `/home/…/.secrets/pool-real.key`）；digest 写仓根 `pool-digests.txt`（gitignore，勿提交） |
| `tools/docker/pack-all.sh [组...]` | 12 组全量一键（默认 public/private/tools/log/base/linux/firefly-linux/apollo/QT/Robotics/UI/100askTeam） | `--exclude 组`、`--no-push`；单组失败不中断，末尾汇总 | CI 手动 dispatch `groups=all,逗号分隔` 同逻辑 |
| `tools/docker/pool-tag-cleanup.sh <组>` | 旧版本 tag 清理（浮标+最新 1 个时间戳保留） | 默认 dry-run；`--apply` 真删 | 钉住浮标的 version 不删 |

## 2. 消费侧（用户）

| 脚本 | 用途 | 关键参数 | 依赖与坑 |
|---|---|---|---|
| `tools/consume/pool-installer.sh` | 旧桶链一键安装（选组/还原/检出器生成） | `-g/--group` 累积、`--configure-only`、`--fresh`、`--force`、`--offline`、`--registry-base`、`--date`、`--list-only`、`--dry-run` | 交互菜单 GHCR 源编号制；工具包由 ghcr `:kit` 解包（consume 改动需 CI 重建 :kit 才达终端） |
| `tools/consume/pool-unpack.sh <组> <目录>` | v3 链解包落位（拉镜像→digest 比对→容器内解密解包→LEDGER 记账） | `-k 私钥`、`--tag`、`--registry-base`、`--yes`；tty 有新版询问 [Y/n] | 进程身份=宿主 uid:gid 直通（`--user`+sock 组+`HOME=/tmp`）；挂载路径字面一致 |
| `tools/docker/gen-checkout.sh` | 生成检出器 checkout.sh（守护+LEDGER 展示+统计） | `-m <manifests> -g <组> --reference <repos> -o <目录>` | checkout.sh 放哪检出就在哪（工作区=脚本所在目录） |
| `tools/docker/demo-entry.sh` | 容器内 demo 一键 6 步（拉/取/解密/落位/检出/验证） | `DEMO_GROUP`、`DEMO_FROM_STEP`、`DEMO_SKIP_VERSION_CHECK` | 镜像内置 demo 私钥仅测试链路；产物属主=直通 uid |
| `tools/docker/checkout.sh`（包内自带） | 检出：守护→repo init+sync→自动切分支→幂等 | `GROUP=<组>`；`CHECKOUT_FRESH=1` 覆盖他组 | 换组检出被拒（CONFLICT exit 5）；【检出统计】逐仓 [本地对象]/[网络回退] |
| `tools/consume/mirror-sync.sh <mirror根>` | 镜像层/裸镜像增量同步与校验（唯一正式同步入口） | `--repos-only`、`--images-only`、`--groups`、`--stats` | 报告 `pool-sync-report.txt`；installer 仅 7 天未同步提醒不代跑 |
| `tools/consume/github-proxy-config.sh` | GitHub 全局 insteadOf 代理五域 | `set <主机> <key>`、`status`、`unset` | key 不落盘不回显明文 |
| `tools/docker/run-tests.sh` | E2E 全链自检（CI 与本地同一入口，51 断言） | 无 | 需 docker；age 密钥构建期内置 |

## 3. 身份与路径约定（F-106 起）

- 容器进程一律 `--user "$(id -u):$(id -g)"` + `--group-add "$(stat -c %g /var/run/docker.sock)"`，非 root、无 chown；镜像预置 `HOME=/tmp` 可写。
- 挂载路径字面一致：`-v "$DIR:$DIR" -w "$DIR"`（`/pd`、`/ws`、`CHECKOUT_WS` 已退役）。
- 落位台账 `<落位根>/pool-landing.json`：groups→{tag,digest,last_at,repos}，幂等合并；checkout.sh 读它展示已落位组。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-18 | 首版：打包/消费两侧工具参数表 + F-106 身份路径约定 |
