"""SETUP RADAR (Sako, Dec 25, 2026). After each close: which small, beaten-down stocks jumped WITH the stocks they usually move with?
Rules use only what was known that day, and every pick is logged and scored later (setups_log.csv), so there is no hindsight.
Lane "theme": 3+ close companions jumped the same day. Tested 2018-2026 on ~6,000 stocks, 973 cases: about 1 in 7 doubled within 3 months, most lost money.
Lane "news": jumped alone, but its own headline names a big company or the government (ASTS + Verizon, May 2024). NOT tested; the live log will tell.
A watchlist, not a buy signal.
Posts its own card (SETUPS_WEBHOOK if set, else SCANS_WEBHOOK). ASOF=YYYY-MM-DD does a dry run for a past day: prints only, saves nothing."""
import ast, csv, datetime as dt, json, os, re, sys, urllib.parse, warnings, xml.etree.ElementTree as ET
import numpy as np, pandas as pd, requests, yfinance as yf
warnings.filterwarnings('ignore')
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import fillday  # repairs days missing from Yahoo (Dec 29 was missing, so no card was posted)
LOG, STATE = os.path.join(H, 'setups_log.csv'), os.path.join(H, 'setups_state.json')
FIELDS = ['date', 'ticker', 'lane', 'group', 'close', 'day_pct', 'vol_x', 'below_high_pct', 'cap_m', 'peers', 'shares_1y_pct', 'news', 'headline']
MAX_CARDS, HOLD = 5, 63
ASOF = os.environ.get('ASOF', '')
BUYOUT = re.compile(r'\b(to be acquired|acquired by|buyout|take[- ]private|going private|per share in cash|merger agreement|tender offer)\b', re.I)
BIG = re.compile(r'\b(contract|award(ed|s)?|orders?|partner(s|ship)?|agreement|invest(s|ment)?|stake|approv(al|ed|es)|FDA|Pentagon|Army|Navy|Air Force|NASA|'
                 r'White House|government|Nvidia|Microsoft|Google|Amazon|Apple|Meta|OpenAI|Anthropic|selected|deal)\b', re.I)
NAMED = re.compile(r"\b(Pentagon|U\.?S\.? (Army|Navy|Air Force|Space Force|government)|Air Force|Army|Navy|NASA|DARPA|White House|Trump|Department of \w+|Defense Department|Energy Department|"
                   r"Nvidia|Microsoft|Google|Alphabet|Amazon|AWS|Apple|Meta|OpenAI|Anthropic|Tesla|SpaceX|Verizon|AT&T|T-Mobile|Boeing|Lockheed|Raytheon|Samsung|TSMC|Intel|AMD|Micron|"
                   r"Walmart|JPMorgan|Pfizer|Merck|Eli Lilly|Novo Nordisk|Oracle|Broadcom|IBM|Toyota|Palantir|Qualcomm)\b")
OFFER = re.compile(r'\b(public offering|direct offering|private placement|reverse (stock )?split|at-the-market|prices? .*offering)\b', re.I)
LISTY = re.compile(r'stocks? (to (buy|watch)|moving|that)|why .* (stock|shares)|shares (are|is) (trading|moving)|gainers|movers|top \d|premarket|after-hours', re.I)


def themes():
    """Theme names from ignition.py, read without running that scan."""
    for n in ast.parse(open(os.path.join(H, 'ignition.py')).read()).body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'THEMES':
            return {t: k.title().replace('Ai ', 'AI ').replace('/Pqc', ' and post-quantum') for k, v in ast.literal_eval(n.value).items() for t in v.split()}
    return {}


def universe():
    from yfinance import EquityQuery as Q
    out, caps = {}, [1e7, 2.5e7, 5e7, 1e8, 2e8, 4e8, 8e8, 1.5e9, 3e9, 6e9, 2e10]
    for ex in ('NMS', 'NGM', 'NCM', 'NYQ', 'ASE'):
        for a, b in zip(caps, caps[1:]):
            for off in range(0, 3000, 250):
                try:
                    q = yf.screen(Q('and', [Q('eq', ['exchange', ex]), Q('btwn', ['intradaymarketcap', a, b])]), size=250, offset=off, sortField='ticker', sortAsc=True).get('quotes', [])
                except Exception:
                    break
                for x in q:
                    s = x['symbol']
                    if x.get('quoteType') == 'EQUITY' and '-' not in s and not (len(s) == 5 and s[-1] in 'WRU'):
                        out[s] = (x.get('marketCap') or 0, x.get('longName') or x.get('shortName') or s)
                if len(q) < 250:
                    break
    return out


def find(C, V, i=-1):
    """The rule, on day i. Returns rows with the stock's own numbers and which of its 10 closest companions jumped too."""
    C, V = (C, V) if i == -1 else (C.iloc[:i + 1], V.iloc[:i + 1])
    if len(C) < 150:
        return []
    R = C.pct_change(fill_method=None); r = R.iloc[-1]
    ex = R.clip(-.5, .5).sub(R.clip(-.3, .3).mean(axis=1), axis=0)
    vol20 = V.iloc[-21:-1].mean(); dol20 = (C * V).iloc[-21:-1].mean(); dol = (C * V).iloc[-1]
    hi = C.iloc[-253:-1].max(); seen = C.iloc[-253:-1].notna().sum()
    vx = V.iloc[-1] / vol20; down = C.iloc[-2] / hi - 1
    hit = (r >= .10) & (r <= 3) & (vx >= 3) & (dol >= 2e6) & (down <= -.5) & (dol20 < 2e7) & (seen >= 120)
    names = np.array(C.columns); js = np.where(hit.fillna(False).values)[0]
    if not len(js):
        return []
    X = np.nan_to_num(ex.iloc[-121:-1].values); X = X - X.mean(0); sd = X.std(0)
    good = (sd > 0) & (np.nan_to_num(dol20.values) >= 3e5); sd[sd == 0] = 9e9; X = X / sd
    today, out = np.nan_to_num(ex.iloc[-1].values), []
    for j in js:
        k = X.T @ X[:, j] / len(X); k[~good] = -1; k[j] = -1
        top = np.argsort(-k)[:10]; mates = [m for m in top if k[m] >= .35 and today[m] >= .05]
        if True:
            out.append({'lane': 'theme' if len(mates) >= 3 else 'news', 't': names[j], 'close': float(C.iloc[-1, j]), 'pct': float(r.iloc[j]), 'vx': float(vx.iloc[j]), 'down': float(down.iloc[j]),
                        'mates': [(names[m], float(r.iloc[m])) for m in mates]})
    return out


def about(title, word, t):
    """Is this headline about the company? Case matters: ticker DUO is not Apple's iPhone Duo (Dec 28)."""
    return bool(re.search(rf'\b({re.escape(word)}|{re.escape(word.upper())}|{re.escape(word.title())})\b', title) if word != t else False) or bool(re.search(rf'\b{re.escape(t)}\b', title) if len(t) > 2 else re.search(rf'[$(:]\s?{re.escape(t)}\b', title))


def headline(t, name, day):
    """Newest headline that is really about this company, from the day itself or the 3 days before."""
    word = re.sub(r'[^A-Za-z0-9 ].*', '', name).split()
    word = next((w for w in word if len(w) > 2 and w.lower() not in ('the', 'american', 'first', 'united', 'global', 'new', 'national')), t)
    try:
        q = urllib.parse.quote(f'"{" ".join(name.split()[:2]).strip(",.")}" OR "{t}" stock when:4d' if not ASOF else f'"{" ".join(name.split()[:2]).strip(",.")}" after:{day - dt.timedelta(days=3)} before:{day + dt.timedelta(days=1)}')
        x = requests.get(f'https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en', timeout=15, headers={'User-Agent': 'Mozilla/5.0'})
        rows = []
        for it in ET.fromstring(x.content).iter('item'):
            title, src = it.findtext('title') or '', it.findtext('source') or ''
            title = title[:-len(src) - 3] if src and title.endswith(' - ' + src) else title
            when = pd.Timestamp(it.findtext('pubDate')).date()
            if when > day or (day - when).days > 3 or not about(title, word, t):
                continue
            rows.append((bool(BIG.search(title)) and not LISTY.search(title), not LISTY.search(title), title, src, it.findtext('link') or ''))
        if any(BUYOUT.search(r[2]) for r in rows):
            return 'buyout', '', ''
        rows.sort(key=lambda r: (r[1] and bool(NAMED.search(r[2])), r[0], r[1]), reverse=True)
        if rows and rows[0][1]:
            t0 = rows[0][2]
            return ('offer' if OFFER.search(t0) else 'named' if NAMED.search(t0) else 'big' if rows[0][0] else 'some'), rows[0][2][:150], rows[0][4]
    except Exception as e:
        print('news failed', t, str(e)[:80], file=sys.stderr)
        try:
            for n in yf.Ticker(t).news or []:
                n = n.get('content') or {}; title = n.get('title') or ''; when = pd.Timestamp(n.get('pubDate')).date()
                if 0 <= (day - when).days <= 3 and about(title, word, t) and not LISTY.search(title):
                    kind = 'buyout' if BUYOUT.search(title) else 'offer' if OFFER.search(title) else 'named' if NAMED.search(title) else 'big' if BIG.search(title) else 'some'
                    return kind, title[:150], (n.get('canonicalUrl') or {}).get('url') or ''
        except Exception:
            pass
        return 'failed', '', ''
    return 'none', '', ''


def dilution(t, day):
    """How much the share count grew in a year, or None if unknown."""
    try:
        s = yf.Ticker(t).get_shares_full(start=str(day - dt.timedelta(days=420)), end=str(day + dt.timedelta(days=1))).dropna()
        s.index = s.index.tz_localize(None); old = s[:pd.Timestamp(day - dt.timedelta(days=330))]
        return float(s.iloc[-1] / old.iloc[-1] - 1) if len(old) else None
    except Exception:
        return None


def score_log(rows, O, C):
    """Every logged setup, bought at the next open: result after HOLD sessions. Nothing is dropped."""
    done, spy = [], C['SPY'] if 'SPY' in C else None
    for r in rows:
        d, t = pd.Timestamp(r['date']), r['ticker']
        if t not in C or d not in C.index:
            continue
        i = C.index.get_loc(d)
        if i + HOLD >= len(C) or spy is None:
            continue
        e, w = O[t].iloc[i + 1], C[t].iloc[i + 1:i + HOLD + 1].dropna()
        if e > 0 and len(w):
            done.append((w.max() / e - 1 >= 1, w.iloc[-1] / e - 1, w.iloc[-1] / e > spy.iloc[i + HOLD] / O['SPY'].iloc[i + 1]))
    return done


def money(m):
    return f'${m / 1000:.1f}B' if m >= 1000 else f'${m:.0f}M'


def card(picks, day, follow, done, more):
    L = [f'### SETUP RADAR · {day:%a %b} {day.day}', '-# Small, beaten-down stocks that jumped with their group, or on their own big-name news.']
    if not picks:
        L += ['', 'No setups today.']
    for p in picks:
        L += ['', f"**${p['t']} +{p['pct'] * 100:.0f}%** · {p['group']}",
              f"${p['close']:.2f} · worth {money(p['cap'])} · {-p['down'] * 100:.0f}% below its high · {p['vx']:.0f}x normal volume",
              *(['Moving with: ' + ', '.join(f'{a} {b * 100:+.0f}%' for a, b in p['mates'][:4])] if p['lane'] == 'theme' else []),
              {'named': 'Own news: ', 'big': 'Own news: ', 'some': 'Headline: ', 'offer': 'Selling shares: '}.get(p['news'], '') + (f"[{p['head']}](<{p['link']}>)" if p['head'] else 'Could not check the news.' if p['news'] == 'failed' else 'No news of its own found, so it may just be following the group.')]
        if p['dil'] is not None and p['dil'] >= .25:
            L.append(f"Watch out: {p['dil'] * 100:.0f}% more shares than a year ago" + (', so each share owns less.' if p['dil'] < 20 else '.'))
    if more:
        L += ['', f'Also fit the rule: {", ".join(more[:10])}']
    if follow:
        L += ['', '**Since we flagged them** (last 20 days): ' + ', '.join(f'{t} {g * 100:+.0f}%' for t, g in follow[:8])]
    if done:
        n = len(done)
        L += ['', f"**Live score, 3 months later:** {n} setups, {sum(a for a, _, _ in done)} doubled at some point, typical result {np.median([b for _, b, _ in done]) * 100:+.0f}%, {sum(c for _, _, c in done)} beat SPY"]
    L += ['', '-# Past test: about 1 in 7 group jumps doubled, but most lost money. A watchlist, not a buy signal.']
    return '\n'.join(L)


def post(text):
    hook = os.environ.get('SETUPS_WEBHOOK') or os.environ.get('SCANS_WEBHOOK')
    if not hook:
        return
    part = ''
    for block in text.split('\n\n') + [None]:
        if block is None or len(part) + len(block) > 1900:
            if part:
                requests.post(hook, json={'content': part[:2000], 'allowed_mentions': {'parse': []}}, timeout=20).raise_for_status()
            part = ''
        if block:
            part += ('\n\n' if part else '') + block


def main():
    now = dt.datetime.now(dt.timezone.utc)
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    spy = yf.download('SPY', period='10d', progress=False, auto_adjust=True)
    last = spy.dropna().index[-1].date()
    if not ASOF and st.get('last') == str(last):
        print('setup radar: already done for', last); return
    if last == now.date() and now.hour < 21:
        print('setup radar: market still open'); return
    U = universe()
    if len(U) < 3000:
        print('setup radar: stock list incomplete', len(U)); return
    old = list(csv.DictReader(open(LOG))) if os.path.exists(LOG) else []
    tk = sorted(set(U) | {r['ticker'] for r in old}); o, c, v = [], [], []
    for i in range(0, len(tk), 300):
        d = yf.download(tk[i:i + 300] + ['SPY'] if not i else tk[i:i + 300], period='2y' if ASOF else '18mo', progress=False, auto_adjust=True, threads=8)
        o.append(d['Open']); c.append(d['Close']); v.append(d['Volume'])
    O, C, V = (pd.concat(x, axis=1).astype('float32') for x in (o, c, v))
    full = C.notna().mean(axis=1) > .4; O, C, V = O[full], C[full], V[full]
    if ASOF:
        O, C, V = O[:ASOF], C[:ASOF], V[:ASOF]
    days = [C.index[-1]] if ASOF else [x for x in C.index if str(x.date()) > st.get('last', '')][-3:]   # catch up on days a late or failed run missed
    if not days:
        print('setup radar: no newer full day than', st.get('last')); return
    for x in days:
        one_day(x, U, O[:x], C[:x], V[:x])


def one_day(ts, U, O, C, V):
    day, old = ts.date(), list(csv.DictReader(open(LOG))) if os.path.exists(LOG) else []
    stocks = [x for x in C.columns if x != 'SPY']
    T, hits = themes(), find(C[stocks], V[stocks])
    recent = {r['ticker'] for r in old if (day - dt.date.fromisoformat(r['date'])).days <= 28}
    for h in hits:
        h['cap'], h['name'] = U.get(h['t'], (0, h['t'])); h['cap'] /= 1e6
        ring = [h['t']] + [m for m, _ in h['mates']]; tags = [T[x] for x in ring if x in T]
        best = max(set(tags), key=tags.count) if tags else ''
        h['group'] = best if tags.count(best) * 2 >= len(ring) and h['lane'] == 'theme' else 'one group' if h['lane'] == 'theme' else 'its own news'   # only name a theme when half the group is in it
    hits = [h for h in hits if h['t'] not in recent]
    hits.sort(key=lambda h: (h['lane'] == 'theme', len(h['mates']), h['vx']), reverse=True)
    for h in hits[:40]:
        h['news'], h['head'], h['link'] = headline(h['t'], h['name'], day); h['dil'] = dilution(h['t'], day)
    for h in hits[40:]:
        h.update(news='unchecked', head='', link='', dil=None)
    hits = [h for h in hits if h['news'] != 'buyout' and (h['lane'] == 'theme' or h['news'] == 'named')]
    hits.sort(key=lambda h: ({'named': 3, 'big': 2, 'some': 1}.get(h['news'], 0), len(h['mates']), h['vx']), reverse=True)   # own news first: closest to the story
    follow = []
    for r in old:
        age = (day - dt.date.fromisoformat(r['date'])).days
        if 0 < age <= 28 and r['ticker'] in C and pd.Timestamp(r['date']) in C.index:
            g = C[r['ticker']].iloc[-1] / C[r['ticker']][r['date']] - 1
            if g == g:
                follow.append((r['ticker'], g))
    follow.sort(key=lambda x: -x[1])
    text = card(hits[:MAX_CARDS], day, follow, score_log(old, O, C), [h['t'] for h in hits[MAX_CARDS:]])
    print(text)
    if ASOF:
        return
    post(text)
    new = not os.path.exists(LOG)
    with open(LOG, 'a', newline='') as f:   # log ALL that fit, not only the ones shown
        w = csv.writer(f)
        if new:
            w.writerow(FIELDS)
        for h in hits:
            w.writerow([day, h['t'], h['lane'], h['group'], round(h['close'], 4), round(h['pct'] * 100, 1), round(h['vx'], 1), round(h['down'] * 100, 1), round(h['cap']),
                        ' '.join(m for m, _ in h['mates']), '' if h['dil'] is None else round(h['dil'] * 100), h['news'], h['head']])
    json.dump({'last': str(day)}, open(STATE, 'w'))


if __name__ == '__main__':
    main()
