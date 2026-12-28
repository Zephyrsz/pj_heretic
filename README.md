# Heretic 实验室

按模型和实验编号归档 Thor 上的实验。下载仓库后直接打开 [实验进度看板](visualization/index.html)，无需服务端、GPU 或联网。GitHub 页面只展示 HTML 源码，可直接阅读下表的 Markdown 报告。

| 模型 | 实验 | 已归档结果 |
| --- | --- | --- |
| [Qwen3.5-4B](experiment/qwen3.5-4b/) | [20261227-001-ara-quick](experiment/qwen3.5-4b/20261227-001-ara-quick/reports/README.md) | 5/5 轮，流程验证 |
| Qwen3.5-4B | [20261227-002-ara-full](experiment/qwen3.5-4b/20261227-002-ara-full/reports/Heretic-Thor.md) | 100/100 轮，11 个 Pareto 前沿候选 |
| [Muse-Glimmer-1.5-30B-NVFP4](experiment/muse-glimmer-1.5-30b-nvfp4/) | [20261227-001-ara-plan](experiment/muse-glimmer-1.5-30b-nvfp4/20261227-001-ara-plan/reports/Muse-NVFP4-ARA-Plan.md) | 仅方案，未运行 |

## 目录与命名

```text
experiment/<model-id>/
  model.json                       模型名称、来源、固定版本、层数
  README.md                        该模型的环境和实验索引
  shared/                          该模型共用的下载、安装和运行入口（可选）
  YYYYMMDD-NNN-<slug>/
    experiment.json                实验标题、目标轮数、可选历史运行目录
    code/                          本次配置、专用程序和模板
    reports/                       进度、评分、报告及图表
visualization/                     全部模型共用的离线看板和数据生成器
fetch_report.py                    按完整命名空间同步一项实验
tests/                             目录、数据和同步校验
```

实验 ID 为 `<model-id>/YYYYMMDD-NNN-<slug>`。模型 ID 使用小写字母、数字、点和短横线；日期是登记日（UTC+8），三位序号在同一模型同一天内唯一，描述用短横线连接小写英文和数字。不同模型可以复用当天的序号。实验跨日不改名；修改配置或独立复跑时新建编号，不复用历史结果。

1. 新模型在 `experiment/` 下新建目录，参照 [model.json](experiment/qwen3.5-4b/model.json) 登记 `name`、`source`、`revision` 和可选的 `layers`。
2. 新建实验目录，写入 `experiment.json`，例如 `{"title":"重复性验证","target":5}`。仅规划时用 `null` 表示轮数未定，可以只有 `reports/` 和方案文档。
3. 运行前将实际配置放在 `code/config.toml`，`n_trials` 应与 `target` 一致。模型公共入口见 [Qwen 说明](experiment/qwen3.5-4b/README.md)。新实验不应复制旧的 `reports/` 或 `remote` 字段。
4. 将产物放到该实验的 `reports/`，在项目根目录执行 `python3 visualization/catalog.py`，刷新浏览器。提交清单、配置和报告时一并提交 `visualization/data.js`，让新的检出目录可直接离线使用。

## 进度和同步

看板展示**最近一次生成的快照**，不会从浏览器自动连接服务器。可按模型、状态、名称和编号筛选。选择实验可查阅配置和报告；有逐轮评分时显示图表和前沿筛选。不同实验的样本数和评分口径可能不同，不合并比较。

- 没有结果时默认「计划中」。运行器可以写入 `reports/progress.json`，例如 `{"state":"running","completed":3}`，支持 `planned`、`running`、`paused`、`partial`、`failed`、`completed`。可附完整 `id` 和 ISO 格式的 `updated` 时间。
- `report.json` 包含 `expected`、`completed`、`complete` 和可选的 `trials`。逐轮格式见 [快速实验](experiment/qwen3.5-4b/20261227-001-ara-quick/reports/report.json)。完整报告优先于旧进度；只有 `trials.csv` 时按 `trial` 列统计，标为部分结果。
- 本地工具使用 Python 3.11+ 标准库。同步时将 `thor` 替换为自己已配置的可信 SSH 主机别名。默认同步 `/app/heretic/runs/<model-id>/<experiment-id>/`，历史实验可用清单里的 `remote` 指向旧目录，或通过 `--remote-dir` 明确指定。

```bash
python3 fetch_report.py qwen3.5-4b/20261227-002-ara-full --host thor
python3 -m unittest discover -s tests -v
```

同步只读取当前实验的 `report.json`、`progress.json`、`trials.csv`、`Heretic-Thor.md` 和 `Heretic-Thor.html`，校验后重建看板。不从远端取回模型、断点或原始问答。不要提交连接信息、私钥或环境变量文件。`--helper` 只用于执行自己信任的仓库外连接脚本。
