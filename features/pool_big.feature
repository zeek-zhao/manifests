@M20
功能: D3 大仓独立镜像（浅仓）
# D3 大仓独立镜像（浅仓=仅 default 分支当前版本，无历史）

@SC-M20-01
场景: 大仓白名单解析与浅仓语义标注
  假如 白名单文件内容 "robot:ApolloAuto/apollo.git"
  当 解析大仓白名单
  那么 得到条目 组 "robot" 路径 "ApolloAuto/apollo.git" 镜像名 "robot-apollo-big"

@SC-M20-02
场景: 大仓条目为浅仓且公开
  假如 大仓条目 组 "robot" 仓 "apollo" 头指针 "abc123"
  当 生成大仓清单条目
  那么 条目含 浅仓标记 "shallow" 为真
  而且 条目含 公开标记 "encrypted" 为假
  而且 tag 名为 "robot-apollo-big-20261129" 与固定 "robot-apollo-big"
