# TSK-20261129-028 实测反馈修复（落位多组/XML 路径/密钥路径归一）

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261129-028 |
| 版本 | v1.0（2026-11-29） |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 用户（一键命令实测日志） |
| 状态 | 执行中 |
| 分支 | image-pool-ghcr |

## 1. 实测暴露问题（用户 2026-11-29 日志）

| # | 问题 | 根因 |
|---|---|---|
| P1 | 多组（ai/blog/devops）仅 ai 组执行了落位 | pool_mirror 落位循环缺陷 |
| P2 | pool-manifest.xml fetch=file://…/image/./pool-tools/mirror/ai/（含 ./ 断链；实际仓落位在 mirror/ 平铺） | fetch-base 生成分组子目录假设 vs 实际平铺布局不一致；相对路径未归一 |
| P3 | 用户输入 key 文件路径（D:\…\jwe.key）被判"未发现" | key_dir_probe 仅接受目录；Windows 反斜杠未归一 |
| P4 | WSL /mnt/d 下 repo init 自身 PermissionError | repo 工具对 Windows 盘挂载点的已知限制（非本工具缺陷）——需引导文案规避 |

## 2. 修复与守护（BDD 并行）

| # | 项 | 验收 |
|---|---|---|
| 1 | P1：多组逐组落位+汇总仓数（SC-M30-01） | 场景绿+实测 |
| 2 | P2：XML fetch-base 对齐实际布局（平铺 mirror/），abspath 归一无 ./（SC-M30-02） | 场景绿 |
| 3 | P3：key_dir_probe 接受文件路径与 Windows 路径归一（SC-M30-03） | 场景绿+用户路径可识别 |
| 4 | P4：落位引导文案补 WSL /mnt 提示与 git clone file:// 优先示例（SC-M30-04） | 场景绿 |
| 5 | 端到端冒烟（含用户 D:\ 场景模拟）→ 提交推送 → CI | 全绿 |
