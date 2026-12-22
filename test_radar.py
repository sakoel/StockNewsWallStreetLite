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
def _st(**k): return {**dict(count=0, night=0, news=0, moves=0), **k}
_a = lambda score, kind: (score, "x", None, None, None, kind)
CHECKS += [("junk news capped before the open", len(n.pick_alerts([_a(9, "news")] * 10, _st(), True, True)) == 3)]
# Dec 22: Anthropic's crypto notes -> Zcash +30%, CYPH. Real headlines and real 5-minute ZEC prices (14:00-14:55 ET).
_sec = lambda t: (n.ai_lab(t) or [None])[0]
_h = dict(ai_hits={}, ai_n=0)
n.note_ai(_h, "Zcash Price Rallies 17% After Anthropic Praises Its Cryptographic Design - BeInCrypto", "l", "x", 1000)
one = n.ai_alerts(_h, 1000, "d")
n.note_ai(_h, "Zcash surges 25%, bitcoin edges higher after Anthropic publishes post-quantum research notes - The Block", "l", "x", 1060)
two = n.ai_alerts(_h, 1060, "d"); three = n.ai_alerts(_h, 1120, "d")
CHECKS += [
    ("Zcash headline tagged", _sec("Zcash surges 25%, bitcoin edges higher after Anthropic publishes post-quantum research notes") == "Zcash / quantum-safe crypto"),
    ("Bitcoin headline tagged", _sec("Bitcoin rallies after Anthropic puts Claude research on GitHub") == "crypto"),
    ("plain Anthropic stock story ignored", _sec("Why Anthropic Stock Just Dropped Again") is None),
    ("other lab news without a sector ignored", _sec("Anthropic releases Claude Opus 5.6") is None),
    ("3D tool tagged", _sec("Anthropic launches Claude 3D Builds") == "design / 3D"),
    ("one small source waits, second source posts once", (len(one), len(two), len(three)) == (0, 1, 0) and "$CYPH" in two[0] and "$LAES" in two[0]),
]
_hl = lambda *ts: [st0 := dict(hl=[]), [n.hl_note(st0, t, "l", 1000 + i, "x", 1000 + i) for i, t in enumerate(ts)]][0]["hl"]
Z = _hl("Zcash surges 25%, bitcoin edges higher after Anthropic publishes post-quantum research notes - The Block")[0]
X = _hl("Congress passes AI chip export bill - Reuters")[0]
CHECKS += [
    ("Zcash headline checks CYPH and the PQC names", {"ZEC", "CYPH", "LAES", "ARQQ", "BTQ"} <= set(Z["named"] + Z["tied"])),
    ("PQC headline checks Zcash and CYPH", {"ZEC", "CYPH"} <= set(_hl("JPMorgan sets July target for post-quantum encryption work - Reuters")[0]["tied"])),
    ("names that moved are listed, quiet ones are not", n.judge(Z, {"ANT": -0.5, "ZEC": 25.0, "CYPH": 15.8, "LAES": 0.4}, -0.4) == (["ZEC"], ["CYPH"])),
    ("nothing moving = no post", n.judge(X, {t: 0.5 for t in X["tied"]}, 0.2) is None),
    ("topic headline posts when its group moves", n.judge(X, {"NVDA": -4.6, "MU": -3.6, "AXTI": -15.0, "TSM": 0.1}, -0.4) == (["AXTI", "NVDA", "MU"], [])),
    ("a market-wide drop alone is not the headline", n.judge(X, {t: -3.2 for t in X["tied"]}, -3.0) is None),
    ("same story from two sites is one headline", len(_hl("Micron and Wolfspeed Announce $600 Million Strategic Collaboration", "Micron, Wolfspeed Announce $600 Million Collaboration on Chips - CNBC")) == 1),
    ("move is measured from before the headline", round(n.move_since([(0, 10.0), (300, 10.0), (600, 11.0)], 620 + n.HL_LEAD, 9.0, False, 700), 1) == 10.0),
    ("Zcash is the lead, not Anthropic", Z["named"][:1] == ["BTC"] or "ZEC" in Z["named"] and "ANT" not in Z["named"]),
    ("Anthropic down does not hide Zcash up", n.judge(Z, {"ZEC": 25.0, "CYPH": 16.0, "LAES": -11.0, "BTC": 1.0}, -0.4) == (["ZEC"], ["CYPH"])),
    ("unknown stock's headline must name it", n.names_company("Cypherpunk shares jump as Zcash rallies", "CYPH", "Cypherpunk Technologies Inc.") and not n.names_company("3 stocks moving today", "CYPH", "Cypherpunk Technologies Inc.")),
    ("weekend headline waits for Monday 4:00", n.closed_until(1798372800) > 1798372800),
]
# Dec 22 CYPH, minute by minute as the screener would show it (15:07-15:12 ET, average volume 1.0M a day)
_q = lambda px, vol: [dict(symbol="CYPH", regularMarketPrice=px, regularMarketVolume=vol, averageDailyVolume3Month=1.0e6, regularMarketChangePercent=100 * (px / 9.32 - 1), marketCap=161e6, shortName="Cypherpunk")]
def _run(rows):
    sn, hit = {}, []
    for i, (px, vol) in enumerate(rows):
        hit += [i] if n.find_spikes(_q(px, vol), sn, 1000 + 60 * i) else []
    return hit
ZEC = [599.8, 599, 598.5, 598, 599, 600, 601.4, 602, 601, 601.4, 602.0, 635.5, 657.7]
CHECKS += [
    ("CYPH volume spike fires within 3 minutes", _run([(9.62, 1.00e6), (9.70, 1.04e6), (9.78, 1.09e6), (9.90, 1.15e6)]) == [3]),
    ("same price move on normal volume does not", not _run([(9.62, 1.00e6), (9.70, 1.003e6), (9.78, 1.005e6), (9.90, 1.008e6)])),
    ("heavy volume but fading price does not", not _run([(10.4, 1.00e6), (10.2, 1.04e6), (10.0, 1.09e6), (9.90, 1.15e6)])),
    ("ZEC jump fires at 14:55", list(n.coin_moves({"ZEC": ZEC})) == ["ZEC"]),
]
for name, ok in CHECKS:
    fails += not ok
    print("OK  " if ok else "FAIL", "check:", name)
TOTAL = len(CASES) + 1 + len(CHECKS)
print(f"\n{TOTAL - fails}/{TOTAL} passed")
raise SystemExit(1 if fails else 0)
