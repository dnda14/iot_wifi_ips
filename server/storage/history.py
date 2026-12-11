import sqlite3,json,time,uuid
from pathlib import Path
DB=Path(__file__).resolve().parents[1]/'history.sqlite3'
def connect():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
 c.execute('CREATE TABLE IF NOT EXISTS predictions (id INTEGER PRIMARY KEY, ts REAL, device TEXT, payload TEXT)'); return c
def record(meta, result, body):
 from perception.catalog import ROUTERS
 data=dict(result, model=meta['model'], brand=meta['brand'], android=meta['android'], known=len({x.bssid.lower() for s in body.scans for x in s if x.bssid.lower() in ROUTERS}), readings=sum(len(s) for s in body.scans))
 with connect() as c: c.execute('INSERT INTO predictions(ts,device,payload) VALUES(?,?,?)',(time.time(),meta.get('participant') or meta.get('session_id','unknown'),json.dumps(data)))
def snapshot():
 with connect() as c:
  rows=c.execute('SELECT * FROM predictions ORDER BY id DESC LIMIT 200').fetchall(); latest=c.execute('SELECT p.* FROM predictions p JOIN (SELECT max(id) id FROM predictions GROUP BY device) q ON p.id=q.id ORDER BY p.id DESC').fetchall()
 def unpack(r):return dict(json.loads(r['payload']),device=r['device'],ts=r['ts'])
 return {'history':[unpack(r) for r in rows],'devices':[unpack(r) for r in latest]}
