"""Fixed test set of real headlines. Run `python test_radar.py` before changing settings; every line must say OK."""
import os
os.environ.setdefault("DISCORD_WEBHOOK", "")
import news_radar as n
n.load_names([(895419, "WOLF", "Wolfspeed, Inc."), (723125, "MU", "Micron Technology Inc"), (1, "TGT", "Target Corp"),
              (2, "BMNR", "Bitmine Immersion Technologies"), (3, "IMMR", "Immersion Corp"), (4, "J", "Jacobs Solutions Inc."),
              (5, "PBAM", "Private Bancorp of America"), (6, "VABK", "Virginia National Financial Corp"), (7, "NDAQ", "Nasdaq, Inc."),
              (8, "NESR", "National Energy Services Reunited Corp.")])

YAHOO, GNEWS, WIRE, REDDIT = "feeds.finance.yahoo.com", "news.google.com", "globenewswire", "reddit.com"
CASES = [
    # (title, source, expected kind or None, expected scoop?)
    ("Exclusive-Anthropic plans announcement around the security of post-quantum encryption, sources say - Reuters", GNEWS, "RUMOR", True),
    ("Tesla and SpaceX aiming to announce merger by Christmas, sources say - CNBC", GNEWS, "RUMOR", True),
    ("Meta nears AI chip deals worth tens of billions with Crux AI, Google - Bloomberg", GNEWS, "RUMOR", True),
    ("Meta nears AI chip deals with Google - WinBuzzer", GNEWS, "RUMOR", False),          # same rumor, weak source alone
    ("Firefly Aerospace (NASDAQ: FLY) signs $1.3 billion engine agreement with AST SpaceMobile", WIRE, "DEAL", True),
    ("Acme Robotics (NYSE: ACMR) wins $400 million Army contract", WIRE, "DEAL", True),
    ("Cerebras and NVIDIA collaborate to accelerate agentic inference", WIRE, "DEAL", False),  # collaboration, no $
    ("IREN announces $2 billion at-the-market offering - Reuters", GNEWS, "RISK", True),      # dilution on a holding
    ("US weighs new chip export ban on China, sources say - Reuters", GNEWS, "RUMOR", True),
    ("NSA advisory urges faster post-quantum encryption upgrades - Associated Press", GNEWS, "THEME", True),
    ("Two Reasons To Stay Away From Broadcom Stock Now", YAHOO, None, False),
    ("Bloom Energy Stock Has Soared More Than 30% in 2 Days. Here's What I Think of It Now.", YAHOO, None, False),
    ("IonQ Lost 25%: Near 200% Gains to Materialize According to This Wall Street Pro", YAHOO, None, False),
    ("Is Nvidia a buy right now?", YAHOO, None, False),
    ("Local bakery opens new store", YAHOO, None, False),
    ("Micron and Wolfspeed Announce $600 Million Strategic Collaboration", YAHOO, "DEAL", True),   # Dec 19: WOLF lesson
    ("Analysts raise price Target on chip stocks", YAHOO, None, False),
    ("Bitmine Immersion Technologies (BMNR) Announces ETH Holdings Reach 6.1 Million Tokens", YAHOO, None, False),   # Dec 21
    ("TMRW SPORTS ANNOUNCES SERIES B FUNDING ROUND WITH $1.2 BILLION VALUATION", YAHOO, None, False),
    ("Nscale Investigates Partial Structural Collapse at West Virginia Data Centre Site for Anthropic", YAHOO, "RISK", False),
    ("Cyberattacks Are Suddenly Everywhere, and CEOs Are Printing Records on Paper - WSJ", GNEWS, "THEME", True),   # Dec 22 miss
    ("Iron Mountain (NYSE: IRM) wins $300 million federal records contract", WIRE, "DEAL", True),
    ("Elon Musk: Tesla FSD will soon let you fall asleep at your destination", YAHOO, None, False),
]
fails = 0
for title, src, kind, scoop in CASES:
    c = n.classify(title, "", src)
    got_kind, got_scoop = (c["kind"] if c else None), (n.is_scoop(c, 1) if c else False)
    ok = got_kind == kind and got_scoop == scoop
    fails += not ok
    print("OK  " if ok else "FAIL", f"{title[:70]:70} kind={got_kind} scoop={got_scoop}" + ("" if ok else f"  (want {kind}/{scoop})"))

# grouping: 5 rewordings of one story must become 1 story; a different Meta story stays separate
T = ["Meta nears AI chip, cloud deals worth billions: sources", "AI Chips: Meta Nears Two Deals to Rent Google Tensor Processing Units",
     "Meta reportedly nears a Google chip lease that would eat most of Crux's 2027 capacity", "Meta Nears Big AI Chip-Leasing Deal With Crux AI",
     "Google TPU Lease: Meta Nears Deal for 75% of Blackstone-Backed Crux AI Capacity", "Meta and Microsoft join talks for AI data centers in Japan"]
groups = []
for t in T:
    c = n.classify(t, "", GNEWS); w, k = n.words(t), (c["tick"][0], c["kind"])
    for g in groups:
        if n.same_story(w, g[0], k, g[1]):
            g[0] |= w; g[2] += 1; break
    else:
        groups.append([w, k, 1])
ok = [g[2] for g in groups] == [5, 1]
fails += not ok
print("OK  " if ok else "FAIL", f"story grouping -> {[g[2] for g in groups]} (want [5, 1])")
# squeeze watch: Dec 21 XRX numbers must fire at 12:10 ET; weak volume, tiny cap, watched and skipped names must not
XQ = dict(symbol="XRX", quoteType="EQUITY", regularMarketPrice=0.95, regularMarketChangePercent=26.7, regularMarketVolume=10.4e6,
          averageDailyVolume3Month=8.02e6, marketCap=134e6, regularMarketDayHigh=1.02, shortName="Xerox Holdings")
import pandas as pd
days = pd.to_datetime(["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"]).tz_localize("America/New_York")
daily = pd.DataFrame({"Close": [1.07, 1.0, 0.9, 0.76], "Stock Splits": [0, 0, 0, 0]}, index=days)
bars = pd.DataFrame({"High": [1.10, 1.30], "Low": [0.9, 0.76]}, index=days[:2])
PAPER = dict(day="2026-12-21", px=0.95)
split = daily.assign(**{"Close": daily.Close * 10, "Stock Splits": [0, 0, 0.1, 0]})
CHECKS = [
    ("XRX Dec 21 fires", list(n.pick_squeezes([XQ], 160)) == ["XRX"]),
    ("weak volume ignored", not n.pick_squeezes([{**XQ, "regularMarketVolume": 6e6}], 160)),
    ("market cap under $75M ignored", not n.pick_squeezes([{**XQ, "marketCap": 50e6}], 160)),
    ("falling stock ignored", not n.pick_squeezes([{**XQ, "regularMarketChangePercent": -20}], 160)),
    ("watched / recent names ignored", not n.pick_squeezes([{**XQ, "symbol": "IREN"}, XQ], 160, {"XRX"})),
    ("result scored", n.squeeze_result(PAPER, bars, daily) == dict(high=36.8, low=-20.0, d1=5.3, d3=-20.0)),
    ("result waits for 3 sessions", n.squeeze_result(PAPER, bars, daily.iloc[:3]) is None),
    ("reverse split handled", n.squeeze_result(PAPER, bars * 10, split)["d3"] == -20.0),
    ("text fits Discord", len(n.squeeze_text("XRX", n.pick_squeezes([XQ], 160)["XRX"], {}, False, 1, "x" * 300)) < 1900),
]
# Dec 22 replay: closes/volume of the day the radar missed ANT and IREN
DAY = {"ANT": (-7.2, 137.85, 0.8), "IREN": (-8.6, 12.34, 1.0), "AXTI": (-15.0, 34.58, 1.2), "NVDA": (-4.6, 134.93, 0.6), "NBIS": (-6.0, 1.0, 1.1)}
hit = {t: v for t, v in DAY.items() if n.is_mover(t, v[0], v[2])}
def _st(**k): return {**dict(count=0, night=0, news=0, moves=0), **k}
_a = lambda score, kind: (score, "x", None, None, None, kind)
junk = [_a(9, "news")] * 10
CHECKS += [
    ("ANT, IREN, AXTI fire on normal volume; NVDA -4.6% and NBIS do not", set(hit) == {"ANT", "IREN", "AXTI"}),
    ("no repeat at the same level", not n.vip_due(hit, {t: v[0] for t, v in hit.items()})),
    ("repeat after 4 more points", list(n.vip_due({"IREN": (-9.1, 1, 1)}, {"IREN": -5.0})) == ["IREN"]),
    ("vip posts even with every budget used", len(n.pick_alerts([_a(100, "vip")], _st(count=99, news=99, moves=99, night=99), True, False)) == 1),
    ("junk news capped before the open", len(n.pick_alerts(junk, _st(), True, True)) == 3),
    ("used-up news budget does not block price moves", len(n.pick_alerts([_a(15, "move")], _st(count=8, news=8), True, False)) == 1),
    ("vip text fits Discord", len(n.vip_text({t: (-12.3, 1234.56, 10.1) for t in n.VIP}, lambda t: "x" * 300)) < 1900),
]
# Dec 22: Anthropic's crypto notes -> Zcash +30%, CYPH. Real headlines and real 5-minute ZEC prices (14:00-14:55 ET).
_sec = lambda t: (n.ai_lab(t) or [None])[0]
ZEC = [599.8, 599, 598.5, 598, 599, 600, 601.4, 602, 601, 601.4, 602.0, 635.5, 657.7]
_h = dict(ai_hits={}, coin_heads={}, ai_n=0)
n.note_ai(_h, "Zcash Price Rallies 17% After Anthropic Praises Its Cryptographic Design - BeInCrypto", "l", "x", 1000)
one = n.ai_alerts(_h, 1000, "d")
n.note_ai(_h, "Zcash surges 25%, bitcoin edges higher after Anthropic publishes post-quantum research notes - The Block", "l", "x", 1060)
two = n.ai_alerts(_h, 1060, "d"); three = n.ai_alerts(_h, 1120, "d")
CHECKS += [
    ("Zcash headline tagged", _sec("Zcash surges 25%, bitcoin edges higher after Anthropic publishes post-quantum research notes") == "Zcash / privacy coins"),
    ("Bitcoin headline tagged", _sec("Bitcoin rallies after Anthropic puts Claude research on GitHub") == "crypto"),
    ("plain Anthropic stock story ignored", _sec("Why Anthropic Stock Just Dropped Again") is None),
    ("other lab news without a sector ignored", _sec("Anthropic releases Claude Opus 5.6") is None),
    ("3D tool tagged", _sec("Anthropic launches Claude 3D Builds") == "design / 3D"),
    ("one small source waits, second source posts once", (len(one), len(two), len(three)) == (0, 1, 0) and "$CYPH" in two[0]),
    ("ZEC jump fires at 14:55", list(n.coin_moves({"ZEC": ZEC})) == ["ZEC"]),
    ("quiet ZEC does not", not n.coin_moves({"ZEC": ZEC[:12] + [612]})),
]
for name, ok in CHECKS:
    fails += not ok
    print("OK  " if ok else "FAIL", "check:", name)
TOTAL = len(CASES) + 1 + len(CHECKS)
print(f"\n{TOTAL - fails}/{TOTAL} passed")
raise SystemExit(1 if fails else 0)
