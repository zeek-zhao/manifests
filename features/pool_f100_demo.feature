# pool_f100_demo.feature — F-100 T9 demo alternates 相对路径化（静态检视钉住）
功能: demo 检出 work/.repo alternates 相对化


@SC-F100-T9-01
场景: demo 入口检出后将 alternates 绝对路径改写为相对路径
  当 检视 demo 入口与 docker 测试编排脚本
  那么 demo 检出后应将 alternates 绝对路径改写为相对路径

@SC-F100-T9-02
场景: run-tests 与 GUIDE 钉住相对化断言与宿主拷回说明
  当 检视 demo 入口与 docker 测试编排脚本
  那么 run-tests 应断言 alternates 相对化且无容器绝对前缀
  并且 GUIDE 应说明相对路径拷回宿主可直接使用

@SC-F100-T10-01
场景: 落位仓完整性三连固化与 private-test 一键文档化
  当 检视 demo 入口与 docker 测试编排脚本
  那么 run-tests 与 demo 步骤6 应固化落位仓完整性三连
  并且 GUIDE 应给出 private-test 加密组一键命令
