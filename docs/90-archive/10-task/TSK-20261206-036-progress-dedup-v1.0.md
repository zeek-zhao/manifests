# TSK-20261206-036 — B17 进度可观测与多组去重

| 文档属性 | 内容 |
|---|---|
| 编号 | TSK-20261206-036 |
| 版本 | v1.0 |
| 日期 | 2026-12-06 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（B17 执行稿 + 四项确认） |
| 状态 | 生效中 |
| 基线 | main @ 1c6e448（M40 收口态） |
| 分支 | feat/progress-and-dedup（PR + CI 验，不直接推 main） |

## 1. 任务（B17 执行稿 §3 全文沿用）

P0-1 apply 静默（--result-json 分离+stderr 直出）；P0-2 大仓下载零输出（http_blob 1s 节流进度/ETA/TTY 刷新/--no-progress/RESTORE_START/OK/FAIL/心跳 5s/计划打印）；P0-3 磁盘预检做实（体积优先级 layer size>快照>Excel，全缺=未知不放行；膨胀 4.0；rc=9；中途水位复查）；P0-4 失败可读（关键行抽取）+半成品清理（.part/临时目录/状态文件只记成功）；P0-5 多组去重（origin 首组拥有+groups 并集+字母序+追加扫描已有分片+删 RuntimeError+obsidian 双 path 判数据错）。

## 2. 用户确认决策（m08724/m08741）

| # | 决策 |
|---|---|
| D1 | PR 合并方式：CI 全绿后 AI 直接 API merge（选项 A） |
| D2 | ENOSPC 验收：选真实环境——jenkins 侧仅做预检文案真实输出+BDD mock；**实机 9.8G VM 由用户执行**（标注待验证） |
| D3 | rk 组 677MB 下载验收不做；**所有桶组合交叉验证在 GitHub CI 完成** |
| D4 | 真实还原组合：原指组 1 4 5（ai/devops/esp）中 ai/devops 桶已退役——**调整并新增：组菜单删除已并入 zeek 的退役组（ai/app/blog/devops 不再出现在还原菜单）**；真实还原组合 = **zeek + esp + private（jwe.key 真实解密 41 私仓）** |
| D5 | jwe.key 已上传 jenkins `.secrets/jwe.key`（600；红线 5：不进 CI/镜像/仓库） |

## 3. 里程碑

| 里程碑 | 内容 | 验证 |
|---|---|---|
| MS-1 | 多组去重（P0-5）+ 组菜单退役过滤（D4） | BDD：单组恒等/双组重叠/追加幂等/菜单无退役组 |
| MS-2 | 进度可观测（P0-1/2）：--result-json、RESTORE_START/OK/FAIL、http_blob 进度、心跳、计划打印 | BDD 非 TTY 进度行；本机真实输出 |
| MS-3 | 磁盘预检做实（P0-3）：体积优先级/4.0/rc=9/中途复查 | BDD：未知体积不放行/系数不足阻断 |
| MS-4 | 失败可读+半成品清理（P0-4）：关键行抽取/清理/状态文件/rc=9 | 文案断言 BDD |
| MS-5 | BDD 补齐 ~193 + e2e_assert project==唯一 origin 断言 + GUIDE 文档 | 全量绿 ≥188 |
| MS-6 | 验收（zeek+esp+private 真实还原/清单去重 repo init/预检文案/追加幂等）+ PR + CI 多组合交叉（esp、esp+openharmony、linux+zeek、zeek+esp+private）+ merge | PR 链接+CI 绿+验收输出 |

## 4. 验收（执行稿 §5 全文沿用）

六条真实输出；ENOSPC 实机（用户 9.8G VM）标注待验证；所有桶组合 CI 交叉验证（D3）。

## 5. 红线

执行稿 §6 八条全文沿用（桶名=topic 无 topic→other；zeek 只是普通组；不新增第二数据源；缺桶阻断；正式 tag 只 main；分支只发 ci* tag；私钥不进 CI/镜像；不放宽门禁换绿）。

## 6. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-06 | 任务书初版（B17 执行稿转化+五项用户决策） |
