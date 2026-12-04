> **已归档 · 已被取代**：本文历史留档，内容已并入 M1 常规 repo 下载与同步手册（GUIDE-20261204-004）、M3 Excel 维护与 manifest 自动更新（GUIDE-20261204-006）。请优先阅读新版手册；本文件仅在追溯历史时使用。

# GUIDE-20261128-001 manifests 清单工程使用说明

| 文档编号 | GUIDE-20261128-001 |
| --- | --- |
| 版本 | v1.3 |
| 日期 | 2026-11-28 |
| 作者 | zeek.zhao（Agent 代笔） |
| 状态 | 已发布 |

本说明面向需要维护 `zeek-zhao/manifests` 清单或新增仓库的协作者，覆盖清单结构、字段含义、同步流程与统计表用法。

## 1. 工程定位与数据流

`manifests` 是多仓库 repo manifest 管理工程。**`catalogs/manifests.xlsx` 是唯一数据源**，其余一切产物均由工具生成：

```
manifests.xlsx ──generate_manifests.py──▶ manifests/*.xml（repo 清单）
       │            └─catalog_to_markdown.py──▶ docs/90-archive/catalog.md（人类可读目录）
       └─validate_manifests_xlsx.py --export-json──▶ manifests-excel-snapshot.json（PR 审阅视图）
```

- `manifests-excel-snapshot.json`：生成器导出的机器可读快照（中文直出），仅为 PR 审阅提供 diff 视图，**不是数据源**，请勿手改。
- `docs/90-archive/catalog.md`：生成产物，请勿手改（pre-commit 强制校验一致性）。

## 2. Excel 清单结构（6 个 Sheet）

| Sheet | 用途 | 维护方式 |
| --- | --- | --- |
| `repos` | 主表，每个仓库一行（130 行 + 末尾合计行） | 人工/自动化混合 |
| `remotes` | 平台 URL 映射（fetch/push/代理），4 平台 | 人工，行内零 URL |
| `config` | 全局键值（self_owner/use_proxy_https/quickstart 两键；default_protocol 已随协议列退役删除，TSK-015） | 人工 |
| `readme` | 流程说明 + 字段字典 + 填写指引 | 人工 |
| `统计` | 自动统计（公式），同时维护标签分类清单 | 公式自动 + 分类清单人工 |
| `动态统计` | GitHub API 实时拉取的仓库指标（stars/forks/size/pushed_at）+ 4 张原生图表 | `tools/stats_report.py` 全权重建，勿手改 |

`repos` 主表 17 列（TSK-015 删除协议列、仓库属性移至原协议位置）：

- **结构列（自动维护，人工勿改）**：`name`（owner/repo.git，唯一键）、`path`（检出路径，自有行空则自动补 `project/<repo>`）、`branch`（自有行以 API default_branch 为准）、`platform`（gitee/github/gitlab/yoctoproject，外键→remotes 表）、`description`（自有行来自 API）。**协议列已删除（TSK-015）：全站统一 HTTPS remote，不再维护逐仓协议**。
- **知识列（人工维护，自动化永不覆盖）**：`purpose` 仓库用途、`contents` 主要内容、`relations` 仓库间关系。
- **管理列（人工维护/半自动）**：`仓库属性`（public/private 英文值域，位于第 5 列/原协议位置；自有行由 excel-sync 从 GitHub API 直接写入）、`标签分类`（统一 14 分类体系，下拉=内联枚举+`TagCategories` 命名区域双保险，清单维护于「统计」sheet）、`仓库大小(MB)`（TSK-013 起单位 MB=round(KB/1024,1)；自有行由 excel-sync 刷新；gitee/gitlab/yoctoproject 无公开 API 字段留空）、`suggested_action`、`note`。
- **扩展列**：`topic`、`language`、`groups`（逗号分隔；生成时自动追加 `platform`/`topic`/`visibility-{public|private}` 派生组，见 §5.2）、`linkfiles`（`src:dest` 分号分条）。
- **表结构（TSK-009/015）**：第 1 行=表头、第 2 行=列说明（灰底斜体，`--normalize` 自动重写）、第 3 行起=正式数据；**末行为「合计」行（TSK-015）：仓库大小(MB) 列 SUM 公式统计全表大小，`--normalize` 幂等重建，四工具按哨兵自动跳过，新增行由 sync 插入合计行之前**；列宽三级紧凑（TSK-015：长文本列 26 封顶 / 普通列 18 / 窄值列按内容，说明行文本不参与列宽计算），长文本列（name/path/groups/linkfiles/description/purpose/contents/relations/suggested_action/note）单元格内换行完整显示。**表头筛选（TSK-014）**：repos/remotes/config/readme/动态统计 五表第 1 行均启用 **AutoFilter 筛选**——点击表头箭头即弹出筛选菜单，自动列出该列全部去重值，勾选后**隐藏不匹配的行**（Excel/WPS 原生行为，无需预定义值）。**数据行下拉（TSK-009/013）**：第 3 行起各列保留数据验证下拉（结构化列按值域内联枚举，自由文本列配「（自由填写）」占位，值域超 255 字符自动写「下拉源」辅助 sheet 并以 `DD<n>` 命名区域引用）；第 2 行说明行不参与 DV 与筛选值列表之外的一切交互。**兼容性要点（TSK-012）**：openpyxl 会强制为每个 DV 写出 `showDropDown` 属性——Excel 对其语义反转（0=显示箭头）而 WPS 等按字面义处理（0=不显示）；因此 `validate --normalize` 保存后会通过 zip 后处理剥除该属性并自检（DV sqref 仅覆盖第 3 行起、无 x14 残留），保证 Excel/WPS 双端正常。**任何对 manifests.xlsx 的 openpyxl 读写（sync/stats_report 等）都会把该属性写回，normalize 必须是工作簿的最后一个写入者**（excel-sync 工作流已按此顺序编排）。

维度产物规则：生成列自动追加 platform/topic 到 groups；slug 规则见 REF-004。

**双轨分工（TSK-010 #9）**：`topic`（生成列）是 by-topic 维度清单文件与 groups 派生属性的数据源（manifest 拉取维度，技术栈/生态语义）；`标签分类` 是管理统计维度（业务属性，只进统计与 catalog.md，不进 manifest）。两轨经 TSK-010 清理后重叠组已移除（sample/project/c++/qemu/ops），groups 列允许留空（该仓不参与 topic 维度拉取，仍由标签/语言/平台覆盖）。详见 REF-20261128-007。

## 3. excel-sync 同步流程

excel-sync 为**人工触发**的 GitHub Actions 工作流（`.github/workflows/excel-sync.yml`）：

1. 在 GitHub 仓库 Actions 页选择 `excel-sync` → `Run workflow`；
2. 工作流执行：`sync_self_repos.py`（按 §8 六策略抓取名下仓库，刷新 branch/platform/description/仓库属性，追加新仓库（插入合计行之前）；无 `GH_PAT` Secret 时仅做确定性重建并警告跳过）→ `stats_report.py`（刷新「动态统计」sheet 与 4 张图表）→ `generate_manifests.py --excel` 重建清单 → `--check` 校验 → 有差异才自动提交 `chore(manifest): regenerate from excel [skip ci]`；
3. 拉取 main 获取结果。

配套 `excel-validate.yml`（人工触发）：基于指定 base 建临时分支 `excel/update-<时间戳>`，规范化 Excel（冻结首行/列宽/暗色主题/下拉）后单提交推送，人工合并。CI 永不删除分支。

### 3.1 excel-autofill 新仓库自动填充（TSK-015）

人工触发 `.github/workflows/excel-autofill.yml`（入参 `repo`=单仓过滤，`dry_run`=预览）：`autofill_repos.py` 扫描 github 平台行的空字段（branch/platform/description/仓库属性/仓库大小(MB)/language）逐行调 GitHub API 填充（language 按 API 主语言映射既有 slug 体系，无主语言→mixed）→ normalize → 重建清单 → `--check` → 有差异自动提交 `chore(excel): autofill repo fields [skip ci]`。本地等效：`GH_TOKEN=<PAT> python3 tools/autofill_repos.py [--repo owner/repo.git] [--dry-run]`。知识列（purpose/contents/relations/标签分类）**永不自动填写**，留人工（Actions 环境无 LLM 凭证，采用 API+规则自动化并如实标注）。

本地等效命令：

```bash
python3 tools/generate_manifests.py --excel            # 重建清单
python3 tools/generate_manifests.py --excel --check    # 一致性校验
python3 tools/validate_manifests_xlsx.py               # 结构与规则校验
python3 tools/validate_manifests_xlsx.py --normalize   # 规范化（含暗色模板）
python3 tools/catalog_to_markdown.py                   # 重生成 docs/90-archive/catalog.md
GH_TOKEN=<PAT> python3 tools/sync_self_repos.py --dry-run  # 同步预览
GH_TOKEN=<PAT> python3 tools/stats_report.py               # 刷新动态统计与图表
pre-commit run --all-files
```

## 4. 统计表用法

「统计」sheet 全部为公式（`COUNTA`/`COUNTIF` 引用整列），随 repos 表数据自动刷新，无需手动更新：

- B3 仓库总数 = `COUNTA(repos!$A:$A)-2`（扣表头与列说明行）；
- B4/B5 public/private 仓库数、B6 public 占比；
- A9 起平台分布（各平台仓库数）；
- A14 起**标签分类清单**：A15:A28 为 14 个分类（v1.1 移除「待整理」，原唯一成员 alpu 清空标签待人工归类），B 列 `COUNTIF(repos!$O:$O, A行)` 计数。**该区域是「标签分类」下拉的单一维护点**——新增分类只需在 A 列插入一行并同步扩下拉引用区间（`validate --normalize` 会重建下拉）。

### 4.1 动态统计与图表（TSK-010）

「动态统计」sheet 由 `tools/stats_report.py` 全权重建（幂等，每次整体重建该 sheet）：

- 数据区：130 行全列（name/platform/标签分类/仓库属性/stars/forks/size_MB/pushed_at），仅 github 平台行调用 GitHub API 实时拉取指标（gitee/gitlab/yoctoproject 无等价公开统计 API，留空；见 REF-006 §5）；size 单位自 TSK-013 起为 MB；
- 图表：标签分类分布条形图、平台分布饼图、size Top15 条形图、public/private 饼图（openpyxl 原生图表，打开 Excel/WPS 即渲染）；
- 辅助区（J 列起）：`COUNTIF` 公式随数据区自动更新，为图表数据源（避免图表跨 sheet 引用的兼容性问题）；
- 刷新方式：excel-sync 工作流自动刷新，或本地 `GH_TOKEN=<PAT> python3 tools/stats_report.py`；
- 上游已删除的仓库：其 Excel 行将被 excel-sync **自动删除**（TSK-011，认证列表为唯一真源）；动态统计仅包含现存仓库。

## 5. 代码拉取方式

清单 remote 以 HTTPS 为主；私有仓库（仓库属性=私有，生成组 `visibility-private`）拉取前需先完成认证。

### 5.1 认证方式（四选一）

**统一经镜像池获取（默认路径，M19 起）**

仓库内容不再从 GitHub 直接下载。镜像池（ghcr.io/zeek-zhao/manifests）
按组分发全部仓库的裸仓本体：

```bash
# 离线落位（详见 GUIDE-20261128-017-pool-consume-v1.7）
# 大仓（>500MB，如 ApolloAuto/apollo）：独立镜像 manifests:robot-apollo-big（浅仓），同一套 pool_mirror 工具
pool_mirror.py --image ghcr.io/zeek-zhao/manifests:<组> \
  --meta ghcr.io/zeek-zhao/manifests:<组>-meta \
  --all --mirror-root ~/mirror
git clone file://$HOME/mirror/<组>/<仓>.git        # 或 repo init -u file://…/pool-manifest.xml
```

维护者直连上游（push/同步场景）请参阅 GUIDE-20261129-001-image-pool-operations-v1.3.md。

### 5.2 拉取范围（三种）

**单仓库**：`repo sync` 后跟清单中的 path 或 name。

```bash
repo init -u git@github.com:zeek-zhao/manifests.git -b main -m manifests/default.xml
repo sync esp/esp32_100ask_project
```

**指定组**：按组批量拉取统一走**维度清单**（跨 repo 版本最可靠）；每个 project 的 `groups` 属性内嵌 `platform/topic/visibility-{public|private}`，便于自研脚本按组过滤。

```bash
repo init -u git@github.com:zeek-zhao/manifests.git -b main \
  -m manifests/generated/by-topic/robot.xml        # 例：robot 组
repo sync -j30
# 私有仓：用 by-owner/zeek-zhao.xml（认证后）或按 visibility-private 组过滤 name 逐仓 clone
```

**全部仓库**：

```bash
repo init -u git@github.com:zeek-zhao/manifests.git -b main -m manifests/default.xml
repo sync -j30 -c    # default.xml 聚合全部维度；-c 仅拉当前分支
```

## 6. 新增仓库操作指引

1. **自有仓库**：无需手改 Excel——推送/创建到名下后触发 excel-sync 即自动追加；随后人工补知识列（purpose/contents/relations）与标签分类。
2. **外部仓库**：在 repos 表末尾追加行，至少填 `name`（owner/repo.git）、`path`、`branch`、`platform`、`topic`、`language`；建议补知识列与标签分类；URL 一律加到 remotes 表，不得写入行内。
3. 本地校验：`pre-commit run --all-files` 全绿后再提交。

## 7. 文档目录结构（ISO 命名 `<类型>-<YYYYMMDD>-<序号>-<slug>-v<major>.<minor>`）

| 目录 | 类型 | 内容 |
| --- | --- | --- |
| `docs/00-guide/` | GUIDE | 使用说明、快速上手 |
| `docs/10-task/` | TSK | 任务书（每任务一份） |
| `docs/20-design/` | DSN | 设计文档（含决策点，评审后才实施） |
| `docs/30-plan/` | PLN | 落地计划 |
| `docs/40-log/` | LOG | AI 操作日志（逐步记录） |
| `docs/50-report/` | RPT | 汇报文档 |
| `docs/60-reference/` | REF | 架构/钩子/关键字等参考 |
| `docs/90-archive/catalog.md` | — | 生成产物（工具路径硬编码，留根） |

## 8. FAQ

- **快照与 Excel 不一致怎么办？** 快照由生成器导出，不一致说明有人手改了快照；恢复方式 `python3 tools/generate_manifests.py --excel --export-json`。
- **私有仓公开/私有如何判定？** 自有行由 excel-sync 从 GitHub API（`/user/repos`，需 `GH_PAT` Secret）直接写入 public/private 英文原值；外部行默认 public（gitee 平台行无 API 数据保持既有值）。
- **协议列去哪了？** TSK-015 已删除：全站统一 HTTPS，remote 名一律 `{platform}_https`，git 协议与代理分支退役（仓库大小列用于浅/深拷贝决策，见 REF-008）。
- **分支规范？** 多分支开发；Issue/PR 必须标注所属分支；提交身份仅 zeek.zhao。
变更记录：
- v1.3（2026-11-29）：M19 mirror 流程主线重构——删除「直接下载仓库」教程（gh/SSH/HTTPS clone 三段），§5.1 统一改为镜像池获取路径（pool_mirror 落位 + file:// 使用）；维护者直连场景收敛至 operations 手册。
