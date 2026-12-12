# 设计总览（DSN-overview）

| 文档属性 | 内容 |
|---|---|
| 编号 | DSN-overview |
| 版本 | v2.0 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 生效中 |

## 1. 系统边界（v2）

单一 Excel 事实来源（`config/data/manifests.xlsx`）驱动两条消费路径：标准 `repo init/sync` 与 ghcr 镜像池一键还原。全部工具代码收敛为四条链 + 共享库（F-98 精简后约 4000 行）：

```
tools/generate/   Excel → manifests XML（generate_manifests、check_*、catalog_to_markdown、ci_matrix、validate_manifests_xlsx）
tools/sync/       GitHub REST → Excel（sync_self_repos、autofill_repos、stats_report、accept_restore、fake_registry）
tools/build/      快照 → ghcr 桶镜像（pool_build、pool_scan、pool_cleanup、mirror；pool_kit 打包）
tools/consume/    桶镜像 → 本地代码（pool-installer.sh 薄壳 + pool_restore/pool_mirror/kit_pull 等消费工具）
tools/common/     共享库（pool_config、pool_manifest、pool_registry、pool_lfs、pool_installer、engine/support）
```

脚本一律裸名 import，由顶部 bootstrap 注入 `tools` 根与各链子目录到 `sys.path`，兼容仓库内多目录与工具集内扁平两种布局。行为验收锚是 BDD：`features/*.feature`（259 场景冻结）+ `tests/bdd_steps_pool.py`。

## 2. 全链路

```mermaid
flowchart LR
    XLS[config/data/manifests.xlsx<br/>唯一人工数据源] --> GEN[generate_manifests<br/>Excel→XML 快照]
    GEN --> SYNC[sync_self_repos<br/>autofill/stats GitHub REST]
    SYNC --> XLS
    GEN --> XML[manifests/generated/by-owner]
    XML --> REPO[repo init/sync<br/>GitHub 真仓直连]
    GEN --> IMG[pool_build 分桶镜像<br/>ghcr.io/zeek-zhao/manifests:&lt;桶&gt;]
    IMG --> KIT[pool_kit 消费套件<br/>manifests:kit + checksums]
    KIT --> INS[pool-installer.sh 一键脚本<br/>--key 私钥文件交互强制化<br/>回车回退 pool-restore.env KEY_PATH]
    INS --> RESTORE[pool_restore 两阶段还原<br/>ctd-decoder 解密加密仓]
    RESTORE --> MIRROR[pool_mirror 落位<br/>projects/&lt;origin&gt;.git 真仓直连<br/>manifests.git 本地清单镜像]
    MIRROR --> CK[checkout.sh<br/>repo init -u 清单源 -g 组<br/>--reference 本地镜像优先]
    CK --> REPO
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

- 构建矩阵按 `image` 出（`{"image": [...]}`），矩阵内桶必须存在，缺失即失败。
- 桶内容无变化时按内容 key 跳过重建，并打印跳过原因（E10）。
- 同一 origin 多 path 只打一份内容，清单记多个 project，检出到多个目录（E9）。
- 退役桶（ai/app/blog/devops/esp/mirror-vue/raspberrypi/rk/robot/smoke）不再进活跃口径与菜单快照。

## 4. 还原与落位（v2 两阶段）

安装器（pool-installer.sh，F-95）按交互菜单或 `-g/--group` 选组；组清单 `pool-groups.txt` **累积并集、只增不减**（重复安装合法组保留，无效条目跳过并告警）。两阶段：

1. `--configure-only`：零下载，选组与参数写入 `<landing-root>/pool-restore.env`；
2. `restore-run.sh`：按组拉 ghcr 桶镜像 →（private 层 JWE 解密）→ 解包为本地裸仓真身 `<landing>/projects/<origin>.git`（每 origin 唯一一份，同 origin 多桶冲突即报错）。

```mermaid
flowchart TD
    INS[pool-installer 选组] --> ENV[pool-restore.env<br/>POOL_GROUPS/KEY_PATH/registry]
    ENV --> RESTORE[pool_restore 还原<br/>拉镜像+解密+解包]
    RESTORE --> LAND[落位 projects/&lt;owner&gt;/&lt;repo&gt;.git]
    LAND --> MGT[manifests.git 本地清单镜像<br/>git clone --mirror 真仓]
    MGT --> CK[checkout.sh]
    CK --> REPO[repo sync --reference=&lt;mirror&gt;/]
```

落位是**单份拷贝**语义：同一 origin 不重复还原；`--fresh` 强制全量重还原。清单仓以 `manifests.git` 本地镜像优先（F-97），缺失回退 GitHub 真仓直连。

## 5. 检出（checkout.sh，F-96/97）

还原完成后生成的 `checkout.sh` 执行：

`repo init -u <清单源> -b <branch> -m manifests/default.xml -g <组列表> --reference=<mirror-root>/ --no-clone-bundle && repo sync -j4`

- fetch URL 保持 https 真仓（保证后续可更新），`--reference`（git alternates）让对象优先复用本地裸仓池，缺仓自动回退 https 下载（F-96）；
- `-g` 只同步 pool-groups.txt 累积组；重复执行幂等；
- 初次初始化与后续更新共用同一份本地分片，禁止维护两套。

## 6. 模块边界与凭证

| 通道 | env/参数 | 用途 | 还原是否需要 |
|---|---|---|---|
| JWE 私钥 | `--key` / `KEY_PATH` | 解开受限内容的加密层 | 仅私有仓需要 |
| 分发包 | `GH_PAT` | 构建推送 / 清理 | 默认不需要 |
| REST API | `GH_TOKEN` / `GITHUB_TOKEN` | 仓信息回填 / 统计 | 不需要 |

YAML 只存环境变量名与公钥/私钥路径约定，绝不写密钥明文；私钥内容绝不入库。安装器 CLI、`pool-restore.env` 字段、`checkout.sh` 生成内容为对外逐字兼容面（BDD 钉住），改动须走 BDD 全绿验证。

## 7. 关键决策（不可回退）

1. Excel 是唯一人工数据源，运行时只读快照。
2. `image` 是机器列，私有仓进 `private` 桶，公开仓按 topic，无 topic 进 `other`。
3. 组与桶解耦；组清单累积只增不减（F-95）。
4. 分桶超 8GB 仅告警、不自动拆桶（B20/R08）；单仓超 `repo_max_gb=8GB` 构建报错 rc=10（`big-<仓名>` 桶豁免）。
5. 不产出锁版本清单、不做固定 SHA（清单只描述范围，版本由快照与内容摘要确定）。
6. 检出清单本地镜像优先、对象本地优先，fetch 保持 https（F-96/97）。
7. 每周刷新，只保留最新 2 版，`stable` 指向最新。
8. 凭据统一 `GH_PAT`，还原/更新默认匿名。

## 参考

- 使用手册：[docs/00-guide/GUIDE-main.md](../00-guide/GUIDE-main.md)
- 历史设计冻结：`docs/90-archive/`

---

## 变更记录

| 版本 | 日期 | 变更说明 | 编制 |
|---|---|---|---|
| v2.0 | 2026-12-12 | F-98 P4 全面重写：v2 精简架构（tools 单体收敛 ~4000 行）、F-95 选组累积只增不减、F-96 对象本地优先、F-97 清单真仓直连 + manifests.git 本地镜像、两阶段还原与 checkout.sh 检出模型；删除指向旧 GUIDE 的参考链接（旧手册已归档 90-archive） | AI Agent (zeek.zhao) |
| v1.1 | 2026-12-11 | §2 全链路流程图更新：补 CI 五工作流与调度、14 活跃桶与 private-meta、kit 双 bundle、installer --key 强制化与 KEY_PATH 回退、default-local.xml 只增不减（TSK-20261211） | AI Agent (zeek.zhao) |
| v1.0 | 2026-12-08 | 初始基线化：补 ISO 文档头与变更记录；口径对齐现行配置与活跃分支约定（B23 清理批次） | AI Agent (zeek.zhao) |
