# NEWS OVERREACTION screen (rebuilt Dec 9 after workspace reset): 1-day move vs sector ETFs, ~240 large/mid caps.
import yfinance as yf, warnings; warnings.filterwarnings('ignore')
import fillday  # repairs days missing from Yahoo
U="""NVDA AMD AVGO TSM MU INTC QCOM TXN ADI KLAC LRCX AMAT ASML MRVL LITE COHR CIEN ANET SMCI DELL HPE NTAP STX WDC HPQ CSCO
ARM GFS MCHP NXPI ON MPWR SWKS TER ENTG WOLF ALAB CRDO AAOI ADSK CRM SNOW MDB WDAY TTD PINS INTU HUBS EPAM LDOS NFLX ORCL
SAP IBM ACN CDW IT GLOB TOST ADBE NOW PANW CRWD ZS FTNT NET OKTA S CHKP TEAM ZM DOCU TWLO VEEV DDOG PLTR APP U RBLX TTWO
SPOT SNAP META GOOG AMZN AAPL MSFT TSLA VST CEG TLN NRG GEV ETN VRT PWR EME FIX MTZ BE CCJ BWXT OKLO SMR LEU CRWV NBIS IREN
CIFR WULF APLD CORZ HUT ASTS RKLB LUNR PL IRDM SHOP MELI SE CPNG DASH ABNB BKNG EXPE UBER LYFT UNH HUM CVS CI ELV MRNA PFE
LLY NVO ABBV BMY MRK GILD VRTX REGN AMGN BIIB ISRG DXCM PODD SYK COST WMT TGT DG DLTR LULU NKE DECK ONON CROX ULTA JPM BAC
WFC C GS MS SCHW HOOD COIN SOFI AFRM PYPL XYZ SPGI MCO V MA AXP CMCSA DIS T VZ CAT DE GE HON RTX LMT NOC BA UPS FDX ODFL
MOD CBRS ANT SYM FRMI AXTI CEG GOOGL""".split()
# Dec 12: also screen the WHOLE market (Yahoo day losers / gainers / most active, cap >= $2B); extra names marked *
EXTRA=set()
for q in ('day_losers','day_gainers','most_actives'):
    try:
        for x in yf.screen(q,count=100)['quotes']:
            s=x.get('symbol','')
            if x.get('quoteType')=='EQUITY' and (x.get('marketCap') or 0)>=2e9 and '.' not in s and '-' not in s and s not in U: EXTRA.add(s)
    except Exception as e: print('screen fail',q,e)
U=sorted(set(U)|EXTRA); etf=['SMH','XLK','XLV','XLF','XLY','XLI','XLP','XLC','XLU','XLE','IGV','QQQ']
d=yf.download(U+etf,period='5d',progress=False,auto_adjust=False); c=d['Close']; lo=d['Low']
r=(c.iloc[-1]/c.iloc[-2]-1)*100; rl=(lo.iloc[-1]/c.iloc[-2]-1)*100
print('date',c.index[-1].date(),'vs',c.index[-2].date(),'n',len(U),f'({len(EXTRA)} from market-wide screens, marked *)')
print('ETFs',r[etf].round(1).to_dict())
dn=r[U][(r[U]<=-5)|(rl[U]<=-7)].sort_values()
print('DECLINERS (close<=-5% or low<=-7%):',{k+('*' if k in EXTRA else ''):(round(float(r[k]),1),round(float(rl[k]),1)) for k in dn.index})
print('UP>=8%:',{k+('*' if k in EXTRA else ''):v for k,v in r[U][r[U]>=8].sort_values().round(1).to_dict().items()})
