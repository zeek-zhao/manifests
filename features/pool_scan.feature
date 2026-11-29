功能: 门禁扫描工具（pool_scan）

@SC-M16-07
场景: SC-M16-07 明文层敏感文件拦截
假如 ctx 夹具 组 "app" 仓 "a" 加密 "false" 快照私有 "public" tar 含敏感文件 ".env"
当 执行门禁扫描
那么 扫描退出码为 2
而且 输出含 "POOL_SCAN_FAIL"

@SC-M16-08
场景: SC-M16-08 加密层命中仅告警不拦截
假如 ctx 夹具 组 "app" 仓 "a" 加密 "true" 快照私有 "private" tar 含敏感文件 ".env"
当 执行门禁扫描
那么 扫描退出码为 0
而且 输出含 "POOL_SCAN_OK"
而且 输出含 "POOL_SCAN_WARN"

@SC-M16-09
场景: SC-M16-09 private 一致性与 ctx 原子审计
假如 ctx 夹具 组 "app" 仓 "a" 加密 "false" 快照私有 "private" tar 含敏感文件 "readme.md"
而且 ctx 残留目录 "clone-left.git"
当 执行门禁扫描
那么 扫描退出码为 2
而且 输出含 "private 仓但 encrypted"

@SC-M16-10
场景: SC-M16-10 干净 ctx 审计通过
假如 ctx 夹具 组 "app" 仓 "clean" 加密 "false" 快照私有 "public" tar 含敏感文件 "readme.md"
当 执行门禁扫描
那么 扫描退出码为 0
而且 输出含 "POOL_SCAN_OK"
