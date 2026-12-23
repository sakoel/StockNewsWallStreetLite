# FLOW SCAN (Sako, Dec 19, 2026). Runs at the close. Rules saved in the RUNBOOK ("MORE SETUPS").
#  1. QUIET VOLUME   : volume >= 5x the 20-day average but |move| < 2%  -> someone big trading without moving price (RFIL Dec 11 lesson)
#  2. RS LEADERS     : only on days SPY falls >= 1%: names within 3% of their 52-week high that closed green (Dec 2026 security rotation lesson)
#  4. FALLEN ANGEL : a stock 40%+ below its 52-week high jumps 15%+ on 3x+ volume (cap >= $300M) = possible big catalyst on a beaten-down name
#                     (WOLF Dec 17: Micron $600M deal). Claude's runs confirm the news, grade it, and check for a prior rumor/leak.
#  3. SHORT WATCH    : spec/holding names: short % of float + days to cover (Yahoo/FINRA, twice a month),
#                      borrow available + fee trend (iBorrowDesk, Interactive Brokers data), today's FINRA short-volume share.
#                      !! SQUEEZE WATCH = short >= 15% of float, days to cover >= 5, and borrow availability down >= 50% or fee up >= 50% over ~3 days.
import os, re, json, datetime as dt, warnings
import requests, yfinance as yf
import fillday  # repairs days missing from Yahoo
warnings.filterwarnings('ignore')
H = os.path.dirname(os.path.abspath(__file__))
cfg = json.load(open(os.path.join(H, 'config.json')))
U = set(re.search(r'U="""(.*?)"""', open(os.path.join(H, 'od2.py')).read(), re.S).group(1).split())
SPEC = list(cfg.get('spec_tracker', {}))
HOLD = list(cfg.get('levels', {}))
GAIN = set()
for q in ('day_gainers', 'small_cap_gainers'):
    try:
        for x in yf.screen(q, count=100)['quotes']:
            sy = x.get('symbol', '')
            if x.get('quoteType') == 'EQUITY' and (x.get('marketCap') or 0) >= 3e8 and '.' not in sy and '-' not in sy:
                GAIN.add(sy)
    except Exception:
        pass
tick = sorted(U | set(SPEC) | set(HOLD) | GAIN | {'SPY'})
AS_OF = os.environ.get('FLOW_AS_OF')  # testing only
d = yf.download(tick, period='1y', progress=False, auto_adjust=False)
if AS_OF:
    d = d[d.index <= AS_OF]
C, V = d['Close'], d['Volume']
ret = C.pct_change() * 100
avgv = V.rolling(20).mean().shift(1)
day = C.index[-1].date()
print(f'🌊 FLOW SCAN {day}')

quiet = []
for t in tick:
    if t == 'SPY' or t not in C:
        continue
    r, v, a = ret[t].iloc[-1], V[t].iloc[-1], avgv[t].iloc[-1]
    if a and a > 0 and v >= 5 * a and abs(r) < 2:
        quiet.append((v / a, f'{t} vol {v / a:.1f}x, move {r:+.1f}%, close {C[t].iloc[-1]:.2f}'))
for _, l in sorted(quiet, reverse=True)[:8]:
    print('!! QUIET VOLUME', l)
if not quiet:
    print('quiet volume: none')

hi52 = C.rolling(252, min_periods=60).max().shift(1).iloc[-1]
fa = []
for t in tick:
    if t == 'SPY' or t not in C or not hi52.get(t):
        continue
    r, v, a, pc = ret[t].iloc[-1], V[t].iloc[-1], avgv[t].iloc[-1], C[t].iloc[-2]
    if a and r >= 15 and v >= 3 * a and pc <= 0.6 * hi52[t]:
        fa.append(f'!! FALLEN ANGEL {t} {r:+.0f}% on {v / a:.1f}x vol · was {(pc / hi52[t] - 1) * 100:.0f}% off 52w high · close {C[t].iloc[-1]:.2f} - confirm the news')
for l in fa[:8]:
    print(l)
if not fa:
    print('fallen angels: none')

spy = ret['SPY'].iloc[-1]
if spy <= -1:
    hi = C.rolling(252, min_periods=120).max().iloc[-1]
    rs = [(float(ret[t].iloc[-1]), t) for t in tick if t != 'SPY' and t in C and hi.get(t) and C[t].iloc[-1] >= 0.97 * hi[t] and ret[t].iloc[-1] >= 0]
    rs.sort(reverse=True)
    print(f'RS LEADERS (SPY {spy:+.1f}%; within 3% of 52w high and green):', ' · '.join(f'{t} {r:+.1f}%' for r, t in rs[:12]) or 'none')
else:
    print(f'RS leaders: n/a (SPY {spy:+.1f}%, only runs on -1% days)')


def borrow(t):
    try:
        j = requests.get(f'https://iborrowdesk.com/api/ticker/{t}', timeout=10, headers={'User-Agent': 'Mozilla/5.0'}).json()
        rows = j.get('daily') or j.get('real_time') or []
        rows = [x for x in rows if x.get('available') is not None]
        if not rows:
            return None
        rows.sort(key=lambda x: str(x.get('date') or x.get('time')))
        now, old = rows[-1], rows[-4] if len(rows) >= 4 else rows[0]
        return float(now['available']), float(now.get('fee') or 0), float(old['available']), float(old.get('fee') or 0)
    except Exception:
        return None


def finra_short_share(syms):
    for back in range(0, 5):
        dd = day - dt.timedelta(days=back)
        try:
            r = requests.get(f'https://cdn.finra.org/equity/regsho/daily/CNMSshvol{dd:%Y%m%d}.txt', timeout=15)
            if r.status_code != 200:
                continue
            out = {}
            for line in r.text.splitlines()[1:]:
                p = line.split('|')
                if len(p) >= 5 and p[1] in syms and float(p[4] or 0) > 0:
                    out[p[1]] = float(p[2]) / float(p[4]) * 100
            return dd, out
        except Exception:
            continue
    return None, {}


names = [t for t in SPEC + HOLD if t in C]
fd, fs = finra_short_share(set(names))
print('SHORT WATCH (SI = short % float · DTC = days to cover, Yahoo/FINRA twice-monthly · borrow avail/fee vs ~3 days ago, iBorrowDesk · SV = FINRA short-volume share'
      + (f' {fd}' if fd else ', not reachable') + ')')
for t in names:
    try:
        i = yf.Ticker(t).info
        si, dtc = (i.get('shortPercentOfFloat') or 0) * 100, i.get('shortRatio') or 0
    except Exception:
        si, dtc = 0, 0
    b = borrow(t)
    bs = f'borrow {b[0]:,.0f} ({(b[0] / b[2] - 1) * 100:+.0f}%) fee {b[1]:.2f}% (was {b[3]:.2f}%)' if b and b[2] else 'borrow n/a'
    sv = f'SV {fs[t]:.0f}%' if t in fs else ''
    tight = b and b[2] and (b[0] <= 0.5 * b[2] or (b[3] and b[1] >= 1.5 * b[3]))
    tag = '!! SQUEEZE WATCH ' if si >= 15 and dtc >= 5 and tight else ''
    if AS_OF:
        continue
    if si >= 10 or tight or tag:
        print(f'{tag}{t} SI {si:.1f}% DTC {dtc:.1f} · {bs} {sv}'.strip())
print('(only names with SI >= 10% or tightening borrow are listed)')
