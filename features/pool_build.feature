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
场景: SC-M16-02 组加载统一（B18 起 D3 组内体积分流退役，超大仓由 D7 桶拆分接管）
假如 快照含仓库 "zeek-zhao/a.git" 属组 "app" 大小 1.0 私有
而且 快照含仓库 "upstream/b.git" 属组 "app" 大小 2.0 公开
而且 快照含仓库 "zeek-zhao/huge.git" 属组 "app" 大小 600.0 私有
而且 快照含仓库 "zeek-zhao/other.git" 属组 "qt" 大小 3.0 私有
当 以大小上限 500 加载组 "app"
那么 池内条目数为 3
而且 池内 "a" 加密标记为 "true"
而且 池内 "b" 加密标记为 "false"
而且 超大条目数为 0
而且 组内超大分流已退役 加载组 "app"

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
那么 校验无空组 且组 "robot-ros" 至少 12 仓

  @SC-M37-03 @publish-state
  场景: B2 镜像发布门禁（矩阵内镜像必须存在）
    当 校验镜像发布覆盖 已发布组 "embedded,linux,log,openharmony,other,private,qt,rk-bsp,rk-docs,robot-auto,robot-ros,tools,vue,zeek"
    那么 镜像门禁通过且无缺失

  @SC-M37-04
  场景: B2 镜像门禁拦截矩阵外镜像名（B13 DRIFT 语义）
    当 校验镜像发布覆盖 已发布组 "ai,rk,esp32"
    那么 镜像门禁拦截意外缺失组 "esp32"

  @SC-B13-01
  场景: B13 零 tag 桶首次引导进入 PENDING 且门禁放行
    当 校验镜像发布覆盖 已发布组 "esp,linux"
    那么 B13 零 tag 桶进入 PENDING 且门禁放行

  @SC-B13-02
  场景: B13 矩阵外镜像名进入 DRIFT 被拦截
    当 校验镜像发布覆盖 已发布组 "esp,esp32,linux"
    那么 B13 矩阵外镜像名进入 DRIFT 且被拦截

@SC-B1-01
场景: SC-B1-01 image 维度分桶与加密标记（D6/D3）
  假如 B1 快照含 image 分桶夹具
  那么 image "robot" 分桶只含本镜像仓且加密标记正确
  而且 image "vue" 分桶只含本镜像仓且加密标记正确

@SC-B1-02
场景: SC-B1-02 桶超限仅告警与内容 key SKIP（B20/R08：D7/D8 自动拆分退役）
  假如 B1 快照含 image 分桶夹具
  那么 桶超限不自动拆分且内容 key 稳定可 SKIP

@SC-B1-03
场景: SC-B1-03 确定性打包与禁 locked/浅仓（D9/D8）
  那么 构建层确定性打包且禁 locked.xml 生成与浅仓

@SC-B3-01
场景: SC-B3-01 mirror 落顶层布局与多镜像路由（D10/PLN-20261210-001）
  那么 mirror 真身落顶层布局且多镜像路由冲突报错

@SC-B3-02
场景: SC-B3-02 pool-state 缓存与本地清单（B3.3/D11）
  那么 pool-state 命中跳过且本地清单含 project

@SC-B3-03
场景: SC-B3-03 kit 并发下载与解密 umask（B3.4/B3.6）
  那么 kit 并发下载与解密目录 umask 0700

@SC-B4-01
场景: SC-B4-01 编排 plan 零下载输出六要素（B4.2）
  假如 B4 编排 plan 夹具（robot+vue 组含私有仓）
  那么 plan 输出组数仓数镜像体积私钥标志与落位目录
  而且 plan 一次判定 need_key 为真（不逐组弹窗）

@SC-B4-02
场景: SC-B4-02 apply 注入 executor 且 verify 报缺漏（B4.1/E2/E16）
  当 B4 apply 注入 executor 逐镜像落位
  那么 每镜像只调一次 executor 且 need_key 单一标志透传
  当 B4 verify 给定已落位 origin 集合
  那么 verify 报告缺失 origin 且覆盖判定正确

@SC-B4-03
场景: SC-B4-03 启动器 EOF 友好与 dry-run 不被组校验拦截（B4.3/B4.4）
  那么 启动器 -h 用法含 --dry-run/--list-only 且与示例一致
  而且 启动器 stdin EOF 打印用法退出 0 且无假密钥提示
  而且 启动器版本号从 config 读取无硬编码

@SC-T01-01
场景: SC-T01-01 configure-only 只写 pool-restore.env 零下载退出（TSK-20261210-010 先配置后执行）
  那么 启动器 configure-only 生成 env 且不触发落位
  而且 启动器用法含 configure-only 示例

@SC-T01-02
场景: SC-T01-02 非终端 stdin 交互询问显式报错不静默继续（TSK-20261210-010 私钥不再无声跳过）
  那么 启动器非终端 stdin 加密组询问显式报错 rc2

@SC-B6-E12
场景: SC-B6-E12 子模块仓告警不静默失败（E12）
  那么 构建层检测子模块并告警且文档提示

@SC-F93-01
场景: SC-F93-01 ask 私钥询问经 /dev/tty 兜底（stdin 非终端仍有控制终端时不丢交互，F-93）
  那么 ask 私钥询问经 /dev/tty 兜底可交互

@SC-F93-02
场景: SC-F93-02 加密组判定与计划 need_key 同源（.list 缺失走快照兜底，F-93）
  那么 启动器加密组判定含快照兜底与计划同源

@SC-F93-03
场景: SC-F93-03 无控制终端时仍显式 rc=2（F-93）
  那么 无控制终端 stdin 加密组询问仍显式报错 rc2

@SC-F94-01
场景: SC-F94-01 manifests.bundle dock clone 落命名分支（HEAD-only bundle 修复 checkout.sh unable to resolve HEAD，F-94）
  那么 HEAD-only manifests.bundle dock clone 落 main 分支且远端可解析

@SC-F95-01
场景: SC-F95-01 组清单累积并集只增不减（F-95）
  假设 pool-groups.txt 已含组 1,2
  当 再次合并组 3,2
  那么 组清单并集为 1,2,3 且不覆盖历史

@SC-F95-02
场景: SC-F95-02 checkout.sh 使用 default.xml + -g + --reference，弃用 default-local.xml（F-95）
  那么 checkout.sh 使用 default.xml 且含 -g/--reference，不再使用 default-local.xml

@SC-F95-03
场景: SC-F95-03 repo init -g 只同步选中组、镜像缺仓不参与（F-95，repo 实测）
  那么 repo init -g 只同步选中组、未选组仓不参与
