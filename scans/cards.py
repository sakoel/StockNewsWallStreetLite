"""Turns the scans' text into cards that look like #wallstreet-lite (Sako, Dec 30, 2026). Plain words first, numbers second.
Claude's scheduled runs read these cards too, so every signal keeps its name: RETEST, REVIEW, CLUSTER, FALLEN ANGEL, BOTTOM CHECKLIST.
If a scan's text can't be understood, that part is posted as plain text, never dropped."""
import re, urllib.parse
GREEN, RED, GREY, BLUE, ORANGE = 0x2ECC71, 0xE74C3C, 0x95A5A6, 0x3498DB, 0xE67E22
WHEN = {'midday': '🕙 **MIDDAY SCAN**', 'preclose': '🕒 **BEFORE THE CLOSE**', 'close': '🔔 **AFTER THE CLOSE**'}


def chat(title):
    q = (f'Market scan: "{title}". Explain it like I\'m 5: what does it mean, does it matter, and what should I watch next? Check the latest news and prices first. '
         'Before answering, read my Google Doc "Market System RUNBOOK (scheduled runs)" for my rules and setups. Keep it short. Research only.')
    return '💬 **[Claude chat](https://claude.ai/new?q=' + urllib.parse.quote(q, safe='') + ')**'


def card(kind, head, title, body='', fields=(), color=GREY, foot='', when=''):
    d = (when + '\n' if when else '') + f'### {head}\n**{title}**' + (f'\n\n{body}' if body else '') + '\n\n' + chat(f'{head}: {title}')
    return dict(author=dict(name=f'Auto scan · {kind}'), description=d[:4000], color=color,
                fields=[dict(name=n, value=v[:1020], inline=i) for n, v, i in fields if v], footer=dict(text=(foot or 'Auto scan · unverified · research only')[:500]))


def cut(items, n, sep='\n'):
    return sep.join(items[:n]) + (f'{sep}+{len(items) - n} more' if len(items) > n else '')


def clean(name):
    name = re.sub(r'^NEW: ', '', name).strip()
    return name.title().replace('Ai ', 'AI ').replace('Reit', 'REIT').replace('Pqc', 'PQC').replace('Glp', 'GLP').replace('Evtol', 'eVTOL') if name.isupper() else name


def ignition(t):
    fire = [re.match(r'(.+?) \[(\d+)\].*?· (.+)', l) for l in t.splitlines() if 'IGNITION ·' in l or 'pair ·' in l]
    big = [m for m in fire if m and 'IGNITION' in m.group(0)]; small = [m for m in fire if m and 'IGNITION' not in m.group(0)]
    show = lambda m: '\n'.join(f'📈 **{a}** {b}' for a, b in re.findall(r'(\S+) (\+[\d.]+%)', m.group(3)))
    if not big:
        return [card('Groups', 'No group today', 'No 3 small stocks of the same kind are jumping together', cut([f'Two together: {clean(m.group(1))}, {m.group(3)}' for m in small], 3))] if small else []
    names = ' and '.join(clean(m.group(1)) for m in big[:3])
    return [card('Groups', f'{names}', f'{sum(int(m.group(2)) for m in big)} stocks of the same kind are jumping together', 'That often means one story is behind it. Most group jumps fade, so find the reason first.',
                 [(clean(m.group(1)), show(m), True) for m in big[:4]] + [('Two together', cut([f'{clean(m.group(1))}: {m.group(3)}' for m in small], 4), False)], GREEN)]


def bottom(t):
    m = re.search(r'BOTTOM CHECKLIST: ([A-Z ]+?) \((\d)/4', t)
    if not m and 'unavailable' in t:
        return [card('Market mood', 'No reading right now', 'Yahoo did not send the options data', 'The next scan tries again.', foot='BOTTOM CHECKLIST: not available this run')]
    if not m:
        raise ValueError('no checklist')
    g = lambda rx: (re.search(rx, t) or [None, None])[1]
    state, n, spy, zg, vix, cr, crn = m.group(1), int(m.group(2)), g(r'SPY ([\d.]+)'), g(r'zero-gamma ([\d.]+)'), g(r'VIX ([\d.]+)'), g(r'Credit \(HYG/IEF\) ([A-Z]+)'), g(r'Credit [^:]*: ([^|]+?) (?:\||$)')
    on = [a for a, b in (('VIX above 30', 'VIX>=30'), ('fear is higher now than later', 'VIX/VIX3M>=1.05'), ('SPY below the calm line', 'SPY<zero-gamma'), ('heavy bets on a drop', 'P/C spike')) if re.search(re.escape(b) + r"'?: True", t)]
    say = {'CALM': 'The market is calm', 'STRESS': 'The market is stressed', 'FLUSH': 'Panic selling', 'BOTTOM FORMING': 'A bottom may be forming'}.get(state, state.capitalize())
    f = [('SPY', f'${float(spy):,.2f}' if spy else '', True), ('Fear gauge (VIX)', f'{vix}' + (' · low' if float(vix) < 17 else ' · high' if float(vix) >= 25 else ' · normal') if vix else '', True),
         ('Risky company debt', {'SOFT': 'A bit weak', 'CRACKING': 'Breaking down', 'OK': 'Fine', 'FINE': 'Fine', 'FIRM': 'Strong'}.get(cr, (cr or '').capitalize()), True)]
    return [card('Market mood', say, f'{n} of 4 panic signs are on' + (': ' + ', '.join(on) if on else ''),
                 (f'SPY is {"above" if float(spy) >= float(zg) else "below"} ${float(zg):,.0f}, the line where swings tend to get {"smaller" if float(spy) >= float(zg) else "bigger"}.' if spy and zg else ''),
                 f, GREEN if n == 0 else ORANGE if n < 3 else RED, 'BOTTOM CHECKLIST: ' + re.sub(r'\s+', ' ', t.split('BOTTOM CHECKLIST: ')[1].split('flush signals')[0]).strip())]


def od2(t):
    pull = lambda k: re.findall(r"'([\w.\-]+)\*?': \(?(-?[\d.]+)", (re.search(k + r'[^{]*(\{.*?\})', t) or [0, ''])[1])
    down, up, etf = pull('DECLINERS'), pull('UP>=8%'), pull('ETFs')
    names = {'SMH': 'Chips', 'XLK': 'Tech', 'XLV': 'Health', 'XLF': 'Banks', 'XLY': 'Shopping', 'XLI': 'Industry', 'XLP': 'Staples', 'XLC': 'Media', 'XLU': 'Utilities', 'XLE': 'Energy', 'IGV': 'Software', 'QQQ': 'Nasdaq'}
    s = sorted(((float(v), names.get(k, k)) for k, v in etf), reverse=True)
    if not s and not down:
        raise ValueError('no screen')
    return [card('Big moves', 'Biggest drops and jumps', f'{len(down)} fell hard, {len(up)} jumped 8% or more',
                 'A big drop only counts as an overreaction if the news behind it turns out to be wrong. The 3:31pm check looks into that.',
                 [('Fell', cut([f'📉 **{a}** {b}%' for a, b in down], 10), True), ('Jumped', cut([f'📈 **{a}** +{b}%' for a, b in up], 10), True),
                  ('Kinds of stocks', 'Best: ' + ', '.join(f'{n} {v:+.1f}%' for v, n in s[:3]) + '\nWorst: ' + ', '.join(f'{n} {v:+.1f}%' for v, n in s[-3:][::-1]) if s else '', False)], BLUE)]


def levels(t):
    lv = re.findall(r'^(!! )?(\S+) \$([\d.]+) ([+\-][\d.]+)% · (BELOW|above) \$([\d.]+)', t, re.M)
    sp = re.findall(r'^(!! )?(\S+) \$([\d.]+) ([+\-][\d.]+)% · wrong \$([\d.]+) · (BROKEN|WATCH|ON TRACK)(.*)$', t, re.M)
    w2 = re.findall(r'^(\S+) \$([\d.]+) vs 200-wk \$([\d.]+) \(([+\-][\d.]+)%\)', t, re.M)
    if not lv or not sp:
        raise ValueError('no levels')
    crossed = [f'{x[1]} closed below ${x[5]}' for x in lv if x[0]] + [f'{x[1]} closed below ${x[4]}' for x in sp if x[0]]; back = [f'{x[1]} is back above ${x[4]}' for x in sp if 'back above' in x[6]]
    news = crossed + back
    g = lambda k: [f'**{x[1]}** ${x[2]} ({x[3]}%) · line ${x[4]}' for x in sp if x[5] == k]
    pb = re.search(r'PAPER BOOK \$([\d,]+) \(([+\-][\d.]+)%\) vs SPY ([+\-][\d.]+)%', t)
    day = re.search(r'close (\S+)', t)
    out = [card('Your lines', ', '.join([x.split()[0] for x in news][:5]) or 'All quiet', '. '.join(news[:5]) or 'Nothing crossed its line today',
                'A close below the line means: look at it again. It is not a sell signal by itself.' if crossed else '',
                [('Main watch levels', '\n'.join(f'{"🔴" if x[4] == "BELOW" else "🟢"} **{x[1]}** ${x[2]} ({x[3]}%) · line ${x[5]}' for x in lv), False),
                 ('Below their line', '\n'.join(g('BROKEN')), False), ('Close to their line', '\n'.join(g('WATCH')), False),
                 ('Fine', ', '.join(f'{x[1]} ${x[2]}' for x in sp if x[5] == 'ON TRACK'), False),
                 ('200-week average (long-term support)', '\n'.join(f'**{a}** ${b}, {"above" if float(d) >= 0 else "below"} by {abs(float(d)):.1f}%' for a, b, c, d in w2), True),
                 ('Paper account', f'${pb[1]} ({pb[2]}%)\nSPY {pb[3]}% since Dec 1' if pb else '', True)], RED if crossed else GREEN, f'Closes of {day[1]}' if day else '')]
    v = re.search(r'VIX ([\d.]+).*?signals: (.+)', t)
    if v and v[2].strip() != 'none':
        out.append(card('Fear signal', f'VIX {v[1]}', f'Signal {v[2].strip()} is on', 'Fear jumped. Check the market mood card.', color=RED))
    return out


def divergence(t):
    cl = re.findall(r'(!! )?DIVERGENCE CLUSTER (NEW|\(ongoing\)) · (\S+) votes (\S+): (.+)', t); fl = re.findall(r'^\s+(\S+)\s+5d.*-> (.+)$', t, re.M)
    if not fl:
        return []
    say = {'CAPEX_CUT': 'AI spending may be getting cut', 'CUT': 'rate cuts may be coming', 'RECESSION': 'the economy may be weakening', 'EASING': 'money may be getting easier', 'STRESS': 'stress is building in credit', 'HORMUZ': 'oil risk is rising', 'DEAL': 'a peace deal may be near'}
    new = [c for c in cl if c[1] == 'NEW']; c = (new or cl or [None])[0]
    return [card('Early warnings', c[4] if c else 'Small signs only', (f'{"New" if new else "Still"} warning: {say.get(c[3], c[3])}' if c else f'{len(fl)} market{"s" if len(fl) != 1 else ""} moving against the big picture'),
                 'Several related markets point the same way. It is an early sign, not a fact.' if c else 'One market alone does not mean much.',
                 [('What moved', '\n'.join(f'**{a}**: {b}' for a, b in fl[:8]), False)], ORANGE if new else GREY, ' | '.join(f'CLUSTER {x[1].strip("()")} {x[2]} votes {x[3]}' for x in cl))]


def retest(t):
    r = re.findall(r'!! RETEST (\S+): breakout (\S+) close ([\d.]+) \(([+\-]\d+)%.*?close ([\d.]+) · vol (\d+)% of breakout · day (\d+) · zone ([\d.]+)-([\d.]+)', t)
    line = lambda k: (re.search('^' + k + r'[^:\n]*: (.+)$', t, re.M) or [0, ''])[1]
    rev = re.findall(r'(\S+) closed ([\d.]+) < mid ([\d.]+)', line('REVIEW')); nb = re.findall(r'(\S+) (\+\d+)% vol ([\d.]+)x', line('NEW BREAKOUTS')); dr = re.findall(r'(\S+) (\+\d+)% since', line('DRIFTING'))
    leg = re.findall(r'(\S+) (\+\d+)% vs', line('2ND LEG')); gap = line('!! GAP FADE') or line('GAP FADE'); near = line('also back at their breakout price'); day = re.search(r'^date (\S+)', t, re.M)
    if not day:
        raise ValueError('no retest date')
    return [card('Retests', ', '.join(x[0] for x in r[:6]) or 'No retest today', f'{len(r)} strong stock{"s" if len(r) != 1 else ""} dipped back to where the jump started' if r else 'No strong stock is back at its breakout price',
                 'The quiet dip after a big jump is the setup. A close under the last number means the setup is in doubt. In our own test, most of these did not beat SPY.' if r else '',
                 [('RETEST', cut([f'**{a}** ${e} · jumped {d}% on {b[5:]} · trading {v}% as heavy · in doubt under ${lo}' for a, b, c, d, e, v, dd, lo, hi in r], 7), False),
                  ('New jumps to watch', cut([f'📈 **{a}** {b}% on {c}x volume' for a, b, c in nb], 6), True), ('Already up again, late', cut([f'**{a}** {b}%' for a, b in leg], 6), True),
                  ('REVIEW: fell too far', cut([f'{a} ${b} (under ${c})' for a, b, c in rev], 10, ', '), False), ('Still climbing after their jump', cut([f'{a} {b}%' for a, b in dr], 10, ', '), False),
                  ('Jump that failed, avoid', gap, False), ('Also back at the price', near, False)], GREEN if r else GREY, f'Closes of {day[1]}')]


def flow(t):
    g = lambda k: (re.search(k + r':? (.+)', t) or [0, ''])[1]
    hot = [l[3:] for l in t.splitlines() if l.startswith('!!')]; sh = sorted(re.findall(r'^(\S+) SI ([\d.]+)% DTC ([\d.]+)', t, re.M), key=lambda x: -float(x[1]))
    quiet, fallen = g('quiet volume'), g('fallen angels'); some = [x for x in (quiet, fallen) if x and x != 'none']
    return [card('Unusual trading', 'Something unusual' if hot or some else 'Nothing unusual', cut(hot, 3, '. ')[:240] if hot else 'No big hidden buying and no beaten-down stock exploding' if not some else 'See below', '',
                 [('Heavy trading, flat price', quiet if quiet != 'none' else '', False), ('FALLEN ANGEL', fallen if fallen != 'none' else '', False),
                  ('Most bet against', ', '.join(f'**{a}** {float(b):.0f}%' for a, b, _ in sh[:6]), False)], ORANGE if hot or some else GREY, 'Bet against = share of the stock sold short. High numbers can mean sharp moves both ways.')]


def news_tracker(t):
    a = [re.search(k + r' today: (.+)', t) for k in ('DROPS', 'POPS')]
    if not any(a):
        return []
    fix = lambda m: m[1].replace(' no news', ' (no news found)').replace(' other', '') if m else ''
    return [card('Moves we are tracking', 'Today\'s big moves', 'Logged so we can score them later', '', [('Drops', fix(a[0]), True), ('Jumps', fix(a[1]), True)])]


def basewatch(t):
    b = re.findall(r'^\s+BASE (.+?)\s{2,}(\S+)\s+\$([\d.]+)\s+-(\d+)% off high.*?5d ([+\-][\d.]+)%', t, re.M)
    return [card('Quiet and beaten down', ', '.join(x[1] for x in b[:6]) or 'None this week', f'{len(b)} stock{"s" if len(b) != 1 else ""} far below the high and trading quietly',
                 'These can run hard if their theme comes back. Many never do.', [('BASE', cut([f'**{a}** ${p} · {d}% below its high · {clean(th)} · 5 days {w}%' for th, a, p, d, w in b], 10), False)])]


MAKE = dict(ignition=ignition, bottom=bottom, od2=od2, levels=levels, divergence=divergence, retest=retest, flow=flow, news_tracker=news_tracker, basewatch=basewatch)
ORDER = ['levels', 'od2', 'ignition', 'retest', 'divergence', 'flow', 'news_tracker', 'basewatch', 'bottom']


def size(e):
    return len(e['author']['name']) + len(e['description']) + len(e['footer']['text']) + sum(len(f['name']) + len(f['value']) for f in e['fields'])


def messages(mode, parts):
    """parts = {script name: text}. Returns Discord message bodies: up to 10 cards and 5,500 characters each."""
    embeds, plain = [], []
    for k in sorted(parts, key=lambda k: ORDER.index(k) if k in ORDER else 99):
        try:
            if 'Traceback' in parts[k] or ' failed: ' in parts[k][:60]:
                raise ValueError('scan error')
            embeds += MAKE[k](parts[k])
        except Exception as e:
            plain.append(f'{k}: could not make a card ({str(e)[:60]})\n{parts[k][-900:]}')
    if embeds:
        embeds[0]['description'] = f'{WHEN.get(mode, "")}\n' + embeds[0]['description']
    out, cur = [], []
    for e in embeds:
        if cur and (len(cur) == 10 or sum(map(size, cur)) + size(e) > 5500):
            out.append(dict(embeds=cur)); cur = []
        cur.append(e)
    if cur:
        out.append(dict(embeds=cur))
    return out + [dict(content='```\n' + p[:1900] + '\n```') for p in plain]
