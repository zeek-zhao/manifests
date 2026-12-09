# GUIDE-curl-restore — curl 下载还原脚本 → 逐步还原操作指引

| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-curl-restore-v1.0 |
| 版本 | v1.0 |
| 日期 | 2026-12-09 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 生效中 |
| 分发 | 本文件随 kit 镜像打包（`manifests:kit`，见 config.yaml kit.files），离线可读 |

## 0. 你将得到什么

一条 curl 命令下载自包含安装器（唯一文件 `pool-installer.sh`，其余工具由它自动从
ghcr `manifests:kit` 镜像解包），交互选桶后把代码落位为本地裸仓池 + 一键检出脚本。

## 1. 前置条件

- Linux/WSL（Windows 挂载盘 /mnt/... 内 repo init 会 PermissionError，请在 WSL 原生目录）；
- `curl`、`python3`、`git`；建议 `openssl`（私钥↔公钥指纹校验）；
- 私有仓还原需 JWE 私钥（`jwe.key`，离线分发，不在 kit 内）；
- 私有仓 `repo sync`/回推需 GitHub PAT：`export GH_TOKEN=<PAT>`（不落盘）。

## 2. 下载并运行（复制即用）

```bash
mkdir -p ~/pool && cd ~/pool
curl -sL https://raw.githubusercontent.com/zeek-zhao/manifests/main/tools/consume/pool-installer.sh -o pool-installer.sh
bash pool-installer.sh          # 交互模式；或非交互：bash pool-installer.sh --group tools --yes
```

含加密桶时加 `--key-dir <jwe.key 所在目录>`（可选指纹校验：目录内放入 `jwe.pub` 即比对，
不匹配直接中止；无 `jwe.pub` 则打印导出方法后跳过——公钥内置于 `<桶>-meta` 镜像层）。

## 3. 交互流程（唯一需要人工的一步）

1. `[2/5]` 镜像源自动探测（直连 ghcr，失败才列代理），无需输入；
2. `[4/5]` 选组菜单：`N) 桶名  N仓  体积  含N私有仓`。说明行已注明：菜单按**镜像桶**
   （还原单元）展示，私有仓 groups 已归 private，按所在桶加密还原；
   输入 `1 5 9` / `1,5,9` / `all`（仅公开组）/ 回车退出；
3. 所选含加密仓时询问 JWE 私钥路径（交互模式同样做指纹前置校验；回车=跳过加密仓）。

## 4. 还原完成后

落位产物（默认 `./.repo-mirror/`）：

| 产物 | 用途 |
|---|---|
| `.repo-mirror/.repo/project-objects/` | 全部仓裸对象（origin 唯一键） |
| `.repo-mirror/manifest/` | 本地清单仓（default.xml + include/ + remotes/） |
| `.repo-mirror/repo-env.sh` | **新 shell 先 `source` 它**：repo 启动器走本地源 + 私有仓免交互凭据 |
| `.repo-mirror/checkout.sh` | **一键检出**：`bash .repo-mirror/checkout.sh ~/ws`（本地清单 + `--local-only` 全离线优先，失败自动回落在线） |

```bash
source .repo-mirror/repo-env.sh
bash .repo-mirror/checkout.sh ~/ws      # 出可用的 repo 工作区
```

单仓直取：`git clone file://$PWD/.repo-mirror/.repo/project-objects/<owner>/<仓>.git`

## 5. 更新与排错

- 更新：重跑安装器（比对 `:kit` digest 自动重取新 kit；清单仓自动追加并集）；桶数量/基础镜像未变时镜像周更（周一 cron）。
- 缺私钥：`rc=6`，加 `--key-dir` 重跑；只跳过加密仓其余照常。
- kit 校验失败：删除 `pool-tools/` 重跑（安装器自动重取）。
- 更多背景：`GUIDE-restore-oneclick.md`（仓库 docs/00-guide/，kit 内 README.txt 有镜像清单）。
