Feature: F-92 最小 Demo：加密→解密闭环（测试环境临时公私钥）

  Background: TSK-20261211 用户裁定——私钥交互强制化与 --key 文件语义需要
    一个最小的「公钥加密 → 私钥解密」闭环用例自证契约。CI 离线运行，
    不依赖 imgcrypt/containerd（生产 JWE 信封形态由 bundle-build 实跑验证）。

  @SC-F92-1
  Scenario: Demo 载荷 加密→解密 闭环（jwe.pub 加密 / jwe.key 解密）
    Given 测试环境临时密钥对与 Demo 载荷
    When 用 jwe.pub 加密 Demo 载荷
    Then 用 jwe.key 解密结果与原载荷一致
    And 错误私钥解密失败
    And 安装器 --key 文件语义与 KEY_PATH 回退接线成立
