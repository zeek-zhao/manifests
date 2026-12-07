功能: B13 一键还原最后修通与发布解锁（清单仓 commit + 顺序修正 + O6 bootstrap + repo 前置墙 + CI 端到端）

  作为一键还原使用者与 CI 维护者
  我需要清单仓有 commit 使 repo 可用、落位成功才写清单、O6 不自锁、repo 前置墙有提示
  以便 16 桶能发布、CI 页面即可看懂全链路能否使用

  @SC-B13-03
  场景: SC-B13-03 清单仓生成后至少 1 commit 且 ls-remote rc=0
    假如 B13 清单仓临时夹具 含组 esp,other
    当 B13 生成清单仓
    那么 B13 清单仓至少 1 commit 且 ls-remote rc=0

  @SC-B13-04
  场景: SC-B13-04 无变化重复运行清单仓不产生新 commit（幂等）
    假如 B13 清单仓临时夹具 含组 esp
    当 B13 生成清单仓
    当 B13 重复生成清单仓（同组同快照）
    那么 B13 重复运行不产生新 commit（幂等）

  @SC-B13-05
  场景: SC-B13-05 追加新组清单仓 commit 数 +1
    假如 B13 清单仓临时夹具 含组 esp
    当 B13 生成清单仓
    当 B13 追加组 other 再生成清单仓
    那么 B13 追加新组 commit 数 +1 且旧分片不变

  @SC-B13-06
  场景: SC-B13-06 清单仓写入带固定身份（无全局 user.name 仍可提交）
    那么 B13 清单仓写入带固定身份（无全局 user.name 仍可提交）

  @SC-B13-07
  场景: SC-B13-07 orchestrator 成功后才写清单且有失败回滚快照
    当 B13 审视安装器落位与清单写入顺序
    那么 B13 orchestrator 成功后才写清单且有失败回滚快照

  @SC-B13-08
  场景: SC-B13-08 smoke 缺口文案含首次发布 PENDING 说明
    当 B13 审视安装器落位与清单写入顺序
    那么 B13 smoke 缺口文案含首次发布 PENDING 说明

  @SC-B13-09
  场景: SC-B13-09 repo 自检给出可复制两行命令且 -b 回读分支
    当 B13 审视安装器落位与清单写入顺序
    那么 B13 repo 自检给出可复制两行命令且 -b 回读分支

  @SC-B13-10
  场景: SC-B13-10 磁盘水位门禁与 ENOSPC 专门识别（B20/R07：DiskError → rc=9）
    那么 B13 磁盘水位门禁与 ENOSPC 专门识别

  @SC-B13-11
  场景: SC-B13-11 CI 三件套含 bootstrap 语义与 ci tag 清理
    那么 B13 CI 三件套含 bootstrap 语义与 ci tag 清理

  @SC-B13-12
  场景: SC-B13-12 清单仓 .gitignore 防 Windows 脏文件导致 commit 漂移
    假如 B13 清单仓临时夹具 含组 esp
    当 B13 生成清单仓
    那么 B13 清单仓写入带固定身份（无全局 user.name 仍可提交）

  @SC-B13-13
  场景: SC-B13-13 所有 ghcr blob 下载请求带 Accept 头（修通慢路径超时）
    那么 B13 所有 ghcr blob 下载请求带 Accept 头（修通 CDN 慢路径超时）
