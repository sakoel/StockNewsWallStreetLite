# VEX estimate: vanna x open interest by strike. Convention: dealers long calls / short puts (customers sell calls, buy puts).
import yfinance as yf, numpy as np, pandas as pd, datetime as dt, sys, warnings; warnings.filterwarnings('ignore')
from math import log, sqrt, exp, pi
r=0.04
def vanna(S,K,T,s):
    if s<=0.01 or T<=0: return 0.0
    d1=(log(S/K)+(r+s*s/2)*T)/(s*sqrt(T)); d2=d1-s*sqrt(T)
    return -exp(-d1*d1/2)/sqrt(2*pi)*d2/s
for tk in sys.argv[1:]:
    t=yf.Ticker(tk); S=t.history(period='1d').Close.iloc[-1]
    today=dt.date.today(); rows=[]
    exps=[e for e in t.options if (dt.date.fromisoformat(e)-today).days<=120]
    for e in exps:
        T=max((dt.date.fromisoformat(e)-today).days,0.5)/365
        ch=t.option_chain(e)
        for df,sg in ((ch.calls,1),(ch.puts,-1)):
            df=df[(df.openInterest>0)&(df.strike>S*0.7)&(df.strike<S*1.3)]
            for K,oi,iv in zip(df.strike,df.openInterest,df.impliedVolatility):
                rows.append((e,K,sg*vanna(S,K,T,iv)*oi*100*S*0.01))  # $ delta change per +1 vol pt
    d=pd.DataFrame(rows,columns=['exp','K','vex'])
    byk=d.groupby('K').vex.sum(); top=byk.abs().sort_values(ascending=False).head(6).index
    print(f'\n{tk} spot {S:.2f}  expiries<=120d: {len(exps)}  net VEX ${byk.sum()/1e9:+.2f}B per vol pt')
    for K in top:
        sub=d[d.K==K].groupby('exp').vex.sum(); e=sub.abs().idxmax()
        print(f'  K {K:>7.1f} ({100*(K/S-1):+.1f}%)  VEX ${byk[K]/1e6:+.0f}M  biggest exp {e}')
