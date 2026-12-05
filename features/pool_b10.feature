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
