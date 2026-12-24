# qwen4-install

在 **32 GB 内存 + RTX 4070 SUPER 12 GB** 的机器上，用 [Strata](https://github.com/Niko1221/Strata)
框架部署 **Qwen4-35B-A3B Compact** 的完整实录：能跑、跑得动、数据是真的。

## 结果先看

| 指标 | 实测值 |
| --- | --- |
| 生成速度 | **105 – 140 tok/s**（长输出稳定 ~118 tok/s） |
| 预填充速度 | 1.6k 输入 2.7k tok/s → 22k 输入 **4.4k tok/s** |
| 显存占用 | **11241 / 12282 MiB（91.5%）** |
| 内存占用 | 14 / 30 GiB，推理期间 available 最低 16.4 GiB |
| 上下文 | 32768 |
| 磁盘 | 27.0 GiB 模型文件 |
| 质量抽查 | 鸡兔同笼 ✓、回文代码 ✓ |

35B 总参数、3B 激活的 MoE，在 12 GB 消费级卡上跑到这个速度，靠的是 Strata 的
"显存 + 内存 + SSD 三级分层"和 7 GiB 的 expert cache。

## 这套配置的核心决策

| 参数 | 取值 | 为什么 |
| --- | --- | --- |
| `--family` | `qwen4-35b-a3b` | **必填**。不写会被解析成 Mistral 同名的 Compact（40 GB） |
| `--model` | `Compact` | 唯一能塞进 12 GiB 的包体（15.26 GB 权重） |
| `--ple` | `q4` | q8 是 21.76 GB，30 GB 内存扛不住，必须锁 q4 |
| `--context` | `32k` | 权重都装不满 12 GB，KV 没多少余量 |
| `--vision` | `cpu` | 省 0.89 GB 显存 |
| `--mtp` | `auto` | 交给引擎判断（实际它开了，占 391 MiB） |
| `--kv` | `int8` | 默认，32k 上下文只占 0.39 GiB |

## 硬件与软件栈

```
Ubuntu 26.04.1 LTS / 内核 7.0.0-56-generic
Intel Core i7-14700F (28 threads)
30 GiB RAM + 7 GiB swap | 98 GB disk
NVIDIA GeForce RTX 4070 SUPER 12282 MiB (AD104, sm_89, Ada)
NVIDIA driver 580.196.07 / CUDA 13.0
Strata Terminal 0.2.41 (build 0.1.93, engine cuda13)
```

## 怎么复现

```bash
# 1. 装驱动（SecureBoot 开着也能装，走 Canonical 签名模块）
sudo ./scripts/01-install-driver.sh
sudo systemctl reboot

# 2. 装 Strata 终端版
./scripts/02-install-strata.sh

# 3. 部署模型（28.1 GB 下载，约 30 分钟，支持断点续传）
export HF_ENDPOINT=https://hf-mirror.com     # 国内网络必需
./scripts/03-deploy-model.sh

# 4. 真实推理验证 + 采数据
python3 scripts/04-benchmark.py --base http://127.0.0.1:8080 --model qwen4-35b-a3b-compact
python3 scripts/05-prefill-quality.py
```

参数都集中在 [configs/launch.env](configs/launch.env)，改完 `source` 一下就行。

## 文档

| 文档 | 内容 |
| --- | --- |
| [docs/DEPLOY.md](docs/DEPLOY.md) | 逐步部署实录，含每个参数的取舍理由 |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | **日常运维手册**：启停/重启/改参数/key 管理，照抄即可 |
| [docs/PITFALLS.md](docs/PITFALLS.md) | **11 个坑**的现象/原因/解决，移植前必读 |
| [docs/BENCHMARK.md](docs/BENCHMARK.md) | 实测数据、显存拆解、A/B 调优实验 |

## 最少要记住的三件事

1. **先 `--plan` 再下模型。** `--model Compact` 不加 `--family` 会拿到 40 GB 的 Mistral，
   下完才发现就白费了。
2. **SecureBoot 开着别用 dkms。** 用 `linux-modules-nvidia-<ver>-$(uname -r)`，
   装完用 `modinfo -n nvidia` 确认路径在 `kernel/nvidia-<ver>/` 而不是 `updates/dkms/`。
3. **`strata launch` 退出码 0 不代表能用。** 必须真的发一次 `/v1/chat/completions`。

## 目录结构

```
qwen4-install/
├── README.md
├── configs/
│   └── launch.env              # 全部部署参数（无敏感信息）
├── docs/
│   ├── DEPLOY.md               # 部署实录
│   ├── PITFALLS.md             # 踩坑记录
│   └── BENCHMARK.md            # 实测数据
└── scripts/
    ├── 01-install-driver.sh    # NVIDIA 驱动（SecureBoot 兼容）
    ├── 02-install-strata.sh    # Strata 终端版
    ├── 03-deploy-model.sh      # 下载 + 启动模型
    ├── 04-benchmark.py         # 速度 + 资源占用
    └── 05-prefill-quality.py   # prefill 曲线 + 质量抽查
```

## 许可与来源

- Strata 框架：MIT，[Niko1221/Strata](https://github.com/Niko1221/Strata)
- Qwen4-35B-A3B 基础模型：Apache 2.0，[Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)
- Compact/Balanced/Ultra 量化包：Strata 自制，[strata-engine/Qwen4-35B-A3B-Strata](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata)

本仓库只放脚本、配置和文档，不含任何模型权重。
