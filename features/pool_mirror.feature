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
假如 落位条目列表 [{"name": "a", "head": "abc123def456"}] fetch 前缀 "/tmp/mx/mirror"
当 生成 repo XML 到临时文件
那么 XML 含 '<remote name="pool" fetch="/tmp/mx/mirror/"/>'
而且 XML 含 '<project path="a" remote="pool" groups="app" name="a.git" revision="abc123def456" />'

@SC-M16-06
场景: SC-M16-06 池格式防呆（非 git-mirror 拒绝落位）
假如 池清单缺失 format 字段（模拟旧版 HEAD 快照）
当 运行落位命令 参数 "--image ghcr.io/x/y:1 --meta ghcr.io/x/y:1-meta --repos a --mirror-root {tmp}"
那么 抛出且信息含 "git-mirror"

@SC-M34-01
场景: SC-M34-01 在线子集落位（--repos 过滤与未知仓名防呆）
假如 本地裸仓库夹具 已提交文件 "s.txt" 内容 "m34"
而且 池清单 format "git-mirror" 含仓 [{"name": "a", "head": "{head}"}, {"name": "b", "head": "{head}"}] 且 fetch 返回裸仓 tar
当 运行落位命令 参数 "--image ghcr.io/x/y:1 --meta ghcr.io/x/y:1-meta --repos a --mirror-root {tmp}/m1 --flat"
那么 抛出无异常
而且 落位后 fetch 计数为 1
而且 落位目录 "{tmp}/m1/a.git" 存在
而且 落位目录 "{tmp}/m1/b.git" 不存在
当 运行落位命令 参数 "--image ghcr.io/x/y:1 --meta ghcr.io/x/y:1-meta --repos zz --mirror-root {tmp}/m1 --flat"
那么 抛出且信息含 "未知仓库名"

@SC-M34-02
场景: SC-M34-02 二次运行复用（同 HEAD 不再下载）
假如 本地裸仓库夹具 已提交文件 "s.txt" 内容 "m34"
而且 池清单 format "git-mirror" 含仓 [{"name": "a", "head": "{head}"}] 且 fetch 返回裸仓 tar
当 运行落位命令 参数 "--image ghcr.io/x/y:1 --meta ghcr.io/x/y:1-meta --repos a --mirror-root {tmp}/m2 --flat"
那么 抛出无异常
而且 落位后 fetch 计数为 1
当 运行落位命令 参数 "--image ghcr.io/x/y:1 --meta ghcr.io/x/y:1-meta --repos a --mirror-root {tmp}/m2 --flat"
那么 抛出无异常
而且 落位后 fetch 计数为 1
而且 落位输出含 "SKIP_MIRROR"

@SC-M34-03
场景: SC-M34-03 --fresh 强制重建
假如 本地裸仓库夹具 已提交文件 "s.txt" 内容 "m34"
而且 池清单 format "git-mirror" 含仓 [{"name": "a", "head": "{head}"}] 且 fetch 返回裸仓 tar
当 运行落位命令 参数 "--image ghcr.io/x/y:1 --meta ghcr.io/x/y:1-meta --repos a --mirror-root {tmp}/m3 --flat"
那么 抛出无异常
而且 落位后 fetch 计数为 1
当 运行落位命令 参数 "--image ghcr.io/x/y:1 --meta ghcr.io/x/y:1-meta --repos a --mirror-root {tmp}/m3 --flat --fresh"
那么 抛出无异常
而且 落位后 fetch 计数为 2

@SC-M34-04
场景: SC-M34-04 离线复用还原产物（--from-restore 移动语义，零 fetch）
假如 本地裸仓库夹具 已提交文件 "s.txt" 内容 "m34"
而且 还原产物目录 pools-manifest 含仓 [{"name": "a", "head": "{head}", "origin": "zeek-zhao/a.git"}] projects 齐
当 运行落位命令 参数 "--from-restore {tmp}/restore --mirror-root {tmp}/m4 --flat"
那么 抛出无异常
而且 落位后 fetch 计数为 0
而且 落位目录 "{tmp}/m4/zeek-zhao/a.git" 存在
而且 落位目录 "{tmp}/restore/projects/zeek-zhao/a.git" 不存在
而且 落位输出含 "零下载"

@SC-M34-05
场景: SC-M34-05 离线复用缺仓提示（MIRROR_SKIP，不回源）
假如 本地裸仓库夹具 已提交文件 "s.txt" 内容 "m34"
而且 还原产物目录 pools-manifest 含仓 [{"name": "a", "head": "{head}", "origin": "zeek-zhao/a.git"}] projects 缺
当 运行落位命令 参数 "--from-restore {tmp}/restore --mirror-root {tmp}/m5 --flat"
那么 抛出且信息含 "没有仓库被落位"
而且 落位输出含 "MIRROR_SKIP"
而且 落位后 fetch 计数为 0

  # 审计 P0-2/D3：XML 生成共享单一实现 + 语义 path + linkfiles 离线保留
  @SC-M35-01
场景: SC-M35-01 共享渲染层单源（构建/还原两侧同一实现）
    假如 共享渲染模块 pool_manifest.py 存在
    并且 构建脚本 generate_manifests.py 引用 pool_manifest
    并且 落位脚本 pool_mirror.py 引用 pool_manifest
    当 以契约字典渲染同一 project
    那么 两侧 render 输出一致

  @SC-M35-02
场景: SC-M35-02 构建清单回填语义字段（path/branch/groups/linkfiles）
    假如 构建快照含语义字段仓 "zeek-zhao/docker-sample.git"
    当 调用 load_group 选组 "smoke"
    那么 条目携带 path "sample/docker-sample" branch "main" 组 "smoke" linkfiles 4 条
    当 调用 build_pools_manifest
    那么 清单 repos[0] 携带 sem_path "sample/docker-sample" branch "main" 组 "smoke" linkfiles 4 条

  @SC-M35-03
场景: SC-M35-03 mirror XML 语义 path 且 linkfiles 离线完整保留（BAT=docker-sample）
    假如 本地裸仓库夹具 已提交文件 "s.txt" 内容 "m35"
    而且 还原产物目录 pools-manifest 含仓 [{"name": "docker-sample", "head": "{head}", "origin": "zeek-zhao/docker-sample.git", "sem_path": "sample/docker-sample", "branch": "main", "groups": ["smoke"], "linkfiles": [{"src": ".", "dest": "sample/cpp-sample/docker"}, {"src": ".", "dest": "sample/python-sample/docker"}, {"src": ".", "dest": "sample/java-sample/docker"}, {"src": ".", "dest": "sample/go-sample/docker"}]}] projects 齐 语义字段
    当 运行落位命令 参数 "--from-restore {tmp}/restore --mirror-root {tmp}/mm3 --flat --fetch-base file://{tmp}/mm3/"
    那么 落位输出含 "MIRROR_OK"
    并且 落位目录 "{tmp}/mm3/zeek-zhao/docker-sample.git" 存在
    并且 pool-manifest.xml 含 path="sample/docker-sample"
    并且 pool-manifest.xml 含 name="zeek-zhao/docker-sample.git"
    并且 pool-manifest.xml 含 linkfile 4 条
    并且 pool-manifest.xml 含 dest-branch="main"
    并且 pool-manifest.xml 含 revision="refs/heads/main"

  @SC-M35-04
场景: SC-M35-04 旧池无语义字段回退纯名兼容
    假如 本地裸仓库夹具 已提交文件 "s.txt" 内容 "m35"
    而且 还原产物目录 pools-manifest 含仓 [{"name": "a", "head": "{head}", "origin": "a.git"}] projects 齐 无语义字段 组 "g-old"
    当 运行落位命令 参数 "--from-restore {tmp}/restore --mirror-root {tmp}/mm4 --flat --fetch-base file://{tmp}/mm4/"
    那么 落位输出含 "MIRROR_OK"
    并且 pool-manifest.xml 含 path="a"
    并且 pool-manifest.xml 不含 "dest-branch"
    并且 pool-manifest.xml 含 groups="g-old"


  @SC-M35-05
场景: SC-M35-05 清单 schema 校验拒绝（P1-3）
    假如 本地裸仓库夹具 已提交文件 "s.txt" 内容 "m35"
    而且 还原产物目录 pools-manifest 含仓 [{"name": "a", "head": "zzz", "path": "pools/g/a.tar"}, {"name": "a", "head": "{head}", "path": "pools/g/a2.tar"}] projects 齐 无语义字段 组 "g-old"
    当 运行落位命令 参数 "--from-restore {tmp}/restore --mirror-root {tmp}/mm5 --flat"
    那么 抛出且信息含 "pools-manifest 校验失败"
    并且 抛出且信息含 "40 位十六进制"
    并且 抛出且信息含 "重名"


  @SC-M35-06
场景: SC-M35-06 locked.xml 发版锁定清单（P1-6）
    假如 本地裸仓库夹具 已提交文件 "s.txt" 内容 "m35"
    而且 池清单含仓 [{"name": "a", "head": "{head}", "origin": "o/a.git", "sem_path": "x/a", "branch": "main", "groups": ["g1"], "path": "pools/g1/a.tar"}, {"name": "b", "head": "", "path": "pools/g1/b.tar"}]
    当 生成 locked.xml
    那么 locked.xml 含 '<project path="x/a" remote="pool" groups="g1" name="o/a.git" dest-branch="main" revision="{head}" />'
    并且 locked.xml 含 '跳过 1 仓'
    并且 locked.xml 不含 'name="b.git"'

  @SC-M35-07
场景: SC-M35-07 default.xml 仅含 include 且覆盖全部 group 分片（D12）
    假如 默认清单渲染器已加载
    那么 default.xml 仅含 include 且覆盖全部 group 分片


  @SC-M35-08
场景: SC-M35-08 LFS 白名单解析与对账（P1-7）
    假如 LFS 白名单文本 "# 注释|smoke:zeek-zhao/a.git||bad-line"
    那么 白名单解析为 1 条 登记 组 "smoke"
    当 LFS 对账 已还原映射 "{}"
    那么 LFS 对账结果 ok 为假 且 缺失 0

  @SC-M35-09
场景: SC-M35-09 stage 函数共享符号自洽（F-57 防回归）
    当 导入 pool_build 全模块
    那么 共享符号 _ghcr_token _http_json GHCR_BASE 均为模块属性

  @SC-M35-10
场景: SC-M35-10 CI 矩阵脚本解析（B2：image 维度）
    当 以环境变量 GROUPS="app, network" TAG_IN="20261204" 运行 ci_matrix plan
    那么 matrix 为 {"image": ["app", "network"]} 且 tag 为 "20261204"
    当 清空环境变量运行 ci_matrix plan
    那么 matrix 含快照派生全部镜像 且 tag 为当日 UTC

  @SC-M35-11
场景: SC-M35-11 组内重名仓 name 带 owner 消歧（F-58，两仓均保留不丢）
    假如 语义快照行 {"name": "huchunxu/ros_21_tutorials.git", "groups": ["robot"], "size": 10}
    并且 语义快照行 {"name": "zeek-zhao/ros_21_tutorials.git", "groups": ["robot"], "size": 20}
    当 以语义快照行加载组 "robot"
    那么 池内 name 全唯一且共 2 条含 "huchunxu__ros_21_tutorials" 与 "zeek-zhao__ros_21_tutorials"

  @SC-M35-12
场景: SC-M35-12 pool_cleanup CLI 下沉（TSK-034 N4：workflow 内联 python 清零）
    当 运行 pool_cleanup --help
    那么 输出包含子命令 history 与 after-build
    当 运行 pool_cleanup history --help
    那么 输出包含 --execute 与 缺省 dry-run
