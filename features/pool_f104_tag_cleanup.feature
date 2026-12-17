功能: F-104 ghcr 版本 tag 清理策略（浮标 + 每类型最新 1 个时间戳）

  @SC-F104-01
  场景: 浮标 version 永不删除
    假如 pool-tag-cleanup 脚本已就位且 ghcr version 集合 [{"id": 1, "tags": ["public-test", "public-test-202612151734"]}, {"id": 2, "tags": ["public-test-202612151727"]}] 类型 "public-test" 保留 1
    那么 可删清单为 "[]"

  @SC-F104-02
  场景: 仅保留最新 1 个时间戳 version 其余进入删除清单
    假如 pool-tag-cleanup 脚本已就位且 ghcr version 集合 [{"id": 1, "tags": ["public-test-202612151734"]}, {"id": 2, "tags": ["public-test-202612151727"]}, {"id": 3, "tags": ["public-test-202612151726"]}] 类型 "public-test" 保留 1
    那么 可删清单为 "[[202612151727, 2], [202612151726, 3]]"

  @SC-F104-03
  场景: 非本类型 tag 的 version 不参与分类
    假如 pool-tag-cleanup 脚本已就位且 ghcr version 集合 [{"id": 1, "tags": ["kit"]}, {"id": 2, "tags": ["test-202612160403"]}] 类型 "test" 保留 1
    那么 可删清单为 "[]"
