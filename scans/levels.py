# CLOSE LEVELS: holdings lines, spec tracker, 200-week lines, paper book, VIX signals A-C. Prints lines; ALERT lines start with "!!".
import yfinance as yf, json, os, warnings; warnings.filterwarnings('ignore')
import fillday  # repairs days missing from Yahoo
H = os.path.dirname(os.path.abspath(__file__)); C = json.load(open(os.path.join(H, 'config.json')))
names = sorted(set(C['levels']) | set(C['spec_tracker']) | set(C['paper_book']['positions']) | {'SPY', '^VIX', '^VIX3M'})
c = yf.download(names, period='3mo', progress=False, auto_adjust=False)['Close']
d0, d1 = c.index[-2].date(), c.index[-1].date()
def px(t): x = c[t].dropna(); return float(x.iloc[-1]), float(x.iloc[-2])
out = [f"📏 LEVELS · close {d1} (vs {d0})"]
for t, v in C['levels'].items():
    p, q = px(t); ln = v['below']; pct = 100 * (p / q - 1)
    st = 'BELOW' if p < ln else 'above'
    crossed = q >= ln > p
    out.append(f"{'!! ' if crossed else ''}{t} ${p:.2f} {pct:+.1f}% · {st} ${ln} ({v['why']}){' · CROSSED TODAY' if crossed else ''}")
out.append("🎯 SPEC TRACKER (wrong levels)")
for t, ln in C['spec_tracker'].items():
    p, q = px(t); crossed = q >= ln > p; back = q < ln <= p
    st = 'BROKEN' if p < ln else ('WATCH' if p < ln * 1.05 else 'ON TRACK')
    out.append(f"{'!! ' if crossed else ''}{t} ${p:.2f} {100*(p/q-1):+.1f}% · wrong ${ln} · {st}{' · NEWLY BROKEN' if crossed else ''}{' · back above' if back else ''}")
w = yf.download(C['two_hundred_week'], period='max', interval='1wk', progress=False, auto_adjust=False)['Close']
out.append("📉 200-WEEK")
for t in C['two_hundred_week']:
    try:
        x = w[t].dropna(); line = float(x.rolling(200).mean().iloc[-1]); p = px(t)[0] if t in c else float(x.iloc[-1])
        out.append(f"{t} ${p:.2f} vs 200-wk ${line:.2f} ({100*(p/line-1):+.1f}%)")
    except Exception:   # Dec 28: one empty Yahoo answer here hid every holdings line
        out.append(f"{t}: no price from Yahoo")
pb = C['paper_book']
eq = pb['cash'] + sum(n * px(t)[0] for t, n in pb['positions'].items())
spy = c['SPY'].dropna(); ref = float(spy.loc[pb['spy_ref_date']]) if pb['spy_ref_date'] in spy.index.strftime('%Y-%m-%d') else float(spy.iloc[0])
out.append(f"📈 PAPER BOOK ${eq:,.0f} ({100*(eq/pb['start']-1):+.2f}%) vs SPY {100*(float(spy.iloc[-1])/ref-1):+.2f}% since {pb['spy_ref_date']}")
v = c['^VIX'].dropna(); v3 = c['^VIX3M'].dropna(); vix = float(v.iloc[-1]); ratio = vix / float(v3.iloc[-1]); avg20 = float(v.tail(20).mean())
A = vix >= 30 and float(v.iloc[-21:-1].max()) < 30; B = ratio >= 1.05; Cc = vix >= 1.4 * avg20
sig = ' '.join(k for k, f in (('A', A), ('B', B), ('C', Cc)) if f) or 'none'
out.append(f"{'!! ' if A else ''}😨 VIX {vix:.2f} · VIX/VIX3M {ratio:.2f} · 20d avg {avg20:.2f} · signals: {sig}")
print('\n'.join(out))
