功能: 池产物落位工具（pool_mirror）

@SC-M16-04
场景: SC-M16-04 裸仓落位与 HEAD 校验
假如 本地裸仓库夹具 已提交文件 "seed.txt" 内容 "m15"
当 以正确头打包落位到 "dest"
那么 落位目录含 HEAD 文件
而且 HEAD 校验通过
当 以篡改头落位到 "dest2"
那么 抛出且信息含 "HEAD 校验失败"

@SC-M16-05
场景: SC-M16-05 repo XML 生成（fetch-base 配置项）
假如 落位条目列表 [{"name": "a.git", "path_name": "a", "head": "abc123def456"}] fetch 前缀 "/tmp/mx/mirror"
当 生成 repo XML 到临时文件
那么 XML 含 '<remote name="pool" fetch="/tmp/mx/mirror/"/>'
而且 XML 含 '<project name="a.git" path="a" revision="abc123def456" remote="pool"/>'

@SC-M16-06
场景: SC-M16-06 池格式防呆（非 git-mirror 拒绝落位）
假如 池清单缺失 format 字段（模拟旧版 HEAD 快照）
当 运行落位命令 参数 "--image ghcr.io/x/y:1 --meta ghcr.io/x/y:1-meta --repo a --mirror-root {tmp}"
那么 抛出且信息含 "git-mirror"
