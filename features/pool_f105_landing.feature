功能: F-105 落位增量不覆盖（多选组 A→B→C 只增不减）
  用户真机缺陷：先选 public 再选 private 时，先选组的落位产物被覆盖/丢失。
  定案：单一 mirror 顶层；已存在仓永不覆盖（HEAD 相同复用、不同保留并 SKIP_KEEP 提示 --fresh）。

  @SC-F105-01
  场景: 三连选落位不覆盖（public→private→重跑幂等）
    假如 沙箱含 public 组还原产物（仓 A head=h1）与 private 组还原产物（仓 A 新提交 head=h2、仓 B）
    当 第一轮落位 public 组到同一 mirror 根
    当 第二轮落位 private 组到同一 mirror 根
    那么 仓 A 保持第一轮 HEAD 与文件指纹不变（输出含 SKIP_KEEP 不覆盖提示）
    而且 仓 B 落位成功且 HEAD 正确
    当 第三轮重跑 private 组（幂等）
    那么 仓 A 与 仓 B 内容与指纹均无变化（复用路径）

  @SC-F105-02
  场景: 显式 --fresh 才允许覆盖更新
    假如 沙箱含 public 组还原产物（仓 A head=h1）与 private 组还原产物（仓 A 新提交 head=h2、仓 B）
    当 第一轮落位 public 组到同一 mirror 根
    当 第二轮以 --fresh 落位 private 组
    那么 仓 A 更新到 h2（显式覆盖路径生效）
