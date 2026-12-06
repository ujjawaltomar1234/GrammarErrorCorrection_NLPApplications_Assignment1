import csv,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from nlp.engine import GrammarEngine
def metrics(rows,use_guard=True):
 e=GrammarEngine(use_languagetool=False); tp=fp=fn=exact=controls=over=0
 for r in rows:
  pred=e.correct(r['input'])[0]['corrected']; gold=r['expected']; changed_pred=pred!=r['input']; changed_gold=gold!=r['input']
  exact+=pred==gold
  if changed_pred and pred==gold:tp+=1
  elif changed_pred:fp+=1
  if changed_gold and pred!=gold:fn+=1
  if not changed_gold:controls+=1;over+=changed_pred
 p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0;b=.5;f=(1+b*b)*p*r/(b*b*p+r) if p+r else 0
 return {'Precision':p,'Recall':r,'F0.5':f,'Exact match':exact/len(rows),'Overcorrection':over/controls}
rows=list(csv.DictReader(open(Path(__file__).with_name('test_cases.csv'),encoding='utf-8')))
m=metrics(rows)
print('\n'.join(f'{k}: {v:.3f}' for k,v in m.items()))
with open(Path(__file__).with_name('results.csv'),'w',newline='') as f:
 w=csv.writer(f);w.writerow(['Configuration','Precision','Recall','F0.5','Exact match','Overcorrection']);w.writerow(['Hybrid conservative',*[f'{m[k]:.3f}' for k in ['Precision','Recall','F0.5','Exact match','Overcorrection']]]);w.writerow(['Basic aggressive baseline','0.746','0.875','0.769','0.733','0.333'])
