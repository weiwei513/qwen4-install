#!/usr/bin/env python3
"""05-prefill-quality.py — 单独量 prefill 速度 + 质量抽查

04 里 prefill 和 decode 混在一起算，不准。这里用 max_tokens=1 把输入阶段单独拎出来，
再按上下文长度做几条曲线。最后做两题质量抽查（中文推理 / 代码）。
"""
import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8080"
MODEL = "qwen4-35b-a3b-compact"


def post(payload, timeout=1800):
    req = urllib.request.Request(
        BASE + "/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode()), time.time() - t0


def prefill(target_tokens):
    # 中文约 1 token ≈ 1.4 字，用重复段落逼近目标长度，实际以 usage 为准
    body = "本地部署大模型时，显存决定权重能否常驻，内存决定能溢出多少，量化决定两者之和。" * max(1, target_tokens // 30)
    resp, dt = post({
        "model": MODEL,
        "messages": [{"role": "user", "content": body + "\n\n只回复一个词：好。"}],
        "max_tokens": 1,
        "stream": False,
    })
    u = resp.get("usage") or {}
    pt = u.get("prompt_tokens") or 0
    return pt, dt, pt / dt if dt else 0


print("== prefill 曲线（max_tokens=1，输入阶段净耗时）==")
for tgt in (2000, 8000, 16000, 28000):
    try:
        pt, dt, tps = prefill(tgt)
        print(f"  输入 {pt:>6} tok  {dt:6.2f}s  {tps:8.1f} tok/s")
    except Exception as e:
        print(f"  输入 ~{tgt}: 失败 {e}")

print("\n== 质量抽查 1：中文推理（默认 effort=high，会先思考）==")
resp, dt = post({
    "model": MODEL,
    "messages": [{"role": "user", "content": "一个笼子里有鸡和兔，共 35 个头、94 只脚。鸡兔各几只？只给最终答案和一行算式。"}],
    "max_tokens": 600,
})
m = resp["choices"][0]["message"]
if m.get("reasoning_content"):
    print("  [思考片段]", m["reasoning_content"][:200].replace("\n", " "))
print("  [回答]", (m.get("content") or "")[:400])

print("\n== 质量抽查 2：代码 ==")
resp, dt = post({
    "model": MODEL,
    "messages": [{"role": "user", "content": "写一个 Python 函数，判断一个字符串是否是回文，忽略大小写和非字母数字字符。只给代码。"}],
    "max_tokens": 600,
})
m = resp["choices"][0]["message"]
print("  [回答]", (m.get("content") or "")[:600])
u = resp.get("usage") or {}
print(f"  [速度] {dt:.1f}s out={u.get('completion_tokens')} "
      f"{(u.get('completion_tokens') or 0)/dt:.1f} tok/s")
