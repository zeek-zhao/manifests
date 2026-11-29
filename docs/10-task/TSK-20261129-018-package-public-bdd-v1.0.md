# TSK-20261129-018-image-pool-package-public-and-bdd — M16

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261129-018-image-pool-package-public-and-bdd |
| 版本 / 日期 | v1.0 / 2026-11-29 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 已确认（2026-11-29：public 方案=维持 user 包+手动 UI；BDD 门禁加入 CI） |
| 状态 | 已执行（BDD 基建落地；public 维持现状，调研结论存档） |
| 分支 | image-pool-ghcr |

## 1. 任务

1. CI 推送池产物时**直接公开**（public），取消"事后 UI 手动设公开"环节（F-20 遗留的根治）。
2. 项目切换 **BDD 开发模式**：每个需求先写需求说明与测试文档再开发，完成的需求必须配套 BDD 测试（Gherkin feature + 步骤实现）。

## 2. 调研（已核实）

### 2.1 平台约束
- user-owned 容器包的可见性修改 **REST API 不支持**（PATCH /user/packages/... 实测 404，M12 F-20 结论；无第三方 Action 可绕过——Action 底层走同一 API）。
- **org-owned 包**的 PATCH /orgs/{org}/packages/container/{name} 是官方支持端点；org Settings→Packages→**Package creation 支持设置新包默认可见性**（public）——推上即公开的根治路径。
- 本账号当前**无 org**（GET /user/orgs = 空）；PAT scopes 含 admin:org+write:packages+delete:packages（org 路径权限充足）。

### 2.2 方案对比
| 方案 | 机制 | 评价 |
|---|---|---|
| **A1 org 默认公开（推荐）** | 建 org→Settings→Packages→Package creation=Public→推送命名空间改 org | 推上即 public，零 CI 逻辑、零事后动作；一次性 UI 成本 |
| **A2 CI 内 PATCH（推荐，与 A1 叠加）** | push 后步骤调 org 包 PATCH visibility=public | 幂等兜底；可救已存在的 private 包；CI 实测确认端点行为 |
| A3 Docker Hub API is_private=false | 换 registry | 与 D1（只要 ghcr）冲突；国内拉取不佳；弃 |
| A4 第三方 visibility Action | 同一 REST API | 无法绕过 user 包限制；弃 |
| A5 自建 registry | nginx/registry:2 | 运维成本；列为后备不主动 |

### 2.3 BDD 基建可行性
- repo-mirror-sync 方案的 `tests/bdd_runner.py`（171 行，仅标准库 re/unittest/pathlib）**完全自包含**，可直接移植；manifests 仓库新建 `tests/`+`features/`。
- BDD 步骤按"纯逻辑直测 + 网络/Docker 用夹具注入"模式（同 FakeFetcher 思路），CI 内作为构建前置门禁。

## 3. 实施范围（确认后展开 PLN）

1. **org 命名空间参数化**：`config/pool-namespace.txt`（唯一出处）+ workflow 引用；四个工具镜像名均为 CLI 参数传入，**工具零改动**。
2. **workflow 改造**：group-pool.yml / consumer-kit.yml 镜像名改 org 命名空间；group-pool 新增 "set package public" 步骤（PATCH，幂等，容忍首次未建包竞态重试）。
3. **BDD 基建**：tests/bdd_runner.py + test_bdd_features.py 接线 + features/ 首批场景（见 §5）；workflow 加 BDD 门禁步骤。
4. **首批 feature**（M16 新需求 + 既有核心行为渐进补测）：
   - features/package_visibility.feature：org 命名空间拼接/set-public 步骤静态断言（幂等/重试语义）
   - features/pool_scan.feature：门禁分级（明文层拦/加密层 WARN）、private 必须 encrypted 一致性
   - features/pool_mirror.feature：format 防呆/--flat 与分组布局/rev-parse 校验/XML fetch-base
   - features/pool_restore.feature：明文层免 key/加密层缺 key FATAL/对账失败拦截
   - features/pool_build.feature：--big-mb 大仓跳过（D3）/manifest 字段（format/head）/pure_name
5. **文档**：GUIDE consume/operations 镜像名与消费说明同步；LOG 记录。
6. **旧 user 包**处置：新 tag 全走 org 包；旧 user 包由用户决定保留或 UI 设 public（不在 CI 范围）。

## 4. 决策点（待确认）

1. **org 名称与创建**：需用户一次性创建 org（建议名 `zeek-mirror`，可改）；创建后 org Settings→Packages→Package creation 设为 Public。
2. 方案组合 A1+A2 是否确认。
3. CI 门禁：BDD 全部场景加入 group-pool/consumer-kit 前置步骤（失败即不构建）——是否同意。

## 5. 验收方式

- org 包 CI 推送后无需人工操作即匿名可拉（匿名 token 交换 200 + manifest 200）。
- BDD：`python3 -m unittest tests.test_bdd_features -v` 全绿；CI 构建日志含 BDD 门禁步骤输出。

## 6. 执行结果（v1.0 追记）

- 用户决策：public 方案选「维持 user 包+手动 UI」（org 方案不实施，调研结论存档 §2）；BDD 门禁加入 CI=是。
- BDD 基建：tests/bdd_runner.py（自 runner 移植，171 行标准库）+ tests/test_bdd_features.py 接线
  + features/ 4 文件 11 场景（SC-M16-01~11）+ tests/bdd_steps_pool.py 步骤实现；
  group-pool.yml / consumer-kit.yml 均插入「BDD 门禁」前置步骤（python3 -m unittest tests.test_bdd_features）。
- 过程：红灯 11 错（无步骤）→ 步骤实现 9 绿 → 红灯驱动修正两处（SC-M16-05/06 缺 tmp 夹具、SC-M16-06 argv 缺 --meta）
  → 门禁场景 SC-M16-11 驱动 workflow 改造 → 11/11 全绿（本地）。
