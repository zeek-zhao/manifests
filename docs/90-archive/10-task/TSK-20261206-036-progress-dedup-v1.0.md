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


## 附录 A：执行记录（v1.1，2026-12-07）

### A.1 里程碑落地
| 里程碑 | 交付 | 提交 |
|---|---|---|
| MS-1 去重 | retired_images 单源（config→pool_config→快照注入）+组菜单过滤桶维 0 仓组+_dedup_union 并集重写+同名双 path 判错 | 70ed31b 起 |
| MS-2 进度 | orchestrator --result-json/RESTORE_START/OK/FAIL/http_blob 续传+计划打印 |
| MS-3 磁盘预检 | _disk_precheck 体积优先级/4.0/rc=9/中途水位 |
| MS-4 失败可读 | rc 语义族 1/7/8/9 + .orch.err 末 8 行透出 |
| MS-5/6 验证 | BDD 199 场景 + e2e 组合矩阵（esp/linux,zeek/esp+openharmony/zeek,esp,private full）全绿 |

### A.2 缺陷链 F-74~F-81（17 轮 CI 实证）
- F-74~F-78：B16 遗留（组菜单阻断/清单重复还原/磁盘门禁 awk 兜底失效/ERRNO 竞态）。
- F-79：orchestrator plan 桶口径（groups→image 唯一键）。
- F-80 系列（a~j）：verify 真值口径（mirror-manifest landed 集合判定+降级仓 WARN）；e2e_assert landed 真值；mirror-manifest 追加写；编排证据直落 MIRROR_ROOT_ABS；WARN 进 stderr；repo sync --local-only 对 fresh workspace 是 no-op（72 仓 missing network sync 实锤）→file:// remote 本地 fetch；--groups 断言口径三处对齐 IMAGES。
- F-81 系列（a~i-b，核心机制三件）：
  1. **fd3 进程级常驻**（F-81c/d/e）：ctd-decoder payload 走 fd3，并发 decode 的 os.close(3) 致 fd 编号复用误伤并发线程 fd（Errno 9 RETRY/tarfile.next Errno 9/IsADirectoryError 三连实锤）——进程启动占住 fd3（/dev/null），decode dup2 覆盖/用毕恢复，永不 close(3)+decode 全局锁。
  2. **remotes-local.xml 每次重写**（F-81g）：M22 在线 fetch 版残留（exists() 只写一次）让池内仓 sync 走网络，runner 抖动即 Failing repos (network)——每次调用重写为 file://<mirror>/project-objects（池内秒出，池外降级容错）。
  3. **分片 revision 用池真实 head 覆写**（F-81i/i-b）：Excel 未配 branch 仓的 revision=refs/heads/main 与 bare 实际分支不符（robot 三仓实锤检出失败）——ensure_manifest_repo 读 mirror-manifest.txt（origin/dest/head 权威）_patch_revisions 覆写含存在性守卫（pool-manifest.xml/default-local.xml 由 pool_mirror 后置写出）。
  - 附加：gzip 放行（F-81b 解密产物 = gzip(tar) 或明文 tar 双形态合法）、dec-err.log 尾部 200 字符随 MIRROR_SKIP 透出（F-81h）、tar 最小校验锚点（F-81d）。

### A.3 e2e 组合矩阵终态（run 47691462020 → 47738794139）
| 组合 | 结论 |
|---|---|
| esp（quick） | 绿 |
| linux,zeek（quick/full 两轮） | 绿（E2E_ASSERT 13/0+幂等） |
| esp+openharmony | 绿 |
| **zeek,esp,private（full）** | **绿 @ 47738794139：restore 23/0+checkout 22/0（robot 3 仓检出）+幂等 23/0，MIRROR_OK 104** |

### A.4 教训
- BDD 与 step 正则同 commit 验证后再推（两次先推后修违规复现）。
- dispatch 必须在 push 完成后发（否则跑修复前代码必红）。
- subprocess/capture 等签名类笔误在本地 import 校验即可拦截；跨进程 fd 语义（dup2/close）必须在真实并发下验证。
- ghcr blob 下载卡 81% 属 CDN 断流，TIMEOUT_BLOB+续传兜底有效。
