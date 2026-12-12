# LOG-20261212-003 manifests 本地镜像 + -g 组名修复 + by-owner 全链清除（F-97）

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261212-003 |
| 版本 | v1.0 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待定 |
| 状态 | 生效中 |

## 1. 背景（用户现场）
- repo init 直连 https://github.com/zeek-zhao/manifests.git 不稳定 → 要求 manifests 仓也做 repo mirror 本地缓存，checkout.sh 本地优先、缺失回退 https。
- 现场 `同步分组: 1000,989,27`（纯数字序号流入 pool-groups.txt / -g）→ 组没选对、代码没同步。
- manifests 镜像方案中 by-owner 相关内容全部删除。

## 2. 根因与修复
### 2.1 -g 序号（F-97-①②）
- 根因链：parse_group_selection 以 MENU_TSV 原始行（含制表符附加列）为解析源，返回整行而非首列组名；checkout.sh 对 pool-groups.txt 逐行 `tr -d 空白` 不做合法性过滤，垃圾条目（历史 TSV 行/纯数字序号）原样进入 repo -g。
- 修复：
  - tools/common/pool_installer.py `parse_group_selection`：`groups[idx-1].split("\t")[0].strip()`（TSV 行兼容，SC-F97-01）。
  - checkout.sh（installer heredoc）：逐行 `cut -f1` + 合法组名白名单（字母开头，字母/数字/点/横线/下划线），非法条目跳过并 stderr 告警；合法组仍只增不减。
- 用户侧处置：现有 pool-groups.txt 中的数字行即使不手动删，新 checkout.sh 也会自动过滤并告警；建议顺手删除。

### 2.2 manifests 本地镜像（F-97-③）
- installer 在落位根创建/维护 `<MIRROR_ROOT>/manifests.git`（裸镜像）：
  - 种子：kit 内 manifests.bundle（离线秒建）；bundle 缺失时 `git clone --mirror` 真仓；
  - 更新：`git fetch --prune 真仓 '+refs/heads/*:refs/heads/*'`，失败不阻断安装（沿用本地数据）。
- checkout.sh：`MURL` 本地 manifests.git 优先，目录缺失回退 https 真仓；repo sync 项目对象仍走 --reference 本地 mirror 优先、缺仓自动回退网络（不变）。
- 影响评估：镜像为落位根内新增旁路缓存，不改变 default.xml 项目 URL；其他 image 使用方（仅用 ghcr 桶）零影响；与 pool-tools 共存于落位根（同根管理），kit 体积不变（镜像安装期生成，不进 kit）。

### 2.3 by-owner 全链清除（F-97-④）
- 删除：generate_manifests.py by-owner 分片生成；config.yaml `kit.owner_xml`；consumer-kit.yml kit/by-owner 组装/checksums/Dockerfile COPY；pool_installer.py `parse_owner_xml`；SC-M37-01/02 场景；GUIDE 两处引用；tools/pool-tools 历史抽取副本（gitignore 内工作目录，不追踪）。
- BDD：SC-F97-03 断言全链无残留（生成物/config/workflow/白名单函数/版本库追踪均查）。

## 3. 验证
- 本地 BDD 全量 259 用例 OK（新增 SC-F97-01/02/03）。
- CI：checks（full BDD）+ consumer-kit 待本轮验证。

## 4. 变更记录
- v1.0（2026-12-12）：首次发布。

## 5. 追加修复 v1.1（2026-12-12 用户现场复跑仍数字）
- 根因实锤：checkout.sh 使用变量名 `GROUPS`——bash 特殊变量（当前用户组 ID 数组，
  典型值 1000/989/27），`GROUPS+=(组名)` 对特殊变量静默失效，`${GROUPS[*]}` 恒
  展开为用户组 ID → `-g 1000,989,27`。此前净化过滤器放行纯数字（组名字符集含数字）
  只是未拦截症状，真正根源是变量名撞车。
- 修复：checkout.sh 内 `GROUPS` → `_SYNC_GROUPS`（5 处）；净化规则加数字开头拒收；
  净化后为空时显式报错（rc=2，指引重跑安装器选组），不再回退可能同样被污染的 GROUP_CSV
  （仅当 GROUP_CSV 本身是合法组名逗号串时才回退）。
- 本地沙箱验证：混合清单 1000/989/27/zeek/tools → `同步分组: zeek,tools`（数字行告警跳过）；
  全数字清单 → 报错退出。SC-F97-02 断言扩充（禁用裸 GROUPS、数字拒收、空清单报错）。
