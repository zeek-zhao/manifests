功能: B10 交互重构（选组一次零 URL + 清单仓自动生成 + 追加并集）

  作为一键还原使用者
  我需要只选一次组就自动得到可被 repo init 的本地清单仓
  以便全程不输入 URL、不手选清单、追加组不重建已有分片

  @SC-B10-01
  场景: SC-B10-01 清单仓首次生成（default.xml 只 include 选中组）
    假如 B10 临时落位根与快照夹具 含组 g1,g2,g3
    当 生成本地清单仓 选中组 g1,g2,g3
    那么 清单仓含 default.xml 与 include 与 remotes 且 git 已初始化
    而且 default.xml 的 include 行数为 3 且按组名排序
    而且 四原名 remote 齐全且无 remote="pool"

  @SC-B10-02
  场景: SC-B10-02 追加组并集幂等（前分片 mtime 不变）
    假如 B10 临时落位根与快照夹具 含组 g1,g2,g3
    当 生成本地清单仓 选中组 g1,g2
    而且 记录已有分片 g2 的 mtime
    当 追加生成清单仓 选中组 g1,g3
    那么 include 变为 g1,g2,g3 且 g2 分片 mtime 未变
    而且 git init 不重复执行且 remotes 不重写

  @SC-B10-03
  场景: SC-B10-03 交互状态机无 URL 无 owner 无 manifest 三问
    假如 审视 B10 安装器脚本
    那么 五步标题齐全且选组为唯一人工步骤
    而且 不含 GitHub URL 输入与 manifest 三问与 owner 特项

  @SC-B10-04
  场景: SC-B10-04 构建侧 remotes-local 模板四原名
    假如 审视 B10 构建侧本地清单渲染
    那么 remotes-local 模板含四原名且无 remote="pool"

  @SC-B10-05
  场景: SC-B10-05 并发落位每仓独立临时子目录（P0-1）
    假如 审视 B10 并发隔离实现
    那么 每仓临时子目录按 origin sha1 唯一且并发写同名文件不撞名
    而且 http_blob 的 rename 对 FileNotFoundError 兜底重试

  @SC-B10-06
  场景: SC-B10-06 动态分片 project 按 platform 映射 remote（P0-2）
    假如 B10 快照夹具含私有与各平台仓
    当 从快照动态生成 group 分片
    那么 分片 remote 无 image 名且 project 带 path 与 revision 与 dest-branch
    而且 编排层统一清单只用 manifest 目录不再自拼 local-manifest

  @SC-B10-07
  场景: SC-B10-07 预检组到仓到镜像集合缺 tag 阻断（P0-3）
    假如 B10 快照夹具含私有与各平台仓
    当 预检依赖镜像缺失 meta tag
    那么 预检返回不通过且列出受影响仓与阻断文案

  @SC-B10-08
  场景: SC-B10-08 CI 后置回拉校验缺 tag 即失败（P0-4）
    假如 审视 B10 CI 后置回检配置
    那么 workflow 含 verify-postpush 发布后校验步骤
    而且 verify-postpush 缺 base 或 meta tag 返回失败
