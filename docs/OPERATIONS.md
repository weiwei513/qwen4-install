# 运维手册：日常手动操作命令

面向日常手动运维。所有命令在服务器上以 `liwei` 用户执行，先把 strata 加进 PATH：

```bash
export PATH="$HOME/.local/bin:$PATH"
```

> 建议写进 `~/.bashrc`：`echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc`

## 当前运行配置

存在两个 preset，可随时切换：

| Preset | 上下文 | 并发 | 用途 |
| --- | --- | --- | --- |
| **q4-compact-128k**（当前运行） | 128k | 1 路 | 长文档分析，单路速度优先 |
| q4-compact-32k（备用） | 32k | 引擎默认 | 短上下文，速度最快 |

两者共同参数：`Compact` 包体 / `--ple q4` / `--kv int8` / `--vision cpu` / `--mtp auto` / `--access lan` + API key。

**128k 相比 32k 的实测代价**（同口径复测）：

| 指标 | 32k | 128k |
| --- | --- | --- |
| 长生成 | 118.3 tok/s | 112.4 tok/s（-5%） |
| prefill（2.4k 输入） | 1476 tok/s | 1425 tok/s（-3%） |
| 显存峰值 | 11241 MiB | 11239 MiB（持平，KV 弹性借专家缓存） |

## 服务状态查看

```bash
# 服务状态（哪个 preset 在跑、监听哪里）
strata launch --status

# 健康检查（loaded: true 才是真正可用；max_context 是当前上下文）
curl -sS http://127.0.0.1:8080/health

# 已保存的 preset 列表
strata launch --list-presets

# 实时监控界面（速度/显存/内存）
strata monitor --url http://127.0.0.1:8080 --credential-env STRATA_API_KEY
```

## 停止 / 启动 / 重启

```bash
# 停止当前服务
strata launch --stop

# 停止指定 preset
strata launch --stop --preset q4-compact-128k

# 启动（后台运行，SSH 断开不影响；日志在 ~/strata-<名字>.log）
setsid nohup strata launch --preset q4-compact-128k --no-tui --yes > ~/strata-run.log 2>&1 &

# 改参数并重启（停旧→起新，一气呵成；见下节"改参数"）
strata launch --preset q4-compact-128k --context 64k --restart --no-tui --yes
```

**注意**：重启后模型加载约需 1–2 分钟。`--restart` 会先停旧服务再起新的，
期间端口有空窗。启动是否完成以 `curl http://127.0.0.1:8080/health` 返回
`"loaded": true` 为准，不要只看命令退出。

## 改参数（改完即存入 preset）

改参数都在 `strata launch` 后面加 flag + `--restart`。**改过的值会自动保存回
当前 preset**，下次启动沿用：

```bash
# 上下文：32k / 64k / 128k / 256k 或任意数字（如 --context 200000）
strata launch --preset q4-compact-128k --context 64k --restart --no-tui --yes

# 并发：1 / 2 / 4 / 8（引擎批处理窗口上限 8 行，再大会排队）
strata launch --preset q4-compact-128k --parallel 4 --restart --no-tui --yes

# KV 精度：int8（默认）/ q4_0（KV 减半，大上下文时用）
strata launch --preset q4-compact-128k --kv q4_0 --context 256k --restart --no-tui --yes

# 思考深度：off（最快，直接回答）/ low / high（默认）/ xhigh
strata launch --preset q4-compact-128k --effort low --restart --no-tui --yes

# 视觉：cpu（当前，省显存）/ gpu / off
strata launch --preset q4-compact-128k --vision off --restart --no-tui --yes

# MTP 投机解码：auto（默认）/ off（省 391 MiB 显存，速度略降）
strata launch --preset q4-compact-128k --mtp off --restart --no-tui --yes
```

### 这台机器的参数边界（实测/代码依据）

| 参数 | 范围 | 说明 |
| --- | --- | --- |
| `--context` | ≤1M 引擎可跑，**甜点 128k** | KV ≈ 11 MiB/1k token/槽；256k 要放弃大量专家缓存，1M 会把 KV 溢出到内存、速度大降 |
| `--parallel` | 1–8 有意义 | 引擎批窗口上限 8 行；并发越高每路 tok/s 越低（4 路时整体吞吐≈单路速度） |
| `--kv` | int8 / q4_0 | q4_0 省一半 KV，质量略降 |
| `--effort` | off/low/high/xhigh | 影响回答前的思考长度；**客户端 max_tokens 要给足**，否则思考耗尽 token 返回空 |

### 切换 preset

```bash
# 切回 32k 快速档
strata launch --preset q4-compact-32k --restart --no-tui --yes

# 切到 128k 长文档档
strata launch --preset q4-compact-128k --restart --no-tui --yes
```

## 网络访问与 API key

当前监听 `0.0.0.0:8080`（局域网可访问），带鉴权：

```bash
# 查看 API key
strata launch --show-key --preset q4-compact-128k

# 改回仅本机访问（不安全模式，无 key）
strata launch --preset q4-compact-128k --access local --no-api-key --restart --no-tui --yes

# 重新生成 key
strata launch --preset q4-compact-128k --new-key --restart --no-tui --yes
```

客户端连接（OpenAI 兼容）：

```
Base URL: http://10.150.9.61:8080/v1
模型名:   qwen4-35b-a3b-compact
鉴权:     Authorization: Bearer <key>
```

## 日志与排障

```bash
# 引擎日志（本次启动的完整启动参数、专家缓存、KV 增长都在这里）
tail -f ~/.local/state/strata/launch/q4-compact-128k.engine.log

# launcher 日志（下载/启动过程）
tail -f ~/strata-run.log

# 显存/内存
nvidia-smi
free -g
```

常见问题：

| 现象 | 处理 |
| --- | --- |
| `/health` 返回 `loaded: false` 或连不上 | 模型还在加载，等 1–2 分钟再看 |
| 返回内容为空 | `max_tokens` 太小被思考耗尽；调大到 300+ 或服务端 `--effort off` |
| 401 Unauthorized | 请求没带 key；key 用 `--show-key` 查 |
| 显存不够启动失败 | 加 `--mtp off`（省 391 MiB）或 `--vision off`（省 0.9 GiB） |
| 速度明显变慢 | 检查是否开了大上下文+多并发（KV 挤占专家缓存）；`grep 'elastic K/V' <引擎日志>` 看让出了多少 |

## 文件位置速查

| 内容 | 路径 |
| --- | --- |
| 模型文件（27 GiB） | `~/.local/share/strata/Strata-data/models/qwen4-35b-a3b/` |
| preset 配置 | `~/.local/share/strata/install/strata-qwen4-35b-a3b-*.json` |
| 引擎日志 | `~/.local/state/strata/launch/<preset>.engine.log` |
| Strata 本体 | `~/.local/share/strata/terminal/current/` |
| 本仓库基准脚本 | `~/qwen4/04-benchmark.py`（与仓库 `scripts/` 同步） |

## 速度验证（改动参数后建议复跑）

```bash
K=$(strata launch --show-key --preset q4-compact-128k | grep -oE 'sk-strata-[A-Za-z0-9_-]+')
python3 ~/qwen4/04-benchmark.py --base http://127.0.0.1:8080 \
  --model qwen4-35b-a3b-compact --runs 2 --api-key "$K"
```

脚本同时采样显存/内存峰值，输出 JSON 汇总可直接贴进 issue 或文档。
