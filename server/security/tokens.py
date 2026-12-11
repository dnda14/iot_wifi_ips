import os, secrets, time
from fastapi import HTTPException
from perception.catalog import DEVICES, norm
from network.schemas import Login
tokens = {}
def issue(body: Login):
 key=os.environ.get('WIFI_ENROLL_KEY')
 if not key or not secrets.compare_digest(body.key,key): raise HTTPException(401,'Invalid enrollment key')
 now=time.time()
 for t in list(tokens):
  if tokens[t][0]<now: tokens.pop(t,None)
 token=secrets.token_urlsafe(32); meta=body.device.model_dump(); meta['session_id']=secrets.token_hex(6); participant=body.participant
 if participant in DEVICES and norm(meta['model'])==norm(DEVICES[participant]['model']): meta['participant']=participant
 tokens[token]=(now+900,meta)
 return {'token':token,'expires_in':900}
def authenticate(authorization):
 if not authorization.startswith('Bearer '): raise HTTPException(401,'Bearer token required')
 session=tokens.get(authorization[7:])
 if not session or session[0]<time.time(): raise HTTPException(401,'Expired or invalid token')
 return session[1]
