# LOG-20261214-003 检出对象本地命中 F-99n

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261214-003 |
| 版本 | v1.0 |
| 日期 | 2026-12-14 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（lead 指令，用户批准实施） |
| 状态 | 完成 |

## 1. 背景与根因（213 真机实证）

用户质疑「checkout 没用本地镜像」。F-99k 排查 + 本轮复现确认根因链：

1. repo init `--reference=<mirror>/` 后，repo 自行为每仓写 `project-objects/<owner>/<name>.git.git/objects/info/alternates`，内容指向 `<mirror>/<owner>/<name>.git.git/objects` —— **name 已含 `.git`，repo 又追加 `.git`，路径多拼一段，是死指针**（目录不存在）。git 忽略失效 alternates → 对象全走网络。
2. 预创建 PO 目录并直写 alternates（原 F-99n 方案）会破坏 repo 的 init/clone（真机复现：repo 视已存在目录为半初始化，clone 后 pack-refs 报 `not a git repository`）→ **改为 sync 后修复**。

## 2. 修复内容（tools/consume/pool-installer.sh 的 checkout.sh 模板）

1. **alternates 修复**：sync 后按清单（default.xml + include 递归，include 相对 `.repo/manifests` 或所在目录解析）逐仓追加正确真身行 `<mirror>/<owner>/<name>/objects`；不删 repo 原死指针行（git 忽略不存在路径）；manifests/repo 自身跳过；镜像缺仓跳过（网络回退）。只新增/追加，无删除。
2. **协商 refs 预置**：向 `projects/<path>.git/refs/mirror-seed/head` 写镜像 HEAD sha（对象经 alternates 链可达）→ fetch 协商把镜像提交当本地 have。
3. **检出统计块**：完成后输出【检出统计】——逐仓 `OK <name> [本地对象]/[网络回退]`（判定=alternates 中存在指向 mirror 的行且目标目录真实存在）、仓数（只计本次真正 sync 的仓）、.repo 体积、耗时、自查命令 `cat .repo/project-objects/*/*.git.git/objects/info/alternates`。
4. **附录裸命令**改 file:// 本地镜像为主、github 真仓等价回退（B13 pinned github 回退串保留，SC-F99N-02 钉住）。
5. GUIDE v1.11：§6.1 alternates 自查命令 +「sync 网络构成=引用协商必联+对象包修复后近零」说明。

## 3. 验证

- 全量 BDD 302 OK（新增 SC-F99N-01~05：模板标记钉、附录 file://、stub 端到端检出 alternates/refs/缺镜像仓跳过、统计块输出、无删除路径）。
- 213 真机 embedded 组（4 git 仓）对照：
  - 修复前 alternates=`/tmp/f99k/mirror/weidongshan/pico-micropython.git.git/objects`（死指针）；修复后含正确行 `/tmp/f99n/mirror/weidongshan/pico-micropython.git/objects`。
  - 修复后检出统计：`仓数 4（本地对象命中 4 / 网络回退 0）`。
  - sim-upstream（本地 bare 领先 1 commit）fetch：GIT_TRACE_PACKET 的 have 行含 mirror-seed sha（协商引用生效）；同实验旧工作区亦可协商但无 seed 行。
  - 流量注记：embedded 组仓均为 KB 级小仓，新旧首检 recv 字节差无统计意义（23.7KB vs 25.5KB）；「~29MB/仓→MB 级」收益体现在大仓的 fresh 重检场景，机制（alternates 真身 + 协商 have）已实证，幅度取决于仓体积。

## 4. 风险与残留

- repo 未来版本可能修正自身 alternates 路径——本修复幂等追加，兼容。
- 首次检出仍需网络（alternates/refs 均为 sync 后写入）；桶缓存（F-99m）覆盖落位侧重复下载。
