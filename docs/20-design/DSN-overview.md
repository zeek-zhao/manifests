# 整体设计说明 · manifests 多仓库代码分发工程

| 文档属性 | 内容 |
|---|---|
| 编号 | %s |
| 版本 | v1.1 |
| 日期 | 2026-12-11 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | {{USER_NAME}} |
| 状态 | 生效中 |

## 1. 工程定位

把分散在多个平台（GitHub/Gitee/GitLab/yoctoproject）的仓库，用一份 Excel 作为事实源，生成统一清单，并通过两条路径可靠分发到使用者机器。

- 事实源：`config/data/manifests.xlsx`（仓库属性、分组、体积、知识列）。
- 数据基线：132 仓（公开 90 / 私有 42）；`zeek` 组覆盖 63 个自有仓。
- 两条消费路径：标准 `repo` 清单（联网）、一键还原 + 本地落位（离线/受限）。

## 2. 总体数据流（全链路，TSK-20261211 更新）

```mermaid
flowchart TD
    subgraph CI[CI 工作流（GitHub Actions，全 ubuntu-latest）]
        SYNC[excel-sync 定时<br/>周一 10:00 北京时间<br/>GitHub REST → Excel/快照] --> CHK[checks 门禁<br/>BDD + 清单校验]
        CHK -->|push main 自动| CK[consumer-kit<br/>组装并发布工具集镜像]
        CK --> BB[bundle-build 手动 dispatch<br/>快照→逐桶构建→推 ghcr]
        REL[release-pool 定时<br/>周六 05:00 北京时间<br/>build_images 留空=全部桶] --> BB
        BB --> RESTORE_WF[restore-pool 定时<br/>周六 14:00 北京时间<br/>抽验 ghcr 产物可还原]
        MUSE[mirror-use 定时<br/>周日 07:00 北京时间<br/>工具行为验证]
    end

    XLSX[Excel 事实源<br/>config/data/manifests.xlsx] --> GEN[generate_manifests]
    GEN --> SNAP[快照 JSON]
    GEN --> XML[manifests XML<br/>default.xml + include + remotes]
    SNAP --> PLAN[ci_matrix 按桶出矩阵]
    PLAN --> BUILD[pool_build 逐桶构建]
    BUILD --> DIST[(ghcr.io/zeek-zhao/manifests<br/>14 活跃桶: embedded/linux/log/openharmony/<br/>other/private/qt/rk-bsp/rk-docs/<br/>robot-auto/robot-ros/tools/vue/zeek<br/>+ private-meta 加密元数据层)]
    DIST --> CK2[consumer-kit 组装<br/>工具集镜像 manifests:kit<br/>+ :kit-YYYYMMDD 日期 tag]
    CK2 --> BUNDLES[kit 内两份 bundle<br/>git-repo.bundle 清华 git-repo<br/>manifests.bundle 清单仓 dock]
    BUNDLES --> INS[pool-installer 一键脚本<br/>--key 私钥文件交互强制化<br/>回车回退 pool-restore.env KEY_PATH]
    INS --> ORCH[pool_orchestrator<br/>plan→apply→verify]
    ORCH --> RESTORE[pool_restore 还原<br/>ctd-decoder 解密加密仓]
    RESTORE --> MIRROR[pool_mirror 落位<br/>default-local.xml 只增不减<br/>每桶 include/group-local-*.xml]
    MIRROR --> LOCAL[<landing>/<owner>/<repo>.git<br/>manifest 清单仓]
    XML --> REPO[repo init/sync]
    LOCAL --> REPO
```

- 依赖关系：`checks` 绿是 `consumer-kit` 的前置；`consumer-kit` 发布 `manifests:kit` 成功后 `bundle-build` 才消费新 kit；`release-pool`/`restore-pool`/`mirror-use` 依赖 ghcr 桶镜像在位。
- 加密链路：`jwe.pub`（入库）在构建侧加密 private 桶；还原侧需 `--key` 私钥文件（`jwe.key`/`key.txt`/PEM）+ `ctd-decoder` 解密；无私钥一律 rc=6 中止，不允许半还原。

## 3. 分桶模型（image 维度）

`image` 是生成器从 Excel 派生的**机器列**，与分组解耦：

```
仓库属性=private ──────────────► image = private
仓库属性=public + topic=<t> ──► image = <t>
仓库属性=public + 无 topic ───► image = other
```

```mermaid
flowchart TD
    R[全部仓库 132] --> P{仓库属性}
    P -- private --> PB[private 桶<br/>42 仓]
    P -- public --> T{topic}
    T -- 有 --> TB[topic 桶<br/>14 个]
    T -- 无 --> OB[other 桶<br/>15 仓]
    PB --> CHK{桶体积 > 8GB?}
    TB --> CHK
    OB --> CHK
    CHK -- 是 --> WARN[仅记录告警<br/>不自动拆桶]
    CHK -- 否 --> OK[按桶构建分发]
```

- 构建矩阵按 `image` 出（`{"image": [...]}`），矩阵内桶必须存在，缺失即失败。
- 桶内容无变化时按内容 key 跳过重建，并打印跳过原因（E10）。
- 同一 origin 多 path 只打一份内容，清单记多个 project，检出到多个目录（E9）。

## 4. 落位模型（D10）

分发包解包后的裸仓真身统一落到 `<landing>/<owner>/<repo>.git`（PLN-20261210-001：与 `repo --mirror` 原生布局一致；v1 的 `.repo/project-objects` 深路径已废弃），同时生成清单仓 `<landing>/manifest/`。消费直接 `--reference=<landing>` 复用本地对象。

```mermaid
flowchart TD
    DIST[(分发包)] --> RESTORE[pool_restore 还原到 restore/]
    RESTORE --> ROUTE{route_by_image<br/>同 origin 两桶?}
    ROUTE -- 冲突 --> ERR[报错退出]
    ROUTE -- 正常 --> MERGE[合并多桶清单]
    MERGE --> LAND[pool_mirror 落位]
    LAND --> PO[.repo/project-objects/&lt;owner&gt;/&lt;repo&gt;.git<br/>裸仓真身 唯一一份]
    PO --> SM[.repo/manifests/ 本地清单仓]
    SM --> XML[default-local.xml<br/>remotes 指向 file://.repo/project-objects]
    PO --> STATE[PoolState 缓存<br/>image→digest→origins]
    STATE --> SKIP[换周已落位仓不重下]
```

落位是**移动语义**：还原目录的仓库本体移到落位目录，只保留一份拷贝；`PoolState` 按 `image + digest` 记录已落位 origin，换周后无变化的仓库不重复下载（E16/E17）。

## 5. 两阶段本地使用（③ 与 ②）

初次初始化用 **③ `--reference`**（最小骨架），后续更新用 **② 本地清单 + 本地远端**，两者共用同一份项目分片，只有 remotes include 不同——禁止维护两套分片。

```mermaid
sequenceDiagram
    participant U as 使用者
    participant M as 本地 mirror
    Note over U,M: ③ 初次初始化（最小骨架）
    U->>M: 仅 .repo/project-objects + .repo/manifests
    U->>U: repo init -u file://.../default.xml --no-clone-bundle
    U->>U: repo sync --reference=.repo/project-objects
    Note over U,M: ② 后续更新（同一分片）
    M->>M: 新分发覆盖 project-objects 增量
    U->>U: repo init -m default-local.xml --no-clone-bundle
    U->>U: repo sync（本地远端，取到 mirror 新增提交）
```

- ③ 判据（E14）：仅 `.repo/project-objects` + `.repo/manifests` 时 `--reference` 成功。
- ② 判据（E15）：`default-local.xml` + `repo sync` 能取到 mirror 新增提交。
- 所有本地 `repo init` 示例都带 `--no-clone-bundle`，避免 `repo` 下载 bundle。

## 6. 模块边界

| 目录 | 职责 | 关键脚本 |
|---|---|---|
| `tools/generate/` | Excel → 快照/XML + 门禁 | generate_manifests、check_*、ci_matrix、catalog_to_markdown |
| `tools/sync/` | GitHub REST → Excel | sync_self_repos、autofill_repos、stats_report |
| `tools/build/` | 快照 → 分桶分发包 | pool_build、pool_scan、pool_cleanup、pool_kit |
| `tools/consume/` | 分发包 → 本地代码 | pool-installer.sh、pool_orchestrator、pool_restore、pool_mirror、kit_pull |
| `tools/common/` | 共享库 | pool_config、pool_manifest、pool_registry、pool_lfs、pool_installer |

脚本一律裸名 import，由顶部 bootstrap 注入 tools 根与各链子目录到 `sys.path`，兼容仓库内多目录与工具集内扁平两种布局。

## 7. 凭证模型

| 通道 | env/参数 | 用途 | 还原是否需要 |
|---|---|---|---|
| JWE 私钥 | `--key-dir` / `--key` | 解开受限内容的加密层 | 仅私有仓需要 |
| 分发包 | `GH_PAT` | 构建推送 / 清理 | 默认不需要 |
| REST API | `GH_TOKEN` / `GITHUB_TOKEN` | 仓信息回填 / 统计 | 不需要 |

YAML 只存环境变量名与公钥/私钥路径约定，绝不写密钥明文；私钥内容绝不入库。

## 8. 关键决策（不可回退）

1. Excel 是唯一人工数据源，运行时只读快照。
2. `image` 是机器列，私有仓进 `private` 桶，公开仓按 topic，无 topic 进 `other`。
3. 组与分发包解耦；清单按所选组 include 拼装。
4. 分桶超 8GB 仅告警、不自动拆桶（B20/R08）；单仓超 `repo_max_gb=8GB` 构建报错 rc=10（`big-<仓名>` 桶豁免）。
5. 不产出锁版本清单、不做固定 SHA（清单只描述范围，版本由快照与内容摘要确定）。
6. 落位真身落 `.repo/project-objects`，③② 两阶段共用同一分片。
7. 每周刷新，只保留最新 2 版，`stable` 指向最新。
8. 凭据统一 `GH_PAT`，还原/更新默认匿名。

## 参考

- [repo 下载与同步](../../00-guide/GUIDE-repo-download-sync.md)
- [一键还原使用指南](../../00-guide/GUIDE-restore-oneclick.md)
- [Excel 到清单的更新流程](../../00-guide/GUIDE-excel-to-manifest.md)
- [配置参考](../../00-guide/GUIDE-config-reference.md)

---

## 变更记录

| 版本 | 日期 | 变更说明 | 编制 |
|---|---|---|---|
| v1.1 | 2026-12-11 | §2 全链路流程图更新：补 CI 五工作流与调度、14 活跃桶与 private-meta、kit 双 bundle（git-repo.bundle/manifests.bundle dock）、installer --key 强制化与 KEY_PATH 回退、default-local.xml 只增不减（TSK-20261211） | AI Agent (zeek.zhao) |
| v1.0 | 2026-12-08 | 初始基线化：补 ISO 文档头与变更记录；口径对齐现行配置与活跃分支约定（B23 清理批次） | AI Agent (zeek.zhao) |
