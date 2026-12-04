# TSK-20261129-022 镜像池独立交付（安装脚本 + kit v2）

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261129-022 |
| 版本 | v1.0（2026-11-29） |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 用户（M23 方案三点调整已确认） |
| 状态 | 已完成 |
| 分支 | image-pool-ghcr |

## 1. 目标

脱离仓库独立使用：镜像自包含全部消费依赖，交付单文件安装脚本（bootstrap），用户运行后交互式完成"选仓 → 密钥提示 → 拉镜像 → 还原/落位"，零仓库克隆。

## 2. 用户确认的三点调整

1. **代理列表**：预置常见 Docker 镜像代理源列表供菜单选择（非手动输入）；`ghcr.nju.edu.cn`（用户笔误 nuj 已修正）**必须包含在默认列表（必选）**；列表托管仓库 `config/pool-mirrors.txt`，与安装脚本同源分发。
2. **仓库选择**：全量列出逐个勾选——每项展示所属组、组内仓清单、每仓**用途说明**（数据源=Excel snapshot purpose 列，经 CI 构建注入 pools-manifest.json）；新增「默认全选我的所有仓库」选项且**默认选中**。
3. **密钥提示**：分发渠道=管理者的备份仓库（具体仓库地址由管理者提供，文档标注待补 URL）。

## 3. 任务清单

| # | 项 | 验收 |
|---|---|---|
| 1 | config/pool-mirrors.txt（ghcr.nju.edu.cn 必含）+ 解析/改写纯函数 | SC-M23-01 绿 |
| 2 | pool_installer.py 核心逻辑（清单组装/勾选解析含全选默认/加密检测/密钥提示文案/URL 改写） | SC-M23-02~04 绿 |
| 3 | pool_restore.py --list 模式（列组/仓清单不还原） | SC-M23-05 绿 |
| 4 | pool_build stage_build manifest 条目注入 purpose（快照用途列） | SC-M23-06 绿 |
| 5 | pool-installer.sh bootstrap（环境自检/docker 拉取解包/幂等/菜单调 python 核心） | 演练 PASS |
| 6 | consumer-kit workflow 打包扩展（pool_mirror.py+pool-installer.sh 入 kit+checksums） | CI 绿 |
| 7 | 本地全流程演练（含 mirror 改写还原） | 演练输出 PASS |
| 8 | 治理（consume 手册零克隆安装章/LOG/TSK 收口）→提交推送→CI | 终检 |

## 4. 边界

- 私钥不进镜像/不进 CI（H1 不变）；密钥提示文案指向备份仓库（URL 待管理者补充，文档【待定】标注）。
- mirror 对 ghcr /v2/ 转发完整度实施时逐个实测，文档只列实测通过者。
- 平台矩阵：Linux/macOS+Docker Desktop/Windows Git Bash（bash+curl+docker 三依赖）。

## 5. 收口记录

- 全部交付项完成；BDD 40 场景绿；mirror 实测定论与通道设计见 LOG A17；提交 707b6fb（feat) + fix(ci) + docs。
