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

## 精度明细

这一节不是从文档抄的，是直接从服务器上的模型文件头读出来核算的。

### 实际加载的包

```
Qwen4-35B-A3B-Compact.strata   15,262,613,504 B
  format            strata_v1.2
  tier              compact
  geometry          q4_lite
  optimization      v3_antiloop_langdrift_wsp_qat   ← QAT（量化感知训练）版
  source_model      Qwen/Qwen4-35B-A3B-1202
```

即 HuggingFace 上 `Qwen4-35B-A3B-Compact-v3.strata`，本地存成 `Compact.strata`。

模型结构（从 manifest 的 `text_config` 读出，用于反推位宽）：

```
hidden_size 2048 / moe_intermediate_size 512
40 层 × 256 专家，每 token 激活 8 个
30 层 linear_attention + 10 层 full_attention
vocab 248320，head_dim 256
```

### 各部件位宽

| 部件 | 精度 | 说明 |
| --- | --- | --- |
| **MoE 路由专家** | **混合精度 2.19–4.54 bpw**，加权平均 **3.02** | 见下节 |
| 注意力（含 GDN qkv/gate） | Q8_0（8.50 bpw） | 1.04B 参数 / 1.11 GB |
| Token embedding | **BF16**（16 bpw） | 970 MiB，常驻主机内存（`host_ddr5_embed_on_12gb=True`） |
| 输出头 | Q8_0 | 540,344,320 B |
| Hyper-connections | Q8_0 | 0.34B 参数 |
| 线性注意力 / SSM | Q8_0（98%）+ F32（2%） | — |
| 共享专家 | Q8_0 | 0.13B 参数 |
| Router | **F32** | 0.08 GB |
| Norms | **F32** | 44.59 bpw（含块头开销） |
| **PLE n-gram 表** | **IQ4_NL，4.50 bpw** | 20.48B 参数 / 11.52 GB |
| **KV cache** | **int8**（8-bit 整数） | `--kv int8`，32k 共 0.39 GiB |
| **视觉编码器** | **BF16**（无量化） | mmproj 334 张量，F32 仅占字节 1.2% |
| MTP 草稿层 | Q4S 混合精度（同专家方案） | 391 MiB 显存（experts 308 + dense 65） |

### 专家是混合精度，不是统一 4-bit

`Q4S` / `q4_lite` 这个名字容易误解。实际是按 **专家使用频率**分配位宽，共 6 种组合
（256 权重/块，32 字节块头，块大小直接按专家 blob 字节数反推，逐字节吻合）：

| 组合（gate/up + down） | 等效 bpw | 专家数 | 占比 |
| --- | --- | --- | --- |
| S2_K + S2_K | 2.19 | 5,344 | 52.2% |
| S2_K + S3_K | 2.54 | （同上类） | — |
| S2_K + S5_K | 3.21 | 3,424 | 33.4% |
| S3_K + S4_K | 3.54 | （同上类） | — |
| S4_K + S4_K | 4.21 | 1,472 | 14.4% |
| S4_K + S5_K | 4.54 | （同上类） | — |

文件里按 3 个 class 存：class 2（5344 个，最冷门，~2.2–2.5 bpw）、class 1（3424 个，
~3.2–3.5）、class 0（1472 个，最热门，~4.2–4.5）。排序策略写在 manifest 里：
`expert_ordering = STRP_marginal_hit_per_byte`。

每 token 只激活 256 中的 8 个，所以把常用专家留在高位宽、冷门专家压到 2-bit，
是用最少的字节换最少的质量损失。32.2B 专家参数压进 11.34 GiB。

### 整体

| | 参数量 | 体积 | 平均位宽 |
| --- | --- | --- | --- |
| 路由专家 | 32.2 B | 11.34 GiB | 3.02 bpw |
| dense 部分 | 2.83 B | 3.56 GB | 10.10 bpw |
| **权重小计** | **35.0 B** | **15.26 GB** | **≈ 3.49 bpw** |
| PLE 表 | 20.48 B | 11.52 GB | 4.50 bpw |

**准确说法：权重整体约 3.5 bpw，但内部极不均匀**——专家压到 2–5 bit（均值 3.0），
而注意力、输出头、embedding、router、norms 刻意留在 Q8_0 / BF16 / F32；
PLE 表是独立的 IQ4_NL 4.5 bpw。

### 怎么自己核对

```bash
ROOT=~/.local/share/strata/terminal/0.1.93
M=~/.local/share/strata/Strata-data/models/qwen4-35b-a3b

# dense 部分：每个权重组的位宽
$ROOT/python/bin/python3.12 $ROOT/tools/strata_inspect.py "$M/main/compact/Compact.gguf"

# PLE 表
$ROOT/python/bin/python3.12 $ROOT/tools/strata_inspect.py "$M/Qwen4-35B-A3B-PLE-Q4.gguf"

# 专家：读 .strata manifest 和专家目录
cd $ROOT && $ROOT/python/bin/python3.12 - <<'EOF'
import sys; sys.path.insert(0, "tools")
from qwen4_strata_reader import Strata
s = Strata("<path>/Qwen4-35B-A3B-Compact.strata")
print(s.manifest["optimization_version"], s.manifest["geometry"])
print(len(s.dir), "experts")   # 每个 entry 的 [3]=class, [6]=blob 字节数
EOF
```

## 复现

```bash
python3 scripts/04-benchmark.py --base http://127.0.0.1:8080 --model qwen4-35b-a3b-compact
python3 scripts/05-prefill-quality.py
```

两个脚本都只用标准库，服务器上不需要装任何依赖。

## 一句话总结

35B 总参数 / 3B 激活的 MoE，在 **12 GB 显存的消费级卡**上跑到 **~130 tok/s 生成、~4.4k tok/s 预填充**，
代价是 91% 显存被占满、约 6 GiB 专家常驻内存、上下文压到 32k。
