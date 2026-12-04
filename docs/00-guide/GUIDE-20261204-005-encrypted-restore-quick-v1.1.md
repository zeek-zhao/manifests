| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261204-005（M2） |
| 版本 | v1.1 |
| 日期 | 2026-12-04 |
| 编制 | AI Agent (zeek.zhao) |
| 状态 | 生效中（取代 GUIDE-20261128-017-pool-consume 的一键入口；其离线传输/kit 完整性细节见本文 §5 附录） |

# M2 · 加密镜像一键还原手册（简版）

面向**离线/受限网络**使用者：用一键脚本从 ghcr 镜像还原代码到本地。只讲入口命令、参数与产物，不展开构建/加密内部原理。

> 能正常访问 GitHub、走标准 `repo` 流程的读者，请看 [M1 常规 repo 下载与同步](GUIDE-20261204-004-repo-download-sync-v1.0.md)。

## 1. 一句话流程

`bash pool-installer.sh`（一键脚本，经 registry API 拉 kit）→ 得到 `projects/<origin>.git` 裸仓 + 本地 mirror + repo XML。消费侧全程**无需 docker**。

## 2. 前提（一次性）

- 有网机器：curl + python3（git 仅落位裸仓时需要）；消费侧不依赖 docker。
- 还原 **private 仓**才需要 JWE 私钥（`jwe.key`）；公开仓无需任何密钥。
- **还原/拉镜像默认不需要 GitHub PAT**：镜像包匿名可拉，私有仓内容已加密、只需 JWE 私钥解加密层。PAT 只在本地 mirror 后要更新/回推私有仓代码时才需要。

## 3. 一键脚本入口

```bash
# 拉取消费套件（kit，含 pool-installer.sh / kit_pull.py / pool_restore.py / pool_mirror.py / ctd-decoder）
# 用 kit_pull.py 经 registry HTTP API 解包（curl/python3 即可，无需 docker）
python3 kit_pull.py ghcr.io/zeek-zhao/manifests:kit ./pool-kit
cd pool-kit && sha256sum -c checksums.txt

# 一键交互脚本：自动探测代理、列组列仓、勾选、还原、落位（内部同样走 registry API）
bash pool-installer.sh
```

> 若拿不到 `kit_pull.py`（首次引导）：直接下载 `pool-installer.sh` 运行即可，脚本内嵌自包含的 registry API 解包逻辑完成首次 bootstrap，全程不依赖 docker。

脚本交互流程：环境自检 → 代理探测（ghcr.io 直连失败弹候选菜单）→ 动态列仓（`pool_restore.py --list`）→ 勾选仓库（回车全选；支持 `1,3-5` 选段）→ 还原 → 落位。

## 4. 参数与配置（真实参数）

以下参数取自脚本 argparse 实测（`pool-installer.sh` v1.2 / `pool_restore.py` / `pool_mirror.py`）；集中配置见 [M4](GUIDE-20261204-007-config-reference-v1.0.md)。

**一键脚本 `pool-installer.sh`**

| 参数 | 作用 | 默认 |
|---|---|---|
| `--group <g>` | 目标组（非交互 `--yes` 必填） | 交互选择 |
| `--repos <a,b>` | 勾选仓库子集 | 交互勾选 / 全选 |
| `--key-dir <dir>` | JWE 私钥目录或文件路径（仅加密仓） | 交互询问；全公开仓可省 |
| `--list-only` | 只列组/仓，不还原 | 关 |
| `--yes` | 非交互模式（须给 `--group`） | 关 |
| `--mirror` / `--date` / `--force` | 镜像源前缀 / 日期 tag / 强制重取工具包 | 自动探测 / 最新 / 关 |

**还原 `pool_restore.py`**（§5 手动等价命令用）

| 参数 | 作用 | 默认 |
|---|---|---|
| `--image` / `--meta` | 组镜像 / 载荷镜像 tag | 必填（`--list-groups` 可省） |
| `--repo` / `--repos` | 单仓 / 多仓（逗号分隔）；均省=全组 | 全组 |
| `--key` | JWE 私钥路径（PKCS8，仅加密层） | 公开层可省 |
| `--list` / `--list-groups` | 列组内仓 / 列动态组名 | 关 |
| `--check-key` | 按勾选子集校验密钥（退出码 0/2/3） | 关 |
| `--jobs` / `--out` / `--fresh` | 并行线程 / 产物目录 / 强制全量 | 4 / `restore` / 关 |

**落位 `pool_mirror.py`**：必需 `--mirror-root`，配合 `--from-restore <dir>`、`--flat`、`--fetch-base`、`--xml-out`。

## 5. 产物与手动等价命令

产物布局（M33）：`projects/<origin>.git` 裸仓 + `pools-manifest.json`（条目 name/layer_index/encrypted/sha256/head）+ `mirror-info.txt`。

一键脚本内部等价于依次执行：

```bash
# 还原 public 仓（明文层，无需私钥）
python3 pool_restore.py --image manifests:<组> --meta manifests:<组>-meta \
  --repo <仓库> --out restore

# 还原 private 仓（加密层，需 JWE 私钥）
python3 pool_restore.py --image manifests:<组> --meta manifests:<组>-meta \
  --repo <仓库> --key <jwe.key> --out restore

# 本地落位（git-mirror 布局，实测：MIRROR_OK + 生成 pool-manifest.xml）
python3 pool_mirror.py --from-restore restore --mirror-root ~/mirror
```

成功输出：`RESTORE_OK <仓库> -> projects/<owner>/<仓库>.git（HEAD_OK 与池清单 head 对账一致）`。

> **消费链 P0 已修复**：线上镜像在清单层之后追加了 `locked.xml`（成为新尾层），还原工具已改为**从最后一层往前找 `pools-manifest.json`**，不再假设尾层即清单——`--list` / 还原 / 全组还原三条路径均已覆盖。若 `--list` 显示组内有仓但一键脚本选仓界面为空，通常是旧版工具命中了这个 bug，更新 kit 即可（见 §3）。kit 解包统一走 registry API，无需 docker。

## 6. 附录：离线传输与 kit 完整性

- **离线场景**：在有网机器用 `kit_pull.py` 解出 kit 目录 → U 盘/内网传输整个目录 → 离线机器直接跑 `pool-installer.sh` / `pool_restore.py`（无需 docker 守护进程）。
- **可用镜像清单**：kit 内 README 由构建时联网查询 ghcr `tags/list` 动态注入，列出 `manifests:<组>` 各组镜像与历史日期 tag。
- **kit 校验**：`sha256sum -c checksums.txt` 校验所有脚本与二进制完整性，失败即停止，不要用来源不明的 kit。
- 更深的离线 tar 传输、批量还原对账、LFS 预留能力见归档文档 `docs/10-task/archive/GUIDE-20261128-017-pool-consume-v1.9.md`。

## 7. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-04 | 首版：一键脚本入口/参数/产物/FAQ（取代旧 pool-consume 一键入口） |
| v1.1 | 2026-12-04 | 整改总单 D1：消费侧去 docker，kit 解包统一走 kit_pull.py（registry API）；离线传输改为 kit 目录搬运 |

## 参考

- [M4 工程配置手册](GUIDE-20261204-007-config-reference-v1.0.md)
- [跨脚本工具链手册](GUIDE-20261204-003-toolchain-handbook-v1.0.md)
