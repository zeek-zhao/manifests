功能: B14 32a4911 实测复核整改（kit 链路 + O6 死锁 + tag 贯通 + e2e 闭包 + jwe 接线）

  作为一键还原使用者与 CI 维护者
  我需要 installer 执行仓库最新代码、O6 不被退役 tag 卡死、--date 真生效、e2e 桶闭包闭合、jwe 公钥真接线
  以便一键还原真正可用、CI 端到端不自锁不假绿

  @SC-B14-01
  场景: SC-B14-01 installer 执行代码来源仓库优先且打印 git sha
    当 审视 installer 与 consumer-kit 工作流
    那么 installer 仓库代码优先且打印代码来源与 sha 且 kit 仅兜底
    而且 consumer-kit 工作流名为 group-pool 且 paths 目录级覆盖且失败显式告警

  @SC-B14-02
  场景: SC-B14-02 退役桶遗留 tag 不再被判矩阵外漂移
    假如 发布 tag 全集含 16 桶与 smoke 遗留 tag
    当 用该全集跑 verify-images
    那么 退役桶 smoke 遗留 tag 被忽略且 rc 为 0

  @SC-B14-03
  场景: SC-B14-03 --date 贯通到 executor 且预检按指定 tag 精确校验
    当 审视编排器与 e2e 断言脚本
    那么 executor 按 tag 拼镜像引用且 precheck 精确校验指定 tag
    而且 e2e 断言校验实际引用含 ci tag

  @SC-B14-04
  场景: SC-B14-04 e2e 计划输出组所需 image 闭包且 quick 默认单桶
    当 用 esp,other,private 生成 e2e 计划
    那么 images 等于组 image 闭包且 target_images 保留原始目标
    而且 quick 默认单桶 esp

  @SC-B14-05
  场景: SC-B14-05 jwe 公钥入参真接线到 build encrypt 段
    当 审视 group-pool 与 pool-e2e 工作流
    那么 encrypt 段带 jwe-pub 且 build 传 jwe_pub_override 且 full 生成临时密钥对
