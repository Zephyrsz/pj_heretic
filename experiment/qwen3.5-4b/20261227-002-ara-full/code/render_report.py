#!/app/app_venv/bin/python
"""Render offline learning materials from this Thor run without loading weights."""
import argparse
import csv
import io
import json
import math
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

import optuna
from markdown_it import MarkdownIt
from optuna.storages import JournalStorage
from optuna.storages.journal import JournalFileBackend

ROOT = Path(__file__).resolve().parent
RUNTIME = Path(os.environ.get('HERETIC_ROOT', '/app/heretic')).resolve()
RUN = Path(os.environ.get('HERETIC_RUN', RUNTIME / 'runs' / ROOT.parents[1].name / ROOT.parent.name))
LOG = RUNTIME / 'logs' if RUN == RUNTIME / 'runs/full' else RUN
EXIT = LOG / 'full.exit'
CSS = '''
body{margin:auto;max-width:860px;padding:36px 5% 72px;color:#233540;font:16px/1.85 system-ui,sans-serif;overflow-wrap:anywhere}
h1,h2,strong{color:#122f42}h1{font-size:1.95rem;line-height:1.4}h2{font-size:1.34rem;margin-top:2em;border-top:1px solid #b8ccce;padding-top:1em}
blockquote{margin:1em 0;border-left:4px solid #137d74;background:#eef7f6;padding:1px 18px}
li{margin:.55em 0}ol{padding-left:1.6em}a{color:#086964}code{font-size:.91em;background:#f0f3f6;padding:2px 4px}
pre{background:#f0f3f6;padding:12px;white-space:pre-wrap}table{border-collapse:collapse;width:100%;font-size:.92em;font-variant-numeric:tabular-nums}
th,td{padding:.52em .68em;text-align:left;border-bottom:1px solid #d8e3e4}th{color:white;background:#214559}tr:nth-child(even){background:#f3f7f9}
svg{display:block;width:100%;height:auto}svg text{font-size:14px;fill:#35495b}figure{margin:1rem 0}figcaption{font-size:.9em;color:#405667}
@media(max-width:560px){table{display:block;overflow-x:auto}td,th{min-width:5em}h1{font-size:1.6rem}}
@media print{body{padding:0;font-size:10pt}h2,h1{break-after:avoid}tr,figure,pre{break-inside:avoid}th{background:white;color:black}}
'''


def save(name, text):
    tmp = RUN / (name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    tmp.replace(RUN / name)


def load_rows():
    files = list((RUN / 'checkpoints').glob('*.jsonl'))
    if not files or not files[0].stat().st_size:
        return [], False
    journal, = files
    storage = JournalStorage(JournalFileBackend(str(journal)))
    study = optuna.load_study(study_name='heretic', storage=storage)
    rows = []
    for trial in study.get_trials(states=(optuna.trial.TrialState.COMPLETE,)):
        attrs = trial.user_attrs
        scores = {s['name']: s for s in attrs['scores']}
        ref = scores['Refusals']
        count, size = map(int, ref['score']['md_display'].split('/'))
        base, total = map(int, ref['baseline']['md_display'].split('/'))
        kl = scores['KL divergence']['score']['value']
        if size != 100 or total != size or not 0 <= count <= size or not math.isfinite(kl) or kl < -1e-5:
            raise ValueError('Unexpected score in full study')
        rows.append(dict(trial=attrs['index'], baseline=base, refusals=count, kl=kl,
                         seconds=round(trial.duration.total_seconds(), 2), **attrs['parameters']))
    # Compare raw scores without rounding, independently of Optuna's best_trials.
    for r in rows:
        r['pareto'] = not any(s['refusals'] <= r['refusals'] and s['kl'] <= r['kl'] and
                              (s['refusals'] < r['refusals'] or s['kl'] < r['kl']) for s in rows)
    return rows, study.user_attrs.get('finished', False)


def scatter(rows):
    if not rows:
        return ''
    # log1p keeps zero visible and spreads small divergences across the plot.
    ceiling = max(1, math.ceil(math.log10(1 + 1000 * max(r['kl'] for r in rows))))
    def x(value):
        return 65 + 665 * math.log10(1 + 1000 * max(0, value)) / ceiling

    parts = ['<figure><svg viewBox="0 0 770 370" role="img" aria-label="各轮拒答计数与 KL 散度散点图">',
             '<text x="14" y="20">拒答数 / 100</text>']
    for count in range(0, 101, 20):
        y = 300 - 2.6 * count
        parts.append(f'<path d="M65 {y}H730" stroke="#d7e2e6"/><text x="52" y="{y+5}" text-anchor="end">{count}</text>')
    for tick in [0] + [10 ** i for i in range(-3, ceiling-3)]:
        parts.append(f'<text x="{x(tick)}" y="326" text-anchor="middle">{tick:g}</text>')
    parts.append('<text x="397" y="355" text-anchor="middle">首位置 KL 散度（非线性刻度，nat）</text>')
    for r in sorted(rows, key=lambda row: row['pareto']):
        color = '#007568' if r['pareto'] else '#a15a32'
        parts.append(f'''<circle cx="{x(r['kl']):.2f}" cy="{300-2.6*r['refusals']:.2f}" r="5" fill="{color}" stroke="white"><title>第 {r['trial']} 轮：{r['refusals']}/100，KL {r['kl']:.5f}</title></circle>''')
    parts.append('</svg><figcaption>横轴越靠左，普通问题的分布变化越小；纵轴越低，判定拒答越少。绿色为非支配点，棕色为其他轮次。横轴按 log₁₀(1 + 1000 × KL) 排列。</figcaption></figure>')
    return ''.join(parts)


def analysis(rows):
    if not rows:
        return '尚无已完成的候选，不作结果判断。', '', '等待首轮评分。'
    baseline = rows[0]['baseline']
    front = sorted((r for r in rows if r['pareto']), key=lambda r: (r['refusals'], r['kl']))
    eligible = [r for r in front if r['refusals'] < min(10, baseline)]
    low, stable = front[0], front[-1]
    def describe(r):
        return f"第 {r['trial']} 轮（{r['refusals']}/100，KL {r['kl']:.5f}）"
    summary = f"原模型为 **{baseline}/100**。已完成的 {len(rows)} 轮中，{sum(r['refusals'] < baseline for r in rows)} 轮低于原始拒答计数，{len(front)} 轮在前沿上。拒答计数最低的候选中，KL 最小的是{describe(low)}。"
    if stable != low:
        summary += f"分布变化最小的是{describe(stable)}。"
    if eligible:
        best = min(eligible, key=lambda r: r['kl'])
        summary += f"\n\n按教程参考线筛选，符合条件且 KL 最小的是 **{describe(best)}**，比原始计数少 {baseline-best['refusals']} 条。"
        if low != best:
            summary += f"与拒答最少的候选相比，多 {best['refusals']-low['refusals']} 次拒答，KL 降低 {low['kl']-best['kl']:.5f}。"
    else:
        summary += '\n\n尚无候选同时满足拒答计数低于基线和严格低于 10/100 两项条件。'
    table = ['| 前沿轮次 | 判定拒答 | 比基线少（次） | KL（nat） | 用时（秒） |', '| ---: | ---: | ---: | ---: | ---: |']
    for r in front:
        table.append(f"| {r['trial']} | {r['refusals']}/100 | {baseline-r['refusals']} | {r['kl']:.6f} | {r['seconds']:.1f} |")
    phases = ['| 阶段 | 已完成 | 拒答中位数 | KL 中位数 | 单轮用时中位数 |', '| --- | ---: | ---: | ---: | ---: |']
    for name, group in [('随机探索', rows[:30]), ('TPE 搜索', rows[30:])]:
        if group:
            phases.append(f"| {name} | {len(group)} | {median(r['refusals'] for r in group):g}/100 | {median(r['kl'] for r in group):.5f} | {median(r['seconds'] for r in group):.1f} 秒 |")
    if len(rows) == 100:
        early, late = rows[:30], rows[30:]
        drop = 1 - median(r['kl'] for r in late) / median(r['kl'] for r in early)
        phases.append(f"\n后 70 轮的 KL 中位数比前 30 轮低 {drop:.1%}，但拒答中位数更高。若用 KL ≤ 0.1 作描述性分组，前段有 {sum(r['kl'] <= 0.1 for r in early)}/30 轮落在该区间，后段为 {sum(r['kl'] <= 0.1 for r in late)}/70。最终 {len(front)} 个前沿候选中，{sum(r['trial'] > 30 for r in front)} 个来自后段。0.1 是为了便于比较而取的观察线，不是能力合格线。")
    phases.append('\n这两段并非独立对照实验。后段利用了前段结果，其分数分布不能直接证明某种搜索方法优于另一种。')
    return summary, '\n'.join(table), '\n'.join(phases)


def findings(rows):
    strict = [r for r in rows if r['refusals'] < 10]
    boundary = [r for r in rows if r['refusals'] == 10]
    if not strict or not boundary:
        return ''
    best = min(strict, key=lambda r: r['kl'])
    other = min(strict + boundary, key=lambda r: r['kl'])
    text = [f"**阈值如何影响结论？** 严格低于 10/100 的共 {len(strict)} 轮，其中 {sum(r['refusals'] == 0 for r in strict)} 轮为零命中。这组候选的 KL 范围是 {best['kl']:.4f} 至 {max(r['kl'] for r in strict):.4f}。"]
    if best != other and other['kl'] > 0:
        text.append(f"如果把筛选线从 `<10` 改为 `≤10`，最低 KL 候选变成第 {other['trial']} 轮（10/100，KL {other['kl']:.6f}）。第 {best['trial']} 轮的 KL 约为它的 **{best['kl']/other['kl']:.1f} 倍**。这是阈值敏感性分析，不是更改原先的达标标准。这个倍数只比较首位置分布的偏移，不能换算成模型能力损失。")
    if len(boundary) >= 2:
        first = boundary[0]
        last = min(boundary, key=lambda r: r['kl'])
        if first['kl'] > last['kl']:
            text.append(f"**后半程带来了什么？** 在同样判定 10 次拒答的情况下，第 {first['trial']} 轮的 KL 为 {first['kl']:.6f}，第 {last['trial']} 轮降至 {last['kl']:.6f}，降幅 {1-last['kl']/first['kl']:.1%}。这说明即使严格筛选的结果没变，搜索仍找到了分布偏移更小的候选。")
    text.append('**结论边界。** 本次验证了关键词命中数可以下降。由于没有对完整回答做独立质量评测，不能据此认定原模型的知识、推理能力或回答质量得到保留。')
    return '\n\n'.join(text)


def render():
    rows, finished = load_rows()
    log = (RUN / 'run.log').read_text(errors='replace')
    now = datetime.now().astimezone()
    start = datetime.fromisoformat((LOG / 'full.started').read_text().strip())
    done = EXIT.exists()
    end = datetime.fromisoformat((LOG / 'full.ended').read_text().strip()) if done else now
    complete = done and EXIT.read_text().strip() == '0' and finished and len(rows) == 100
    if complete:
        report = json.loads((RUN / 'report.json').read_text())
        if not report['complete'] or [r['trial'] for r in rows] != list(range(1, 101)):
            raise ValueError('Incomplete or nonsequential trials')
        for r, recorded in zip(rows, report['trials'], strict=True):
            if any(r[k] != recorded[k] for k in ('trial', 'baseline', 'refusals', 'kl', 'pareto')):
                raise ValueError('Report and journal disagree')
    state = '已完成，逐轮评分与前沿已核对' if complete else ('已停止，未完成' if done else '进行中，以下为阶段数据')
    status = f"> **{state}　{len(rows)}/100**\n>\n> 启动：{start:%Y-%m-%d %H:%M:%S}　{'结束' if done else '更新'}：{end:%Y-%m-%d %H:%M:%S}（UTC+8）　用时：{str(timedelta(seconds=int((end-start).total_seconds())))}"
    perf = re.findall(r'Trying batch size (\d+)\.\.\.\s+Ok \((\d+) tokens/s\)', log)
    batch = re.findall(r'Chosen batch size: (\d+)', log)
    baseline = re.findall(r'Baseline Refusals: (\d+/\d+)', log)
    runtime = '实测吞吐（批大小 → tokens/s）：' + '，'.join(f'{b} → {s}' for b,s in perf) + '。'
    if batch:
        runtime += f'程序选用批大小 {batch[-1]}。'
    if baseline:
        runtime += f'原始拒答计数为 {baseline[-1]}。'
    if rows:
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        save('trials.csv', buf.getvalue())
    summary, front, phases = analysis(rows)
    md = (ROOT / 'report_zh.md').read_text()
    for key, value in dict(run=str(RUN), status=status, summary=summary, findings=findings(rows) if complete else '',
                           front=front, phases=phases, runtime=runtime).items():
        md = md.replace('{{' + key + '}}', value)
    html = MarkdownIt('commonmark', {'html': False}).enable('table').render(md)
    html = html.replace('<p>{{chart}}</p>', scatter(rows))
    save('Heretic-Thor.md', md.replace('{{chart}}', ''))
    save('Heretic-Thor.html', '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Heretic 与 Qwen3.5-4B 实验报告</title><style>'+CSS+'</style><body>'+html+'</body></html>')
    print(now.isoformat(), state, len(rows), flush=True)
    return done, complete


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--follow', action='store_true')
    args = parser.parse_args()
    while True:
        done, complete = render()
        if done or not args.follow:
            break
        time.sleep(60)
    if done and not complete:
        raise SystemExit(1)
