"""
News Radar v8 - "price first" design (swing-trader style). Research alerts only, no trading.

Two alert types, everything else is archived quietly:
  A) MOVER   - a watched stock moves >= MOVE_PCT on unusual volume -> post the move + the headline(s) behind it
  B) SCOOP   - a credible early story (Reuters/Bloomberg-type "sources say", SEC/company release with $,
               or a big world THEME) -> post even before the stock moves (the PQC / Nov 30 case)
All tuning lives in SETTINGS. Run test_radar.py before changing anything.
"""
import os, re, json, csv, hashlib, time, datetime as dt
import calendar
import feedparser, requests, warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)

# ============================ SETTINGS (edit these, not the code) ============================
MOVE_PCT = 5.0            # mover alert: |% vs prior close| at least this...
VOL_MULT = 2.0            # ...and today's volume pace at least this x the 20-day average
MAX_ALERTS_PER_RUN = 4
MAX_ALERTS_PER_DAY = 12   # market-hours budget (8:00-16:30 ET weekdays)
MAX_OVERNIGHT = 4         # nights/weekends: only the best few, so the day budget is never eaten before the open
PRIORITY_SCORE = 20       # holdings, GROUP MOVES, credible (stage 2) rumors: always post, even if the budget is used
HARD_CAP_PER_DAY = 25     # absolute ceiling, so priority alerts can never spam
# Dec 22 (ANT -7%, IREN -9% missed): your stocks and the big names have their own alert. No volume rule, no daily limit.
VIP_STEP = 4.0            # alert again only after the move grows by this many more points
MAX_NEWS_PER_DAY = 8      # headline alerts (deals, themes, small rumors) have their own budget, so junk can't block price alerts...
MAX_NEWS_PREMARKET = 3    # ...and at most this many of them before the 9:30 open
PING_USER_ID = os.environ.get("PING_USER_ID", "")
# Dec 19: always-on server mode. On the server the radar runs every ~60s; the fast sources (wires, SEC, Nvidia) are read
# every run, the slow/heavy ones (Yahoo per-ticker, Google News, Reddit, price movers) only every RADAR_SLOW_EVERY seconds
# so Yahoo does not block us. GitHub Actions leaves it at 0 = read everything every run (old behaviour).
SLOW_EVERY = int(os.environ.get("RADAR_SLOW_EVERY", "0"))   # your Discord user id (optional) -> @mention on top alerts
# Dec 12: MARKET-WIDE movers (names NOT in the watch list), from Yahoo's gainers / losers / most-active screens
MARKET_MOVE_PCT = 7.0     # outside names: |% vs prior close| at least this...
MARKET_MIN_CAP = 2e9      # ...market cap at least $2B (skips pump-and-dump microcaps)...
MARKET_VOL_MULT = 2.0     # ...and volume pace at least this x the 3-month average
MAX_MARKET_MOVERS = 3     # at most this many outside names per run (biggest moves first)
# Dec 22: SQUEEZE WATCH (the XRX / "Big Paper" case). Heavily shorted small caps, separate from the $2B rule above.
SQ_MIN_SHORT = 25.0       # % of the float sold short (reported only twice a month, so it can be stale)
SQ_MOVE_PCT, SQ_VOL_MULT = 12.0, 3.0           # up at least this much today, on at least this x normal volume pace
SQ_MIN_PRICE, SQ_MIN_CAP, SQ_MIN_USD = 0.50, 75e6, 5e6   # price, market cap, dollars traded today
SQ_MAX_PER_DAY = 2        # own small budget, does not eat the normal alert budget
SQ_PAPER_TEST = 20        # first 20 alerts are a paper test; each gets a result post after 3 sessions
SQ_BACKUP_TOP = 100       # if Yahoo refuses the exact short-interest filter: use its 100 most-shorted list (stocks over $1 only)

HOLDINGS = "NVDA GOOG META DRAM AXTI IREN".split()     # pings when these move or have a scoop
BASKET = ("MRVL LITE COHR CBRS ANT ASTS FLY OKLO SYM LEU FRMI BE FCEL TSLA SPCX INTC ISRG SYK ADSK SPGI AVGO TSM MU AMD "
          "NBIS CRWV LAES ARQQ BTQ QUBT IONQ RGTI QBTS PANW ZS CRWD NET FTNT OKTA BAH LDOS ALAB CRDO AAOI VRT GEV CEG "
          "VST SMR RKLB MDB DELL ORCL MSFT AMZN "
          # Dec 8 themes: health, obesity, cannabis, psychedelics, gene editing, eVTOL, robotaxi, batteries, crypto policy, China, metals
          "MOD MRNA BNTX NVAX QDEL SIGA EBS VKTX TLRY CGC MSOS CMPS CRSP NTLA BEAM JOBY ACHR PONY MBLY "
          "QS SLDP EOSE FLNC COIN CRCL HOOD MSTR BABA PDD NIO CDE PAAS ALB SQM "
          # Dec 12 WATCH THEMES (RUNBOOK): credit-cycle advisors, oil restock, identity, DC water/utilities, trades, airlines/travel
          "HLI PJT LAZ FCN MC EVR ARCC OBDC CNQ SU CVE YOU MITK XYL ECL VLTO NI XEL UTI LINC "
          "AAL UAL DAL JBLU ALK ULCC BKNG EXPE TZOO RFIL MRAM DMRC AUID IDN "
          # Dec 22: paper / offline-records theme (second-order names of the cyberattack wave), $2B+ only
          "IRM HPQ PBI "
          # Dec 22: coin-linked stocks (ZEC, ETH)
          "CYPH BMNR").split()
BIG = "ANT MSFT AMZN TSLA SPCX AVGO TSM MU AMD ORCL INTC PANW CRWD".split()   # market-moving names: always alert on 5%+
VIP = HOLDINGS + BIG
WATCH = HOLDINGS + BASKET
NAMES = {"nvidia": "NVDA", "alphabet": "GOOG", "google": "GOOG", "meta platforms": "META", "take-two": "TTWO",
         "axt inc": "AXTI", "iren": "IREN", "marvell": "MRVL", "lumentum": "LITE", "coherent": "COHR", "cerebras": "CBRS",
         "anthropic": "ANT", "ast spacemobile": "ASTS", "firefly": "FLY", "oklo": "OKLO", "symbotic": "SYM", "centrus": "LEU",
         "fermi": "FRMI", "modexus": "MOD", "moderna": "MRNA", "biontech": "BNTX", "novavax": "NVAX", "viking therapeutics": "VKTX", "joby": "JOBY", "archer aviation": "ACHR", "quantumscape": "QS", "coinbase": "COIN", "circle internet": "CRCL", "robinhood": "HOOD", "alibaba": "BABA", "bloom energy": "BE", "fuelcell": "FCEL", "tesla": "TSLA", "spacex": "SPCX", "intel": "INTC",
         "intuitive surgical": "ISRG", "stryker": "SYK", "autodesk": "ADSK", "s&p global": "SPGI", "broadcom": "AVGO",
         "tsmc": "TSM", "micron": "MU", "nebius": "NBIS", "coreweave": "CRWV", "sealsq": "LAES", "arqit": "ARQQ",
         "ionq": "IONQ", "rigetti": "RGTI", "d-wave": "QBTS", "palo alto networks": "PANW", "zscaler": "ZS",
         "crowdstrike": "CRWD", "cloudflare": "NET", "fortinet": "FTNT", "okta": "OKTA", "booz allen": "BAH",
         "leidos": "LDOS", "astera labs": "ALAB", "credo": "CRDO", "applied optoelectronics": "AAOI", "vertiv": "VRT",
         "ge vernova": "GEV", "constellation energy": "CEG", "vistra": "VST", "nuscale": "SMR", "rocket lab": "RKLB",
         "mongodb": "MDB", "dell": "DELL", "oracle": "ORCL", "microsoft": "MSFT", "amazon": "AMZN", "sivers": "SIVE.ST",
         # Dec 12 WATCH THEMES
         "houlihan lokey": "HLI", "pjt partners": "PJT", "lazard": "LAZ", "fti consulting": "FCN", "moelis": "MC",
         "evercore": "EVR", "ares capital": "ARCC", "blue owl": "OBDC", "canadian natural": "CNQ", "suncor": "SU",
         "cenovus": "CVE", "clear secure": "YOU", "mitek": "MITK", "xylem": "XYL", "ecolab": "ECL", "veralto": "VLTO",
         "nisource": "NI", "xcel energy": "XEL", "universal technical institute": "UTI", "lincoln educational": "LINC",
         "american airlines": "AAL", "united airlines": "UAL", "delta air lines": "DAL", "jetblue": "JBLU",
         "alaska air": "ALK", "frontier airlines": "ULCC", "booking holdings": "BKNG", "expedia": "EXPE", "travelzoo": "TZOO", "rf industries": "RFIL", "everspin": "MRAM", "digimarc": "DMRC", "authid": "AUID", "intellicheck": "IDN",
         "iron mountain": "IRM", "hp inc": "HPQ", "pitney bowes": "PBI"}
AMBIG = {"BE", "MU", "ANT", "FLY", "SYM", "NET", "ON", "DELL", "HOOD", "MOD",
         "YOU", "SU", "NI", "MC", "CVE", "UTI", "DAL", "ALK", "ECL", "MRAM"}   # tickers that are normal words: need $BE / (NYSE: BE) / name

GIANTS = r"nvidia|openai|anthropic|spacex|xai|microsoft|google|alphabet|amazon|aws|meta|oracle|apple|tesla|broadcom|pentagon|department of (defense|energy|war)|nasa|space force|\barmy\b|\bnavy\b|air force|darpa|hyperscaler"
DEAL = r"agreement|collaborat|partner|acqui|takeover|merger|buyout|contract|order|award|partnership|selected|supply deal|purchase|raises? (guidance|outlook)|approval|added to (the )?(s&p|nasdaq)|join(s)? the (s&p|nasdaq)"
RISK = (r"offering|at-the-market|dilut|going concern|guidance cut|lowers? (guidance|outlook)|delay|recall|investigation|investigates|subpoena|terminat|bankrupt|ban\b"
        r"|collapse|explosion|fire at|outage|accident|halts? (work|construction)|paus(e|es|ed) (construction|work|development)")
RUMOR = r"sources say|sources said|people familiar|according to (people|sources)|reportedly|\btalks\b|\bnears\b|nearing|is said to|exclusive[-:]|rumou?r|\bleak(s|ed)?\b|exploring a sale|weighs"
SOFT = r"memorandum of understanding|\bmou\b|letter of intent|\bloi\b|collaborat|explore|pilot|permit"
THEMES = (r"encryption (broken|cracked)|break(s|ing)? (rsa|encryption)|post-quantum|quantum.?safe|export (ban|control)|chip ban|rare earth"
          r"|grid emergency|data center (moratorium|ban)|executive order|cyber ?attack|fda approv|breakthrough designation"
          r"|nuclear (license|approval)|nsa advisory|cisa"
          # Dec 8: health/pandemic, policy, macro catalysts
          r"|new (covid )?variant|variant of concern|outbreak|pandemic|public health emergency|who (alert|declares|warns)"
          r"|rescheduling|stablecoin|crypto (bill|law)|stimulus|ceasefire|peace (deal|talks)|faa certif|robotaxi|solid.state|takeover talks")
JUNK = (r"eth holdings|btc holdings|bitcoin holdings|crypto holdings|tokens\b|funding round|series [a-f] |valuation of|cramer|remembers|recalls|looks back|motley|zacks|should you|here's what i think|is it a buy|stocks? to buy|smart money|reasons to|could make you|millionaire"
        r"|pelosi|would be worth|betting big|this \$|wall street pro|top pick|\d+% (gains|upside)|price prediction|class action|deadline alert|investors (with|who)|law firm|hagens berman|securities fraud|shareholder alert|\?$")
TIER1 = r"sec\.gov|globenewswire|prnewswire|businesswire|nvidianews|\.gov"
TIER2 = r"reuters|bloomberg|wall street journal|wsj|cnbc|financial times|\bft\b|the information|associated press|barron"
MONEY = re.compile(r"\$\s?(\d+(?:\.\d+)?)\s?(billion|million|bn|mn|b|m)\b", re.I)
LISTED = re.compile(r"\((?:nasdaq|nyse|nyse american|otcqb|otcqx|tsx|tsxv|cboe)\s*:\s*([a-z.]{1,6})\)", re.I)
STOP = set("the a an and or of to in on for with as at by from is are be its it this that after over into new says said "
           "report reports reportedly nears near deal deals stock stocks shares inc corp".split())

GNEWS = ['"sources say" (acquisition OR merger OR deal OR stake)', '"people familiar" (Nvidia OR OpenAI OR Anthropic OR Microsoft OR Amazon OR Google OR Meta)',
         '"in talks" (AI OR chips OR "data center" OR nuclear OR satellite)', 'exclusive Reuters technology', 'Bloomberg "is said to"',
         'post-quantum OR "quantum-safe" OR "encryption broken"', 'NSA OR CISA advisory', 'Pentagon contract award AI OR space OR drone',
         'DOE OR NRC nuclear award OR approval', '"added to S&P 500" OR "join the S&P 500" OR "Nasdaq-100"', 'export ban chips China',
         # Dec 22 (Anthropic crypto notes -> Zcash +30%, CYPH +16%): what the AI labs publish, and coin news
         'Anthropic (publishes OR research OR launches OR releases OR finds)', 'OpenAI (publishes OR research OR launches OR releases OR finds)',
         'Zcash OR "privacy coin" OR "bitcoin jumps" OR "bitcoin plunges"',
         'cyberattacks companies (WSJ OR Reuters OR Bloomberg OR CNBC)']   # Dec 22: the WSJ "printing records on paper" miss
# =============================================================================================

WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "")
SEC_UA = os.environ.get("SEC_UA", "news-radar contact@example.com")
STATE_FILE, ARCHIVE = "state.json", "headlines.csv"
SEEN_MAX = 20000   # headline memory; was sorted()[-8000:], which dropped random keys so old headlines came back as new every run
FEEDS = (["https://nvidianews.nvidia.com/releases.xml",
          "https://www.globenewswire.com/RssFeed/subjectcode/27-Mergers%20And%20Acquisitions/feedTitle/GlobeNewswire",
          "https://www.globenewswire.com/RssFeed/industry/9576-Semiconductors/feedTitle/GlobeNewswire",
          "https://www.prnewswire.com/rss/technology-latest-news/technology-latest-news-list.rss",
          # Dec 12: wider wire coverage (if a URL stops working the run just logs "feed error" and carries on)
          "https://feed.businesswire.com/rss/home/?rss=G1QFDERJXkJeEFtRWA==",
          "https://www.globenewswire.com/RssFeed/orgclass/1/feedTitle/GlobeNewswire%20-%20News%20about%20Public%20Companies",
          "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&count=100&output=atom",
          # Dec 19 (WOLF lesson): all PR Newswire releases + Newswire.com, not just tech
          "https://www.prnewswire.com/rss/news-releases-list.rss",
          "https://www.newswire.com/newsroom/rss/all",
          "https://www.coindesk.com/arc/outboundfeeds/rss/", "https://www.theblock.co/rss.xml",
          "https://cointelegraph.com/rss", "https://decrypt.co/feed"]
         + [f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US" for t in WATCH]
         + [f"https://www.reddit.com/r/{r}/new/.rss" for r in ["stocks", "wallstreetbets", "investing"]]
         + ["https://news.google.com/rss/search?q=" + requests.utils.quote(q + " when:1d") + "&hl=en-US&gl=US&ceid=US:en" for q in GNEWS])


# ------------------------- SEC company list: any listed company name/CIK -> ticker -------------------------
# Dec 19 (WOLF lesson): the radar only knew ~150 names, so "Wolfspeed" was tagged as MU only. Now every SEC-listed
# company name is recognized. Cached in sec_tickers.json, refreshed weekly from sec.gov.
SEC_FILE, NAME2T, CIK2T = "sec_tickers.json", {}, {}
SUFFIX = set("inc incorporated corp corporation co company ltd limited plc holdings holding group sa nv ag se lp llc the class a b "
             "de new trust bancorp".split())
COMMON = set("advance private immersion virginia jacobs series sports funding round placement tomorrow "
             "target global american general national international united digital first smart power energy solar capital "
             "financial health medical systems technologies technology resources partners industries services solutions "
             "network networks enterprise enterprises advanced applied premier pacific atlantic western eastern northern southern "
             "central america alpha beta delta gamma omega summit legacy liberty freedom pioneer frontier vision future nexus "
             "matter matters block square match booking public select simply better genius rocket opendoor upstart realty "
             "republic popular prudential progressive principal sprouts guess express children kraft visa ford".split())


def _norm(name):
    w = re.sub(r"[^a-z0-9& ]", " ", name.lower()).split()
    while w and w[-1] in SUFFIX:
        w.pop()
    while w and w[0] == "the":
        w.pop(0)
    return " ".join(w)


def load_names(entries=None):
    """entries: list of (cik, ticker, title). None = load from SEC (cached weekly)."""
    if entries is None:
        data = None
        try:
            if os.path.exists(SEC_FILE) and time.time() - os.path.getmtime(SEC_FILE) < 7 * 86400:
                data = json.load(open(SEC_FILE))
        except Exception:
            data = None
        if not data:
            try:
                data = requests.get("https://www.sec.gov/files/company_tickers.json", headers={"User-Agent": SEC_UA}, timeout=30).json()
                json.dump(data, open(SEC_FILE, "w"))
            except Exception as e:
                print("sec list error", e); data = {}
        entries = [(int(v["cik_str"]), v["ticker"], v["title"]) for v in data.values()]
    first = {}
    for cik, t, title in entries:            # SEC file is roughly largest companies first: keep the first ticker per name
        if "-" in t or not t.isalpha():
            continue
        CIK2T.setdefault(int(cik), t)
        n = _norm(title)
        if len(n) >= 4:
            NAME2T.setdefault(n, t)
            f = n.split()[0]
            first.setdefault(f, set()).add(t)
    for k in list(NAME2T):                    # Dec 21: one-word company names that are ordinary words never match
        if k in COMMON or k in ("nasdaq", "nyse", "news", "wire"):
            del NAME2T[k]


def sec_ticks(raw):
    """Tickers of listed companies named in a headline (capitalized names only) or in an EDGAR 8-K title (CIK)."""
    out = [CIK2T[int(c)] for c in re.findall(r"\((\d{10})\)", raw) if int(c) in CIK2T]
    raw = re.sub(r"\((?:NASDAQ|NYSE|NYSE American|OTC\w*|TSX\w*)\s*:\s*[A-Z.]+\)", " ", raw, flags=re.I)
    words_ = re.findall(r"[A-Z][A-Za-z0-9&.\-]*", raw)
    i = 0
    while i < len(words_):
        for j in range(min(len(words_), i + 4), i, -1):
            t = NAME2T.get(_norm(" ".join(words_[i:j])))
            if t:
                if t not in out:
                    out.append(t)
                i = j - 1
                break
        i += 1
    return out


def money_value(m):
    if not m:
        return 0
    x, u = float(m.group(1)), m.group(2).lower()
    return x * (1e9 if u in ("billion", "bn", "b") else 1e6)


# ------------------------------------ classify one headline ------------------------------------
def classify(title, summary="", src=""):
    """Returns a dict describing the headline, or None for junk/irrelevant."""
    if re.search(JUNK, title.lower().strip()):
        return None
    raw, text = f"{title} {summary}", f"{title} {summary}".lower()
    tick = [t for t in WATCH if (t not in AMBIG and re.search(rf"\b{t.lower()}\b", text)) or re.search(rf"\${t}\b|\(\w*:?\s?{t}\)", raw)]
    tick += [t for n, t in NAMES.items() if re.search(rf"\b{re.escape(n)}\b", text) and t not in tick]
    new = [m.upper() for m in LISTED.findall(raw) if m.upper() not in tick]
    new += [t for t in sec_ticks(title) if t not in tick and t not in new]   # Dec 21: title only (summaries caused false tags)
    money, giant, theme = MONEY.search(raw), re.search(GIANTS, text), re.search(THEMES, text)
    deal, risk, rumor, soft = (re.search(x, text) for x in (DEAL, RISK, RUMOR, SOFT))
    srcl = f"{src} {title.rsplit(' - ', 1)[-1] if ' - ' in title else ''}".lower()
    tier = 1 if re.search(TIER1, srcl) else 2 if re.search(TIER2, srcl) else 4 if "reddit" in srcl else 3
    big = money_value(money) >= 5e7
    if new and (deal or rumor) and not risk and (giant or theme or tier == 1 or big or tick):
        tick += [t for t in new[:3]]          # Dec 19: unknown company tied to a big partner/theme, a wire release, $50M+, or a watched name
    if not (tick or giant or theme):
        return None
    if theme and not tick and not re.search(r"stablecoin|crypto (bill|law)", theme.group(0)) and \
            re.search(r"\b(kaspa|bitcoin|btc|ethereum|solana|xrp|token|coin|blockchain|altcoin)\b", text):
        return None                                   # Dec 21: crypto-coin chatter is not a stock theme
    if not (deal or risk or rumor or money or theme):
        return None
    kind = "RUMOR" if rumor else "RISK" if risk and not deal else "DEAL" if deal or money else "THEME"
    if rumor and tier >= 3 and re.search(r"bloomberg|reuters|wsj|wall street journal|cnbc|financial times|the information|semafor", text):
        tier = 2                                    # aggregator headline that cites a tier-1 outlet ("report that...", "Bloomberg says")
    stage = 1 if (rumor and tier >= 3) else 2 if rumor else 3
    return dict(title=title, tick=tick, kind=kind, stage=stage, tier=tier, money=money.group(0) if money else "",
                big=money_value(money) >= 1e8 and bool(re.search(r"\bannounc|enters? into|\bsigns?\b|agree", text))
                and not re.search(r"grant|donat|pledge|scholarship|philanthrop|charit", text),
                soft=bool(soft), giant=giant.group(0) if giant else "", theme=theme.group(0) if theme else "")


def is_scoop(c, n_sources):
    """Credible early story worth posting before the stock moves."""
    credible = c["tier"] <= 2 or n_sources >= 3
    if c["kind"] == "RUMOR":
        return credible and bool(c["tick"] or c["giant"] or c["theme"])
    if c["kind"] == "THEME":
        return credible
    if c["kind"] == "DEAL":
        return bool(c["tick"]) and ((c["tier"] == 1 and money_value(MONEY.search(c["money"])) >= 1e7 and not c["soft"]) or c.get("big", False))  # $100M+ announced deal counts even if worded "collaboration"
    if c["kind"] == "RISK":
        return c["tier"] <= 2 and any(t in HOLDINGS for t in c["tick"])
    return False


# ------------------------- plain-English alert text (Sako, Dec 21: "explain like I'm 5") -------------------------
STARS = {3: "⭐⭐⭐ Strong", 2: "⭐⭐ Medium", 1: "⭐ Weak / early"}
PLAIN = {"DEAL": "A company announced a deal{m}.", "RUMOR": "Reporters say something may happen{m}, but the company has NOT confirmed it.",
         "THEME": "Big-picture news about **{th}**. It can move a whole group of stocks, not just one.",
         "RISK": "Bad news for the company (like selling new shares, a delay, a probe or a lower forecast)."}


def eli5_scoop(c, n, link):
    k, m = c["kind"], c["money"]
    if k == "DEAL":
        stars = 3 if (c["stage"] == 3 and money_value(MONEY.search(m)) >= 1e8 and (c["tier"] == 1 or c.get("big"))) else 2 if (m or c["tier"] == 1) else 1
        why = ("official and big money ($100M+)" if stars == 3 else "official, but smaller or no dollar amount" if stars == 2 else "small or vague")
        if c["soft"] and stars < 3:
            stars, why = min(stars, 2), why + "; early-stage wording (partnership/MOU), may not mean real money yet"
        elif c["soft"]:
            why += "; worded as a 'collaboration', so read how much is cash now vs later"
    elif k == "RUMOR":
        stars = 2 if c["stage"] == 2 else 1
        why = "a big news outlet reports it, not confirmed yet" if stars == 2 else "unconfirmed chatter from a small source"
    elif k == "THEME":
        stars = 2 if (n >= 3 or c["tier"] <= 2) else 1
        why = f"{n} sources / major outlet" if stars == 2 else "one smaller source"
    else:
        stars, why = 2, "warning sign for the stock"
    tick = " ".join(f"${t}" for t in c["tick"]) or "no single stock"
    own = "\n👜 **You own:** " + " ".join(f"${t}" for t in c["tick"] if t in HOLDINGS) if any(t in HOLDINGS for t in c["tick"]) else ""
    emoji = {"RUMOR": "🟠", "THEME": "🟣", "DEAL": "🟢", "RISK": "🔴"}[k]
    plain = PLAIN[k].format(m=f" worth **{m}**" if m else "", th=c["theme"] or c["giant"] or "a trend")
    return (f"{emoji} **{k} · {tick}** · {STARS[stars] if k != 'RISK' else '⚠️ Warning'}\n"
            f"**What happened:** {c['title'][:200]}\n**In plain words:** {plain}\n**How good:** {why}.{own}\n↳ {link}")


def eli5_mover(t, pct, px, pace, why_text, outside=""):
    up = pct > 0
    known = not why_text.startswith("no headline")
    stars = 3 if known and (pace >= 5 or abs(pct) >= 10) else 2 if known else 1
    reason = ("big move, heavy trading, and there's news behind it" if stars == 3 else "news found, normal-ish size move" if stars == 2
              else "no news found yet: could be an early leak, or just noise")
    own = "\n👜 **You own this.**" if t in HOLDINGS else ""
    return (f"{'📈' if up else '📉'} **${t} {'UP' if up else 'DOWN'} {abs(pct)}%** · ${px} · {STARS[stars]}{outside}\n"
            f"**In plain words:** {t} is {'up' if up else 'down'} {abs(pct)}% today with {pace}x its usual trading, so big money is "
            f"{'buying' if up else 'selling'}.\n**Why:** {why_text[:200]}\n**How good:** {reason}.{own}")


def words(t):
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9$]{3,}", re.sub(r" - [^-]+$", "", t.lower())) if w not in STOP}


def same_story(a, b, ka, kb):
    shared = len(a & b)
    return shared / max(1, min(len(a), len(b))) >= 0.5 or (ka == kb and shared >= 2)


# ------------------------------------------ prices ------------------------------------------
def is_mover(t, pct, pace):
    return abs(pct) >= MOVE_PCT and (t in VIP or pace >= VOL_MULT)


def vip_due(mv, last):
    """VIP names to post now: first time past MOVE_PCT, after another VIP_STEP points, or when the direction flips."""
    due = {}
    for t, v in mv.items():
        if t in VIP and (t not in last or (v[0] > 0) != (last[t] > 0) or abs(v[0]) >= abs(last[t]) + VIP_STEP):
            due[t] = v
    return due


def vip_text(due, why):
    rows = []
    for t, (pct, px, pace) in sorted(due.items(), key=lambda x: (x[0] not in HOLDINGS, -abs(x[1][0]))):
        rows.append(f"{'📈' if pct > 0 else '📉'} **${t} {'UP' if pct > 0 else 'DOWN'} {abs(pct)}%** · ${px} · {pace}x volume"
                    f"{' · 👜 **you own this**' if t in HOLDINGS else ''}\n↳ {why(t)[:120]}")
    return "🚨 **BIG MOVES IN YOUR STOCKS / MAJOR NAMES**\n" + "\n".join(rows[:8]) + (
        "\nAlso: " + ", ".join(f"${t} {due[t][0]:+}%" for t in sorted(due, key=lambda t: (t not in HOLDINGS, -abs(due[t][0])))[8:]) if len(due) > 8 else "")


def pick_alerts(alerts, st, market, premarket):
    """Which alerts get posted. Kinds: vip (no limit), move (price), news (headline)."""
    chosen = []
    for a in sorted(alerts, key=lambda a: -a[0]):
        kind = a[5]
        if kind == "vip":
            chosen.append(a); continue
        if sum(x[5] != "vip" for x in chosen) >= MAX_ALERTS_PER_RUN or st["count"] >= HARD_CAP_PER_DAY:
            continue
        if a[0] < PRIORITY_SCORE:
            if not market:
                if st["night"] >= MAX_OVERNIGHT:
                    continue
            elif kind == "news":
                if st["news"] >= (MAX_NEWS_PREMARKET if premarket else MAX_NEWS_PER_DAY):
                    continue
            elif st["moves"] >= MAX_ALERTS_PER_DAY:
                continue
        chosen.append(a)
        st["count"] += 1
        if not market:
            st["night"] += 1
        else:
            st["news" if kind == "news" else "moves"] += 1
    return chosen


def movers():
    """Watched tickers moving >= MOVE_PCT on >= VOL_MULT x normal volume pace (regular session)."""
    try:
        import yfinance as yf
    except ImportError:
        return {}
    syms = [t for t in WATCH if "." not in t]
    try:
        d = yf.download(syms, period="1mo", interval="1d", group_by="ticker", progress=False, auto_adjust=False)
    except Exception as e:
        print("price error", e); return {}
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5)))           # ET (ignores DST; fine for a pace estimate)
    mins = min(390, max(1, (now.hour * 60 + now.minute) - 570))         # minutes since 9:30
    out = {}
    for t in syms:
        try:
            df = d[t].dropna()
            if len(df) < 10 or df.index[-1].date() != now.date():
                continue                                                 # no bar for today yet (pre-market / closed)
            prev, last, vol = df.Close.iloc[-2], df.Close.iloc[-1], df.Volume.iloc[-1]
            pct, pace = 100 * (last / prev - 1), vol / (df.Volume.iloc[-21:-1].mean() * mins / 390)
            if is_mover(t, pct, pace):
                out[t] = (round(pct, 1), round(float(last), 2), round(pace, 1))
        except Exception:
            continue
    return out


def market_movers():
    """Dec 12: stocks OUTSIDE the watch list moving >= MARKET_MOVE_PCT on unusual volume, market hours only."""
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5)))
    mins = (now.hour * 60 + now.minute) - 570
    if now.weekday() >= 5 or not 15 <= mins <= 400:      # 9:45-16:10 ET: skip the noisy open and stale after-hours data
        return {}
    try:
        import yfinance as yf
    except ImportError:
        return {}
    seen = {}
    for q in ("day_gainers", "day_losers", "most_actives"):
        try:
            for x in yf.screen(q, count=100)["quotes"]:
                seen[x["symbol"]] = x
        except Exception as e:
            print("screen error", q, e)
    return pick_market_movers(seen.values(), min(390, mins))


def pick_market_movers(quotes, mins):
    out = {}
    for x in quotes:
        t = x.get("symbol", "")
        p, ch = x.get("regularMarketPrice") or 0, x.get("regularMarketChangePercent") or 0
        v, av, cap = x.get("regularMarketVolume") or 0, x.get("averageDailyVolume3Month") or 0, x.get("marketCap") or 0
        if t in WATCH or x.get("quoteType") != "EQUITY" or "." in t or "-" in t or p < 1 or cap < MARKET_MIN_CAP or not av:
            continue
        pace = v / (av * mins / 390)
        if abs(ch) >= MARKET_MOVE_PCT and pace >= MARKET_VOL_MULT:
            out[t] = (round(ch, 1), round(p, 2), round(pace, 1), round(cap / 1e9, 1), (x.get("shortName") or "")[:30])
    top = sorted(out, key=lambda t: -abs(out[t][0]))[:MAX_MARKET_MOVERS]
    return {t: out[t] for t in top}


def squeeze_quotes():
    """Heavily shorted US stocks that are up a lot today. Returns (quotes, exact): exact=False means the backup list was used."""
    import yfinance as yf
    try:
        q = yf.EquityQuery
        rules = [q("eq", ["region", "us"]), q("gte", ["short_percentage_of_float.value", SQ_MIN_SHORT]),
                 q("gte", ["percentchange", SQ_MOVE_PCT]), q("gte", ["intradayprice", SQ_MIN_PRICE]), q("gte", ["intradaymarketcap", SQ_MIN_CAP])]
        return yf.screen(q("and", rules), count=100, sortField="percentchange", sortAsc=False)["quotes"], True
    except Exception as e:
        print("squeeze: exact filter refused, using backup list:", str(e)[:80])
    try:
        return yf.screen("most_shorted_stocks", count=SQ_BACKUP_TOP)["quotes"], False
    except Exception as e:
        print("squeeze: backup list failed too:", str(e)[:80])
        return [], False


def pick_squeezes(quotes, mins, skip=()):
    out = {}
    for x in quotes:
        t = x.get("symbol", "")
        p, ch = x.get("regularMarketPrice") or 0, x.get("regularMarketChangePercent") or 0
        v, av, cap = x.get("regularMarketVolume") or 0, x.get("averageDailyVolume3Month") or 0, x.get("marketCap") or 0
        if (t in WATCH or t in skip or x.get("quoteType") != "EQUITY" or "." in t or "-" in t or not av
                or p < SQ_MIN_PRICE or cap < SQ_MIN_CAP or v * p < SQ_MIN_USD):
            continue
        pace = v / (av * mins / 390)
        if ch >= SQ_MOVE_PCT and pace >= SQ_VOL_MULT:
            out[t] = dict(pct=round(ch, 1), px=round(p, 4 if p < 1 else 2), pace=round(pace, 1), cap=cap, name=(x.get("shortName") or "")[:30],
                          high=x.get("regularMarketDayHigh") or p)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["pct"]))


def squeeze_facts(t):
    """Short interest, debt and the 5-day run. Anything Yahoo won't give is left out (never guessed)."""
    import yfinance as yf
    f, tk = {}, yf.Ticker(t)
    try:
        i = tk.info or {}
        f.update(short=100 * i["shortPercentOfFloat"] if i.get("shortPercentOfFloat") else None, cover=i.get("shortRatio"),
                 asof=i.get("dateShortInterest"), debt=i.get("totalDebt"))
    except Exception:
        pass
    try:
        if not f.get("debt"):
            f["debt"] = float(tk.quarterly_balance_sheet.loc["Total Debt"].dropna().iloc[0])
    except Exception:
        pass
    try:
        c = tk.history(period="1mo").Close.dropna()
        f["run5"] = 100 * (c.iloc[-1] / c.iloc[-6] - 1)
    except Exception:
        pass
    return f


def dollars(x):
    return f"${x / 1e9:.1f}B" if x >= 1e9 else f"${x / 1e6:.0f}M"


def squeeze_text(t, q, f, exact, n, headline):
    if f.get("short"):
        asof = f" (reported {dt.datetime.fromtimestamp(f['asof'], dt.timezone.utc):%b %d}, may be stale)" if f.get("asof") else " (may be stale)"
        short = f"{f['short']:.0f}% of the float{asof}"
    else:
        short = f"over {SQ_MIN_SHORT:.0f}% of the float (may be stale)" if exact else f"among Yahoo's {SQ_BACKUP_TOP} most-shorted stocks (exact % not available)"
    cover = f" · {f['cover']:.1f} days to cover" if f.get("cover") else ""
    debt = f"{dollars(f['debt'])} debt vs {dollars(q['cap'])} market cap" if f.get("debt") else f"{dollars(q['cap'])} market cap (debt not available)"
    run = f"{f['run5']:+.0f}% over 5 days" if f.get("run5") is not None else "5-day move not available"
    off = 100 * (1 - q["px"] / q["high"]) if q["high"] else 0
    label = f"PAPER TEST #{n}/{SQ_PAPER_TEST}, no real money" if n <= SQ_PAPER_TEST else f"alert #{n}"
    return (f"⚡ **SQUEEZE WATCH · ${t} UP {q['pct']}%** · ${q['px']} · {q['name']} · _{label}_\n"
            f"**In plain words:** many traders bet against this stock and it's jumping on {q['pace']}x its usual trading. They may be forced to buy back, "
            f"which can push it higher fast. It can drop just as fast.\n"
            f"**Shorts:** {short}{cover}\n**Already ran:** {run}, now {off:.0f}% below today's high\n**Balance sheet:** {debt}\n"
            f"**News:** {headline[:200]}\n⚠️ Companies short on cash often sell new shares into a spike.")


def squeeze_result(p, bars, daily):
    """Score one paper alert. bars = 15-min bars after the alert, daily = daily bars. None until 3 later sessions have closed."""
    day = dt.date.fromisoformat(p["day"])
    later = daily[[d.date() > day for d in daily.index]]
    if len(later) < 3 or not len(bars):
        return None
    px = p["px"]
    if "Stock Splits" in daily:
        for ratio in later["Stock Splits"]:
            px = px / ratio if ratio else px             # Yahoo rewrites old prices after a split, so move the entry too
    g = lambda x: round(100 * (float(x) / px - 1), 1)
    return dict(high=g(bars.High.max()), low=g(bars.Low.min()), d1=g(later.Close.iloc[0]), d3=g(later.Close.iloc[2]))


def squeeze_followups(st, now, today):
    """Post what happened after each paper alert, 3 sessions later."""
    due = [p for p in st["sq_log"] if "d3" not in p and now - p["t"] > 3 * 86400 and p.get("tried") != today]
    if not due:
        return
    import yfinance as yf
    for p in due:
        try:
            tk = yf.Ticker(p["tick"])
            daily, bars = tk.history(period="1mo", auto_adjust=False), tk.history(period="1mo", interval="15m", auto_adjust=False)
            et = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5)))
            if (et.hour, et.minute) < (16, 15):
                daily = daily[[d.date() < et.date() for d in daily.index]]     # today's bar isn't final yet
            end = [d.date() for d in daily.index if d.date() > dt.date.fromisoformat(p["day"])][:3]
            bars = bars[[b.timestamp() >= p["t"] and bool(end) and b.date() <= end[-1] for b in bars.index]]
            res = squeeze_result(p, bars, daily)
        except Exception as e:
            print("squeeze follow-up error", p["tick"], str(e)[:80]); p["tried"] = today; continue
        if not res:
            continue
        p.update(res)
        done = [x for x in st["sq_log"] if "d3" in x]
        avg = lambda k: sum(x[k] for x in done) / len(done)
        send(f"🧾 **SQUEEZE RESULT #{p['n']} · ${p['tick']}** (alert at ${p['px']})\n"
             f"Best {p['high']:+.1f}% · worst {p['low']:+.1f}% · next close {p['d1']:+.1f}% · 3rd close {p['d3']:+.1f}%\n"
             f"**So far ({len(done)} scored):** {sum(x['d3'] > 0 for x in done)} still up at the 3rd close · average {avg('d3'):+.1f}% · average best {avg('high'):+.1f}%\n"
             f"_Paper only. Research only._")


def squeeze_watch(st, now, today):
    et = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5)))
    mins = (et.hour * 60 + et.minute) - 570
    st.setdefault("sq_log", [])
    squeeze_followups(st, now, today)
    used = sum(p["day"] == today for p in st["sq_log"])
    if et.weekday() >= 5 or not 15 <= mins <= 390 or used >= SQ_MAX_PER_DAY:
        return
    quotes, exact = squeeze_quotes()
    recent = {p["tick"] for p in st["sq_log"] if now - p["t"] < 5 * 86400}       # one alert per squeeze, not one per day
    # Yahoo's last trade must be from today (on a holiday it would still show the previous session)
    quotes = [x for x in quotes if dt.datetime.fromtimestamp(x.get("regularMarketTime") or 0, et.tzinfo).date() == et.date()]
    for t, q in list(pick_squeezes(quotes, mins, recent).items())[:SQ_MAX_PER_DAY - used]:
        n = max((p["n"] for p in st["sq_log"]), default=0) + 1
        send(squeeze_text(t, q, squeeze_facts(t), exact, n, quick_headline(t)) + "\n_Unverified auto-alert. Research only._")
        st["sq_log"].append(dict(n=n, tick=t, day=today, t=now, px=q["px"], pct=q["pct"]))


def quick_headline(t):
    """Newest non-junk Yahoo headline for a ticker outside the watch list."""
    try:
        f = feedparser.parse(requests.get(f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US",
                                          headers={"User-Agent": "Mozilla/5.0 news-radar"}, timeout=15).content)
        for e in f.entries[:10]:
            if not re.search(JUNK, e.get("title", "").lower()):
                return e["title"]
    except Exception:
        pass
    return "no headline found yet (check the news)"


# ------------------------------------------- output -------------------------------------------
# ------------------------- AI LAB + CRYPTO WATCH (Dec 22: the Zcash / CYPH miss) -------------------------
# A) an AI lab publishes/launches something that touches a sector -> name the stocks and coins it could move.
# B) a big coin jumps or drops fast -> price first, headline second. Runs 24/7.
# C) a lab puts a new public project on GitHub in one of those areas (often hours before the news sites).
AI_MAX_PER_DAY, COIN_MAX_PER_DAY = 5, 5
LABS = r"\b(anthropic|claude|openai|chatgpt|deepmind)\b"
AI_ACT = (r"\b(publish\w*|research\w*|releas\w*|launch\w*|unveil\w*|introduc\w*|debut\w*|finds?|found|proves?|breaks?|cracks?|solves?|"
          r"discover\w*|prais\w*|warns?|flags?|notes?|study|paper|new tool|after)\b")
SECTORS = [("Zcash / privacy coins", r"zcash|\bzec\b|privacy coin", "ZEC CYPH"),
           ("crypto", r"bitcoin|\bbtc\b|ethereum|\bcrypto(currenc\w+)?\b|blockchain|stablecoin", "BTC ETH MSTR COIN BMNR CYPH"),
           ("encryption / quantum", r"cryptograph\w*|encryption|post-quantum|quantum", "LAES ARQQ BTQ QUBT IONQ"),
           ("cybersecurity", r"cyber\w*|security (tool|flaw|hole|product|scanner)\w*|vulnerabilit\w+|zero-day\w*|malware", "CRWD PANW ZS QLYS TENB RPD"),
           ("design / 3D", r"\bdesign (tool|app|software)|\b3d\b|\bcad\b|figma|photoshop", "ADBE FIG ADSK"),
           ("legal", r"\blegal\b|law firms?|lawyers?", "TRI"),
           ("tax / accounting", r"\btax(es)?\b|accounting|bookkeep\w+", "INTU HRB"),
           ("financial data", r"financial (data|analysts?)|wall street analysts?|bankers", "SPGI FDS MSCI"),
           ("drug discovery", r"drug discovery|protein|biolog\w+|drugmakers?", "RXRX SDGR"),
           ("education", r"tutor\w*|homework|language learning|education", "DUOL CHGG"),
           ("travel", r"travel (agent|booking)|book (flights|hotels)", "BKNG EXPE"),
           ("business software", r"\bsaas\b|enterprise software|software stocks|customer service|call cent\w+", "CRM NOW ADBE")]
COINS = {"BTC": (3.0, "MSTR COIN IREN"), "ETH": (4.0, "BMNR COIN"), "SOL": (5.0, "COIN"), "XRP": (5.0, "COIN"),
         "ZEC": (7.0, "CYPH"), "XMR": (6.0, "")}            # % move inside one hour that triggers, and the stocks tied to it
COIN_NAMES = {"BTC": r"bitcoin|\bbtc\b", "ETH": r"ethereum|\bether\b|\beth\b", "SOL": r"solana", "XRP": r"\bxrp\b", "ZEC": r"zcash|\bzec\b", "XMR": r"monero|\bxmr\b"}
GH_ORGS = ["anthropics", "openai", "google-deepmind"]


def sector_of(text):
    return next(((n, k.split()) for n, rx, k in SECTORS if re.search(rx, text.lower())), None)


def ai_lab(title):
    """(sector, tickers) when a headline says an AI lab did something that touches a sector, else None."""
    t = title.lower()
    if not re.search(LABS, t) or not re.search(AI_ACT, t) or re.search(r"should you|stocks? to buy|is it a buy|lawsuit|sues?\b|ipo\b|valuation", t):
        return None
    return sector_of(t)


def fresh(e, now, hours=3):
    p = e.get("published_parsed") or e.get("updated_parsed")
    return bool(p) and -600 < now - calendar.timegm(p) < hours * 3600


def note_ai(st, title, link, srcl, now):
    """Remember AI-lab and coin headlines; the posting decision is made once per run in ai_alerts()."""
    for c, rx in COIN_NAMES.items():
        if re.search(rx, title.lower()):
            st["coin_heads"][c] = [now, title[:160]]
    hit = ai_lab(title)
    if hit:
        src = title.rsplit(" - ", 1)[1].lower() if " - " in title else re.sub(r"https?://(www\.)?([^/]+).*", r"\2", srcl)
        h = st["ai_hits"].setdefault(hit[0], dict(t=now, title=title, link=link, src=[], ticks=hit[1], done=False))
        if src not in h["src"]:
            h["src"].append(src)


def ai_alerts(st, now, today):
    st["ai_hits"] = {k: v for k, v in st["ai_hits"].items() if now - v["t"] < 12 * 3600}      # one alert per sector per 12h
    out = []
    for sec, h in st["ai_hits"].items():
        strong = len(h["src"]) >= 2 or re.search(TIER2, " ".join(h["src"]))
        if h["done"] or not strong or st["ai_n"] >= AI_MAX_PER_DAY:
            continue
        h["done"] = True; st["ai_n"] += 1
        out.append(f"🤖 **AI LAB NEWS · {sec}** · {len(h['src'])} source{'s' if len(h['src']) > 1 else ''}\n**What happened:** {h['title'][:200]}\n"
                   f"**In plain words:** a big AI company did something in this area. Stocks and coins tied to it can jump or drop within minutes.\n"
                   f"**Tied to it:** {' '.join('$' + t for t in h['ticks'])}\n↳ {h['link']}")
    return out


def coin_moves(closes):
    """closes: {coin: list of 5-minute closes, oldest first}. Moves over the last hour past each coin's trigger."""
    out = {}
    for c, v in closes.items():
        if len(v) >= 13:
            pct = 100 * (v[-1] / v[-13] - 1)
            if abs(pct) >= COINS[c][0]:
                out[c] = (round(pct, 1), v[-1])
    return out


def coin_alerts(st, now):
    import yfinance as yf
    linked = sorted({t for _, k in COINS.values() for t in k.split()})
    d = yf.download([c + "-USD" for c in COINS], period="1d", interval="5m", progress=False, auto_adjust=False)["Close"]
    if d.empty or now - d.index[-1].timestamp() > 1800:
        return []
    mv = coin_moves({c: d[c + "-USD"].dropna().tolist() for c in COINS if c + "-USD" in d})
    out, px = [], None
    for c, (pct, last) in sorted(mv.items(), key=lambda x: -abs(x[1][0]) / COINS[x[0]][0]):
        prev = st["coins"].get(c)
        if prev and now - prev[0] < 6 * 3600 and (prev[1] > 0) == (pct > 0) or st["coin_n"] >= COIN_MAX_PER_DAY:
            continue
        st["coins"][c] = [now, pct]; st["coin_n"] += 1
        if px is None:
            try:
                p = yf.download(linked, period="2d", interval="5m", prepost=True, progress=False, auto_adjust=False)["Close"]
                q = yf.download(linked, period="5d", progress=False, auto_adjust=False)["Close"]
                today = p.index[-1].tz_convert("America/New_York").date()
                px = {}
                for t in linked:
                    base = q[t].dropna(); base = base[[x.date() < today for x in base.index]]
                    px[t] = (float(p[t].dropna().iloc[-1]), 100 * (float(p[t].dropna().iloc[-1]) / float(base.iloc[-1]) - 1))
            except Exception:
                px = {}
        ties = COINS[c][1].split()
        stocks = " · ".join(f"${t}" + (f" ${px[t][0]:.2f} ({px[t][1]:+.1f}% today)" if t in px else "") for t in ties) or "no US stock I track"
        head = st["coin_heads"].get(c)
        out.append(f"🪙 **{c} {'UP' if pct > 0 else 'DOWN'} {abs(pct)}% IN ONE HOUR** · ${last:,.2f}\n**Stocks tied to it:** {stocks}\n"
                   f"**Why:** {head[1] if head and now - head[0] < 6 * 3600 else 'no headline found yet. Price moved first.'}\n"
                   f"**Careful:** fast coin moves often give a lot back.")
    return out


def github_alerts(st, now):
    out = []
    for org in GH_ORGS:
        r = requests.get(f"https://api.github.com/orgs/{org}/repos?sort=pushed&per_page=100", headers={"User-Agent": "news-radar"}, timeout=15)
        if r.status_code != 200:
            print("github", org, r.status_code); continue
        repos, known = r.json(), st["gh"].get(org)
        for x in repos if known is not None else []:                       # first look only builds memory
            age = now - calendar.timegm(time.strptime(x["created_at"], "%Y-%m-%dT%H:%M:%SZ"))
            sec = sector_of(f"{x['name'].replace('-', ' ').replace('_', ' ')} {x.get('description') or ''}")
            if x["id"] not in known and not x.get("fork") and age < 60 * 86400 and sec:
                out.append(f"🧪 **{org.upper()} PUBLISHED SOMETHING NEW · {sec[0]}**\n**What:** {x['name']}: {(x.get('description') or 'no description')[:200]}\n"
                           f"**In plain words:** an AI lab just made a project public. News sites may not have it yet.\n"
                           f"**Tied to it:** {' '.join('$' + t for t in sec[1])}\n↳ {x['html_url']}")
        st["gh"][org] = sorted(set(known or []) | {x["id"] for x in repos})
    return out


def lab_and_coin_watch(st, now, today):
    """Own small budgets; every part can fail alone without stopping the news alerts."""
    posts = ai_alerts(st, now, today)
    if now - st.get("coin_t", 0) >= 240:
        st["coin_t"] = now
        try:
            posts += coin_alerts(st, now)
        except Exception as e:
            print("coin error", str(e)[:120])
    if now - st.get("gh_t", 0) >= 600:
        st["gh_t"] = now
        try:
            posts += github_alerts(st, now)
        except Exception as e:
            print("github error", str(e)[:120])
    for x in posts:
        send(x + "\n_Unverified auto-alert. Research only._")
    return len(posts)


def send(text):
    if WEBHOOK:
        requests.post(WEBHOOK, json={"content": text[:1990], "username": "News Radar",
                                     "allowed_mentions": {"users": [PING_USER_ID] if PING_USER_ID else []}}, timeout=15)
        time.sleep(1.2)
    else:
        print(text, "\n---")


def ping(ticks):
    return f"<@{PING_USER_ID}> " if PING_USER_ID and any(t in HOLDINGS for t in ticks) else ""


def main():
    load_names()
    st = {"seen": [], "posted": [], "movers": {}, "day": "", "count": 0, "heads": {}}
    try:
        st.update(json.load(open(STATE_FILE)))
    except Exception:
        pass
    first_run = not st["seen"]
    seen, today, now = set(st["seen"]), (dt.datetime.utcnow() - dt.timedelta(hours=5)).date().isoformat(), time.time()
    seen_order = list(st["seen"])                  # oldest first; new keys are appended so the cap drops the OLDEST
    if st["day"] != today:
        st.update(day=today, count=0, night=0, news=0, moves=0, movers={}, vip={})
    if st.get("lab_day") != today:
        st.update(lab_day=today, ai_n=0, coin_n=0)
    for k0, v0 in (("ai_hits", {}), ("coin_heads", {}), ("coins", {}), ("gh", {}), ("night", 0), ("news", 0), ("moves", 0), ("vip", {})):
        st.setdefault(k0, v0)
    st["posted"] = [p for p in st["posted"] if now - p["t"] < 24 * 3600]
    slow = now - st.get("slow_t", 0) >= SLOW_EVERY
    if slow:
        st["slow_t"] = now

    # 1) collect + classify + group into stories
    stories = []                                   # [classification, words, key, n_sources, link]
    for url in FEEDS:
        if not slow and not re.search(r"sec\.gov|globenewswire|prnewswire|businesswire|newswire\.com|nvidianews", url):
            continue
        try:
            hdr = {"User-Agent": SEC_UA if "sec.gov" in url else "Mozilla/5.0 news-radar"}
            feed = feedparser.parse(requests.get(url, headers=hdr, timeout=20).content)
        except Exception as e:
            print("feed error", url, e); continue
        for e in feed.entries[:60]:
            key = hashlib.sha1((e.get("link") or e.get("title", "")).encode()).hexdigest()
            if key in seen:
                continue
            seen.add(key); seen_order.append(key)
            if fresh(e, now):
                note_ai(st, e.get("title", ""), e.get("link", ""), url, now)
            c = classify(e.get("title", ""), re.sub("<[^>]+>", " ", e.get("summary", "")), url)
            if not c:
                continue
            w, k = words(c["title"]), (c["tick"][0] if c["tick"] else c["theme"] or c["giant"], c["kind"])
            for s in stories:
                if same_story(w, s[1], k, s[2]):
                    s[3] += 1; s[1] |= w
                    if c["tier"] < s[0]["tier"]:
                        s[0], s[4] = c, e.get("link", "")      # keep the most credible version
                    break
            else:
                stories.append([c, w, k, 1, e.get("link", "")])

    # remember the latest headline per ticker for 48h (so a MOVER can explain itself even if the news came earlier)
    st["heads"] = {t: v for t, v in st.get("heads", {}).items() if now - v[0] < 48 * 3600}
    for c, w, k, n, link in sorted(stories, key=lambda s: -s[3]):
        for t in c["tick"]:
            st["heads"].setdefault(t, [now, c["title"]])
        if c["theme"]:
            st["heads"].setdefault("theme:" + c["theme"], [now, c["title"]])

    # 2) archive everything (for looking back)
    new_file = not os.path.exists(ARCHIVE)
    archived = set() if new_file else {r[-1] for r in csv.reader(open(ARCHIVE, newline="")) if r}   # never archive a link twice
    with open(ARCHIVE, "a", newline="") as f:
        wr = csv.writer(f)
        if new_file:
            wr.writerow(["time_utc", "tickers", "kind", "stage", "tier", "sources", "title", "link"])
        for c, w, k, n, link in stories:
            if link in archived:
                continue
            archived.add(link)
            wr.writerow([dt.datetime.utcnow().isoformat(timespec="minutes"), " ".join(c["tick"]), c["kind"], c["stage"], c["tier"], n, c["title"], link])

    if first_run:                                  # first run only builds memory
        st["seen"] = seen_order[-SEEN_MAX:]; json.dump(st, open(STATE_FILE, "w")); print("memory built"); return

    def already(w, k):
        return any(same_story(w, set(p["w"]), k, tuple(p["k"])) for p in st["posted"])

    alerts = []
    # 3) MOVER alerts: price first, then attach the headline that explains it.
    #    3+ names moving the same way at once = one GROUP MOVE post (the Nov 27 PQC pattern), not 10 posts.
    def why(t):
        hits = [s for s in stories if t in s[0]["tick"]]
        for s in sorted(hits, key=lambda s: s[0]["kind"] not in ("RUMOR", "DEAL")):
            return s[0]["title"]
        for p in st["posted"]:
            if t in p.get("tick", []):
                return p["title"]
        if t in st["heads"]:
            return st["heads"][t][1]
        return "no headline found yet (check for rumors)"
    allmv = movers() if slow else {}
    due = vip_due(allmv, st["vip"])
    if due:
        alerts.append((100, ping(list(due)) + vip_text(due, why), None, None, None, "vip"))
    mv = {t: v for t, v in allmv.items() if t not in VIP and st["movers"].get(t) != ("up" if v[0] > 0 else "down")}
    for side, arrow in (("up", "▲"), ("down", "▼")):
        group = sorted([(t, v) for t, v in mv.items() if (v[0] > 0) == (side == "up")], key=lambda x: -abs(x[1][0]))
        if len(group) >= 3:
            names = ", ".join(f"${t} {arrow}{abs(v[0])}%" for t, v in group[:8])
            alerts.append((30, f"{ping([t for t, _ in group])}🔥 **{len(group)} STOCKS YOU WATCH MOVED {'UP' if side == 'up' else 'DOWN'} TOGETHER** · {names}\n"
                               f"**In plain words:** when several related stocks move at once, it's usually one theme or story lifting (or sinking) the whole group.\n"
                               f"↳ Why (top headline): {next((why(t) for t, _ in group if not why(t).startswith('no headline')), max(([v[0], v[1]] for k, v in st['heads'].items() if k.startswith('theme:')), default=[0, 'no headline found yet (check for rumors)'])[1])[:200]}\n↳ Often a theme rotation or a story still building: check for rumors",
                           None, [t for t, _ in group], side, "move"))
        else:
            for t, (pct, px, pace) in group:
                alerts.append((10 + abs(pct) + (10 if t in HOLDINGS else 0), ping([t]) + eli5_mover(t, pct, px, pace, why(t)),
                               None, [t], side, "move"))

    # 3b) MARKET MOVER alerts: big moves in names NOT on the watch list (new themes, overreactions elsewhere)
    for t, (pct, px, pace, capb, nm) in (market_movers() if slow else {}).items():
        side = "up" if pct > 0 else "down"
        if st["movers"].get(t) == side:
            continue
        arrow = "▲" if pct > 0 else "▼"
        alerts.append((min(19, 8 + abs(pct) / 2),
                       "🌐 " + eli5_mover(t, pct, px, pace, quick_headline(t), f" · {nm}, ${capb}B company you don't watch yet"),
                       None, [t], side, "move"))

    # 4) SCOOP alerts: credible early stories, posted before the stock moves
    for c, w, k, n, link in stories:
        if is_scoop(c, n) and not already(w, k):
            tag = {1: "STAGE 1 · rumor", 2: "STAGE 2 · credible leak", 3: "STAGE 3 · official"}[c["stage"]]
            emoji = {"RUMOR": "🟠", "THEME": "🟣", "DEAL": "🟢", "RISK": "🔴"}[c["kind"]]
            tick = " ".join(f"${t}" for t in c["tick"]) or (c["theme"] or c["giant"])
            extra = " · ".join(x for x in [c["money"], f"{n} sources" if n > 1 else "", "soft wording" if c["soft"] else ""] if x)
            alerts.append((5 + n + (3 - c["tier"]) + (3 if c["kind"] == "RUMOR" else 0)
                           + (15 if c["kind"] == "RUMOR" and c["stage"] == 2 else 0)
                           + (15 if any(t in HOLDINGS for t in c["tick"]) else 0)
                           + (15 if c["kind"] == "THEME" and re.search(r"\b(house|senate|congress|president|trump)\b", c["title"].lower())
                              and re.search(r"\b(pass(es|ed)?|signs?|signed|vetoe?[sd]?|approves?)\b", c["title"].lower()) else 0),
                           ping(c['tick']) + eli5_scoop(c, n, link),
                           (w, k, c["tick"], c["title"]), None, None, "news"))

    # 5) post within budgets
    et = dt.datetime.utcnow() - dt.timedelta(hours=5)
    market = et.weekday() < 5 and (8, 0) <= (et.hour, et.minute) <= (16, 30)
    chosen = pick_alerts(alerts, st, market, (et.hour, et.minute) < (9, 30))
    room = len(chosen)
    for _, text, story, t, side, kind in chosen:
        send(text + "\n_Unverified auto-alert. Research only._")
        if kind == "vip":
            st["vip"].update({tk: v[0] for tk, v in due.items()})
        for tk in (t or []):
            st["movers"][tk] = side
        if story:
            w, k, tick, title = story
            st["posted"].append({"t": now, "w": sorted(w), "k": list(k), "tick": tick, "title": title})
    # 5b) AI LAB + CRYPTO WATCH (own budget)
    try:
        lab_and_coin_watch(st, now, today)
    except Exception as e:
        print("lab/coin error", str(e)[:120])
    # 6) SQUEEZE WATCH (own budget). A failure here must never stop the news alerts.
    if slow:
        try:
            squeeze_watch(st, now, today)
        except Exception as e:
            print("squeeze error", str(e)[:120])
    st["seen"] = seen_order[-SEEN_MAX:]
    json.dump(st, open(STATE_FILE, "w"))
    print(f"stories {len(stories)} alerts {len(alerts)} posted {min(len(alerts), max(0, room))}")


if __name__ == "__main__":
    main()
