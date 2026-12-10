# PLN-20261210-002 一键还原配置化/发布编排/分组重构 落地计划

| 属性 | 内容 |
|---|---|
| 编号/版本 | PLN-20261210-002 v1.0 |
| 日期 | 2026-12-10 |
| 编制/审核 | AI Agent (zeek.zhao) / zeek.zhao |
| 状态 | 生效（方案已批复） |
| 关联 | TSK-20261210-009 |

## 1. 批复记录

用户 2026-12-10「全部同意 A 新建」：②配置化+六步流水（restore-run.sh 入 kit、失败默认继续）；③合并 esp+raspberrypi→embedded、rk 拆 rk-bsp/rk-docs、robot 拆 robot-ros/robot-auto；④新建 release-pool.yml（方案 A）。

## 2. 拆分明细

| 新组 | 仓 | 预计体积 |
|---|---|---|
| embedded | esp32_100ask_project, ESP8266-Demos, awesome-raspberrypipico, pico-micropython | ~52MB |
| rk-bsp | u-boot, kernel, buildroot, manifests | ~5.3GB（大头） |
| rk-docs | docs, docs-soc_internal, firmware_doc | ~0.3GB |
| robot-ros | ros_21_tutorials, ros_exploring, DynamixelSDK, hls_lfcd_lds_driver, turtlebot3_msgs, turtlebot3_simulations, demos, examples, wpr_simulation, wpb_home, wpb_cv, ZZX_RUN | 视清单 |
| robot-auto | apollo, autoware, autoware2020-course, Autodrive_Toolchain | 视清单 |

退役组名：esp / raspberrypi / rk / robot（进 retired_images，新桶验证后删 ghcr 包）。

## 3. 实施步骤

S1 config.yaml lists.groups/retired_images + Excel 快照 rows（image/groups 字段）+ Excel 源（如有）
S2 generate_manifests.py 重生成（default.xml/include/remotes-public）；组数断言 15→更新 BDD
S3 CI：bundle-build.yml 默认矩阵改 14 组；新 release-pool.yml（build 矩阵 needs→stats 渲染 tools/consume/render_containers.py→manifests-git 构建 COPY CONTAINERS.md）
S4 kit：pool-installer.sh 追「配置阶段」生成 pool-restore.env；新 tools/consume/restore-run.sh（六步、逐仓进度、失败继续汇总标红）
S5 文档：GUIDE-restore-oneclick（新流程+修 --group→--image 漂移）、GUIDE-consumer-kit、kit README（M19 组清单 fixture 更新）
S6 BDD 全量对齐；CI 全绿；release-pool 端到端跑绿；验证新 14 包 meta；删 4 个旧组 ghcr 包

## 4. 风险与对策

- R1 拆分后组名变化破坏下游引用 → 全仓 grep 旧组名逐一更新
- R2 rk-bsp 单桶 ~5GB 构建时长 → release-pool 矩阵并行，单桶超时上限核对（现 120min 足够）
- R3 ghcr 旧包删除不可逆 → 待新包验证绿后才执行，且保留删除前版本清单留档

## 5. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-10 | 首版（方案已批复，直接生效） |
