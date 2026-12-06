功能: B16 测试环境镜像与一键还原（TSK-20261206-035：CI 根因修复 + testenv + 多组去重 + 16 桶发布）

  作为一键还原使用者与 CI 维护者
  我需要四条主干工作流全绿、testenv 容器复刻本机验证路径、多组还原零重复、16 桶完整发布
  以便测试环境拿到最新 kit 后一键还原即用

  @SC-B16-01
  场景: SC-B16-01 kit 解层保留权限位（T-035-02：ctd-decoder test -x 失败根因）
    假如 一个含 kit/hello（mode 0755）与 kit/notes（mode 0644）的层 tar
    当 解层到临时目录
    那么 hello 具有执行位 notes 没有 且 清单恰为 hello notes

  @SC-B16-02
  场景: SC-B16-02 group-pool 磁盘门禁取值可靠（T-035-03：管道吞 rc 根因）
    当 检查 group-pool workflow 文本
    那么 磁盘门禁不再依赖管道兜底 且 直接读 workspace 可用空间

  @SC-B16-03
  场景: SC-B16-03 e2e-smoke 整组还原（T-035-04：--repo 退役参数移除）
    当 检查 e2e-smoke workflow 文本
    那么 还原步骤不再传 --repo 且 对账断言保留 product-sample 布局

  @SC-B16-04
  场景: SC-B16-04 testenv 工具镜像三件套（MS-2：零依赖容器 + kit 用时拉）
    当 检查 testenv 工作流与镜像定义文本
    那么 Dockerfile 含消费链系统依赖 且 workflow 推双 tag 并回拉验证 且 GUIDE 含 testenv 章节

  @SC-B16-05
  场景: SC-B16-05 多组还原去重（MS-3：分片 image 维度 + 跨分片重复守门）
    假如 快照含跨组仓 groups robot zeek 且 image 为 zeek
    当 动态渲染 robot 与 zeek 两个组分片
    那么 跨组仓仅出现在 zeek 分片 且 跨分片重复检测为空
    并且 人为重复分片时检测函数报出重叠仓

  @SC-B16-06
  场景: SC-B16-06 zeek 桶 owner 派生与桶重组（MS-3：owner=zeek-zhao 公开仓独立桶）
    假如 Excel 已合并 obsidian 双行
    当 用派生规则重算快照 image 列
    那么 zeek 桶为公开 zeek 仓全集 且 ai app blog devops 四桶退役入 config

  @SC-B16-07
  场景: SC-B16-07 门禁排除标签跳过发布态场景（F-61：发布前断言发布态恒红）
    假如 feature 文件 "pool_build.feature" 的 SC-M37-03 行含标签 "@publish-state"
    当 以排除标签 "publish-state" 构建 BDD 套件（仅 pool_build.feature）
    那么 SC-M37-03 被跳过且其余场景无失败

  @SC-B16-08
  场景: SC-B16-08 非桶镜像豁免 O6 漂移判定（F-63：testenv/kit 合法存在不参与桶校验）
    假如 ghcr tag 全集含桶主 tag testenv 与 testenv-20261206 与 kit 与退役 smoke
    当 运行 O6 发布漂移分类
    那么 漂移为空 且 真矩阵外 bogus-bucket 仍被拦截

  @SC-B16-09
  场景: SC-B16-09 默认分支探测与 head 硬校验（F-65：无 main 仓不再产 'HEAD' 字面量）
    假如 本地 bare 仓只有 master 分支 且 Excel 分支为空
    当 运行默认分支探测
    那么 目标分支为 master
    并且 对空仓运行 head 校验报异常

  @SC-B16-10
  场景: SC-B16-10 push 后 tag 无条件补绑（F-73：ctr-enc push 短路+ghcr 假绿，确定性自愈）
    假如 registry 对目标 tag 的预判不可信 且 containerd 可取 manifest
    当 运行 tag 绑定回拉补绑
    那么 无条件按 raw mediaType 发起 PUT 补绑 且 PUT 后 GET 复核一致

  @SC-B16-11
  场景: SC-B16-11 历史清理豁免裸主 tag version（F-67：固定名产物不判 stray）
    假如 packages versions 中存在仅挂裸主 tag 的版本
    当 运行历史清理分类
    那么 裸主 tag 版本进入保护列表 不进删除计划

  @SC-B16-12
  场景: SC-B16-12 O6 认识 ci 验证 tag（F-68：补绑后的 ci tag 不判矩阵外漂移）
    假如 ghcr tag 全集含 桶主 tag zeek 与 验证 tag zeek-cifb4a74d-47614218594 与 日期 tag zeek-20261206
    当 运行 O6 发布漂移分类
    那么 ci 验证 tag 不入漂移 且 真矩阵外 bogus-bucket 仍被拦截
