# DSN-ci-seven-things — CI 七件事架构设计（2026-12-08）

状态：设计定稿，workflow 已落地于 `.github/workflows/`。七件事对应 7 个独立 CI；其后新增 2 个工作流（`consumer-kit.yml`＝消费套件 kit 打包主线，`remediation-verify.yml`＝N 系列整改验证），现共 9 个工作流。
本文取代旧的多工作流分散设计（ci/consumer-kit/excel-*/group-pool/pool-*/pool-e2e*/testenv 共 10 个旧 workflow 已删除）。

## 镜像血缘（一切基于 kit）

```
Ubuntu 24.04 基础镜像（Dockerfile.testenv，指纹不变跳过重建）
  └─ kit 镜像（叠加 pool-tools，锁定 digest）
       └─ 所有打包镜像 FROM kit；所有处理链 container: kit
```

构建与还原同一条路径，全部在 kit 内执行——避免两套工具版本分叉导致的调试问题。

## 七件事 → workflow 映射

| # | 事情 | workflow | 触发 | 关键规则 |
|---|------|----------|------|----------|
| 1 | Ubuntu24.04 基础测试环境镜像 | base-testenv.yml | push(Dockerfile)/dispatch/call | Dockerfile 指纹不变 → 复用现有镜像（不遍） |
| 2 | kit 统一运行镜像 | kit-image.yml | push(tools)/基础镜像完成/call | FROM 基础镜像，记录 digest |
| 3 | 动态更新 Excel 个人仓库 | excel-personal-sync.yml | weekly/dispatch/call | **用老 Excel**；新数据提 excel/update-* 分支；**已删除仓跳过同步**并标记 |
| 4 | 一次性打包全部仓库 | bundle-build.yml | weekly/Excel分支合并后/call | repo 按 topic 一次同步（跳过删仓）→ 分组镜像全部 FROM kit → 按组加密（JWE）/直接发布 → 发布后校验 |
| 5 | 一键还原（含每周巡检） | restore.yml | weekly周六/dispatch/call | 公开组直接解包、私有组**临时密钥**（真实私钥永不进 CI）；mirror 幂等放置断言 |
| 6 | 例行检验（PR 门禁） | checks.yml | PR/push(main)/dispatch | 文档/数据/格式/代码四类**并发**；BDD 分级（PR 快子集，dispatch 可全量） |
| 7 | mirror 使用与增量同步 | mirror-use.yml | weekly周日/dispatch/call | 本地 mirror 取码+同步上游；**目录存在不覆盖，不存在才放置**；mirror 本身可刷新 |

## 级联关系

Excel 分支合并 → bundle-build；镜像推送 → restore 验证；checks 是第3/4件事的 PR 门禁。

## 安全不变量（继承 H1 审计约束）

- 真实 JWE 私钥永不进 CI；CI 内只用 `E2E_JWE_TEST_KEY` 临时密钥验证解密链路。
- 全部 action 待 pin SHA（后续批次）；所有 job 已加 `timeout-minutes`。
- ghcr 推送用 `GITHUB_TOKEN`（packages: write），Excel 回填用 `EXCEL_PAT`（缺失回退匿名）。

## 删除清单（本分支）

旧 workflow 10 个：ci / consumer-kit / excel-autofill / excel-sync / excel-validate /
group-pool / pool-drill / pool-e2e-quick / pool-e2e / testenv ——功能全部并入上表 7 个。
tools/ 代码全部保留复用（新 workflow 直接调用既有 CLI 入口）。

## 试点验证（2026-12-09，ai + tools 组）

| 环节 | 结果 |
|------|------|
| autofill --mark-deleted | ✅ 反向比对 GitHub，404 仓记入 config/data/deleted-repos.json（当前无 404，无变化） |
| generate --excel --skip-deleted | ✅ 130 仓校验通过，skip 逻辑就绪 |
| validate_manifests_xlsx | ✅ 默认模式校验通过 |
| mirror_place 幂等放置 | ✅ 源变更后目标不覆盖，assert PASS（修复了 tuple/list JSON 比较、文件条目两处 bug） |
| repo init+sync（ai,tools） | ⚠️ 14 仓中 13 仓同步成功；外部仓 wsdjeg/vim-galore-zh_cn 上游 master 已删除 → 实证删仓跳过需求 |

## 试点发现的数据/流程问题

- P1：`project/fron-backframe` 同时出现在 group-vue.xml 与 group-zeek.xml（image 列双值），
  导致全量 default.xml 解析报 duplicate path。需人工裁决归属组。
- P2：外部仓 tools/vim/vim-galore-zh_cn 上游 master 已消失，建议加入 deleted-repos.json 或换源。
- P3：bundle-build 的 repo init 需注意 manifest include 相对根解析：分发侧应把 manifests/ 目录
  内容作为 manifest 仓库根（restore 链已按此处理）。

## 加密公钥约定（七件事-④⑤）

公钥不打入 kit 镜像：bundle-build 通过 `/run/secrets/jwe-pub.pem` 运行时挂载并传
`pool_build --jwe-pub`；restore 私有验证用 `/run/secrets/jwe-test-priv.pem` 临时密钥。
避免镜像因密钥轮换频繁重建。

## 附录：每仓单组分片规则（用户裁定 2026-12-09）

- mirror/docker 打包时每个仓库只能归一个组分片；repo sync 组可多（groups_manual+zeek+other），但分片归属唯一。
- 分片 primary 选择：Excel image 列为 `mirror-*` 人工例外桶时优先（与 big-* 同语义，派生不覆盖）；否则取 groups 第一个；全空归 other。
- 数据门禁放宽：私有仓 image 允许 `mirror-*` 例外桶（原仅 private）。
- 不存在的上游仓：行内备注后直接删除（当前已删 wsdjeg/vim-galore-zh_cn，上游 master 已消失）。
- 试点：fron-backframe / fron-backframe-refactor 归 group-mirror-vue，129 仓全量 default.xml repo init+sync 通过。

## 附录2：骨架执行记录（2026-12-09，扩大化第 1 批）

- docker 镜像（第 7 件）：Dockerfile.testenv 增加 repo launcher；kit 内联构建修正 COPY 布局
  （tools/ → /opt/pool-tools/tools/，PYTHONPATH=/opt/pool-tools）。本地构建 local-testenv/local-kit
  验证：kit 内 tools.* 全模块 import OK、repo launcher 可用。
- bundle-build（第 2/3 件）骨架：job sync（kit 容器，ai+tools 两组 repo 一次同步，13 仓 rc=0
  实测通过；github.com 统一 insteadOf x-access-token 认证）+ job build-push（[self-hosted,
  pool-build] 构建机执行 encrypt→push→meta——runner 容器无 docker/ctr-enc，加密打包必须在
  构建机。注：此 build-push 构建机方式已被附录3（GitHub 托管 runner，全 ubuntu-latest）取代，
  历史记录保留）。sync 组 ≠ 打包桶：sync_groups=ai,tools；build_images=tools,mirror-vue。
- 快照统一：现状为统一使用 `config/data/manifests-excel-snapshot.json`（ci_matrix.py 默认路径
  已指向它）；原 `config/data/snapshot.json` 已改名退役。本条早期记录的「删除
  manifests-excel-snapshot.json 双快照」与现状相反，已按事实修正。
- 待填：构建机 runner 注册；restore/mirror-use 随产物落 ghcr 后接真演练（当前 workflow 已按
  mirror_place 真实 CLI 参数就绪）。

## 附录3：骨架切换 GitHub 托管 runner（2026-12-09，按用户裁定）

- 不注册 self-hosted 构建机；build-push/restore-verify 均跑 ubuntu-latest 托管 runner：
  - ctr-enc/ctd-decoder 由 `tools/ci/setup-imgcrypt.sh` 随任务在 golang 容器编译（imgcrypt v2.0.3），
    另下 containerd 1.7.27 静态包 ctr 作 POOL_CTR_BIN（F-70）；containerd daemon 用 runner
    自带 docker 的 /run/containerd/containerd.sock（chmod 666 放开）。
  - 加密公钥=仓库内 config/keys/jwe.pub（非机密）；解密私钥经 GitHub secret
    JWE_PRIVATE_PEM_B64（PKCS8 base64）注入 restore-verify，未配置则跳过解密校验。
  - 试点桶：tools（public 直发）+ mirror-vue（2 仓 private 加密）——即「一两小仓加密+不加密」；
    跑通后改 inputs 默认值即可批量扩全量。
- gh CLI 本机未装；dispatch 用 REST API + gh_token。

### 骨架全绿实录（run 48147445146，2026-12-09 04:00 前后）

- 全链 SUCCESS：sync（kit 容器 13 仓）→ build-push（ubuntu-latest 托管 runner，
  setup-imgcrypt.sh 现场编译 ctr-enc/ctd-decoder + 静态 ctr；tools 3 仓 public 直发、
  mirror-vue 2 仓 jwe.pub 加密，META_OK payloads=2，PUSH_OK/PULL_VERIFY 双桶 OK）
  → restore-verify（tools 匿名 RESTORE_OK×3；mirror-vue 凭 JWE 私钥解密 RESTORE_OK×2）。
- 本轮修跑记录（12 次 dispatch 迭代）：openpyxl 缺失 / git identity / sync sha256 需
  单进程 --stage all / secret 名 GH_PAT / scan ctx=桶目录 / GENPAYLOAD_DIR=imgcrypt/cmd +
  main.go 复制 / verify-postpush 按 PUBLISHED_TAGS_FILE+IMAGES 限定 / 私钥 PEM 直落 /
  restore 凭据 GH_PAT / meta 显式 -meta-<date>。详见各 commit。
- 批量扩展方式：workflow_dispatch inputs（sync_groups / build_images）逐桶放量，
  跑通即改默认值；解密校验需逐桶加对应还原步骤（私钥同一把）。

### 第二批放量（run 48181187767，2026-12-09 07:10 一次全绿）
- 默认桶扩至 6：ai,tools + esp/openharmony/raspberrypi/qt（build 同步扩），
  restore-verify 改为 public 桶循环校验（tools,esp,openharmony,raspberrypi,qt）
  + mirror-vue 解密校验保留。
- 结果：三个 job 全 success，RESTORE_OK 14 条
  （tools 5 / esp 2 / openharmony 2 / raspberrypi 1 / qt 2 / mirror-vue 解密 2）。
- 累计覆盖：6/14 桶；待放量：log,vue,other,rk,linux,robot,zeek,private(39 仓加密大桶殿后)。

### 使用 mirror 打通（2026-12-09，远端 /home/jenkins/mirror-drill 实演练）
- 流路：pool-installer.sh --group tools --yes（零仓库克隆，bootstrap 拉 kit → plan→apply→verify
  → 裸仓落位 .repo-mirror/.repo/project-objects/ → 本地清单仓 manifest/ commit）
  → repo init -u file://.../manifest --reference=... && repo sync 全绿零网络。
- 结果：落位 4/4（tools 桶含 vim-galore-zh_cn），ws 检出 4 仓 HEAD 与构建侧 fetch 记录一致
  （vim-galore 618d368、vim-fast c5c216a、PowerVim 534610f、docker-compose 95a152e）。
- 根因修复 2 件：vim-galore-zh_cn 仅在动态统计表+清单 xml、repos 表缺失 → 池/清单 4v3 漂移
  （补录 repos 表）；平台误标 gitlab（gitlab.com 需鉴权 401）实为 github 托管（修正）。
- 遗留 P2：mixed.xml（by-language 视图）该行仍标 gitlab_https 未随生成刷新；
  check_snapshot_sync.py 依赖的 manifests-excel-snapshot.json 不存在（本地执行报 FileNotFoundError）。

## 附录 C：全量放量与使用场景演练实录（2026-12-09，batch3/batch4）

- batch3（log/other/rk/vue/linux）run 48210697447 全绿；batch4（robot/zeek/private，41 私仓加密桶）run 48217736921 全绿。至此活跃桶 14 个全部发布（tools/mirror-vue/esp/openharmony/raspberrypi/qt/log/other/rk/vue/linux/robot/zeek/private）。
- 数据修复：alpu 登记不可达名单（gitee 私有 403，CI 无 gitee 凭据）；ROBOTIS 三仓分支 master→main。
- 人工使用场景演练（mirror-drill/mirror-drill2）：非交互一键安装✓、交互编号选组（pty 驱动）✓、--dry-run/--plan-only✓、--list-only✓、幂等二次运行✓、多组并集✓、单仓 git clone file://✓、回推 set-url✓、ws repo sync 增量✓、缺桶友好报错✓、加密组 mirror-vue 带 --key-dir 实装 2 仓解密落位✓、private 组 39 仓实装✓。
- P1 修复：①consumer-kit.yml 在七件事重构中被误删且无替代，kit 快照冻结旧口径（mirror-vue 不可达）→ 复活并接线现产快照（run 48232684159 绿）；②config lists.groups 漏 mirror-vue（13→14）；③restore-verify 通用化（RESTORE_IMAGES 跟随 inputs，加密桶自动带 meta+key）；④checks 数据检验 --verify-only 已退役 → 现产快照复现校验；⑤BDD SC-M19-05 快照全集补 mirror-vue。
- 遗留（P2）：BDD 套件仍引用已删 workflow（consumer-kit 门禁暂降级为告警）；例外桶仓（fron-backframe×2）在组口径 private 菜单中被计为"构建侧降级 WARN"语义不准；体积列退役后 dry-run 体积恒 0.0 MB；--plan-only JSON 混在日志行中不便机读；--group 传桶名与 Excel 组名语义差异未在帮助中显式说明。
