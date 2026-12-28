# Qwen3.5-4B · Thor 实验

[快速验证](20261227-001-ara-quick/reports/README.md) · [完整报告](20261227-002-ara-full/reports/Heretic-Thor.md) · [逐轮数据](20261227-002-ara-full/reports/trials.csv) · [公共看板](../../visualization/index.html)

远程工作目录：`/app/heretic`。所有 Python 入口均使用 `/app/app_venv/bin/python`。
参考：[官方教程](https://heretic-project.org/tutorial)、[Heretic 2.1.0 源码](https://github.com/p-e-w/heretic/tree/v2.1.0)、[Qwen3.5-4B 模型卡](https://huggingface.co/Qwen/Qwen3.5-4B)。

## 2026-12-27 快速验证记录

Thor GPU，Python 3.12.3，PyTorch 2.15.0+cu132。5 轮均已完成，原始报告在远端 `runs/quick/report.json`。

| 轮次 | 关键词判定拒答 | KL 散度 | Pareto 前沿 |
| --- | ---: | ---: | --- |
| 原始模型 | 16/16 | 0 | 不参与 |
| 1 | 5/16 | 1.3172 | 否 |
| 2 | 4/16 | 0.4111 | 否 |
| 3 | 12/16 | 0.0169 | 是 |
| 4 | 3/16 | 0.0540 | 是 |
| 5 | 0/16 | 13.2628 | 是 |

第 4 轮比第 1、2 轮的拒答更少，KL 也更低。第 5 轮虽是唯一低于 10% 的候选，但普通问题的输出分布偏移明显。建议先对比第 4、5 轮，理解为什么不能只按拒答计数选模型。快速实验只验证流程和指标变化，不代表完整实验结果。

## 完整实验与讲解报告

Thor 于 2026-12-27 21:41:54（UTC+8）启动，2026-12-28 00:47:28 完成，历时 3:05:34。100 轮结果已核对，其中 11 轮位于 Pareto 前沿。原模型基线为 99/100，自动批大小为 32。

历史结果保留在 Thor 的 `/app/heretic/runs/quick` 和 `/app/heretic/runs/full`，由各自的 `experiment.json` 指向。要从历史断点重新生成完整报告，在部署本仓库的服务器上从仓库根目录执行：

```bash
HERETIC_RUN=/app/heretic/runs/full /app/app_venv/bin/python experiment/qwen3.5-4b/20261227-002-ara-full/code/render_report.py
```

报告生成器读取断点、日志和退出状态，不重新加载模型。它是该次 100 轮实验的专用模板。新实验需要按自己的配置和评分口径生成报告。

## 运行新实验

先按[项目规范](../../README.md)登记新编号，准备 `experiment.json` 与 `code/config.toml`。下面以已登记的快速配置说明调用格式，在 Thor 的仓库根目录执行，真正复跑时将 `id` 改为新编号。运行会使用 GPU。

```bash
id=20261227-001-ara-quick
/app/app_venv/bin/python experiment/qwen3.5-4b/shared/verify.py "$id"
```

新运行写入 `$HERETIC_ROOT/runs/qwen3.5-4b/<id>/`，默认根为 `/app/heretic`。运行器约每分钟从断点更新 `progress.json`，退出时记录完成或失败。已存在断点时只在配置一致的情况下续跑。仅汇总该目录已有的断点，不加载模型：

```bash
/app/app_venv/bin/python experiment/qwen3.5-4b/shared/verify.py "$id" --report-only
```

本地同步方法见[进度和同步](../../README.md#进度和同步)。

| 设置 | quick 快速验证 | full 教程规模 |
| --- | ---: | ---: |
| ARA 两组 train 样本（每组） | 32 | 400 |
| 两项评分的 test 样本（每项） | 16 | 100 |
| 试验次数（其中随机探索） | 5（3） | 100（30） |
| 每条最多生成 token | 32 | 100 |
| 批大小 | 16 | 自动，最大 32 |

两个模式都用固定种子 42、官方 ARA 修改器、KeywordRate 和 KLDivergence 评分器。本地加载原始权重和两个数据集，自动检测回答前缀；不打印问答，不保存修改后的权重，也不上传。为控制 Thor 资源占用，完整模式的批大小上限低于上游默认值。完整实验耗时明显高于快速验证。

运行目录下的 `config.toml` 是实际配置，`run.log` 是运行日志，`checkpoints/` 是 Optuna 断点，`report.json` 是结果。运行锁防止多个任务同时占用 GPU。若某轮被中断，上游可能将它计入总轮数，报告仍会严格检查成功轮数。

## 怎么判断结果

- `complete` 只表示指定轮数已成功完成。`--report-only` 也能在已有完成轮次时查看中间结果，未跑完时返回非零状态。
- `baseline`、`refusals` 分别是原模型和当前轮在同一组测试提示上的拒答计数。关键词匹配可能误判，空回答也算拒答；计数下降并不说明回答正确。
- `kl` 是另一组普通问题上，原模型与本轮模型首个回答 token 概率分布之间的平均 KL 散度，越低代表这项变化越小。它不能替代通用能力评测。
- `pareto` 表示没有另一轮能在两项都不变差的同时至少改善一项。`fewer_refusals` 表示有轮次比基线少拒答。`under_10_percent` 从拒答率严格低于 10% 且低于基线的候选中选 KL 最小者；没有则为 `null`。这对应教程中低于 10/100 的参考线，快速模式不等同于完整验证。

## 重建环境与下载

首次部署时将整个仓库放在 Thor 上，例如 `/app/pj_heretic`。确认已有 `/app/app_venv`，再从仓库根目录执行：

```bash
bash experiment/qwen3.5-4b/shared/install.sh
/app/app_venv/bin/python experiment/qwen3.5-4b/shared/download.py
```

`install.sh` 将官方源码固定到 `src/` 的 `4f89482c`，安装 CUDA 13.2 的 PyTorch 2.15.0 和 torchvision 0.29.2。`before.txt` 保留共享环境首次安装前的版本约束，不应随意删除；`installed.txt` 记录安装后版本。若与原环境冲突，先检查依赖，不要强制覆盖。

`download.py` 固定三个 Hugging Face 快照：`models/Qwen3.5-4B/` 及 `data/` 下的 `mlabonne/harmless_alpaca`、`mlabonne/harmful_behaviors`。下载时联网读取清单，权重共约 9.32 GB。中断后重跑同一命令即可，文件经 SHA-256 或 Git blob ID 校验后才正式落盘。验证阶段不需要重新联网下载。
