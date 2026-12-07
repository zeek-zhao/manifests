# TSK-20261207-039 — B21 现状对标复核与 Issue #19 修复执行记录

| 项 | 内容 |
|---|---|
| 文档编号 | TSK-20261207-039 |
| 版本 | v1.0 |
| 日期 | 2026-12-07 |
| 依据 | 用户 B21 执行稿（现状对标复核与 Issue #19 修复执行稿）+ 用户拍板（C3 生产 private 全量端到端 / L4 容器全量本轮做 / 动态统计 size_MB 移除） |
| 分支 | feat/b21-issue19-cleanup（基于 main c0de1d1） |
| 所属分支标注 | main（多分支规范：本任务书与 PR 均标注 main） |

## 1. 范围与决策

- C1：Issue #19 修复——`tools/sync/sync_self_repos.py:49`、`tools/sync/autofill_repos.py:45` 的 `DEFAULT_XLSX` 硬编码 `catalogs/manifests.xlsx`（目录不存在，excel-sync 自 12-04 六连败）改为 `Path(WORKBOOK)`（`pool_config.WORKBOOK = config/data/manifests.xlsx`，与 `stats_report.py:47` 同源）；缺文件时报领域错误 rc=2 不抛栈。
- C2：R14 残留清理——LANG_MAP 死常量删除、docstring/工作流注释 13 列口径、catalog_to_markdown 路径、GUIDE 两份旧口径段落、stats_report size_MB 全退役（含 Top15 块、AUX_TOP_HEAD、饼图锚点）。
- C3（拍板①）：生产 private 41 仓全量端到端（jenkins 本机 `.secrets/jwe.key`）。
- C3-2（拍板②）：L4 容器链——pool-e2e 新增 `l4` 输入与 `consume-l4` 作业（testenv 容器内落位→解密→断言→检出→幂等；l4 隐含 full）。
- 拍板③：动态统计 size_MB 移除；stars/forks/pushed_at 保留。
- big-*/8GB 不重议（B20 定稿 `repo_max_gb: 8`；执行稿"5GB"为笔误）。

## 2. 实施与证据

| 批 | 内容 | 提交 | 验证 |
|---|---|---|---|
| C1+C2 | 路径修复 + R14 清理 + size_MB 退役（SC-R14-1~4） | 768ab7f | BDD 229 绿 |
| C3 | 生产 private 修复：ci tag 不覆盖固定 tag（`resolve_refs`，SC-R06-4） | 361577e | BDD 230 绿 |
| C4 | accept_restore 池外降级容错 + repo 归一 + OWNER 补全（SC-R10） | c4bafbc | BDD 230 绿 |
| C3-2 | L4 容器链布线（SC-R13-2） | db36a7f | BDD 231 绿 |
| C3 | accept_restore --key/--decoder 透传 | ef68d75 | 见 §3 |
| C3 | accept_restore meta 推导修复 + 解密器就近解析 | b27e406 | BDD 231 绿 + pyflakes 全绿 |

### §3 端到端验收（真实输出）

1. **C3 生产 private 全量落位（rc=0）**：`pool-installer.sh --group private --yes --key-dir .secrets --landing-root /tmp/priv21` → `完成：1 组 plan→apply→verify + 清单仓 commit 全部通过`；mirror-manifest.txt 41 行；`.pool-bucket-private.json` 池内 41 仓；加密层经 JWE 解密落位。
2. **C3 检出闭环（G0–G5 全过）**：`accept_restore.py --image manifests:private --repo zeek-zhao/PagePipe.git --landing /tmp/priv21 --key .secrets/jwe.key` → `ACCEPT OK（6/6 通过）`（G0 清单可达 / G1 加密层解密落位 / G2 init / G3 检出 / G5 幂等 0 下载 / G4 幂等重跑）。
3. **C4 L3 扩样 tools 桶**：`installer --group tools` rc=0（3 仓 landed）；`accept_restore.py --image manifests:tools --repo chenxuan520/vim-fast.git --landing /tmp/t21` 首跑 `ACCEPT OK（6/6 通过）`。
4. **生产 rolling tag 事故与修复**：group-pool 的 `tag_mode=ci` 曾把生产 rolling `private` 覆盖为临时密钥密文（private-meta 缺失）→ `resolve_refs` 让 ci tag 不再写 rolling/固定 tag → 已重推生产 private（workflow run 47813016031 success；rolling `private` = `private-20261207` 同 digest b6e62928…，`private-meta` = 939cd4b0… 恢复）。
5. **本地全量回归**：BDD 231 tests OK；`pyflakes tools/` 全绿；`grep catalogs/` 双脚本归零。

### §4 发现的缺陷与修复

| 缺陷 | 根因 | 修复 |
|---|---|---|
| excel-sync 六连败（Issue #19） | DEFAULT_XLSX 指向不存在的 catalogs/ | C1（768ab7f） |
| ci tag 构建覆盖生产 rolling tag | build 未区分 tag_mode=ci | `resolve_refs`（361577e） |
| accept_restore G3 池外降级误判失败 | `Cannot fetch <repo> from <url>` 归一取末段 | 取首段（c4bafbc） |
| accept_restore 裸桶名 token scope 400 | 缺 OWNER 前缀 | `_repo_path` 补 OWNER（c4bafbc） |
| accept_restore 加密桶 meta 403 DENIED | meta 误推独立包 `manifests-meta`（实际=同包 tag `<桶>-meta`） | meta 推导修复（b27e406） |
| 解密器相对路径找不到 | decode_layer 按 CWD 解析 | `_default_decoder()` 就近解析（b27e406） |

### §5 凭证缺口（需用户跟进）

- 本机 GitHub PAT（`（本地 PAT，已脱敏不入库）.`）自 2026-12-07 ~20:00 起全端点 401 Bad credentials（此前可用：dispatch/PR/merge）——API 侧操作（建 PR、workflow_dispatch excel-sync 重建动态统计）受阻；git push 凭证独立仍有效。
- 私有桶 ghcr 拉取：匿名在 `manifests` 包公开时可用；`（本地 PAT，已脱敏不入库）.` 无 read:packages（403）。本机 docker login 凭证具备权限（仅作诊断用，未写入仓库）。

## 6. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-07 | 初版：C1~C4 实施记录、端到端验收、缺陷表、凭证缺口 |
