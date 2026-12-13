@M23
功能: 独立交付安装器（代理菜单/全量勾选/密钥提示/自包含打包）
  作为镜像池消费者
  我需要一个不依赖仓库克隆的安装脚本
  以便交互式完成还原与落位

  @SC-M23-01
  场景: 代理源列表解析与 URL 改写
    假如 代理列表文件 "ghcr.nju.edu.cn 南京大学\n# 注释\ndocker.m.daocloud.io DaoCloud"
    当 解析代理列表
    那么 首项为 "ghcr.nju.edu.cn" 且共 2 项
    当 改写镜像地址 "ghcr.io/zeek-zhao/manifests:kit" 用代理 "ghcr.nju.edu.cn"
    那么 结果为 "ghcr.nju.edu.cn/zeek-zhao/manifests:kit"
    当 改写 API 地址 "https://ghcr.io/v2/zeek-zhao/manifests/manifests/smoke" 用代理 "ghcr.nju.edu.cn"
    那么 结果为 "https://ghcr.nju.edu.cn/v2/zeek-zhao/manifests/manifests/smoke"

  @SC-M23-02
  场景: 默认代理列表必含南京大学源
    当 读取仓库默认代理列表
    那么 含条目 "ghcr.nju.edu.cn" 且位于首位

  @SC-M23-03
  场景: 仓库清单展示数据组装（组/仓/用途）
    假如 池清单 夹具 {"group":"smoke","repos":[{"name":"product-sample","encrypted":false,"purpose":"示例仓库"},{"name":"vue-sample","encrypted":true,"purpose":"前端模板"}]}
    当 组装展示清单
    那么 输出含 "smoke / product-sample / 示例仓库" 且含 "smoke / vue-sample / 前端模板"
    而且 加密仓标记为 ["vue-sample"]

  @SC-M23-04
  场景: 勾选解析含默认全选
    假如 可选仓 ["product-sample", "CThreadPool", "vue-sample"]
    当 解析勾选 "1,3" 默认全选 True
    那么 勾选结果为 ["product-sample", "vue-sample"]
    当 解析勾选 "" 默认全选 True
    那么 勾选结果为 ["product-sample", "CThreadPool", "vue-sample"]
    当 解析勾选 "2" 默认全选 False
    那么 勾选结果为 ["CThreadPool"]

  @SC-M23-05
  场景: 加密仓密钥提示文案
    假如 勾选仓 ["product-sample", "vue-sample"] 清单含加密标记 ["vue-sample"]
    当 生成密钥提示
    那么 提示含 "vue-sample" 且含 "备份仓库" 且含 "jwe.key"

  @SC-M23-06
  场景: pool_restore --list 输出组仓清单
    假如 组镜像尾层清单 夹具 {"group":"smoke","repos":[{"name":"product-sample","purpose":"示例仓库","encrypted":false}]}
    当 执行清单列举
    那么 清单输出 含 "smoke" 与 "product-sample" 与 "示例仓库"

  @SC-M23-07
  场景: 构建清单注入用途说明
    假如 快照仓 "vue-sample" 用途 "前端模板" 条目 {"name":"vue-sample","path":"pools/smoke/vue-sample.tar","encrypted":true,"sha256":"abc"}
    当 注入用途
    那么 条目 purpose 为 "前端模板"

  @SC-M23-08
  场景: kit v2 自包含清单
    当 审视 kit 打包步骤
    那么 kit 清单含 "pool_mirror.py" 且含 "pool-installer.sh" 且含 "pool_restore.py" 且含 "ctd-decoder" 且含 "pool_installer.py"

  @SC-M24-01
  场景: 组编号菜单与仓数
    假如 全量清单 夹具 "ai: a1 a2\napp: b1 b2 b3 b4"
    当 生成组编号菜单
    那么 菜单行含 "1) ai（2 仓）" 且含 "2) app（4 仓）"

  @SC-M24-02
  场景: 仓库空格分隔勾选
    假如 可选仓 ["a", "b", "c"]
    当 解析勾选 "1 3" 默认全选 False
    那么 勾选结果为 ["a", "c"]

  @SC-M24-03
  场景: 密钥提示前置
    当 审视安装器脚本
    那么 密钥提示先于组选择

  @SC-M24-04
  场景: 镜像源菜单状态显示（F-99f：探测改菜单制）
    当 审视安装器脚本
    那么 脚本含 "当前模式" 且含 "选择镜像源编号"

  @SC-M24-05
  场景: 落位路径提示为目录
    当 审视安装器脚本
    那么 落位询问含 "mirror/" 且含 "目录"

@M25
场景: SC-M25-01 unbound 兜底
	当 审视安装器脚本
	那么 脚本对 JWE_KEY 全部带默认值兜底

场景: SC-M25-02 key.txt 放置指引与等待重检
	当 审视安装器脚本
	那么 脚本含 key 目录询问与跳过入口

场景: SC-M25-03 重检失败给原因与重试入口
	当 审视安装器脚本
	那么 密钥未找到时给原因且转仅公开仓不中断

场景: SC-M25-04 双密钥文件名兼容
	当 审视安装器脚本
	那么 密钥就绪路径兼容 jwe.key 与 key.txt

@M26
场景: SC-M26-01 复用前完整性校验自动降级
	当 审视安装器脚本
	那么 脚本含 kit_ok 清单校验且缺失自动降级强制重取

场景: SC-M26-02 复用时 checksums 仅警告
	当 审视安装器脚本
	那么 脚本含复用 checksums 校验且不通过仅警告

场景: SC-M26-03 重取失败重试入口且保留密钥
	当 审视安装器脚本
	那么 脚本含重取失败 r/q 重试入口与密钥保留提示

@B9-4
场景: SC-B9-04 kit 缓存比对远程 digest 不一致自动重取
	当 审视安装器脚本
	那么 kit 缓存比对远程 digest 不一致自动重取

@M27
场景: SC-M27-01 key 目录探测顺序
	当 探测密钥目录 候选 ["/k1", "/k2"] 状态 [False, True]
	那么 选中目录为 "/k2"

场景: SC-M27-02 key 目录只读引用不复制
	当 探测密钥目录 候选 [] 状态 []
	那么 选中目录为 空

场景: SC-M27-03 key 目录交互询问入口
	当 审视安装器脚本
	那么 脚本含 key 目录询问且不再要求放置到工具目录

场景: SC-M27-04 工具目录去密钥化
	当 审视安装器脚本
	那么 脚本不再指引把 key 放置到 TOOLS_DIR

@M28
场景: SC-M28-01 组多选编号解析
	当 解析组选择 "1 2 3 4 14" 组表 ["ai", "app", "blog", "devops", "esp", "linux", "log", "openharmony", "qt", "raspberrypi", "rk", "robot", "smoke", "tools", "vue"]
	那么 组选择结果为 ["ai", "app", "blog", "devops", "tools"]

场景: SC-M28-02 组多选越界报错重输
	当 解析组选择 "1 99" 组表 ["ai", "app"]
	那么 组选择报错含 "越界"

场景: SC-M28-03 多组模式每组默认全选
	当 审视安装器脚本
	那么 脚本含多组模式每组默认全选与逐组小结

  @SC-M29-01
  场景: 组菜单逐行回显编号与仓数
    假如 已就绪组缓存文件 内容为 "ai,app"
    而且 组仓数缓存 ai=2 与 app=1
    当 审视安装器脚本
    那么 安装器含组菜单行打印（编号、组名、仓数齐备）

  @SC-M29-02
  场景: 逐组清单失败不静默
    假如 组仓数缓存 ai=0
    当 审视安装器脚本
    那么 安装器含组菜单失败标注（0 仓或失败提示可见）

  @SC-M29-03
  场景: 安装器关键提示语齐全
    当 审视安装器脚本
    那么 安装器含六步标题提示（仓库清单、勾选仓库、还原与落位）
    而且 安装器含落位目标目录提示（mirror）
    而且 安装器含多组逐组小结与汇总提示（逐组小结、汇总）

  @SC-M30-01
  场景: 多组逐组落位
    假如 已就绪组缓存文件 内容为 "ai,blog"
    当 审视安装器脚本
    那么 安装器含多组落位循环（遍历已选组逐组落位）

  @SC-M30-02
  场景: XML fetch 基路径对齐实际布局
    当 审视安装器脚本
    那么 安装器含 fetch 基路径归一提示（abspath 且不含点斜杠拼接）

  @SC-M30-03
  场景: 密钥路径接受文件与 Windows 形态
    当 审视 pool_installer 模块源码
    那么 密钥探测支持文件路径输入（jwe.key 或 key.txt 直接命中返回其目录）
    而且 密钥探测归一 Windows 反斜杠路径

  @SC-M30-04
  场景: 落位引导规避 WSL 挂载限制
    当 审视安装器脚本
    那么 安装器含 WSL 挂载提示（mnt 下 repo 受限建议原生目录）与 git clone file 示例

  @SC-M31-01
  场景: owner 分类过滤与菜单项
    当 审视安装器脚本
    那么 安装器含 owner 菜单项（我的全部仓库公开加私有）与逐组收集循环
    而且 还原工具支持按 owner 前缀过滤清单（origin 判定）
    而且 构建器清单条目携带 origin 字段（owner 过滤数据链）
    而且 owner 模式按组归属分段还原（收集时记录组内仓列表）
    而且 组菜单枚举经 meta 成对校验（剔除无载荷镜像的 stray tag）
    而且 单仓还原对 ghcr 断连退避重试（3 次退避）

  @SC-M31-02
  场景: mirror 更新与回推指引
    当 审视安装器脚本
    那么 安装器含 mirror 更新指引（重跑安装器刷新）与回推远端指引（set-url 回 GitHub）

  @SC-M31-03
  场景: 密钥路径直问不猜测
    当 审视安装器脚本
    那么 安装器已移除密钥猜测分支（点 pool 与工具目录兼容读取）
    而且 交互模式必问密钥完整路径（空输入重问）

  @SC-M31-04
  场景: 仓序号挑选默认不选回车全选
    当 审视安装器脚本
    那么 安装器仓选择语义为默认不选且回车全选（多组模式逐组询问不自动全选）

  @SC-M31-05
  场景: 全交互无默认
    当 审视安装器脚本
    那么 安装器组与代理与落位询问空输入均重问（无静默默认）
    而且 非交互模式缺组或密钥参数时报错退出

  @SC-M31-06
  场景: 下载前密钥可用性校验
    当 审视安装器脚本
    那么 安装器在下载前校验密钥可用（试解加密层失败即退出）
    而且 还原工具支持仅校验模式（不落盘还原内容）

  @SC-M32-01
  场景: 还原增量更新
    当 审视还原工具与安装器脚本
    那么 本地仓 tar 的 sha256 与池清单一致时跳过下载（SKIP_RESTORE）
    而且 提供 --fresh 强制全量还原

  @SC-M32-02
  场景: blob 断点续传
    当 审视还原工具脚本
    那么 blob 下载支持 Range 续传（.part 段文件与 206 追加与 200 回退全量）

  @SC-M32-03
  场景: 历史版本清理走 packages API
    当 审视构建与清理工具
    那么 历史版本清理经 GitHub packages API 枚举并删除（registry v2 405 不可删）
    而且 保留策略为每组按日期降序 keep=3（kit 稳定 tag 保护、不成对 stray 全删、dry-run 先行）

  @SC-M32-04
  场景: 组菜单带仓数预览
    当 审视安装器脚本
    那么 组菜单行显示每组仓数（如 ai（8 仓））

  @SC-M32-05
  场景: 私有仓 PAT 交互输入屏蔽回显
    当 审视安装器脚本
    那么 owner 模式含私有仓且未注入 GH_PAT 时交互必问（read -s 屏蔽回显）

  @SC-M32-06
  场景: 巡检级端到端冒烟
    当 审视 CI 工作流
    那么 存在巡检级 e2e 冒烟工作流（密钥校验到还原对账全流程）

  @SC-M32-07
  场景: 代理清单环境注入
    当 审视安装器脚本
    那么 代理清单支持 POOL_PROXIES 环境变量追加

  @SC-M32-08
  场景: 历史债清理执行记录
    当 审视任务文档
    那么 M32 文档记录历史债清理的执行范围与结果（每组保留最近 3 版）

  @SC-M33-01
  场景: 勾选序号显式报错
    当 审视安装器脚本
    那么 勾选解析越界或 0 序号显式报错带 token（不静默丢弃）
    而且 选定后回显已选清单确认生效

  @SC-M33-02
  场景: 组菜单 0 复合输入拦截
    当 审视安装器脚本
    那么 组输入含 0 且非单独 0 时拦截提示（0 只能单独输入即 owner 全克隆）

  @SC-M33-03
  场景: owner 模式逐组勾选
    当 审视安装器脚本
    那么 owner 模式逐组列出仓清单供编号勾选（回车=该组全选）

  @SC-M33-04
  场景: manifest 三问列候选选编号
    当 审视还原工具与安装器脚本
    那么 manifest 对齐采用三问列候选（仓候选含手动 URL、XML 文件列表、分支列表）
    而且 全交互无默认（无输入重问）

  @SC-M33-05
  场景: 还原产物 repo mirror 布局
    当 审视还原工具脚本
    那么 产物落盘为 manifests.git 与顶层 <path>.git（池 tar 解压 repo --mirror 原生布局且无平铺 legacy）
    而且 mirror-info.txt 记录选定 URL 分支与 XML

  @SC-M33-06
  场景: HEAD commit 对账
    当 审视构建与还原工具脚本
    那么 构建清单 entry 记录 commit 且还原后 git rev-parse HEAD 与之对账（不一致报缺）

  @SC-M33-07
  场景: decode fd3 注入在串行化锁内（F-88 竞态回归）
    当 审视 ctd-decoder fd3 注入与 decode 串行化锁的相对位置
    那么 dup2 到 fd3 必须在 _DECODE_LOCK 锁内执行

  @SC-F97-01
  场景: F-97 组选解析兼容 TSV 菜单行（cut 首列，纯组名落清单）
    假如 MENU_TSV 夹具含 embedded 与 linux 两个 TSV 行
    当 按编号 "1 2" 解析组选择
    那么 选中组名为 "embedded,linux" 且不含 TSV 附加列

  @SC-F97-02
  场景: F-97 manifests 本地镜像与组名净化接线
    当 审视安装器脚本与生成的 checkout.sh
    那么 manifests.git 镜像种子自 bundle 且尽力 fetch 更新且 checkout 清单源本地优先缺失回退 https 且组名净化跳过纯数字条目

  @SC-F97-03
  场景: by-owner 全链清除（生成分片/kit 分发/白名单函数/历史抽取目录）
    当 审视安装器脚本与生成的 checkout.sh
    那么 by-owner 全链清除：生成分片/kit 分发/白名单函数/打包清单均无残留

  @SC-M38-01
  场景: 从本地快照派生组清单格式兼容
    假如 本地快照夹具含 smoke 组公开仓与加密仓
    当 从快照派生 smoke 组清单
    那么 快照清单格式与 --list 兼容且按加密列区分

  @SC-M38-02
  场景: 本轮复核整改后的安装器代码口径
    当 审视本轮复核整改后的安装器与配置
    那么 bootstrap 抽启动闭包三文件且 digest 流式且无第三次 API
    而且 manifest 对齐默认本地清单且仅显式 R 才克隆
    而且 kit.files 单一来源覆盖快照与四个 common 模块

@SC-B23-01
场景: 交互选组单组 PTY 全流程（真实接线）
	当 PTY 驱动安装器 输入序列 [["选择镜像源编号", "\n"], ["选择组编号: ", "1\n"], ["[Y/n]: ", "y\n"]]
	那么 PTY 全程无 Traceback 且退出码为 0
	而且 PTY 选中组与菜单首行同源
	而且 PTY 落位回执与池内仓数一致

@SC-B23-02
场景: 交互多组到计划即止（PTY）
	当 PTY 驱动安装器 输入序列 [["选择镜像源编号", "\n"], ["选择组编号: ", "1,3\n"], ["[Y/n]: ", "n\n"]]
	那么 PTY 全程无 Traceback 且退出码为 0
	而且 PTY 多组选择与菜单第 1,3 行同源

@SC-B23-03
场景: 非法编号重问且回车退出（PTY）
	当 PTY 驱动安装器 输入序列 [["选择镜像源编号", "\n"], ["选择组编号: ", "999\n"], ["选择组编号: ", "\n"]]
	那么 PTY 全程无 Traceback 且退出码为 0
	而且 PTY 越界编号有可读提示且菜单重问两次

@SC-B23-04
场景: all 仅展开公开组（PTY）
	当 PTY 驱动安装器 输入序列 [["选择镜像源编号", "\n"], ["选择组编号: ", "all\n"], ["[Y/n]: ", "n\n"]]
	那么 PTY 全程无 Traceback 且退出码为 0
	而且 PTY all 展开仅含公开组

@SC-B23-05
场景: 解析源缺失报可读错误（PTY 容错）
	当 PTY 驱动安装器 删除解析源后输入 [["选择镜像源编号", "\n"], ["选择组编号: ", "1\n"]]
	那么 PTY 全程无 Traceback 且退出码为 2
	而且 PTY 解析失败提示可读且含非交互指引

@SC-B23-06
场景: 交互解析单一数据源与命令替换容错（静态）
	当 审视安装器脚本
	那么 交互解析直读 MENU_TSV 首列且回退 .groups.txt
	而且 交互命令替换带容错且失败可读退出 2
