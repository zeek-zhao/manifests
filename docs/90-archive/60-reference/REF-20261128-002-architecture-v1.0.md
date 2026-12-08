# manifests 设计文档

| 文档属性 | 内容 |
|---|---|
| 编号 | REF-20261128-002 |
| 版本 | v1.0 |
| 日期 | 2026-11-28 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | {{USER_NAME}} |
| 状态 | 已归档（历史文档，仅供追溯） |

## 目标

`manifests` 是一个独立的 manifest 生成工程，用于替代旧的手工维护方式。它需要满足以下目标：

1. 支持从多个仓库配置文件生成 repo manifests。
2. 支持按协议、平台、语言、主题、owner 等维度输出分类清单。
3. 将 `zeek-zhao` 仓库默认配置为 SSH 协议，确保 pull 和 push 一致走 SSH。
4. 支持可选 `linkfile` 配置；未配置时不生成相关 XML。
5. 提供清晰的设计文档、实现文档、使用说明和格式校验。
6. 以 `catalogs/manifests.xlsx` 为单一事实来源（DSN-20261128-001）：自有仓库属性经自动化同步，人工知识列（purpose/contents/relations/linkfiles 等）永不覆盖。

## 设计原则

### 单一事实来源

所有仓库定义都来自 `catalogs/manifests.xlsx`（4 sheets：repos/remotes/config/readme，见 DSN-20261128-001）。生成器通过 `tools/generate_manifests.py --excel` 读取该工作簿并渲染为目标 XML 文件。过渡期旧 `catalogs/*.json` 仅作只读快照保留（D5），Excel 内容镜像见 `catalogs/manifests-excel-snapshot.json`。

### 工程与产物分离

- 源配置位于 `catalogs/`
- 生成脚本位于 `tools/`
- 生成产物位于 `manifests/`
- 文档位于 `docs/`

这样可以明确区分输入、逻辑和输出，降低维护成本。

### 分类可扩展

分类维度不写死为单一文件，而是根据 catalog 中出现的值自动生成。例如新增 `rust`、`java`、`coding` 平台时，不需要额外加模板文件。

### 协议策略统一

协议分为两类：

- `https`
- `git`（实际走 SSH）

生成 `_remotes.xml` 时为每个平台都产出对应 remote。`git` remote 会写入 `fetch` 和 `pushurl`。

### 向后兼容 repo 用法

根入口 `manifests/default.xml` 继续作为默认入口，同时输出协议、平台、语言、owner 等子清单，便于单独初始化。

## 目录设计

```text
manifests/
├── catalogs/
│   ├── manifests.xlsx               # 单一事实来源（4 sheets）
│   ├── manifests-excel-snapshot.json
│   └── *.json                       # 过渡期只读快照（D5）
├── docs/
│   ├── design.md
│   └── implementation.md
├── manifests/
│   ├── _base.xml
│   ├── _remotes.xml
│   ├── default.xml
│   └── generated/
├── tools/
│   ├── generate_manifests.py
│   ├── sync_self_repos.py
│   ├── validate_manifests_xlsx.py
│   ├── catalog_to_markdown.py
│   └── tests/
├── .pre-commit-config.yaml
└── README.md
```

## 数据模型

每个 catalog 文件由以下结构组成：

```json
{
  "remotes": {},
  "owners": {},
  "repositories": []
}
```

其中：

- `remotes` 可选，用于补充或覆盖平台 remote 定义。
- `owners` 可选，用于设置 owner 级别策略，如默认协议、附加 groups。
- `repositories` 必填，用于定义仓库。

单个仓库条目支持如下关键字段：

- `name`
- `path`
- `branch`
- `topic`
- `platform`
- `language`
- `groups`
- `preferred_protocol`（可选）
- `linkfiles`（可选）

`linkfiles` 结构如下：

```json
"linkfiles": [
  {
    "src": ".",
    "dest": "sample/cpp-sample/docker"
  }
]
```

## 关键流程

### 生成流程

1. 读取数据源：`catalogs/manifests.xlsx`（`--excel`，主路径）或过渡期 `catalogs/*.json`
2. 按顺序合并 `remotes`、`owners` 和 `repositories`
3. 计算每个仓库的协议、remote、groups
4. 渲染 `_remotes.xml`
5. 渲染分类清单
6. 渲染 `default.xml`

### 校验流程

1. `generate_manifests.py --check` 校验生成结果是否与磁盘一致
2. `pre-commit` 负责 XML/JSON/行尾格式校验
3. 单元测试校验 remote 选择、多 catalog 合并、linkfile 输出
4. `validate_manifests_xlsx.py` 校验 Excel 结构与规则；`--normalize` 冻结首行、统一列宽与下拉
5. CI：`excel-validate`（人工流转 Excel 修改分支）与 `excel-sync`（同步自有仓库并确定性重建，无变更不提交）

## 风险与约束

### 旧仓库不直接覆盖

工程目录可自定义，对外发布名称统一为 `manifests`。

### 协议测试依赖本机环境

`https` 协议可优先验证公开仓库；`git` 协议依赖当前机器已配置 SSH key。如果某些私有仓库没有访问权限，则只能验证公开或当前有权限的仓库。

### repo init 测试依赖本地 bare 仓库或 file URL

为了避免影响线上远端仓库，优先使用本地仓库路径或 `file://` 方式验证生成结果。

## 附录：镜像池工具链模块边界（2026-12-04 刷新）

> 本附录为后续镜像池工具链的模块边界补充；上文"协议测试依赖 SSH key"为早期历史描述，**当前口径已全站 HTTPS、SSH 退役**（见 §6）。整体设计以 [DSN-overview 项目总览](../../20-design/DSN-overview.md)（原 DSN-20261204-002 已并入现行总览） 为准。

后期新增的镜像池工具链已按**五条链 + common** 物理分层到 `tools/` 子目录（原平铺布局已退役；四本角色手册见 `docs/00-guide/` 的 M1~M4）：

- **共享库 `tools/common/`**：`pool_config.py`（唯一配置读取口，`config/config.yaml` 为权威源；原 4 个 txt 清单已删除）、`pool_manifest.py`（repo XML 渲染单一实现）、`pool_registry.py`（schema 校验/`PoolError`/`pure_name`）、`pool_lfs.py`（LFS 对账，降级预留）、`pool_installer.py`（清单/选择/密钥提示纯函数）、`_bootstrap.py`（分层后裸名 import 兼容）。
- **生成链 `tools/generate/`**：`generate_manifests.py`、`validate_manifests_xlsx.py`、`catalog_to_markdown.py`、`check_snapshot_sync.py`、`check_md_links.py`、`ci_matrix.py`。
- **同步链 `tools/sync/`**：`sync_self_repos.py`、`autofill_repos.py`、`stats_report.py`（GitHub REST → Excel）。
- **构建链 `tools/build/`**：`pool_build.py`（fetch→build→encrypt→push→meta）、`pool_cleanup.py`、`pool_kit.py`、`pool-tools/`（genpayload）。
- **消费链 `tools/consume/`**：`pool_restore.py`、`pool_mirror.py`、`pool_scan.py`、`pool-installer.sh`（交互编排）。

**两条消费路径**：标准 repo（清单 XML → repo init/sync）与镜像池（ghcr 加密镜像 → 一键还原 → `projects/<origin>.git` → 本地 mirror → repo XML）。凭证分层：JWE 私钥（解加密层，仅 private 仓需要）与 GitHub 凭证（`GH_PAT` 构建/packages；`GH_TOKEN` REST API）互不可替代；还原拉镜像默认不需要 PAT。

**import 口径**：脚本裸名 import + 顶部 bootstrap 注入各 chain 目录到 `sys.path`，兼容仓库内多目录与 kit 扁平分发两种布局。`pool_build`→`pool_restore` 的下载函数复用属短期跨链依赖，后续可下沉到 `common/`（见 DSN-002 §6）。详细命令见 [跨脚本工具链手册](../00-guide/GUIDE-20261204-003-toolchain-handbook-v1.0.md) 与 [配置参考](../../00-guide/GUIDE-config-reference.md)（原 GUIDE-20261204-007 已归档并由现行配置参考取代）。
