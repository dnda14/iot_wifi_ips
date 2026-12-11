import statistics as st
from perception.catalog import ROUTERS
def profile(scans):
 return {r:dict(mean=st.mean(v) if v else None,var=st.variance(v) if len(v)>1 else None,n=len(v),q=len(v)/len(scans)) for r in ROUTERS.values() for v in [[s[r] for s in scans if r in s]]} if scans else {}

