# NEWS TRACKER (Sako, Dec 22, 2026): logs every big drop/pop with its reason, then scores it vs SPY 1/3/5/20 sessions later.
# Purpose: prove or kill NEWS PLAYBOOK v0 (RUNBOOK). Event = close-to-close move >= 7% on >= 2x the 20-day average volume.
# Scores are measured from the event day's close and are the stock's return MINUS SPY's. Completed sessions only.
import os, re, csv, json, statistics, datetime as dt, warnings
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
import requests, yfinance as yf
import fillday  # repairs days missing from Yahoo
warnings.filterwarnings('ignore')
H = os.path.dirname(os.path.abspath(__file__))
LOG = os.environ.get('TRACK_LOG', os.path.join(H, 'news_track.csv'))
AS_OF = os.environ.get('TRACK_AS_OF')   # testing only
MOVE, VOLX, WIDE = 7.0, 2.0, 8          # WIDE = this many same-direction events in one day -> "market-wide" day
F = ['date', 'ticker', 'dir', 'move', 'volx', 'reason', 'wide', 'close', 'x1', 'x3', 'x5', 'x20', 'headline']
REASONS = [('offering', r'offering|at-the-market|convertible|private placement|registered direct|dilut'),
           ('trial/FDA', r'\bfda\b|phase [123i]|trial|clinical'),
           ('earnings', r'earnings|quarter|\bq[1-4]\b|results|guidance|outlook|revenue|forecast'),
           ('deal', r'acqui|merger|buyout|takeover|partner|contract|agreement|collaborat|\bdeal\b|invest(s|ment)|selects?\b|award'),
           ('analyst', r'downgrad|upgrad|price target|initiat|analyst'),
           ('legal/probe', r'lawsuit|probe|investigat|subpoena|short.?seller|fraud')]


def reason(t, day):
    """Newest Yahoo headline from the event day or the day before that names the stock. Vague matches count as 'no news'."""
    try:
        r = requests.get(f'https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US',
                         headers={'User-Agent': 'Mozilla/5.0 news-radar'}, timeout=15)
        r.raise_for_status()
        items = ET.fromstring(r.content).findall('.//item')
    except Exception:
        return 'not checked', ''
    try:
        nm = (yf.Ticker(t).info.get('shortName') or '').split()
    except Exception:
        nm = []
    key = [t] + ([re.sub(r'\W', '', nm[0])] if nm and len(re.sub(r'\W', '', nm[0])) >= 4 else [])
    hits = []
    for it in items:
        title = it.findtext('title') or ''
        try:
            age = (day - parsedate_to_datetime(it.findtext('pubDate')).date()).days
        except Exception:
            continue
        if 0 <= age <= 1 and any(re.search(rf'\b{re.escape(k)}\b', title, re.I if k != t else 0) for k in key):
            hits.append(title)
    for name, rx in REASONS:
        for h in hits:
            if re.search(rx, h, re.I):
                return name, h[:110]
    return ('other', hits[0][:110]) if hits else ('no news', '')


def main():
    U = set(re.search(r'U="""(.*?)"""', open(os.path.join(H, 'od2.py')).read(), re.S).group(1).split())
    cfg = json.load(open(os.path.join(H, 'config.json')))
    U |= set(cfg.get('spec_tracker', {})) | set(cfg.get('levels', {}))
    if not AS_OF:
        for q in ('day_gainers', 'day_losers'):
            try:
                for x in yf.screen(q, count=100)['quotes']:
                    s = x.get('symbol', '')
                    if x.get('quoteType') == 'EQUITY' and (x.get('marketCap') or 0) >= 2e9 and s.isalpha():
                        U.add(s)
            except Exception as e:
                print('screen fail', q, e)
    rows = list(csv.DictReader(open(LOG))) if os.path.exists(LOG) else []
    d = yf.download(sorted(U | {r['ticker'] for r in rows} | {'SPY'}), period='6mo', progress=False, auto_adjust=True)
    if AS_OF:
        d = d[d.index <= AS_OF]
    now = dt.datetime.now(dt.timezone.utc)
    if not AS_OF and d.index[-1].date() == now.date() and now.hour < 21:   # session not finished
        d = d.iloc[:-1]
    C, V = d['Close'], d['Volume']
    days = [x.date().isoformat() for x in C.index]
    ret, av = C.pct_change(fill_method=None) * 100, V.rolling(20).mean().shift(1)
    today = days[-1]
    have = {(r['date'], r['ticker']) for r in rows}
    ev = []
    for t in C:
        r, v, a = ret[t].iloc[-1], V[t].iloc[-1], av[t].iloc[-1]
        if t != 'SPY' and a > 0 and abs(r) >= MOVE and v >= VOLX * a:
            ev.append((t, r, v / a))
    for t, r, vx in ev:
        if (today, t) in have:
            continue
        side = 'pop' if r > 0 else 'drop'
        n = sum((x[1] > 0) == (r > 0) for x in ev)
        why, head = reason(t, C.index[-1].date()) if not AS_OF else ('not checked', '')
        rows.append(dict(date=today, ticker=t, dir=side, move=f'{r:.1f}', volx=f'{vx:.1f}', reason=why, wide='Y' if n >= WIDE else 'N',
                         close=f'{C[t].iloc[-1]:.2f}', x1='', x3='', x5='', x20='', headline=head))
    for r in rows:
        if r['ticker'] not in C or r['date'] not in days:
            continue
        i, s, m = days.index(r['date']), C[r['ticker']], C['SPY']
        for k in (1, 3, 5, 20):
            if not r[f'x{k}'] and i + k < len(days):
                x = (s.iloc[i + k] / s.iloc[i] - m.iloc[i + k] / m.iloc[i]) * 100
                if x == x:
                    r[f'x{k}'] = f'{x:.1f}'
    with open(LOG, 'w', newline='') as f:
        w = csv.DictWriter(f, F); w.writeheader(); w.writerows(rows)

    new = [r for r in rows if r['date'] == today]
    print(f'📋 NEWS TRACKER {today} · {len(rows)} logged · score = move vs SPY after the event close')
    for side in ('drop', 'pop'):
        x = sorted((r for r in new if r['dir'] == side), key=lambda r: -abs(float(r['move'])))
        if x:
            print(f"{side.upper()}S today{' (MARKET-WIDE DAY)' if x[0]['wide'] == 'Y' else ''}: " + ' · '.join(f"{r['ticker']} {float(r['move']):+.0f}% {r['reason']}" for r in x[:8]))
    if not new:
        print('no new events')
    if C.index[-1].weekday() == 4 or AS_OF:
        print('SCORECARD after 5 sessions (n under 30 = too early to trust)')
        for side in ('drop', 'pop'):
            done = [r for r in rows if r['dir'] == side and r['x5']]
            for lab, sel in [('all', done), ('market-wide day', [r for r in done if r['wide'] == 'Y'])] + \
                            [(c, [r for r in done if r['reason'] == c]) for c in [n for n, _ in REASONS] + ['other', 'no news']]:
                if sel:
                    v = [float(r['x5']) for r in sel]
                    print(f"  {side} {lab}: n={len(v)} beat SPY {100 * sum(z > 0 for z in v) / len(v):.0f}% median {statistics.median(v):+.1f}%")


if __name__ == '__main__':
    main()
