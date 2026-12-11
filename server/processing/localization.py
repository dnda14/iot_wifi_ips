import math
from perception.catalog import ROUTERS, DEVICES, norm
from processing.statistics import profile
def similarity(a,b):
 weights={'brand':1,'model':4,'android':1,'soc':3,'ram':0.5}; total=score=0
 for k,w in weights.items():
  if a.get(k) is None or b.get(k) is None: continue
  total+=w; score+=w*(max(0,1-abs(float(a[k])-float(b[k]))/4) if k in ('android','ram') else float(norm(a[k])==norm(b[k])))
 return (score/total if total else 0)*0.8+0.2

def estimate(meta, scans, profiles):
 obs=profile(scans); detected=[r for r in obs if obs[r]['n']]; results=[]
 if len(detected)<2:return {'status':'insufficient_signals'}
 own=meta.get('participant'); candidates=sorted({p for _,p in profiles})
 for p in candidates:
  donors=[(d,pr,similarity(meta,DEVICES[d])) for (d,pt),pr in profiles.items() if pt==p and d!=own]
  donors=sorted(donors,key=lambda x:x[2],reverse=True)[:1]
  sources=([(own,profiles[own,p],1.0)] if (own,p) in profiles else [])+donors
  if not sources:continue
  loss=0; overlap=0
  for r in ROUTERS.values():
   available=[(pr[r],w*min(1,pr[r]['n']/10)) for _,pr,w in sources if pr[r]['n']]
   q=sum(pr[r]['q']*w for _,pr,w in sources)/sum(w for _,pr,w in sources)
   loss+=2*(obs[r]['q']-q)**2
   if r not in detected:continue
   if not available:loss+=8;continue
   overlap+=1; sw=sum(w for _,w in available); mu=sum(a['mean']*w for a,w in available)/sw
   var=sum(w*((a['var'] if a['var'] is not None else 25)+(a['mean']-mu)**2) for a,w in available)/sw
   var=max(16,var)+(obs[r]['var'] or 0)/max(1,obs[r]['n']); loss+=(obs[r]['mean']-mu)**2/var+math.log(var/16)
  if overlap>=2:results.append((loss/len(detected),p,[{'device':d,'model':DEVICES[d]['model'],'similarity':round(w,3)} for d,_,w in sources],overlap))
 if not results:return {'status':'no_knowledge'}
 results.sort(); loss,p,src,overlap=results[0]; margin=1-math.exp(-(results[1][0]-loss)) if len(results)>1 else 0
 confidence=round(100*margin*math.exp(-loss/8)*overlap/len(detected)); return {'status':'ok','point':p,'confidence':confidence,'confidence_type':'heuristic_uncalibrated','sources':src,'score':round(loss,3),'alternatives':[x[1] for x in results[1:4]]}
