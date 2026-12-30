# AUTO SCANS (Sako, Dec 12): runs the deterministic scans and posts results to Discord, so Claude's runs only read them.
# Modes: midday (ignition + bottom checklist) · preclose (overreaction + ignition + bottom) · close (levels + bottom + divergence + retest + flow + news tracker; Fri adds base watch)
import subprocess, sys, os, json, datetime as dt, requests
H = os.path.dirname(os.path.abspath(__file__))
HOOK = os.environ.get('SCANS_WEBHOOK', ''); PING = os.environ.get('PING_USER_ID', '')
mode = sys.argv[1] if len(sys.argv) > 1 else 'close'
et = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(hours=5)
# -I keeps outside modules out, but it also hides this folder, so fillday.py could not be found (Dec 23): add the folder back
RUN = 'import sys, os, runpy; f = sys.argv[1]; sys.path.insert(0, os.path.dirname(f)); sys.argv = [f]; runpy.run_path(f, run_name="__main__")'
plan = {'midday': ['ignition.py', 'bottom.py'], 'preclose': ['od2.py', 'ignition.py', 'bottom.py'],
        'close': ['levels.py', 'bottom.py', 'divergence.py', 'retest.py', 'flow.py', 'news_tracker.py'] + (['basewatch.py'] if et.weekday() == 4 else [])}[mode]
parts, alerts, raw = [], [], {}
for s in plan:
    try:
        r = subprocess.run([sys.executable, '-I', '-c', RUN, os.path.join(H, s)], capture_output=True, text=True, timeout=600, cwd=H)
        txt = '\n'.join(l for l in (r.stdout or r.stderr).splitlines() if 'crumb' not in l.lower() and 'delisted' not in l.lower()
                        and 'Failed download' not in l and not l.startswith('[')).strip()
    except Exception as e:
        txt = f'{s} failed: {e}'
    if s == 'ignition.py':   # keep it short: header + groups with 2+ names
        keep = [l for l in txt.splitlines() if l.startswith('candidates') or 'IGNITION' in l or 'pair' in l]
        txt = '🔥 IGNITION SCAN\n' + ('\n'.join(keep) or 'no theme groups')
    if s == 'od2.py':
        txt = '🩸 OVERREACTION SCREEN\n' + txt
    for l in txt.splitlines():
        if l.startswith('!!') or 'IGNITION' in l and '🔥 IGNITION SCAN' not in l or ('BOTTOM CHECKLIST: ' in l and ('FLUSH' in l or 'BOTTOM FORMING' in l)):
            alerts.append(l)
    parts.append(txt); raw[s[:-3]] = txt
head = f"🤖 **AUTO SCAN · {mode.upper()} · {et:%a %b %d %H:%M} ET**" + (f"\n<@{PING}> ⚠️ " + ' | '.join(a.strip('! ')[:90] for a in alerts[:4]) if alerts and PING else (f"\n⚠️ " + ' | '.join(a.strip('! ')[:90] for a in alerts[:4]) if alerts else ''))
body = head + '\n```\n' + '\n\n'.join(parts) + '\n```'
print(body)
if HOOK:   # cards like #wallstreet-lite (Dec 30); the full text above stays in the server log
    sys.path.insert(0, H)
    import cards, time
    msgs = cards.messages(mode, raw)
    if alerts and PING:
        msgs[0]['content'] = f'<@{PING}>'
    for m in msgs:
        r = requests.post(HOOK, json={**m, 'username': 'Auto Scan', 'allowed_mentions': {'users': [PING] if PING else []}}, timeout=20)
        if r.status_code >= 400:   # a card Discord refuses still goes out as text
            print('card refused', r.status_code, r.text[:200])
            requests.post(HOOK, json={'content': '\n'.join(e['description'] for e in m.get('embeds', []))[:1950], 'allowed_mentions': {'parse': []}}, timeout=20)
        time.sleep(1)
if mode == 'close':   # the setup radar posts its own card (Dec 25)
    try:
        r = subprocess.run([sys.executable, '-I', '-c', RUN, os.path.join(H, 'setups.py')], capture_output=True, text=True, timeout=2400, cwd=H)
        print(r.stdout[-3000:], r.stderr[-1500:] if r.returncode else '')
    except Exception as e:
        print('setups.py failed:', e)
