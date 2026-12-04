"""Offline report with a compact comparison and a redacted transcript."""
from collections import Counter
from html import escape
import json
from pathlib import Path
import statistics
import time


def write(path, content):
    temp = path.with_suffix(path.suffix+'.part')
    temp.write_text(content,encoding='utf-8')
    for attempt in range(6):
        try:
            temp.replace(path)
            return
        except PermissionError:
            if attempt==5: raise
            time.sleep(.08)


def summary(rows):
    result = {}
    for mode in dict.fromkeys(r['mode'] for r in rows):
        group = [r for r in rows if r['mode']==mode]
        timed = sorted(r['seconds'] for r in group)
        result[mode] = dict(outcomes=dict(Counter(r['grade'] for r in group)), completed=len(group),
            median_seconds=round(statistics.median(timed),2), slowest_seconds=max(timed),
            model_answer_turns=dict(Counter(r['grade'] for r in group if r.get('model_returns',0)>0)),
            routes=dict(Counter(r['route'] for r in group)),
            recorded_model_attempts=sum(r.get('model_attempts',0) for r in group),
            recorded_model_returns=sum(r.get('model_returns',0) for r in group),
            trace_complete=all('model_returns' in r for r in group))
    return result


def save(out, data, message):
    data['progress']=message
    data['summary']=summary(data['answers'])
    write(out/'share.json',json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    write(out/'progress.txt',message+'\nOpen report.html for details. Refresh to see new replies.\n')
    h=lambda s:escape(str(s))
    html=['''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lucy test results</title><style>
body{max-width:65rem;margin:2rem auto;padding:0 1rem;font:1rem/1.5 system-ui;color:#172e40;background:#f5f9fa}
h1,h2{line-height:1.2}h1{margin:.2em 0}strong{color:#0a5965}section,details{padding:1rem;background:white;border:1px solid #c5d6db;border-radius:14px;margin:.8rem 0}
summary{cursor:pointer;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}
.pass{color:#155943}.review,.blocked{color:#865400}.miss,.error{color:#982923}
table{border-collapse:collapse;width:100%}td,th{padding:.45rem;text-align:left;border-bottom:1px solid #d7e3e6}
.scroll{overflow-x:auto}small{color:#455d69}summary:focus-visible{outline:3px solid #996000}
</style><main><strong>LUCY / AUTOMATED CHECKS</strong><h1>Conversation results</h1>''',
        '<p>'+h(message)+'</p>', '<p>'+h(data['transport'])+' · '+h(data.get('build','Starting'))+' · '+h(data['started_utc'])+'</p>']
    for mode,info in data['summary'].items():
        counts=info['outcomes']
        html+=['<section><h2>'+h(mode.title())+'</h2><p><b>'+str(counts.get('pass',0))+' matched</b> out of '+str(info['completed'])+' recorded. '+
            h(' · '.join(f'{n} {k}' for k,n in counts.items() if k!='pass'))+'</p>',
            '<p>Median '+str(info['median_seconds'])+' s · Slowest '+str(info['slowest_seconds'])+' s</p>',
            '<p>Observed routes · '+h(', '.join(f'{k} ({v})' for k,v in info['routes'].items()))+'</p>']
        if info['trace_complete']:
            html+=['<p>Model requests attempted · '+str(info['recorded_model_attempts'])+' &nbsp; Returned · '+str(info['recorded_model_returns'])+'</p>']
        if info['model_answer_turns']:
            html+=['<p>Turns with a returned model call · '+h(', '.join(f'{k} ({v})' for k,v in info['model_answer_turns'].items()))+'</p>']
        elif mode=='local':
            html+=['<p><b>No returned model calls were recorded. This run cannot establish model quality.</b></p>']
        html+=['</section>']
    html+=['<p>Matches are checks against known facts. A miss can mean different wording. Review means the script could not judge the reply. A Basic answer in Local mode gives no evidence of model performance. This test never approves proposals.</p>']
    pairs={}
    for r in data['answers']:
        pairs.setdefault((r['round'],r['case'],r['question']),{})[r['mode']]=r
    if pairs:
        html+=['<div class="scroll"><table><thead><tr><th>Question</th>'+''.join('<th>'+h(m.title())+'</th>' for m in data['modes'])+'</tr></thead><tbody>']
        for (n,_,q),pair in pairs.items():
            html+=['<tr><td>'+h(str(n)+'. '+q)+'</td>']
            for m in data['modes']:
                r=pair.get(m)
                html+=['<td>'+('<b class="'+h(r['grade'])+'">'+h(r['grade'])+'</b> · '+h(r['route']) if r else '—')+'</td>']
            html+=['</tr>']
        html+=['</tbody></table></div>']
    html+=['<h2>Replies to inspect first</h2>']
    for r in sorted(data['answers'],key=lambda r:r['grade']=='pass'):
        html+=['<details'+(' open' if r['grade']!='pass' else '')+'><summary><b class="'+h(r['grade'])+'">'+h(r['grade'].upper())+'</b> · '+h(r['mode'])+' · '+h(r['question'])+'</summary>',
          '<p>Expected '+h(r['expected'])+'</p><pre>'+h(r['text'])+'</pre><small>'+h(r['reason'])+' · '+h(r['route'])+' · '+str(r['seconds'])+' s</small></details>']
    html+=['<p>Review share.json before sharing. It contains test questions, displayed replies, timing and available routing details. This page stays on your computer.</p></main></html>']
    write(out/'report.html',''.join(html))
