# TSK-20261210-009 一键还原配置化 + 全量发布编排 + 分组重构

| 属性 | 内容 |
|---|---|
| 编号/版本 | TSK-20261210-009 v1.0 |
| 日期 | 2026-12-10 |
| 编制/审核 | AI Agent (zeek.zhao) / zeek.zhao |
| 状态 | 执行中（用户已批复方案：②③④全批、编排选 A） |

## 1. 背景

mirror-vue 退役收尾（ghcr 4 version 已删）后，用户提出三项改进并已确认方案：
1. 一键还原两阶段化：installer 交互生成 `pool-restore.env`，`restore-run.sh <env>` 单命令六步流水；
2. 分组重构：esp+raspberrypi 并入 `embedded`；rk 拆 `rk-bsp`（u-boot/kernel/buildroot/manifests）+`rk-docs`（docs/docs-soc_internal/firmware_doc）；robot 拆 `robot-ros`（12 仓）+`robot-auto`（apollo/autoware/autoware2020-course/Autodrive_Toolchain）；
3. 新建 `release-pool.yml` 编排：build 矩阵→stats（CONTAINERS.md 渲染）→manifests-git 内嵌。

## 2. 交付物

- D1 config/Excel 分组重构 + 重生成清单（14 组）
- D2 `tools/consume/pool-restore-env.sh`（配置采集）+ `restore-run.sh`（六步流水，入 kit）
- D3 `.github/workflows/release-pool.yml`（方案 A 编排）+ stats 渲染脚本
- D4 文档：GUIDE-restore-oneclick / GUIDE-consumer-kit 同步（修 --group→--image 漂移）
- D5 ghcr 旧桶清理：rk / esp / raspberrypi / robot（新桶验证绿后删）

## 3. 验收门

- BDD 242+ 全绿；CI checks/kit-image/consumer-kit 绿；release-pool 编排端到端绿
- 新 14 组 ghcr 包可匿名拉取 meta；embedded/rk-bsp/rk-docs/robot-ros/robot-auto 数据与拆分清单一致
