Feature: F-99g GHCR 认证自适应（realm 兜底 + 匿名拉透代理）
  部分 GHCR 拉透代理（如 ghcr.nju.edu.cn）不提供 /token 端点，匿名即可拉取；
  kit_bootstrap / kit_pull / pool_restore 不再硬编码先取 /token 再拉 manifest，
  改为 Docker registry 协议自适应：manifest 匿名先试，401 且带
  WWW-Authenticate: Bearer realm=... 时按 realm 解析 token 端点换取 token 重试，
  换不到 token 则匿名重试并在最终错误中说明。

  @SC-F99G-01
  Scenario: 无 token 端点的拉透代理（匿名 manifest 200）成功且不带 Authorization
    Given 启动 fake registry 模式 "anonymous200"
    当 运行 kit_bootstrap 认证流程
    那么 bootstrap 成功且输出含 "启动闭包已就位"
    而且 manifest 请求未携带 Authorization 头

  @SC-F99G-02
  Scenario: 标准 401 + WWW-Authenticate realm 按 realm 换 token 成功
    Given 启动 fake registry 模式 "realm401"
    当 运行 kit_bootstrap 认证流程
    那么 bootstrap 成功且输出含 "启动闭包已就位"
    而且 manifest 请求携带 Bearer token 来自 realm

  @SC-F99G-03
  Scenario: realm 指向不存在的 token 端点时匿名失败且报错含提示
    Given 启动 fake registry 模式 "realm404"
    当 运行 kit_bootstrap 认证流程
    那么 bootstrap 失败且错误含 "该镜像源不支持 token 端点"
