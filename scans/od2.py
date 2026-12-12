# NEWS OVERREACTION screen (rebuilt Dec 9 after workspace reset): 1-day move vs sector ETFs, ~240 large/mid caps.
import yfinance as yf, warnings; warnings.filterwarnings('ignore')
U="""NVDA AMD AVGO TSM MU INTC QCOM TXN ADI KLAC LRCX AMAT ASML MRVL LITE COHR CIEN ANET SMCI DELL HPE NTAP STX WDC HPQ CSCO
ARM GFS MCHP NXPI ON MPWR SWKS TER ENTG WOLF ALAB CRDO AAOI ADSK CRM SNOW MDB WDAY TTD PINS INTU HUBS EPAM LDOS NFLX ORCL
SAP IBM ACN CDW IT GLOB TOST ADBE NOW PANW CRWD ZS FTNT NET OKTA S CHKP TEAM ZM DOCU TWLO VEEV DDOG PLTR APP U RBLX TTWO
SPOT SNAP META GOOG AMZN AAPL MSFT TSLA VST CEG TLN NRG GEV ETN VRT PWR EME FIX MTZ BE CCJ BWXT OKLO SMR LEU CRWV NBIS IREN
CIFR WULF APLD CORZ HUT ASTS RKLB LUNR PL IRDM SHOP MELI SE CPNG DASH ABNB BKNG EXPE UBER LYFT UNH HUM CVS CI ELV MRNA PFE
LLY NVO ABBV BMY MRK GILD VRTX REGN AMGN BIIB ISRG DXCM PODD SYK COST WMT TGT DG DLTR LULU NKE DECK ONON CROX ULTA JPM BAC
WFC C GS MS SCHW HOOD COIN SOFI AFRM PYPL XYZ SPGI MCO V MA AXP CMCSA DIS T VZ CAT DE GE HON RTX LMT NOC BA UPS FDX ODFL
MOD CBRS ANT SYM FRMI AXTI CEG GOOGL""".split()
U=sorted(set(U)); etf=['SMH','XLK','XLV','XLF','XLY','XLI','XLP','XLC','XLU','XLE','IGV','QQQ']
d=yf.download(U+etf,period='5d',progress=False,auto_adjust=False); c=d['Close']; lo=d['Low']
r=(c.iloc[-1]/c.iloc[-2]-1)*100; rl=(lo.iloc[-1]/c.iloc[-2]-1)*100
print('date',c.index[-1].date(),'vs',c.index[-2].date(),'n',len(U))
print('ETFs',r[etf].round(1).to_dict())
dn=r[U][(r[U]<=-5)|(rl[U]<=-7)].sort_values()
print('DECLINERS (close<=-5% or low<=-7%):',{k:(round(float(r[k]),1),round(float(rl[k]),1)) for k in dn.index})
print('UP>=8%:',r[U][r[U]>=8].sort_values().round(1).to_dict())
