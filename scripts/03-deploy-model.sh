#!/usr/bin/env bash
# 03-deploy-model.sh
#
# 下载并启动 Qwen4-35B-A3B Compact（Strata 自己的量化包），12GB 显存档位。
#
# 关键点（详见 docs/DEPLOY.md 的「参数选择理由」）：
#   --family qwen4-35b-a3b  必须显式给。只写 --model Compact 会被解析成
#                           Mistral 5 Nano NemoChonk 的 Compact（40GB），不是 Qwen4。
#   --ple q4                PLE n-gram 表用 Q4（11.52GB）。q8 是 21.76GB，
#                           在 30GB 内存的机器上会和权重溢出抢内存，不划算。
#   --context 32k           12GB 显存扣掉权重后没有多少余量给 KV cache。
#   --vision cpu            视觉编码器放 CPU，省 0.9GB 显存（<24GB 卡本来就是默认）。
#   --mtp auto              12GB 卡上引擎自己判断要不要开 MTP 投机解码，交给它判断。
#
# 用法：
#   ./03-deploy-model.sh                 # 后台启动，日志 ~/strata-deploy.log
#   FOREGROUND=1 ./03-deploy-model.sh    # 前台启动（会一直占着终端）

set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"
export HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}"

CONTEXT="${CONTEXT:-32k}"
PRESET="${PRESET:-q4-compact-32k}"
LOG="${LOG:-$HOME/strata-deploy.log}"

ARGS=(launch
  --family qwen4-35b-a3b
  --model Compact
  --ple q4
  --context "$CONTEXT"
  --vision cpu
  --mtp auto
  --access local
  --no-tui
  --yes
  --save-preset "$PRESET")

echo "== strata ${ARGS[*]}"

if [ "${FOREGROUND:-0}" = "1" ]; then
  exec strata "${ARGS[@]}"
else
  # setsid + nohup：SSH 断开后下载/启动不中断
  setsid nohup strata "${ARGS[@]}" > "$LOG" 2>&1 &
  echo "== 已后台启动 pid=$!，日志：$LOG"
  echo "== 跟踪进度： tail -f $LOG"
fi
