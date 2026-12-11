from fastapi import APIRouter, Header
from network.schemas import Login, Request
from security.tokens import issue, authenticate
from application import service
router=APIRouter()
@router.post('/token')
def login(body:Login): return issue(body)
@router.post('/locate')
def locate(body:Request,authorization:str=Header(default='')):
 meta=authenticate(authorization)
 result=service.locate(meta,body)
 from storage.history import record
 record(meta,result,body)
 return result
@router.get('/health')
def health(): return {'profiles':len(service.profiles)}

from fastapi import Depends
from fastapi.responses import FileResponse
from pathlib import Path
from security.admin import admin
from storage.history import snapshot
from perception.catalog import DEVICES, ROUTERS
@router.get('/',include_in_schema=False)
def dashboard(): return FileResponse(Path(__file__).resolve().parents[1]/'application/dashboard/index.html')
@router.get('/api/dashboard',dependencies=[Depends(admin)])
def dashboard_data():
 return dict(snapshot(), profiles=len(service.profiles), routers=ROUTERS, catalog=DEVICES)
@router.get('/api/perfiles',dependencies=[Depends(admin)])
def profile_data():
 return [dict(device=d,point=p,router=r,**stats) for (d,p),profile in service.profiles.items() for r,stats in profile.items()]
