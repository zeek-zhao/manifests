# 操作日志：manifests 镜像池 ghcr 公开分发

| 项 | 内容 |
|---|---|
| 编号 | LOG-20261128-017-image-pool-ghcr-log-v1.0 |
| 日期 | 2026-11-28 |
| 编制 | zeek.zhao（AI 协作） |
| 关联 | TSK-20261128-017 / DSN-20261128-017 / PLN-20261128-017 |
| 状态 | 记录中 |

## 1. 已执行操作

| 时间 | 操作 | 结果 |
|---|---|---|
| 20:44 | 实测 >500MB 清单与 Demo 候选组 | 大仓 2 个（apollo 3.3GB / qtkaifajingyan 622MB，均 public）；app 组 4 仓=2 private+2 public，选为 Demo 样本 |
| 20:45 | imgcrypt 工具链实测 | 宿主 ctr 1.6.31 无 encrypt/decrypt、无 go、无 nerdctl、无 sudo → R1 证实 |
| 20:45 | 启动 imgcrypt ctr 容器内编译（golang:1.22 + containerd v1.7.24 + imgcrypt main） | 后台执行中 |
| 20:46 | A1 落盘 TSK/DSN/PLN-20261128-017 | docs 三文档就绪 |
| 20:46 | 分支 image-pool-ghcr（自 main）+ 局部身份 zeek.zhao 配置 | ✓ |
| 20:47 | A3 JWE 密钥对（RSA 2048 PKCS8） | 私钥工作区 .secrets/jwe.key（600）；公钥 keys/jwe.pub（入仓，SPKI PEM）✓ |

## 2. 环境事实

- containerd socket：/run/containerd/containerd.sock（root:root 660；容器内 root 可连挂载副本）；
- ghcr 推送凭据：repo secrets GH_PAT（用户确认全权限）；
- ghcr 公开包可见性：推送后需经 API PATCH /user/packages/container/<name> 设 public（记入 Demo 步骤）。

## 3. 待记录

- A2 编译结果（imgcrypt ctr 二进制）；
- A4 Demo 端到端各步结果（含 R2 ghcr 加密 manifest 兼容性实测）；
- A5~A8 工具/CI/试点/治理。

## A4~A6 实施记录（Demo 端到端、工具三件套、CI 工作流）

### A4 Demo 端到端（全 PASS）
- STAGE1 原子 fetch app 组 4 仓（kuaidian/linkManager/WorthTrack/tabharbor，HEAD 与 sha256 记录于 heads）；
- STAGE2/3 FROM scratch 每仓一层 + manifest 层，docker build（3.77MB/5 层）；容器内独立 containerd import --no-unpack（unpack 触发 overlayfs mount 需特权）；
- STAGE4 ctr-enc encrypt --recipient jwe:keys/jwe.pub --layer 0 --layer 1 定向加密成功（层 0/1 ENCRYPTION=jwe，public 层明文未动）；content get + 宿主 sha256 全 PASS；
- STAGE5 ctr-enc images push ghcr 成功（3.6MiB/10.6s）——ghcr 接受 imgcrypt 加密 manifest（R2 上半 PASS）；
- STAGE6 ghcr manifest 往返：加密 annotations（org.opencontainers.image.enc.keys.jwe / enc.pubopts）完整保留（R2 PASS）；
- R4 消费侧解密：ctr pull 自动解密管线 payload TypeUrl 空（F-19）→ 正确路径=自产 payload（typeurl.MarshalAny(imgcrypt.Payload) → proto.Marshal，TypeUrl=io.containerd.ocicrypt.v1.Payload）→ ctd-decoder fd3 手动解密：层 0/1 双样本层内 tar sha256 与原文件全等（8af80c…/75fed2…）→ R4 PASS。

### A5 工具三件套（含冒烟）
- tools/pool_build.py：fetch（原子 clone→tar→clone 即删，heads/sha256 记录；>500MB 大仓按 D3 跳过）/build（pools-manifest+Dockerfile+docker build，明文止步本地）/encrypt（layerinfo 校验）/push（红线自检：encrypted 层无 ENCRYPTION 即拒绝）/meta（genpayload→-meta 镜像）；
- tools/pool_restore.py：消费侧还原（匿名/PAT token 交换、manifest 尾层 pools-manifest 对账、meta 取 payload、fd3 dup2 保证 payload 恰在 fd3、sha256 对账 RESTORE_OK）；修复：匿名 token 对 private 包回 401（不只 403）→ 401/403 均回退 GH_PAT；demo 历史版 manifest 字段（repo/tar）向后兼容；**双样本实测 PASS**（kuaidian/linkManager）；
- tools/pool_scan.py：ctx 原子性审计 + manifest 一致性（对照快照口径，private 必须 encrypted=true）+ 敏感文件名扫描（诚实声明：bare tar 为 git 对象，文本级 token 扫描无效，深度审计属消费侧解密后职责）；
- tools/pool-tools/genpayload：go 小工具（descriptor→fd3 payload，TypeUrl=io.containerd.ocicrypt.v1.Payload）；
- 冒烟：app 组 fetch,build 全链 PASS（tar sha256 记录、smoke 镜像本地构建后即 rmi）+ POOL_SCAN_OK（4 仓）。

### A6 CI 工作流
- .github/workflows/group-pool.yml：plan（组矩阵+tag）→ pool（checkout→setup-go→fetch,build→scan→imgcrypt v2.0.3 编译+containerd 1.7.24 静态→独立 daemon→encrypt→红线 push→meta→清理 prune+ctx 销毁）；
- 触发：workflow_dispatch/workflow_call（合 main 后生效）+ push（paths 限定；image-pool-ghcr/main 分支）——F-4 教训应用；
- -meta 镜像已手工补推（enc-meta，payloads=2，PUSH_OK）。

### 缺陷与教训（F 编号续）
- F-19 containerd pull 自动解密管线 payload TypeUrl 空（消费侧走 ctd-decoder 手动路径）；
- F-20 user-owned 包 visibility 无 API（404），需 UI 切 public；
- 教训：ghcr 匿名 token 对 private 包回 401/403 双态；demo 版 manifest 字段（repo/tar）与新 schema（name/path）并存需兼容；rw_exec 长命令内嵌套 bash -c 与 entrypoint bash 冲突再发；ghcr manifest layer annotations 是解密 payload Descriptor 的来源。

### 待收口
- 包 public 化（F-20，待 OWNER UI）；匿名拉取复验；CI 试点 run（本次 push 触发）；robot/qt 等全组扩展；F-19 上游对齐观察。

### A7 CI 试点（app 组，run1~run18，全绿收口）
- 失败→修复序列（每轮 push 触发重跑）：
  | run | 步骤 | 症状 | 修复 |
  |---|---|---|---|
  | 1/2 | containerd 安装 | tar 无根目录包装，--strip-components 反剥 | install -D + test -x |
  | 3 | import | ctr images import 吃 tar 不吃镜像引用（漏 docker save） | encrypt 阶段补 save |
  | 4/5 | daemon | socket root 属主拒绝→rootless 启动受限 | root daemon + chmod 666 + 失败打印日志 |
  | 6/7/8 | 红线 | 误拦（加密实际成功） | ①列值判据（6 列=加密）②③layerinfo capture=True（sh 默认直通返回空串）+ ctr_enc 透传 capture |
  | 9 | push | content digest not found | docker build 关 provenance/sbom（buildx attestation manifest 的 blob 不入 save） |
  | 10~18 | meta | genpayload 五连修：树内子目录（payload.go 包名冲突）→文件名对齐→参数化重写（containerd proto shim；本地 golang:1.26-alpine 容器验证 BUILD_OK+payload 308B）→CWD 树内（go run 模块解析基于 CWD）→GENPAYLOAD_DIR 子目录+setup-go 1.26（imgcrypt go.mod 要求）→djson/out 绝对路径（go run CWD 相对路径 panic） |
- **run 46155148582（tag run-18）全绿**：fetch→scan→encrypt→红线 push→meta 全链；ghcr 产物=run-18（5 层，layer0/1 encrypted=True）+run-18-meta（payloads .bin+.json）。
- 消费侧还原（pool_restore）三缺陷修复后 **RESTORE_OK 双样本 PASS**：①http_json Accept 扩四类型（docker media type 404）；②meta manifest 为 buildx attestation index（无 layers 键）→index 解包；③匿名 token 对 private 包 401（回退分支已含）。kuaidian.tar 48bf8004…、linkManager.tar df3b5e3a…（内置对账一致；与 Demo 8af80c/75fed2 差异=CI fetch HEAD 更新）。
- 改进项：pool_restore 还原目录未落 pools-manifest.json；stage_meta build 未关 provenance（CI 下轮生效）；ghcr 失败轮 tag 待清理。

### A8~A9：public 复验、组扩展（robot/qt）与 LFS 攻坚（run19~run26）

- **public 匿名复验 PASS**（用户 UI 设 public 后）：匿名 token 交换 200 + manifest 拉取 200，R3 完全闭环。
- 组盘点：robot 20 仓（跳过 apollo 3312.8MB 后池内 19 仓 ~876MB，含 2 private=zeek-zhao/ros+frobot）、qt 4 仓（跳过 qtkaifajingyan 622.5MB 后池内 3 仓 ~225MB，含 1 private=qt-learn-code）；config/pool-groups.txt=app,qt,robot（组清单唯一出处，workflow plan 兜底读）。
- **run 修复链**：run19 plan 缺 checkout → d599a21；run20 qt 失败=load_group 丢 origin（快照 path 列为组前缀路径非 URL，repo_url 兜底 owner 错拼 cocowts 仓）→ 修复=entry 加 origin 原样+repo_url 优先 origin；run21~23 robot 失败=t-thanh/autoware2020-course 上游 LFS 对象 404：
  - abcf622 fetch 增强：GIT_LFS_SKIP_SMUDGE=1+HTTP/1.1+重试 3 次+降级跳过（skipped 入 manifest，不炸整组）——run22 证伪 SKIP_SMUDGE 对 mirror clone 的 fetch 路径无效；
  - 1ee61dc clone 直接禁用 `-c filter.lfs.process= -c filter.lfs.smudge=cat -c filter.lfs.required=false`（指针文件原样入池）——本地宿主实证 clone exit=0+archive 正常（宿主无 git-lfs）；
  - d352bc5 archive 同步禁用（runner 预装 git-lfs 时 .gitattributes 的 filter=lfs 使 archive 触发 clean filter→404→128）。
- **门禁分级修正**：robot run 卡 pool_scan——frobot 内 .env/*.pem 命中（fast-rtps 官方示例演示证书）。修正=按层加密状态分级：明文层（public 仓）命中=拦截无例外；加密层（private 仓）命中=告警记录不拦构建（POOL_SCAN_WARN）。
- **run 46162266660（tag run-26）三组全绿**：plan/qt/app/robot 全 success；run-26 加密语义验证=robot 20 层、加密层 [15,16]（ros+frobot）。
- **消费侧还原抽验全 PASS**（ctd-decoder 重建后）：frobot.tar 553b92f1bac42092…、qt-learn-code.tar fe4b592a92b364bd…（内置对账一致）。
- 教训：mirror clone 走 fetch 路径，SKIP_SMUDGE 只控 checkout/smudge——彻底禁用需 clone 与 archive 两处 -c filter.lfs.*；门禁例外不能靠白名单放行，按"防线覆盖状态"分级才是自洽语义。


### A10：M14 消费侧离线套件与 smoke 全流程验证

- kit 定稿与落地：消费套件 ghcr 镜像化（pool_restore.py+ctd-decoder 静态二进制+README+checksums.txt，FROM scratch 四文件入 /kit）；consumer-kit.yml workflow（编译 imgcrypt→组装→校验→build/push→回拉验证）四轮修复（checksums 相对路径 cd 错位/Dockerfile 缺失/docker create 需伪 CMD）后全绿，KIT_VERIFY_OK。
- Excel 陷阱三连修：smoke 入 Excel 后 excel-sync 三败——本地 openpyxl 保存丢 autoFilter（多写点补回均败）→**终极根因=CI pip openpyxl 未钉版本漂移（XML 形态不匹配 verify 正则）**→三 workflow 钉 openpyxl==3.1.5+verify 正则放宽，excel-sync 绿、快照 smoke 组 6 仓齐。教训：CI 依赖必须钉版；verify 检查的是保存后文件非内存态。
- smoke 冒烟组：6 仓 ≤10MB（product-sample/CThreadPool public + standard-version/database-sample/docker-sample/vue-sample private，~0.6MB），config/pool-groups.txt 加 smoke，run 46170629269（tag run-27）一次全绿。
- pool_restore 补齐明文分支：此前所有还原均走加密路径，public 明文层还原属未验证路径（meta payload 缺失会炸）→新增 is_encrypted 分支（明文层直接拉 blob 对账落盘）+--key 改可选+decode_layer 相对路径在 cwd=work 下失效修正（abspath 预处理）。
- **消费侧全流程演练 6/6 对账一致**：2 public 无 key（product-sample f7ac08e9…、CThreadPool）+4 private 带 key（standard-version 575041dd…、database-sample 0e4bfe96…、docker-sample 88a0f12a…、vue-sample 353c6e08…）；加密层缺 key 保护文案验证（FATAL: 位于加密层，还原需 --key）。
- 治理：GUIDE-pool-consume 升 v1.2（离线工作流重写/kit 主线/实测矩阵）、GUIDE-image-pool-operations 升 v1.1（密钥全生命周期/kit 维护/smoke 组）、DSN 决策点全部经用户确认（状态已批准）。
## A11 M15：池内容改 git-mirror + 落位工具（2026-11-29）

- 需求：池内下载对象改为 Mirror 镜像本体（非 HEAD 快照），并提供 tar 解压落位命令；repo XML 自动生成（fetch=本地路径配置项）。方案经用户确认：--flat 双布局可选、repo XML 需要。
- 实现（09a5e10）：pool_build stage_fetch 改 `tar -C bare -cf - .`（裸仓本体）+manifest `format: git-mirror`+repos[].head；pool_restore 重写（fetch_repo_tar 共用下载/解密/对账）；新增 pool_mirror.py（--repo/--all、--flat、--fetch-base、_materialize 原子落位+rev-parse 校验、mirror-manifest.txt+pool-manifest.xml）；consumer-kit 五文件同步。
- 缺陷：F-21 重构回归（对账对象误用层 blob，应为层内仓 tar entry.path）88c791e 修复。
- 验证：run-29（09a5e10）绿、run-30（88c791e）绿+kit 绿；本地全链演练 6/6 MIRROR_OK（private 解密对账过、rev-parse 一致、XML fetch=file:// 正确）；空 push 不命中 paths（教训：paths 触发必须变更匹配文件，空提交无效）→config 注记行触发 run-31 全量四组。
- 本地实验：CThreadPool archive 215KB vs mirror 174KB（mirror 更小）；fsck 0 错误、file:// clone OK。
- F-22 全量触发三连缺陷（run-31 失败→run-32/33 修复）：
  ①给 config/pool-groups.txt 加注释行，plan 矩阵解析（逗号 split 单行）把注释当组名（job 名 "pool (smoke）git-mirror 全量构建…)"）——教训：给数据文件加注释前必须确认解析器语法（教训再度复发）；
  ②解析修复改多行 python 内联，块标量（run: |）内顶格行=终止 YAML 块，workflow 解析炸——教训：块标量内一切行必须保持基准缩进，内联代码用单行；
  ③YAML 校验失败后无 set -e 仍执行了 commit/push（坏 YAML 已推远端）——教训：改 workflow 的脚本必须 set -e 或先校验后提交（M10 教训第三次复发）；
  最终修复=单行 python 列表推导（splitlines→去 #→split 逗号），本地注释样本解析 ["app","qt","robot","smoke"] 验证后推送。
- **run-33（ed3abc2）四组全绿**：app/qt/robot/smoke 四包 run-33 tag 齐（app 5 层加密 [0,1]、robot 20 层加密 [15,16]）；消费侧混合抽验（frobot robot 组加密层+kuaidian app 组加密层）MIRROR_OK+fsck 0 错误+三列清单/XML 正确；F-23 小缺陷记录=多次单仓 --repo 调用时 pool-manifest.xml 互相覆盖（主线 --all 一次生成不受影响，文档已注明）；演练区/kit 镜像/imgcrypt-out 清理完成（0 残留）。

## 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-11-28 | 首版，A1~A3 记录 |
| v1.1 | 2026-11-28 | A4~A6：Demo 端到端 PASS、工具三件套与冒烟、CI 工作流；F-19/F-20 |
| v1.2 | 2026-11-28 | A7：CI 试点 run1~run18 全绿、消费侧还原双样本 PASS、run 序列缺陷与教训 |
| v1.3 | 2026-11-29 | A8~A9：public 复验 PASS、robot/qt 组扩展全绿（run-26）、LFS 攻坚三连修、门禁分级修正、还原抽验 PASS |
| v1.4 | 2026-11-29 | A10：M14 消费套件（kit）全绿、smoke 组 run-27 一次全绿、Excel 钉版三连修、还原明文分支补齐、全流程演练 6/6 |
| v1.5 | 2026-11-29 | A11：git-mirror 布局 + pool_mirror 落位工具 + F-21 修复 + run-30/31 验证 |
- A12 M16（2026-11-29）：任务书 TSK-20261129-018（public 化调研+方案对比：user 包 API 无解维持手动 UI（用户确认）、org+默认公开+PATCH 方案存档）；BDD 模式切换落地=runner 移植（repo-mirror-sync 自包含版）+4 feature 11 场景（SC-M16-01~11：pure_name/repo_url、load_group D3 拆分、redline_check、_materialize HEAD 校验、_write_xml、format 防呆、pool_scan 门禁分级/一致性/原子审计、CI 门禁自证）+双 workflow BDD 前置门禁；教训：runner 场景切分依赖每场景独立 @SC- tag（功能级 tag 会污染首场景 id=D-12 真相）；场景 argv 需与工具 argparse 必填项对齐（红灯驱动补 --meta）。
- A13 M17（2026-11-29）：单一 manifests 镜像+类型+日期双 tag（TSK-20261129-019；用户授权 A1 实施/A2 删旧包）。BDD：features/pool_tags.feature SC-M17-01~06 红→绿（15→16 tests）。实现=pool_build.py（DEFAULT_TAG/tags_for/sync_stable/stage_push·meta 双 tag）+双 workflow（TAG=date -u +%Y%m%d；kit 双 tag）。缺陷：F-24=sync_stable 固定 tag push 缺 --user（run-35 匿名 401；SC-M17-02 场景升级驱动修复 cb8e4be，run-36 四组全绿）；F-25=ghcr 匿名 token 对 private 包返回 200 低权 token（原 401 回退分支失效——服务端行为漂移；PAT 优先语义以 ghcr_token 现行为为准，restore 实测 kind=pat）；F-26=pool_restore main 对 fetch_repo_tar 自清临时目录悬挂引用（M15 重写回归，本抽验暴露；SC-M17-06 驱动 main 传共享 work，94c66e5）。验证：manifests 包 18 tags（4 类型×(池+meta)×(日期+固定)+kit×2）；5 组固定 tag==日期 tag digest 全等；消费侧双抽验 PASS（manifests:smoke 明文层 product-sample e1077318…/加密层 vue-sample cbafb872… 对账一致）。旧 manifests-pool-app/qt/robot/smoke/kit 五包 DELETE 204（A2）；GUIDE consume v1.4/operations v1.3 引用全量切换。
- A14 M19（2026-11-29）：消费文档 mirror 主线重构+全量组清单+LFS 机制层。BDD 25 场景（SC-M19-01~08 红灯驱动：kit README 生成器 render_readme（清单节/mirror 四步/落位使用 file://+repo init/FAQ）/usage-guide v1.3 删直接 clone 三段教程改镜像池指引/consume v1.6 与 kit 同源一致/组清单 15 组全量/白名单解析/对象清单/OID 对账）。实施=tools/pool_kit.py（render_readme）+tools/pool_lfs.py（parse_whitelist/objects_manifest/verify）+consumer-kit.yml README 生成改 ghcr 实时查询（tags/list→pools-manifest 统计仓数与 private 数→render_readme 注入）+config/pool-groups.txt 全量 15 组+config/pool-lfs-whitelist.txt（空模板）+DSN-029-001 状态推进（机制层落地；CLI 接线待首个白名单仓——已知实例上游 404，不在无验证条件下上线未验证代码）。教训：①fixture 外层引号被贪婪捕获致 parse 首元素带引号（strip('"')）；②feature 字面 \n 需 unicode_escape 转真换行；③runner 多 then 组合句式需逐一注册步骤。
- A15 M21（2026-11-29）：审计整改轮（TSK-20261129-020；审计报告 H/M/L 12 项用户批准顺序开工）。BDD 27→35（features/pool_governance.feature SC-M21-01~08：版本三处一致守护（文件名/头部版本行/变更表末行，解析器容错无变更节文档）、prune 扩展 extra_stale_tags（big/kit 日期 tag keep=3，group-pool prune 步骤接线）、组清单交叉校验、CI 钉版断言、pool_scan 分层判定抽函数 split_hits（scan 行为不变）、触发面断言）。配置/数据修复：operations 升 v1.4（标题/头部/变更表三处同步+补记 v1.2/v1.3；新增「密钥备份与恢复演练」小节）；consume 删重复老变更列表段；quickstart 补标准文档头；ci.yml 钉版 pre-commit==3.7.1+openpyxl==3.1.5（paths 收窄经评估无净收益，不做）；excel-sync 加 push(paths manifests.xlsx)+schedule 每周六兜底；consumer-kit 加 workflow_run(pool 成功)（合 main 后注册生效）；group-pool schedule 注释更新（big 不随每周周期，仅 dispatch）。**H1 恢复演练 PASS**：备份副本 sha256 一致（260d5694…）→kit 提取 ctd-decoder（24.9MB）→短名还原 smoke/vue-sample 加密层「对账一致」；演练抓出并修复：①手册命令缺 --meta（载荷镜像 tag 必填）②pool_restore 短镜像名支持（_full() 归一 manifests:smoke→ghcr.io/…/manifests:smoke，消费侧体验）。教训：Gherkin 参数带引号需 strip 再断言（CI 断言串与 YAML 单引号形态差异）；JSON 夹具不能用 Python 元组字面量（true/false 小写）。
- A16 M22（2026-11-29）：优化第二轮（TSK-20261129-021，用户授权"能做的做"）。BDD 35→40（features/pool_ops.feature SC-M22-01~05）。①A=CI 编译缓存：group-pool/consumer-kit 加 actions/cache（imgcrypt-out+containerd-bin，key=os-imgcrypt-v2.0.3）+编译步骤 cache-hit 跳过——**配套改造产物路径统一**（编译输出 /tmp/imgcrypt-out 与 /tmp/containerd-bin，daemon 直用缓存路径，ctr-enc 全引用切缓存路径；consumer-kit ctd-decoder 同理，key 独立）；②B=pool_restore 多仓并行：--repos（逗号分隔）+--jobs（默认 4，ThreadPoolExecutor，每仓独立 work），_restore_one 抽取（单仓语义不变）；真实冒烟 3 仓（2 明 1 密）3 线程全对账一致；③C=F-23 修复：pool_mirror 单仓 XML 合并（BDD 守护步骤级：merge 保留既有 project 行）；④D=消费侧巡检常态化：smoke-check.yml（schedule 每周日+dispatch；拉 kit→校验 checksums→抽验明文仓→上传报告 artifact；加密抽验仍由私钥持有方季度演练承担——私钥不进 CI，H1 约束）；⑤E=根 README 补「镜像池（ghcr 公开分发）」段（包地址/tag 体系/两手册/kit 入口）。教训三连：Gherkin 参数带引号进名字会产出 "name".git 形态（strip 于 given 步骤）；then 通用短句（含 X 且含 Y）会被既有通用步骤抢匹配——**新场景 then 措辞必须带独特前缀**；cache path 必须与编译产物/消费路径闭环（仅缓存不复用=假缓存）。

### A17 M23 独立安装器（2026-11-29）

- 交付：tools/pool-installer.sh（六步交互壳）+ tools/pool_installer.py（纯函数：代理解析/清单组装/勾选解析/密钥提示）+ pool_restore --list（动态列仓）+ GHCR_BASE env 通道（token realm 发现+daocloud /auth/token fallback）+ 短镜像名归一（_full）+ purpose 字段注入链（stage_build→pools-manifest→--list 展示）+ kit v2 五文件（+pool_mirror/pool-installer.sh，SC-M23-08）。
- BDD：features/pool_installer.feature SC-M23-01~08（48 场景总量，本轮 8 新）。
- mirror 实测定论（诚实记录）：ghcr.nju.edu.cn 不支持 owner 路径（manifests 404）；daocloud ghcr 域（ghcr.m.daocloud.io）realm 换 token 成功但回源 500（对本项目镜像不可用）；1ms token 可换但 manifest 404（不经 ghcr owner）。**API 直拉 mirror 通道=尽力而为，直连首选**；GHCR_BASE 通道保留（realm 自动发现，未来可用站点零改动接入）。docker pull 加密镜像会在 register 层失败（invalid tar header），故 installer 的镜像获取仅走 kit（无加密层），组镜像还原一律 GHCR_BASE API+ctd-decoder。
- 缺陷：_list_manifest 定义置于 __main__ 块之后致 NameError（挪位修复）；consumer-kit paths pool_mirror 重复行（应为 pool-installer.sh，修正）。
- 治理：GUIDE-pool-consume v1.8（4.5 章）；TSK-20261129-022 状态收口。

### A17.1 M23 实测收口（2026-11-29 续）

- 交互全流程终验 PASS（本地 kit 演练）：组菜单 15 组（list_groups 经 realm 通道 tags/list）→选 smoke→仓库默认全选→全组还原（2 明文对账一致+4 加密逐个跳过+「密钥来源=管理者的备份仓库」汇总提示）→落位询问；exit=0。
- 全组还原落地：pool_restore 无 --repo/--repos=还原该组全部仓；pools-manifest 数据源恒=组镜像尾层（meta 镜像仅含解密 payload——数据源误判一次已修）；EncryptedKeyRequired 专用异常（缺 key 跳过不中断）；--meta 可选（缺省=镜像名+-meta 派生）；--list-groups（stdout 纯组名）。
- 缺陷与教训：F-29=GROUPS 是 bash 内置特殊数组（用户组 gid），installer 变量名撞车致「可选组: 2000 998」——改名 POOL_GROUPS；F-30=_meta_entries 数据源误用 meta 镜像（恒为组镜像尾层）；F-31=process substitution 下 python BrokenPipe/输出丢失（组列表改临时文件中转）；F-32=多锚点替换仅末段写盘（D-28 教训三度复发，EncryptedKeyRequired 类定义丢失补齐）；F-33=docker pull 无前缀引用默认 docker.io（PULL_REF 显式 ghcr.io 前缀）+ --kit-ref 本地演练参数与 pull 失败回退本地镜像。
- mirror 通道结论不变：直连首选；GHCR_BASE+realm 自动发现保留扩展位。

## A19 M27 交互轮：key 目录化+组多选+installer 收口修（2026-11-29）

- 用户审查交互方案后批准优化方向：**key 使用改为用户提供目录（--key-dir/POOL_KEY_DIR/~/.pool 探测序），只读引用不放置**；组选择改编号多选（空格分隔，回车=第 1 组）。TSK-20261129-026；SC-M27/M28 落盘（57 场景）。
- 端到端冒烟五轮收敛（B10 多组 smoke 6/6+app 4/4 对账一致；C3 单组 tools 5/5+落位 MIRROR_OK+pool-manifest.xml）：
  - F-31 heredoc+管道 stdin 冲突（SEL_JSON/PYSEL python heredoc 吃数据流）→ 两处改 `python3 -c` + argv 定式（PYTHONPATH="$TOOLS_DIR"）；
  - F-32 命令替换孤儿闭括号（替换段未含原 `)`）→ bash -n 捕获后清两处；
  - F-33 kit 内 ctd-decoder 无执行位（docker cp 权限漂移）→ 解包后 chmod +x 防御；
  - **F-34 重大险情**：组装本地测试 kit 时误将 JWE 私钥文件复制为 ctd-decoder（占位符展开路径盲信）→ Exec format error 暴露→file 验证后重建 kit+旧镜像 rmi（未推送无外泄）。教训：**组装产物前必须 file 核验二进制类型**；
  - F-35 勾选/组选择错误输入炸栈→勾选改循环重问（ValueError→提示语）；组空输入三元优先级 bug（返回 1 元组）→if/else 双 return；
  - F-36 REPOS_ARG 残留 ERR 值（break 不清空）→全选分支显式置空；
  - F-37 pool_mirror 短镜像名 IndexError→对齐 pool_restore._full() 短名归一；PYSEL 传 file 对象给 parse_listing→.read()；
  - 落位命令补 --meta；小结行 $(_gok) 笔误修正。
- 密钥位置说明（用户确认制）：生产私钥=工作区 .secrets/jwe.key（600）；消费侧 key 目录=用户任意路径，--key-dir 传入。

## A20 M33→M34a：repo mirror 还原布局 + 审计整改 MS-1（2026-12-03）

### A20.1 M33（TSK-20261202-031，提交 3e9b954，BDD 84→84 全绿）

- 交互三修（F-51~53）：parse_selection 返回 (list, err) tuple（越界/0/非数字显式报错带 token；连带修 shell 端错误拆包）；parse_group_selection 拦截含 0 复合输入；owner 模式逐组勾选；勾选回显「已选 ✓ 生效」。
- manifest 三问（池内 manifest 名仓候选→XML 列表→分支列表，全交互无默认）+ 还原产物改 repo mirror 布局：projects/<origin>.git（tar 裸仓本体）+ HEAD 对账（head 字段 rev-parse HEAD）+ mirror-info.txt。
- e2e：smoke product-sample projects/zeek-zhao/product-sample.git+HEAD_OK；重跑 SKIP_RESTORE。

### A20.2 M34a=MS-1（TSK-20261203-032，审计整改 P0-1/P0-3，提交链见 git log）

- **P0-3 e2e-smoke.yml 重写**：镜像名 `consumer-kit:kit`→`manifests:kit`（3 处）；断言改 `projects/<origin>.git`+mirror-info.txt+pools-manifest.json；新增 mirror 复用步（--from-restore → MIRROR_OK → 单份拷贝断言 → 二次在线 --repos → SKIP_MIRROR）；KEY_VERIFY_FAIL 文案对齐。
- **P0-1 pool_mirror.py 重写**：`--image/--meta`（在线）与 `--from-restore <DIR>`（离线复用还原产物，读 pools-manifest.json）二选一；`--repos` 逗号子集（未知名 RuntimeError「未知仓库名（可用: …）」）；`--fresh` 强制重建；在线已落位且 HEAD 一致 → SKIP_MIRROR 零下载；离线 move 语义（projects/ 移空，单份拷贝）；rows=done+reused（全 reused 不报错，failed 空行才 raise）。
- **installer 落位透传**：`declare -A GROUP_REPOS`（每组勾选清单留档）→ 落位循环 `--repos "${GROUP_REPOS[$g]}"`（非空时）。
- BDD：pool_mirror.feature SC-M16-06 适配 --repos；新增 SC-M34-01~05（子集落位+未知名防呆/二次复用 SKIP_MIRROR/--fresh 重建 fetch=2/离线复用零 fetch+move/缺仓 MIRROR_SKIP 不回源）→ **89/89 绿**；lint 全过；bash -n/py ast OK。
- **F-54（新）BDD 多次运行场景 mock 泄漏**：when 步骤 finally 恢复真身导致同场景第二次运行打到真 ghcr（HTTP 403）——修法定式：given 存 `ctx["_fake_*"]`，when 步骤开头重放 fake、finally 恢复真身（防跨场景泄漏）。
- **F-55（新）场景漏 --flat**：落位断言路径与缺省 `<root>/<组>/` 布局不一致——场景补 --flat。

### A20.3 MS-2 合流（用户确认后执行，2026-12-03）

- 前半：origin/main → image-pool-ghcr 合并 7fef821（**双方变更文件交集为空，零冲突**；main 侧自 fa5d9bd 仅动 Excel/normalize/CI 门禁类文件）；BDD 89/89 回归绿；CI success @ 7fef821。
- 后半（用户确认「现在合并」+「删除旧分支」）：image-pool-ghcr → main 合并提交 956c001（--no-ff，身份合规 zeek.zhao，BDD 89/89 绿）推 main；远端 refactor/image-pool 分支已删除。
- main CI 门禁 success @ 956c001；group-pool（池重建）/consumer-kit（kit 重建）链路按排期后台执行，结果见下轮记录。

### A20.4 MS-3 审计整改（TSK-20261203-032，提交 cefc623→80be4b8，2026-12-03）

- **P0-2 共享渲染层**：新建 tools/pool_manifest.py（render_project/render_manifest 单源，D3）；generate_manifests.py 改薄包装（渲染与历史逐字节一致，自检 True）；pool_build 回填 sem_path/branch/groups/linkfiles + build_pools_manifest 纯函数；pool_mirror XML 语义 path+linkfiles BAT 离线保留+reused 入清单。BDD SC-M35-01~04 → 93/93。
- **P1-1~3**：pool_build 私有 ghcr_token/fetch_json 删除改用 pool_restore 共享（**签名差异：restore 版返回 (token, source) 元组，消费点 [0]**）；tools/pool_config.py 集中配置（GHCR_BASE/TIMEOUT_*/KEEP_VERSIONS=3）；tools/pool_registry.py validate_pools_manifest（顶层键/每仓 name+path 非空/head 40hex/重名），接入 build 产出前+mirror 读入后（**validate 置于 format 防呆之后**——残缺清单专测 format 时 schema 不抢报）。
- 教训：BDD mock 清单须随 schema 同步补字段（image/path），否则连锁红灯。

### A20.5 MS-4 审计整改（提交 94283e6，BDD 97/97，2026-12-03）

- **P1-4**：pool_mirror._get_pools_man 硬编码 ghcr.io 清零（短名前缀与 manifest/blob URL 全走 GHCR_BASE）。
- **P1-6**：default.xml 从 include 索引改**全量平铺按 path 去重**（132 project、重复 0、--excel --check OK；重名仓 obsidian.git 因 path 不同不冲突）；locked.xml=pool_manifest.build_locked_xml（revision=构建期 40 位 SHA，无 head 仓跳过计注释）——build stage_build 写 ctx/locked.xml+Dockerfile COPY 尾层；restore fetch_repo_tar 解尾层时幂等落 <out>/locked.xml。**F-56 教训：catalogs/*.json 唯一文件被 SNAPSHOT_NAME 排除，无 --excel 时 plan 为空——必须 --excel 生成**（事故：空 plan 曾覆盖 default.xml，已用 --excel 重生成修复）。
- **P1-7**：pool_build.stage_lfs 白名单驱动 LFS 对象镜像（fetch --all→objects_manifest→<image>-lfs FROM scratch；空白名单 LFS_SKIP）；restore main 尾部 OID 对账接线（白名单登记组才执行，缺失即 FAIL）；pool_lfs.verify 调用方打通。全链路实测待首个白名单登记仓（已知上游 autoware2020-course LFS 404 不可登记）。
- quickstart 断链防呆（bazelbuild/examples.git 等引用缺失→WARN 跳过不炸全量生成）。

### A20.6 M34d：F-57 与收口（2026-12-03 续）

- F-57=group-pool@be1d026 failure：pool_build.py:392 `_ghcr_token` NameError（P1-1 删私有实现漏 import；BDD 全 mock 未覆盖 stage 真实路径）。修复=顶部 import pool_config.GHCR_BASE+pool_restore.ghcr_token/http_json 别名；SC-M35-09（导入 pool_build+共享符号 hasattr 断言）防回归；98 场景。
- k2=consumer-kit 打包清单缺四共享模块（kit 内 pool_restore.py:35 顶层 from pool_config import、pool_mirror.py:35-37 from pool_manifest/pool_registry）——kit 内 ImportError 必现。修复四处清单；kit 镜像重建绿。
- 教训 F-58：**跨分支 merge 前必须 git fetch**（push 不更新本地 remote-tracking ref，stale ref 导致 "Already up to date" 假象）。
- 终验：group-pool@70aa4f3（ghcr）与 @932c66f（main）15 组全量重建 success；CI 双分支绿；合流链 5e70e3c→70aa4f3→932c66f。

### A20.7 MS-5 P2 全批次（2026-12-03 续）

- P2-1 断链 0：14 处修复（历史文档引用改文字/真名；README 两处版本号更新）；tools/check_md_links.py 校验器（URL 排除、mdlinks:ignore 行级豁免）接入 ci.yml。
- P2-2 pre-commit generate-manifests-excel-check 扩 manifests/*.xml；P2-3 核实 pools-manifest.json 双单点写已满足；P2-4 pool_mirror --jobs 线程池（_place_one+ThreadPoolExecutor.map）；P2-5 _hooks.xml→_base.xml 全链改名+产物重生成；P2-6 consumer-kit 重复行删除（linkfile 判非悬空保留）；P2-7 H1 归档 tools/legacy/、H2 legacy JSON 分支退役、矩阵内联 python 下沉 tools/ci_matrix.py（SC-M35-10 新增、SC-M17 断言适配）；P2-8 PoolError 基类+关键 raise 收敛。
- 验证：BDD 99/99、pre-commit 8/8、lint_feature 全 OK。

### A20.8 M38：报告核对与 MS-1~4 执行（2026-12-03 晚）
- 逐项核对《执行验证与续作报告》（基线 3e9b954）：12 项中 9 项已有实现，P1-2 存在口径尾巴、P1-6/P2-1/P2-2 未落地、P2-3 已满足（主线程单写点）。
- MS-1：pool_mirror A/B 落位与 XML 口径统一（origin/refs/heads）；MS-2：check_snapshot_sync.py（132 条一致）；MS-3：ruff.toml + ruff --fix 11 处 + 手工 10 处——**修复既有 F821 真 bug 3 处**（pool_build build_pools_manifest return-后死代码激活校验、pool_restore _group_name 未定义改白名单非空判断、bdd_steps shutil）；F811 撞名步骤改名 2 处；MS-4：pre-commit 增 snapshot-sync-check/ruff-check 双钩子（11 hooks 全 Passed），ci.yml 安装行补 ruff==0.6.3。
- 验证：ruff 0 处、BDD 99/99、lint_feature OK、bash -n OK、pre-commit 全绿。
- 记录人：AI Agent (zeek.zhao)；任务书 TSK-20261203-033。

### A20.9 F-58：校验激活暴露同名仓与消歧修复（2026-12-03 深夜）
- group-pool@ca09f88 pool(robot) 失败：pools-manifest 校验 repos[18] 重名 ros_21_tutorials。MS-3 激活的死代码校验暴露 Excel 数据冲突（huchunxu/zeek-zhao 两个同名仓均入 robot 组；历史构建同名 tar 静默覆盖丢仓）。
- 修复：pool_build.load_group 组内重名检测→重名条目 name=origin 去 .git 消歧（两仓保留，非重名不变）；robot 20 条唯一。SC-M35-11 防回归（BDD 100/100，ruff 0，pre-commit 11 hooks 绿）。TSK-033 v1.2。

### A20.10 F-58 二轮：消歧分隔符 __（2026-12-03）
- 首版消歧 name 含斜杠 → stage_fetch open pools/robot/huchunxu/ros_21_tutorials.tar.tmp 父目录缺失失败（group-pool@a387ed5）。
- 修复：消歧名分隔符改 __（huchunxu__ros_21_tutorials）；robot 20 条全唯一且无斜杠；SC-M35-11 断言同步；BDD 100/100、ruff 0、pre-commit 11 hooks 绿。TSK-033 v1.3。

### A20.11 M39：基线复核整改 N1~N9（2026-12-04）
- 输入《manifests-main最新基线复核报告》（main @ 975fbd5）+ 实码复核（ghcr 实际 @ fca6d29c，报告 3e9b954 过时；结论「main 已包含」成立）。任务书 TSK-20261204-034。
- MS-1（N1+N6）：e2e-smoke.yml:51/53 断言改 origin 口径（:52/:55 核实无需改——XML 落 root 根、shutil.move 单份拷贝语义）；pool_mirror.py --flat help 与 usage 产物行改 origin 口径；fixture BAT 四断言全过（DIR_OK/XML_NAME_OK/XML_ROOT_ROOT_OK/MOVE_OK）。
- MS-2：ci.yml 增两步 unittest（tests 需 PYTHONPATH=tools；tools/tests 首次进主门禁，N9）；tools/pool_cleanup.py CLI 下沉（history 缺省 dry-run+--execute / after-build），group-pool.yml 两处内联 python 清零（N4）；pool_config.OWNER/IMAGE_REPO 单一来源（POOL_OWNER env 可覆写），6 脚本 17 处代码引用替换（其余 18 处为注释/usage/示例固定值保留，N5）。
- MS-3：N2 方案 A 降级（用户确认）——stage_lfs docstring 标注预留+未接入 STAGES；GUIDE-017 LFS 行改「仅指针随池，不含对象」（顺带纠正不存在的 --lfs 参数表述）；operations GUIDE 增 GH_PAT vs GH_TOKEN/GITHUB_TOKEN 凭证说明节（N8）+locked.xml 双层锁留档（N7）；两 GUIDE 文件名/标题/编号/变更表四处版本递增归一（v1.9/v1.5，引用 3 处同步）。
- BDD 101/101（新增 SC-M35-12 pool_cleanup CLI 防回归）；ruff 0；离线全套（一致性门禁/快照/md 内链/py_compile）绿。
- F-59 教训：docstring 追加说明时 old_string 未含闭合 """，new_string 又带一个 → 双闭合引号使字符串定界错位，异常延迟到 80 行后才报 SyntaxError；对策：改动 docstring 必须把闭合引号行纳入 old/new 配对。
- F-60 教训：GUIDE 变更记录加版本行会触发 SC-M21-01 三处一致校验（文件名/头部/变更末行）——版本递增必须四处同步（文件重命名+标题+编号行+版本行），引用（README/pool_kit）一并更新。

## A20.13 B16 F-67~F-73 tag 绑定缺陷链（2026-12-06）

- **现象**：MS-4 后 ci tag 构建成功但 ghcr 上 tag 不落（PUSH_OK 日志与 registry 状态矛盾）。
- **根因链**：ctr-enc push 对 blobs 已存在的同 digest 镜像跳过 by-tag manifest PUT；cleanup_history 曾把只挂裸主 tag 的 version 判 stray 删（双因素）。ghcr 三面（HEAD/GET/packages API）均有缓存假绿或残缺视图，排障时不能互证。
- **修复**（feat/b16-testenv-oneclick 7 提交）：_repunch_tag 确定性自愈（无条件 PUT+复核）、_docker_pull_verify 消费者终验（docker login/pull，失败 raise）、_plain_ctr 标准 ctr 回退、ci tag 认知（ci_matrix 剥后缀）、脚本模式 NameError（main 块后置）。
- **验收**：group-pool@47637307056 success，TAG_BIND 双 tag repunched + PULL_VERIFY zeek/ci-tag 双 OK（runner 真实 docker pull）。jenkins（中国区）边缘同步延迟属 ghcr 全球一致性，不阻塞。
- **手工补绑**：27 tag（13 主+13 ci+private-meta）恢复 MS-4 期间缺失绑定；流程=token 交换→GET raw（Accept 四值）→PUT（Content-Type=raw mediaType）。

## A20.14 B16 F-74~F-78 收尾与并发对撞（2026-12-06）

- F-74 consumer-kit 门禁缺 openpyxl（SC-B16-05 import）→依赖步补齐。
- F-75 orchestrator stdout 纪律：run 模式 stdout 只承载最终 JSON（人类日志/子进程输出→stderr）——.orch-result.json 恢复合法 JSON；本地 esp 组全链实测 e2e_assert 12/12 PASS。
- F-76 ci_matrix 剥后缀兼容 e2e 贯通回填 tag（ci<runid>-<日期>）。
- F-77 ghcr OCI manifest 可省略 mediaType 字段——补绑 PUT 的 Content-Type 必须按 body 结构推断（index/oci manifest/docker v2），盲 fallback docker v2 会 MANIFEST_INVALID；PUT 4xx 必须带出错误体。
- F-78 e2e repo init 的清华镜像对美区 runner 不可达——加可达性探测回退官方源。
- 并发对撞：group-pool 的 push 触发与 dispatch 同秒创建时 concurrency 竞态互取消（三轮成对 cancelled）；顺序化规避。
- 终态：main 三绿+13 桶正式 tag（main 产出）齐备+tag 可拉性抽查通过（ai 退役缺失=预期）。
