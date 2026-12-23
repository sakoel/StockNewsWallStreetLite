# BASE WATCH (Sako, Dec 8): crushed theme names in a quiet, flat base -> can run hard when their theme ignites (AUID/LAES pattern).
import yfinance as yf, re, os, warnings; warnings.filterwarnings('ignore')
import fillday  # repairs days missing from Yahoo
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'ignition.py')).read()
TH={k:v.split() for k,v in re.findall(r"'([^']+)':'([^']*)'",src.split('KW=')[0]) if v.strip()}
T=sorted({t for v in TH.values() for t in v} - {'QTUM'})
d=yf.download(T,period='2y',progress=False,auto_adjust=True); C=d['Close']; V=d['Volume']; H=d['High']; L=d['Low']
rows=[]
for t in T:
    c=C[t].dropna()
    if len(c)<120: continue
    p=c.iloc[-1]; dd=100*(p/H[t].max()-1)
    hi40,lo40=H[t].tail(40).max(),L[t].tail(40).min(); rng=100*(hi40/lo40-1)
    newlow=L[t].tail(10).min()<=L[t].tail(40).min()*1.0001
    vr=V[t].tail(20).mean()/max(V[t].tail(120).mean(),1)
    m5=100*(p/c.iloc[-6]-1)
    ok = dd<=-70 and rng<=60 and not newlow and vr<=0.9
    near = dd<=-60 and rng<=80 and not newlow
    if ok or near:
        th=next(k for k,v in TH.items() if t in v)
        rows.append(('BASE' if ok else 'near',th,t,round(p,2),round(dd),round(rng),round(vr,2),round(m5,1)))
rows.sort(key=lambda r:(r[0]!='BASE',r[4]))
print(f'BASE WATCH: {sum(r[0]=="BASE" for r in rows)} bases, {sum(r[0]=="near" for r in rows)} near  (BASE = >=70% off 2y high, 40d range <=60%, no new low in 10d, 20d vol <=0.9x 6mo)')
for r in rows: print(f"  {r[0]:4} {r[1][:18]:18} {r[2]:6} ${r[3]:<8} {r[4]}% off high · 40d range {r[5]}% · vol {r[6]}x · 5d {r[7]:+}%{'  ⚠ sub-$1' if r[3]<1 else ''}")
