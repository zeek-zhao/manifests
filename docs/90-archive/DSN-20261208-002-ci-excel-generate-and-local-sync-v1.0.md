# DSN-20261208-002 ci-excel-generate-and-local-sync-v1.0

| 编号 | DSN-20261208-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待审 |
| 状态 | 草稿 |

# Excel 生成 manifests + 两个小仓本地同步工作流（简单版 v1）

> 文档版本：v1.0 ｜ 状态：设计稿（本地文档，**尚未写入任何 workflow 文件**）
> 交付：方案说明 + 完整 workflow YAML（§4），交给 AI 落地
> 用户确认（2026-12-08）：
> - 两个小仓库 = `zeek-zhao/product-sample.git` + `zeek-zhao/obsidian-sample.git`
> - 链路 = **只要生成 + 本地同步，不要提交**（不 git commit / 不 push）
> - “本地同步”语义 = **git clone/pull 代码到本地目录**（验证可访问），不是 API 回填、不是自动提交
> - 目标：比 WF-1 交互安装简单；作为后续并发 CI 套件里的第一个“简单”工作流

---

## 1. 目标与非目标

### 1.1 目标（模拟真实用户的两步流程）
1. **Excel → manifests**：用仓库现有生成器 `tools/generate/generate_manifests.py --excel` 从 `config/data/manifests.xlsx` 生成 manifests，并跑 `--check` 一致性门禁。
2. **本地同步两个小仓**：把这两个 sample 仓从 GitHub HTTPS clone/pull 到本地目录，验证：
   - 仓库可匿名克隆（无需 PAT）
   - clone 出的 HEAD 存在、有 commit、目录非空
   - 再次 `git pull` 幂等（无变更或快进）
   - clone 路径位于 runner 临时目录（不污染 workspace、不进 git）

### 1.2 非目标（明确不做）
- **不 git commit / 不 push**（用户明确要求）
- 不调用 `sync_self_repos.py` / `autofill_repos.py` / `stats_report.py`（API 回填不做）
- 不改 Excel、不改生成器、不改任何 Python 代码
- 不碰 ghcr / kit / 池镜像 / repo init/sync（那是 WF-1 的事）
- 不动现有 `excel-sync.yml` / `excel-autofill.yml` / `excel-validate.yml` / `ci.yml`
- 不处理密钥、不写归档目录

### 1.3 触发方式
与上一轮一致：**PR + push main + workflow_dispatch**（作为合流门禁的一部分，但只做只读生成与本地 clone，不产生提交）。

---

## 2. 现有工具与事实核对（设计依据）

| 事实 | 核对结果 |
|---|---|
| 生成器 | `tools/generate/generate_manifests.py --excel [--check] [--export-json ...]`（已确认 CLI） |
| Excel | `config/data/manifests.xlsx`，sheet `repos`/`remotes`/`config` 等；`product-sample.git`(image=other, public)、`obsidian-sample.git`(image=other, public) |
| HTTPS 地址 | `https://github.com/zeek-zhao/product-sample.git`、`https://github.com/zeek-zhao/obsidian-sample.git`；remotes sheet: platform=github → `https://github.com` |
| 连通性 | 本机 `git ls-remote https://github.com/zeek-zhao/product-sample.git HEAD` rc=0（已实测，可匿名访问） |
| 依赖 | `requirements.txt`（openpyxl==3.1.5 / PyYAML==6.0.2），CI 已统一钉版 |
| Python | setup-python 3.11 与现有 excel-* 工作流一致（生成器不需要 3.12） |
| 提交身份 | 本工作流不提交，无需 git config user.* |

---

## 3. 工作流设计（WF-0，简单版）

### 3.1 步骤编排
1. Checkout（fetch-depth: 1 足够，不提交）
2. Setup Python 3.11 + `pip install -r requirements.txt`
3. **生成**：`generate_manifests.py --excel --check`（一次完成生成 + 一致性校验；不写回 Excel）
4. **导出快照（可选只读产物）**：`generate_manifests.py --excel --export-json <tmp>/snapshot.json`，仅用于证据，不覆盖仓库内 `config/data/manifests-excel-snapshot.json`
5. **clone 两个小仓**：循环 `git clone --depth 1` 到 `$RUNNER_TEMP/local-sync/<纯名>`，断言目录存在 + `git log -1` 有 commit + 非空
6. **pull 幂等**：对同一目录再跑 `git pull --ff-only`（浅克隆 --depth 1 下通常 already up to date；不强制 fetch 历史）
7. **轻量断言汇总**：输出表格到 `$GITHUB_STEP_SUMMARY`；任一步失败即 job 红灯（默认 bash `set -euo pipefail`）
8. **证据 artifact**（`if: always()`）：生成后的 manifests 差异摘要 + clone 日志（retention 3 天）

### 3.2 CI 加固（内置，呼应健康检查建议但不偏离简单版）
- `concurrency` 按 ref 分组，新 push 取消旧跑
- `timeout-minutes: 20`（只生成 + clone 两个小仓，足够）
- `permissions: contents: read`
- `push.branches: [main]`、`paths` 不限制（Excel 变更触发 excel-sync 已有；这里做生成+clone 验证）
- clone 失败如实红灯（不吞异常），summary 区分「仓库不可达」「HEAD 缺失」「生成 check 失败」
- 不注入 GH_PAT（两个仓匿名可访问；如需私有仓再扩展）

### 3.3 为什么这比 WF-1 简单
- 只跑现有生成器 + 两条 git clone，无 kit、无交互菜单、无 repo init/sync、无 ghcr 网络依赖
- 不提交、不打 tag、无副作用

---

## 4. 完整 workflow YAML（WF-0）

> AI 执行时：新建 `.github/workflows/excel-generate-local-sync.yml`，原样写入以下内容。

```yaml
# excel-generate-local-sync.yml — WF-0 简单版：Excel→manifests 生成 + 两个小仓本地 clone/pull
# 用户路径（只读，不提交）：
#   1) 从 config/data/manifests.xlsx 生成 manifests 并 --check 校验
#   2) 把两个小仓从 GitHub HTTPS clone 到本地临时目录，验证可访问 + HEAD 有 commit
#   3) 再 pull 一次验证幂等；输出证据与汇总，不 git commit / 不 push
name: Excel Generate + Local Repo Sync

on:
  pull_request:
  push:
    branches: [main]
  workflow_dispatch: {}

permissions:
  contents: read

concurrency:
  group: wf0-excel-generate-local-sync-${{ github.ref }}
  cancel-in-progress: true

env:
  SYNC_REPOS: "zeek-zhao/product-sample.git,zeek-zhao/obsidian-sample.git"

jobs:
  generate-and-sync:
    name: 生成 manifests + 本地同步两个小仓
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - name: 检出
        uses: actions/checkout@v4

      - name: 准备 Python 3.11
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"
          cache: pip

      - name: 安装依赖（requirements.txt 统一钉版）
        run: python3 -m pip install -r requirements.txt

      - name: Excel → manifests 生成并校验（只读门禁，不回写 Excel）
        id: generate
        run: |
          set -euo pipefail
          python3 tools/generate/generate_manifests.py --excel --check
          python3 tools/generate/generate_manifests.py --excel \
            --export-json "$RUNNER_TEMP/snapshot.json"
          echo "生成快照证据: $RUNNER_TEMP/snapshot.json"

      - name: 本地 clone 两个小仓（HTTPS，匿名，不写回仓库）
        id: clone
        run: |
          set -euo pipefail
          mkdir -p "$RUNNER_TEMP/local-sync"
          IFS=',' read -ra REPOS <<< "$SYNC_REPOS"
          : > "$RUNNER_TEMP/clone.log"
          for repo in "${REPOS[@]}"; do
            repo="$(echo "$repo" | xargs)"
            [ -n "$repo" ] || continue
            bare="${repo##*/}"; name="${bare%.git}"
            url="https://github.com/${repo}"
            echo "== clone ${url} ==" | tee -a "$RUNNER_TEMP/clone.log"
            git clone --depth 1 "$url" "$RUNNER_TEMP/local-sync/$name" 2>&1 | tee -a "$RUNNER_TEMP/clone.log"
            test -d "$RUNNER_TEMP/local-sync/$name/.git"
            head="$(git -C "$RUNNER_TEMP/local-sync/$name" log -1 --format=%H)"
            [ -n "$head" ] || { echo "::error::${name} HEAD 为空"; exit 1; }
            echo "OK ${name} HEAD=${head}" | tee -a "$RUNNER_TEMP/clone.log"
          done

      - name: 幂等复拉（同一目录 git pull，应无变更或快进）
        id: pull
        run: |
          set -euo pipefail
          IFS=',' read -ra REPOS <<< "$SYNC_REPOS"
          for repo in "${REPOS[@]}"; do
            repo="$(echo "$repo" | xargs)"
            [ -n "$repo" ] || continue
            bare="${repo##*/}"; name="${bare%.git}"
            echo "== pull $name =="
            git -C "$RUNNER_TEMP/local-sync/$name" pull --ff-only 2>&1 | tee -a "$RUNNER_TEMP/clone.log"
          done

      - name: 上传证据
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: wf0-evidence
          retention-days: 3
          path: |
            ${{ runner.temp }}/snapshot.json
            ${{ runner.temp }}/clone.log

      - name: 结果汇总
        if: always()
        env:
          C_GENERATE: ${{ steps.generate.conclusion }}
          C_CLONE: ${{ steps.clone.conclusion }}
          C_PULL: ${{ steps.pull.conclusion }}
        run: |
          STATUS=success
          for c in "$C_GENERATE" "$C_CLONE" "$C_PULL"; do
            [ "$c" = "success" ] || STATUS=failure
          done
          {
            echo "## WF-0 Excel 生成 + 本地同步"
            echo "| 步骤 | 结论 |"
            echo "|---|---|"
            echo "| Excel→manifests 生成校验 | $C_GENERATE |"
            echo "| 两个小仓 clone | $C_CLONE |"
            echo "| 幂等 pull | $C_PULL |"
            echo ""
            echo "同步仓库：$SYNC_REPOS"
            echo "总状态：$STATUS（本工作流不提交、不 push）"
          } >> "$GITHUB_STEP_SUMMARY"
          if [ "$STATUS" = "success" ]; then
            echo "::notice::WF-0 PASS"
          else
            echo "::error::WF-0 FAIL（见步骤结论）"
          fi
```

---

## 5. AI 执行清单

1. 新建 `.github/workflows/excel-generate-local-sync.yml`，写入 §4 YAML。
2. 不修改任何其它文件（尤其不动 `tools/common/pool_kit.py` 的未提交改动、不动现有 excel-* 工作流）。
3. 首次运行若红灯，先看 summary 定位是「生成 check」还是「clone/pull」失败；本方案不在失败时自动改代码。
4. 如需换成其它两个小仓，只需改 `env.SYNC_REPOS`（逗号分隔的 owner/repo.git），其余无需动。

## 6. 后续扩展点（你再点单）
- 把 WF-0 生成结果与仓库内快照做 diff 断言（防生成器悄悄漂移）
- 加第三/第四个仓库（继续用 SYNC_REPOS 扩展）
- 需要提交时再加一个独立 job（当前明确不提交）
- 与 WF-1~WF-6 并发套件一起跑
