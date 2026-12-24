# POST-EARNINGS / BREAKOUT RETEST (Sako, Dec 19, 2026 - PANW lesson; rules in RUNBOOK "SETUP: POST-EARNINGS RETEST").
# Breakout day = close +7% or more on 2x+ the 20-day average volume ($2B+ caps).
# Watch each breakout for 10 sessions. Alerts:
#   ZONE       = breakout close down to MID (midpoint of the breakout day's move: prior close + half the gain). Scales with the move size.
#   !! RETEST  = (from day 2) today's low traded into the zone, close held at/above MID, volume <= 50% of breakout day
#   REVIEW     = closed below MID (gave back over half the move) -> not auto-failed: Sako + Claude decide on the close and price action
#               (heavy or quiet selling, wick vs close, VWAP/9 EMA reclaim, news intact). If judged broken: out next day, no second extension.
#   2ND LEG    = close 15%+ above the breakout close (don't chase)
# Universe = od2.py's list + today's market-wide gainers/actives ($2B+); market-wide names are remembered in retest_watch.csv.
import os, re, csv, datetime as dt, warnings
import yfinance as yf
import fillday  # repairs days missing from Yahoo
warnings.filterwarnings('ignore')
H = os.path.dirname(os.path.abspath(__file__))
WATCH = os.path.join(H, 'retest_watch.csv')
MOVE, VOLX, NEAR, HOLD, FAIL, LEG, DRY, DAYS = 7.0, 2.0, 3.0, -1.0, -3.0, 15.0, 0.5, 10

src = open(os.path.join(H, 'od2.py')).read()
U = set(re.search(r'U="""(.*?)"""', src, re.S).group(1).split())
extra = {}
if os.path.exists(WATCH):
    for r in csv.DictReader(open(WATCH)):
        extra[r['ticker']] = r['added']
for q in ('day_gainers', 'most_actives'):
    try:
        for x in yf.screen(q, count=100)['quotes']:
            s = x.get('symbol', '')
            if x.get('quoteType') == 'EQUITY' and (x.get('marketCap') or 0) >= 2e9 and '.' not in s and '-' not in s and s not in U:
                extra.setdefault(s, str(dt.date.today()))
    except Exception as e:
        print('screen fail', q, e)
cut = dt.date.today() - dt.timedelta(days=21)
extra = {k: v for k, v in extra.items() if dt.date.fromisoformat(v) >= cut}
tick = sorted(U | set(extra) | {'SPY'})
AS_OF = os.environ.get('RETEST_AS_OF')  # testing only: pretend today is this date
d = yf.download(tick, period='6mo', progress=False, auto_adjust=False)
if AS_OF:
    d = d[d.index <= AS_OF]
C, L, V, O = d['Close'], d['Low'], d['Volume'], d['Open']
ret = C.pct_change() * 100
avgv = V.rolling(20).mean().shift(1)
n = len(C)
# On a half-empty holiday market every stock looks "quiet", so volume is compared with how busy SPY is today (Dec 23: 17 false retests)
mk = min(1.0, max(0.3, float(V['SPY'].iloc[-1] / avgv['SPY'].iloc[-1]))) if 'SPY' in V and avgv['SPY'].iloc[-1] > 0 else 1.0
retest, failed, leg, live, new = [], [], [], [], []
for t in tick:
    if t not in C or C[t].dropna().empty:
        continue
    for i in reversed(range(max(21, n - 1 - DAYS), n)):
        r, v, a = ret[t].iloc[i], V[t].iloc[i], avgv[t].iloc[i]
        if not (r >= MOVE and a and v >= VOLX * a):
            continue
        bc, bv, bd = C[t].iloc[i], v, C.index[i].date()
        mid = C[t].iloc[i - 1] + (bc - C[t].iloc[i - 1]) / 2
        if i == n - 1:
            new.append(f'{t} +{r:.0f}% vol {v / a:.1f}x close {bc:.2f}')
            break
        path = C[t].iloc[i + 1:]
        if C[t].iloc[-1] < mid:
            failed.append(f'{t} closed {C[t].iloc[-1]:.2f} < mid {mid:.2f} (breakout {bd} close {bc:.2f}, vol {V[t].iloc[-1] / bv:.0%} of breakout)')
            break
        if (path / bc - 1).max() * 100 >= LEG:
            if (C[t].iloc[-2] / bc - 1) * 100 < LEG <= (C[t].iloc[-1] / bc - 1) * 100:
                leg.append(f'{t} +{(C[t].iloc[-1] / bc - 1) * 100:.0f}% vs {bd} breakout - 2nd leg, do not chase')
            break
        lo, cl, tv = L[t].iloc[-1], C[t].iloc[-1], V[t].iloc[-1]
        near = lo <= bc                              # it really came back to the breakout price
        held = cl >= mid
        dry = tv / mk <= DRY * bv and tv / mk <= a * 1.2     # quiet against the breakout day AND against a normal day
        sess = n - 1 - i
        if near and held and dry and sess >= 2:
            retest.append((bv / a, f'!! RETEST {t}: breakout {bd} close {bc:.2f} (+{r:.0f}%, {bv / a:.1f}x vol) · today low {lo:.2f} close {cl:.2f} · vol {tv / bv:.0%} of breakout · day {sess} · zone {mid:.2f}-{bc:.2f} · review on a close < {mid:.2f}'))
        else:
            live.append(f'{t} {bd} {bc:.2f} (mid {mid:.2f}) now {cl:.2f} ({(cl / bc - 1) * 100:+.0f}%) d{sess}')
        break  # newest breakout per ticker only

retest.sort(reverse=True)
more = [x[1].split()[2].rstrip(':') for x in retest[5:]]
retest = [x[1] for x in retest[:5]] + ([f'also back at their breakout price: {", ".join(more)}'] if more else [])      # strongest breakouts first
# GAP FADE (avoid): today opened >= 5% above yesterday's close on 3x+ volume but gave back over half the gap by the close.
fade = []
for t in tick:
    if t not in C or C[t].dropna().empty:
        continue
    pc, op, cl, v, a = C[t].iloc[-2], O[t].iloc[-1], C[t].iloc[-1], V[t].iloc[-1], avgv[t].iloc[-1]
    if pc and a and op >= 1.05 * pc and v >= 3 * a and cl < pc + (op - pc) / 2:
        fade.append(f'!! GAP FADE {t}: opened {(op / pc - 1) * 100:+.0f}%, closed {(cl / pc - 1) * 100:+.0f}% (gave back over half the gap) on {v / a:.1f}x vol - sellers into strength, avoid')
# DRIFT: breakouts 11-30 sessions ago that never closed below the breakout mid and are now 10%+ above it and above the 20-day EMA.
ema20 = C.ewm(span=20).mean().iloc[-1]
drift = []
for t in tick:
    if t not in C or C[t].dropna().empty:
        continue
    for i in reversed(range(max(21, n - 31), n - DAYS - 1)):
        r, v, a = ret[t].iloc[i], V[t].iloc[i], avgv[t].iloc[i]
        if not (r >= MOVE and a and v >= VOLX * a):
            continue
        bc = C[t].iloc[i]
        held = C[t].iloc[i + 1:].min() >= C[t].iloc[i - 1] + (bc - C[t].iloc[i - 1]) / 2
        up = (C[t].iloc[-1] / bc - 1) * 100
        if held and up >= 10 and C[t].iloc[-1] > ema20[t]:
            drift.append((up, f'{t} +{up:.0f}% since {C.index[i].date()} breakout (d{n - 1 - i})'))
        break
if not AS_OF:
  with open(WATCH, 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['ticker', 'added'])
    for k, v in sorted(extra.items()):
      w.writerow([k, v])
print('🔁 RETEST WATCH (breakout = +7% on 2x vol; zone = breakout close to mid of the move; retest = into zone on <=50% vol, day 2-10)')
print('date', C.index[-1].date(), '· universe', len(tick))
for l in retest:
    print(l)
if new:
    print('NEW BREAKOUTS today (watch for retest):', ' · '.join(new[:12]))
if leg:
    print('2ND LEG:', ' · '.join(leg[:8]))
if failed:
    print('REVIEW (closed below mid; decide on price action, not auto-fail):', ' · '.join(failed[:8]))
for l in fade:
    print(l)
if drift:
    print('DRIFTING (post-breakout drift, held the breakout):', ' · '.join(x for _, x in sorted(drift, reverse=True)[:10]))
print('watching', len(live), ':', ' · '.join(live[:15]) if live else 'none')
