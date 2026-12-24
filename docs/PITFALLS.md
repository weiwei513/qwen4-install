# 踩坑记录

按踩到的顺序记。每条都写清楚**现象 → 原因 → 解决**，下次直接跳到解决办法。

---

## 坑 1：显卡在，但 `nvidia-smi` 不存在

**现象**

```
$ nvidia-smi
bash: nvidia-smi: command not found
```

但 `lspci` 能看到卡：

```
01:00.0 VGA compatible controller: NVIDIA Corporation AD104 [GeForce RTX 4070 SUPER]
```

**原因**

机器上根本没装 NVIDIA 驱动，显卡被内核的 `nouveau` 开源驱动接管（`lshw -C display` 里
`driver=nouveau`）。novaue 只能显示，不能算 CUDA。

**解决**

装官方驱动，见坑 2。判断依据：

```bash
ls -l /dev/nvidia*        # 没有设备节点 = 驱动没加载
lsmod | grep nvidia       # 空
lshw -C display | grep driver   # driver=nouveau
```

> 教训：拿到机器先跑 `nvidia-smi`，不要相信配置单。这一步不查，后面 Strata 会
> 报"没有可用引擎"，而报错信息不会告诉你根因是驱动。

---

## 坑 2：SecureBoot 开着，dkms 编译出来的模块加载不了

**现象**

`apt install nvidia-driver-580` 会连带装 `nvidia-dkms-580`，现场编译内核模块。
编译能成功，但 SecureBoot 开启时，**没有签名的内核模块会被内核直接拒绝加载**：

```
modprobe: ERROR: could not insert 'nvidia': Key was rejected by service
```

`nvidia-smi` 于是报 `No devices were found`。而安装过程本身"成功"，非常容易误判。

**原因**

SecureBoot 只允许加载由受信任密钥（主板 MOK 或发行版密钥）签名的内核模块。
本地 dkms 编译的模块没有签名。

**解决**

**不要走 dkms，走 Canonical 的已签名预编译模块。** Ubuntu 为每个受支持的内核都发布了
`linux-modules-nvidia-<ver>-<内核版本>`，里面是签好名的 `.ko`：

```bash
apt-cache search '^linux-modules-nvidia-580' | grep "$(uname -r)"
# linux-modules-nvidia-580-7.0.0-56-generic

sudo apt-get install -y --no-install-recommends \
  linux-modules-nvidia-580-$(uname -r) \
  nvidia-driver-580
```

装完必须验证**模块解析路径**，这是关键：

```bash
modinfo -n nvidia
# 对：/lib/modules/7.0.0-56-generic/kernel/nvidia-580/nvidia.ko
# 错：/lib/modules/7.0.0-56-generic/updates/dkms/nvidia.ko   ← 这个是未签名的

modinfo nvidia | grep signer
# signer:  Canonical Ltd. Kernel Module Signing
```

`depmod` 优先选 `updates/dkms/`。如果两个都存在且解析错了，删掉 dkms 那份：
`sudo dkms remove nvidia/580.196.07 --all`。

**为什么不用别的方法**

| 方案 | 为什么不选 |
| --- | --- |
| MOK 签名（`mokutil --import`） | 需要重启时在物理终端交互确认，远程做不了 |
| 关掉 SecureBoot | 需要进 BIOS，远程做不了 |
| 换开源 `-open` 模块 | 同样要签名，问题一样；除非仓库里没有闭源的签名包 |

**装完必须重启**。nouveau 正占着显卡，热卸载容易失败：

```bash
sudo systemctl reboot
```

重启后 `lsmod | grep nouveau` 应该为空。

---

## 坑 3：`reboot`、`systemctl reboot` 都报 "command not found" / "Unknown command verb"

**现象**

```
sudo: 'reboot': command not found
sudo: '/usr/sbin/reboot': command not found
Unknown command verb 'reboot
', did you mean 'reboot'?
```

**原因**

这是**本地自动化工具的问题，不是服务器的问题**。用 PowerShell 把脚本管道给
`plink "bash -s"` 时，行尾的换行被拼进了参数，`reboot\n` 变成了一个非法动词。

**解决**

传远端脚本时用 base64，彻底避开引号和换行：

```powershell
$b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($script))
plink ... "echo $b64 | base64 -d | bash"
```

或者远端先 `tr -d '\r'`（Windows 写的脚本是 CRLF，bash 会报 `$'\r': command not found`）。

> 这条留着是因为它浪费了时间，且和 Strata 无关，任何 Windows → Linux 的远程自动化都会撞。

---

## 坑 4：`huggingface.co` 直连超时，模型下不动

**现象**

```
curl https://huggingface.co/   → 12 秒超时（000）
curl https://hf-mirror.com/    → 200
```

**原因**

网络到 HuggingFace 不可达。

**解决**

Strata 认 `HF_ENDPOINT`（源码注释里明确支持 mirror，issue #495）：

```bash
export HF_ENDPOINT=https://hf-mirror.com
```

**注意一个容易误判的现象**：设置镜像后，下载不是立刻开始，日志会先等：

```
Waiting for hf-mirror.com to answer (5 s so far)
Waiting for hf-mirror.com to answer (15 s so far)
...
Waiting for hf-mirror.com to answer (35 s so far)
Downloading the model files: 0.3 of 16.2 GB
```

**约 35 秒的等待是正常的探测过程，不是卡死。** 我一开始以为挂了，差点 Ctrl-C。

另外 Strata 内置三个源（huggingface.co / modelscope.cn / modelscope.ai），会自动测速挑最快的。
所以即使不设 `HF_ENDPOINT` 也可能落到 ModelScope；显式设置更可控。

---

## 坑 5（最贵的一个）：`--model Compact` 不指定家族，会拿到别的模型

**现象**

```bash
strata launch --model Compact --context 32k --plan --output json
```

输出里赫然写着：

```json
"model": {"title": "Mistral 5 Nano NemoChonk-Nano-95B-A7B Compact",
          "family": "nemochonk", "model_gb": 40.0},
"download": {"gb": 39.9, ...}
```

**原因**

`Compact` 这个包体名在**多个家族里都存在**：Qwen4 有，Mistral NemoChonk 也有（40 GB）。
不指定 `--family` 时，解析器选了 NemoChonk。

**解决**

必须显式给家族：

```bash
strata launch --family qwen4-35b-a3b --model Compact ...
```

家族名不是猜的，从安装目录里读出来的：

```bash
grep -E '^FAMILY' ~/.local/share/strata/terminal/*/strata_control/qwen4_family.py
# FAMILY = "qwen4-35b-a3b"
```

**教训：一定先 `--plan` 再真下。** 40 GB 下完才发现跑不起来，是最浪费时间的失败方式。
`--plan` 不下载、不改任何东西，几秒钟就能暴露这类错误。检查点：

- `model.title` 是不是 `Qwen Qwen4-35B-A3B Compact`
- `model.family` 是不是 `qwen4-35b-a3b`
- `download.gb` 是不是 ~28 GB（不是 40 GB）

---

## 坑 6：README 说 Compact 是 11.49 GB，实际要下 28.1 GB

**现象**

HuggingFace 模型卡上写 `Strata Compact | 11.49 GB | 12 GiB graphics card`，
但 `--plan` 报 `download: 28.1 GB`。

**原因**

`11.49 GB` 只是**权重文件**的体积，而且是旧的 **v2** 文件。完整下载集是：

| 文件 | 体积 |
| --- | --- |
| `Qwen4-35B-A3B-Compact.strata`（v3，QAT，2026-12-10） | 15.26 GB |
| `Qwen4-35B-A3B-PLE-Q4.gguf` | 11.52 GB |
| `Qwen4-35B-A3B-Vision.strata` | 0.89 GB |
| `Qwen4-35B-A3B-MTP.strata` | 0.38 GB |
| **合计** | **≈ 28.1 GB** |

仓库里 `Compact.strata`（11.49 GB，v2）和 `Compact-v3.strata`（15.26 GB）并存，
0.2.41 钉的是 v3。PLE 表是**独立的 n-gram 表**，不能省。

**解决**

按 28.1 GB 准备磁盘。本次下载耗时约 30 分钟，速度 15–21 MB/s。
中断不要紧，重跑会断点续传（`*.part` + `.part.chunks`）。

---

## 坑 7：PLE 表默认会选 q8，把 30GB 内存吃穿

**现象**

`--help` 里写着：

> `--ple q4|q8|default|bf16` … q4 (11.5 GB) is the default; q8 (21.8 GB) is more exact
> **and is chosen by itself when the RAM holds it.**

**原因**

PLE 表常驻内存。q8 是 21.76 GB，加上权重溢出到内存的约 3 GB，在 30 GiB 的机器上
会把内存用到 25 GB 以上，很容易触发 swap（只有 7 GiB）甚至 OOM。

**解决**

显式锁死 q4：

```bash
--ple q4
```

不要依赖 "default"，它看内存自己决定。

---

## 坑 8：`--help` 说 12GB 卡不开 MTP，实际开了

**现象**

`--mtp` 的帮助文本说：

> Ling-3.2-Air and Qwen4-35B-A3B: its MTP sidecar … is auto by default:
> … **not on a card of 12 GB or less**; on forces it, off starts without it.

但 `--plan` 的输出是：

```
Drafting: MTP sidecar (on; --mtp off turns it off)
```

引擎启动日志也证实确实加载了：

```
strata mtp: draft layer loaded (Q4S .strata), 391 MiB of VRAM
```

**原因**

帮助文本是在讲 `Ling-3.2-Air` 和早期行为；对 Qwen4 的 `.strata` 包体，`auto` 的实际判定
是"整个模型都在卡上才加载"。本机专家缓存占了 7 GiB、权重溢出到内存，理论上不该开，
但引擎还是开了（391 MiB 显存）。

**结论**

以**引擎启动日志**为准，不要以 `--help` 的措辞为准。想确认就直接看：

```bash
grep -E 'strata mtp|--mtp' ~/.local/state/strata/launch/<preset>.engine.log
```

显存不够时用 `--mtp off` 手动关掉，省 391 MiB。

---

## 坑 9：`strata launch` 退出码 0 不等于模型能用

**现象**

命令正常结束，看起来"部署成功"，但请求打不通。

**原因**

官方文档明确写了：引擎不可用时，launch 会在**下载完成**后结束，此时状态是
"已下载"，不是"已安装并验证"。

**解决**

三层验证，缺一不可：

```bash
strata launch --status                        # 1. 服务状态
curl -fsS http://127.0.0.1:8080/health        # 2. loaded: true
curl -X POST .../v1/chat/completions ...      # 3. 真的发一次推理
```

第 3 步是唯一算数的。本项目用 `scripts/04-benchmark.py` 做，它会顺带采显存和内存峰值。

**另外**：`--status` 显示 "Nothing from strata launch is running" 也可能是正常的——
如果下载还在进行，launcher 进程还在跑但服务还没起。用 `ps -eo cmd | grep strata` 看进程，
再用文件体积判断下载是否在推进（`ls -l *.part`）。

---

## 坑 10：SSH 断开，28GB 下载白下

**现象**

前台跑 `strata launch`，下载 20 分钟，网络一抖 SSH 断了，命令被杀。

**原因**

`strata launch`（不带 `--no-tui`）会一直占着终端直到下载完成才返回。

**解决**

```bash
setsid nohup strata launch ... --no-tui --yes > ~/strata-deploy.log 2>&1 &
```

`setsid` 让它脱离当前会话，`nohup` 忽略 SIGHUP。断了重连继续看 `tail -f`。
好在 Strata 支持断点续传，真被杀了重跑也能接着下。

---

## 坑 11：换个框架做对比，结果那个框架根本不支持这块卡

**背景**

部署完 Strata 后，想做一次"同模型同硬件"的框架横向对比，选定的对照框架是
[Basalt](https://github.com/jesdga95/basalt)。评估结论：**在这台机器上无法部署**，
不是配置问题，是架构硬限制。

**核实到的事实**

| 项 | 结论 | 依据 |
| --- | --- | --- |
| 项目性质 | 是 **Strata 的 fork**，MIT | README 的 Credits 段原文："Strata, the project Basalt forks (MIT)" |
| 支持的 GPU | **只有 Blackwell**：x64 为 sm_120，Arm64（DGX Spark / RTX Spark）为 sm_121 | README「Requirements」 |
| 是否支持其他架构 | 明确不支持，唯一的 sm_89 例外是多卡 peer 角色且主卡必须是 Blackwell | `docs/platforms.md` 原文："every other path and every other architecture is Blackwell-only" |
| 权重格式 | Qwen4-35B-A3B 的包 `Qwen4-35B-A3B-NVFP4.basalt` 专家为 **NVFP4**，dense int8，超连接 FP8(E4M3) | `docs/models/qwen4-35b-a3b.md` |
| 本机 GPU | RTX 4070 SUPER，**compute capability 8.9（sm_89, Ada）** | `nvidia-smi --query-gpu=compute_cap` |

**为什么三重不通**

1. **内核层**：Basalt 只生成 sm_120 / sm_121 的 kernel，sm_89 编译不出可用内核。
2. **权重层**：NVFP4 专家依赖 Blackwell 的 NVFP4 张量核心，Ada 没有这个单元。
   就算强行编译通过，也只会退化成慢到不可用的软件路径。
3. **并行层**：`-DPEER_ADA=ON` 确实允许一张 sm_89 卡当 peer，但前提是**主卡必须是
   Blackwell**。单张 Ada 卡凑不出这个组合。

**核实方式**（三步，几分钟）

```bash
# 1. 本机真实的 compute capability —— 这是唯一的判断依据，不要看型号猜
nvidia-smi --query-gpu=name,compute_cap,driver_version --format=csv
# NVIDIA GeForce RTX 4070 SUPER, 8.9, 580.196.07

# 2. 框架 README 的 Requirements 段（找 "compute capability" / "sm_"）
#    Basalt: NVIDIA Blackwell GPU (compute capability 12.0)

# 3. 框架的 docs/platforms.md，看有没有 "only" / "every other architecture" 这类兜底句
```

**结论**

这台机器上不存在 Basalt 的可用部署路径。`docs/BENCHMARK.md` 里的实测数据只代表 Strata，
不能外推到 Basalt；两者虽然同源，但 Basalt 为 Blackwell 重写了内核和量化方案，
在 sm_89 上的表现无从测量。

**这条留作提醒：选框架先查 compute capability，再谈参数调优。** 具体做法：

1. **先量硬件**：`nvidia-smi --query-gpu=compute_cap`，拿到 `8.9` 这种硬数字。
   不要用 "4070 SUPER 不新不旧" 这种印象代替。
2. **再查框架门槛**：在目标仓库里搜三处——README 的 Requirements、`docs/platforms*`、
   构建系统里的 CUDA arch 列表（`CMAKE_CUDA_ARCHITECTURES` / `-gencode arch=compute_xx`）。
   出现 `only`、`Blackwell-only`、`requires sm_xx` 这类措辞，就是硬门槛，不是建议。
3. **注意架构代际 ≠ 版本号**：sm_89 → sm_120 中间隔了一整代，
   驱动版本够新（本机 580 满足 R580 分支）也补不回来。
4. **注意量化格式绑硬件**：NVFP4 / FP8 / FP4 这类格式要求对应的张量核心，
   在旧架构上没有高效路径。看到权重包名里带 NVFP4、MXFP8，就要顺手核对卡的架构。
5. **确认没有绕路**：多卡 peer、CPU 回退、独立 build 分支这些"例外条款"，
   要看清前提条件（Basalt 的 peer 模式就要求主卡是 Blackwell）。

**正确的处理方式**：不要为了让流程"跑通"就偷偷换成别的框架。把核实到的事实
（本机 sm_89、框架要 sm_120、权重是 NVFP4 依赖 Blackwell）报告出来，由需求方决定
是换机器、换对照框架，还是就此打住。本项目最终选择了**打住**，不做虚假对比。
