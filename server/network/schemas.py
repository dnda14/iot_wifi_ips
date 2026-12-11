from pydantic import BaseModel, Field
class Meta(BaseModel):
 brand:str; model:str; android:int; soc:str|None=None; ram:float|None=None
class Login(BaseModel):
 key:str; device:Meta; participant:str|None=None
class Reading(BaseModel):
 bssid:str; rssi:int=Field(ge=-110,lt=0); age:float=Field(ge=0,le=5)
class Request(BaseModel):
 scans:list[list[Reading]]=Field(min_length=1,max_length=10)
