# LOG-20261213-002 F-99d：WARN 静音 + FAIL 真实 stderr/GH_PAT 注入 + pool-stats 落位 + checkout-branch

任务：TSK-20261212-003 v1.3 追加（用户真机四点反馈，已确认方案 C/D）。

## 1. 背景

用户真机反馈：① GIT_URL_PREFIX 留空（直连）时 gitee 源仓也被报「origin 前缀与 GIT_URL_PREFIX 不一致」WARN，属噪音；② manifests.git fetch FAIL 但用户可直连 GitHub，需要真实 stderr 定位根因（结论见 §4）；③ pool-stats.json 未随落位进 mirror 根，`--images-only` 镜像层校验开箱不可用（方案 C）；④ repo sync 后 detached HEAD，git pull 不可用，需一键转分支（方案 D）。

## 2. 改动

### 2.1 mirror-sync.sh（tools/consume/）
- WARN 静音：仅当显式设 GIT_URL_PREFIX 且 origin 为 github 源且不带前缀时 WARN；gitee 等镜像源不参与前缀核对。保留现 origin 仅 fetch 语义不变。
- FAIL 真实 stderr：fetch 改 `2>mktemp` 捕获，FAIL 行附 stderr 前 2 行摘要（≤200 字符），报告追加 `--- fetch stderr (<仓>) ---` 段（前 5 行）。
- hint 收敛：默认不再输出「直连超时可设 GIT_URL_PREFIX」；仅 stderr 属认证/超时类（*uthenticat*/*uthoriz*/*403*/timed out/timeout/Could not resolve）时提示一次，指向 GH_PAT（私有仓）与 GIT_URL_PREFIX（超时）。
- GH_PAT 认证注入：pool-restore.env（或同名环境变量）存在 GH_PAT 且 origin 为 github 源时，fetch 以 `git -c http.extraHeader="Authorization: Basic base64(x-access-token:<PAT>)"` 临时注入——token 不写裸仓 config、不落盘。新增 `--auth-check <PAT>` 自检模式（组装+base64 往返校验，不回显 token）。
- `--stats <路径>`：显式指定 pool-stats.json；缺省候选 `<mirror根>/pool-tools/pool-stats.json`、`<mirror根>/pool-stats.json`；IMAGE-SKIP 行列出两个候选路径与 --stats 提示。

### 2.2 pool_orchestrator.py
- kit_executor_factory 增加 `snapshot_path` 参数（run 子命令透传 args.snapshot）；快照旁存在 pool-stats.json 时复制进 landing 根（方案 C），缺失仅 warn（镜像层校验用 --stats 兜底）。落位行为零变化（仅新增文件复制）。

### 2.3 checkout-branch.sh（新增，入 kit.files）
- repo sync（detached HEAD，revision 是分支名也 detach）后一键转远端默认分支：逐仓 `git checkout -B <默认分支> --track origin/<同名>`；默认分支经 `symbolic-ref refs/remotes/origin/HEAD` 解析，取不到回退 main/master 候选序；已在分支的仓跳过；逐仓报告 OK/FAIL，失败不影响其余（exit 1 表示有失败）。`--selftest` 纯函数自检。

### 2.4 文档
- GUIDE-main：§6 GH_PAT 开关块、--stats 用法；§6.1 一键转分支姿势（checkout-branch.sh）、排障改按 stderr 分类；变更记录 v1.4。
- pool_kit.py README HEADER：第五节更新姿势 + FAQ Q2/Q3 重写（GH_PAT、stderr 分类、--stats）。

## 3. BDD（tests/bdd_steps_f99d.py + features/pool_f99d_sync_auth_branch.feature，263→267）
- SC-F99D-01 WARN 静音（直连两仓无 WARN；显式前缀时仅 github 仓 WARN，保留 origin 仅 fetch）。
- SC-F99D-02 FAIL stderr 摘要 + GH_PAT 注入（断言 token 不进裸仓 config/不回显）+ --auth-check 自检。
- SC-F99D-03 IMAGE-SKIP 候选路径提示 + --stats 显式指定。
- SC-F99D-04 checkout-branch.sh 离线真 git 沙箱（detached→main+track、已在分支不动、origin/HEAD 缺失回退候选序、无远端引用仓 FAIL 不影响其余）。
- 改指向断言（SC-F99-03，bdd_steps_f99.py and_f99b_skip_hint）：FAIL 行「hint: 直连 GitHub 超时可设 GIT_URL_PREFIX」→ FAIL 行带 stderr 摘要且报告含 stderr 段、本地路径类错误无 hint。feature 场景文本未改。

## 4. manifests.git FAIL 根因结论

用户直连 GitHub 可用（已确认），排除网络/前缀。origin 推导 URL 复核正确（`prefix_join` 空前缀=原样 `https://github.com/zeek-zhao/manifests.git`，owner 不缺）。根因：**manifests.git 为私有仓，非交互 `git fetch` 匿名认证失败**——修复即 §2.1 GH_PAT 临时注入；失败时 FAIL 行已带真实 stderr，可直接核验。

## 5. 验收

- 全量 BDD 267 OK（`cd tests && python3 -m unittest test_bdd_features`）。
- CI checks + consumer-kit 双绿（kit.files 已加 checkout-branch.sh，tools/** paths 覆盖）。
