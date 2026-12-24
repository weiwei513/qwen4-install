#!/usr/bin/env bash
# 02-install-strata.sh
#
# 安装 Strata 终端版（terminal），并写好国内网络需要的镜像变量。
#
# Strata 的安装器只做三件事：识别显卡型号 -> 下载匹配的 terminal 归档并校验 SHA-256
# -> 解包到 ~/.local/share/strata/terminal/<ver>，再在 ~/.local/bin 放一个 strata 软链。
# 引擎和模型都不在安装包里，是第一次 strata launch 时才下载的。

set -euo pipefail

cd "$HOME"

echo "== 下载官方安装脚本"
curl -fsSL --connect-timeout 15 --max-time 120 \
  https://github.com/Niko1221/Strata/releases/latest/download/install.sh -o install.sh

echo "== 执行安装（无需 root，全部落在用户目录）"
sh install.sh

echo "== 校验"
export PATH="$HOME/.local/bin:$PATH"
strata --version

cat <<'EOF'

== 写入手动部署用的环境变量（可放进 ~/.bashrc）
   export PATH="$HOME/.local/bin:$PATH"
   # 中国大陆直连 huggingface.co 会超时；Strata 认 HF_ENDPOINT（issue #495）
   export HF_ENDPOINT=https://hf-mirror.com
EOF
