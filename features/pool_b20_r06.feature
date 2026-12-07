Feature: B20/R06 私有桶端到端（临时密钥 + L2 假 registry 加密样本）

  Background: 用户拍板（TSK-038 §5 风险 1 / Q1）
    真 private 桶 41 仓体积不可控，且生产 jwe.key 不入 CI（红线 4）。
    因此 CI 端到端走「临时生成密钥对 + L2 假 registry 小样本加密仓」：
    构建侧加密契约 → 假 registry 加密标记 → 还原侧解密落位 → 验收闸门对账。
    真 private 桶只做一次人工验证（jenkins 本机 .secrets/jwe.key）。

  @SC-R06-3
  Scenario: SC-R06-3 私有桶加密端到端契约（临时密钥 + L2 假 registry）
    Given 临时密钥对与含私有仓的 L2 假 registry
    When 运行私有桶还原验收闸门 跳过 G2 与 G3
    Then 构建侧加密契约成立
    And 假 registry 清单层含 encrypted 标记
    And 闸门 G0 G1 全通过
