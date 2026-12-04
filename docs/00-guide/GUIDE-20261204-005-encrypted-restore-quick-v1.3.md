| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261204-005（M2） |
| 版本 | v1.3 |
| 日期 | 2026-12-04 |
| 编制 | AI Agent (zeek.zhao) |
| 状态 | 生效中（取代 GUIDE-20261128-017-pool-consume 的一键入口；其离线传输/kit 完整性细节见本文 §5 附录） |

# M2 · 加密镜像一键还原手册（简版）

面向**离线/受限网络**使用者：用一键脚本从 ghcr 镜像还原代码到本地。只讲入口命令、逐屏填写说明、示例与产物，不展开构建/加密内部原理。

> 能正常访问 GitHub、走标准 `repo` 流程的读者，请看 [M1 常规 repo 下载与同步](GUIDE-20261204-004-repo-download-sync-v1.0.md)。

## 1. 一句话流程

`bash pool-installer.sh`（一键脚本，经 registry API 拉 kit）→ 按屏幕提示选连接方式、选组（或 owner）、是否落位 → 得到本地 `restore/<组>/` 还原目录与 `mirror/` 裸仓 + repo XML。

## 2. 前提（一次性）

- 有网机器：curl + python3（git 仅落位裸仓时需要）。
- 还原 **private 仓**才需要 JWE 私钥（`jwe.key`）；公开仓无需任何密钥。
- **还原/拉镜像默认不需要 GitHub PAT**：镜像包匿名可拉，私有仓内容已加密、只需 JWE 私钥解加密层。PAT 只在本地 mirror 后要更新/回推私有仓代码时才需要。

## 3. 一键脚本入口

```bash
# 拉取消费套件（kit，含 pool-installer.sh / kit_pull.py / pool_restore.py / pool_mirror.py / ctd-decoder）
# 用 kit_pull.py 经 registry HTTP API 解包（curl/python3 即可）
python3 kit_pull.py ghcr.io/zeek-zhao/manifests:kit ./pool-kit
cd pool-kit && sha256sum -c checksums.txt

# 一键交互脚本
bash pool-installer.sh
```

> 若拿不到 `kit_pull.py`（首次引导）：直接下载 `pool-installer.sh` 运行即可，脚本内嵌最小 bootstrap 引导启动闭包（`kit_pull.py` + `pool_config.py` + `pool_restore.py`）后完成全量解包。

## 4. 逐屏填写说明

脚本每步都有提示，按屏幕输入即可：

1. **连接方式**：`0`=直连 ghcr.io（推荐）；代理失败时弹候选编号菜单。非交互 `--yes` 固定直连。
2. **选组**：编号菜单列出 `1..N` 各组（组名 + 仓数，仓数读 kit 内置快照）与最后一个 `owner` 编号。
   - 直接回车进入默认组；空格分隔可多选，如 `1 3 5`。
   - 选 `owner` 编号（只能单独选）：读 kit 内置 `by-owner/<owner>.xml` 白名单，收集該 owner 名下全部仓，跨组分段还原。
3. **还原范围**：交互态整组还原（不再逐仓勾选）；owner 模式按白名单只还原该 owner 的仓。
4. **JWE 私钥**：仅当本次范围含加密仓时才询问，输入 `jwe.key`/`key.txt` 完整路径；回车=仅还原公开仓。全公开组不弹此问。
5. **manifest 对齐**：回车=用 kit 内置 `by-owner/<owner>.xml`（推荐，不联网）；选 `R` 才走远端 manifest 仓克隆并列 XML/分支。
6. **落位**：输入 `y` 把还原产物落位为本地裸仓（`mirror/`），`n` 只保留还原目录。

> 仓清单来自 kit 内置数据快照（`manifests-excel-snapshot.json`），离线可用；组可用性仍以线上镜像为准（仅列实际已发布的组）。

## 5. 示例

```bash
# 交互：直连 + 选 smoke 组 + 全组还原 + 落位
bash pool-installer.sh

# 非交互：还原 smoke 组全部仓（无需 JWE 私钥，全公开组）
bash pool-installer.sh --yes --group smoke

# 只列组/仓，不还原（清单读本地快照）
bash pool-installer.sh --list-only

# 指定私钥目录、强制重取工具包
bash pool-installer.sh --key-dir ~/.secrets --force
```

> 一键脚本还原范围始终是**整组**（或 owner 白名单），不提供仓级子集参数；底层 `pool_restore.py --repo/--repos`、`pool_mirror.py --repos` 仍保留，供 CI 与高级脚本直调（详见 [工具链手册](GUIDE-20261204-003-toolchain-handbook-v1.0.md)）。

## 6. 产物说明

- 还原目录：`restore/<组>/`，内含 `projects/<owner>/<仓库>.git`（裸仓本体）+ `pools-manifest.json`（条目 name/layer_index/encrypted/sha256/head）+ `mirror-info.txt`。
- 落位目录：`mirror/`（裸仓 + `mirror-manifest.txt` + `pool-manifest.xml`，repo `file://` 可直接用）。
- 成功输出：`RESTORE_OK <仓库> -> projects/<owner>/<仓库>.git（HEAD_OK 与池清单 head 对账一致）`。

> **消费链 P0 已修复**：线上镜像在清单层之后追加了 `locked.xml`（成为新尾层），还原工具从最后一层往前找 `pools-manifest.json`，不再假设尾层即清单——`--list` / 还原 / 全组还原三条路径均已覆盖。kit 解包统一走 registry API。

## 7. 附录：离线传输与 kit 完整性

- **离线场景**：在有网机器用 `kit_pull.py` 解出 kit 目录 → U 盘/内网传输整个目录 → 离线机器直接跑 `pool-installer.sh` / `pool_restore.py`。
- **可用镜像清单**：kit 内 README 由构建时联网查询 ghcr `tags/list` 动态注入，列出 `manifests:<组>` 各组镜像与历史日期 tag。
- **kit 校验**：`sha256sum -c checksums.txt` 校验所有脚本与二进制完整性，失败即停止，不要用来源不明的 kit。
- 更深的离线 tar 传输、批量还原对账、LFS 预留能力见归档文档 `docs/10-task/archive/GUIDE-20261128-017-pool-consume-v1.9.md`。

## 8. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-04 | 首版：一键脚本入口/参数/产物/FAQ（取代旧 pool-consume 一键入口） |
| v1.1 | 2026-12-04 | kit 解包统一走 kit_pull.py（registry API）；离线传输改为 kit 目录搬运 |
| v1.2 | 2026-12-04 | 交互收敛：owner 模式读 by-owner XML 权威清单、不做逐仓勾选、不索取 PAT |
| v1.3 | 2026-12-04 | T2/T3/T7/C3：删 installer --repos 与逐仓勾选、owner 并入普通编号、清单读本地快照、manifest 对齐默认用本地 by-owner；去 §5 手动等价命令 |

## 参考

- [M4 工程配置手册](GUIDE-20261204-007-config-reference-v1.0.md)
- [跨脚本工具链手册](GUIDE-20261204-003-toolchain-handbook-v1.0.md)
