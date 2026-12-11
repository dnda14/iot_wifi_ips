from pathlib import Path
from perception.catalog import ROUTERS
from processing.ingestion import load
from processing.localization import estimate
profiles=load(Path(__file__).resolve().parents[2]/'datos')
def locate(meta, body):
 scans=[{ROUTERS[x.bssid.lower()]:x.rssi for x in scan if x.bssid.lower() in ROUTERS} for scan in body.scans]
 return estimate(meta,scans,profiles)
