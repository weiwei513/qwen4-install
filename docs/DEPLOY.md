# 部署实录：在 32GB 内存 + RTX 4070 SUPER 12GB 上跑 Qwen4-35B-A3B Compact

本文记录一次完整的、真实跑通的部署过程。所有命令都可以照抄，所有"为什么这么选"都写在参数旁边。

- 时间：2026-12-24
- 机器：`server2`，Ubuntu 26.04.1 LTS，内核 7.0.0-56-generic
- CPU：Intel Core i7-14700F（28 线程）
- 内存：30 GiB 可用（另有 7 GiB swap）
- 显卡：NVIDIA GeForce RTX 4070 SUPER，12282 MiB 显存（AD104 / sm_89 / Ada）
- 磁盘：98 GB，部署前可用 84 GB
- 软件：Strata Terminal 0.2.41（terminal build 0.1.93），NVIDIA 驱动 580.196.07，CUDA 13.0

---

## 0. 先确认这两个东西真的存在

在动手之前必须先核实，否则很可能在做一件不存在的事。

| 名称 | 结论 | 证据 |
| --- | --- | --- |
| Strata 框架 | 存在。`Niko1221/Strata`，MIT 许可，当时最新 0.2.41 | [GitHub 仓库](https://github.com/Niko1221/Strata)、release 页 |
| Qwen4-35B-A3B | 存在。Qwen4 系列首个开源模型，Apache 2.0，35B 总参数 / 3B 激活的 MoE | [HuggingFace 权重](https://huggingface.co/Qwen/Qwen4-35B-A3B) |
| Qwen4-35B-A3B **Compact** | 存在，是 **Strata 自己的量化包**（不是 Qwen 官方发布的名字） | [strata-engine/Qwen4-35B-A3B-Strata](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata) |

三个包体对应不同显存档位，官方给的表是：

| 包体 | 权重体积 | 目标显存 |
| --- | --- | --- |
| **Compact** | 15.26 GB | 12 GiB 卡 |
| Balanced | 24.87 GB | 24 GiB 卡 |
| Ultra | 28.08 GB | 32 GiB 卡 |

> 注意：README 上写的 "Compact 11.49 GB" 是**旧版 v2 文件**的体积。0.2.41 钉的是
> v3（QAT，2026-12-10）文件，15.26 GB。仓库里 `Qwen4-35B-A3B-Compact.strata` 和
> `Qwen4-35B-A3B-Compact-v3.strata` 是同一份东西的两个名字。

---

## 1. 摸清机器真实状态

不要相信"配置单"。这台机器报的是 RTX 4070 SUPER，但实际上：

```bash
nvidia-smi
# bash: nvidia-smi: command not found
lspci | grep -i nvidia
# 01:00.0 VGA compatible controller: NVIDIA Corporation AD104 [GeForce RTX 4070 SUPER] (rev a1)
lshw -C display | grep driver
# configuration: driver=nouveau
```

**显卡在，但没装驱动，跑的是 nouveau 开源驱动。** 这一步如果不查，后面 Strata 会报"找不到可用引擎"。

顺带记录：

```bash
free -g          # total 30, available 29
df -h /          # 98G, 82G avail
nproc            # 28
mokutil --sb-state   # SecureBoot enabled   ← 关键，见「坑 2」
```

---

## 2. 装驱动（SecureBoot 开着，这一步有讲究）

详细原因见 [PITFALLS.md 坑 2](PITFALLS.md)。结论是**必须用 Canonical 已签名的预编译内核模块**，不能让它 dkms 现场编译。

```bash
# 确认当前内核有对应的签名模块包
apt-cache search '^linux-modules-nvidia-580' | grep "$(uname -r)"
# linux-modules-nvidia-580-7.0.0-56-generic

sudo apt-get install -y --no-install-recommends \
  linux-modules-nvidia-580-$(uname -r) \
  nvidia-driver-580

# 校验：模块路径必须在 kernel/nvidia-580/ 下，而不是 updates/dkms
modinfo -n nvidia
# /lib/modules/7.0.0-56-generic/kernel/nvidia-580/nvidia.ko   ✓

modinfo nvidia | grep signer
# signer:  Canonical Ltd. Kernel Module Signing                   ✓
```

然后重启（nouveau 占着显卡，热切换容易失败）：

```bash
sudo systemctl reboot
```

重启后：

```bash
nvidia-smi
# NVIDIA-SMI 580.196.07   Driver Version: 580.196.07   CUDA Version: 13.0
# NVIDIA GeForce RTX 4070 ...  12282MiB
lsmod | grep nouveau     # 空，nouveau 已不再加载
```

脚本：[scripts/01-install-driver.sh](../scripts/01-install-driver.sh)

---

## 3. 装 Strata 终端版

```bash
curl -fsSL --connect-timeout 15 --max-time 120 \
  https://github.com/Niko1221/Strata/releases/latest/download/install.sh -o install.sh
sh install.sh
```

安装器会自己认出显卡（`graphics: NVIDIA GeForce RTX 4070 SUPER`），下载 92 MB 的 terminal 包，校验 SHA-256 和签名，解到 `~/.local/share/strata/terminal/<ver>`，并在 `~/.local/bin` 建软链。**不需要 root。**

```bash
export PATH="$HOME/.local/bin:$PATH"
strata --version
# strata 0.2.41 (build 0.1.93; python 3.12.15 ...)
```

脚本：[scripts/02-install-strata.sh](../scripts/02-install-strata.sh)

---

## 4. 国内网络：让 Strata 走 HF 镜像

这台机器 `huggingface.co` 直连**超时**（`curl` 120s 无响应）。Strata 源码里认 `HF_ENDPOINT`（代码注释里明确写了 mirror，issue #495）：

```bash
export HF_ENDPOINT=https://hf-mirror.com
```

实测现象：它会在下载前"探测"镜像，日志里出现

```
Waiting for hf-mirror.com to answer (5 s so far)
... (35 s so far)
Downloading the model files: 0.3 of 16.2 GB
```

**约 35 秒的等待是正常的，不是卡死**，别急着 Ctrl-C。

另外 Strata 自带三个下载源（huggingface.co、modelscope.cn、modelscope.ai），会自己测速挑最快的。所以即使不设 `HF_ENDPOINT`，它也可能自动落到 ModelScope 上；显式设镜像更确定。

---

## 5. 先 `--plan`，再真下

`--plan` 只预演、不下载，能提前发现包体解析错误（这里就踩到坑了，见 [PITFALLS.md 坑 5](PITFALLS.md)）：

```bash
strata launch --family qwen4-35b-a3b --model Compact --context 32k --plan --output json
```

正确输出应该是：

```
"model": {"title": "Qwen Qwen4-35B-A3B Compact", "family": "qwen4-35b-a3b", "model": "Compact"}
"download": {"gb": 28.1, ...}
```

如果看到的是 `Mistral 5 Nano NemoChonk-Nano-95B-A7B Compact`，说明 `--family` 没生效，快停下。

---

## 6. 正式部署

```bash
export PATH="$HOME/.local/bin:$PATH"
export HF_ENDPOINT=https://hf-mirror.com

setsid nohup strata launch \
  --family qwen4-35b-a3b \
  --model Compact \
  --ple q4 \
  --context 32k \
  --vision cpu \
  --mtp auto \
  --access local \
  --no-tui --yes \
  --save-preset q4-compact-32k \
  > ~/strata-deploy.log 2>&1 &
```

`setsid nohup` 是必须的：这个命令会同步阻塞整个下载 + 启动过程（本次约 30 分钟），SSH 一断就前功尽弃。中断了也不要紧，重跑会从断点续传。

### 实际下载了什么

| 文件 | 体积 | 作用 |
| --- | --- | --- |
| `Qwen4-35B-A3B-Compact.strata` | 15.26 GB | MoE 权重（v3 QAT 量化） |
| `Qwen4-35B-A3B-PLE-Q4.gguf` | 11.52 GB | PLE n-gram 表，`--ple q4` 指定 |
| `Qwen4-35B-A3B-Vision.strata` | 0.89 GB | 视觉编码器 |
| `Qwen4-35B-A3B-MTP.strata` | 0.38 GB | MTP 投机解码草稿层 |
| tokenizer/* | ~10 MB | 分词器 |
| **合计** | **≈ 28.1 GB** | 另有引擎 648 MB（单独下载） |

全部落在 `~/.local/share/strata/Strata-data/models/qwen4-35b-a3b/`。

---

## 7. 参数选择理由（针对 32GB 内存 + 12GB 显存）

这是整件事的核心。逐个说：

### `--family qwen4-35b-a3b`（必填）
同名的 `Compact` 在 Mistral NemoChonk 家族里也存在，且是 40 GB。不显式指定就会拿错模型。**这是最容易踩、也最贵的一个坑**——40GB 下完才发现跑不起来。

### `--model Compact`
唯一能放进 12 GiB 的包体。但它并不真的"装得下"：15.26 GB 权重 > 12 GB 显存，必有约 3 GB 溢出到内存。Strata 的设计就是"显存 + 内存自动分层"，能跑，代价是速度。

### `--ple q4`（而不是 q8）
PLE 表是常驻内存的 n-gram 数据：
- `q4` = 11.52 GB
- `q8` = 21.76 GB（更精确，Strata 在内存够时会自动选它）

在 30 GiB 内存的机器上，q8 会让"PLE 表 + 权重溢出部分"超过 25 GB，加上系统和其他进程，非常容易触发 swap 甚至 OOM。**必须显式锁 q4**，否则它可能"自作聪明"给你选 q8。

### `--context 32k`
12 GB 显存扣掉溢出后的权重、MTP、KV cache 之后余量很少。32k 是能稳住的起点。要更长上下文，优先降 `--kv q4_0`（KV 内存减半）再往上试。

### `--vision cpu`
Vision 分片 0.89 GB。把它放 CPU，显存全留给权重和 KV。Strata 对 <24 GB 的卡默认就是这个选择，显式写出来是为了让配置自解释。

### `--mtp auto`
MTP 是 0.38 GB 的投机解码草稿层，理论上能提高 decode 速度。但 `--help` 明确写了 **"not on a card of 12 GB or less"**——12 GB 及以下的卡默认不启用，因为没有余量。交给 `auto` 让引擎启动时自己判断。

### `--access local`
默认只监听 `127.0.0.1:8080`。要给局域网/别的机器用，改 `--access lan` 并**必须**配 `--api-key`。

---

## 8. 验证服务

```bash
strata launch --status
curl -fsS http://127.0.0.1:8080/health
curl -fsS http://127.0.0.1:8080/v1/models
```

**注意：`strata launch` 退出码为 0 不代表模型跑起来了。** 官方文档明确说：引擎不可用时，launch 可能在"下载完成"后就结束，此时状态是"已下载"，不是"已安装并验证"。必须真的发一次推理请求。

真实推理验证用 [scripts/04-benchmark.py](../scripts/04-benchmark.py)，实测数据见 [BENCHMARK.md](BENCHMARK.md)。

---

## 9. 迁移到另一台机器

```bash
# 1) 装驱动（按目标机的内核版本调整）
sudo ./scripts/01-install-driver.sh

# 2) 装 Strata
./scripts/02-install-strata.sh

# 3) 部署模型
export HF_ENDPOINT=https://hf-mirror.com
./scripts/03-deploy-model.sh

# 4) 验证
python3 scripts/04-benchmark.py \
  --base http://127.0.0.1:8080 \
  --model "$(curl -s http://127.0.0.1:8080/v1/models | python3 -c 'import json,sys;print(json.load(sys.stdin)["data"][0]["id"])')"
```

模型文件在 `~/.local/share/strata/Strata-data/models/qwen4-35b-a3b/`，整目录拷过去
再用 `--model-path` 指向它，可以完全跳过 28 GB 下载。Strata 会校验 size 和 SHA-256，
文件名对上但内容不对是认不出来的——所以要么整目录拷，要么重下。
