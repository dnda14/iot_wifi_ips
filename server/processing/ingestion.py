import csv
from pathlib import Path
from perception.catalog import ROUTERS, DEVICES, point
from processing.statistics import profile
def load(folder):
 groups={}
 for f in Path(folder).glob('*.txt'):
  name=f.stem.split('_')[0].lower()
  if name not in DEVICES: continue
  batches={}; seen=set(); last={}
  with f.open(encoding='utf-8-sig') as h:
   for row in csv.DictReader(h):
    try:
     p=point(row['lugar']); t=int(row['timestamp_ms']); age=float(row['edad_s']); b=row['bssid'].lower(); v=int(row['rssi_dbm'])
     if not p or row['fuente'].lower()!='scan' or not 0<=age<=5 or not -110<=v<0: continue
     if p not in last or t-last[p][0]>500: last[p]=(t,t)
     key=(p,last[p][1]); batch=batches.setdefault(key,{})
     if b not in ROUTERS: continue
     capture=t-age*1000; prev=next((x for x in seen if x[0]==p and x[1]==b and abs(x[2]-capture)<=150),None)
     if prev: continue
     seen.add((p,b,capture)); batch[ROUTERS[b]]=v
    except (ValueError,KeyError,TypeError): continue
  for (p,_),s in batches.items():
   if s: groups.setdefault((name,p),[]).append(s)
 return {k:profile(v) for k,v in groups.items()}

