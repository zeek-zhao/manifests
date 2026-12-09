# DSN-20261208-003 ci-validation-suite-v1.0

| 编号 | DSN-20261208-003 |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待审 |
| 状态 | 草稿（**已过时**：被《DSN-ci-seven-things》CI 七件事设计取代） |

# GitHub CI 验证工作流设计（简单版 v1）

> 文档版本：v1.0 ｜ 适用范围：交互式一键安装 E2E + 可并发扩展的多场景 CI 套件
> 状态：设计稿（本地文档，**尚未写入任何 workflow 文件**；由 AI 按本文执行落地）
> 原则：模拟真实用户使用：真 ghcr → 拉 kit → 交互选组 → 整组还原 → mirror 落位 → repo init/sync → 断言 → 清理
> 注意：用户已有未提交改动 `tools/common/pool_kit.py`（本方案不覆盖，不修改）

---

## 1. 需求与边界

### 1.1 用户选择（已确认）
| 项目 | 选择 |
|---|---|
| 场景范围 | **交互一键安装**（从 ghcr 拉 kit，交互选组，整组还原 + mirror 落位 + repo init/sync） |
| E2E 数据源 | **真 ghcr 镜像**（不用 fake registry；生产 kit/镜像，模拟真实用户） |
| 触发方式 | **PR / push main**（作为合流门禁；不干扰现有 ci.yml 单测门禁） |
| 交付形式 | 方案说明 + 完整 workflow YAML（本文 §4） |
| 扩展要求 | 按功能设计**多个可并发跑的 CI**，先把并发套件清单列出来，用户再定先做哪个 |

### 1.2 本方案不做什么
- 不改 `.github/workflows/ci.yml`（现有单测门禁保留，独立并行）
- 不做假 registry / 非交互 --yes / 失败路径门禁（后续按需扩）
- 不碰密钥、不改 config、不改任何 Python 工具代码
- 不写 `docs/90-archive/`（归档不动）

### 1.3 已知约束（来自仓库实况与既往审查）
1. ghcr 匿名 token 端点曾对本 IP 出现 DENIED >3h（TSK-041:43）；E2E 需 GH_PAT secret 做 403 回退，否则可能假红。
2. `pool-e2e.yml` 已有 full/quick/L4 链，但它是“生成+消费”自建闭环（打 ci tag、临时密钥），**不是“用户从生产 stable 桶安装”的模拟**；本方案补齐这一gap。
3. 交互入口的 `ask()` 在 stdin EOF 时 exit 0（假绿）：CI 中必须**喂真实 stdin**（`printf` 管道），并断言落位产物存在，不能只看 installer 退出码。
4. 交互分支 `--group` 解析依赖 `.groups.txt`（旧口径，双源），若菜单可读但 groups 文件缺失会失败；本方案用真实 stdin 输入组名触发交互路径，若该缺陷导致红灯则如实暴露（不在本方案内修复）。
5. 落位根必须在 kit 解包目录之外（默认 `./.repo-mirror`），CI 用独立临时目录避免污染 runner workspace。
6. `pool_restore.py` 双副本中 `pool-tools/` 是旧版（缺 F-88 修复）；本方案只从真 ghcr 拉 kit（生产发布用 tools/ 修复版），不涉及本地副本。

---

## 2. 可并发 CI 套件清单（先列出来，由你定先做哪个）

所有工作流彼此独立、互不依赖、可同时跑；每个都带顶层 `concurrency`（按 workflow 名分组，push 新提交取消旧跑）与 `timeout-minutes`。

| 编号 | 工作流文件 | 场景（模拟真实使用） | 数据源 | 触发 | 状态 |
|---|---|---|---|---|---|
| WF-1 | `e2e-install-interactive.yml` | **交互一键安装**：拉 stable kit → 菜单选组 → 还原 → mirror → repo init/sync → 断言 | 真 ghcr (production stable) | PR + push main + dispatch | **本方案先做（简单版）** |
| WF-2 | `e2e-install-noninteractive.yml` | 非交互自动化用户：`--group <桶> --yes --date` 脚本化安装，带 tag 贯通断言 | 真 ghcr (stable/指定 tag) | PR + push main + dispatch | 待定 |
| WF-3 | `e2e-offline-l2.yml` | 离线用户：fake_registry 自建池 → token/blob → 还原 → 幂等断言（零网络零 PAT） | 本地 fake registry | PR + push main + dispatch | 待定 |
| WF-4 | `e2e-failure-paths.yml` | 异常使用：无私钥/错 key/缺桶 tag/非法组名 → 可读错误 + 正确 rc，禁止 traceback | 真 ghcr + 本地夹具 | PR + push main + dispatch | 待定 |
| WF-5 | `e2e-upgrade-idempotent.yml` | 老用户升级：先装旧 stable，再重跑同组 → SKIP_RESTORE/SKIP_MIRROR，证据零二次下载 | 真 ghcr | dispatch + schedule | 待定 |
| WF-6 | `e2e-perf-gate.yml` | 大桶/高并发性能门禁：`--jobs 4/8` 落位耗时与体积上限，产物大小断言 | 真 ghcr | dispatch（昂贵） | 待定 |

> 全部落地后，PR 上会并发跑 WF-1~WF-4（WF-5/6 手动或定时）。本轮只输出 WF-1 的完整 YAML。

---

## 3. WF-1 设计要点（交互一键安装）

### 3.1 真实用户路径（逐步模拟）
1. **准备**：`actions/checkout` + setup-python 3.12（与 ci.yml 一致；`extractall(filter="data")` 需要）+ 安装 repo 工具（真用户从清华源，不可达回退官方源）。
2. **拉 kit**：用仓库内 `tools/consume/kit_pull.py` 经 registry API 拉 `ghcr.io/<owner>/manifests:kit` 到临时目录，`sha256sum -c checksums.txt` 校验完整性（与 `pool-e2e-quick.yml` 同口径）。
3. **列组**：`bash pool-installer.sh --list-only`（真实菜单入口第一步），把输出保存到日志。
4. **交互选组**：用 `printf '%s\n' 'esp'` **管道喂 stdin**，跑 `bash pool-installer.sh --landing-root <tmp> --registry-base <ghcr-base>`（无 `--group`、无 `--yes`，走真实交互路径）。注意 `ask()` EOF 友好行为：必须保证 stdin 有内容且组内有效。
5. **落位断言**：`python3 tools/tests/e2e_assert.py --landing <tmp> --groups esp --expect-images esp`（复用现有断言器：清单仓 commit、清单结构、落位 HEAD 与 revision 一致）。
6. **真实 repo init/sync**：`repo init -u file://<tmp>/manifest -m default.xml --no-clone-bundle` + `repo sync -j4`（与 `pool-e2e.yml` 同口径；池外仓 fetch 失败 WARN 容错），随后 `e2e_assert.py --workspace <ws> --check-checkout` 校验路径一致。
7. **幂等复跑**：再跑一次交互安装（同样 stdin），断言 manifest md5/commit 不变（`e2e_assert.py --idempotent-baseline/--idempotent-before`）。
8. **证据 artifact**：上传 installer 日志、落位 manifest 目录、断言输出；`if: always()`。
9. **结果 summary**：汇总各关键步骤 conclusion（step 上下文没有 job.status，参照 pool-e2e.yml summary 写法），全绿才 PASS。

### 3.2 CI 加固项（本方案已内置，解决健康检查中的 P0/P1）
- `concurrency: group: wf1-${{ github.workflow }}-${{ github.ref }}`（push 旧跑自动取消）
- `timeout-minutes: 45`（单桶交互链足够，防无限挂起）
- `permissions: contents: read, packages: read`
- action pin：用 `@v4`/`@v5` 带注释说明（本方案按“简单版”不强制 SHA；若你要求 pin SHA，后续统一做）
- `GH_PAT` 注入：作为 `tools/consume/kit_pull.py` / `pool_restore.py` 的 403 回退凭证（已知 ghcr DENIED 风险）；secret 不在日志打印
- 不写 `[skip ci]`；不上传私钥类 artifact

### 3.3 失败即真实的失败
- installer 退出码为 0 但落位缺失：由步骤 5/6/7 的断言兜住（防假绿）。
- `repo sync` 对池外仓 WARN 容错（与现有 e2e 一致），但不掩盖池内仓失败。
- ghcr DENIED 且无 GH_PAT：如实红灯，summary 里提示“配置 GH_PAT secret 后重试”。

---

## 4. 完整 workflow YAML（WF-1）

> AI 执行时：新建文件 `.github/workflows/e2e-install-interactive.yml`，内容如下（原样写入）。
> 本文件尚未写入仓库；本方案仅为设计文档。

```yaml
# e2e-install-interactive.yml — WF-1 简单版：模拟真实用户「交互一键安装」全链
# 用户路径：拉生产 kit → 交互菜单选组 → 整组还原 → mirror 落位 → repo init/sync → 断言 → 幂等复跑
# 与 ci.yml（单测门禁）并行独立；与 pool-e2e.yml（自建 ci tag 闭环）互补：
#   本工作流验证「生产 stable 桶对真实用户可用」，不构建、不打 tag、不用私钥。
name: E2E Install Interactive

on:
  pull_request:
  push:
    branches: [main]
  workflow_dispatch:
    inputs:
      group:
        description: "交互选组时喂给菜单的桶名（单桶）"
        required: false
        default: "esp"
        type: string

permissions:
  contents: read
  packages: read

concurrency:
  group: wf1-e2e-install-interactive-${{ github.ref }}
  cancel-in-progress: true

env:
  POOL_OWNER: ${{ vars.GHCR_OWNER || 'zeek-zhao' }}
  GHCR_BASE: ${{ vars.GHCR_BASE || 'https://ghcr.io' }}
  IMAGE_NAME: ${{ vars.IMAGE_NAME || 'manifests' }}
  E2E_GROUP: ${{ inputs.group || 'esp' }}

jobs:
  interactive-e2e:
    name: 交互一键安装（真 ghcr）
    runs-on: ubuntu-latest
    timeout-minutes: 45
    steps:
      - name: 检出
        uses: actions/checkout@v4

      - name: 准备 Python 3.12
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"   # extractall(filter="data") 需 3.12；与 ci.yml 一致
          cache: pip

      - name: 安装消费侧依赖
        run: python3 -m pip install -r requirements.txt

      - name: 安装 repo 工具（真实用户路径，镜像不可达回退官方源）
        run: |
          mkdir -p "$HOME/bin"
          REPO_URL_EFF="https://mirrors.tuna.tsinghua.edu.cn/git/git-repo"
          curl -sSf --max-time 15 -o "$HOME/bin/repo" "$REPO_URL_EFF/repo" \
            || curl -sSf --max-time 15 -o "$HOME/bin/repo" "https://gerrit.googlesource.com/git-repo"
          chmod +x "$HOME/bin/repo"
          echo "$HOME/bin" >> "$GITHUB_PATH"

      - name: 拉生产 kit 并校验完整性（真 ghcr，registry API）
        env:
          GH_PAT: ${{ secrets.GH_PAT }}
        run: |
          set -euo pipefail
          REG_HOST="${GHCR_BASE#https://}"
          python3 tools/consume/kit_pull.py "$REG_HOST/$POOL_OWNER/$IMAGE_NAME:kit" "$RUNNER_TEMP/kit"
          (cd "$RUNNER_TEMP/kit" && sha256sum -c checksums.txt)
          bash "$RUNNER_TEMP/kit/pool-installer.sh" --version

      - name: 列组（真实交互菜单入口，留存菜单输出）
        run: |
          bash "$RUNNER_TEMP/kit/pool-installer.sh" --list-only | tee "$RUNNER_TEMP/groups.log"
          grep -q "$E2E_GROUP" "$RUNNER_TEMP/groups.log" || {
            echo "::error::所选桶 $E2E_GROUP 不在菜单中"; exit 1; }

      - name: 交互选组一键安装（stdin 喂入真实菜单输入，非 --yes）
        id: install
        env:
          GH_PAT: ${{ secrets.GH_PAT }}
        run: |
          set -euo pipefail
          # 菜单为交互路径：用 printf 管道喂组名（stdin EOF 友好机制要求有真实输入）
          printf '%s\n' "$E2E_GROUP" | bash "$RUNNER_TEMP/kit/pool-installer.sh" \
            --landing-root "$RUNNER_TEMP/mirror" --registry-base "$GHCR_BASE" \
            2>&1 | tee "$RUNNER_TEMP/install.log"

      - name: 落位与清单断言
        id: assert
        run: |
          python3 tools/tests/e2e_assert.py --landing "$RUNNER_TEMP/mirror" \
            --groups "$E2E_GROUP" --expect-images "$E2E_GROUP"

      - name: 真实 repo init/sync + 路径一致性
        id: checkout
        run: |
          set -euo pipefail
          mkdir -p "$RUNNER_TEMP/ws"
          cd "$RUNNER_TEMP/ws"
          repo init -u "file://$RUNNER_TEMP/mirror/manifest" -m default.xml --no-clone-bundle
          repo sync -j4 || echo "WARN: 部分池外仓未检出（构建侧降级，在线回源补齐）"
          cd "$GITHUB_WORKSPACE"
          python3 tools/tests/e2e_assert.py --landing "$RUNNER_TEMP/mirror" \
            --groups "$E2E_GROUP" --workspace "$RUNNER_TEMP/ws" --check-checkout

      - name: 幂等复跑（同组再装一次，manifest 不变）
        id: idem
        env:
          GH_PAT: ${{ secrets.GH_PAT }}
        run: |
          set -euo pipefail
          python3 tools/tests/e2e_assert.py --landing "$RUNNER_TEMP/mirror" \
            --groups "$E2E_GROUP" --idempotent-baseline "$RUNNER_TEMP/before.json"
          printf '%s\n' "$E2E_GROUP" | bash "$RUNNER_TEMP/kit/pool-installer.sh" \
            --landing-root "$RUNNER_TEMP/mirror" --registry-base "$GHCR_BASE" \
            2>&1 | tee -a "$RUNNER_TEMP/install.log"
          python3 tools/tests/e2e_assert.py --landing "$RUNNER_TEMP/mirror" \
            --groups "$E2E_GROUP" --idempotent-before "$RUNNER_TEMP/before.json"

      - name: 上传证据
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: wf1-e2e-evidence
          retention-days: 3
          path: |
            ${{ runner.temp }}/groups.log
            ${{ runner.temp }}/install.log
            ${{ runner.temp }}/mirror/manifest/
            ${{ runner.temp }}/mirror/mirror-manifest.txt

      - name: 结果汇总
        if: always()
        env:
          C_INSTALL: ${{ steps.install.conclusion }}
          C_ASSERT: ${{ steps.assert.conclusion }}
          C_CHECKOUT: ${{ steps.checkout.conclusion }}
          C_IDEM: ${{ steps.idem.conclusion }}
        run: |
          STATUS=success
          for c in "$C_INSTALL" "$C_ASSERT" "$C_CHECKOUT" "$C_IDEM"; do
            [ "$c" = "success" ] || STATUS=failure
          done
          {
            echo "## WF-1 交互安装 E2E（桶：$E2E_GROUP）"
            echo "| 步骤 | 结论 |"
            echo "|---|---|"
            echo "| 交互安装 | $C_INSTALL |"
            echo "| 落位断言 | $C_ASSERT |"
            echo "| repo 检出 | $C_CHECKOUT |"
            echo "| 幂等复跑 | $C_IDEM |"
            echo ""
            echo "总状态：$STATUS"
          } >> "$GITHUB_STEP_SUMMARY"
          if [ "$STATUS" = "success" ]; then
            echo "::notice::WF-1 E2E PASS（生产 stable 桶可交互安装）"
          else
            echo "::error::WF-1 E2E FAIL（见步骤结论；若 ghcr DENIED 请配置 GH_PAT secret 后重试）"
          fi
```

---

## 5. AI 执行清单（按本文落地时）

1. 新建 `.github/workflows/e2e-install-interactive.yml`，写入 §4 YAML。
2. 确认仓库 Secret `GH_PAT` 存在（用于 ghcr 403 回退）；vars `GHCR_OWNER`/`GHCR_BASE`/`IMAGE_NAME` 可选，省略则取 YAML 中占位默认值。
3. 确认 PR/push main 触发不会与现有 `pool-e2e.yml`（push main + workflow_run）冲突：本工作流只消费 stable 桶、不打 tag、不推包，互不依赖。
4. 首次跑若为红灯：先看 install.log 与 summary，区分「ghcr DENIED（需 PAT）」「交互菜单 stdin 问题」「落位断言失败」三类，**不擅自改工具代码**。
5. 不修改任何 workflow 之外文件；不动未提交的 `tools/common/pool_kit.py`。

## 6. 待你确认的后续项

- 是否先落地 WF-1？还是调整 scope（例如改非交互模式 WF-2）？
- WF-2~WF-6 的优先级（你之前的并发套件需求）待你点单后再生成完整 YAML。
- action pin SHA、每日定时、失败路径等加固项是否纳入第二版？
