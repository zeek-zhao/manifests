# TSK-20261206-035-B16-testenv-oneclick-v1.3

| 文档属性 | 内容 |
|---|---|
| 编号 | TSK-20261206-035-b16-testenv-oneclick |
| 版本 | v1.3（2026-12-06）：F-67 ctr-enc push 短路缺陷（tag 不落）+手工补绑 67 tags+代码修复（回拉补绑/历史清理豁免）。v1.2：执行记录 MS-4 全桶发布+缺陷链 F-61~F-66+MS-6 收口。v1.1：执行记录 MS-1~MS-3。v1.0：首版。依据《manifests-B16-测试环境镜像与一键还原总攻提示词》+ 本地实码复核修正 |
| 编制 / 审核 | AI Agent (zeek.zhao) / 用户已确认（zeek 桶 owner 派生/obsidian 合行/新分支/不内置 ctr-enc） |
| 状态 | 生效中（MS-6 收口进行中：ci tag 全桶验证构建排队，日期 tag 回收与合流待办） |
| 基线 | feat/b16-testenv-oneclick @ fb4a74d（main @ 2efc4f7 分出） |
| 关联 | LOG-20261128-017；GUIDE-20261128-017-pool-consume-v1.9；TSK-20261204-034 |

## 1. 背景（实码复核后的修正事实）

提示词基线事实与实码复核一致，另有四处修正：

1. **CI 四红的真实根因已逐一拿到日志证据**（§3），不是外网问题：
   - `CI/checks`：docs/90-archive 两份归档文档格式脏（尾随空白/EOF），pre-commit fixer 修改文件导致步骤失败——非 ruff 缺失（日志 :217 ruff Passed）；
   - `consumer-kit`：`tools/consume/kit_pull.py:131` `target.write_bytes(src.read())` 手写文件丢 POSIX mode → `ctd-decoder` 无执行位 → `test -x` 失败（sha256 16 文件全 OK，仅权限位丢失）；
   - `pool-e2e build/pool(esp)`、`group-pool`：`group-pool.yml:201` 磁盘水位门禁 shell 逻辑 bug——`df -Pk out 2>/dev/null | awk ... || df -Pk .` 的 `||` 被管道吞（rc 取 awk=0）永不兜底；workspace 无 `out/` → `AVAIL_KB` 为空 → `0 < 12GB` 恒拒绝；
   - `e2e-smoke`：workflow 仍调用 B10 已退役的 `pool_restore.py --repo <仓>` 参数 → argparse rc=2。
2. **zeek 不产桶**（数据实锤）：桶=image 列维度（16 桶），快照 131 仓中 `topic=zeek` 为 0，zeek 仅是组维度（63 仓）。提示词验收 #4 的「zeek 在线」按机制应为「zeek 组可还原（precheck rc=0）」——见 §6 决策点 1。
3. **obsidian 数据缺陷实锤**：`zeek-zhao/obsidian.git` 双行（path=`project/obsidian` 与 `project/obsidian-md`，groups 均为 zeek、topic 均空）——多组重复 project 的双重来源之一（组间重复 + 同仓双行）。
4. 消费侧代码（tools/consume/）与生成侧（tools/generate/）已完成 B6~B14 重构，本地链路已通（BDD 176、installer esp 组还原 repo init/sync rc=0）——本轮不动重构成果，只修 CI、发布、去重与测试环境。

## 2. 目标（顺序执行，红线见 §7）

1. 三条主干 CI 变绿（CI / consumer-kit / group-pool），不放宽任何门禁；
2. 测试环境镜像 `ghcr.io/zeek-zhao/manifests:testenv` 上线，pool-e2e consume 切换容器运行；
3. 多组清单去重（P0-1：repo init duplicate path 根因修复）；
4. 16 桶真实发布（含 other/private），私有桶临时密钥端到端验证；
5. pool-e2e quick 进 PR、full 收口全绿。

## 3. 里程碑与任务

### MS-1 修 CI 四根因（先于一切业务改动）
- T-035-01 提交 docs/90-archive 两文件 pre-commit 自动修复（GUIDE-20261204-003-toolchain-handbook、REF-20261128-002-architecture）；
- T-035-02 `tools/consume/kit_pull.py`：层内成员写出后按 `m.mode` 恢复权限位（`target.chmod(m.mode & 0o777)`），补 BDD 断言（解出二进制可执行）；
- T-035-03 `group-pool.yml:201` 磁盘门禁改 `AVAIL_KB=$(df -Pk . | awk 'NR==2{print $4}')`（workspace 恒存在，无管道吞 rc 问题）；pool-e2e 若有同款一并修；
- T-035-04 `e2e-smoke.yml` 两处 `--repo product-sample` 改新接口（整组还原 smoke，断言改组内任一仓 projects/<origin>.git）；
- 验收：分支推送发 `ci<sha7>-<date>` tag → CI / consumer-kit / group-pool(单桶 esp) 全绿。

### MS-2 testenv 测试环境镜像（提示词 §3-A 全量要求）
- T-035-05 `Dockerfile.testenv`：ubuntu:24.04 + python3.12 + 提示词清单预装 + repo 启动器（REPO_URL=清华镜像）+ ctd-decoder 多阶段 COPY 自 `:kit` + 非 root `runner`（docker 组+免密 sudo）+ `--privileged` 检测启动 dockerd；可选 ctr-enc（go build imgcrypt v2.0.3，独立 stage 默认不进产物）；
- T-035-06 `.github/workflows/testenv.yml`：push（Dockerfile.testenv/workflow 变更）+ workflow_dispatch，buildx + gha cache，推 `:testenv` 与 `:testenv-YYYYMMDD`（amd64）；
- T-035-07 `pool-e2e.yml` consume job 加 `container: ghcr.io/zeek-zhao/manifests:testenv`；
- T-035-08 testenv 使用手册：落在 `docs/00-guide/GUIDE-repo-download-sync.md` §5a（restore-oneclick 有 B5 禁用词约束，不能出现容器词；pool-e2e 经核实为 runner 直跑无 container 概念，T-035-07 消解不实施）；
- 验收：提示词验收 #0 `ENV_OK`。

### MS-3 多组去重（P0-1）+ obsidian 数据修正
- T-035-09 `tools/consume/pool_manifest_repo.py`：分片落盘（复制与快照动态渲染两条路径）前按 origin 全局去重——扫描 include/ 已有全部分片收集已写入 origin，新分片只收未出现的 project；groups 属性天然保留快照全组集（并集语义）；旧分片零改动（md5 不变）；
- T-035-10 `tools/generate/validate_manifests_xlsx.py`：同 origin 多 path 判 error；`config/manifests.xlsx` obsidian 合并为一行（保留 `project/obsidian`）→ 重生成快照（131→130）+ catalog/snapshot 门禁同步；
- T-035-11 BDD 三条：单组清单 origin 唯一 / 双组（linux,zeek）无重复且 groups 并集 / 追加组幂等（旧分片 md5 不变）；`tools/tests/e2e_assert.py` 增「project 数 == 唯一 origin 数」断言；
- 验收：提示词验收 #2（重复 origin 空 + repo init rc=0，先复现修复前 fatal 留证）。

### MS-4 16 桶发布 + 私有桶验证（P0-2/3/4）
- T-035-12 CI 全绿后 `workflow_dispatch` group-pool（images 空=全 16 桶、bootstrap=true、tag_mode=date）；
- T-035-13 验证 ghcr tags 出现 other/private，private 桶 manifest 层 mediaType 含 `+encrypted`；
- T-035-14 临时 JWE 密钥对（CI 内生成、artifact 传递，生产 jwe.key 永不出本机）：用 `tag_mode=ci` + `jwe_pub_override` 跑 private 桶 e2e 解密验证；
- 验收：提示词验收 #4/#5（按 §6 决策点 1 澄清后的口径）。

### MS-5 e2e 收口（P1-2/P1-4）
- T-035-15 `pool-e2e.yml` 增 `pull_request` 触发（quick+esp 强制、concurrency=head_ref）；
- T-035-16 full 模式 16 桶全链绿；`pool_cleanup ci-tags` 保证 ci tag 只留最新 2 轮；
- 验收：提示词验收 #6/#7。

## 4. 验收清单（提示词 §5 全量，逐条留真实输出）

ENV_OK / BDD≥176 全绿 / pyflakes 零输出 / pre-commit 全绿 / 重复 origin 空+repo init rc=0 / 单组还原 repo init+sync rc=0 / other+private 在线且 private 层加密 / 缺桶阻断仍生效 / e2e quick+full 绿+summary 有值 / git log 落库证明。

## 5. 风险与边界

| 风险 | 对策 |
|---|---|
| hosted runner 磁盘真实水位（12GB 门禁修复后 esp/full 是否真够） | 修复后首跑 esp 单桶实测定阈值；full 每桶顺序构建+构建后 prune（现有逻辑） |
| 16 桶全量时长/并发配额 | matrix 已按桶拆 job；失败仅重试失败桶（bootstrap 只放行 PENDING，幂等） |
| obsidian 合行使快照 131→130 | 门禁三件套（--check/snapshot-sync/catalog）全量重跑；快照 digest 变更属预期 |
| zeek 验收口径变更 | 见 §6 决策点 1，用户确认后写入 GUIDE-testenv |

## 6. 待确认决策点

1. **zeek 验收语义**：zeek 组不产桶（数据实锤）。验收改为「other/private 桶在线 + `installer --groups zeek` precheck rc=0（依赖桶全在线后自然通过）」——是否接受？（提示词原文要求 zeek tag 在线，与桶派生机制冲突）
2. **obsidian Excel 合行**：删除 `obsidian-md` 行（保留 `project/obsidian`），快照 131→130——是否执行？（提示词 B 要求，但动数据源须您点头）
3. **分支策略**：从 main @ 2efc4f7 开 `feat/b16-testenv-oneclick`，按红线 7 发 `ci*` tag 验证，收口后合 main——是否按此执行？
4. **testenv 镜像体积**：含 docker.io + ctr-enc 构建链可能逼近 1.5GB 上限；ctr-enc 建议只留构建侧（group-pool 已装），testenv 不内置——是否同意？

## 7. 红线（提示词 §6 全文沿用）

私有仓单一 private 桶；落位真身 `<landing>/.repo/project-objects/<origin>`；remote 四原名；缺桶阻断不跳过；不放宽门禁换绿；生产 jwe.key 永不进 CI/镜像；正式 tag 只允许 main；分支只发 `ci<sha7>-<runid>`；不用代理站替换 ghcr.io；未修 CI 前不动业务逻辑；不恢复 --flat/--repos/--from-pool/浅克隆/locked.xml。

## 8. 执行记录（v1.2 追加至 F-73 终局）

| 里程碑 | 提交 | 内容 | 验证 |
|---|---|---|---|
| MS-1 CI 四根因 | 46859e8 | kit_pull.py `_extract_layer` 权限位恢复（ctd-decoder test -x）；group-pool 磁盘门禁 awk 直取（兜底失效）；e2e-smoke 删退役 `--repo`；归档两文件 pre-commit 修复 | 本地 BDD 绿；三主干随后续提交全绿 |
| MS-2 testenv | 42ab15f | Dockerfile.testenv（工具链无 ctr-enc，决策 ④）；testenv.yml 构建+回拉验证；GUIDE §5a 引导章节（restore-oneclick 禁用词约束，章节迁移记录） | testenv 构建绿；TESTENV_VERIFY_OK |
| MS-3 去重+zeek 桶 | 90bf483 | derive_image owner 派生（决策 ①，private 优先）；obsidian 合行 131→130（决策 ②）；retired_images 增 ai/app/blog/devops；pool_manifest_repo 分片过滤改 image 维度+default.xml 跨分片重复检测；16 桶文案改快照派生 | BDD 182 场景（仅 SC-M37-03 待 MS-4 发布自绿）；桶 16→13；zeek 桶 21 仓 |
| MS-4 全桶发布 | 9b9a80c→861add4 | 缺陷链 F-61~F-65 全修（见下）；full run 13 桶 11 绿，robot 补发绿 | ghcr 78 tags：13/13 桶主 tag+20261206 日期 tag 全在；私有桶 42 层=41 encrypted（41 私仓逐一对应）+1 明文 meta 层验证通过 |
| F-61~F-66 缺陷链 | 9b9a80c/1dfca94/d5241cb/039a90d/a5f7a0f/73fa388/861add4/fb4a74d | F-61 BDD 门禁排除标签（publish-state 不阻断构建门禁）+ci.yml env 块合并；F-62 catalog.md 重生成+门禁步补 openpyxl；F-63 O6 漂移豁免 testenv/kit；F-64 tar 竞态（gc.auto=0+maintenance.auto=false+tar 重试 3）；F-65 默认分支探测+head 硬校验（ROBOTIS 三仓无 main）；F-66 tag_mode=ci 接线（分支强制 ci\<sha7\>-\<runid\>） | BDD 183 场景真绿（无 skip）；robot 单桶绿；SC-M37-03 fixture 对齐 13 桶真矩阵 |
| MS-6 收口 | fb4a74d | 退役 20 versions 真删（20/20 成功，ghcr 退役前缀残留 0）；ci tag 全桶验证 dispatch（run 47614218594）进行中；日期 tag 回收（删除分支产生的 20261206 versions，恢复「正式 tag 只允许 main」）+合流 main+main 重建正式日期 tag 待执行 | 待 ci tag 构建绿后执行 |
| F-67 tag 不落 | 78276ab/83a4be1/1329574 | **根因**：同 digest 重复构建时 ctr-enc push 跳过 PUT manifest by tag（blobs 已存在）→ci tag/主 tag 绑定不落（日志 PUSH_OK 但 GET 404，packages versions 零记录）；**叠加缺陷**：cleanup_history 把只挂裸主 tag 的 version 判 stray 删除，双因素使固定名 tag 持续缺失。修复：①`_repunch_tag`（push 后 HEAD 回拉校验；404→`ctr_enc images ls --format {{.Target.Digest}}` 取 digest→`content get` 取 raw→按 raw mediaType PUT 补绑，stage_push 对日期 tag+stable 主 tag 双调用，TAG_BIND 日志）；②`_classify_history` 提纯（kit/裸主 tag 进保护列表不再当 stray）；③SC-B16-10/11 | BDD 187/187 真绿；ruff 全绿；**手工补绑 27 tag**（13 主+13 ci+private-meta，ghcr 终态 67 tags）恢复现状；zeek 单桶 ci dispatch 验证 TAG_BIND 真实工作（待构建） |
| F-68~F-69 | 47565de/622f189 | F-68 ci tag 认知：`ci_matrix._tag_to_image` 剥 `-ci[sha7]-[runid]` 后缀（存量 ci tag 不再判矩阵外 DRIFT）；F-69 脚本模式 NameError：`if __name__` 块之后还有 8 个 def（M18 段），脚本执行时未定义即调用——main 块移到文件末尾（AST 复核 main 后零 def） | group-pool CI 绿；zeek ci dispatch 至 pool 步 |
| F-69c~F-69d | 80dbc0c/6c5b7db | F-69c `_repunch_tag` repo 段错位（`image_ref.rsplit("/",1)[0]` 丢仓段 400）→`_manifest_repo_path()` 单一来源；F-69d 幽灵绑定：HEAD 回拉「tag OK」=指向旧 digest 的存在性检查（PUT 后 Get 不一致也放行）→重写：want digest 五级锚定（参数→push digest 行→manifest 行正则→ctr ls 表格解析）+不一致打印 TAG_DRIFT+PUT 后复核 `_get_digest()==want` 否则 raise | zeek ci dispatch success；TAG_BIND 双 tag |
| F-70~F-73 终局 | 5f06839/06463c1/10473bf/14b1d03/b20999b/d455c48/fcbda17/3b732cb/9ab3fd3/fa42bab/977c426 | **F-70~72 锚定链完善**：ctr push 输出 digest 行→manifest sha256 正则→`_plain_ctr`（POOL_CTR_BIN 标准 ctr 回退）`images ls name==` 表格解析（-q 无 digest 是误判）；GET 级验证（HEAD 有缓存假绿）+Accept 协商四值（docker v2+OCI manifest/index/list）。**F-73 终局方案=确定性自愈**：_repunch_tag 删 GET 预判改**无条件** content get→PUT→GET 复核；stage_push 末尾 `_docker_pull_verify`（docker login --password-stdin 纯密码+docker pull 真实拉取，失败 raise——**ghcr HEAD/GET/packages API 三面均有缓存假绿或残缺视图，唯一权威判据=消费者 pull**）。踩坑：subprocess.run 无 capture 参数（capture_output）；--password-stdin 只传纯密码；stable 入参是完整引用（tag 取末段防 double-host） | **group-pool@47637307056 success：TAG_BIND 双 tag repunched→PULL_VERIFY zeek OK+ci-tag OK（runner 真实 docker pull 双通过）**。jenkins 侧（中国区边缘）同步延迟不阻塞（旧 digest 日期 tag 可拉；手工 PUT 中国区发起即时生效） |
| ghcr 行为档案 | —（观察记录） | ①同 digest 重复 push：ctr-enc 跳过 by-tag PUT，唯一可靠补救=主动 PUT manifest（与发起地域相关：中国区 PUT 即时全球可拉，美区 PUT 中国边缘同步延迟）；②packages versions API 视角残缺（有 version 无 tag/有 tag 无 version 均见）；③HEAD 与 GET 可不一致（HEAD 缓存假绿）；④docker API 路径=/v2/zeek-zhao/manifests/manifests/<tag>（IMAGE_NAME=manifests，第二段为 API 固定词） | 本任务 7 轮 dispatch 实测证据链 |

---

## 9. v1.2 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-06 | 任务书初版（四决策确认） |
| v1.1 | 2026-12-06 | 执行记录 MS-1~MS-6+F-61~F-67 缺陷链 |
| v1.2 | 2026-12-06 | F-68~F-73 终局：确定性自愈 push+docker pull 消费者终验；ghcr 行为档案（三面假绿/地域同步）；PULL_VERIFY 验收证据 |

| F-74~F-78 收尾链 | 7ddde45/F-76/F-77 诊断/根修/F-78 | F-74 consumer-kit BDD 门禁补 openpyxl==3.1.5（F-62 漏网）；F-75 orchestrator stdout 纪律（run 模式 stdout 只承载最终 JSON，人类日志与子进程输出走 stderr——.orch-result.json 恢复合法 JSON，本地 esp 组 e2e_assert 12/12 PASS）；F-76 ci_matrix 剥后缀兼容 e2e 贯通回填形态 ci<runid>-<日期>（8 形态断言）；F-77 补绑 PUT 4xx 带出错误体+OCI manifest 无 mediaType 字段时按 body 结构推断 Content-Type（盲 fallback docker v2 → MANIFEST_INVALID；private 桶 41 加密层 OCI manifest 62KB 实锤）；F-78 e2e repo init REPO_URL 镜像不可达回退官方源（美区 runner 清华 136s 超时） | main push 三绿（CI/consumer-kit/pool-e2e 47641270977/44/59）；private 单桶 47649133789 三 job 绿；14 桶 tag 抽查 13 活跃桶主+日期 tag 全可拉（ai 缺失=退役预期） |
| 并发对撞（过程教训） | — | group-pool.yml on: 实含 push 触发（manifests/** paths）；push 触发 run 与 workflow_dispatch 同秒创建时，concurrency cancel-in-progress 竞态互相取消双双死亡（三轮成对 cancelled 实锤）。规避=顺序化：push run 完成后再 dispatch | 47649133789 干净窗口 dispatch 全绿 |

## 10. v1.3 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.3 | 2026-12-06 | F-74~F-78 收尾链+并发对撞教训；13 桶正式 tag（main 产出）齐备+tag 可拉性抽查通过；M40 收口 |
