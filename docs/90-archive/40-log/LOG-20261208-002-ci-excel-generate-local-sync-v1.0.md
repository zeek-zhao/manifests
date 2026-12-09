# LOG-20261208-002-ci-excel-generate-local-sync-v1.0

| 项目 | 内容 |
|---|---|
| 编号 | LOG-20261208-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 编制 | {{USER_NAME}} |
| 审核 | 待审 |
| 状态 | 草稿（分支 ci/excel-generate-local-sync，未推送） |
| 关联 | WF-0 简单版 CI（Excel 生成 + 两个小仓本地同步） |

## 1. 背景与目标

用户反馈本地 GitHub 403/网络受限，需“本地先写好、调过拉取镜像，然后使用 CI 测试，单独拉分支写 CI 文件”。据此：
- 本地实测：`generate_manifests.py --excel --check` rc=0；`--export-json` rc=0（69,300 字节）。
- 本地实测：`git ls-remote obsidian-sample.git HEAD` rc=0（1bc422a5…）；直接 `git clone --depth 1` 超时（rc=124），`git -c http.version=HTTP/1.1 --filter=blob:none --no-checkout clone` rc=0。说明本地 git clone 大对象路径受限，但 HTTPS 小对象可用。
- 结论：CI 工作流需支持“git clone 主路径 + codeload tarball 回退”，避免本地 403/慢路径导致假红。

## 2. 本次落地内容（分支 ci/excel-generate-local-sync）

| 文件 | 动作 |
|---|---|
| `.github/workflows/excel-generate-local-sync.yml` | 新增（本 LOG 同分支） |
| `docs/90-archive/40-log/LOG-20261208-002-ci-excel-generate-local-sync-v1.0.md` | 新增（本文） |

未改动：现有 ci.yml / excel-*.yml / pool-e2e*.yml / group-pool.yml / 任何 Python 工具 / Excel / config。

## 3. 工作流设计要点（WF-0）

- 触发：PR + push main + workflow_dispatch；`concurrency` 按 ref 去重；`timeout-minutes: 20`；`permissions: contents: read`。
- 步骤：
  1. checkout + setup-python 3.11 + `pip install -r requirements.txt`
  2. `generate_manifests.py --excel --check` + `--export-json` 到 runner 临时目录
  3. 两个小仓 `product-sample.git` / `obsidian-sample.git` 本地同步：
     - 主路径 `git clone --depth 1`（180s timeout；带 GH_PAT 可选）
     - 回退 `codeload.github.com/<owner>/<repo>/tar.gz/refs/heads/{main,master}`（120s timeout），解包后断言内容存在
  4. 幂等：clone 形态 `git pull --ff-only`；tarball 形态跳过并标注
  5. 证据 artifact（snapshot.json + sync.log，retention 3 天）+ summary 汇总
- 不提交、不 push（用户明确要求）。

## 4. 本地测试与 CI 测试分工（用户要求“包含本地测试和 github ci”）

### 4.1 本地测试（已在本地执行，结果记录）
| 测试 | 命令 | 结果 |
|---|---|---|
| 生成校验 | `python3 tools/generate/generate_manifests.py --excel --check` | rc=0（日志：reports/ci-design/generate-check-local.log） |
| 快照导出 | `... --excel --export-json <tmp>/snapshot.json` | rc=0，69,300 字节 |
| 仓库可达 | `git ls-remote https://github.com/zeek-zhao/obsidian-sample.git HEAD` | rc=0，1bc422a5… |
| 克隆受限复现 | `git clone --depth 1 ...` | rc=124（超时）→ 证实需 codeload 回退 |
| 克隆绕行验证 | `git -c http.version=HTTP/1.1 --filter=blob:none --no-checkout clone ...` | rc=0 |

> 本地 403/慢路径已由工作流中的 codeload 回退覆盖；CI runner（美区 GitHub 网络）通常直接 clone 成功，回退仅作兜底。

### 4.2 GitHub CI 测试（待推送分支后执行，本 LOG 不臆造结果）
- 分支 `ci/excel-generate-local-sync` 推送后，PR 或 push main 触发 `Excel Generate + Local Repo Sync`。
- 检查点：summary 三项（生成校验 / 本地同步 / 幂等 pull）全为 success；artifact 含 snapshot.json 与 sync.log。
- 若红灯：先看 sync.log 区分「git clone 失败」「codeload 失败」「生成 check 失败」；不要在红灯时改工具代码，先记录。
- 本 LOG 编写时尚未推送分支、尚未触发 CI，不声称 CI 已通过。

## 5. 已知事项与后续
- owner 不写死：`vars.GHCR_OWNER` 优先，否则从 `config/config.yaml owner.name` 读取（经 python yaml 解析步骤输出），避免占位符/写死值漂移；如需两个仓属不同 owner，改为显式列表即可。
- codeload 回退只取默认分支 main/master；若两仓默认分支不同需扩展。
- GH_PAT 仅作 clone 可选凭证；两个仓 public，匿名可访问。
- 与 WF-1~WF-6 并发套件互不依赖，可并行跑。
