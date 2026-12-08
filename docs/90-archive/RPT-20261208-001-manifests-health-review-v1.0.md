# RPT-20261208-001 manifests-health-review-v1.0

| 编号 | RPT-20261208-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待审 |
| 状态 | 已发布（供审阅） |

# manifests 项目健康检查报告

| 报告属性 | 内容 |
|---|---|
| 日期 | 2026-12-08 |
| 范围 | zeek-zhao/manifests（本地检出 /home/jenkins/zeek_work/manifests，分支 main HEAD 8ea687f） |
| 方式 | 只读审查：未修改任何代码、未执行任何修复操作 |
| 维度 | 分支管理 / 代码质量 / 文档 / 使用运维 / CI 基建 |
| 说明 | 用户给定的「[待补充:新目录路径]」为占位符，报告输出至 /home/jenkins/zeek_work/reports/ |

## 结论摘要

项目整体工程化程度较高（Excel 单一事实源、BDD 门禁覆盖广、依赖已钉版、E2E 链完备），但存在 **6 项 P0**（按维度计，含 4 项 CI 基建加固与 2 项核心缺陷）：核心两项为——真实 JWE 私钥已入库并被跟踪、文件权限不合规，构成凭证泄露（O-1）；pool-tools/ 与 tools/consume/ 两份 pool_restore.py 的 F-88 并发竞态修复不一致，离线 kit 副本仍是缺陷版且 checksums 指向旧版（C-1）。另 4 项 CI 基建 P0 为：第三方 action 未 pin SHA、全 workflow 无 timeout-minutes、调度任务缺重入保护且 pool-e2e 与 group-pool 的 concurrency 互相 cancel（I-1~I-3）。**P1 共 21 项**，集中在 GH_PAT 无回退、ghcr 封禁无产品化降级、CI 门禁绕过与权限偏大、活跃文档缺 ISO 文档头与阈值口径过期。**P2 共 28 项**，为质量债与文档一致性问题。

建议顺序：先处置 P0（轮换密钥 + 同步 F-88 修复），再收敛 P1（CI 加固与凭证回退），最后按迭代清理 P2。本报告只评审，不含修复动作。

| 维度 | P0 | P1 | P2 |
|---|---|---|---|
| 分支管理 | 0 | 2 | 3 |
| 代码质量 | 2 | 6 | 5 |
| 文档 | 0 | 3 | 6 |
| 使用/运维 | 1 | 4 | 9 |
| CI/基建 | 3 | 6 | 5 |
| **合计（去重前）** | **6** | **21** | **28** |

> 注：各维度存在交叉发现（如 ghcr 封禁、timeout、文档头），合计数按维度累加，实际独立整改项以正文各条为准。

---

## 1. 分支管理

### B-1【P1】CI 主门禁无分支白名单与合流门禁语义
- 问题：`.github/workflows/ci.yml:3-5` 为 `on: push:` + `pull_request:`，无任何 branches/paths 限定；其它 workflow 均有限定（consumer-kit.yml:17-26、excel-sync.yml:9-11、testenv.yml:10-14、group-pool.yml:63-66、pool-e2e.yml:26-28）。ci.yml 是执行 pre-commit/pyflakes/内链/BDD 的主门禁，却无「仅受保护分支允许合入」语义，合流安全完全依赖人工 FF 纪律，CI 层面不构成合流门禁；也无 concurrency 去重。
- 建议：把 ff-only 合流 + 分支白名单固化到 CI（PR 目标仅 main、linear 历史、required checks）；为 ci.yml 增加合理的 branches 过滤与 concurrency。

### B-2【P1】FF main 流程无自动化校验，文档声明与实际分支状态偏差
- 问题：AGENTS.md:10/:32 声明「活跃开发分支 image-pool-ghcr，合流方向 ghcr→main」且「历史分支已合并删除」；实际 `git branch -a` 中 image-pool-ghcr 仍存在且落后 main 153 提交，main-sync 落后 210 提交。任务书（TSK-041:10、TSK-040:9）记载「FF main」为人工操作，全库无 ff-only 校验脚本或规则。近期开发实际在 main 直推，`HEAD 8ea687f` 同时被 main/origin/main/pool-mirror-sync-b23-doc 四个 ref 指向。
- 建议：以 main 为事实基线统一文档表述；增加 ff-only 校验机制；合流后删除源分支。

### B-3【P2】大量历史分支残留
- 问题：本地 17 个非 main 分支、远端 20 个；除 `origin/excel/update-20261207-1942`（branch-only=1，有未合入提交）外均已完全合入。AGENTS.md 宣称「已合并删除」，但 B21/B23 又积累新残留，纪律退化。
- 建议：批量清理 branch-only=0 的已合并分支；核对并处理 Excel 分支遗留提交后删除。

### B-4【P2】归档白名单硬编码，每轮新任务书直接改门禁断言
- 问题：`tests/bdd_steps_pool.py:2545-2551` 硬编码 4 个 TSK 文件名白名单，git log 中 034a2e1、7b44edf 等提交均为「补白名单」以转绿，属「为过门禁而改门禁」。同时活跃文档断言 `len(active)==6` 与 `features/pool_docs.feature:38` 声明「恰 5 份」矛盾。
- 建议：改为基于命名模式的动态校验；统一活跃文档数量规则的单一来源。

### B-5【P2】workflow_dispatch 无环境审批，陈旧分支仍可手动触发发布
- 问题：`consumer-kit.yml:12-20` 允许在 image-pool-ghcr（落后 153 提交）手动触发构建推送；`pool-e2e.yml:241` 允许手动触发 L4（含 private 临时密钥解密），无 environment 审批。
- 建议：收敛 dispatch ref 白名单至 main；关闭陈旧分支手动发布入口；L4 加审批环境。

---

## 2. 代码质量

### C-1【P0】pool-tools/pool_restore.py 缺失 F-88 并发竞态修复，离线 kit 副本为缺陷版
- 问题：仓库两份 pool_restore.py。`tools/consume/pool_restore.py` 已含 F-88 修复（dup2 移入 `_DECODE_LOCK` 锁内，避免 worker 等锁期间被其它线程覆盖 fd3，子进程读他仓 payload → UnmarshalAny/hmac 不匹配，run 47871103445 实锤）；`pool-tools/pool_restore.py:275-281` dup2 仍在锁外（sha256 1a522942… vs f42bac7c…）。`pool-tools/checksums.txt:14` 登记的恰是旧版 hash。GH Actions 发布的 kit 经 consumer-kit.yml:115 只解析 tools/consume/ 版（修复版），但本地/离线 pool-tools/ 副本及 checksums 基准是缺陷版。BDD 回归 SC-M33-07 只检查 tools/consume 版，pool-tools 副本零覆盖。
- 建议：把 F-88 修复同步回 pool-tools/pool_restore.py；kit 打包与 checksums 建立单一权威源并加哈希一致性门禁；BDD 步骤遍历所有副本。

### C-2【P0】F-88 回归测试为脆弱的字符串位置比较，存在假绿风险
- 问题：`tests/bdd_steps_pool.py:1686-1694` 用 `s.index("os.dup2(fd, 3)")` 首次出现位置断言 `i_dup2 > i_lock`，非行为验证，留同名注释/改写法即误判。
- 建议：增加真实并发集成测试（jobs=4 + hmac 校验）；静态检查改用 AST/正则。

### C-3【P1】subprocess 普遍缺 timeout
- 问题：`tools/consume/pool_restore.py:720` tar 解包、`pool_orchestrator.py:527`、`pool_manifest_repo.py:46/394/421/450/454`、`tools/sync/accept_restore.py:187/193/205/218/228/241`、`tools/generate/check_snapshot_sync.py:70-73` 均无 timeout，命令卡住可永久挂起 CI/安装器。
- 建议：统一带 timeout 的 run helper（如 300s），捕获 TimeoutExpired 转失败项。

### C-4【P1】`_list_manifest` 的 urlopen 未显式传 timeout
- 问题：`tools/consume/pool_restore.py:826-855`（pool-tools 同）4 处 urlopen 仅靠全局 `socket.setdefaulttimeout(120)`；ghcr CDN 慢路径/匿名封禁期易长时间阻塞（TSK-041:43 记录 DENIED >3h）。
- 建议：全部 urlopen 显式传 timeout；对 DENIED/403 快速失败。

### C-5【P1】裸/宽泛 except 吞异常，门禁可假绿
- 问题：`tools/common/pool_installer.py:26/221`、`tools/generate/ci_matrix.py:34/42/141`（配置失败返空矩阵）、`check_snapshot_sync.py:46-47`（硬编码 retired 兜底）、`pool_restore.py:365-370`（HEAD 对账失败静默跳过）、`autofill_repos.py:63`。
- 建议：区分异常类型；至少 stderr 记录；门禁脚本 fail-closed。

### C-6【P1】XML 由字符串插值生成，缺转义
- 问题：`tools/common/pool_manifest.py`、`pool-tools/pool_mirror.py` 用 f-string 拼 project/remote/group/linkfile 进 XML，特殊字符 `& < "` 可生成非法 XML 或注入元素。
- 建议：用 ElementTree 构建并转义；BDD 加特殊字符夹具。

### C-7【P1】retired_images 双源维护
- 问题：`tools/common/pool_config.py retired_images()` 的硬编码回退与 `check_snapshot_sync.py:46-47` 独立硬编码同一份名单，需手工同步，漏改门禁即失效。
- 建议：移除硬编码回退，配置缺失即报错；常量集中单一模块。

### C-8【P1】pool-tools 副本零 BDD 覆盖
- 问题：tests/features 中步骤硬编码 tools/consume/ 路径；`grep -n 'pool-tools' tests/bdd_steps_pool.py` 仅 1 处菜单引用，缺陷版 pool_restore.py 不受保护。
- 建议：BDD 步骤参数化源路径，两棵目录跑同一断言。

### C-9【P2】ruff 配置不一致且过窄
- 问题：ruff.toml（target py310、select F/E4）与 pyproject.toml（target py311、无 select）并存；pre-commit 只查 F/E4，未启用 B/S 规则，裸 except、subprocess timeout、硬编码均不拦。
- 建议：合并单一配置，统一 target-version，渐进启用 B/S。

### C-10【P2】pool-e2e-quick 排期生效性依赖人工确认
- 问题：TSK-038:75/185/203 记载改名后需在 main 观察首跑；BDD 仅断言文件存在与关键字，不验证 cron/分支/disable。
- 建议：BDD 增加 cron/branches 断言；显式标注待人工首跑风险（不臆造已执行）。

### C-11【P2】ghcr 匿名封禁无快速失败
- 问题：TSK-041:43 记录匿名 token 端点 DENIED >3h；`pool_restore.py:56-110` 遇 DENIED 走通用 HTTPError 退避 5 次约 275s。
- 建议：401/403 DENIED 分类为不可重试，立即提示用 GH_PAT。

### C-12【P2】临时文件清理个别路径无兜底
- 问题：`pool_restore.py:676-722` 主路径有 finally 清理，但 `_list_manifest:851` 覆写同一 probe.tgz；`accept_restore.py` --landing /tmp/acc 不验证/不清理。
- 建议：明确调用方清理责任；统一 tempfile + atexit。

### C-13【P2】shell 脚本静默降级约 7 处
- 问题：`tools/consume/pool-installer.sh:36/298/362/386/524/664/682` 附近异常吞噬/|| true 无日志。
- 建议：所有 swallow 分支输出 stderr 说明。

---

## 3. 文档

### D-1【P1】活跃 5 份人工文档全部缺 ISO 文档头与变更记录
- 问题：AGENTS.md:50 要求每份文档含编号/版本/日期/编制/审核/状态并维护变更记录；实测 5 份 GUIDE + DSN-overview 均直接从 `# 标题` 开始（已验证 head 输出）。
- 建议：补统一文档头与变更记录；DSN 补审核状态（§6 规定审核通过后方可实施）。

### D-2【P1】归档文档多份缺文档头，3 份版本与文件名/记录不一致
- 问题：REF-20261128-001~004 等无一级标题/文档头；TSK-041 文件名 v1.0 而头 v1.1；DSN-017 文件名 v1.0 而头 v1.1；DSN-001 文件名 v1.4 而头 v0.5；REF-009 头 v1.0 而状态/§9 写 v1.1。
- 建议：补头并让文件名版本与最新版本一致；把一致性校验纳入 CI。

### D-3【P1】活跃文档与权威配置矛盾：5GB 自动拆桶 vs 8GB 仅告警
- 问题：config/config.yaml:35-36 已改为 B20/R08「桶体积仅告警、repo_max_gb=8」；但 `GUIDE-config-reference.md:32` 仍写 image_split_gb=5 自动拆、`DSN-overview.md:47/51/128` 仍写 5GB 流程；GUIDE-excel-to-manifest.md:37 已是正确 8GB 口径。已实测验证。
- 建议：更新两本活跃文档阈值与流程，删除已退役 big_repo_mb 口径。

### D-4【P2】README 目录布局描述不实
- 问题：README.md:40 声称 docs/ 有 00-guide/10-task/... 七个顶层目录及 10-task/archive/；实际顶层仅 00-guide/20-design/90-archive/，README:10-20 自身又正确列 5 份活跃文档，自相矛盾。
- 建议：改为真实两层布局说明。

### D-5【P2】归档断链且内链校验漏检相对路径
- 问题：GUIDE-20261204-003:13、GUIDE-20261204-008:66、REF-20261128-002:148/160 指向不存在文档；`tools/generate/check_md_links.py:17` 的 LINK_RE 只匹配 `docs/` 开头路径，相对链接绕过校验（实测 check_md_links.py 输出 OK）。
- 建议：修复/标注失效链接；扩展校验支持相对路径。

### D-6【P2】归档分支口径与 AGENTS.md 冲突
- 问题：GUIDE-20261204-008:9 仍写 image-pool-ghcr 为适用分支，AGENTS.md:32 称历史分支已删除、main 为基线。
- 建议：归档文档头标注「历史口径，已合入 main」。

### D-7【P2】GUIDE-git-push-cn 的 SSH 优先口径与全站 HTTPS 退役冲突，且引用不存在路径
- 问题：该指南 :12/:16/:75 以 SSH over 443 为首选，README.md:115/147 与 GUIDE-repo-download-sync.md:28 明确 SSH 退役；:79 要求写 logs/ 目录（不存在），:82 引用宿主私有路径 /root/.zeek-git-env.sh。
- 建议：限定本文仅适用 push 加速场景；修正日志路径；泛化私有路径。

### D-8【P2】GUIDE-restore-oneclick 参数表与 CLI --help 不一致
- 问题：:79-97 参数表漏 --jobs/--registry-base/--no-progress（:55 正文提到 --no-progress）；:35 写「17 行菜单」而现行活跃桶 13 个。
- 建议：同步参数表与菜单口径。

### D-9【P2】归档 size 列口径未标注失效
- 问题：GUIDE-20261204-003:39 仍描述仓库大小列，TSK-038/039 已退役该列；归档缺失效标注。
- 建议：文档头状态标注历史口径。

---

## 4. 使用/运维

### O-1【P0】真实 JWE 私钥已入库，.gitignore 未忽略 .secrets/，权限不合规
- 问题：已实测验证：`.gitignore`（12 行）无 `.secrets/`；`git check-ignore -v .secrets .secrets/*` rc=1（不被忽略）；`git ls-files -s .secrets` → `100644 ... .secrets/jwe.key`（已跟踪，随提交 70ed31b 入历史）；文件首行 `-----BEGIN PRIVATE KEY-----`（真实 PKCS8 私钥，1704 字节）；`stat` 目录 775、文件 664，而 AGENTS.md:37 要求 600、README.md:36 称「私钥内容绝不入库」。任何有仓库读权限者可解出全部 private 加密层。
- 建议（本次未执行）：立即轮换密钥对并重构建所有 private 镜像；`.secrets/` 加入 .gitignore 并 `git rm --cached`，清理历史；chmod 600/700；pre-commit 加私钥特征扫描。**仅删文件不够，必须轮换。**

### O-2【P1】交互菜单双源：解析用旧 .groups.txt
- 问题：`pool-tools/pool-installer.sh:499-508` 菜单来自 MENU_TSV（快照派生），:530-533 非交互校验用同源 AVAILABLE_GROUPS，但交互分支 :601-605 把 `.groups.txt` 传给 parse_group_selection；`.groups.txt` 只在快照不可读时生成且 :483 每次清理。菜单可读但 groups 文件缺失时按编号选组失败；tools/consume 版已修为单一源，pool-tools 副本未同步。
- 建议：交互解析统一取 MENU_TSV 首列；同步两份脚本。

### O-3【P1】GH_PAT 缺失/失效无回退，错误文案误导
- 问题：`tools/common/pool_config.py:92-94` 唯一来源为环境变量 GH_PAT；`pool_restore.py:97-111` 匿名 401/403 才用 PAT Basic 重试，失败统一报「未提供 GH_PAT？」——PAT 失效（401 Bad credentials）也报未配置；`tools/build/pool_build.py:82-86` 无 PAT 直接报错。全仓无 `gh auth`/文件回退。TSK-039:53-54 记载 PAT 已于 2026-12-07 失效（401）、且缺 read:packages（403），风险已实际发生。
- 建议：建立 env GH_PAT → gh auth token → .secrets/pat（校验 600）回退顺序；区分「未配置」与「失效/权限不足」提示。

### O-4【P1】ghcr 匿名封禁无产品化降级
- 问题：TSK-041:43 记录 ghcr 对本 IP 匿名 token 端点 DENIED >3h。installer `probe():236` 把 403 视为不可用；:648-649 拿不到 tags 直接 fail 5，不区分 DENIED 与网络故障；:255-257 --yes 探测失败仍直连。导致每日 pool-e2e-quick 假红、用户误判。
- 建议：fail 5 文案区分 DENIED；冒烟对 DENIED 软失败/重试；修正 :255-257 不准确注释。

### O-5【P1】kit README（pool_kit.py 模板与 pool-tools/README.txt）命令错误
- 问题：已实测：`tools/common/pool_kit.py:36/40` 与 `pool-tools/README.txt:48/52` 用 `python3 pool-installer.sh ...`，而该文件是 bash 脚本（shebang `#!/usr/bin/env bash`），按文档首条命令即 SyntaxError；FAQ（README.txt:69、pool_kit.py:57）引用已删除的 `--key`，实际应为 `--key-dir`；README.txt:62 用 ghcr.io 作为 `repo init -u`（非 git URL），:64 才是正确 file:// 形式。
- 建议：改为 `bash pool-installer.sh`；`--key`→`--key-dir`；修 repo init URL；重跑 consumer-kit.yml 刷新 kit。

### O-6【P2】--yes 无 -y 短选项；非 TTY 判定不对称可致 CI 假绿
- 问题：installer:119 只认 --yes；:125-130 把「给了 --group 但没 --yes」视为非交互跳过 usage，:239-241 却只在 --yes 时强制校验 --group，:704-709 只在 --yes 时加密仓无 key 阻断。CI 常见 `--group` 无 `--yes` 且含加密仓时走交互 read，非 TTY 下 ask()(:188-194) exit 0——静默成功、未落位。
- 建议：非 TTY + 已给 --group 自动置 ASSUME_YES；ask() EOF 返回非 0。

### O-7【P2】all 语义不一致
- 问题：:541-546 非交互 `all` 只精确匹配，不支持 `all,robot`；交互分支 :595-599 亦仅 picks==all。
- 建议：文档明确 all 只能单独用，或支持混合。

### O-8【P2】pool-e2e-quick 时间与覆盖缺口
- 问题：cron 0 21 * * *（北京 05:00）避开封禁窗口，但不覆盖 PAT 失效/封禁场景；TSK-038:203 记载改名后需观察首跑，无证据表明已完成。
- 建议：确认 main 上首跑记录；增加 PAT 注入可选 job。

### O-9【P2】Issue #24 在仓库内无任何记录
- 问题：全仓无 "#24"/"Issue 24" 引用，仅有 #18/#19 与 ghcr DENIED 记录；无法评估其影响。
- 建议：确认后建 TSK/LOG 留档或忽略。

### O-10【P2】私钥权限无代码强制
- 问题：installer key_dir_probe():217-225 只检查文件存在，无 chmod 校验；pool_restore.py 解密路径亦无。600 要求仅文案。
- 建议：加 stat 校验，非 600 拒绝或告警。

### O-11【P2】Dockerfile.testenv 系统包未钉版
- 问题：:9 `FROM ubuntu:24.04` 浮动 tag；:17-21 apt 包无版本；容器内缺 PyYAML/openpyxl（外层 testenv.yml:34 才装），与 ci.yml 门禁环境不一致。
- 建议：基础镜像 pin digest；锁 apt 版本；统一依赖安装。

### O-12【P2】pyproject.toml 无项目元数据，Python 基线不一致
- 问题：pyproject.toml 仅 `[tool.ruff]` target=py311，而 README.txt:3/pool_kit.py:24 声明 python3.10+，ruff.toml 又写 py310；无 lock。
- 建议：统一版本基线，补 [project] 与 lock 文件。

### O-13【P2】usage 与 kit README 示例 --group smoke 为已退役桶
- 问题：pool-installer.sh:104、README.txt:52、pool_kit.py:40 用 smoke，而 :518-526 退役名单含 smoke、:549-552 非交互直接 exit 2。
- 建议：改用活跃桶（esp/robot,vue/zeek）。

### O-14【P2】私钥放置口径冲突
- 问题：pool-installer.py:111 建议私钥放 ./pool-tools/jwe.key，但该目录被 .gitignore 忽略且 kit 会重拉覆盖；与 O-1 的 .secrets 口径不一致。
- 建议：统一推荐 --key-dir ~/.secrets（600）。

---

## 5. CI/基建

### I-1【P0】所有第三方 action 未 pin 到 SHA（仅 @v4/@v5 大版本）
- 问题：ci.yml:12/15、testenv.yml:32、pool-e2e.yml 9 处、group-pool.yml 5 处、consumer-kit.yml 3 处等全部为 `@v4/@v5` 浮动 tag，供应链投毒免疫弱。
- 建议：用 dependabot 或 pin commit SHA 并注释版本。

### I-2【P0】全部 workflow 无 timeout-minutes
- 问题：10 个 workflow 全文无 timeout-minutes；full E2E（pool-e2e.yml:72-73 约 10GB）、group-pool（12GB 预算）等长任务可无限占用 runner。
- 建议：每个 job 加 timeout（quick 30 / full 90 / group-pool 120）。

### I-3【P0】调度任务缺重入保护，且 pool-e2e 与 group-pool concurrency 互相 cancel
- 问题：仅 group-pool.yml:82-84 有 concurrency；pool-e2e.yml（:36 注释自认撞车却未落实）、pool-e2e-quick.yml、pool-drill.yml、excel-sync.yml 均无。更严重的是 pool-e2e 经 workflow_call 调用 group-pool（pool-e2e.yml:109-119），二者共用 group-pool 同一 concurrency key，定时刷新与 E2E 构建会互相 cancel。
- 建议：各 workflow 顶层加 concurrency 按触发源区分；被调用的 group-pool 用独立 group key。

### I-4【P1】主门禁未显式跑 ruff
- 问题：ci.yml:20-34 只跑 pre-commit/pyflakes/内链/BDD；ruff 仅在 .pre-commit-config.yaml:40-47 间接调用，配置被改或 hook 跳过即静默消失；tests/ 无 pyflakes 覆盖。
- 建议：ci.yml 增加显式 `ruff check ... tools/ tests/`。

### I-5【P1】BDD 大面积跳过 publish-state，门禁语义漂移
- 问题：ci.yml:31、testenv.yml:38、group-pool.yml:101 均设 BDD_EXCLUDE_TAGS=publish-state，相关场景全部不验证；`tests/test_bdd_features.py:23-27` 对步骤模块 import 失败静默 pass。
- 建议：publish-state 改独立非阻断 job 输出警告清单；记录排除数量。

### I-6【P1】artifact 无 retention-days，临时 JWE 私钥长期驻留
- 问题：pool-e2e.yml:99-107 上传 e2e-jwe-key（私钥）无 retention-days（默认可达 90 天）；:201-210、pool-drill.yml:43-49 同。
- 建议：retention-days 1~3；私钥仅 job 内传递。

### I-7【P1】ghcr 限流/封禁未纳入 CI 容错
- 问题：pool-drill.yml:26、pool-e2e-quick.yml:38 的 kit_pull.py 走匿名 token，无 GH_PAT 回退、无重试退避（TSK-041:43 已发生 DENIED）。
- 建议：消费侧 job 注入 GH_PAT（packages: read）+ 指数退避。

### I-8【P1】[skip ci] 绕过 CI 门禁
- 问题：excel-sync.yml:85、excel-autofill.yml:60 提交带 `[skip ci]`，git log e2457fe 实证；Excel 自动生成的 manifest 改动不经过 ci.yml 校验。
- 建议：去掉 [skip ci] 或触发轻量 check workflow；push 加 concurrency。

### I-9【P1】分支门禁覆盖不全
- 问题：group-pool.yml:63-72 仅 main push + 特定路径；image-pool-ghcr 是 AGENTS.md 声明的活跃分支却不在 group-pool 触发范围；testenv.yml:13 硬编码临时分支 feat/b16-testenv-oneclick。
- 建议：统一分支策略（main 为基线）；移除临时分支白名单。

### I-10【P2】权限整体偏大
- 问题：excel-*.yml 顶层 `permissions: contents: write` 对只读步骤生效；GH_PAT 作为 env 暴露给整个 job（pool-e2e.yml:125/346、group-pool.yml:105/133/164/306）。
- 建议：job 级 read，commit 步骤独立 job 覆盖；secrets 只注入需要的 step。

### I-11【P2】依赖安装不统一、无 pip 缓存
- 问题：consumer-kit.yml:48、group-pool.yml:96 硬编码 PyYAML/openpyxl 版本（与 requirements.txt 重复）；无 setup-python cache。
- 建议：统一 `pip install -r requirements.txt`；加 cache: pip。

### I-12【P2】Dockerfile.testenv 基础镜像未 pin digest
- 问题：:9 FROM ubuntu:24.04 漂移；与门禁环境不一致（见 O-11）。
- 建议：pin digest；按需补依赖。

### I-13【P2】缓存 key 未含工具链版本
- 问题：consumer-kit.yml:84-87、group-pool.yml:200-207 的 imgcrypt/containerd 缓存 key 未含 libc/toolchain；runner 全部 ubuntu-latest 环境漂移。
- 建议：key 含 go-version/hashFiles 或固定 runner 标签。

### I-14【P2】日志脱敏不足
- 问题：consumer-kit.yml:173-174 异常 note 截 60 字符进日志，若含 token 片段可能泄露。
- 建议：统一过滤 Authorization/token 关键词。

---

## 正面观察（不臆造问题）

- 未发现明文 token/ghp_/password 硬编码；token 均走环境变量或仓库外读取（符合 AGENTS.md §4）。
- 未发现 shell=True；subprocess 用参数列表，注入风险低。
- 主要 HTTP 路径均带 timeout（仅 `_list_manifest` 遗漏）。
- requirements.txt 已钉版（openpyxl==3.1.5、PyYAML==6.0.2）；各 workflow 版本一致。
- README.md:46-52 Quick Start 命令经核对有效；git 工作区干净；分支 remote/merge 追踪配置正确。
- BDD 有 21+ feature 覆盖广，pre-commit 有 XML/JSON/快照/catalog 一致性钩子，门禁基础完备。
- 无 workflow 级 continue-on-error 绕过；无 secrets 明文。

## 审阅提示（本报告未执行任何操作）

1. P0-1（O-1）密钥泄露：必须轮换而非仅删除；请由有权限者在受控环境处理。
2. P0-2（C-1）代码副本不一致：涉及离线 kit 正确性，建议作为下一任务单独走任务书流程。
3. 报告中所有「建议」均为待执行，未声称已验证/已安装/已生效。
