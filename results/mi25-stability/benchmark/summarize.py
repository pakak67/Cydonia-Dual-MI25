import json,statistics as st,csv
from pathlib import Path
d=Path(__file__).resolve().parent
rows=[json.loads(l) for l in (d/'samples.jsonl').read_text().splitlines()]
temps=[json.loads(l) for l in (d/'thermal.jsonl').read_text().splitlines()]
table=[]
for k in ['code','prose','edit','pp512','pp2048','pp8192']:
    rates=[]
    for mode in ['off','auto']:
        group=[r for r in rows if r['kind']==k and r['mode']==mode]
        if not group:continue
        v=[r['rate'] for r in group]
        rates.append(st.median(v))
        n=[r['prompt_n' if k.startswith('pp') else 'predicted_n'] for r in group]
        table.append([k,mode,len(v),min(n),max(n),round(st.median(v),2),round(min(v),2),round(max(v),2),round(st.median(r['wall_s'] for r in group),3)])
        print(*table[-1])
    if len(rates)==2:print('ratio',round(rates[1]/rates[0],3))
for mode in ['auto','off']:
    t=[r for r in temps if r[0]==mode]
    if t:print(mode,'peak C',[[max(r[i][j] for r in t) for j in range(3)] for i in (2,3)])
by={(r['kind'],r['i'],r['j']):r['sha'] for r in rows if r['mode']=='auto'}
pairs=[r for r in rows if r['mode']=='off' and not r['kind'].startswith('pp')]
print('generation text matches',sum(r['sha']==by[r['kind'],r['i'],r['j']] for r in pairs),'/',len(pairs))
if len(rows)==50:
    with (d/'summary.csv').open('w') as f:
        writer=csv.writer(f)
        writer.writerow(['workload','mtp','samples','min_tokens','max_tokens','median_tok_s','min_tok_s','max_tok_s','median_request_seconds'])
        writer.writerows(table)
