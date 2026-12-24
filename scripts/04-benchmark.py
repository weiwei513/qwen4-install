#!/usr/bin/env python3
"""04-benchmark.py — 真实推理验证 + 实测速度采集

只用标准库，避免在服务器上装依赖。同时采样 nvidia-smi 和 free，记录推理过程中的
显存/内存峰值。

用法:
    python3 04-benchmark.py --base http://127.0.0.1:8080 --model <模型名>

输出:
    人类可读报告 + 一行 JSON 摘要（便于存档到 docs/BENCHMARK.md）
"""

import argparse
import json
import os
import re
import statistics
import subprocess
import threading
import time
import urllib.request

STOP = threading.Event()
SAMPLES = []
AUTH = {}  # 服务端开启 --api-key 时由 main() 填充


def sample_mem():
    """每 0.5s 采一次显存/内存，直到 STOP。"""
    while not STOP.is_set():
        row = {"t": time.time()}
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5).stdout.strip()
            used, util = [x.strip() for x in out.split(",")[:2]]
            row["vram_mib"] = int(used)
            row["gpu_util"] = int(util)
        except Exception:
            pass
        try:
            for line in open("/proc/meminfo"):
                if line.startswith("MemAvailable:"):
                    row["mem_avail_gib"] = round(int(line.split()[1]) / 1024 / 1024, 1)
        except Exception:
            pass
        SAMPLES.append(row)
        STOP.wait(0.5)


def post(base, path, payload, timeout=1800):
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **AUTH},
        method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def get(base, path, timeout=30):
    req = urllib.request.Request(base.rstrip("/") + path, headers=AUTH)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode()


def one_run(base, model, prompt, max_tokens, tag):
    """一次非流式请求，返回 (秒, 输入token, 输出token)。"""
    t0 = time.time()
    resp = post(base, "/v1/chat/completions", {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "stream": False,
    })
    dt = time.time() - t0
    u = resp.get("usage") or {}
    return dt, u.get("prompt_tokens"), u.get("completion_tokens"), resp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8080")
    ap.add_argument("--model", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--api-key", default=os.environ.get("STRATA_API_KEY"),
                    help="服务端开了 --api-key 时必填；也可用环境变量 STRATA_API_KEY")
    args = ap.parse_args()

    global AUTH
    if args.api_key:
        AUTH = {"Authorization": f"Bearer {args.api_key}"}

    print("== /health ==")
    print(get(args.base, "/health")[:400])
    print("== /v1/models ==")
    print(get(args.base, "/v1/models")[:400])

    th = threading.Thread(target=sample_mem, daemon=True)
    th.start()
    time.sleep(2)

    results = []

    # 1) 短问答：看 decode 速度
    for i in range(args.runs):
        dt, pt, ct, resp = one_run(
            args.base, args.model,
            "用一句话解释什么是混合专家模型（MoE）。", 200, "short")
        tps = (ct or 0) / dt if dt else 0
        txt = (resp.get("choices") or [{}])[0].get("message", {}).get("content", "")[:80]
        print(f"[短问答 {i+1}] {dt:.1f}s  in={pt} out={ct}  {tps:.2f} tok/s  | {txt!r}")
        results.append({"kind": "short", "sec": round(dt, 2), "in": pt, "out": ct,
                        "tok_s": round(tps, 2)})

    # 2) 长生成：232 token 以上，看稳态 decode
    dt, pt, ct, _ = one_run(
        args.base, args.model,
        "写一段 300 字左右的说明文，介绍本地部署大模型的显存、内存与量化之间的关系。", 400, "long")
    print(f"[长生成] {dt:.1f}s  in={pt} out={ct}  {(ct or 0)/dt:.2f} tok/s")
    results.append({"kind": "long", "sec": round(dt, 2), "in": pt, "out": ct,
                    "tok_s": round((ct or 0) / dt, 2)})

    # 3) 长上下文 prefill：约 4k token 输入
    filler = "以下是一段用于测试预填充速度的无关文本。" * 220
    prompt = filler + "\n\n请用三个要点总结上面这段话在说什么。"
    dt, pt, ct, _ = one_run(args.base, args.model, prompt, 120, "prefill")
    print(f"[长输入] {dt:.1f}s  in={pt} out={ct}  prefill≈{(pt or 0)/dt:.2f} tok/s")
    results.append({"kind": "prefill", "sec": round(dt, 2), "in": pt, "out": ct,
                    "tok_s": round((pt or 0) / dt, 2)})

    STOP.set()
    th.join(timeout=3)

    vram = [s["vram_mib"] for s in SAMPLES if "vram_mib" in s]
    mem = [s["mem_avail_gib"] for s in SAMPLES if "mem_avail_gib" in s]
    summary = {
        "model": args.model,
        "results": results,
        "vram_peak_mib": max(vram) if vram else None,
        "vram_min_mib": min(vram) if vram else None,
        "mem_available_min_gib": min(mem) if mem else None,
        "samples": len(SAMPLES),
    }
    print("\n== 汇总 ==")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("\n== 其它 ==")
    try:
        print(subprocess.run(["nvidia-smi"], capture_output=True, text=True,
                             timeout=10).stdout)
    except Exception as e:
        print(e)


if __name__ == "__main__":
    main()
