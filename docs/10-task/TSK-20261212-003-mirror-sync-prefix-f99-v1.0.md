# TSK-20261212-003-mirror-sync-prefix-f99-v1.0.md

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261212-003 |
| 版本 | v1.9 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（已确认，直接开工） |
| 状态 | 已归档/冻结（F-105 T4） |
| 分支 | refactor/v2-slim（FF 回 main） |

## 1. 任务目标（F-99 mirror 本地增量同步 + 镜像源前缀开关）

1. 新脚本 `tools/consume/mirror-sync.sh`：用法 `bash mirror-sync.sh <mirror根> [repos-only|--images-only] [--groups g1,g2]`（无参=both）。
   - **repos 模式**：遍历落位根 `*/*.git`（含 manifests.git），逐仓 `git fetch --prune` origin（origin 指向 GIT_URL_PREFIX + 真仓 URL；已存 origin 的直接 fetch 后核对 URL 前缀）；只增不减，不删本地分支/引用；失败收集继续，末尾同步报告（OK/FAIL/ahead 清单），有 FAIL exit 1。
   - **images 模式**：读 pool-stats.json / pool-restore.env 登记的 image:tag，skopeo（有则用）或 docker pull 校验可达性 + digest 记录（registry 用 GHCR_BASE）。
   - GIT_URL_PREFIX / GHCR_BASE 从 pool-restore.env / 环境读，缺省默认（空 / ghcr.io）。
2. pool-restore.env 生成模板加两字段（默认值保持现状，注释给可选列表）：
   - `GIT_URL_PREFIX=`（空=直连；可选 `https://cloudflare-github-proxy.zeek-zhao.workers.dev/https://github.com/`，拼完整原 URL）；
   - `GHCR_BASE=ghcr.io`（可选 `ghcr.nju.edu.cn`，替换主机头）。
   - checkout.sh 真仓回退 URL、restore-run.sh 镜像拉取路径统一改读；GIT_URL_PREFIX 为空时生成物默认输出与现状逐字节一致（BDD 逐字面断言同步改指向，只改指向不删校验）。
3. kit 打包：config.yaml kit.files 加 mirror-sync.sh；pool_kit README 提及；pool-tools 本地副本同步。
4. BDD 新增场景（不改旧场景文本）：SC-F99-01（repos-only 只增不减/prefix 注入/失败仓报告）、SC-F99-02（prefix 默认空逐字节一致 + 拼接防呆 https:// 去重 + GHCR 主机替换）。
5. 文档：GUIDE-main 补 §；LOG-20261212-005 留档。
6. 验收：全量 BDD 259+新增全 OK（仓库根跑）；绿即 commit+push（F-99: ...）；CI checks 过后 dispatch consumer-kit 重发 :kit。

## 2. 硬约束

- features 旧场景文本一个字不改；bdd 断言只许改指向不许删校验。
- checkout.sh 生成内容逐字节兼容面：GIT_URL_PREFIX 为空时行为与输出与现状一致。
- 提交身份 zeek.zhao；临时脚本用完即删。

## 3. 风险

| 风险 | 对策 |
|---|---|
| checkout.sh 文本被多个 BDD 步骤子串钉住 | 改动后逐断言核对，改指向保语义 |
| prefix 拼接歧义（主机头/CF 全 URL/尾斜杠） | prefix_join 单一实现 + --join 自检模式 + BDD 覆盖 |
| images 校验依赖网络 | digest 记录失败仅报告不中断 repos 同步 |

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-12 | 首版，用户确认后生效 |
| v1.1 | 2026-12-12 | F-99b：SKIP 改 XML 映射兜底 + FAIL 附 GIT_URL_PREFIX hint + GUIDE §6.1/README 更新姿势与排障（见 LOG-20261212-006） |
| v1.2 | 2026-12-13 | F-99c：落位写死 origin（真源 URL，gitee 双源仓取 gitee）+ 存量补写；mirror-sync 不改（见 LOG-20261213-001） |
| v1.3 | 2026-12-13 | F-99d：WARN 静音（仅 github 前缀冲突）+ FAIL 真实 stderr + GH_PAT 注入（私有仓，不落盘）+ pool-stats.json 落位/--stats + checkout-branch.sh 入 kit；根因：manifests.git 私有仓匿名 fetch 认证失败（见 LOG-20261213-002） |
| v1.4 | 2026-12-13 | F-99e：GIT_URL_PREFIX 机制整体下线（避免与 insteadOf 双前缀并存）；新增 tools/consume/github-proxy-config.sh（set/unset/status，5 域全局 insteadOf，key 掩码不落盘）；checkout.sh sync 后自动切分支（dest-branch→origin/HEAD→main/master，逐仓 ahead/behind）；mirror-sync 裸镜像报告去 ahead；真机 E2E + 事故恢复记录（见 LOG-20261213-003） |
| v1.5 | 2026-12-13 | F-99f：GHCR 镜像源取消连通性探测改编号菜单制（1=ghcr.io 直连默认，2~6=国内代理源，POOL_PROXIES 条目自动追加；选择写回 pool-restore.env GHCR_BASE 持久化，下次运行菜单默认=上次选择；--registry-base/--mirror 显式指定跳过菜单）；checkout.sh 内 checkout-branch.sh 三级查找序（同目录→pool-tools/→kit 工具目录生成期绝对路径，都没有才提示并列已查路径；真机反馈 kit 解包目录与 mirror 根分离导致旧单路径查找落空）；SC-F99F-01~05 新增，SC-B23 PTY 输入序列前置菜单项（删除解析源触发点移至组编号提示），SC-M24-04/SC-V2-05/06 断言改指向；GUIDE v1.6 §6/§6.1、README Q3 更新；本地全量 BDD 274 OK |
| v1.6 | 2026-12-13 | F-99g：GHCR 认证自适应——manifest 匿名先试，401 按 WWW-Authenticate realm 解析 token 端点换 token 重试，换不到则匿名兜底（kit_bootstrap/kit_pull/pool_restore 统一生效）；根因：ghcr.nju.edu.cn 等拉透代理无 /token 端点（匿名可拉），旧硬编码先取 /token 直接 404；真机 nju 实测 bootstrap+kit_pull OK、ghcr.io 直连回归 OK；SC-F99G-01~03 新增（fake registry）；GUIDE v1.7 §6 排障行（见 LOG-20261213-004） |
| v1.7 | 2026-12-13 | F-99h：用户真机旧版落位（manifests.git 种子 default.xml 在仓库根）跑新版 checkout.sh 报裸 fatal manifest not available——根因=旧数据+新脚本结构错位。修复：① checkout.sh 模板 init 前自检清单结构（git cat-file），init/sync 失败点全检查并输出「原因分析+建议动作」结构化块（rc=3，提示重跑安装器或 mirror-sync.sh 刷新、网络类走 github-proxy-config.sh set），启动打印脚本来源+安装器镜像版本；② 安装器启动检测旧结构种子→增量 fetch 真仓刷新清单结构（不删除既有裸仓/镜像，失败保留旧种子并警告）；③ 列表类临时文件改移 pool-tools/.trash/ 保留（不再 rm）；④ 提示话术优先推荐封装脚本（bash <mirror根>/mirror-sync.sh / checkout.sh <工作区> / github-proxy-config.sh set），裸 git 降级附录；⑤ SC-F99H-01~05 新增（含旧结构种子真实运行 rc=3 断言），全量 BDD 282 OK；真机 tmp 复现+修复后通过；GUIDE v1.8、README Q4（见 LOG-20261213-005） |
| v1.8 | 2026-12-14 | F-99j：工具包自更新链修复——--force（无条件重拉 :kit，绕过 digest 比对）与 --offline（跳过远端探测/GHCR/清单 fetch，复用本地工具包与已落位对象；两者互斥）；远端 digest 探测失败不再静默（打印沿用本地 kit 短 digest + --force/直连指引）；kit 更新落盘后 exec 重启新版安装器（原参数剔除 --force 防死循环，失败兜底提示）；checkout.sh 模板 3 处运行时 echo 去 F-97 字样（BDD 钉住）；SC-F99J-01~05 新增；GUIDE v1.9、README §四+Q5（见 LOG-20261214-001） |
| v1.9 | 2026-12-14 | F-99m：桶缓存与下载透明化——① .bucket-cache 桶缓存：fetch_repo_tar 按仓 tar sha256 存取（CACHE_HIT/CACHE_STORE/损坏回退），installer 落位与 pool_mirror 传 cache_dir，同镜像 digest 重跑大层零网络下载；② 下载透明化：http_blob DL_START/DL_DONE/进度心跳，manifests.git fetch 显式 DL 行（失败 hint 不含 GIT_URL_PREFIX 字样，保 F-99e 钉住）；③ kit 更新交互 [Y/n]（默认 Y 保留原文案，n 沿用并提示 --force）；④ --yes 从安装器透传 orchestrator→pool_mirror（非交互桶更新默认更新）；⑤ pool_mirror 输出桶缓存命中统计与缓存体积/手动清理说明，plan 加桶缓存统计行（无缓存不加行）；⑥ 缓存永不自动删除（SC-F99M-05 钉住）。SC-F99M-01~10 新增，全量 BDD 297 OK；GUIDE v1.10（见 LOG-20261214-002） |
| v1.10 | 2026-12-14 | F-99n：检出对象本地命中——① 真机实证 repo 自写 alternates 为死指针（<mirror>/<name>.git.git/objects 多拼 .git），对象全走网络；② checkout.sh sync 后逐仓追加正确真身行 <mirror>/<name>/objects（不删 repo 原行，预创建 PO 目录会破坏 repo init/clone，真机实证）；③ 协商 refs 预置：projects/<path>.git 写 refs/mirror-seed/head（对象经 alternates 链可达），fetch 协商把镜像提交当本地 have；④ 检出统计块【检出统计】逐仓 [本地对象]/[网络回退]（判定=alternates 行存在且目标目录真实存在）+仓数+.repo 体积+耗时+自查命令；⑤ 附录裸命令改 file:// 本地镜像为主、github 真仓等价回退（B13 pinned 串保留）；GUIDE §6.1 alternates 自查+sync 网络构成说明。SC-F99N-01~05 新增，全量 BDD 302 OK；213 真机 embedded 组对照：修复前 alternates 死指针实证、修复后 4/0 本地命中、sim-upstream fetch 协商 have 行含 seed sha（见 LOG-20261214-003） |
