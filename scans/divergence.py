# DIVERGENCE SCAN (Sako, Dec 15). Early warning for 2027 regime shifts: flags markets moving AGAINST what the
# current regime says they should do (e.g. silver + 2y bonds rallying while the Fed still hikes = markets voting CUT).
# Expected directions live in config.json -> "divergence". Edit them when the regime changes; don't edit this code.
# 1 flag = NOTE. 2+ flags in one basket with the same tag = CLUSTER. A NEW cluster prints "!!" (Discord ping).
# Log -> divergence_log.csv (same folder) so an ongoing cluster pings once, not every day.
import json, os, sys, datetime as dt, warnings; warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); LOG = os.path.join(HERE, 'divergence_log.csv')
Z, CROSS_DAYS = 1.5, 5   # |z| of the 20-day move vs its own 1-year history; MA50 cross within the last N sessions


def series(close, key):
    if '/' in key:                                   # relative strength pair, e.g. IWM/SPY
        a, b = key.split('/'); return (close[a] / close[b]).dropna()
    return close[key].dropna()


def stats(s):
    if len(s) < 60: return None
    r20_all = s.pct_change(20).dropna()
    hist = r20_all.iloc[-252:-1] if len(r20_all) > 140 else None
    r20 = r20_all.iloc[-1]; r5 = s.iloc[-1] / s.iloc[-6] - 1
    z = (r20 - hist.mean()) / hist.std() if hist is not None and hist.std() > 0 else np.nan
    ma = s.rolling(50).mean(); side = np.sign(s - ma).dropna()
    recent = side.iloc[-(CROSS_DAYS + 1):]
    cross = int(side.iloc[-1]) if len(recent) > 1 and (recent.iloc[:-1] != side.iloc[-1]).any() else 0
    return dict(r5=r5, r20=r20, z=z, above=bool(side.iloc[-1] > 0), cross=cross)


def analyze(close, cfg):
    """Returns (flags, clusters). flags: (basket, key, tag, text, stats); clusters: {(basket, tag): [keys]}."""
    flags = []
    for basket, items in cfg['baskets'].items():
        for key, spec in items.items():
            try: st = stats(series(close, key))
            except KeyError: st = None
            if not st: continue
            exp, z = spec[0], st['z']
            if exp == 0:                             # either direction matters (oil, war), big moves only
                if not np.isnan(z) and abs(z) >= Z:
                    tag, text = (spec[1], spec[2]) if z > 0 else (spec[3], spec[4])
                    flags.append((basket, key, tag, text, st))
                continue
            against_z = not np.isnan(z) and z * exp <= -Z
            against_cross = st['cross'] == -exp
            if against_z or against_cross:
                flags.append((basket, key, spec[1], spec[2], st))
    clusters = {}
    for b, k, tag, _, _ in flags: clusters.setdefault((b, tag), []).append(k)
    return flags, {c: ks for c, ks in clusters.items() if len(ks) >= 2}


def report(flags, clusters, regime, prev_keys):
    out = [f"🧭 DIVERGENCE SCAN (regime {regime}): {len(flags)} flag(s), {len(clusters)} cluster(s)"]
    for (b, tag), ks in sorted(clusters.items()):
        new = f"{b}:{tag}" not in prev_keys
        out.append(f"{'!! ' if new else ''}DIVERGENCE CLUSTER {'NEW' if new else '(ongoing)'} · {b} votes {tag}: {', '.join(ks)}")
    for b, k, tag, text, st in flags:
        why = (f"z {st['z']:+.1f}" if not np.isnan(st['z']) else 'z n/a') + (' · MA50 cross ' + ('up' if st['cross'] > 0 else 'down') if st['cross'] else '')
        out.append(f"  {k:9} 5d {st['r5']*100:+5.1f}% 20d {st['r20']*100:+5.1f}% ({why}) -> {text}")
    if not flags: out.append('  all baskets behaving as the regime expects')
    return '\n'.join(out)


def selftest():
    """Synthetic check of the flag/cluster logic (no network). Run: python scans/divergence.py --selftest"""
    rng = np.random.default_rng(7); idx = pd.bdate_range(end='2026-12-15', periods=400)
    base = lambda drift: pd.Series(100 * np.exp(np.cumsum(rng.normal(drift, 0.007, 400))), idx)
    df = pd.DataFrame({k: base(0.0003) for k in ['SLV', 'TLT', 'UUP', 'SPY', 'IWM', 'BZ=F', 'MU']})
    for k in ['SLV', 'TLT']: df.loc[idx[-20:], k] *= np.linspace(1, 1.25, 20)      # rally against a "down" expectation
    df.loc[idx[-20:], 'BZ=F'] *= np.linspace(1, 1.30, 20)                           # oil spike, neutral expectation
    cfg = {'baskets': {'RATES': {'SLV': [-1, 'CUT', 'silver up'], 'TLT': [-1, 'CUT', 'bonds up'], 'UUP': [1, 'CUT', 'dollar down']},
                       'OIL': {'BZ=F': [0, 'HORMUZ', 'oil up', 'DEAL', 'oil down']}, 'AI': {'MU': [1, 'CAPEX_CUT', 'MU down']}}}
    flags, clusters = analyze(df, cfg)
    keys = {k for _, k, *_ in flags}
    checks = {'silver flagged': 'SLV' in keys, 'bonds flagged': 'TLT' in keys, 'oil spike tagged HORMUZ': any(k == 'BZ=F' and t == 'HORMUZ' for _, k, t, *_ in flags),
              'RATES CUT cluster': ('RATES', 'CUT') in clusters, 'new cluster pings': '!! DIVERGENCE CLUSTER NEW' in report(flags, clusters, 'A', set()),
              'ongoing cluster quiet': '!!' not in report(flags, clusters, 'A', {'RATES:CUT'})}
    for name, ok in checks.items(): print('OK  ' if ok else 'FAIL', name)
    raise SystemExit(0 if all(checks.values()) else 1)


if __name__ == '__main__':
    if '--selftest' in sys.argv: selftest()
    import yfinance as yf
    import fillday  # repairs days missing from Yahoo
    cfg = json.load(open(os.path.join(HERE, 'config.json')))['divergence']
    tickers = sorted({t for items in cfg['baskets'].values() for key in items for t in key.split('/')})
    close = yf.download(tickers, period='2y', progress=False, auto_adjust=True)['Close']
    flags, clusters = analyze(close, cfg)
    prev = pd.read_csv(LOG) if os.path.exists(LOG) else pd.DataFrame(columns=['date', 'clusters'])
    prev_keys = set(str(prev.clusters.iloc[-1]).split('|')) if len(prev) else set()
    print(report(flags, clusters, cfg.get('regime', '?'), prev_keys))
    missing = [t for t in tickers if t not in close or close[t].dropna().empty]
    if missing: print('  no data:', ', '.join(missing))
    row = dict(date=dt.date.today().isoformat(), clusters='|'.join(f'{b}:{t}' for b, t in sorted(clusters)),
               flags='|'.join(f'{k}:{t}' for _, k, t, *_ in flags))
    pd.concat([prev[prev.date != row['date']], pd.DataFrame([row])]).tail(400).to_csv(LOG, index=False)
