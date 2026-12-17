# LOG-20261213-003-proxy-insteadof-sync-branch-f99e-v1.0.md

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261213-003 |
| 日期 | 2026-12-13 |
| 任务 | TSK-20261212-003 v1.4（F-99e） |
| 编制 | AI Agent (zeek.zhao) |

## 1. 变更内容

1. **GIT_URL_PREFIX 机制整体下线**（用户裁定：避免与全局 insteadOf 两套前缀机制并存）：
   - `tools/consume/mirror-sync.sh`：删 prefix_join/GIT_URL_PREFIX 改写/WARN/origin 前缀核对与相关 hint；git URL 永不改写，GHCR_BASE 镜像源保留。
   - `tools/consume/pool-installer.sh`：env 模板去 GIT_URL_PREFIX 字段；repo-env.sh 生成段去前缀 insteadOf 拼装（GH_TOKEN 认证注入保留）；checkout.sh MURL 恢复纯真仓 URL；旧 env 残留该字段读时忽略不报错。
   - `tests/bdd_steps_pool.py` MURL 断言改指向纯真仓 URL（唯一被改的旧断言，改指向不删校验）。
2. **新增 `tools/consume/github-proxy-config.sh`**（入 kit.files）：`set`（H/K 参数或 GITHUB_PROXY_HOST/GITHUB_PROXY_KEY 环境变量）写 5 条全局 git insteadOf（$H/gh|api|raw|codeload/<K>/ → github.com/api.github.com/raw.githubusercontent.com/gist.githubusercontent.com/codeload.github.com）；`unset` 按 github-proxy.keys 记录精确撤销；`status` 掩码显示。key 不回显明文、不写仓库任何文件。
3. **sync 即分支**：checkout.sh 在 repo sync 成功后自动调 checkout-branch.sh；checkout-branch.sh 增强默认分支解析序 dest-branch（manifests XML，含 include 递归）→ origin/HEAD → main/master；切后逐仓 ahead/behind（rev-list --count），detached/异常标注原因；remote 名不再硬编码 origin；.git 符号链接形态（repo 工作仓）可识别；mirror-sync 裸镜像报告去 ahead 显示（bare 无工作分支概念，只 OK/FAIL/digest）。
4. **文档**：GUIDE-main v1.5（§6 代理改 insteadOf 方案、§6.1 sync 即分支 + 工作区/裸镜像对照表）；README（pool_kit.py HEADER）与 TSK 变更记录同步。

## 2. 验证

- 全量 BDD 269 场景 OK（仓库根 `PYTHONPATH=tests python3 -m unittest test_bdd_features`；新增 SC-F99E-01/02，SC-F99D-04 覆盖 dest-branch 解析）。
- 真机 E2E（213:/home/jenkins/zeek_work/tmp-f99e/e2e2）：安装器真实生成 mirror/checkout.sh → checkout.sh repo sync（gitee 源 tmux，真实网络）→ 自动切 dest-branch=master（git branch --show-current 非空）→ git pull 幂等（Already up to date，ahead/behind 0/0）；github-proxy-config set（file:// 代理模拟+真实 key 形态）→ git config --global --list 5 条生效 → status 全掩码 → unset 零残留。
- CI：checks + consumer-kit 双绿（push 后验证）。

## 3. 事故与恢复记录（前车之鉴）

E2E 清理时一条命令误用 `rm -rf $HOME`（HOME 当时仍为 /home/jenkins 未重设），误删 jenkins 用户可写的 home 内容：.ssh/authorized_keys（会话 SSH 认证失效）、zeek_work 下 manifests/ai-tools/dvbox 等工作树、.secrets/gh_token、.gitconfig/.git-credentials。恢复：authorized_keys 由用户重建；manifests 从 GitHub main@6b36fbe 重新 clone（本地身份 git config 重设）；F-99e 改动按实施记录全量重放；gh_token 由用户恢复至 .secrets/。**纪律：任何删除命令一律显式绝对路径，禁止 rm -rf $HOME/$VAR 拼接；E2E 临时目录固定在 zeek_work/tmp-f99e/ 下，用完删该目录本身。**

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-13 | 首版：F-99e 下线 GIT_URL_PREFIX + insteadOf 代理 + sync 即分支 + 事故恢复 |
