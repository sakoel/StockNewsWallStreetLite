# THEME IGNITION scan (Sako, Dec 8). Small caps moving TOGETHER = possible leak/theme start (PQC Nov 27 template).
import yfinance as yf, re, warnings; warnings.filterwarnings('ignore')
THEMES={
 'QUANTUM/PQC':'LAES ARQQ BTQ QUBT IONQ RGTI QBTS QMCO ZPTA WKEY AUID QTUM',
 'NUCLEAR':'OKLO SMR NNE LEU CCJ BWXT LTBR UEC UUUU DNN NXE',
 'SPACE':'ASTS RKLB LUNR RDW PL BKSY SPCE MNTS SATS FLY',
 'DRONES/DEFENSE':'RCAT UMAC ONDS DPRO AVAV KTOS PDYN AIRO',
 'AI POWER/FUEL CELL':'BE FCEL PLUG BLDP CBRS',
 'CRYPTO MINERS/AI HOSTING':'IREN CIFR WULF HUT CORZ BTDR APLD RIOT MARA CLSK BITF',
 'RARE EARTH/CRITICAL MIN':'MP USAR UAMY TMC NB CRML IDR PPTA',
 'OPTICS/PHOTONICS':'AXTI AAOI POET LWLG SIVE',
 'ROBOTICS':'SERV RR KNDI ARBE',
 'OBESITY/GLP-1':'VKTX TERN MTSR ALT GPCR STRO',
 'CANNABIS':'TLRY CGC ACB SNDL CRON MSOS OGI',
 'PSYCHEDELICS':'CMPS MNMD ATAI DFTV CYBN',
 'GENE EDITING':'CRSP NTLA BEAM EDIT PRME',
 'EVTOL/AIR TAXI':'JOBY ACHR EH EVTL BLDE',
 'ROBOTAXI/AUTONOMY':'PONY WRD MBLY KDK AUR',
 'BATTERIES/STORAGE':'QS SLDP EOSE FLNC ENVX AMPX',
 'CRYPTO POLICY':'COIN CRCL HOOD BLSH GLXY MSTR BTBT',
 'CHINA STIMULUS':'BABA PDD JD BIDU NIO XPEV LI',
 'GOLD/SILVER':'HL CDE AG EXK PAAS NGD',
 'COPPER':'TGB IE HBM ERO GUNN TMQ COPR FCX SCCO TECK',
 'LITHIUM':'ALB SQM LAC SGML PLL',
 'BIOTECH':'',
}
KW={'QUANTUM/PQC':r'quantum|crypt|secur','NUCLEAR':r'nuclear|uranium|fission|fusion','SPACE':r'space|satellit|orbit|rocket',
    'DRONES/DEFENSE':r'drone|unmanned|defen|aero','AI POWER/FUEL CELL':r'fuel cell|hydrogen|power|energy',
    'CRYPTO MINERS/AI HOSTING':r'bitcoin|digital|mining|data cent|compute','RARE EARTH/CRITICAL MIN':r'rare|lithium|mineral|metal|antimony',
    'OPTICS/PHOTONICS':r'photon|optic|laser','ROBOTICS':r'robot|autonom','BIOTECH':r'therap|bio|pharma|medic'}
T2={t:k for k,v in THEMES.items() for t in v.split()}
seen={}
for q in ('small_cap_gainers','day_gainers','aggressive_small_caps'):
    try:
        for x in yf.screen(q,count=100)['quotes']: seen[x['symbol']]=x
    except Exception as e: print('screen fail',q,e)
# Dec 31: Yahoo's ready-made lists leave out small NYSE American stocks, so IE +17% and TMQ +13% were invisible while copper ran. This list asks for every US stock up 8%+
try:
    q=yf.EquityQuery
    for x in yf.screen(q('and',[q('gt',['percentchange',8]),q('eq',['region','us']),q('lte',['intradaymarketcap',2e10]),q('gte',['intradayprice',1]),q('gt',['dayvolume',100000])]),sortField='percentchange',sortAsc=False,size=250)['quotes']: seen[x['symbol']]=x
except Exception as e: print('screen fail all-US',str(e)[:80])
rows=[]
for s,x in seen.items():
    p=x.get('regularMarketPrice') or 0; ch=x.get('regularMarketChangePercent') or 0; v=x.get('regularMarketVolume') or 0
    av=x.get('averageDailyVolume3Month') or 1; cap=x.get('marketCap') or 0; nm=(x.get('longName') or x.get('shortName') or '')
    if x.get('quoteType')!='EQUITY' or re.search(r'(W|WS|R|U)$',s) and len(s)>4 or p<1 or v*p<2e6 or ch<8 or cap>2e10: continue
    th=T2.get(s) or next((k for k,r in KW.items() if re.search(r,nm,re.I)),'other')
    rows.append((th,s,round(p,2),round(ch,1),round(v/av,1),round(cap/1e6),nm[:28]))
# Dec 12: names that match no theme get Yahoo's industry label, so 3+ names from an UNKNOWN theme can still ignite
oth=sorted((r for r in rows if r[0]=='other'),key=lambda r:-r[3])[:40]
for r in oth:
    try: ind=yf.Ticker(r[1]).info.get('industry') or ''
    except Exception: ind=''
    if ind:
        i=rows.index(r); rows[i]=(('BIOTECH' if re.search(r'biotech|pharma|drug',ind,re.I) else 'NEW: '+ind),)+r[1:]
from collections import defaultdict
g=defaultdict(list)
for r in rows: g[r[0]].append(r)
print('candidates',len(rows),'(price>=$1, >=$2M traded, >=+8%, no warrants/rights/units)')
for th,L in sorted(g.items(),key=lambda kv:-len(kv[1])):
    tag='🔥 IGNITION' if th not in('other','BIOTECH') and len(L)>=3 else ('🟡 pair' if th!='other' and len(L)==2 else '')
    print(f'{th} [{len(L)}] {tag}' + (' · ' + ' '.join(f'{r[1]} {r[3]:+}%' for r in sorted(L,key=lambda r:-r[3])[:6]) if tag else ''))
    for r in sorted(L,key=lambda r:-r[3])[:8]: print(f'   {r[1]:6} ${r[2]} {r[3]:+}% vol {r[4]}x cap ${r[5]}M  {r[6]}')
