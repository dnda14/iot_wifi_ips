from fastapi import FastAPI
from network.routes import router
app=FastAPI()
app.include_router(router)
