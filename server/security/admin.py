import os,secrets
from fastapi import HTTPException,Header
def admin(authorization:str=Header(default='')):
 key=os.environ.get('WIFI_ADMIN_KEY')
 if not key or not secrets.compare_digest(authorization,'Bearer '+key):raise HTTPException(401,'Admin key required')
