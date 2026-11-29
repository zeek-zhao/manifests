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
