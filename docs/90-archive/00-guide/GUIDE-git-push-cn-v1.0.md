# 国内推送 GitHub 加速指南

| 文档属性 | 内容 |
|---|---|
| 编号 | %s |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | {{USER_NAME}} |
| 状态 | 生效中 |

面向在国内网络环境下需要把本仓库推送到 GitHub 的维护者。国内直连 `github.com` 的 HTTPS 推送经常出现 502、连接超时或 `early EOF`；本指南给出两套方案：**立即生效的 git 配置** 与 **一条命令的加速脚本**。

> **适用范围**：本文仅适用于 **push 加速**场景（维护者向 GitHub 推送变更）。pull/还原链路走 HTTPS-only 分发源（见 [repo 下载与同步](GUIDE-repo-download-sync.md) 与 [一键还原](GUIDE-restore-oneclick.md)），与本指南无关。
> 相关：[一键还原使用指南](GUIDE-restore-oneclick.md)。

## 1. 为什么慢 / 为什么会 502

- `https://github.com` 在国内链路上抖动大，大包推送时更容易在 TLS 层被中断（表现为 502、timed out、early EOF）。
- 逐对象推送的 pack 包过大、历史对象过多会放大问题。
- 因此优先走 **SSH over 443**（复用 HTTPS 端口，绕开对 github.com:443 的 HTTP 语义拦截），其次才是调优后的 HTTPS。

## 2. 立即可用的配置（一次性）

### 2.1 SSH over 443（首选）

在 `~/.ssh/config` 加入：

```
Host github.com
  HostName ssh.github.com
  Port 443
  User git
  ServerAliveInterval 30
  ServerAliveCountMax 6
```

然后把远端改为 SSH 形式：

```bash
git remote set-url origin git@github.com:zeek-zhao/manifests.git
# 验证（首次会校验主机指纹）
ssh -T -p 443 git@ssh.github.com
```

> 需要在 GitHub 账户里配置一个可推送的 SSH key；这与还原用的 JWE 私钥是两类凭证，不可混用。

### 2.2 HTTPS 路线必配（不改远端时）

若继续用 HTTPS，做以下调优，能显著减少 502：

```bash
git config --global http.version HTTP/1.1          # 关掉 HTTP/2，规避部分链路的 h2 问题
git config --global http.postBuffer 524288000      # 大缓冲（500MB）
git config --global http.lowSpeedLimit 1000        # 低速判定阈值
git config --global http.lowSpeedTime 60           # 低速持续 60s 才断开
git config --global core.compression 9             # 提高压缩率，减小 pack
```

### 2.3 缩小推送体积

```bash
git gc --aggressive --prune=now                    # 整理历史，减小 pack
git push --porcelain --atomic origin main          # 原子推送，失败不留半截 ref
```

提交很多时可按区间分段推进，避免单次包过大：

```bash
git push origin <中间sha>:refs/heads/main          # 先推进到中间提交
git push origin main                               # 再补完剩余
```

## 3. 一条命令的加速脚本（推荐）

[tools/sync/push_fast.sh](../../tools/sync/push_fast.sh) 把上面所有策略串成一条命令：

```bash
bash tools/sync/push_fast.sh -m "本次提交信息"
```

脚本行为：

1. **自动探测通道**：优先 SSH:443（实测连接），不可用则回退 HTTPS；打印选中的通道与耗时。
2. **自动重试**：推送失败（502 / timeout / early EOF）指数退避重试 3 次（2/4/8 秒）。
3. **自动降级**：git 通道重试仍失败 → 改用 GitHub REST API 逐文件直传（Trees API：blob → tree → commit → 更新 ref，并发 6~8，逐文件校验 sha）。
4. **不打印令牌**：token 只经环境变量传递，日志中脱敏。
5. **落日志**：运行日志按需由调用方重定向到仓库外的本地目录保存；脚本不在仓库内生成日志文件。
6. **推送后校验**：`git fetch` + `git status` 确认本地与远端 tree 一致。

需要设置 `GITHUB_TOKEN`（经环境变量注入；令牌明文只存仓库外的本地密钥文件，路径由使用者的本地密钥管理约定决定）；脚本不会把 token 写进任何文件或日志。

## 4. 仍慢时的兜底

- **控制仓库体积**：大文件不进 git，改走 Release 附件或对象存储；确有需要再上 `git lfs`。
- **只读镜像备份**：Gitee 私有镜像仓可作备份，但不作为主链，避免双写漂移。
- **构建产物不本地推**：18 个桶的镜像由 CI 产出，本地只推源码。

---

## 变更记录

| 版本 | 日期 | 变更说明 | 编制 |
|---|---|---|---|
| v1.0 | 2026-12-08 | 初始基线化：补 ISO 文档头与变更记录；口径对齐现行配置与活跃分支约定（B23 清理批次） | AI Agent (zeek.zhao) |
