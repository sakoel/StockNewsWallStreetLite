# BOTTOM CHECKLIST (Sako, Dec 7). SPY options: GEX, zero-gamma flip, VEX, put/call + VIX term structure.
# Convention: dealers long calls / short puts. Log -> bottom_log.csv (same folder) for "flip back" signals.
import yfinance as yf, numpy as np, pandas as pd, datetime as dt, os, warnings; warnings.filterwarnings('ignore')
import fillday  # repairs days missing from Yahoo
from scipy.stats import norm
HERE=os.path.dirname(os.path.abspath(__file__)); LOG=os.path.join(HERE,'bottom_log.csv'); r=0.04
import time
t=yf.Ticker('SPY'); S=t.history(period='1d').Close.iloc[-1]; today=dt.date.today()
for i in range(3):
    if t.options: break
    time.sleep(30); t=yf.Ticker('SPY')
if not t.options:
    raise SystemExit('BOTTOM CHECKLIST: options data unavailable (Yahoo throttled) - use VIX signals only this run')
rows=[]; cv=pv=co=po=0
for e in [e for e in t.options if (dt.date.fromisoformat(e)-today).days<=60]:
    T=max((dt.date.fromisoformat(e)-today).days,0.5)/365; ch=t.option_chain(e)
    cv+=ch.calls.volume.fillna(0).sum(); pv+=ch.puts.volume.fillna(0).sum()
    co+=ch.calls.openInterest.sum(); po+=ch.puts.openInterest.sum()
    for df,sg in ((ch.calls,1),(ch.puts,-1)):
        df=df[(df.openInterest>0)&(df.impliedVolatility>0.01)&(abs(df.strike/S-1)<0.3)]
        rows+= [(K,oi,iv,T,sg) for K,oi,iv in zip(df.strike,df.openInterest,df.impliedVolatility)]
K,OI,IV,T,SG=map(np.array,zip(*rows))
def gex(s):
    d1=(np.log(s/K)+(r+IV**2/2)*T)/(IV*np.sqrt(T))
    return (SG*norm.pdf(d1)/(s*IV*np.sqrt(T))*OI*100*s*s*0.01).sum()   # $ delta per 1% move
def vex(s):
    d1=(np.log(s/K)+(r+IV**2/2)*T)/(IV*np.sqrt(T)); d2=d1-IV*np.sqrt(T)
    return (SG*-norm.pdf(d1)*d2/IV*OI*100*s*0.01).sum()
grid=np.linspace(S*0.85,S*1.1,251); g=np.array([gex(s) for s in grid])
flips=[grid[i] for i in range(1,len(g)) if np.sign(g[i])!=np.sign(g[i-1])]
zg=min(flips,key=lambda x:abs(x-S)) if flips else float('nan')
vix=yf.Ticker('^VIX').history(period='5d').Close.iloc[-1]; v3=yf.Ticker('^VIX3M').history(period='5d').Close.iloc[-1]
ratio=vix/v3; pc_vol=pv/max(cv,1); pc_oi=po/max(co,1)
cr=yf.download(['HYG','IEF'],period='3mo',progress=False,auto_adjust=True)['Close'].dropna(); crr=cr.HYG/cr.IEF
credit_chg=100*(crr.iloc[-1]/crr.iloc[-21]-1); credit_dd=100*(crr.iloc[-1]/crr.tail(60).max()-1)
credit='CRACKING' if credit_dd<=-3 else ('SOFT' if credit_dd<=-1.5 else 'OK')
prev=pd.read_csv(LOG) if os.path.exists(LOG) else pd.DataFrame()
pc_avg=prev.pc_vol.tail(20).mean() if len(prev)>=5 else None
flush={'VIX>=30':vix>=30,'VIX/VIX3M>=1.05':ratio>=1.05,'SPY<zero-gamma':S<zg,
       'P/C spike':(pc_vol>=1.3*pc_avg) if pc_avg else pc_vol>=2.0}
n=sum(flush.values())
recent=prev.tail(10) if len(prev) else prev
was_flush=len(recent) and (recent.n_flush>=3).any()
bottom={'VIX/VIX3M back <1.0':ratio<1.0,'SPY back > zero-gamma':S>zg}
state='FLUSH' if n>=3 else ('BOTTOM FORMING' if was_flush and all(bottom.values()) else ('STRESS' if n==2 else 'CALM'))
row=dict(ts=dt.datetime.now().isoformat(timespec='minutes'),spy=round(S,2),zero_gamma=round(zg,1),gex_bn=round(gex(S)/1e9,2),
         vex_bn=round(vex(S)/1e9,2),vix=round(vix,2),vix_ratio=round(ratio,3),pc_vol=round(pc_vol,2),pc_oi=round(pc_oi,2),n_flush=n,state=state)
pd.concat([prev,pd.DataFrame([row])]).to_csv(LOG,index=False)
print(f"BOTTOM CHECKLIST: {state} ({n}/4 flush) | SPY {S:.2f} vs zero-gamma {zg:.0f} ({'below' if S<zg else 'above'}) | "
      f"GEX ${row['gex_bn']:+.2f}B/1% | VEX ${row['vex_bn']:+.2f}B/vol pt | VIX {vix:.1f}, VIX/VIX3M {ratio:.2f} | "
      f"Credit (HYG/IEF) {credit}: {credit_chg:+.1f}% 20d, {credit_dd:+.1f}% from 60d high | P/C vol {pc_vol:.2f} (OI {pc_oi:.2f}{', 20d avg %.2f'%pc_avg if pc_avg else ', no history yet'})")
print('flush signals:',{k:bool(v) for k,v in flush.items()},'| PUSH' if state in('FLUSH','BOTTOM FORMING') else '')
