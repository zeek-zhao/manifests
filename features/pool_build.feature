功能: 镜像池构建工具（pool_build）

@SC-M16-01
场景: SC-M16-01 仓库名与克隆地址解析
假如 条目 name 为 "zeek-zhao/kuaidian.git" platform 为 "github"
当 解析 pure_name 与 repo_url
那么 纯名为 "kuaidian"
而且 克隆地址为 "https://github.com/zeek-zhao/kuaidian.git"
假如 条目 origin 为 "cocowts/qt-learn-code.git" name 为 "qt/qt-learn-code.git" platform 为 "github"
当 解析 pure_name 与 repo_url
那么 克隆地址为 "https://github.com/cocowts/qt-learn-code.git"（origin 优先）
假如 条目 name 为 "sample.git" platform 为 "yoctoproject" 且无 origin
当 解析 pure_name 与 repo_url
那么 克隆地址为 "https://yoctoproject.org/git/zeek-zhao/sample.git"

@SC-M16-02
场景: SC-M16-02 组加载与超大仓拆分（D3 决策）
假如 快照含仓库 "zeek-zhao/a.git" 属组 "app" 大小 1.0 私有
而且 快照含仓库 "upstream/b.git" 属组 "app" 大小 2.0 公开
而且 快照含仓库 "zeek-zhao/huge.git" 属组 "app" 大小 600.0 私有
而且 快照含仓库 "zeek-zhao/other.git" 属组 "qt" 大小 3.0 私有
当 以大小上限 500 加载组 "app"
那么 池内条目数为 2
而且 池内 "a" 加密标记为 "true"
而且 池内 "b" 加密标记为 "false"
而且 超大条目数为 1
而且 超大仓 "huge" 理由含 "D3"

@SC-M16-03
场景: SC-M16-03 红线自检（private 层必须加密才能推送公开镜像）
假如 红线输入 JSON {"rows":{"0":["0","d1","amd64","1.0","jwe","[k]"],"1":["1","d2","amd64","0.9"]},"repos":[{"name":"a","layer_index":0,"encrypted":true},{"name":"b","layer_index":1,"encrypted":false}]}
当 执行红线自检
那么 红线通过
假如 红线输入 JSON {"rows":{"0":["0","d1","amd64","1.0"]},"repos":[{"name":"a","layer_index":0,"encrypted":true}]}
当 执行红线自检
那么 红线拦截且信息含 "红线拦截"

@SC-M16-04
场景: SC-M16-04 跨平台凭证注入（根治 5 组从未产出）
# github 平台注入 GitHub PAT；gitee/gitlab 公开仓匿名 clone，避免 GitHub token 被对端拒绝
当 按平台 "github" 注入克隆凭证 URL "https://github.com/zeek-zhao/a.git" token "PAT_X"
那么 注入后 URL 含 "x-access-token:PAT_X@"
当 按平台 "gitee" 注入克隆凭证 URL "https://gitee.com/weidongshan/esp32.git" token "PAT_X"
那么 注入后 URL 不含 "x-access-token"
当 按平台 "gitlab" 注入克隆凭证 URL "https://gitlab.com/firefly-linux/kernel.git" token "PAT_X"
那么 注入后 URL 不含 "x-access-token"

@SC-M16-05
场景: SC-M16-05 配置组在快照均登记有仓（D3 校验兜底）
当 校验配置组在快照均登记有仓
那么 校验无空组 且组 "rk" 至少 7 仓

  @SC-M37-03
  场景: O6 镜像发布门禁（已发布或显式待发布）
    当 校验镜像发布覆盖 已发布组 "ai,app,blog,devops,linux,qt,robot,smoke,tools,vue"
    那么 镜像门禁通过 且未发布组含 "rk" 且无意外缺失

  @SC-M37-04
  场景: O6 镜像门禁拦截未声明的缺失组
    当 校验镜像发布覆盖 已发布组 "ai,rk"
    那么 镜像门禁拦截意外缺失组 "app"
