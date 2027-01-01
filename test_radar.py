import re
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
def _own(sym, t0):
    sn, hit = {}, []
    for i, (px, vol) in enumerate([(131.0, 50.0e6), (130.4, 51.9e6), (129.8, 53.8e6), (129.3, 55.8e6)]):
        q = [dict(symbol=sym, regularMarketPrice=px, regularMarketVolume=vol, averageDailyVolume3Month=190e6, regularMarketChangePercent=100 * (px / 134.93 - 1), marketCap=3e12, shortName=sym)]
        hit += [i] if n.find_spikes(q, sn, t0 + 60 * i) else []
    return hit
ZEC = [599.8, 599, 598.5, 598, 599, 600, 601.4, 602, 601, 601.4, 602.0, 635.5, 657.7]
CHECKS += [
    ("CYPH volume spike fires within 3 minutes", _run([(9.62, 1.00e6), (9.70, 1.04e6), (9.78, 1.09e6), (9.90, 1.15e6)]) == [3]),
    ("same price move on normal volume does not", not _run([(9.62, 1.00e6), (9.70, 1.003e6), (9.78, 1.005e6), (9.90, 1.008e6)])),
    ("heavy volume but fading price does not", not _run([(10.4, 1.00e6), (10.2, 1.04e6), (10.0, 1.09e6), (9.90, 1.15e6)])),
    ("a stock he owns dropping on 4x volume fires after 10:00, another stock does not", _own("NVDA", 72000) == [3] and not _own("AMD", 72000)),
    ("the busy open does not trigger it", not _own("NVDA", 52500)),
    ("ZEC jump fires at 14:55", list(n.coin_moves({"ZEC": ZEC})) == ["ZEC"]),
]
# Dec 22: original sources (SEC filings, Pentagon, AI labs' own pages)
_doc = ("FORM 8-K Item 1.01 Entry into a Material Definitive Agreement. On December 22, 2026, the Company entered into a supply agreement with a customer worth $300 million over three years. "
        "Item 9.01 Exhibits.")
_real = (n.filing_text, n.cap_of, dict(n.CIK2T))
n.CIK2T.update({1: "ZZZZ", 2: "NVDA", 3: "OKLO"})
def _sec(cik, item, doc=_doc, cap=1e9, form="8-K"):
    n.filing_text, n.cap_of = (lambda l: doc), (lambda t: cap)
    return n.sec_filing(dict(title=f"{form} - SOME CO ({cik:010d}) (Filer)", link="x", summary=f"<b>Filed:</b> 2026-12-22 <br>Item {item}: Something <br>Item 9.01: Exhibits"))
_loan = _doc.replace("supply agreement with a customer", "Credit Agreement with a bank")
_dod = "Oklo Inc., Santa Clara, California, was awarded a $45,000,000 firm-fixed-price contract for reactors. Nobody Corp., Dayton, Ohio, is awarded a $9,000,000 contract."
_n = lambda k: (0, "x", None, None, None, k)
_b = dict(count=0, night=9, news=99, moves=0, orig=0)
CHECKS += [
    ("unwatched company with a contract worth 30% of it posts", (_sec(1, "1.01") or {}).get("pct") == 30),
    ("same contract at a giant company does not", _sec(1, "1.01", cap=1e12) is None),
    ("unwatched loan paperwork does not", _sec(1, "1.01", _loan) is None),
    ("holding's CFO leaving posts", "executive" in (_sec(2, "5.02", "Item 5.02 Departure of Directors. On December 22 the Chief Financial Officer notified the company she will resign in March. Item 9.01") or {}).get("what", "")),
    ("earnings-only 8-K is left to the earnings check", _sec(2, "2.02") is None),
    ("share sale on a watched name posts, as an ATM", "ATM" in (_sec(3, "1.01", "Common Stock up to $400 million at-the-market offering", form="424B5") or {}).get("what", "")),
    ("bond sale is not called a share sale", _sec(3, "1.01", "5.25% Senior Notes due 2036 common stock", form="424B5") is None),
    ("Pentagon list finds the listed company", [r[0] for r in n.pentagon(_dod)] == ["OKLO"]),
    ("press releases keep their slots when news is used up at night", [a[5] for a in n.pick_alerts([_n("news"), _n("orig")], _b, False, False)] == ["orig"]),
    ("charity press release dropped", not n.is_scoop(n.classify("PLANET FITNESS CONTINUES COMMITMENT TO YOUTH WELLBEING, RAISING MORE THAN $11.1M (NYSE: PLNT) with partner", "", "prnewswire") or dict(title="", kind=""), 1)),
    ("price-move rewrite is not a deal", not n.is_scoop(dict(title="Why Frontier (ULCC) stock is trading up today", kind="DEAL", tick=["ULCC"], tier=1, money="$500 million", soft=False), 5)),
    ("labels", [n.source_label(x)[-13:] for x in ("https://www.sec.gov/x", "https://www.prnewswire.com/rss")] == ["️ SEC filing", "Press release"] or n.source_label("https://www.prnewswire.com/rss") == "📄 Press release"),
    ("lab project: names in the first lines are found", [x[0] for x in n.names_in_docs([("notes/12/README.md", "# Upgrades\nZcash runs strong cryptography."), ("a.md", "x " * 900 + "intel")])] == ["ZEC"]),
]
_pr = "SANTA CLARA, Calif., Dec. 22, 2026 /PRNewswire/ -- Astera Labs today said it signed a supply agreement with a large cloud company. The deal covers three years and starts in March. This release contains forward-looking statements."
_g = n.gist(_pr, "Astera Labs signs $400 million supply agreement")
_tf, n.ticker_facts = n.ticker_facts, lambda t: (["**Price:** $1.00"], "Makes chips")
_card = n.build_card(n.eli5_scoop(dict(n.classify("Astera Labs signs $400 million supply agreement with hyperscaler", "", "globenewswire"), sum=_pr, when="17:00 ET, 2 min ago"), 1, "https://x.y/z"))
n.ticker_facts = _tf
CHECKS += [
    ("description drops the dateline and legal text", _g.startswith("Astera Labs today said") and "forward" not in _g and "March" in _g),
    ("card has ticker, headline link, description, company, details and our read", all(x in _card["description"] for x in ("ALAB", "](https://x.y/z)", "What's happening", "Makes chips")) and [f["name"] for f in _card["fields"]] == ["ALAB details", "Our read"]),
    ("card ends with a short Claude chat link: no percent codes, never says what he owns", _card["description"].endswith(")**") and "claude.ai/new?q=ALAB+news." in _card["description"] and "%" not in n.ask_claude(dict(ticks=["NVDA"], title="Up 8% on Nvidia’s $2B (deal) & more " * 9, src="x", link="https://x.y")) and len(n.ask_claude(dict(ticks=["NVDA"], title="long title " * 40, src="x", link="https://x.y"))) < 380 and "own" not in n.ask_claude(dict(ticks=["NVDA"], title="A", src="x", link="https://x.y")).lower()),
    ("card stays inside Discord's limit", len(n.build_card(dict(ticks=[], title="t(" * 200, link="https://x.y/" + "z" * 180, summ="word " * 900, src="📰 News", tag="X", color=1))["description"]) < 4096),
    ("card says where it came from", _card["author"]["name"] == "📄 Press release · DEAL · 17:00 ET, 2 min ago"),
]
n.NAME2T.update({"agenus": "AGEN", "viatris": "VTRS"}); _nm = lambda x: n.headline_ticks(x)[0]
_st = dict(story=[], ai_hits={}, ai_n=0, hl_done={}, buzz={})
for _t in ("Zcash surges 25%, bitcoin edges higher after Anthropic publishes post-quantum research notes - The Block", "Bitcoin jumps about 6% after Anthropic posts Claude's post-quantum crypto notes - Reuters", "Bitcoin jumps after Anthropic publishes notes - CNBC"):
    n.note_ai(_st, _t, "l", "x", 1000); n.buzz_note(_st, _t, "x", 1000)
CHECKS += [
    ("'Chief Portfolio Strategy Officer' is not Strategy (MSTR)", "MSTR" not in _nm("Agenus Appoints Tanya Lewis as Chief Portfolio Strategy and Operations Officer - Business Wire")),
    ("board appointments are ignored", not _hl("Boost Run Appoints CME Group Director Kathryn Benesh to Board of Directors - Business Wire")),
    ("everyday words are never a new theme", not {"jumps", "security", "bitcoin"} & (set(_st["buzz"]) - {"bitcoin"})),
    ("rare words still can be", not any(n.everyday(w) for w in ("antimony", "zcash", "hantavirus", "perovskite", "stablecoin"))),
    ("one AI-lab post per story", len(n.ai_alerts(_st, 1000, "d")) == 1),
    ("FDA approval posts without a dollar amount", n.is_scoop(n.classify("Viatris Receives FDA Approval of KLADGLO for Adults with Acute Pain", "", "prnewswire"), 1)),
    ("loan headline recognised", bool(re.search(n.LOAN, "Marcus Corporation Announces $300 Million Amended and Restated Credit Agreement", re.I))),
    ("SEC reader always carries a contact", "@" in n.SEC_UA),
]
_g = "https://news.google.com/rss/headlines"
_ht = n.headline_ticks("EXCLUSIVE: China weighs broader rare earth export curbs in showdown over US chip bill, sources say - Reuters")
_sent, _send, n.send = [], n.send, lambda d: _sent.append(d)
_h = lambda p: dict(pct=p, now=2.5, mins=3, speed=19, px=3.0, cap=5e8, name="x")
_sg = dict(hl=[], spiked=[], spike_n=0)
n.hl_note(_sg, "China weighs broader rare earth export curbs in showdown over US chip bill, sources say - Reuters", "https://r", 1000, _g, 1000)
_n1 = n.spike_groups(_sg, {"USAR": _h(12.7), "CRML": _h(19.2), "TMC": _h(12.6), "HUBG": _h(-16)}, 5000)
_n2 = n.spike_groups(_sg, {"UUUU": _h(10.3), "MP": _h(9)}, 5600)
n.send = _send
CHECKS += [
    ("Dec 23 rare-earth scoop leads with USAR, MP, CRML, not Nvidia", _ht[2][:3] == ["USAR", "MP", "CRML"] and "NVDA" in _ht[2]),
    ("six rare-earth spikes make one card with the reason", (_n1, _n2, len(_sent)) == (1, 0, 1) and _sent[0]["ticks"] == ["USAR", "CRML", "TMC"] and "China weighs" in _sent[0]["title"]),
    ("hyphenated rare-earth headline names the right stocks", {"USAR", "CRML"} <= set(n.headline_ticks("MP, USAR, CRML Rise As China Reportedly Weighs Broader Rare-Earth Curbs Over US Chip Bill")[0])),
    ("an unrelated spike still gets its own card", "HUBG" not in _sg["spiked"]),
    ("Google summary cannot tag an airstrike as GOOG", not (n.classify("Pakistani airstrike in Afghanistan kills 12, Taliban government says - Reuters", "Google to delay AI launch", _g) or {}).get("tick")),
    ("market wrap is not an Nvidia deal", (n.classify("Asia stocks edge higher as Trump casts doubts on sweeping chip curbs - Reuters", "Nvidia signs $5 billion order", _g) or {}).get("kind") != "DEAL"),
    ("translated press release is ignored", n.foreign("Bitmine Immersion Technologies (BMNR) kondigt de Post-Quantum Institutional Alliance aan met Anchorage Digital") and not n.foreign("Micron and Wolfspeed Announce $600 Million Collaboration")),
    ("law-firm and listicle headlines are junk", all(re.search(n.JUNK, x.lower()) for x in ("Greenberg Traurig Represents MRO Holdings in AAR's $1.7B Controlling Interest Acquisition", "NIO (NIO) Stock Still Looks Cheap As Shares Fell 91%", "A 65-Year-Old Who Bought 1,000 MP Materials Shares at $20", "What Is Zcash? The Coin Where 29% of the Supply Is Hidden"))),
    ("real deals still pass", n.is_scoop(n.classify("Ondas Secures Approximately $60 Million Contract from European NATO Member (NYSE: ONDS)", "", "https://www.globenewswire.com"), 1) and n.is_scoop(n.classify("Palo Alto Networks to Acquire Terra Security", "", "https://www.prnewswire.com"), 1)),
]
_er = ("Micron Reports Results . First quarter revenue was $13.6 billion, up 57% from a year ago . GAAP net income of $4.80 per diluted share . "
       "The company expects second quarter revenue of $18.7 billion plus or minus $400 million . This release contains forward-looking statements about revenue of $1 billion . ")
CHECKS += [
    ("earnings release: sales, profit and guidance are picked out", [x.split(":")[0] for x in n.earnings_lines(_er)] == ["**Sales", "**Profit", "**Next"] and "18.7" in n.earnings_lines(_er)[2]),
    ("earnings are off without their own webhook", n.sec_worth("8-K - X (0000000001) (Filer)", "Item 2.02: Results") == 0),
]
_d0 = 1798038000                                                     # Dec 23 2026, 10:00 ET
_b = lambda a, b, c: [(_d0 - 5 * 86400, a), (_d0 - 86400, b), (_d0, c)]
_tr = {r["name"]: r for r in n.theme_rows({"USAR": _b(4.5, 5.56, 6.6), "MP": _b(32.5, 40.84, 44.0), "CRML": _b(2.1, 2.5, 3.39), "NVDA": _b(130, 134.9, 135.9)}, None, _d0)}
n.CIK2T[9] = "NUAI"
_nu = n.classify("NUAI Stock Rallies After New Era Energy Signs $5.2B AI Data Center Lease - Tenant Is 'Likely Anthropic,' Says Analyst", "", "https://news.google.com")
_g2 = "https://news.google.com/rss"
_tk = lambda x: n.headline_ticks(x)
_sc = lambda x: n.is_scoop(n.classify(x, "", _g2) or dict(title="", kind=""), 1)
_t0 = 1000000
_m = lambda a, b: [(_t0 - 60 * k, a) for k in range(12, 1, -1)] + [(_t0 - 60, b), (_t0, b)]
_deal = "Item 5.02 Departure of Directors. The Compensation Committee approved a performance award. The Chief Executive Officer may retire. Item 9.01"
_quit = "Item 5.02 Departure of Directors. On December 22 the Chief Financial Officer notified the company she will resign in March. Item 9.01"
CHECKS += [
    ("truce headline reaches rare earths and chips", {"MP", "USAR", "CRML", "NVDA"} <= set(_tk("US-China trade truce extended to July 10, Bessent says - Reuters")[2])),
    ("truce headline is posted as theme news", _sc("US, China agree to extend trade truce until July - Reuters")),
    ("truce is a decision, a warning is not", bool(re.search(n.DECISIVE, "us and china extend trade truce")) and not re.search(n.DECISIVE, "trump warns china chip curbs could force trade war")),
    ("Dec 23 3:50pm rare-earth collapse is caught", bool(n.drop_now(dict(MP=_m(43.8, 39.07), USAR=_m(6.66, 5.74), CRML=_m(3.42, 2.85), TMC=_m(2.15, 2.09)), _t0))),
    ("a normal dip is not", not n.drop_now(dict(MP=_m(43.8, 43.0), USAR=_m(6.66, 6.5), CRML=_m(3.42, 3.3), TMC=_m(2.15, 2.12)), _t0)),
    ("theme board says fading when the group is far below today's high", "Fading: 12%" in n.theme_stage(dict(day=2.2, week=20.6, off=-12.4), True)),
    ("CFO leaving posts, pay package does not", bool(_sec(2, "5.02", _quit)) and not _sec(2, "5.02", _deal)),
]
_th = dict(hl=[])
n.hl_note(_th, "China weighs total rare earth export ban in chip bill retaliation - Reuters", "a", 100000 - 12 * 3600, _g2, 100000)
_th["hl"][0]["n"] = 28
n.hl_note(_th, "US and China extend trade truce to July 10 - Reuters", "b", 100000 - 4 * 3600, _g2, 100000)
n.hl_note(_th, "These 3 Data Center Landlords Are Turning the AI Boom Into Passive Income", "c", 100000 - 600, _g2, 100000)
CHECKS += [
    ("rare-earth board shows the truce, not the older ban story", "truce" in n.topic_headline(_th, "rare earths", 100000)["title"]),
    ("advice article is not a theme's news", n.topic_headline(_th, "AI data centers", 100000) is None),
]
_pol = ["Trump says he will sign bill restricting AI chip exports to China - NBC News", "Trump tells NBC News he'll sign AI chip export controls bill - NBC News",
        "'I'm not going to do a veto': Trump to sign China chip bill - Reuters", "Trump Tells NBC He Will Soon Sign Chip Export Control Measure - Bloomberg.com", "US, China agree to extend trade truce until July - Reuters"]
CHECKS += [
    ("all five wordings of a government decision post at once", all(_sc(x) and n.classify(x, "", _g2).get("policy") for x in _pol)),
    ("talk about a decision is not one", not n.policy_move("Trump warns China chip curbs could hurt stocks - Reuters") and not n.policy_move("What the China chip bill means for Nvidia - CNBC")),
    ("a company's own deal with China in it stays a deal", not (n.classify("Nvidia signs $5 billion order with Saudi fund as China sales banned", "", "https://www.globenewswire.com") or {}).get("policy")),
    ("the site's name is not part of the news", n.headline_ticks("OpenAI reveals seven unpublished internal models - Crypto Briefing")[1] == "" and n.outlet_off("Zcash ETF draws $20 million - Crypto News") == "Zcash ETF draws $20 million"),
    ("Dutch press release ignored", n.foreign("Eightco Holdings belicht de snelle AI-ontwikkelingen van OpenAI, de toenemende wereldwijde acceptatie")),
    ("English headlines are not foreign", not any(n.foreign(x) for x in _pol + ["De Beers and El Al sign deal", "Rare earth stocks fall as US, China extend truce"])),
]
_so = dict(story=[]); _T = 1000000
_f0 = n.first_out(_so, "Trump tells NBC News he'll sign AI chip export controls bill - NBC News", _T, _T)
_f1 = n.first_out(_so, "Trump to sign bill restricting China's access to AI chips - ABC News & Headlines", _T + 9 * 3600, _T + 9 * 3600)
_f2 = n.first_out(_so, "Trump signs AI chip export bill into law, China vows response - Reuters", _T + 20 * 3600, _T + 20 * 3600)
_f3 = n.first_out(_so, "Ionis amends AstraZeneca deal for $575 million - Reuters", _T + 20 * 3600, _T + 20 * 3600)
_bar = lambda a, b: [(_T - 3700, a), (_T - 1800, (a + b) / 2), (_T - 60, b)]
CHECKS += [
    ("the 9:53pm rewrite of the 12:38pm Trump story counts as old", _f1 == _T),
    ("actually signing the bill is new", _f2 == _T + 20 * 3600),
    ("talk first, decision later: the decision is new", n.first_out(dict(story=[]), "Trump could sign chip bill, sources say", 5, 10) == 5 and n.decision_key("Trump could sign chip export bill, sources say - Reuters") == ""),
    ("an unrelated story is new", _f3 == _T + 20 * 3600),
    ("old news, stock still climbing: still moving", n.still_moving("USAR", 12, _bar(6.0, 6.2), _T)),
    ("old news, stock flat now: dropped", not n.still_moving("USAR", 12, _bar(6.18, 6.2), _T)),
    ("old news, stock giving it back: dropped", not n.still_moving("USAR", 12, _bar(6.4, 6.2), _T)),
    ("card says NEW on top", n.eli5_scoop(dict(n.classify(_pol[0], "", _g2)), 1, "x")["fresh"].startswith("🆕")),
]
def _path(moves):
    v = [100.0]
    for m in moves: v.append(v[-1] * (1 + m / 100))
    return v
_up = [4 if i % 3 == 0 else 0 for i in range(60)]
_cl = dict(SPY=_path([0] * 60), MP=_path(_up), USAR=_path(_up), CRML=_path(_up), UUUU=_path(_up), TMC=_path([0] * 60))
_fr = n.follow_rates(_cl)["rare earths"]
_row = dict(name="rare earths", day=4, week=20, mv=dict(MP=(4, 20), USAR=(5, 23), UUUU=(0.2, 2), TMC=(0, 1)))
CHECKS += [
    ("follow rate: a stock that always follows is 100%, one that never does is 0%", _fr["UUUU"][0] == 100 and _fr["TMC"][0] == 0),
    ("hasn't moved: lists the usual follower, not the one that never follows", [x[0] for x in n.not_moved(_row, {"rare earths": _fr})] == ["UUUU"]),
    ("no list when the theme itself is quiet", n.not_moved(dict(_row, day=0.5, week=3), {"rare earths": _fr}) == []),
]
CHECKS += [
    ("the stock the headline is about leads, not Anthropic", _nu["tick"][0] == "NUAI"),
    ("index tickers from a web page are not a description", n.gist("Arrow down S&P 500 7,315.81 -0.0% -2.26 Arrow up DJI 49,813.98 +0.1% +32.75 today and more.") == ""),
    ("theme board: rare earths up and marked late, one-stock themes left out", "rare earths" in _tr and "AI chips" not in _tr and n.theme_stage(_tr["rare earths"], True).startswith("🟠 Late")),
    ("theme with fresh news and a small move is early", n.theme_stage(dict(day=1.5, week=3), True).startswith("🟢 Early") and "Falling" in n.theme_stage(dict(day=-4, week=30), True)),
]
# Dec 29: Cuba -> Sherritt, and XRX followed after the alert
def _evst():
    return dict(ev={}, ev_base={}, ev_sent={}, ev_n=0, big=[], big_seen={}, big_n=0, plays=[], play_log=[], play_n=0)
_T = 1798459200.0      # Dec 28, 2026 noon UTC
_e1, _e2, _e3 = _evst(), _evst(), _evst()
for _t in ("Trump says US launched strike against Cuba - Reuters", "US warplanes strike military sites in Havana - CNBC", "US strikes Cuba shipyard - BBC", "US struck Cuba overnight - The Hill"):
    n.event_note(_e1, _t, "x", _T, GNEWS, _T)
for _t in ("Trump weighs military action against Cuba, sources say - Reuters", "US threatens Cuba regime with strikes - Politico", "Cuba leaders urged to accept exile - Miami Herald", "US may tighten Cuba blockade - Axios"):
    n.event_note(_e2, _t, "x", _T, GNEWS, _T)
n.event_note(_e3, "US struck Cuba overnight - The Hill", "x", _T, GNEWS, _T)
_e4 = _evst(); _e4["ev"] = {k: dict(v, src=[list(x) for x in v["src"]]) for k, v in _e1["ev"].items()}; _e4["ev_base"] = {"Cuba|done": {"2026-12-2%d" % i: 6 for i in range(3, 7)}}
n.event_note(_e3, "Sherritt shares nearly double after US strikes Cuba - Mining.com", "x", _T, GNEWS, _T)
_p = dict(tick="XRX", px=1.0, day="2026-12-21", best=0.0, hit=0, back=False)
_q = lambda px, sp=(), k=3: dict(px=px, splits=list(sp), days=["2026-12-2%d" % i for i in range(2, 2 + k)])
_steps = [n.play_step(_p, _q(x)) for x in (1.2, 1.6, 1.7, 2.1, 1.4, 1.3)]
CHECKS += [
    ("Cuba strikes on 4 sites = event that happened", [x[2] for x in n.events_ready(_e1, _T)] == ["Cuba|done"]),
    ("Cuba rumors on 4 sites = still talk, before anything happens", [x[2] for x in n.events_ready(_e2, _T)] == ["Cuba|talk"]),
    ("one small site is not an event", not n.events_ready(_e3, _T)),
    ("a country that is in the news like this every day is not new", not n.events_ready(_e4, _T)),
    ("not events: Mark Cuban, a business deal, a pilots' strike", not any(n.event_of(x) for x in ("Mark Cuban warns on crypto", "Nvidia strikes deal with Taiwan firm", "Pilots strike hits Argentina flights"))),
    ("the country it happens to, not the one doing it", n.event_of("Russia strikes Ukraine power grid")[0] == "Ukraine"),
    ("a stock the SEC list does not know is found by name", n.company_names("Sherritt shares nearly double after US strikes Cuba") == ["Sherritt"] and len(_e3["big"]) == 1),
    ("name after 'shares in'", n.company_names("Shares in Canadian nickel producer Sherritt International surge 57% after US strikes") == ["Sherritt International"]),
    ("Gold Reserve is a name, 'Gold shares' is not", n.company_names("Gold Reserve shares soar 93% after Maduro capture") == ["Gold Reserve"] and not n.company_names("Gold shares surge")),
    ("followed play: +50%, doubled, giving it back, each said once", [x and x[0] for x in _steps] == [None, "up", None, "up", "back", None]),
    ("a 1-for-10 reverse split is not a 10x gain", n.play_step(dict(_p, best=0.0, hit=0, back=False), _q(10.0, [("2026-12-23", 0.1)])) is None),
    ("flagged at night: scored from the next session's price", n.first_px(dict(px=0.2, date="2026-12-24"), _T) is None and n.first_px(dict(px=0.3, date="2026-12-28"), _T + 4 * 3600) == 0.3),
    ("result after 20 sessions", n.play_step(dict(_p), dict(px=0.8, splits=[], days=["2027-01-%02d" % i for i in range(1, 22)]))[0] == "end"),
]
# Dec 30: theme scan every 30 minutes
_g = n.group_up([("RC", 20.9, "", "REIT - Mortgage"), ("KREF", 11.3, "", "REIT - Mortgage"), ("MITT", 8.5, "", "REIT - Mortgage"), ("AA", 30, "", "Biotechnology"), ("BB", 30, "", "Biotechnology"), ("CC", 30, "", "Biotechnology"),
                 ("S1", 9, "", "Software - Application"), ("S2", 9, "", "Software - Application"), ("S3", 9, "", "Software - Application"), ("USAR", 13, "rare earths", "Other Industrial Metals & Mining"),
                 ("UAMY", 14, "rare earths", ""), ("TMC", 18, "rare earths", ""), ("X1", 9, "", ""), ("X2", 9, "", ""), ("X3", 9, "", "")])
CHECKS += [
    ("theme scan: an unknown group and a known theme both found", set(_g) == {"REIT - Mortgage", "rare earths"} and _g["rare earths"][0][0] == "TMC"),
    ("theme scan: closed on weekends and at night", n.theme_scan({}, 1798300800.0) == 0),
]
# Dec 31: volume watch for tiny oil names. 1798731000 = Thu Dec 31 2026 10:30 ET
_v = 1798731000.0
_vb = lambda usd, at=_v, px=1.6: [(at - 60 * i, px, usd / 5 / px) for i in range(5, 0, -1)]
CHECKS += [
    ("volume watch: $80K in 5 minutes on a stock that normally does $5K", (n.vol_hit(_vb(8e4), 5e3, 1.5, _v) or {}).get("x", 0) > 15),
    ("volume watch: normal trading stays quiet", n.vol_hit(_vb(1e4), 5e3, 1.5, _v) is None and n.vol_hit(_vb(1e5), 2.6e4, 1.5, _v) is None),
    ("volume watch: the open needs double", n.vol_hit(_vb(8e4, _v - 3300), 5e3, 1.5, _v - 3300) is None and n.vol_hit(_vb(2e5, _v - 3300), 5e3, 1.5, _v - 3300)),
    ("volume watch: premarket goes by price", n.vol_hit(_vb(0, _v - 7200, 1.65), 5e3, 1.5, _v - 7200) and n.vol_hit(_vb(0, _v - 7200, 1.54), 5e3, 1.5, _v - 7200) is None),
    ("volume watch: old prices and weekends are ignored", n.vol_hit(_vb(8e4), 5e3, 1.5, _v + 3600) is None and n.vol_hit(_vb(8e4, _v + 2 * 86400), 5e3, 1.5, _v + 2 * 86400) is None),
]
# Dec 31: the copper tariff came out Dec 30 21:48 ET; we posted it at 04:28, only for GUNN, and later said "no headline" for TGB, IE and HBM
_WH, _gt = "https://www.whitehouse.gov/news/feed/", 1798685280.0      # Dec 30, 2026 21:48 ET
_fs = "Fact Sheet: President Donald J. Trump Addresses National Security Risks by Protecting the American Copper Refining Industry"
_pr = "Further Strengthening Actions Taken to Adjust Imports of Copper into the United States"
_g1 = dict(hl=[]); _c1 = n.gov_alert(_g1, _fs, "", "x", _WH, _gt, _gt + 60)
_g2 = dict(hl=[]); _c2 = n.gov_alert(_g2, _pr, "", "x", _WH, _gt, _gt + 60)
_g3 = dict(hl=[]); _c3 = n.gov_alert(_g3, _fs + " - The White House (.gov)", "", "x", GNEWS, _gt, _gt + 300)
_g4 = dict(hl=[]); _c4 = n.gov_alert(_g4, "Adjusting Imports of Ceramic Tableware into the United States", "", "x", _WH, _gt, _gt + 60)
_COP = {"FCX", "TGB", "IE", "HBM", "GUNN"}
CHECKS += [
    ("White House copper fact sheet: card at once, at night, with the whole group", bool(_c1) and _COP <= set(_c1["ticks"]) and _c1["group"] and "closed right now" in _c1["plain"]),
    ("White House copper proclamation too", bool(_c2) and _COP <= set(_c2["ticks"])),
    ("same page through Google News", bool(_c3) and "White House (.gov)" not in _c3["title"]),
    ("proclamation and fact sheet = one card", n.gov_alert(_g1, _pr, "", "y", _WH, _gt, _gt + 120) is None),
    ("trade decision without a stock list still posts", bool(_c4) and _c4["ticks"] == [] and "no stock list" in _c4["plain"]),
    ("White House posts that are not decisions stay quiet", not any(n.gov_action(x, "", _WH) for x in ("Remarks by President Trump on Copper Tariffs", "National Mentoring Month, 2027", "Nominations Sent to the Senate", "President Trump Meets With Steelers"))),
    ("a news site is not the White House", n.gov_action("Trump copper tariff on imports hits miners - Reuters", "", GNEWS) is None),
    ("a page more than 12 hours old is not posted", n.gov_alert(dict(hl=[]), _fs, "", "x", _WH, _gt, _gt + 13 * 3600) is None),
    ("group jump 12 hours later finds the decision", (n.topic_headline(_g1, "copper", _gt + 12 * 3600) or {}).get("title") == _fs and n.topic_headline(_g1, "nuclear", _gt + 12 * 3600) is None),
    ("news version is a decision too", n.policy_move("Trump signs proclamation imposing 15% import duty on refined copper from January 1 - Reuters") and _COP <= set(n.headline_ticks("Trump signs proclamation imposing 15% import duty on refined copper from January 1 - Reuters")[2])),
    ("a junior miner's own news is not copper-market news", not n.headline_ticks("Buyer Group Signs LOI to Acquire 100% Interest in Historic Robinson Copper Mine in Arizona")[1]
     and not n.headline_ticks("Marvell Introduces Active Electrical Cable Product Line to Extend Copper Reach for AI")[1]),
    ("copper names are one theme in the scan", set(n.group_up([("TGB", 23, "copper", ""), ("IE", 17, "copper", ""), ("HBM", 11, "copper", "")])) == {"copper"}),
]
# Dec 31: every kind of news that moves stocks. (kind, headline, source, a ticker that must be on the card, or "any"). Before: 4 of 82 posted at once.
import json as _json
_keep = dict(n.CIK2T), dict(n.NAME2T), dict(n.SHORT2T)
n.CIK2T.clear(); n.NAME2T.clear()
n.load_names([(int(v["cik_str"]), v["ticker"], v["title"]) for v in _json.load(open("sec_tickers.json")).values()])
G, W, P, WH = "news.google.com", "globenewswire", "prnewswire", _WH
KINDCASES = [
("tariff","Adjusting Imports of Pharmaceuticals and Pharmaceutical Ingredients into the United States",WH,"LLY"),
("tariff","Trump imposes 100% tariff on imported branded drugs - Reuters",G,"LLY"),
("tariff","Trump signs proclamation imposing tariffs on polysilicon and solar modules - Reuters",G,"FSLR"),
("tariff","Trump imposes tariffs on robotics and industrial machinery imports - Bloomberg",G,"SYM"),
("tariff","Trump imposes 25% tariff on heavy trucks - CNBC",G,"PCAR"),
("tariff","Trump orders tariffs on lumber and furniture imports - Reuters",G,"WY"),
("tariff","Trump imposes 25% tariff on imported cars - Reuters",G,"GM"),
("tariff","White House imposes ban on foreign-made drones - Reuters",G,"RCAT"),
("court","Supreme Court strikes down Trump's global tariffs - Reuters",G,"any"),
("court","Appeals court rules Moderna is shielded from $1.3 billion Covid vaccine patent payment - Reuters",G,"MRNA"),
("court","Judge rules paid access to Trump's Truth Social posts likely unconstitutional - Bloomberg",G,"DJT"),
("stake","Trump administration takes 10% stake in Trilogy Metals - Reuters",G,"TMQ"),
("stake","US government to take equity stake in GlobalFoundries - WSJ",G,"GFS"),
("stake","Pentagon takes $400 million stake in MP Materials - CNBC",G,"MP"),
("stake","Trump administration in talks to take stake in Lithium Americas, sources say - Reuters",G,"LAC"),
("fda","FDA approves Gilead's new treatment for blood cancer - Reuters",G,"GILD"),
("fda","Capricor Receives Complete Response Letter from FDA",W,"CAPR"),
("fda","FDA begins safety review of LED face masks sold by SharkNinja - CNBC",G,"SN"),
("trial","Annexon Announces Phase 3 Trial Did Not Meet Primary Endpoint",W,"ANNX"),
("trial","Immunome Announces Positive Topline Results from Phase 3 Trial",W,"IMNM"),
("m&a","Capital One to acquire Cars.com - Reuters",G,"CARS"),
("m&a","Samsung agrees to acquire Modexus for $14 billion - Bloomberg",G,"MOD"),
("m&a","Definitive Healthcare Agrees to Be Acquired by Advent for $1.15 per share",W,"DH"),
("m&a","Sportsman's Warehouse agrees to be bought by Great American Outdoors Group - Reuters",G,"SPWH"),
("short","Hunterbrook short report says SoftBank is inflating Arm's revenue - CNBC",G,"ARM"),
("short","Short seller Gotham City Research accuses Carvana of inflating profits - Bloomberg",G,"CVNA"),
("index","IonQ to join S&P MidCap 400 - CNBC",G,"IONQ"),
("index","Carvana set to join S&P 500 - Reuters",G,"CVNA"),
("holder","Prem Watsa's Fairfax boosts stake in Under Armour - CNBC",G,"UAA"),
("holder","Elliott takes $4 billion stake in PepsiCo - WSJ",G,"PEP"),
("holder","Berkshire Hathaway discloses new stake in Alphabet - CNBC",G,"GOOG"),
("holder","Nvidia takes stake in Nokia - Reuters",G,"NOK"),
("guide","MillerKnoll cuts fiscal 2027 guidance - Reuters",G,"MLKN"),
("guide","Oracle raises full-year revenue forecast on AI demand - Reuters",G,"ORCL"),
("ceo","Intel CEO steps down - Reuters",G,"INTC"),
("ceo","Target names new CEO - CNBC",G,"TGT"),
("medicare","CMS Increases Medicare Payment Rate for Lucid Diagnostics' EsoGuard to $2,089 per Test",P,"LUCD"),
("medicare","Medicare proposes flat payment rates for insurers in 2028 - Reuters",G,"UNH"),
("medicare","Trump signs order cutting prescription drug prices - Reuters",G,"LLY"),
("power","NRG signs 15-year power deal with AI data center operator - Reuters",G,"NRG"),
("power","Meta signs 20-year nuclear power deal with Vistra - Bloomberg",G,"VST"),
("trump","Trump praises Intel in Truth Social post - CNBC",G,"INTC"),
("trump","Trump says he will ban institutional investors from buying single-family homes - Reuters",G,"INVH"),
("trump","Trump calls for 10% cap on credit card interest rates - CNBC",G,"COF"),
("trump","Trump proposes $1.5 trillion defense budget - Reuters",G,"LMT"),
("trump","Trump orders defense contractors to halt buybacks - Reuters",G,"LMT"),
("trump","Trump signs executive order reclassifying marijuana - Reuters",G,"TLRY"),
("trump","Trump says US to buy bitcoin for strategic reserve - Bloomberg",G,"MSTR"),
("settle","Snap to pay up to $500 million to settle teen safety claims - Reuters",G,"SNAP"),
("probe","Justice Department opens antitrust probe into UnitedHealth - WSJ",G,"UNH"),
("probe","China opens antitrust investigation into Qualcomm - Reuters",G,"QCOM"),
("geo","Iran closes Strait of Hormuz - Reuters",G,"XOM"),
("geo","OPEC+ agrees to surprise output cut - Reuters",G,"XOM"),
("geo","Israel and Iran agree to ceasefire - Reuters",G,"any"),
("geo","China halts exports of gallium and germanium - Bloomberg",G,"AXTI"),
("geo","China bans exports of helium - Reuters",G,"any"),
("health","WHO declares bird flu outbreak a public health emergency - Reuters",G,"MRNA"),
("cyber","CrowdStrike outage hits airlines worldwide - Reuters",G,"CRWD"),
("cyber","MGM Resorts hit by cyberattack - Reuters",G,"MGM"),
("fed","Fed cuts rates by half a point in surprise move - CNBC",G,"any"),
("fed","Inflation rises more than expected in December, CPI shows - CNBC",G,"any"),
("bank","Regional bank fails, FDIC takes over - Reuters",G,"ZION"),
("bust","JetBlue files for bankruptcy - Reuters",G,"JBLU"),
("spin","Honeywell to spin off aerospace unit - Reuters",G,"HON"),
("buyback","Travelzoo Announces Share Repurchase Program",W,"TZOO"),
("ai","Anthropic launches tool that automates legal work - Bloomberg",G,"TRI"),
("ai","OpenAI signs $10 billion computing deal with Cerebras - Bloomberg",G,"CBRS"),
("ai","OpenAI to buy chips from AMD in multibillion-dollar deal - WSJ",G,"AMD"),
("recall","Tesla recalls 2 million vehicles - Reuters",G,"TSLA"),
("disaster","Explosion shuts Freeport LNG export plant - Reuters",G,"LNG"),
("disaster","Mudslide halts production at Freeport's Grasberg copper mine - Reuters",G,"FCX"),
("strike","Workers strike at Escondida, world's largest copper mine - Reuters",G,"FCX"),
("housing","Trump directs Fannie and Freddie to buy $200 billion in mortgage bonds - Reuters",G,"RKT"),
("fannie","Trump says he will take Fannie Mae and Freddie Mac public - Reuters",G,"FNMA"),
("space","FAA grounds SpaceX Falcon 9 after failure - Reuters",G,"any"),
("space","Rocket Lab wins $816 million Space Force contract - CNBC",G,"RKLB"),
("lithium","CATL halts production at major lithium mine - Bloomberg",G,"ALB"),
("gold","Gold hits record $5,000 an ounce - Reuters",G,"NEM"),
("silver","Silver surges to record high above $100 - Bloomberg",G,"AG"),
("natgas","Natural gas prices surge on Arctic blast - Reuters",G,"EQT"),
("uranium","US bans Russian uranium imports - Reuters",G,"CCJ"),
("shipping","Houthis attack ship in Red Sea - Reuters",G,"ZIM"),
]
def _instant(t, src, want):
    g, c = n.gov_action(t, "", src), n.classify(t, "", src)
    b = n.big_news(t, "", src)
    got = list(g[1]) if g else []
    got += (c["tick"] or n.headline_ticks(t)[2]) if c and n.is_scoop(c, 1) else []
    got += b["ticks"] if b else []
    return bool(got) if want == "any" else want in got
_miss = [t for _, t, src, want in KINDCASES if not _instant(t, src, want)]
QUIET = ["Is Nvidia stock a buy after the FDA news? - CNBC", "Why Moderna shares jumped today - CNBC", "Goldman Sachs raises price target on Tesla to $400 - CNBC",
         "Stocks making the biggest moves premarket: Nvidia, Tesla - CNBC", "Fed official says rates should stay high - Reuters", "Jefferies cuts Nike to hold - CNBC", "Judge rules in celebrity divorce case - CNN",
         "Gold prices steady ahead of Fed decision - Reuters", "Ford recalls the history of the Mustang - CNN", "China launches satellite - Reuters", "Nike signs LeBron James to lifetime deal - CNBC", "How Boeing lost its way - WSJ",
         "Trump signs bill naming post office - Reuters", "Jensen Huang said 'I do not recall' 138 times in Nvidia spy-probe testimony - CNBC", "Dell urges parents to claim Trump Accounts - CNBC", "SEC investigation of Arqit discontinued without enforcement action - Reuters"]
_loud = [t for t in QUIET if n.big_news(t, "", G)]
def _bn():
    return dict(bn=[], bn_n=0, bn_night=0, hl=[], gov=[], story=[])
_cap, n.cap_of = n.cap_of, lambda t: 5e9
_b1 = _bn(); n.big_note(_b1, "Trump weighs copper tariff, sources say - Reuters", "", "a", G, _gt - 7200, _gt - 7100); n.first_out(_b1, "Trump weighs copper tariff, sources say - Reuters", _gt - 7200, _gt - 7100)
n.big_note(_b1, "Trump imposes copper tariff - Reuters", "", "b", G, _gt, _gt + 60); _r0 = n.big_ready(_b1, _gt + 60); _r1 = [x for x in _r0 if x[0]["kind"] == "topic"]
n.big_note(_b1, "Trump orders 15% duty on imports of refined copper - Bloomberg", "", "c", G, _gt + 7200, _gt + 7260); _r2 = n.big_ready(_b1, _gt + 7260)
n.big_note(_b1, "Trump lifts copper import tariff - Reuters", "", "d", G, _gt + 9000, _gt + 9060); _r3 = n.big_ready(_b1, _gt + 9060)
_b2 = _bn(); n.big_note(_b2, "Samsung in talks to acquire Modexus, sources say - Reuters", "", "a", G, _gt, _gt + 60); _s1 = n.big_ready(_b2, _gt + 60)
n.big_note(_b2, "Samsung to acquire Modexus for $14.5 billion - Reuters", "", "b", G, _gt + 7200, _gt + 7260); _s2 = n.big_ready(_b2, _gt + 7260)
_b3 = _bn(); n.big_note(_b3, "FDA approves Gilead's new treatment for blood cancer - Small Blog", "", "a", G, _gt, _gt + 60); _u1 = n.big_ready(_b3, _gt + 60)
n.big_note(_b3, "Gilead's blood cancer treatment approved by FDA... FDA approves drug - Yahoo Finance", "", "b", G, _gt + 100, _gt + 160); _u2 = n.big_ready(_b3, _gt + 160)
_day = 1798729200.0      # Thu Dec 31 2026 10:00 ET
_h = lambda **k: dict(dict(title="GRAL", ndaq_issuesymbol="GRAL", ndaq_issuename="GRAIL, Inc.", ndaq_reasoncode="T1", ndaq_haltdate="12/31/2026", ndaq_halttime="09:55:00", ndaq_resumptiontradetime=""), **k)
_eg = n.early_groups({"FCX": 9, "TGB": 17, "GUNN": 14, "IE": 15, "HBM": 11, "SCCO": 7, "TECK": 6, "ERO": 9, "LLY": 5, "PFE": 0.1, "MRK": 0, "BMY": 0, "ABBV": 0})
CHECKS += [
    (f"kinds of news: {len(KINDCASES) - len(_miss)} of {len(KINDCASES)} post at once (missing: {[m[:40] for m in _miss]})", len(_miss) <= 5),
    (f"ordinary headlines stay quiet {_loud}", not _loud),
    ("a rumor first does not hide the real decision", [x["title"] for x, _ in _r1] == ["Trump imposes copper tariff"]),
    ("the same decision in other words is not posted again, the opposite one is", not _r2 and [x["title"] for x, _ in _r3] == ["Trump lifts copper import tariff"]),
    ("buyout talk, then the signed deal: two cards", [x["kind"] for x, _ in _s1 + _s2] == ["dealtalk", "deal"]),
    ("a small blog alone waits, a second site releases it", not _u1 and len(_u2) == 1),
    ("halt for news is posted, volatility pauses, old halts and SPACs are not", bool(n.halt_card(_h(), _day)) and not any(n.halt_card(_h(**k), _day) for k in (dict(ndaq_reasoncode="LUDP"), dict(ndaq_haltdate="12/30/2026"), dict(ndaq_issuename="Blue Acquisition Corp"), dict(ndaq_resumptiontradetime="10:30:00")))),
    ("premarket: copper found as a group, one drugmaker is not a group", "copper" in _eg and "drugmakers" not in _eg),
    ("premarket scan only runs 4:10 to 9:25 on weekdays", n.early_scan({}, _day) == 0),
    ("short names: Gilead yes, ordinary words no", n.SHORT2T.get("gilead") == "GILD" and not any(w in n.SHORT2T for w in ("target", "bullish", "token", "united", "definitive"))),
]
# grades. Sizes and moves are fixed here so the test needs no internet
_sz = {"TGB": 2.6e9, "FCX": 8e10, "MP": 7e9, "UUUU": 1.7e9, "RCAT": 3e8, "UMAC": 4e8, "ONDS": 3e9, "AVAV": 9e9, "TMQ": 6e8, "PFE": 1.5e11, "CAPR": 5e8, "INTC": 4e11}
_oh, n.off_high = n.off_high, lambda t: 27.0
n.cap_of, _mvf, n.move_after = (lambda t: _sz.get(t, 5e9)), n.move_after, (lambda t, pub, now: 3.0)
def _gr(title, src=G, now=_day, age=300, move=3.0):
    n.move_after = lambda t, pub, now: move
    s = _bn()
    if "whitehouse" in src:
        c = n.gov_alert(s, title, "", "x", src, now - age, now)
    else:
        n.big_note(s, title, "", "x", src, now - age, now); r = n.big_ready(s, now); c = r[0][1] if r else None
    c = n.grade(c, now) if c else {}
    return (c.get("banner") or "")[:60], c
_g1b, _g1c = _gr(_fs, _WH, _gt + 60, 60)
GR = [("copper tariff at night: strong, TGB first", _g1b.startswith("🚨🚨🚨 **STRONG NEWS · 4 of 4") and _g1c["ticks"][:2] == ["TGB", "FCX"] and "TGB" in _g1c["shout"]),
      ("same news after TGB already ran 23%: almost, and says late", "ALMOST · 3 of 4" in _gr("Trump imposes 15% tariff on refined copper imports - Reuters", move=23.0)[0]),
      ("China only weighing rare earth curbs (CRML case): almost, only talk", "ALMOST · 3 of 4" in _gr("China weighs ban on rare earth exports, sources say - Reuters")[0] and "talk" in _gr("China weighs ban on rare earth exports, sources say - Reuters")[0]),
      ("China really bans rare earth exports: strong", "STRONG NEWS · 4 of 4" in _gr("China bans rare earth exports to the US - Reuters")[0]),
      ("copper tariff lifted: strong, but bad for them", "BAD FOR THESE" in _gr("Trump lifts copper import tariff - Reuters")[0]),
      ("US takes 10% stake in a small miner: strong", "STRONG NEWS" in _gr("Trump administration takes 10% stake in Trilogy Metals - Reuters")[0]),
      ("a drug rejection is never graded as good", _gr("FDA rejects Pfizer's cancer drug - Reuters")[0] == ""),
      ("a big company's approval is only almost", "ALMOST" in _gr("FDA approves Pfizer's cancer drug - Reuters")[0]),
      ("a start date of an old tariff is not news (first live false alarm)", not any(_gr(x)[0] for x in ("Trump's 50% tariffs on Canadian auto and steel goods set to take effect Jan. 1 - CNBC", "Copper tariff takes effect today - Reuters", "Steel tariff deadline nears for Canada - Reuters"))
       and n.big_news("Trump's 50% tariffs on Canadian auto and steel goods set to take effect Jan. 1 - CNBC", "", G) is None),
      ("a new tariff that names its start date still counts", "STRONG" in _gr("Trump imposes 15% tariff on refined copper, set to take effect Jan. 1 - Reuters")[0]),
      ("tariff on Canadian steel does not lead with CLF", "CLF" not in _gr("Trump imposes new tariff on Canadian steel imports - Reuters")[1].get("shout", "CLF")),
      ("Dec 31: a report of possible strikes after oil already ran 6% gets no banner", _gr("Oil prices surge 6% on report of possible fresh US strikes on Iran - Reuters")[0] == ""),
      ("a headline that says the price already jumped is late", "missing: late" in _gr("Copper miners surge 12% as Trump imposes 15% tariff on refined copper - Reuters")[1].get("banner", "")),
      ("a price rise that IS the news is not late", "STRONG" in _gr("Samsung raises DRAM prices 30% - Reuters")[0]),
      ("small sites never earn a banner", _gr("NSA urges faster shift to post-quantum encryption - Israel Defense")[0] == ""),
      ("no clear winner, no grade", _gr("FAA grounds SpaceX Falcon 9 after failure - Reuters")[0] == "" and _gr("Trump signs order cutting prescription drug prices - Reuters")[0] == "")]
_v0, _v1, _v2, _v3 = dict(px=1.60, usd=0), dict(px=1.62, usd=0), dict(px=1.94, usd=9e4), dict(px=1.95, usd=9e4)
CHECKS += [("White House car papers name the carmakers on the first card", all({"GM", "F"} <= set((n.gov_action(x, "", "https://www.whitehouse.gov/x") or ("", []))[1]) for x in
                ("Strengthening Actions Taken to Adjust Imports of Automobiles and Their Parts into the United States", "Further Strengthening American Automotive Manufacturing and Adjusting Imports of Automobiles and Automobile Parts into the United States"))),
           ("volume watch: no repeat at the same price, yes on the first real volume or another 8%", n.vol_new(None, _v0) and not n.vol_new([1.60, False], _v1) and n.vol_new([1.60, False], dict(px=1.61, usd=9e4)) and n.vol_new([1.60, True], _v2) and not n.vol_new([1.94, True], _v3))]
_cq = [("TGB", "Trekor Metals Limited", 17, 6.8, 5e6, 4e6, 2.6e9), ("FCX", "Freeport-McMoRan Inc.", 13, 56, 9e6, 1.5e7, 8e10), ("COPR", "Idaho Copper Corporation", 19, 0.73, 2e6, 1.3e5, 1.3e7), ("COPRW", "Idaho Copper Corporation Warrant", 40, 0.4, 5e6, 100, 1e7), ("CPRT", "Copart, Inc.", 20, 9, 9e6, 1e5, 2e8)]
_cc = n.copycats(_cq)
CHECKS += [("tiny copycat: COPR found while copper runs, warrants and look-alike names are not", [(g, [q[0] for q in x]) for g, _, x in _cc] == [("copper", ["COPR"])]),
           ("tiny copycat: silent when the group is not running, or the stock barely trades", not n.copycats(_cq[1:]) and not n.copycats(_cq[:2] + [("COPR", "Idaho Copper Corporation", 19, 0.73, 2e5, 1.3e5, 1.3e7)]))]
CHECKS += [("grade: " + a, bool(b)) for a, b in GR]
# his own setups: (headline, name that must lead, name that could be hurt or "", talk only?)
MYCASES = [("US and Iran reach ceasefire agreement - Reuters", "TZOO", "TPET", False), ("US, Iran in talks on ceasefire deal, sources say - Reuters", "TZOO", "TPET", True), ("US launches strikes on Iranian nuclear sites - Reuters", "TPET", "TZOO", False),
           ("Iran closes Strait of Hormuz - Reuters", "TPET", "JBLU", False), ("Trump lifts Cuba sanctions - Bloomberg", "SHERF", "", False), ("White House orders agencies to adopt post-quantum encryption by 2028 - Reuters", "LAES", "", False),
           ("Researchers crack RSA encryption with quantum computer - CNBC", "LAES", "", False), ("Zcash upgrade approved in community vote - Bloomberg", "CYPH", "", False), ("Trump signs deepfake labeling law - Reuters", "DMRC", "", False),
           ("Supreme Court upholds age verification law - Reuters", "IDN", "", False), ("Congress passes bill expanding Pell Grants to trade schools - Reuters", "LINC", "", False), ("Trump signs order to buy American uranium for reactors - Reuters", "OKLO", "", False),
           ("FCC approves AST SpaceMobile satellite-to-phone service - Reuters", "ASTS", "", False), ("Samsung raises DRAM prices 30% - Reuters", "MU", "", False), ("Hospitals return to paper records after ransomware attack - CNBC", "XRX", "", False)]
_bad = []
for _t, _a, _b2x, _tk in MYCASES:
    _x = n.big_news(_t, "", G); _c = _gr(_t)[1]
    if not _x or _x["kind"] != "spark" or _a not in _x["ticks"][:3] or (_b2x and _b2x not in _x["hurt"]) or bool("TALK" in _x["label"]) != _tk or ("ALMOST" in _c.get("banner", "")) != _tk and not _tk and "STRONG" not in _c.get("banner", ""):
        _bad.append((_t[:45], _x and (_x["kind"], _x["ticks"][:3]), _c.get("banner")))
NOTMINE = ["Iran rejects US ceasefire deal - Reuters", "Mark Cuban strikes deal with drugmaker - CNBC", "Trump warns Iran over nuclear weapons - Reuters", "Judge blocks age verification law - Reuters", "Laptop prices rise on memory shortage - CNBC", "Quantum computers could one day break encryption - CNBC", "Newspaper hit by cyberattack - Reuters"]
_loud2 = [x for x in NOTMINE if (n.big_news(x, "", G) or {}).get("kind") == "spark"]
CHECKS += [(f"his setups: {len(MYCASES) - len(_bad)} of {len(MYCASES)} recognized {_bad}", not _bad), (f"his setups: look-alikes stay out {_loud2}", not _loud2),
           ("his names still get squeeze alerts, big watched names don't", list(n.pick_squeezes([XQ], 160)) == ["XRX"] and not n.pick_squeezes([{**XQ, "symbol": "IREN"}], 160))]
CHECKS += [("grade: the message on the phone starts with the grade", n.build_card(dict(_g1c, what=" "))["description"].startswith("🚨🚨🚨"))]
CHECKS += [("fast searches: government news every minute", len(n.FAST_NEWS) == 4)]
n.move_after, n.off_high = _mvf, _oh
n.cap_of = _cap
for _d, _v in zip((n.CIK2T, n.NAME2T, n.SHORT2T), _keep):
    _d.clear(); _d.update(_v)
_war = ["18 Dead Before Putin's Truce: Is Zelensky Sabotaging Trump's Peace Push? - Livemint", "Russian Missiles Pound Kyiv and Ukrainian Cities Hours Before Truce - The New York Times"]
_cn = ["US-China trade truce gives stocks Christmas lift - Reuters", "U.S., China Extend Trade Truce for 6 Months. What It Means for Stocks. - Barron's", "Trump and Xi extend truce to July 10 - Bloomberg"]
_ax = "ANNEX I MODIFICATIONS TO THE HARMONIZED TARIFF SCHEDULE OF THE UNITED STATES Effective with respect to articles entered"
CHECKS += [
    ("a truce in Ukraine is not rare earth news", not any(set(n.headline_ticks(x)[2]) & {"USAR", "CRML", "MP"} for x in _war)),
    ("a US-China truce still is", all({"USAR", "CRML", "MP"} <= set(n.headline_ticks(x)[2]) for x in _cn)),
    ("tariff annex and late White House pages without stocks stay quiet, fresh ones and late ones with stocks post", n.gov_alert(dict(hl=[]), _ax, "", "x", _WH, _gt, _gt + 60) is None
     and n.gov_alert(dict(hl=[]), "Adjusting Imports of Ceramic Tableware into the United States", "", "x", _WH, _gt, _gt + 11 * 3600) is None and bool(n.gov_alert(dict(hl=[]), _fs, "", "x", _WH, _gt, _gt + 11 * 3600))),
    ("class action ads are not news", bool(re.search(n.JUNK, "red cat holdings, inc. (nasdaq: rcat) investors: class - globenewswire"))),
]
n.filing_text, n.cap_of = _real[:2]; n.CIK2T.clear(); n.CIK2T.update(_real[2])
for name, ok in CHECKS:
    fails += not ok
    print("OK  " if ok else "FAIL", "check:", name)
TOTAL = len(CASES) + 1 + len(CHECKS)
print(f"\n{TOTAL - fails}/{TOTAL} passed")
raise SystemExit(1 if fails else 0)
