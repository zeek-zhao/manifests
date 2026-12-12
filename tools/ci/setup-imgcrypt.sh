#!/usr/bin/env bash
# setup-imgcrypt.sh — CI 一次性供给加密/解密二进制：ctr-enc（imgcrypt v2.0.3 fork）、ctd-decoder、静态 ctr（F-70）
# 产出 $OUT（默认 /tmp/pool-ci-bin）；hosted runner 无预装，随任务在 golang 容器内编译（约 1-2 分钟）；
# containerd daemon 用 runner 自带 docker 的 /run/containerd/containerd.sock。环境变量：OUT、IMGCRYPT_VER(v2.0.3)、CONTAINERD_VER(1.7.27)。
set -euo pipefail
OUT="${OUT:-/tmp/pool-ci-bin}"; IMGCRYPT_VER="${IMGCRYPT_VER:-v2.0.3}"; CONTAINERD_VER="${CONTAINERD_VER:-1.7.27}"
mkdir -p "$OUT" /tmp/imgcrypt-src; cd /tmp/imgcrypt-src
if [ ! -d imgcrypt ]; then git clone --depth 1 --branch "$IMGCRYPT_VER" https://github.com/containerd/imgcrypt.git; fi
cd /tmp/imgcrypt-src/imgcrypt
# v2.0.3 make 目标在 cmd/ go 工作区编译；直接 go build（-buildvcs=false 防 VCS stamp 报错）
docker run --rm -v /tmp/imgcrypt-src:/src -w /src/imgcrypt golang:1.26 sh -c '
  cd cmd && go build -buildvcs=false -o ../bin/ctr-enc ./ctr/ &&
         go build -buildvcs=false -o ../bin/ctd-decoder ./ctd-decoder/'
cp bin/ctr-enc "$OUT/ctr-enc"; cp bin/ctd-decoder "$OUT/ctd-decoder"
if [ ! -x "$OUT/ctr" ]; then
  curl -fsSL "https://github.com/containerd/containerd/releases/download/v${CONTAINERD_VER}/containerd-${CONTAINERD_VER}-linux-amd64.tar.gz" -o /tmp/ctd.tgz
  mkdir -p /tmp/containerd-bin; tar -xzf /tmp/ctd.tgz -C /tmp/containerd-bin; cp /tmp/containerd-bin/bin/ctr "$OUT/ctr"
fi
chmod +x "$OUT/ctr-enc" "$OUT/ctd-decoder" "$OUT/ctr"; "$OUT/ctr-enc" --help >/dev/null
# hosted runner 的 containerd socket 属 root，放开到 runner 用户可连
sudo chmod 666 /run/containerd/containerd.sock 2>/dev/null || true
echo "SETUP_OK $OUT（ctr-enc / ctd-decoder / ctr 就绪）"
