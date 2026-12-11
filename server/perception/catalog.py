import re
ROUTERS=dict(zip(['30:b5:c2:ef:3e:f0','a4:88:73:40:a4:00','fc:5a:1d:7e:0e:48','02:17:c8:5f:b0:43','98:97:d1:93:e6:52','a4:88:73:40:b7:a0','70:0b:01:ef:f6:26'],range(1,8)))
DEVICES={'arleen':dict(brand='samsung',model='SM-A146M',android=15),'sebastian':dict(brand='xiaomi',model='23129RA5FL',android=15,soc='Snapdragon 685',ram=8),'cristhian':dict(brand='google',model='Pixel 8',android=17),'jazmin':dict(brand='samsung',model='SM-A356E/DS',android=14),'wilson':dict(brand='xiaomi',model='2409BRN2CL',android=16,soc='Helio G81-Ultra',ram=4)}
def norm(s): return str(s).lower().replace('/ds','').strip()
def point(s):
 m=re.fullmatch(r'lab\s*([34])[_. -]+p?0*(\d+)',s.lower().strip()); return f'LAB{m[1]}_P{int(m[2]):02}' if m and 1<=int(m[2])<=12 else None

