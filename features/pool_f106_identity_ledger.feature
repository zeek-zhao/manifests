功能: F-106 P1/P2 容器身份直通与检出守护（docker 链）
  用户真机反馈：产物属主 root（UID_GID/chown 机制脆弱）、路径容器内 /pd 与宿主不一致难以排障、
  换组检出互相覆盖无提示。定案：--user uid:gid 直通不 root、挂载路径字面一致、
  pool-landing.json 落位清单（LEDGER）、检出前置守护（CHECKOUT_FRESH=1 例外）。

  @SC-F106-01
  场景: 进程身份直通与路径字面一致（静态检视）
    当 检视 docker 链脚本 run-tests demo-entry Dockerfile pool-unpack gen-checkout pool-pack
    那么 run-tests 与 demo 容器调用均含宿主 uid gid 直通写法且 HOME 指到 tmp 且不再出现 UID_GID 机制
    而且 挂载路径字面一致且 CHECKOUT_WS 全退役
    而且 docker.sock 权限通过 --group-add 追加而非 root
    而且 demo 密钥在镜像内非 600 权限位（--user 可读）且注释说明理由

  @SC-F106-02
  场景: pool-unpack 落位清单 LEDGER 幂等合并
    假如 沙箱落位根已有组 A 的 pool-landing.json 条目（tag=tA）
    当 以组 B 解包落位到同一根（伪造解包产物 repos/仓C 与 manifests）
    那么 LEDGER 同时含组 A 与组 B（同组更新不删他组）
    而且 组 B 条目含 tag digest last_at repos 字段且 repos 列出仓C
    当 以组 B 再次解包（digest 更新）
    那么 组 B 条目被更新为新 digest 且组 A 原样

  @SC-F106-03
  场景: 检出前置守护——他组冲突拒绝与 fresh 例外
    假如 工作区已有 .pool-group 标记为组 A
    当 以组 B 执行检出守护逻辑（无 CHECKOUT_FRESH）
    那么 输出 CONFLICT 与组 A 组名并以非零退出码终止
    当 以组 B 且 CHECKOUT_FRESH=1 重跑
    那么 输出 FRESH_OVERRIDE 且检出继续（标记更新为组 B）
    当 以组 A 重跑（幂等）
    那么 不触发守护直接检出

  @SC-F106-04
  场景: 落位组展示——checkout 输出已落位组（读 LEDGER）
    假如 落位根 pool-landing.json 含两个组条目
    当 生成 checkout.sh 并在含该落位根引用的工作区执行守护段
    那么 输出【已落位组】段并列出两组的 tag 与仓数
