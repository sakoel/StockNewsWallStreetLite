"""7pm check helper (Sako, Dec 30, 2026). Scores the day's radar alerts and lists the big movers that got no alert.
Usage: python3 nightly.py posts1.json [posts2.json ...]     (files saved from Discord: any JSON that holds messages with a timestamp and text)
Rule: an alert counts from the first price Sako could trade at: the minute of the alert, or the 9:30 open if it came before the market. Compared with the close."""
import datetime as dt, json, re, sys, time, warnings
import pandas as pd, yfinance as yf
warnings.filterwarnings('ignore')
NY = 'America/New_York'
KINDS = [('SQUEEZE WATCH', 'Squeeze'), ('EVENT PLAY', 'Event'), ('Theme scan', 'New group'), ('Volume spike', 'Volume spike'), ('HAPPENING NOW', 'Happening now'), ('STILL MOVING', 'Still moving'), ('NEW**', 'New')]
SKIP = r'SQUEEZE RESULT|SOURCE CHECK|Theme board|since we flagged it'


def texts(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from texts(v)
    elif isinstance(x, list):
        for v in x:
            yield from texts(v)


def messages(path):
    raw = open(path).read(); obj = json.JSONDecoder().raw_decode(raw[raw.index('{'):] if '{' in raw else raw)[0]; out = []
    def walk(o):
        if isinstance(o, dict) and 'timestamp' in o:
            out.append((pd.Timestamp(o['timestamp']).tz_convert(NY), '\n'.join(texts({k: v for k, v in o.items() if k != 'timestamp'}))))
        elif isinstance(o, dict):
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(obj); return out


def tickers(t):
    m = re.search(r'### (?:Watch: )?([^\n]+)', t)
    names = re.findall(r'[A-Z][A-Z0-9.]{0,7}', m.group(1)) if m else re.findall(r'\$([A-Z]{1,5})\b', t[:80])
    return [n for n in names if n != 'Big'][:6]


def main(paths):
    msgs = sorted({(w, t) for p in paths for w, t in messages(p)}, key=lambda x: x[0])
    spy = yf.download('SPY', period='5d', interval='1m', progress=False, auto_adjust=False)['Close']['SPY'].tz_convert(NY)
    day = spy.index[-1].date(); prev = [d for d in sorted(set(spy.index.date)) if d < day][-1]
    start = pd.Timestamp(dt.datetime.combine(prev, dt.time(16, 0)), tz=NY); end = pd.Timestamp(dt.datetime.combine(day, dt.time(16, 0)), tz=NY)
    todays = [(w, t) for w, t in msgs if start <= w < end and not re.search(SKIP, t)]
    al, seen = [], set()
    for w, t in todays:
        kind = next((n for k, n in KINDS if k in t), None)
        for x in tickers(t) if kind else []:
            if (x, kind) not in seen:
                seen.add((x, kind)); al.append((w, kind, x))
    alltext = '\n'.join(t for _, t in todays)
    print(f'DAY {day} | {len(todays)} posts, {len(al)} alerts to score (first one per stock and kind)')
    if al:
        d = yf.download(sorted({a[2] for a in al}), period='2d', interval='1m', prepost=True, progress=False, auto_adjust=False, group_by='column')
        C, H = d['Close'].copy(), d['High'].copy(); C.index = H.index = C.index.tz_convert(NY); rows = []
        open_ = pd.Timestamp(dt.datetime.combine(day, dt.time(9, 30)), tz=NY)
        for w, k, x in al:
            if x not in C: continue
            s = C[x].dropna(); s = s[(s.index >= max(w, open_)) & (s.index < end)]
            if len(s) < 2: continue
            rows.append((k, x, w.strftime('%H:%M'), s.iloc[0], 100 * (s.iloc[-1] / s.iloc[0] - 1), 100 * (H[x][s.index].max() / s.iloc[0] - 1)))
        R = pd.DataFrame(rows, columns='kind tick time price close best'.split())
        print(f'\nALL: {(R.close > 0).sum()} of {len(R)} closed higher than the alert | middle result {R.close.median():+.1f}% | best point (middle) {R.best.median():+.1f}%')
        for k, g in R.groupby('kind'):
            print(f'{k}: {(g.close > 0).sum()} of {len(g)} up, middle {g.close.median():+.1f}%')
        o = R.sort_values('close', ascending=False)
        print('\nBEST'); print(o.head(6).round(2).to_string(index=False)); print('\nWORST'); print(o.tail(6).round(2).to_string(index=False))
    q, got = yf.EquityQuery, []
    for op, v, asc in (('gt', 10, False), ('lt', -10, True)):
        r = None
        for wait in (0, 20, 60):                   # Yahoo refuses the screener now and then
            time.sleep(wait)
            try:
                r = yf.screen(q('and', [q(op, ['percentchange', v]), q('eq', ['region', 'us']), q('gte', ['intradaymarketcap', 1e8]), q('gte', ['intradayprice', 1]), q('gt', ['dayvolume', 200000])]), sortField='percentchange', sortAsc=asc, size=100)
                break
            except Exception as e:
                err = str(e)[:60]
        if r is None:
            print(f'\nBIG MOVERS: Yahoo refused the list ({err}). Use Stocklake get_market_movers instead, and compare its names with the posts.'); return
        got += [x for x in r['quotes'] if x['symbol'].isalpha() and not (len(x['symbol']) == 5 and x['symbol'][-1] in 'WRU') and (x.get('regularMarketPrice') or 0) * (x.get('regularMarketVolume') or 0) >= 5e6
                and pd.Timestamp(x.get('regularMarketTime') or 0, unit='s', tz='UTC').tz_convert(NY).date() == day]
    miss = [x for x in got if not re.search(rf"\b{x['symbol']}\b", alltext)]
    print(f'\nBIG MOVERS (10%+, over $100M, $5M+ traded): {len(got)}, no alert for {len(miss)}')
    for x in sorted(miss, key=lambda x: -abs(x['regularMarketChangePercent']))[:20]:
        print(f"{x['symbol']:6}{x['regularMarketChangePercent']:+7.1f}%  ${x['regularMarketPrice']:.2f}  worth ${(x.get('marketCap') or 0) / 1e6:,.0f}M  traded ${x['regularMarketPrice'] * x['regularMarketVolume'] / 1e6:,.0f}M  {(x.get('shortName') or '')[:34]}")


if __name__ == '__main__':
    main(sys.argv[1:])
