Feature: F-99m 桶缓存/更新交互/下载透明化
  背景：真机反馈三类痛点——同源重跑仍整桶重下载（无桶缓存）、kit/桶更新无确认
  直接覆盖、下载过程黑盒无 URL/体积/进度。本组场景钉住：.bucket-cache 以仓 tar
  sha256 为键的存取与损坏回退、fresh 语义、pool_mirror 命中统计与缓存体积/手动
  清理说明、kit 更新 [Y/n] 询问（默认 Y 保留原文案）、--yes 非交互透传链、
  manifests.git fetch DL 行与失败 hint（不带 GIT_URL_PREFIX 字样，F-99e 下线钉住）、
  http_blob DL_START/DL_DONE、缓存永不自动删除（无破坏性路径）。

  @SC-F99M-01
  Scenario: SC-F99M-01 首次落位写缓存，二次命中零下载
    Given 构造单层组镜像夹含仓 alpha
    When 首次 fetch_repo_tar 带缓存目录
    Then 仓 tar 校验通过且缓存落盘 CACHE_STORE
    When 二次 fetch_repo_tar 且大层 blob 禁止下载
    Then 缓存命中 CACHE_HIT 且返回缓存 tar 零大层网络

  @SC-F99M-02
  Scenario: SC-F99M-02 缓存条目损坏自动回退重新下载
    Given 构造单层组镜像夹含仓 alpha
    When 首次 fetch_repo_tar 带缓存目录
    Then 仓 tar 校验通过且缓存落盘 CACHE_STORE
    When 篡改缓存文件后 fetch_repo_tar
    Then 告警损坏并重新下载成功

  @SC-F99M-03
  Scenario: SC-F99M-03 fresh 跳过缓存读但仍写缓存
    Given 构造单层组镜像夹含仓 alpha
    When 首次 fetch_repo_tar 带缓存目录
    Then 仓 tar 校验通过且缓存落盘 CACHE_STORE
    When fresh=True fetch_repo_tar 且已有缓存
    Then 仍走网络下载且缓存更新为最新

  @SC-F99M-04
  Scenario: SC-F99M-04 pool_mirror 输出缓存命中统计与手动清理说明
    Given fake 池清单与 fetch 落位单仓
    When 运行 pool_mirror main 两次且第二次存在缓存目录
    Then 输出桶缓存命中行与桶缓存体积清理说明

  @SC-F99M-05
  Scenario: SC-F99M-05 缓存无自动删除路径
    When 检查工具源码缓存删除路径
    Then 无任何 rmtree/unlink/rm -rf 指向 .bucket-cache

  @SC-F99M-06
  Scenario: SC-F99M-06 plan 显示桶缓存统计（无缓存不加行）
    Given 落位根含与不含 .bucket-cache 两种 plan 数据
    When 渲染 plan 文本
    Then 有缓存时输出桶缓存统计行且无缓存时不输出

  @SC-F99M-07
  Scenario: SC-F99M-07 kit 更新询问 [Y/n] 默认 Y 且保留原文案
    When 检查安装器 kit 更新询问块
    Then 默认 Y 路径保留缓存版本过旧文案且 n 沿用并提示 --force

  @SC-F99M-08
  Scenario: SC-F99M-08 --yes 从安装器透传到 pool_mirror
    When 检查 --yes 透传链
    Then 安装器拼接 --yes 且 orchestrator factory 透传 pool_mirror

  @SC-F99M-09
  Scenario: SC-F99M-09 manifests.git fetch 显式 DL 行且失败附 hint
    When 检查安装器 manifests.git fetch 块
    Then DL_START/DL_DONE 可见且失败提示镜像前缀与沿用本地数据

  @SC-F99M-10
  Scenario: SC-F99M-10 http_blob 输出 DL_START/DL_DONE
    Given 本地 HTTP 服务提供 3MiB blob
    When http_blob 下载该 blob
    Then stderr 含 DL_START 与 DL_DONE 行
