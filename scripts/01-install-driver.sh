#!/usr/bin/env bash
# 01-install-driver.sh
#
# 在 Ubuntu + SecureBoot 环境下安装 NVIDIA 驱动，用于 RTX 4070 SUPER (Ada / AD104)。
#
# 设计要点（为什么这样做，见 docs/PITFALLS.md 的「坑 2」「坑 3」）：
#   1. 走「Canonical 已签名预编译内核模块」路线（linux-modules-nvidia-<ver>-$(uname -r)），
#      而不是让它去 dkms 现场编译。SecureBoot 开启时，dkms 编译出的模块没有签名，
#      会被内核拒绝加载，表现为 nvidia-smi 报 "No devices were found"。
#   2. 内核模块路径必须落在 /lib/modules/$(uname -r)/kernel/nvidia-<ver>/，
#      不能是 updates/dkms/。脚本最后会用 modinfo -n 校验这一点。
#
# 用法：
#   sudo ./01-install-driver.sh            # 默认 580 分支
#   sudo DRIVER=580 ./01-install-driver.sh

set -euo pipefail

DRIVER="${DRIVER:-580}"
KREL="$(uname -r)"
MODPKG="linux-modules-nvidia-${DRIVER}-${KREL}"
DRVPKG="nvidia-driver-${DRIVER}"

echo "== 内核: ${KREL}"
echo "== 驱动分支: ${DRIVER}"

if ! apt-cache show "${MODPKG}" >/dev/null 2>&1; then
  echo "!! 仓库里没有 ${MODPKG}。" >&2
  echo "   说明该内核版本没有官方签名模块包。可选：" >&2
  echo "   - 升级/降级内核到有签名模块包的版本（apt-cache search '^linux-modules-nvidia-${DRIVER}'）" >&2
  echo "   - 或关闭 SecureBoot 后走 dkms 编译" >&2
  exit 1
fi

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  "${MODPKG}" "${DRVPKG}"

echo "== 校验模块解析路径（必须是 .../kernel/nvidia-${DRIVER}/，不能是 updates/dkms）"
modinfo -n nvidia

echo "== 校验签名者（应为 Canonical Ltd. Kernel Module Signing）"
modinfo nvidia | grep -E '^(version|signer)'

echo
echo "== 驱动已装。需要重启才能加载内核模块（nouveau 正占用显卡）："
echo "   sudo systemctl reboot"
echo "   重启后验证：nvidia-smi && modinfo nvidia | grep signer"
