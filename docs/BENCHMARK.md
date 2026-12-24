# 实测数据

所有数字都是在这台机器上真跑出来的，不是估算、不是抄别人的 benchmark。

## 测试环境

| 项 | 值 |
| --- | --- |
| 主机 | Ubuntu 26.04.1 LTS，内核 7.0.0-56-generic |
| CPU | Intel Core i7-14700F（8P + 12E，28 线程） |
| 内存 | 30 GiB（`MemTotal`），7 GiB swap |
| 显卡 | RTX 4070 SUPER，12282 MiB，sm_89 (Ada)，220W |
| 驱动 | NVIDIA 580.196.07，CUDA 13.0 |
| Strata | Terminal 0.2.41（build 0.1.93），引擎 `0.1.93-linux-x86_64-cuda-cuda13` |
| 模型 | `qwen4-35b-a3b-compact`，上下文 32768 |
| 配置 | `--ple q4 --kv int8 --vision cpu --mtp auto`，其余默认 |

## 资源占用

| 指标 | 数值 |
| --- | --- |
| 显存（空闲、模型已加载） | **11159 MiB / 12282 MiB（90.9%）** |
| 显存（推理峰值） | **11241 MiB（91.5%）** |
| 内存 used | 14 GiB / 30 GiB |
| 内存 available（推理期间最低） | 16.4 GiB |
| 磁盘（模型文件） | 27.0 GiB |
| GPU 利用率 / 温度 / 功耗 | 99% / 66 ℃ / 172 W |
| 服务就绪耗时（文件已就位） | ~30 s |

显存是怎么分的（引擎启动日志里的实际分配）：

| 用途 | 占用 |
| --- | --- |
| Expert cache（6064 slots，PROFILE 策略，无淘汰） | 7.00 GiB |
| Native dense 投影 + arena | 1.73 GiB |
| Q4S page-locked 层（5822 experts） | 6.16 GiB **在内存里**，不占显存 |
| KV cache（int8，32k 上下文） | 0.21–0.39 GiB（elastic，16384/32768 cells 在显存） |
| MTP 草稿层 | 391 MiB |
| Vision tower | 0（在 CPU，14 线程） |

## 速度

### Decode（生成速度）

| 场景 | 输出 tokens | 速度 |
| --- | --- | --- |
| 短问答 ×3 | 200 / 200 / 200 | 112.5 / 139.3 / 136.4 tok/s |
| 长生成 | 400 | 118.3 tok/s |
| 代码题 | 181 | 104.0 tok/s |

**稳定区间约 105–140 tok/s**，短输出偏高（首 token 占比小），长输出回落到 ~118 tok/s。

### Prefill（提示词处理速度）

用 `max_tokens=1` 单独分离输入阶段：

| 输入长度 | 耗时 | 速度 |
| --- | --- | --- |
| 1,614 tok | 0.59 s | 2,717 tok/s |
| 6,414 tok | 1.62 s | 3,970 tok/s |
| 12,822 tok | 3.02 s | 4,247 tok/s |
| 22,422 tok | 5.07 s | 4,424 tok/s |

长度越长吞吐越高（批处理摊薄开销），22k 输入约 4.4k tok/s。

## 调优对照实验：CPU expert pool 线程数

引擎启动时给了个警告：

```
strata cpu pool: warning: 16 CPU expert workers are configured, more than this CPU
can use well (the speed stops rising at about 13 workers ...). Recommended: --pool-workers 13
```

于是做了一次 A/B：

| 配置 | 短问答 200 tok | 长生成 400 tok |
| --- | --- | --- |
| 16 workers（引擎默认） | 112.5 / 139.3 / 136.4 | 118.3 tok/s |
| 13 workers（`--set pool-workers=13`） | 110.6 / 136.4 / 129.2 | 119.9 tok/s |

**结论：差异在噪声范围内，不值得改。** 保持默认。这条记在这里，是为了说明"引擎的建议不一定带来收益"，下次别重复试。

## 质量抽查

两题都通过，且默认 `--effort high` 会先思考（`reasoning_content`），思考用英文，回答用中文：

**中文推理**（鸡兔同笼 35 头 94 脚）

```
兔 12 只，鸡 23 只。
算式：兔 =(94 − 2×35)÷(4−2) = 12，鸡 = 35 − 12 = 23。
```
正确。思考过程 92 reasoning tokens。

**代码**（回文判断）

```python
def is_palindrome(s: str) -> bool:
    filtered = [ch.lower() for ch in s if ch.isalnum()]
    return filtered == filtered[::-1]
```
正确且简洁。

## 复现

```bash
python3 scripts/04-benchmark.py --base http://127.0.0.1:8080 --model qwen4-35b-a3b-compact
python3 scripts/05-prefill-quality.py
```

两个脚本都只用标准库，服务器上不需要装任何依赖。

## 一句话总结

35B 总参数 / 3B 激活的 MoE，在 **12 GB 显存的消费级卡**上跑到 **~130 tok/s 生成、~4.4k tok/s 预填充**，
代价是 91% 显存被占满、约 6 GiB 专家常驻内存、上下文压到 32k。
