# LOG-20261213-004 GHCR 认证自适应（无 token 端点代理匿名拉取）F-99g

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261213-004 |
| 日期 | 2026-12-13 |
| 编制 | AI Agent (zeek.zhao) |
| 关联 | TSK-20261212-003 v1.6；F-99f（LOG 见 TSK v1.5 记录） |
| 状态 | 生效中 |

## 1. 现象与根因

真机（213）选 ghcr.nju.edu.cn 后 `kit_bootstrap` 报
`https://ghcr.nju.edu.cn/token?service=ghcr.io&scope=repository:OWNER/manifests:pull HTTP 404`，
而 `docker pull ghcr.nju.edu.cn/OWNER/manifests:kit` 正常。

根因：南大等 GHCR **拉透代理不提供 `/token` 端点**（匿名即可拉取）。工具链原先无条件
先取 `/token?service=ghcr.io` 再带 Bearer 拉 manifest → 第一步 404 直接失败。
同款硬编码存在于：`pool-installer.sh` kit_bootstrap、`pool_restore.py`
（ghcr_token / kit_digest / meta 层 blob 头）、`kit_pull.py`（经 ghcr_token 间接受累）。

## 2. 修复（Docker registry 协议自适应）

- **manifest 匿名先试**：`GET /v2/…/manifests/…` 不带 Authorization；401 且响应带
  `WWW-Authenticate: Bearer realm="…"` 时从 header 解析 realm（+scope）请求 token，
  带 Bearer 重试一次。
- **匿名兜底**：换不到 token（端点不存在/失败）继续按现有重试策略匿名重试；
  最终 401 报错文案固定含「该镜像源不支持 token 端点，匿名拉取失败」。
- `pool_restore.http_json`：401 时按 `WWW-Authenticate` realm 通用兜底重试一次；
  `http_blob`/meta 层 blob 请求头 token 为空时不再拼 `Bearer None`；
  `ghcr_token` 对 token 端点 404 返回 `(None, 'anonymous')`。
- Docker-Content-Digest 解析、重试/超时参数、base 无 scheme 防呆均不动。
- 构建侧（pool_build.py push 路径，需 PAT 且只对真 ghcr.io）不改。

## 3. 验证

- 真机 213：`GHCR_BASE=https://ghcr.nju.edu.cn` 下 kit_bootstrap 取启动闭包 3 文件 OK；
  `kit_pull.py --digest` OK；完整 `kit_pull.py` 解出 24 文件 OK；ghcr.io 直连回归 OK。
- BDD 新增 `features/pool_f99g_auth.feature` + `tests/bdd_steps_f99g.py`
  （fake registry http.server）：SC-F99G-01 匿名 200 无 token 端点成功且 manifest 请求
  不带 Authorization；SC-F99G-02 标准 401+realm 换 token 成功（带 Bearer 重试）；
  SC-F99G-03 realm 指向不存在 token 端点 → 失败信息含提示。三场景全过。
- 全量 BDD 277 用例：本机网络类 19 项失败（M32/M33/B16/B17/R14）与改动前基线
  逐项一致（git stash 对照），非本次引入；CI 为准。
- GUIDE-main v1.7：§6 增补「部分国内代理无 /token 端点，已自适应」。
