# LOG-20261212-002 manifest 原样直发 + 本地清单全退役（F-96）

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261212-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 关联任务 | 用户裁定（m06503 方案 + pool-manifest.xml 一并删除） |
| 状态 | 已完成 |

## 1. 裁定与范围
- manifest 侧零操作：repo init 直指真仓 `https://github.com/zeek-zhao/manifests.git -b main -m manifests/default.xml`，installer 不生成/不修改任何清单。
- 退役删除：default-local.xml 全链路（generate/mirror/repo/kit 文案）+ pool-manifest.xml 落位产出（用户裁定一并删除）。落位记录仅保留 mirror-manifest.txt。
- 保持不变：-g 组累积（pool-groups.txt 只增不减）、checkout.sh 的 `--reference=<mirror>`（对象本地优先、缺仓回退 https）。

## 2. 改动清单
- tools/generate/generate_manifests.py：default-local.xml 生成项删除（default.xml 保留）。
- tools/consume/pool_mirror.py：render_local_manifest/LOCAL_REMOTE_NAMES/_write_xml/F-90 分片并集/CLI --xml-out/pm_xml 写出/mdir 副本同步全部删除。
- tools/consume/pool_manifest_repo.py：revision 回写 extra 元组删除；ensure_manifest_repo 保留（installer 已不调用）。
- tools/consume/pool-installer.sh：清单仓生成块（_MREPO/_MSNAP/_MANIFEST_DIR/fail 8）删除；checkout.sh heredoc 直指真仓（-b/\$BRANCH、-g/\$GROUP_ARG、-m manifests/default.xml、--reference 运行时变量）；补「重新运行本安装器」更新指引。
- tools/common/pool_kit.py / pool_manifest.py：使用说明与注释同步。
- docs/00-guide/GUIDE-repo-download-sync.md §4 重写。
- features + tests：SC-M16-05/SC-M22-02 删除；SC-M35-03/04、E15、B13-07/09、B14-01、B3-02、F95-02 断言改 F-96 语义；新增 mirror-manifest 步骤。

## 3. 验证
- BDD 全套 258 用例 OK（本机）；bash -n / ast PY_OK。
- 排查确认「sync 可执行但没解出包」根因：旧 checkout.sh 指向 installer 本地清单副本（file://$MIRROR_ROOT/manifest），生成链断裂时 repo init/sync 空跑返回 0；改指真仓后该故障模式消除。
