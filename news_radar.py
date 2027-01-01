"""
News Radar v8 - "price first" design (swing-trader style). Research alerts only, no trading.

Two alert types, everything else is archived quietly:
  A) HEADLINE -> WHO IS MOVING: a fresh headline plus the names that moved after it (price-only alerts removed Dec 22)
  B) SCOOP   - a credible early story (Reuters/Bloomberg-type "sources say", SEC/company release with $,
               or a big world THEME) -> post even before the stock moves (the PQC / Nov 30 case)
All tuning lives in SETTINGS. Run test_radar.py before changing anything.
"""
import html
import os, re, json, csv, hashlib, time, datetime as dt
import calendar
import feedparser, requests, warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)

# ============================ SETTINGS (edit these, not the code) ============================
MAX_ALERTS_PER_RUN = 4
MAX_ALERTS_PER_DAY = 12   # market-hours budget (8:00-16:30 ET weekdays)
MAX_OVERNIGHT = 4         # nights/weekends: only the best few, so the day budget is never eaten before the open
PRIORITY_SCORE = 20       # holdings, GROUP MOVES, credible (stage 2) rumors: always post, even if the budget is used
HARD_CAP_PER_DAY = 30     # absolute ceiling, so priority alerts can never spam
MAX_NEWS_PER_DAY = 8      # headline alerts (deals, themes, small rumors) have their own budget, so junk can't block price alerts...
MAX_ORIG_PER_DAY = 10     # Dec 22: press releases, SEC filings and government posts have their own slots, day and night, so news rewrites can't crowd them out
MAX_ORIG_PREMARKET = 5
MIN_DEAL_PCT = 3.0        # a deal for a stock off the watch list must be worth at least this % of the company
MAX_NEWS_PREMARKET = 3    # ...and at most this many of them before the 9:30 open
PING_USER_ID = os.environ.get("PING_USER_ID", "")
# Dec 19: always-on server mode. On the server the radar runs every ~60s; the fast sources (wires, SEC, Nvidia) are read
# every run, the slow/heavy ones (Yahoo per-ticker, Google News, Reddit, price movers) only every RADAR_SLOW_EVERY seconds
# so Yahoo does not block us. GitHub Actions leaves it at 0 = read everything every run (old behaviour).
SLOW_EVERY = int(os.environ.get("RADAR_SLOW_EVERY", "0"))   # your Discord user id (optional) -> @mention on top alerts
# Dec 22: SQUEEZE WATCH (the XRX / "Big Paper" case). Heavily shorted small caps, separate from the $2B rule above.
SQ_MIN_SHORT = 25.0       # % of the float sold short (reported only twice a month, so it can be stale)
SQ_MOVE_PCT, SQ_VOL_MULT = 12.0, 3.0           # up at least this much today, on at least this x normal volume pace
SQ_MIN_PRICE, SQ_MIN_CAP, SQ_MIN_USD = 0.50, 75e6, 5e6   # price, market cap, dollars traded today
SQ_MAX_PER_DAY = 2        # own small budget, does not eat the normal alert budget
SQ_PAPER_TEST = 20        # first 20 alerts are a paper test; each gets a result post after 3 sessions
SQ_BACKUP_TOP = 100       # if Yahoo refuses the exact short-interest filter: use its 100 most-shorted list (stocks over $1 only)

HOLDINGS = "NVDA GOOG META AXTI IREN".split()     # pings when these move or have a scoop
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
          "CYPH BMNR "
          # Dec 31: names Sako brought up for setups (STATE + chats). Watched names also get their share-sale filings posted, his no. 1 risk
          "TGB CRML MP USAR UAMY WOLF XRX KODK BB BATL TPET INDO NCLH CCL RCL").split()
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
         "trekor": "TGB", "critical metals": "CRML", "mp materials": "MP", "usa rare earth": "USAR", "united states antimony": "UAMY", "wolfspeed": "WOLF", "xerox": "XRX", "kodak": "KODK", "blackberry": "BB",
         "battalion oil": "BATL", "trio petroleum": "TPET", "indonesia energy": "INDO", "norwegian cruise": "NCLH", "carnival": "CCL", "royal caribbean": "RCL", "iron mountain": "IRM", "hp inc": "HPQ", "pitney bowes": "PBI"}
AMBIG = {"BE", "MU", "ANT", "FLY", "SYM", "NET", "ON", "DELL", "HOOD", "MOD",
         "YOU", "SU", "NI", "MC", "CVE", "UTI", "MP", "WOLF", "BB", "INDO", "DAL", "ALK", "ECL", "MRAM"}   # tickers that are normal words: need $BE / (NYSE: BE) / name

GIANTS = r"nvidia|openai|anthropic|spacex|xai|microsoft|google|alphabet|amazon|aws|meta|oracle|apple|tesla|broadcom|pentagon|department of (defense|energy|war)|nasa|space force|\barmy\b|\bnavy\b|air force|darpa|hyperscaler"
DEAL = r"agreement|collaborat|partner|acqui|takeover|merger|buyout|contract|order|award|partnership|selected|supply deal|purchase|raises? (guidance|outlook)|approval|added to (the )?(s&p|nasdaq)|join(s)? the (s&p|nasdaq)"
RISK = (r"offering|at-the-market|dilut|going concern|guidance cut|lowers? (guidance|outlook)|delay|recall|investigation|investigates|subpoena|terminat|bankrupt|ban\b"
        r"|collapse|explosion|fire at|outage|accident|halts? (work|construction)|paus(e|es|ed) (construction|work|development)")
RUMOR = r"sources say|sources said|people familiar|according to (people|sources)|reportedly|\btalks\b|\bnears\b|nearing|is said to|exclusive[-:]|rumou?r|\bleak(s|ed)?\b|exploring a sale|weighs"
SOFT = r"memorandum of understanding|\bmou\b|letter of intent|\bloi\b|collaborat|explore|pilot|permit"
THEMES = (r"(trade|tariff|china|chinese|beijing).{0,60}\btruce\b|\btruce\b.{0,60}(trade|tariff|china|chinese|beijing)|trade war|(us|u\.s\.|trump|china).{0,30}trade (deal|pact|agreement)|encryption (broken|cracked)|break(s|ing)? (rsa|encryption)|post-quantum|quantum.?safe|export (ban|control)|chip ban|rare earth"
          r"|grid emergency|data center (moratorium|ban)|executive order|cyber ?attack|fda approv|breakthrough designation"
          r"|nuclear (license|approval)|nsa advisory|cisa"
          # Dec 8: health/pandemic, policy, macro catalysts
          r"|new (covid )?variant|variant of concern|outbreak|pandemic|public health emergency|who (alert|declares|warns)"
          r"|rescheduling|stablecoin|crypto (bill|law)|stimulus|ceasefire|peace (deal|talks)|faa certif|robotaxi|solid.state|takeover talks")
JUNK = (r"investors?: class|investors? alleges?|class action|investigated for|(is|are) being investigated|stock news:|- digg$|law news$|death cross|\d+-year-old who|stock (still )?looks|looks (cheap|hard to call)|why retail investors|^what is |represents? .* in .*(acquisition|merger|sale)|law firm|key .*trends|highlights .*(trends|advancements)|here.s how much|"
        r"eth holdings|btc holdings|bitcoin holdings|crypto holdings|tokens\b|funding round|series [a-f] |valuation of|cramer|remembers|recalls|looks back|motley|zacks|should you|here's what i think|is it a buy|stocks? to buy|smart money|reasons to|could make you|millionaire"
        r"|pelosi|would be worth|betting big|this \$|wall street pro|top pick|\d+% (gains|upside)|price prediction|class action|deadline alert|investors (with|who)|law firm|investigated for|hagens berman|securities fraud|shareholder alert|\?$")
TIER1 = r"sec\.gov|globenewswire|prnewswire|pr newswire|business ?wire|federalregister|nvidianews|\.gov"
TIER2 = r"\bnbc|cbs news|abc news|politico|axios|\bap news|new york times|washington post|\bcnn\b|nikkei|semafor|fox business|bbc|reuters|bloomberg|wall street journal|wsj|cnbc|financial times|\bft\b|the information|associated press|barron"
MONEY = re.compile(r"\$\s?(\d+(?:\.\d+)?)\s?(billion|million|bn|mn|b|m)\b", re.I)
STOCKWORD = re.compile(r"\b([A-Z]{3,5}) (?:[Ss]tock|[Ss]hares)\b")     # "NUAI Stock Rallies..."
LISTED = re.compile(r"\((?:nasdaq|nyse|nyse american|otcqb|otcqx|tsx|tsxv|cboe)\s*:\s*([a-z.]{1,6})\)", re.I)
STOP = set("the a an and or of to in on for with as at by from is are be its it this that after over into new says said "
           "report reports reportedly nears near deal deals stock stocks shares inc corp".split())

GNEWS = ['(Trump OR "White House" OR Bessent) (sign OR veto OR ban OR tariff OR truce OR approves) (chip OR China OR crypto OR drug OR oil OR nuclear)',
         '"sources say" (acquisition OR merger OR deal OR stake)', '"people familiar" (Nvidia OR OpenAI OR Anthropic OR Microsoft OR Amazon OR Google OR Meta)',
         '"in talks" (AI OR chips OR "data center" OR nuclear OR satellite)', 'exclusive Reuters technology', 'Bloomberg "is said to"',
         'post-quantum OR "quantum-safe" OR "encryption broken"', 'NSA OR CISA advisory', 'Pentagon contract award AI OR space OR drone',
         'DOE OR NRC nuclear award OR approval', '"added to S&P 500" OR "join the S&P 500" OR "Nasdaq-100"', 'export ban chips China',
         # Dec 22 (Anthropic crypto notes -> Zcash +30%, CYPH +16%): what the AI labs publish, and coin news
         'Anthropic (publishes OR research OR launches OR releases OR finds)', 'OpenAI (publishes OR research OR launches OR releases OR finds)',
         'Zcash OR "privacy coin" OR "bitcoin jumps" OR "bitcoin plunges"',
         'site:businesswire.com (NYSE OR Nasdaq) (agreement OR contract OR acquire OR order)',
         'site:globenewswire.com (NYSE OR Nasdaq) (agreement OR contract OR acquire OR approval)', 'site:coindesk.com',
         'cyberattacks companies (WSJ OR Reuters OR Bloomberg OR CNBC)',
         # Dec 29 (Cuba -> Sherritt +92%): world events while they are still talk, when they happen, and small stocks nobody lists
         '("military action" OR "regime change" OR sanctions OR blockade OR nationalize) ("sources say" OR weighs OR threatens OR talks)',
         '(US OR Trump) (strikes OR invades OR "lifts sanctions" OR ousted OR coup) (Reuters OR AP OR CNBC OR Bloomberg)',
         'shares (double OR doubled OR soar OR skyrocket) after', '(TSX OR OTC OR TSXV) shares (surge OR soar OR jump) (miner OR oil OR company)',
         # Dec 31 (copper tariff, 6h40m late): White House trade decisions, also through Google in case its own feed is slow
         '(Trump OR "White House") (tariff OR proclamation OR "Section 232") (copper OR steel OR aluminum OR minerals OR lumber OR semiconductors)',
         'site:whitehouse.gov (proclamation OR tariff OR imports OR "fact sheet")',
         # Dec 31 audit: 44 of 82 kinds of market-moving headlines never reached the radar. One search per kind, big outlets only
         *[q + " (Reuters OR Bloomberg OR CNBC OR WSJ)" for q in (
             'FDA (approves OR rejects OR "complete response letter" OR warns)', '("to acquire" OR "to be acquired" OR buyout OR takeover) (billion OR million)',
             '("equity stake" OR "takes stake" OR "boosts stake") (Pentagon OR Commerce OR Trump OR Nvidia OR Elliott OR Berkshire OR Icahn)', '("short seller" OR "short report")',
             '("Supreme Court" OR "appeals court" OR judge OR jury) (rules OR strikes OR blocks OR orders) (tariffs OR patent OR company)', '(cuts OR raises OR withdraws) (forecast OR guidance OR outlook)',
             'CEO ("steps down" OR resigns OR ousted OR fired OR dies)', '(probe OR antitrust OR sues OR "to settle") (company OR shares)', '"files for bankruptcy" OR "Chapter 11" OR "spin off"',
             'Trump ("Truth Social" OR "executive order" OR "says he will" OR "calls for") (drug OR housing OR banks OR defense OR autos OR "credit card" OR marijuana)',
             '(mine OR refinery OR smelter OR LNG OR pipeline OR plant) (strike OR halts OR explosion OR fire OR shuts)', '(China OR Iran OR Russia OR Indonesia OR Congo) (bans OR halts OR curbs OR closes) (exports OR Hormuz)',
             '("Phase 3" OR "late-stage trial") (meets OR fails OR misses OR succeeds)', '(Medicare OR Medicaid) (rates OR payment OR coverage OR cuts)',
             '(Fed OR inflation OR payrolls) (cuts OR raises OR holds OR unexpectedly OR surprise)')]]   # Dec 22: the WSJ "printing records on paper" miss
# =============================================================================================

WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "")
EARN_HOOK = os.environ.get("EARNINGS_WEBHOOK", "")      # Sako, Dec 23: own #earnings channel. Empty = earnings cards are off
THEME_HOOK = os.environ.get("THEMES_WEBHOOK", "")        # Sako, Dec 23: own #themes channel (live board + theme news). Empty = theme news stays in the main channel
EARN_BIG, EARN_MID, EARN_MOVE, EARN_PER_DAY = 1e10, 2e9, 5.0, 40   # $10B+ always, $2B+ only if it moves 5%, watched names always
SEC_UA = os.environ.get("SEC_UA") or "news-radar"
if "@" not in SEC_UA:      # sec.gov refuses readers without a contact address (Dec 22: the server had none, so every filing was missed)
    SEC_UA += " sakoel@users.noreply.github.com"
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
          "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=424B5&count=40&output=atom",   # share sales
          # Dec 22: government sources, read directly
          "https://www.war.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=400&Site=945&max=10",         # Pentagon contracts, daily ~17:00 ET
          "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml",
          "https://www.whitehouse.gov/news/feed/",
          "https://www.federalreserve.gov/feeds/press_monetary.xml",                      # Fed decisions, from the Fed
          "http://www.nasdaqtrader.com/rss.aspx?feed=tradehalts",                         # stocks stopped because news is coming (code T1)
          "https://www.federalregister.gov/api/v1/documents.rss?conditions%5Bagencies%5D%5B%5D=industry-and-security-bureau",   # chip export rules
          # Dec 22: the Business Wire feed above never delivered a headline, so its topic feeds are read too (contracts, military, pharma, FDA)
          "https://feed.businesswire.com/rss/home/?rss=G1QFDERJXkJeGFNSXQ==", "https://feed.businesswire.com/rss/home/?rss=G1QFDERJXkJaF1tWXQ==",
          "https://feed.businesswire.com/rss/home/?rss=G1QFDERJXkJeGFNZWg==",
          # Dec 19 (WOLF lesson): all PR Newswire releases + Newswire.com, not just tech
          "https://www.prnewswire.com/rss/news-releases-list.rss",
          "https://www.newswire.com/newsroom/rss/all",
          "https://www.coindesk.com/arc/outboundfeeds/rss/", "https://www.theblock.co/rss.xml",
          "https://cointelegraph.com/rss", "https://decrypt.co/feed",
          "https://www.cnbc.com/id/100003114/device/rss/rss.html"]
         + [f"https://news.google.com/rss/headlines/section/topic/{x}?hl=en-US&gl=US&ceid=US:en" for x in ("BUSINESS", "TECHNOLOGY", "SCIENCE", "HEALTH", "WORLD")]
         + [f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US" for t in WATCH]
         + [f"https://www.reddit.com/r/{r}/new/.rss" for r in ["stocks", "wallstreetbets", "investing"]]
         + ["https://news.google.com/rss/search?q=" + requests.utils.quote(q + " when:1d") + "&hl=en-US&gl=US&ceid=US:en" for q in GNEWS])


# Dec 31: the searches that carry government decisions are read every minute, not every five
FAST_NEWS = {u for u in FEEDS if "news.google" in u and re.search(r"Section%20232|site%3Awhitehouse|exports%20OR%20Hormuz|equity%20stake", u)}


# ------------------------- SEC company list: any listed company name/CIK -> ticker -------------------------
# Dec 19 (WOLF lesson): the radar only knew ~150 names, so "Wolfspeed" was tagged as MU only. Now every SEC-listed
# company name is recognized. Cached in sec_tickers.json, refreshed weekly from sec.gov.
SEC_FILE, NAME2T, CIK2T, SHORT2T = "sec_tickers.json", {}, {}, {}
SUFFIX = set("inc incorporated corp corporation co company ltd limited plc holdings holding group sa nv ag se lp llc the class a b "
             "de new trust bancorp".split())
COMMON = set("advance private immersion virginia jacobs series sports funding round placement tomorrow "
             "target global american general national international united digital first smart power energy solar capital "
             "financial health medical systems technologies technology resources partners industries services solutions "
             "network networks enterprise enterprises advanced applied premier pacific atlantic western eastern northern southern "
             "central america alpha beta delta gamma omega summit legacy liberty freedom pioneer frontier vision future nexus "
             "matter matters block square match booking public select simply better genius rocket opendoor upstart realty "
             "people here home team city hope post nice perfect happen star bill sound paid washington ball track opportunity coffee click customers strategy honest "
             "hello citizens joint pool tiny orange crown pattern origin grab wise highway founder waters dave awareness winners root decent angle frequency "
             "graham stem intelligent opera weed peoples employers lion noble outdoor gravity emerging icon mechanics eagle embassy banner interface rogers "
             "enhanced fold quantum sierra cheer authentic fossil brady noah crane nova reliability glow vince landmark porch merchants princeton bark dana maiden "
             "reliance lindsay eclipse pony megan forge greene catalyst compass flex strive deluxe perimeter rafael snail repay kirby hawkins bandwidth fuse "
             "brunswick crypto "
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
    first, order = {}, {}
    for cik, t, title in entries:            # SEC file is roughly largest companies first: keep the first ticker per name
        if "-" in t or not t.isalpha():
            continue
        CIK2T.setdefault(int(cik), t)
        n = _norm(title)
        if len(n) >= 4:
            NAME2T.setdefault(n, t)
            f = n.split()[0]
            first.setdefault(f, set()).add(int(cik)); order.setdefault(f, len(order))
    for k in list(NAME2T):                    # Dec 21: one-word company names that are ordinary words never match
        if k in COMMON or k in ("nasdaq", "nyse", "news", "wire"):
            del NAME2T[k]
    # Dec 31: "Gilead", "Honeywell", "MGM": the first word alone, if only one of the larger companies starts with it and it is not an ordinary word
    SHORT2T.clear()
    SHORT2T.update({f: CIK2T[next(iter(c))] for f, c in first.items() if len(c) == 1 and order[f] < 5500 and len(f) >= 5 and f.isalpha()
                    and f not in COMMON and f not in SUFFIX and f not in NOT_SHORT and not everyday(f)})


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


def foreign(title):
    """Translated press releases (Dutch, German, French, Spanish, Italian, Nordic) repeat an English one."""
    low = title.lower()
    strong = len(re.findall(r"\b(kondigt|kündigt|aan|met|een|het|voor|und|mit|der|die|das|für|auf|avec|pour|annonce|dans|sur|les|des|anuncia|para|con|los|las|della|presenta|per|och|för|med|og)\b", title.lower()))
    return strong >= 2 or strong + len(re.findall(r"\b(de|van|en|el|di|du|la|le|que|del|zu|den|wereldwijde)\b", low)) >= 3


# ------------------------------------ classify one headline ------------------------------------
def classify(title, summary="", src=""):
    """Returns a dict describing the headline, or None for junk/irrelevant."""
    if re.search(JUNK, title.lower().strip()) or foreign(title):
        return None
    if not re.search(r"globenewswire|prnewswire|businesswire|nvidianews|\.gov", src):
        summary = ""                                    # Dec 23: Google summaries list other stories (an airstrike was tagged GOOG)
    raw, text = f"{title} {summary}", f"{title} {summary}".lower()
    tick = [t for t in WATCH if (t not in AMBIG and re.search(rf"\b{t.lower()}\b", text)) or re.search(rf"\${t}\b|\(\w*:?\s?{t}\)", raw)]
    tick += [t for n, t in NAMES.items() if re.search(rf"\b{re.escape(n)}\b", text) and t not in tick]
    new = [m.upper() for m in LISTED.findall(raw) if m.upper() not in tick]
    new += [t for t in sec_ticks(title) if t not in tick and t not in new]   # Dec 21: title only (summaries caused false tags)
    policy = policy_move(title)
    lead = [m for m in STOCKWORD.findall(title) if m in set(CIK2T.values())]
    tick = lead + [t for t in tick if t not in lead]      # the stock the headline is about comes first
    money, giant, theme = MONEY.search(raw), re.search(GIANTS, text), re.search(THEMES, text) or (re.search(DECISIVE, title.lower()) if policy else None)
    tick = [t for t in tick if not summary or t in sec_ticks(title) or re.search(rf"\b{re.escape(t)}\b", title, re.I) or any(v == t and re.search(rf"\b{re.escape(k)}\b", title.lower()) for k, v in NAMES.items())
            or re.search(rf"\(\w*:?\s?{re.escape(t)}\)", raw)]
    deal, risk, rumor, soft = (re.search(x, title.lower()) for x in (DEAL, RISK, RUMOR, SOFT))
    srcl = f"{src} {title.rsplit(' - ', 1)[-1] if ' - ' in title else ''}".lower()
    tier = 1 if re.search(TIER1, srcl) else 2 if re.search(TIER2, srcl) else 4 if "reddit" in srcl else 3
    big = money_value(money) >= 5e7
    if new and (deal or rumor) and not risk and (giant or theme or tier == 1 or big or tick):
        tick += [t for t in new[:3]]          # Dec 19: unknown company tied to a big partner/theme, a wire release, $50M+, or a watched name
    if policy and not deal_company(title, tick):
        return dict(title=title, tick=[], kind="THEME", stage=3, tier=tier, money="", big=False, soft=False, src=source_label(srcl), giant="", theme=headline_ticks(title)[1], policy=True)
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
                soft=bool(soft), src=source_label(srcl), giant=giant.group(0) if giant else "", theme=theme.group(0) if theme else "")


def deal_company(title, tick):
    """True when the headline is about one company's own business (Nvidia signs an order), not a government decision."""
    low = outlet_off(title).lower()
    first = min([low.find(k) for k, v in NAMES.items() if v in tick and k in low] or [999])
    m = re.search(POLICY, low)
    return bool(tick) and first < (m.start() if m else 999)


def source_label(where):
    """Where a story comes from, in words. where = feed address + outlet name + link."""
    w = where.lower()
    if "sec.gov" in w:
        return "🏛️ SEC filing"
    if re.search(r"(war|fda|whitehouse|federalreserve|ftc|federalregister|commerce|bis|energy|nasa|nrc|cisa|nsa|defense)\.gov", w):
        return "🏛️ Government"
    if re.search(r"globenewswire|prnewswire|pr newswire|business ?wire|newswire\.com|nvidianews", w):
        return "📄 Press release"
    return "🧪 Lab's own GitHub" if "github" in w else "📰 News"


def original(c):
    return c.get("src", "").startswith(("🏛️", "📄"))


FLUFF = (r"charit|youth|communit|donat|nonprofit|scholarship|sponsor|recogni[sz]ed|named (a |an |one |to |among )|leader in|award.winning|wins? .{0,40}awards?\b"
         r"|partner of the year|best places|webinar|celebrat|honou?r|commitment to|anniversary|survey|\breport(s)? (argues|finds|shows)|market (size|to reach)"
         r"|kündigt|geben|annonce|anuncia|annuncia")


def is_scoop(c, n_sources):
    """Credible early story worth posting before the stock moves."""
    low = c["title"].lower()
    if re.search(r"why .*(stock|shares)|trading (up|down) today|\bstock (just )?(added|gained|lost|erased)\b", low):
        return False                                    # a rewrite of a price move, not a deal
    if c.get("src") == "📄 Press release" and c["kind"] in ("DEAL", "THEME") and (re.search(FLUFF, low) or not (re.search(DEAL, low) or c["tick"])):
        return False
    credible = c["tier"] <= 2 or n_sources >= 3
    if c["kind"] == "RUMOR":
        return credible and bool(c["tick"] or c["giant"] or c["theme"])
    if c.get("policy"):
        return credible or n_sources >= 2
    if c["kind"] == "THEME":
        # Dec 22: with no stock named, it must come from a real outlet (not a press release) and touch a topic we can trade
        return credible and bool(c["tick"] or ((c["tier"] == 2 or c.get("src") == "🏛️ Government" or n_sources >= 3) and headline_ticks(c["title"])[2]))
    if c["kind"] == "DEAL":
        return bool(c["tick"]) and ((c["tier"] <= 2 and bool(re.search(BIG_EVENT, low))) or (c["tier"] == 1 and money_value(MONEY.search(c["money"])) >= 1e7 and not c["soft"]) or c.get("big", False))  # $100M+ announced deal counts even if worded "collaboration"
    if c["kind"] == "RISK":
        return c["tier"] <= 2 and any(t in HOLDINGS for t in c["tick"])
    return False


# ------------------------- plain-English alert text (Sako, Dec 21: "explain like I'm 5") -------------------------
GREEN, RED, ORANGE, PURPLE, BLUE, GREY = 0x2ECC71, 0xE74C3C, 0xE67E22, 0x9B59B6, 0x3498DB, 0x95A5A6
STARS = {3: "⭐⭐⭐ Strong", 2: "⭐⭐ Medium", 1: "⭐ Weak / early"}
PLAIN = {"DEAL": "A company announced a deal{m}.", "RUMOR": "Reporters say something may happen{m}, but the company has NOT confirmed it.",
         "THEME": "Big-picture news about **{th}**. It can move a whole group of stocks, not just one.",
         "RISK": "Bad news for the company (like selling new shares, a delay, a probe or a lower forecast)."}


def eli5_scoop(c, n, link):
    k, m = c["kind"], c["money"]
    if k == "DEAL":
        stars = 3 if (c["stage"] == 3 and money_value(MONEY.search(m)) >= 1e8 and (c["tier"] == 1 or c.get("big"))) else 2 if (m or c["tier"] == 1) else 1
        if c["tier"] != 1:
            stars = min(stars, 2)
        why = ("a news site reports it, not the company's own release" if c["tier"] != 1 else "official and big money ($100M+)" if stars == 3 else "official, but smaller or no dollar amount" if stars == 2 else "small or vague")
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
    plain = PLAIN[k].format(m=f" worth **{m}**" if m else "", th=c["theme"] or c["giant"] or "a trend")
    if c.get("pct"):
        why += f"; the money is about {c['pct']:.0f}% of what the company is worth"
    if c.get("policy"):
        plain, why = f"A government decision that touches **{c['theme']}** stocks. These can move within minutes, in either direction.", f"{n} source{'s' if n > 1 else ''}"
    return dict(g=dict(tier=c["tier"], kind="topic" if c.get("policy") else "talk", title=outlet_off(c["title"]), pub=c.get("first") or c.get("pub") or time.time(), official=bool(c.get("policy")) and c["tier"] <= 2) if k in ("THEME", "RUMOR") and not c["tick"] else None,
                fresh="🆕 **NEW**", policy=bool(c.get("policy")), ticks=c["tick"] or headline_ticks(c["title"])[2][:9], group=not c["tick"], title=c["title"], link=link, summ=c.get("sum", ""), src=c.get("src", "📰 News"),
                when=c.get("when", ""), tag=k, plain=plain, read=[STARS[stars] if k != "RISK" else "⚠️ Warning", why[:1].upper() + why[1:]],
                color={"DEAL": GREEN, "RISK": RED, "RUMOR": ORANGE, "THEME": PURPLE}[k])


def words(t):
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9$]{3,}", re.sub(r" - [^-]+$", "", t.lower())) if w not in STOP}


def same_story(a, b, ka, kb):
    shared = len(a & b)
    return shared / max(1, min(len(a), len(b))) >= 0.5 or (ka == kb and shared >= 2)


# ------------------------- NEW or STILL MOVING (Sako, Dec 25: "i wanna know what happened now, or happened hours ago but stocks still moving") -------------------------
NEW_SECS = 3600                         # a story is new for one hour after it FIRST came out anywhere, not after the latest rewrite
STILL_STOCK, STILL_OWN, STILL_COIN = 1.5, 1.0, 2.0     # older news counts only if the price moved this % the same way in the last hour


def decision_key(title):
    """Same government decision, any wording: ("AI chips", "will sign"). Actually signing it later is a different, new event."""
    low = outlet_off(title).lower()
    topic = headline_ticks(title)[1].split(" + ")[0]
    if not topic or not policy_move(title):          # talk about a decision must not make the real one look old
        return ""
    for name, rx in (("signed", r"\bsigned\b|\bsigns\b|into law"), ("will sign", r"(will|to|he.ll|soon|going to|plans to|says).{0,25}\bsign\b|(not|won.t|no) .{0,12}veto|backs? down"), ("veto", r"\bveto"),
                     ("extend", r"extend|extension"), ("ban", r"\bbans?\b|banned|block|halt|suspend"), ("approve", r"approv"), ("tariff", r"tariff|impose")):
        if re.search(rx, low):
            return f"{topic}|{name}"
    return ""


def first_out(st, title, pub, now):
    """When this story first came out (earliest time seen on any site in the last 2 days). Remembers it."""
    w, dk = words(outlet_off(title)), decision_key(title)
    st["story"] = [x for x in st.get("story", []) if now - x["t"] < 48 * 3600][-1500:]
    for x in st["story"]:
        o = set(x["w"]); both = len(w & o)
        if (dk and dk == x["d"]) or ((not dk or dk == x["d"]) and both >= 3 and both >= 0.6 * min(len(w), len(o))):      # Dec 31: "weighs copper tariff" made "imposes copper tariff" look old
            x["t"] = min(x["t"], pub)
            return x["t"]
    st["story"].append(dict(w=sorted(w), d=dk, t=pub))
    return pub


def last_hour(bars, now):
    """% move over the last 60 minutes, or None when the price is not updating."""
    if not bars or now - bars[-1][0] > 1800:
        return None
    old = next((c for t, c in reversed(bars) if t <= now - 3600), None)
    return 100 * (bars[-1][1] / old - 1) if old else None


def still_moving(t, total, bars, now):
    r = last_hour(bars, now)
    return r is not None and (r > 0) == (total > 0) and abs(r) >= (STILL_COIN if t in COINSET else STILL_OWN if t in HOLDINGS else STILL_STOCK)


# ------------------------------------------ prices ------------------------------------------
def pick_alerts(alerts, st, market, premarket):
    """Which alerts get posted. Kinds: vip (no limit), move (price), news (headline)."""
    chosen = []
    for a in sorted(alerts, key=lambda a: -a[0]):
        kind = a[5]
        if kind == "vip":
            chosen.append(a); continue
        if kind == "orig":                              # press releases, SEC, government: own slots, any hour
            if a[0] < PRIORITY_SCORE and st.get("orig", 0) >= (MAX_ORIG_PREMARKET if premarket else MAX_ORIG_PER_DAY):
                continue
            if sum(x[5] == "orig" for x in chosen) < 6 and st.get("orig", 0) < 2 * MAX_ORIG_PER_DAY:
                chosen.append(a); st["orig"] = st.get("orig", 0) + 1
            continue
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
        if (t in WATCH and t not in MINE or t in skip or x.get("quoteType") != "EQUITY" or "." in t or "-" in t or not av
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
        track_play(st, t, q["px"], today, "short squeeze alert")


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
# B) a lab puts a new public project on GitHub in one of those areas (often hours before the news sites).
AI_MAX_PER_DAY = 5
LABS = r"\b(anthropic|claude|openai|chatgpt|deepmind)\b"
AI_ACT = (r"\b(publish\w*|research\w*|releas\w*|launch\w*|unveil\w*|introduc\w*|debut\w*|finds?|found|proves?|breaks?|cracks?|solves?|"
          r"discover\w*|prais\w*|warns?|flags?|notes?|study|paper|new tool|after)\b")
# Dec 22 (Sako): Zcash and the PQC names are ONE trade. News on either side checks both.
SECTORS = [("Zcash / quantum-safe crypto", r"zcash|\bzec\b|privacy coin", "ZEC CYPH LAES ARQQ BTQ QUBT"),
           ("quantum-safe (PQC)", r"cryptograph\w*|encryption|post-quantum|quantum", "LAES ARQQ BTQ QUBT IONQ RGTI QBTS ZEC CYPH"),
           ("crypto", r"bitcoin|\bbtc\b|ethereum|\bcrypto(currenc\w+)?\b|blockchain|stablecoin", "BTC ETH MSTR COIN BMNR CYPH"),
           ("cybersecurity", r"cyber\w*|security (tool|flaw|hole|product|scanner)\w*|vulnerabilit\w+|zero-day\w*|malware", "CRWD PANW ZS QLYS TENB RPD"),
           ("design / 3D", r"\bdesign (tool|app|software)|\b3d\b|\bcad\b|figma|photoshop", "ADBE FIG ADSK"),
           ("legal", r"\blegal\b|law firms?|lawyers?", "TRI"),
           ("tax / accounting", r"\btax(es)?\b|accounting|bookkeep\w+", "INTU HRB"),
           ("financial data", r"financial (data|analysts?)|wall street analysts?|bankers", "SPGI FDS MSCI"),
           ("drug discovery", r"drug discovery|protein|biolog\w+|drugmakers?", "RXRX SDGR"),
           ("education", r"tutor\w*|homework|language learning|education", "DUOL CHGG"),
           ("travel", r"travel (agent|booking)|book (flights|hotels)", "BKNG EXPE"),
           ("business software", r"\bsaas\b|enterprise software|software stocks|customer service|call cent\w+", "CRM NOW ADBE")]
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
    hit = ai_lab(outlet_off(title))
    if hit:
        src = title.rsplit(" - ", 1)[1].lower() if " - " in title else re.sub(r"https?://(www\.)?([^/]+).*", r"\2", srcl)
        h = st["ai_hits"].setdefault(hit[0], dict(t=now, title=title, link=link, src=[], ticks=hit[1], done=False))
        if src not in h["src"]:
            h["src"].append(src)


def ai_alerts(st, now, today):
    st["ai_hits"] = {k: v for k, v in st["ai_hits"].items() if now - v["t"] < 12 * 3600}      # one alert per sector per 12h
    out = []
    hits = sorted(st["ai_hits"].items(), key=lambda x: (x[1]["ticks"][0] not in COINSET, -len(x[1]["src"])))
    for sec, h in hits:
        strong = len(h["src"]) >= 2 or re.search(TIER2, " ".join(h["src"]))
        if h["done"] or not strong or st["ai_n"] >= AI_MAX_PER_DAY:
            continue
        h["done"] = True
        if now - first_out(st, h["title"], h["t"], now) > NEW_SECS:
            continue
        if any(t in st.get("hl_done", {}) for t in h["ticks"][:2]) or any(o is not h and o["done"] and len(words(o["title"]) & words(h["title"])) >= 3 for _, o in hits):
            continue                                  # same story was already posted
        st["ai_n"] += 1
        out.append(f"🤖 **AI LAB NEWS · {sec}** · {len(h['src'])} source{'s' if len(h['src']) > 1 else ''}\n**What happened:** {h['title'][:200]}\n"
                   f"**In plain words:** a big AI company did something in this area. Stocks and coins tied to it can jump or drop within minutes.\n"
                   f"**Tied to it:** {' '.join('$' + t for t in h['ticks'])}\n↳ {h['link']}")
    return out


def names_in_docs(docs):
    """docs: [(path, text)]. Returns [(ticker, name, number of documents, example line)], most prominent first. A name in a heading or
    in a document's first lines counts far more than one buried in the text."""
    look = {t: (n.title(), re.compile(rx)) for t, n, rx in (("BTC", "bitcoin", r"bitcoin|\bbtc\b"), ("ETH", "ethereum", r"ethereum"), ("ZEC", "zcash", r"zcash|\bzec\b"),
                                                       ("SOL", "solana", r"\bsolana\b"), ("XMR", "monero", r"\bmonero\b"))}
    for n, t in NAMES.items():
        if t != "ANT" and not re.fullmatch(GIANTS, n) and n not in ("intel", "credo", "fermi", "circle internet"):
            look.setdefault(t, (n.title(), re.compile(rf"\b{re.escape(n)}\b")))
    hits = {}
    for path, text in docs:
        low = text.lower()
        for t, (name, rx) in look.items():
            m = rx.search(low)
            if m:
                h = hits.setdefault(t, [0, 0, "", 0])
                top = bool(rx.search(path.lower()) or rx.search(low[:600]) or re.search(rf"^#.*({rx.pattern})", low, re.M))
                w = (10 if top else 1) + min(len(rx.findall(low)), 20) / 4
                h[0] += w; h[1] += 1
                if w > h[3]:
                    a = max(low.rfind(". ", 0, m.start()) + 1, low.rfind("\n", 0, m.start()) + 1, m.start() - 80)
                    h[2], h[3] = " ".join(re.sub(r"[#*_`\[\]>|]", " ", text[a:a + 220]).split()[:14]), w
    return [(t, look[t][0], h[1], h[2]) for t, h in sorted(hits.items(), key=lambda x: -x[1][0]) if h[0] >= 5]


def read_repo(org, repo, max_docs=300, max_secs=40):
    """Opens a new project and reads its main pages (Dec 22: the Zcash praise was inside note 12 of 222). Few API calls: page text comes from raw."""
    from concurrent.futures import ThreadPoolExecutor
    t0, hdr = time.time(), {"User-Agent": "news-radar"}
    api, raw = f"https://api.github.com/repos/{org}/{repo}/git/trees/", f"https://raw.githubusercontent.com/{org}/{repo}/HEAD/"
    get = lambda sha: requests.get(api + sha, headers=hdr, timeout=15).json().get("tree", [])
    root = get("HEAD")
    paths = [x["path"] for x in root if x["type"] == "blob" and re.search(r"\.(md|rst|txt)$", x["path"], re.I)]
    for d in [x for x in root if x["type"] == "tree" and not x["path"].startswith(".")][:6]:
        for x in get(d["sha"]):
            if x["type"] == "blob" and x["path"].lower().endswith(".md"):
                paths.append(f"{d['path']}/{x['path']}")
            elif x["type"] == "tree":
                paths.append(f"{d['path']}/{x['path']}/README.md")

    def page(p):
        if time.time() - t0 > max_secs:
            return p, ""
        try:
            r = requests.get(raw + requests.utils.quote(p), headers=hdr, timeout=10)
            return p, r.text[:60000] if r.status_code == 200 else ""
        except Exception:
            return p, ""
    with ThreadPoolExecutor(6) as ex:
        return names_in_docs([x for x in ex.map(page, paths[:max_docs]) if x[1]])


def github_alerts(st, now):
    out = []
    for org in GH_ORGS:
        r = requests.get(f"https://api.github.com/orgs/{org}/repos?sort=pushed&per_page=100", headers={"User-Agent": "news-radar"}, timeout=15)
        if r.status_code != 200:
            print("github", org, r.status_code); continue
        repos, known = r.json(), st["gh"].get(org)
        for x in repos if known is not None else []:                       # first look only builds memory
            age = now - calendar.timegm(time.strptime(x["created_at"], "%Y-%m-%dT%H:%M:%SZ"))
            if x["id"] in known or x.get("fork") or age >= 60 * 86400:
                continue
            about = f"{x['name'].replace('-', ' ').replace('_', ' ')} {x.get('description') or ''}"
            try:
                found = read_repo(org, x["name"])
            except Exception as e:
                print("repo read error", str(e)[:120]); found = []
            sec = next((x for x in (sector_of(f"{f[1]} {f[3]}") for f in sorted(found[:3], key=lambda f: f[0] == "BTC")) if x), None) or sector_of(about)
            if sec or found:
                ties = [f[0] for f in found[:5]] + [t for t in (sec[1] if sec else []) if t not in [f[0] for f in found[:5]]]
                named = "".join(f"\n• **{f[1]}** (${f[0]}): in {f[2]} document{'s' if f[2] > 1 else ''}. _{f[3]}_" for f in found[:5])
                out.append(f"🧪 **{org.upper()} PUBLISHED SOMETHING NEW{' · ' + sec[0] if sec else ''}**\n🧪 Lab's own GitHub · seen just now\n**What:** {x['name']}: {(x.get('description') or 'no description')[:200]}\n"
                           f"**In plain words:** an AI lab just made a project public. News sites may not have it yet."
                           + (f"\n**I opened it. Names that come up:**{named}" if named else "\nI opened it and found no coin or company I know.")
                           + f"\n**Tied to it:** {' '.join('$' + t for t in ties[:9])}\n↳ {x['html_url']}")
                hl_note(st, f"{org.title()} publishes {x['name'].replace('-', ' ')}: {(x.get('description') or '')[:120]}", x["html_url"], now, "github", now)
        st["gh"][org] = sorted(set(known or []) | {x["id"] for x in repos})
    return out


def lab_watch(st, now, today):
    """Own small budgets; every part can fail alone without stopping the news alerts."""
    posts = ai_alerts(st, now, today)
    if now - st.get("gh_t", 0) >= 600:
        st["gh_t"] = now
        try:
            posts += github_alerts(st, now)
        except Exception as e:
            print("github error", str(e)[:120])
    for x in posts:
        send(x + "\n_Unverified auto-alert. Research only._", THEME_HOOK)
    return len(posts)


# ------------------------- HEADLINE -> WHO IS MOVING (Sako, Dec 22: "headline first, then the names moving because of it") -------------------------
# Every fresh headline is remembered with the names it mentions plus the names tied to its topic. Prices are then read every few
# minutes, and one post goes out per headline listing ONLY the names that moved after it. No headline = no post.
HL_MOVE = 3.0             # a name counts once it beats/lags SPY by this many % since the headline...
HL_LEAD = 3600            # prices often move before the news sites write it up (Zcash: 45 minutes), so the hour before counts too
HL_COIN = 4.0             # ...or a coin moves this much
HL_SIDE = 2.0             # tied names are listed from this much
HL_MIN_CAP = 1e8          # names off the watch list need at least this market cap (CYPH was $161M)
HUNT_MOVE, HUNT_MIN_USD, HUNT_PER_DAY = 7.0, 5e6, 8   # any US stock moving this much on real money: go find ITS headline...
HUNT_MIN_CAP, HUNT_MIN_PX = 5e7, 0.2   # Dec 29: Xerox ran +31% at $0.72 and was skipped by the old $1 and $100M floors. A headline is still required
HUNT_POST = 10.0          # ...a stock nobody watches only posts from this much, and only if a fresh headline names it
BUZZ_SOURCES = 5          # a word that is new to the radar and shows up on this many sites within 3 hours = possible new theme
HL_PER_DAY = 15           # posts per day (headlines about your holdings do not count)
COINSET = ("BTC", "ETH", "SOL", "XRP", "ZEC", "XMR")
COIN_NAMES = {"BTC": r"bitcoin|\bbtc\b", "ETH": r"ethereum|\beth\b", "SOL": r"\bsolana\b", "XRP": r"\bxrp\b", "ZEC": r"zcash|\bzec\b", "XMR": r"\bmonero\b"}
LINKS = SECTORS + [
    ("AI chips", r"export (control|curb|ban|rule)\w*|chip (bill|curbs?|exports?|ban)|\bai chips?\b|chipmakers?|chip stocks|semiconductors?", "NVDA AMD AVGO MU INTC TSM ASML AMAT LRCX AXTI COHR LITE"),
    ("AI data centers", r"data cent(er|re)s?|neoclouds?|nscale", "IREN NBIS CRWV CIFR WULF APLD VRT"),
    ("memory chips", r"\b(dram|hbm)\b|memory (chip|price)s?", "MU SNDK WDC DRAM"),
    ("space", r"satellites?|rocket|direct-to-device|space (launch|stocks?|force)", "ASTS RKLB FLY LUNR PL GSAT"),
    ("nuclear", r"nuclear (power|reactor|fuel|license|energy|plant)s?|uranium|small modular", "OKLO SMR LEU NNE CCJ CEG"),
    ("oil", r"\boil (price|supply|market)s?|\bopec\b|hormuz|crude", "XOM CVX OXY CNQ SU DAL UAL"),
    ("weight-loss drugs", r"glp-1|obesity|weight.loss", "LLY NVO VKTX AMGN"),
    ("cannabis", r"cannabis|marijuana|rescheduling", "MSOS TLRY CGC"),
    ("rare earths", r"rare[ -]earths?|critical minerals?|antimony", "USAR MP CRML UAMY UUUU ALOY TMC NB AREC"),
    ("US-China trade", r"(trade|tariff|china|chinese|beijing|\bxi\b|busan).{0,60}\btruce\b|\btruce\b.{0,60}(trade|tariff|china|chinese|beijing|\bxi\b)|trade (war|deal|talks?|pact)|busan|(china|beijing|\bxi\b).{0,50}(tariff|trade|agreement|sanction|retaliat\w+|countermeasure)\w*|tariffs?\b.{0,30}(china|chinese)", "MP USAR CRML UUUU NVDA AMD AXTI COHR TSLA BABA PDD"),      # Dec 23: the truce extension hit rare earths in one minute and no topic matched it
    # Dec 31: the refined copper tariff had no topic, so TGB, FCX, IE and HBM were never tied to it. Needs a market word, so a junior miner's drill results don't count
    ("copper", r"\bcopper\b.{0,60}\b(tariffs?|dut(y|ies)|imports?|exports?|prices?|futures|refin\w+|supply|shortage|smelt\w+|stocks|record)\b|\b(tariffs?|dut(y|ies)|imports?|exports?|refined|shortage)\b.{0,60}\bcopper\b", "FCX TGB GUNN IE HBM SCCO TECK ERO"),
    ("steel / aluminum", r"\b(steel|alumini?um)\b.{0,60}\b(tariffs?|dut(y|ies)|imports?|prices?|quotas?)\b|\b(tariffs?|dut(y|ies)|imports?|quotas?)\b.{0,60}\b(steel|alumini?um)\b", "NUE STLD CLF AA CENX"),
    ("flying taxis / robotaxis", r"evtol|air tax\w+|robotax\w+", "JOBY ACHR TSLA PONY")]
DECISIVE = (r"\b(extend(s|ed)?|(will|to|he.ll|she.ll|soon|going to|plans to) (soon )?(sign|veto)|sign(s|ed)|veto(es|ed)?|agree[ds]?|bans|banned|approve[ds]?|suspend(s|ed)?|halts?|halted|reject(s|ed)?|confirm(s|ed)?|launch(es|ed)? strikes?|cancel(s|led)?"
            r"|(not|won.t|no) .{0,12}veto|backs? down|lift(s|ed)?|impose[ds]?|block(s|ed)?|order(s|ed) .{0,30}(ban|halt|review))\b")      # a decision, not talk about one
POLICY = r"\btrump\b|white house|congress|senate|\bhouse\b|commerce (dep|sec)\w*|treasury|bessent|lutnick|beijing|\bchina\b|supreme court|\bfed\b|\bfda\b|\bdea\b|pentagon|\beu\b|\bopec\b"


def outlet_off(title):
    """Headline without the site's name at the end ("... - Crypto Briefing" is not crypto news)."""
    return re.sub(r"\s+[-|–]\s+[^-|–]{2,45}$", "", title)


HOLDINGS_SET = set(HOLDINGS)

# ------------------------- WHITE HOUSE, RIGHT AWAY (Sako, Dec 31: the copper tariff came out 21:48 ET, we posted at 04:28 and only for GUNN) -------------------------
# Its titles rarely say "signs" or "bans", so they never counted as a decision and waited for a price to move, which can't happen at night.
GOV_LATE_BARE = 2 * 3600       # without a stock list it has to be fresh
GOV_SAME, GOV_KEEP, GOV_LATE, GOV_PER_DAY = 3 * 3600, 24 * 3600, 12, 8     # one card per topic per 3 hours, remembered 24h, accepted up to 12 hours late
GOV_TRADE = r"\btariffs?\b|\bimport(s|ed)?\b|\bexport(s|ed)?\b|\bdut(y|ies)\b|section (232|301)|\bquotas?\b"
GOV_SKIP = r"^(remarks|readout|statement|gallery|photos?|video|icymi|what they are saying|press (briefing|gaggle)|nominations?|president.s (daily )?schedule)|\b(day|week|month), 20\d\d|flags? (at|to) half|disaster declaration"


def white_house(title, url):
    return "whitehouse.gov" in url.lower() or bool(re.search(r" - (the )?white ?house(\.gov| \(\.gov\))?$", title.lower().strip()))


def gov_action(title, summary="", url=""):
    """(topic, tickers) for a White House document about something tradable. ("trade", []) = a trade decision we have no stock list for. None = not one."""
    head = outlet_off(title)
    if not white_house(title, url) or re.search(GOV_SKIP, head.lower()):
        return None
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(summary)))[:600]
    paper = bool(re.search(r"^fact sheet", head.lower()))
    trade = bool(re.search(GOV_TRADE, head.lower()))
    # "Copper Refining Industry" in a fact sheet title is enough; the summary only helps when the title itself is a decision
    for where in (head, f"{head} {text}" if paper or trade else ""):
        _, topic, tied = headline_ticks(where) if where else ("", "", [])
        if topic and tied and (paper or trade or re.search(DECISIVE, head.lower())):
            return topic, tied
    more = news_topic(title) if paper or trade or re.search(DECISIVE, head.lower()) else None       # drugs, cars, lumber, drones, ...
    return (more[0], more[1]) if more else ("trade", []) if trade else None


def gov_seen(st, topic, now, secs):
    """The latest decision on this topic that we posted within secs, or None."""
    st["gov"] = [g for g in st.get("gov", []) if now - g["t"] < GOV_KEEP]
    parts = set(topic.split(" + "))
    return next((g for g in reversed(st["gov"]) if now - g["t"] < secs and parts & set(g["topic"].split(" + "))), None)


EASE = r"\b(lifts?|lifted|suspend(s|ed)?|exempt(s|ed|ion)?|scraps?|scrapped|strikes? down|struck down|blocks?|blocked|overturn(s|ed)?|delay(s|ed)?|paus(es?|ed)|truce|cease ?fire|eas(es|ed)|cuts? tariffs?|removes?|refunds?|reopens?|ends?)\b"


def gov_dup(st, topic, title, now):
    """This decision, whatever the wording, already had its card in the last 20 hours. The opposite decision (tariff lifted after it was imposed) is new."""
    parts, side = set(topic.split(" + ")), bool(re.search(EASE, title.lower()))
    return any(now - g["t"] < 20 * 3600 and parts & set(g["topic"].split(" + ")) and bool(re.search(EASE, g["title"].lower())) == side for g in st.get("gov", []))


def gov_alert(st, title, summary, link, url, pub, now):
    """A card for a fresh White House decision, sent whether or not a price has moved. None if it is not one, or this topic just had its card."""
    hit = gov_action(title, summary, url)
    if not hit or not -600 < now - pub < GOV_LATE * 3600:
        return None
    topic, tied = hit
    if not tied and (now - pub > GOV_LATE_BARE or re.search(r"^annex|harmonized tariff schedule", title.lower())):
        return None                                   # Dec 31: a tariff annex, 11 hours late and with no stocks, is noise
    same = topic if tied else "trade: " + " ".join(sorted(words(outlet_off(title))))[:80]
    today = sum(now - g["t"] < 20 * 3600 for g in st.get("gov", []))
    if gov_seen(st, same, now, GOV_SAME) or today >= GOV_PER_DAY:
        return None
    st["gov"].append(dict(t=now, pub=pub, topic=same, title=outlet_off(title)[:220], link=link))
    plain = (f"The White House published a decision that touches **{topic}** stocks. These can move fast, in either direction. The list is the whole group: check who really gains." if tied else
             "The White House published a trade decision. I have no stock list for this topic, so check which companies it touches.")
    if closed_until(now) != now:
        plain += " Premarket and after-hours trading are closed right now, so prices may not show the reaction yet."
    return dict(g=dict(kind="topic", title=outlet_off(title), pub=pub, official=True, gov=True), fresh="🆕 **NEW**" if now - pub <= NEW_SECS else "🕒 **LATE** · I only just received this", policy=True, ticks=tied[:9], group=True, title=outlet_off(title), link=link,
                summ=summary[:3000], src="🏛️ Government", when=ago(pub, now), tag="WHITE HOUSE", plain=plain, read=["Official source", "Not checked against prices yet"], color=PURPLE)


def policy_move(title):
    """A government decision about something tradable, e.g. "Trump says he will sign bill restricting AI chip exports" (Dec 24: 2h23m late)."""
    low = outlet_off(title).lower()
    if re.search(r"\b(weigh|consider|mull|threaten|warn|urge|call|debate|expect|hope|push|seek)(s|es|ed|ing)?\b|\b(may|might|could|sources say|whether|if)\b|\?$|^(what|how|why)\b", low):
        return False                                  # talk, not a decision
    return bool(re.search(POLICY, low) and re.search(DECISIVE, low) and headline_ticks(title)[1])
LISTY = r"^(these|the|this|here|\d+)\b.{0,30}\b(\d+|stocks?|landlords?|reits?|etfs?|ways|reasons)\b|passive income|to buy (now|in 20)|price prediction|here.s (why|what)|\?$"      # advice articles, not news
MOVED = (r"\b(jump|surge|soar|rall(y|ie)|climb|spike|pop|rise|gain|leap|rocket|skyrocket|plunge|tumble|sink|slump|drop|fall|slide|crash|dive|slip|sank|fell|rose|plummet)(s|es|ed|d|ing)?\b"
         r"|\b(up|down) \d+(\.\d+)?%|why .*(stock|shares)|extends? (losses|gains)|hits? (a )?(new |record |all-time )*(high|low)")
REASON = r"\b(after|as|on|amid|following|because|due to|over)\b"


def headline_ticks(title):
    """(names in the headline, topic, names tied to the topic)."""
    title = outlet_off(title)
    low = title.lower()
    named = [t for t in WATCH if (t not in AMBIG and len(t) > 2 and re.search(rf"\b{t}\b", title)) or re.search(rf"\${t}\b|\(\w*:?\s?{t}\)", title)]
    named += [t for n, t in NAMES.items() if re.search(rf"\b{re.escape(n)}\b", low) and t not in named]
    named += [t for _, _, k in LINKS for t in k.split() if len(t) >= 4 and t not in named and re.search(rf"\b{t}\b", title)]
    named += [m.upper() for m in LISTED.findall(title) if m.upper() not in named]
    named += [m for m in STOCKWORD.findall(title) if m in set(CIK2T.values()) and m not in named]
    named += [t for t in sec_ticks(title) if t not in named]
    named = [c for c, rx in COIN_NAMES.items() if re.search(rx, low)] + ([t for t in named if t != "ANT"] if ai_lab(title) else named)   # the lab is the source, not the trade
    found = sorted(((re.search(rx, low).start(), n, k.split()) for n, rx, k in LINKS if re.search(rx, low)), key=lambda x: x[0])
    found = [f for i, f in enumerate(found) if not any(set(f[2]) & set(g[2]) for g in found[:i])][:2]      # what the headline mentions first leads
    if any("rare earth" in f[1] for f in found):
        found.sort(key=lambda f: "rare earth" not in f[1])      # Dec 23: "China weighs rare earth curbs over US chip bill" listed only chip names
    tied = [t for f in found for t in f[2]]
    return named[:4], " + ".join(f[1] for f in found), [t for t in dict.fromkeys(tied) if t not in named]


def closed_until(ts):
    """Extended trading is 4:00-20:00 ET on weekdays. If ts is outside it, the time trading next starts; else ts."""
    et = dt.datetime.fromtimestamp(ts, dt.timezone(dt.timedelta(hours=-5)))
    if et.weekday() < 5 and 4 <= et.hour < 20:
        return ts
    d = et.replace(hour=4, minute=0, second=0, microsecond=0)
    if et >= d:
        d += dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d.timestamp()


def hl_note(st, title, link, pub, srcl, now, about=None, theme=None, summ=""):
    """Remember a headline that names or touches something tradable. Same story from another site = one more source."""
    low = title.lower().strip()
    if foreign(title):
        return
    if re.search(JUNK.replace(r"|tokens\b", ""), low) or "sec.gov" in srcl or "reddit" in srcl:
        return
    if re.search(r"\b(appoints?|appointed|names? .{3,60} (as|to)|joins? .{3,40} board|board of directors)\b|declares? .*(dividend|distribution)|conference call|to present at|webinar", low) and not re.search(r"\bceo\b|chief executive", low):
        return                                        # routine company housekeeping never explains a move
    named, topic, tied = headline_ticks(title)
    if about and about not in named:
        named = [about] + named[:3]
    if theme:
        topic, tied, named = theme[0], theme[1], []
    if not named and not tied:
        return
    src = f"{srcl} {title.rsplit(' - ', 1)[-1] if ' - ' in title else ''}".lower()
    tier = 1 if re.search(TIER1, src) else 2 if re.search(TIER2, src) else 3
    w, key = words(title), (named or tied)[0]
    for h in st["hl"]:
        if not theme and not h["topic"].startswith("new topic") and same_story(w, set(h["w"]), (key, "H"), (h["key"], "H")):
            if about and about not in h["named"]:
                h["named"].append(about)
            h["n"] += 1; h["tier"] = min(h["tier"], tier)
            if pub < h["pub"]:
                h["pub"] = pub
            return
    st["hl"].append(dict(title=title[:220], src=src[:160], sum=summ[:1500], link=link, pub=pub, w=sorted(w), key=key, n=1, tier=tier, named=named, topic=topic, tied=tied,
                         first=first_out(st, title, pub, now), moved=bool(about or (not theme and re.search(MOVED, low))), hunt=bool(about), end=closed_until(pub) + 6 * 3600))


def move_since(bars, pub, prev_close, moved, now):
    """% move since one hour before the headline. bars = [(time, close)] of 5-minute bars. A headline that reports a finished move is measured from the prior close."""
    if not bars or now - bars[-1][0] > 1800:
        return None                                   # not trading now
    base = prev_close if moved else next((c for t, c in reversed(bars) if t + 300 <= pub - HL_LEAD), prev_close)
    return 100 * (bars[-1][1] / base - 1) if base else None


def judge(h, mv, spy):
    """Which names moved with this headline: (lead, others), or None. mv: {ticker: % since the headline}."""
    ex = {t: m - (0 if t in COINSET else spy) for t, m in mv.items() if m is not None}
    need = lambda t: HL_COIN if t in COINSET else HL_MOVE
    lead = [t for t in h["named"] if abs(ex.get(t, 0)) >= need(t)]
    tied = sorted((t for t in h["tied"] if abs(ex.get(t, 0)) >= max(HL_SIDE, need(t) - 1)), key=lambda t: -abs(ex[t]))
    if lead:
        up = ex[max(lead, key=lambda t: abs(ex[t]))] > 0          # follow the biggest mover the headline names
        return [t for t in lead if (ex[t] > 0) == up], [t for t in tied if (ex[t] > 0) == up]
    for up in (True, False):                          # nobody named moved: the topic itself has to be moving
        side = [t for t in tied if (ex[t] > 0) == up]
        strong = len([t for t in side if abs(ex[t]) >= need(t)])
        if (strong >= 2 and abs(ex[side[0]]) >= 6) if h["topic"].startswith("new topic") else (strong >= 3 or (side and abs(ex[side[0]]) >= 6)):
            return side, []
    return None


# ---- the two parts that need no topic list, so a brand-new theme is not missed ----
def names_company(title, t, name):
    w = [re.sub(r"\W", "", x) for x in (name or "").split()[:2]]
    w = [x for x in w if len(x) >= 4 and x.lower() not in COMMON and x.lower() not in SUFFIX]
    return bool((len(t) >= 3 and re.search(rf"\b{re.escape(t)}\b", title)) or (w and re.search(rf"\b{re.escape(w[0])}\b", title, re.I)))


def hunt(st, now):
    """Any US stock moving hard on real money: read its own news feed and add the fresh headline that names it. No headline = nothing happens."""
    import yfinance as yf
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    if et.weekday() >= 5 or not (9, 40) <= (et.hour, et.minute) <= (16, 30):
        return
    q, seen = yf.EquityQuery, []
    for op, v in (("gt", HUNT_MOVE), ("lt", -HUNT_MOVE)):
        r = yf.screen(q("and", [q(op, ["percentchange", v]), q("eq", ["region", "us"]), q("gte", ["intradaymarketcap", HUNT_MIN_CAP]),
                                q("gte", ["intradayprice", HUNT_MIN_PX]), q("gt", ["dayvolume", 200000])]), sortField="percentchange", sortAsc=op == "lt", size=100)
        seen += [x for x in r["quotes"] if (x.get("regularMarketPrice") or 0) * (x.get("regularMarketVolume") or 0) >= HUNT_MIN_USD
                 and dt.datetime.fromtimestamp(x.get("regularMarketTime") or 0, et.tzinfo).date() == et.date() and x["symbol"].isalpha()]
    st["hunted"] = {t: v for t, v in st["hunted"].items() if now - v < 3600}
    todo = sorted((x for x in seen if x["symbol"] not in st["hunted"]), key=lambda x: -abs(x["regularMarketChangePercent"]))[:12]
    for x in todo:
        t = x["symbol"]; st["hunted"][t] = now
        try:
            f = feedparser.parse(requests.get(f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US",
                                              headers={"User-Agent": "Mozilla/5.0 news-radar"}, timeout=15).content)
        except Exception:
            continue
        for e in f.entries[:15]:
            title = e.get("title", "")
            if fresh(e, now, 14) and names_company(title, t, x.get("shortName")) and not re.search(JUNK, title.lower().strip()):
                hl_note(st, title, e.get("link", ""), calendar.timegm(e.get("published_parsed") or e.get("updated_parsed")), "yahoo", now, about=t)
                break


PLAINWORDS = set("market markets stock stocks shares trump china today week year years price prices billion million company companies first after about "
                 "report reports news says could would will from with that this what when where their more than have been were american president "
                 "house senate government federal court people world global state states says here live update updates best december january holiday christmas "
                 "investors trading technology business health science research study power energy money deal latest plan plans".split())


EVERYDAY = set((
    "aaron abandon abandoned abbey abilities ability able aboard abortion about above abraham abroad absence absent absolute absolutely absorbed abstract absurd abundance abuse abused abusive "
    "academic academy accent accept acceptable acceptance accepted accepting accepts access accessed accessible accessories accident accidentally accidents accommodate accommodation accompanied "
    "accompanying accomplish accomplished accordance according accordingly account accountability accountable accounting accounts accuracy accurate accurately accusations accused achieve achieved "
    "achievement achievements achieving acid acids acknowledge acknowledged acoustic acquire acquired acquisition acre acres across acted acting action actions activated active actively activist "
    "activists activities activity actor actors actress acts actual actually acute adam adams adapt adaptation adapted added addiction adding addition additional additionally address addressed "
    "addresses addressing adds adelaide adequate adjacent adjust adjusted adjustment admin administered administration administrative administrator administrators admiral admire admission admit "
    "admits admitted adopt adopted adoption adorable adrian adult adults advance advanced advances advancing advantage advantages adventure adventures adverse advertising advice advise advised "
    "adviser advisor advisory advocacy advocate advocates aerial aesthetic affair affairs affect affected affecting affection affects affiliate affiliated afford affordable afghanistan afraid "
    "africa african after aftermath afternoon afterwards again against aged agencies agency agenda agent agents ages aggregate aggression aggressive aging agree agreed agreement agreements agrees "
    "agricultural agriculture ahead aids aimed aiming aims aircraft aired airline airlines airplane airport airports alabama alan alarm alaska albeit albert alberta album albums alcohol alcoholic "
    "alert alex alexander alfred algorithm alice alien aliens alike alive allah allegations alleged allegedly allen alley alliance allied allies allow allowance allowed allowing allows ally "
    "almost alone along alongside alot alpha already alright also alter altered alternate alternative alternatives although altitude altogether aluminum alumni always amanda amateur amazed "
    "amazing amazon ambassador amber ambition ambitious ambulance amen amendment america american americans amid ammunition among amongst amount amounts amsterdam anal analysis analyst analyzed "
    "anatomy ancestors anchor ancient anderson andre andrea andrew andrews android andy angel angela angeles angels anger angle angles angry animal animals animated animation anime ankle anna "
    "anne annie anniversary announce announced announcement announces announcing annoyed annoying annual annually anonymous another answer answered answering answers anthem anthony anti "
    "anticipated antique antonio anxiety anxious anybody anymore anyone anything anytime anyway anyways anywhere apart apartment apartments apologies apologize apology apparent apparently appeal "
    "appealing appeals appear appearance appearances appeared appearing appears appetite apple apples applicable applicants application applications applied applies apply applying appointed "
    "appointment appointments appreciate appreciated appreciation approach approached approaches approaching appropriate approval approve approved approximately apps april arab arabia arabic "
    "arbitrary arch architect architects architectural architecture archive archives arctic area areas arena argentina arguably argue argued argues arguing argument arguments arise arizona "
    "arkansas armed armies armor arms armstrong army arnold around arrange arranged arrangement arrangements array arrest arrested arrival arrive arrived arrives arriving arrow arsenal arthur "
    "article articles artificial artillery artist artistic artists arts artwork ashamed ashes ashley asia asian aside asked asking asks asleep aspect aspects assault assembled assembly assess "
    "assessed assessment asset assets asshole assigned assignment assignments assist assistance assistant assisted assists associate associated associates association associations assume assumed "
    "assuming assumption assumptions assure assured asylum athens athlete athletes athletic atlanta atlantic atmosphere atomic attached attachment attack attacked attacking attacks attempt "
    "attempted attempting attempts attend attendance attended attending attention attitude attitudes attorney attorneys attract attracted attraction attractions attractive attributed attributes "
    "auction audience audiences audio audit august aunt austin australia australian austria authentic author authorities authority authorized authors autism auto automated automatic automatically "
    "automobile automotive autonomous autonomy autumn availability available avenue average averaged aviation avoid avoided avoiding awake award awarded awards aware awareness away awesome awful "
    "awhile awkward axis babe babies baby bachelor back backed background backing backs backup backwards backyard bacon bacteria badge badly bags bail bailey bait bake baked baker baking balance "
    "balanced ball ballet balloon ballot balls baltimore banana band bands bang bangladesh bank banking bankruptcy banks banned banner baptist barack barbara barcelona bare barely bargain bark "
    "barn barnes baron barrel barrier barriers barry bars base baseball based basement bases basic basically basin basis basket basketball bass bastard batch bath bathroom batman batteries "
    "battery battle battlefield battles beach beaches beam bean beans bear beard bearing bears beast beat beaten beating beatles beats beautiful beautifully beauty became because become becomes "
    "becoming bedroom beds beef been beer beers bees before began begging begin beginning begins begun behalf behave behavior behavioral behaviors behaviour behind beijing being beings belfast "
    "belgium belief beliefs believe believed believes believing bell bells belly belong belonged belonging belongs beloved below belt bench bend beneath beneficial benefit benefits benjamin "
    "bennett bent berkeley berlin bernard bernie berry beside besides best beta beth bets better betting betty between beverly beyond bias bible biblical bicycle biden bids bigger biggest bike "
    "bikes bill billboard billion billions bills billy binary binding biography biological biology bird birds birmingham birth birthday bishop bitch bite bits bitter bizarre black blacks blade "
    "blades blah blair blake blame blamed blaming blank blanket blast bleeding blend bless blessed blessing blew blind block blocked blocking blocks blog blogger blogs blonde blood bloody bloom "
    "blow blowing blown blows blue blues blunt board boarding boards boat boats bobby bodies body bold bolt bomb bomber bombing bombs bond bonds bone bones bonus boobs book booked booking books "
    "boom boost boot booth boots border borders bore bored boring boris born borrow borrowed boss bosses boston both bother bothered bottle bottles bottom bought bounce bound boundaries boundary "
    "bout bowl bowling boxes boxing boyfriend boys brad bradley brady brain brains brake brakes branch branches brand brandon brands brass brave brazil brazilian breach bread break breakdown "
    "breakfast breaking breaks breast breasts breath breathe breathing breed breeding breeze brett brian brick bride bridge bridges brief briefly brigade bright brighton brilliant bring bringing "
    "brings brisbane bristol britain british broad broadcast broadcasting broader broadway broke broken broker bronze brooklyn brooks bros brother brotherhood brothers brought brown browns "
    "browser bruce brush brussels brutal bryan bubble buck bucket bucks buddhist buddy budget buffalo bugs build builder building buildings builds built bulgaria bulk bull bullet bullets bulls "
    "bullshit bully bullying bump bunch bundle bunny burden bureau burger burial buried burke burn burned burning burns burnt burst bury buses bush business businesses businessman bust busy "
    "butler butt butter butterfly button buttons buyer buyers buying buys buzz cabin cabinet cable cables cafe cage cake cakes calculate calculated calculations calendar california call called "
    "calling calls calm calories cambridge came camera cameras cameron camp campaign campaigns campbell camping camps campus canada canadian canadians canal cancel canceled cancelled cancer "
    "candidate candidates candle candy cannon cannot canon cant canvas canyon capabilities capability capable capacity cape capital capitalism capitol caps captain capture captured carbon card "
    "cardiff cardinal cards care cared career careers careful carefully cares cargo caribbean caring carl carlos carnival carol carolina caroline carpet carriage carried carrier carriers carries "
    "carry carrying cars carson cart carter cartoon carved case cases casey cash casino cast casting castle casual casualties catalog catalogue catch catches catching categories category "
    "cathedral catherine catholic cats cattle caught cause caused causes causing caution cave cease ceiling celebrate celebrated celebrating celebration celebrations celebrities celebrity cell "
    "cells cellular celtic cement cemetery censorship census cent center centered centers central centre centres cents centuries century ceremony certain certainly certificate certification "
    "certified chad chain chains chair chairman chairs challenge challenged challenges challenging chamber chambers champ champagne champion champions championship championships chan chance "
    "chancellor chances change changed changes changing channel channels chaos chapel chapter chapters character characteristic characteristics characterized characters charge charged charges "
    "charging charitable charity charles charlie charlotte charm charming chart charter charts chase chasing chat cheap cheaper cheat cheated cheating check checked checking checks cheek cheer "
    "cheers cheese chef chelsea chemical chemicals chemistry chen cherry chess chest chicago chick chicken chicks chief chiefs child childhood children chile chill chin china chinese chip chips "
    "chocolate choice choices choir choose choosing chorus chose chosen chris christ christian christianity christians christine christmas christopher chrome chronic chuck church churches "
    "cigarette cigarettes cincinnati cinema circle circles circuit circular circulation circumstances circus cited cities citing citizen citizens citizenship city civic civil civilian civilians "
    "civilization claim claimed claiming claims claire clan clarify clarity clark clarke clash class classes classic classical classics classification classified classroom clause clay clean "
    "cleaned cleaner cleaning clear clearance cleared clearing clearly clerk cleveland clever click clicking client clients cliff climate climb climbed climbing clinic clinical clinton clip clips "
    "clock close closed closely closer closes closest closet closing closure cloth clothes clothing cloud clouds clown club clubs clue cluster clutch coach coaches coaching coal coalition coast "
    "coastal coat cocaine cock cocktail coconut code codes coffee cognitive cohen coin coincidence coins coke cold cole colin collaboration collapse collapsed collar colleague colleagues collect "
    "collected collecting collection collections collective collector college colleges collins collision colombia colonel colonial colonies colony color colorado colored colors colour coloured "
    "colours columbia columbus column columns combat combination combine combined combining come comeback comedian comedy comes comfort comfortable comic comics coming command commander commands "
    "comment commentary commented comments commerce commercial commission commissioned commissioner commit commitment committed committee committees committing commodity common commonly commons "
    "commonwealth communicate communication communications communist communities community comp compact companies companion company comparable compare compared comparing comparison compassion "
    "compatible compelling compensation compete competent competing competition competitive competitors compilation compiled complain complained complaining complaint complaints complete "
    "completed completely completing completion complex complexity compliance complicated complications compliment comply component components composed composer composite composition compound "
    "compounds comprehensive comprises comprising compromise computer computers computing conceived concentrate concentrated concentration concept concepts concern concerned concerning concerns "
    "concert concerts conclude concluded conclusion conclusions concrete condemned condition conditioning conditions conduct conducted conducting conference conferences confession confidence "
    "confident confidential configuration confirm confirmation confirmed conflict conflicts confused confusing confusion congrats congratulations congress congressional congressman conjunction "
    "connect connected connecticut connecting connection connections conscience conscious consciousness consecutive consensus consent consequence consequences consequently conservation "
    "conservative conservatives consider considerable considerably consideration considered considering considers consist consisted consistency consistent consistently consisting consists console "
    "conspiracy constant constantly constitute constitution constitutional construct constructed construction consult consultant consultation consulting consume consumed consumer consumers "
    "consuming consumption contact contacted contacts contain contained container containers containing contains contemporary content contents contest context continent continental continually "
    "continue continued continues continuing continuous continuously contract contracted contractor contractors contracts contrary contrast contribute contributed contributing contribution "
    "contributions control controlled controller controlling controls controversial controversy convenience convenient convention conventional conversation conversations conversion convert "
    "converted convicted conviction convince convinced convincing cook cooked cookie cookies cooking cool cooler cooling cooper cooperation cooperative coordination coordinator cope copies cops "
    "copy copyright coral cord core corn corner corners corp corporate corporation corporations corps correct corrected correction correctly correlation correspondence correspondent corresponding "
    "corridor corrupt corruption cost costa costly costs costume costumes cottage cotton couch cough could council councils counsel counseling count counted counter counties counting countless "
    "countries country countryside counts county coup couple coupled couples coupon courage course courses court courtesy courts cousin cousins cover coverage covered covering covers covid cowboy "
    "cowboys cows crack cracked cracking cracks craft craig crane crap crash crashed crashes crazy cream create created creates creating creation creative creativity creator creature creatures "
    "credibility credit credited credits creek creepy crew crews cricket cried cries crime crimes criminal criminals crisis criteria critic critical critically criticism criticized critics crop "
    "crops cross crossed crosses crossing crowd crowded crowds crown crucial crude cruel cruise crush crushed cruz crying crystal cuba cuban cubs cult cultural culture cultures cunt cups cure "
    "curiosity curious currency current currently curriculum curry curse curtain curtis curve curves custody custom customer customers customs cute cuts cutting cyber cycle cycles cycling "
    "cylinder czech daddy daily dairy dakota dale dallas damage damaged damages damaging dame damn damned dance dancer dancers dancing danger dangerous dangers daniel danish danny dare dark "
    "darker darkness darling dash data database date dated dates dating daughter daughters dave david davies davis dawn days dead deadline deadly deaf deal dealer dealers dealing deals dealt dean "
    "dear death deaths debate debates debris debt debts debut decade decades deceased december decent decide decided decides deciding decision decisions deck declaration declare declared decline "
    "declined decorated decrease decreased dedicated dedication deemed deep deeper deeply deer default defeat defeated defence defend defendant defendants defended defender defenders defending "
    "defense defensive deficit define defined defines defining definitely definition degree degrees delaware delay delayed delays delegates delegation delete deleted delhi deliberately delicate "
    "delicious delight delighted deliver delivered delivering delivers delivery delta demand demanded demanding demands demo democracy democrat democratic democrats demographic demon demons "
    "demonstrate demonstrated demonstrates demonstration denial denied denmark dennis dense density dental dentist denver deny denying department departments departure depend dependent depending "
    "depends deployed deployment deposit deposits depot depressed depression depth deputy derby derek derived descent describe described describes describing description descriptions desert "
    "deserve deserved deserves design designated designed designer designers designing designs desirable desire desired desires desk desktop desperate desperately despite destination destiny "
    "destroy destroyed destroying destruction destructive detail detailed details detect detected detection detective detention determination determine determined determining detroit devastating "
    "develop developed developer developers developing development developments develops device devices devil devoted diabetes diagnosed diagnosis diagram dial dialogue diameter diamond diamonds "
    "diana diary dick dictionary didnt died diego dies diesel diet differ difference differences different differently difficult difficulties difficulty digging digital dignity dimension "
    "dimensional dimensions dining dinner diplomatic direct directed directing direction directions directly director directors directory dirt dirty disabilities disability disabled disagree "
    "disappear disappeared disappointed disappointing disappointment disaster disc discharge discipline disclosure discount discover discovered discovery discretion discrimination discuss "
    "discussed discusses discussing discussion discussions disease diseases disgusting dish dishes disk dislike dismiss dismissed disney disorder disorders display displayed displays disposal "
    "dispute disputes dissolved distance distant distinct distinction distinctive distinguish distinguished distracted distress distributed distribution district districts disturbing ditch dive "
    "diverse diversity divide divided divine diving division divisions divorce divorced dock doctor doctors doctrine document documentary documentation documented documents dodge dodgers does "
    "doesnt dogs doing doll dollar dollars dolphins domain dome domestic dominant dominate dominated donald donate donated donation donations done donor dont door doors dope dose double doubled "
    "doubles doubt doubts doug dough douglas down download downs downtown dozen dozens draft drafted drag dragged dragon dragons drain drake drama dramatic dramatically drank draw drawing "
    "drawings drawn draws dream dreaming dreams dress dressed dresses dressing drew dried drill drilling drink drinking drinks drive driven driver drivers drives driving drop dropped dropping "
    "drops drought drove drug drugs drum drums drunk dual dubai dublin duck ducks dude dudes duke dull dumb dump dumped duncan duration during dust dutch duties duty dying dylan dynamic dynamics "
    "dynasty each eager eagle eagles earl earlier earliest early earn earned earning earnings ears earth earthquake ease easier easiest easily east easter eastern easy eaten eating eats ebay echo "
    "economic economics economies economist economy eddie edge edges edinburgh edit edited editing edition editions editor editorial editors educate educated education educational edward edwards "
    "effect effective effectively effectiveness effects efficiency efficient effort efforts eggs egypt egyptian eight eighth either elaborate elder elderly elect elected election elections "
    "electoral electric electrical electricity electronic electronics elegant element elementary elements elephant elevated elevation elevator eleven eligible eliminate eliminated elimination "
    "elite elizabeth ellen ellis else elsewhere email emails embarrassed embarrassing embassy embedded embrace emerge emerged emergency emerging emily emissions emma emotion emotional emotionally "
    "emotions emperor emphasis empire employ employed employee employees employer employers employment empty enable enabled enables enabling encounter encountered encounters encourage encouraged "
    "encouraging endangered ended ending endless endorsed ends enemies enemy energy enforce enforcement engage engaged engagement engaging engine engineer engineering engineers engines england "
    "english enhance enhanced enjoy enjoyable enjoyed enjoying enjoys enormous enough enrolled enrollment ensure ensuring enter entered entering enterprise enterprises enters entertaining "
    "entertainment enthusiasm entire entirely entities entitled entity entrance entrepreneur entrepreneurs entries entry envelope environment environmental environments epic episode episodes "
    "equal equality equally equation equipment equipped equity equivalent erected eric error errors escape escaped escort especially espn essay essays essence essential essentially essex "
    "establish established establishing establishment estate estates esteem estimate estimated estimates eternal ethical ethics ethnic euro europe european europeans evaluate evaluation evans "
    "even evening event events eventually ever every everybody everyday everyone everything everywhere evidence evident evil evolution evolved exact exactly exam examination examine examined "
    "examining example examples exams exceed excellence excellent except exception exceptional exceptions excess excessive exchange exchanges excited excitement exciting excluded excluding "
    "exclusive exclusively excuse excuses execute executed execution executive executives exercise exercises exhausted exhibit exhibited exhibition exist existed existence existing exists exit "
    "exotic expand expanded expanding expansion expect expectation expectations expected expecting expects expedition expense expenses expensive experience experienced experiences experiencing "
    "experiment experimental experiments expert expertise experts explain explained explaining explains explanation explicit explicitly exploration explore explored explorer exploring explosion "
    "explosive export exports expose exposed exposure express expressed expressing expression expressions extend extended extending extends extension extensive extensively extent exterior "
    "external extra extract extraordinary extreme extremely eyed eyes fabric fabulous face facebook faced faces facial facilitate facilities facility facing fact factor factories factors factory "
    "facts faculty fade fail failed failing fails failure failures fair fairly fairy faith faithful fake fall fallen falling falls false fame familiar families family famous fancy fans fantastic "
    "fantasy fare farewell farm farmer farmers farming farms farther fascinating fashion fashioned fast faster fastest fatal fate father fathers fatigue fault favor favorable favorite favorites "
    "favour favourite fear feared fears feast feat feature featured features featuring february federal federation feed feedback feeding feeds feel feeling feelings feels fees feet fell fellow "
    "fellowship felt female females feminine feminism feminist fence ferguson ferrari ferry festival festivals fever fewer fiber fiction fictional field fields fierce fifa fifteen fifth fifty "
    "fight fighter fighters fighting fights figure figured figures file filed files filing fill filled filling film filmed filming films filter filters final finale finally finals finance "
    "finances financial financially financing find finding findings finds fine finest finger fingers finish finished finishes finishing finland fire firearms fired fires firing firm firmly firms "
    "first fiscal fish fisher fishing fist fitness fits fitted fitting five fixed fixing flag flags flame flames flash flat flavor flaws fled fleet flesh flew flexibility flexible flies flight "
    "flights flip float floating flood flooding floor floors florence florida flour flow flower flowers flowing flows fluid flying focus focused focuses focusing fold folk folks follow followed "
    "followers following follows fond food foods fool foolish fools foot footage football forbidden force forced forces forcing ford forecast forehead foreign foreigners forest forests forever "
    "forget forgetting forgive forgiveness forgot forgotten fork form formal formally format formation formed former formerly forming forms formula fort forth fortunate fortunately fortune forty "
    "forum forums forward fossil foster fought foul found foundation foundations founded founder founding fountain four fourteen fourth fraction fragile frame framed frames framework france "
    "franchise francis francisco frank franklin frankly fraud freak freaking fred frederick free freed freedom freely freeze freezing freight french frequency frequent frequently fresh freshman "
    "friday fridge fried friend friendly friends friendship fringe frog from front frontier frost frozen fruit fruits frustrated frustrating frustration fuck fucked fuckin fucking fucks fuel "
    "fulfill full fully function functional functioning functions fund fundamental funded funding funds funeral funny furious furniture further furthermore fury fusion future gabriel gain gained "
    "gaining gains galaxy galleries gallery gambling game gameplay games gaming gang gaps garage garbage garcia garden gardens garlic gary gasoline gate gates gather gathered gathering gauge gave "
    "gaza gear gender gene general generally generate generated generating generation generations generator generic generous genes genesis genetic geneva genius genocide genre gentle gentleman "
    "gentlemen gently genuine genuinely geographic geographical geography geometry george georgia german germans germany gesture gets getting ghana ghost ghosts giant giants gibson gift gifted "
    "gifts gilbert ginger girl girlfriend girls give given gives giving glad glance glasgow glass glasses glen glenn global globe glorious glory gloves glow goal goals goat goddamn goddess gods "
    "goes goin going gold golden golf gone gonna good goodbye goodness goods google gordon gorgeous gosh gospel gossip gotta gotten governance governed governing government governmental "
    "governments governor governors grab grabbed grace grade grades gradually graduate graduated graduates graduation graham grain grammar grand grande grandfather grandma grandmother "
    "grandparents grandson granite grant granted grants graph graphic graphics grasp grass grateful gratitude grave graves gravity gray great greater greatest greatly greece greek green greens "
    "greg gregory grew grey grid grief griffin grind grinding grip grocery gross ground grounds group groups grove grow growing grown grows growth guarantee guaranteed guard guardian guards guess "
    "guessing guest guests guidance guide guided guidelines guides guild guilt guilty guinea guitar gulf guns guys habit habitat habits hack hacking haha hail hair half halfway hall halloween "
    "halls halt hamilton hammer hampshire hand handbook handed handful handle handled handles handling hands handsome handy hang hanging hannah happen happened happening happens happier happily "
    "happiness happy harassment harbor harbour hard hardcore harder hardest hardly hardware hardy harm harmful harmony harold harper harris harrison harry harsh hart harvard harvest harvey hate "
    "hated hates hatred hats haul haunted have haven having hawaii hawks hayes hazard head headache headed header heading headline headlines headphones headquarters heads heal healing health "
    "healthcare healthy hear heard hearing heart hearts heat heated heather heating heaven heavier heavily heavy hebrew heck heels height heights heir held helen helicopter hell hello helmet help "
    "helped helpful helping helps hence henderson henry herald herbert here heritage hero heroes heroin hers herself hidden hide hiding high higher highest highlight highlighted highlights highly "
    "highway highways hike hiking hilarious hill hillary hills himself hindu hint hints hire hired hiring hispanic historian historic historical historically history hitler hits hitting hobby "
    "hockey hold holder holders holding holdings holds hole holes holiday holidays holland hollow holly hollywood holmes holocaust holy home homeland homeless homer homes hometown homework honda "
    "honest honestly honesty honey hong honor honored honors honour hood hook hooked hope hoped hopefully hopes hoping hopkins horizon horizontal horn horrible horror horse horses hospital "
    "hospitality hospitals host hostage hosted hostile hosting hosts hotel hotels hottest hour hours house household households houses housing houston howard however http https hudson huge hugh "
    "hughes hull human humanitarian humanity humans humble humor hundred hundreds hung hungary hunger hungry hunt hunter hunters hunting hurricane hurry hurt hurting hurts husband hybrid hydrogen "
    "hype hypothesis icon iconic idaho idea ideal ideas identical identification identified identify identifying identity ideology idiot idiots idol ignorance ignorant ignore ignored ignoring "
    "illegal illegally illinois illness illusion illustrated illustration illustrations image images imagination imagine imagined imaging immediate immediately immense immigrant immigrants "
    "immigration immune immunity impact impacts imperial implement implementation implemented implementing implications implied implies import importance important importantly imported imports "
    "impose imposed impossible impress impressed impression impressive imprisonment improve improved improvement improvements improving inability inappropriate incentive incentives inch inches "
    "incident incidents inclined include included includes including inclusion inclusive income incoming incomplete incorporate incorporated incorrect increase increased increases increasing "
    "increasingly incredible incredibly indeed independence independent independently index india indian indiana indians indicate indicated indicates indicating indication indicator indie "
    "indigenous indirect individual individually individuals indonesia indonesian indoor induced industrial industries industry inequality inevitable inevitably infant infantry infected infection "
    "infections infinite inflation influence influenced influences influential info inform informal information informed infrastructure ingredients inhabitants inherited initial initially "
    "initiated initiative initiatives injection injured injuries injury inner innings innocent innovation innovative input inquiry insane insects insert inside insight insights insist insisted "
    "inspection inspector inspiration inspire inspired inspiring instagram install installation installed instance instances instant instantly instead instinct institute institution institutional "
    "institutions instruction instructions instructor instrument instrumental instruments insult insurance intact intake integral integrated integration integrity intel intellectual intelligence "
    "intelligent intend intended intense intensity intensive intent intention intentions inter interact interaction interactions interactive interest interested interesting interests interface "
    "interfere interference interim interior intermediate internal international internationally internet interpretation interpreted interrupted intersection interstate intervention interview "
    "interviewed interviews intimate into introduce introduced introducing introduction invasion invented invention inventory invest invested investigate investigated investigating investigation "
    "investigations investigators investing investment investments investor investors invisible invitation invite invited inviting involve involved involvement involves involving iowa ipad iphone "
    "iran iranian iraq iraqi ireland irish iron irony irrelevant isaac isis islam islamic island islands isnt isolated isolation israel israeli issue issued issues italian italy item items itself "
    "itunes ivan ivory jack jacket jackie jackson jacob jail jake jamaica james jamie jane janet january japan japanese jason java jazz jealous jean jeans jeff jefferson jeffrey jennifer jenny "
    "jeremy jerk jerry jersey jerusalem jesse jessica jesus jets jewelry jewish jews jimmy joan jobs joel joey john johnny johnson join joined joining joins joint joke jokes joking jonathan jones "
    "jordan jose joseph josh joshua journal journalism journalist journalists journals journey joyce juan judge judged judgement judges judging judgment judicial judiciary juice julia julian "
    "julie july jump jumped jumping jumps junction june jungle junior junk jurisdiction jury just justice justified justify justin juvenile kane kansas karen karl karma kate katie keen keep "
    "keeper keeping keeps keith kelly kennedy kenneth kenny kent kentucky kenya kept kerry kevin keyboard keys khan kick kicked kicking kicks kidding kidnapped kidney kids kill killed killer "
    "killers killing kills kind kinda kindly kindness kinds king kingdom kings kirk kiss kissed kissing kitchen kitty knee knees knew knife knight knights knock knocked knocking know knowing "
    "knowledge known knows kong korea korean kurt kyle label labeled labels labor laboratory labour lack lacking lacks ladder ladies lads lady laid lake lakers lakes lamb lame lamp lance land "
    "landed landing landlord landmark lands landscape lane lanes lang language languages lanka laptop large largely larger largest larry laser last lasted lasting lasts late lately later latest "
    "latin latter laugh laughed laughing laughs laughter launch launched launches launching laundry laura lauren lawn lawrence laws lawsuit lawyer lawyers layer layers laying layout lazy lead "
    "leader leaders leadership leading leads leaf league leagues leak leaked leaks lean leaning leap learn learned learning learnt lease least leather leave leaves leaving lebanon lebron lecture "
    "lectures leeds left legacy legal legally legend legendary legends legion legislation legislative legislature legit legitimate legs leicester leisure lemon lend lending length lengths lengthy "
    "lens leon leonard lesbian leslie less lesser lesson lessons lethal lets letter letters letting level levels leverage levy lewis lgbt liability liable liam liar liberal liberals liberation "
    "liberty libraries library licence license licensed licensing lied lies lieutenant life lifestyle lifetime lift lifted lifting light lighter lighting lightly lightning lights like liked "
    "likelihood likely likes likewise liking lily lime limit limitations limited limiting limits lincoln linda line linear lined lines lineup lining link linked linking links linux lion lions "
    "lips liquid liquor lisa list listed listen listened listening listing listings lists literacy literally literary literature litigation little live lived lively liver liverpool lives living "
    "lloyd lmao load loaded loading loads loan loans lobby local locally locals locate located location locations lock locked locker locks lodge logan logic logical logistics logo london lone "
    "lonely long longer longest look looked looking looks loop loose lord lords lose loser loses losing loss losses lost lots lottery loud louis louise louisiana lounge love loved lovely lover "
    "lovers loves loving lower lowered lowest loyal loyalty lucas luck luckily lucky lucy luis luke lunch lung lungs luther luxury lying lynch lynn lyrics machine machinery machines made madison "
    "madness madrid magazine magazines magic magical magnetic magnificent magnitude maid mail main maine mainland mainly mainstream maintain maintained maintaining maintains maintenance majesty "
    "major majority make maker makers makes makeup making malaysia malcolm male males mall mama manage managed management manager managers manages managing manchester mandate mandatory manga "
    "manhattan manila manipulation mankind manner manning mansion manual manuel manufacture manufactured manufacturer manufacturers manufacturing manuscript many maple mapping maps marathon "
    "marble marc march marco marcus margaret margin maria marie marijuana marine marines mario maritime mark marked marker market marketing markets marking marks marriage marriages married marry "
    "mars marsh marshal marshall martha martial martin marvel mary maryland mask masks mason mass massachusetts massacre massage masses massive master masters match matched matches matching mate "
    "material materials mates math mathematical mathematics matrix matt matter matters matthew mature maturity maximum maya maybe mayor meal meals mean meaning meaningful means meant meantime "
    "meanwhile measure measured measurement measurements measures measuring meat mechanical mechanics mechanism mechanisms medal medals media median medical medicare medication medicine medieval "
    "meditation mediterranean medium meet meeting meetings meets mega melbourne melt member members membership meme memorable memorial memories memory memphis mental mentally mention mentioned "
    "mentions mentor menu mercedes merchandise merchant merchants mercury mercy mere merely merger merit mess message messages messed messenger messy metal metals meter meters method methods "
    "metres metric metro metropolitan mexican mexico miami mice michael michelle michigan mickey micro microsoft middle midfielder midnight midst might mighty migrants migration mike milan mild "
    "mile miles military militia milk mill miller million millions mills milwaukee mind minded minds mindset mine mineral minerals miners mines mini minimal minimum mining minister ministers "
    "ministry minneapolis minnesota minor minorities minority mins mint minus minute minutes miracle mirror miserable misery misleading miss missed misses missile missiles missing mission "
    "missions mississippi missouri mistake mistaken mistakes mistress mitch mitchell mixed mixing mixture mobile mobility mock mode model modeling models moderate modern modes modest modified "
    "module moisture molecular molecules molly moment moments momentum mommy moms monday monetary money monica monitor monitoring monk monkey monkeys monroe monster monsters montana montgomery "
    "month monthly months montreal monument mood moon moore moral morality more moreover morgan morning morris morrison mortal mortality mortgage moscow moses mosque moss most mostly mother "
    "mothers motion motivated motivation motive motor motorcycle motors mount mountain mountains mounted mounting mouse mouth move moved movement movements moves movie movies moving much muhammad "
    "multi multiple mumbai munich municipal murder murdered murders murphy murray muscle muscles museum museums music musical musician musicians muslim muslims must mutual myself mysterious "
    "mystery myth nail nails naked name named namely names naming nancy narrative narrow nasa nashville nasty nathan nation national nationalist nationals nations nationwide native nato natural "
    "naturally nature naval navigation navy nazi nazis ncaa near nearby nearest nearly neat nebraska necessarily necessary necessity neck necklace need needed needing needle needs negative "
    "negotiate negotiations neighbor neighborhood neighborhoods neighboring neighbors neighbourhood neighbours neil neither nelson nephew nerve nerves nervous nest netflix netherlands network "
    "networking networks neutral nevada never nevertheless newcastle newer newest newly news newspaper newspapers newton next nice nicely niche nicholas nick nickname nicole nigeria nigerian "
    "night nightmare nights nike nina nine ninja nintendo ninth nixon noah noble nobody node noise nominated nomination nominee none nonetheless nonprofit nonsense noon nope norm normal normally "
    "norman north northeast northern northwest norway norwegian nose notable notably note noted notes nothing notice noticed notices notification noting notion nova novel novels november nowadays "
    "nowhere nude number numbers numerous nurse nursery nurses nursing nutrition nuts oakland oath obama obamacare object objective objectives objects obligation obligations obscure observation "
    "observations observe observed observer obsessed obsession obstacles obtain obtained obtaining obvious obviously occasion occasional occasionally occasions occupation occupied occupy occur "
    "occurred occurring occurs ocean october odds offence offended offense offensive offer offered offering offers office officer officers offices official officially officials offset offshore "
    "often ohio oils okay oklahoma older oldest olds olive oliver olympic olympics once ones ongoing onion online only ontario onto open opened opener opening openly opens opera operate operated "
    "operates operating operation operational operations operative operator operators opinion opinions opponent opponents opportunities opportunity oppose opposed opposing opposite opposition "
    "optical optimal optimistic option optional options oral orange orbit orchestra order ordered ordering orders ordinary oregon organ organic organisation organisations organised organization "
    "organizations organize organized organizing organs orientation oriented origin original originally origins orlando orleans orthodox oscar other others otherwise ottawa ought ours ourselves "
    "outcome outcomes outdoor outer outfit outlet outlets outline outlined outlook output outs outside outstanding outta oval oven over overall overcome overhead overnight overseas overtime "
    "overview overwhelmed overwhelming owed owen owned owner owners ownership owns oxford oxygen pace pacific pack package packages packaging packed packing packs page pages paid pain painful "
    "paint painted painter painting paintings pair pairs pakistan pakistani palace pale palestine palestinian palm palmer panama panel panels panic pants papa paper papers para parade paradise "
    "paragraph parallel parameters parent parenting parents paris parish park parked parker parking parks parliament parliamentary part partial partially participants participate participated "
    "participating participation particle particles particular particularly parties partly partner partners partnership parts party pass passage passed passenger passengers passes passing passion "
    "passionate passive passport password past pasta paste pastor patch patches patent path pathetic paths patience patient patients patrick patriots patrol pattern patterns paul pause paying "
    "payment payments pays peace peaceful peak peaks peanut pearl peer peers penalties penalty pencil pending peninsula penis penn pennsylvania penny pension people peoples pepper perceived "
    "percent percentage perception perfect perfection perfectly perform performance performances performed performers performing performs perhaps period periods permanent permanently permission "
    "permit permits permitted perry persistent person personal personalities personality personally personnel persons perspective perspectives perth peru pete peter peterson petition petroleum "
    "pets petty pharmaceutical pharmacy phase phenomenon phil philadelphia philip philippines phillips philosophical philosophy phoenix phone phones photo photograph photographer photographs "
    "photography photos phrase phrases physical physically physician physicians physics piano pick picked picking picks pickup pics picture pictures piece pieces pierce pierre pigs pile pill "
    "pillow pills pilot pilots pine pink pioneer pipe pipeline pipes pirate pirates piss pissed pistol pitch pittsburgh pity pizza place placed placement places placing plague plain plains plan "
    "plane planes planet planets planned planning plans plant planted plants plasma plastic plate plates platform platforms platinum play played player players playing playoff playoffs plays "
    "playstation plaza plea pleasant please pleased pleasure pledge plenty plot plug plus pocket pockets podcast poem poems poet poetry point pointed pointing pointless points poison pokemon "
    "poker poland polar pole poles police policies policy polish polite political politically politician politicians politics poll polls pollution pond pool pools poor poorly pope popped pops "
    "popular popularity population populations porch pork porn port portable portal porter portfolio portion portions portland portrait portraits portrayed ports portugal portuguese pose position "
    "positions positive positively possess possessed possession possibilities possibility possible possibly post postal posted poster posters posting posts potato potatoes potential potentially "
    "potter pound pounds pour pouring poverty powder powell power powered powerful powers practical practically practice practices practicing praise praised pray prayer prayers praying precious "
    "precise precisely precision predict predicted prediction predictions prefer preference preferences preferred pregnancy pregnant preliminary premier premiere premises premium prep preparation "
    "preparations prepare prepared preparing prescribed prescription presence present presentation presented presenting presents preservation preserve preserved presidency president presidential "
    "presidents press pressed pressing pressure pressures prestigious presumably pretend pretending pretty prevent prevented preventing prevention prevents preview previous previously prey price "
    "priced prices pricing pride priest priests primarily primary prime prince princess princeton principal principle principles print printed printer printing prints prior priorities priority "
    "prison prisoner prisoners privacy private privately privilege prize prizes probability probably probe problem problematic problems procedure procedures proceed proceeded proceedings proceeds "
    "process processed processes processing processor produce produced producer producers produces producing product production productions productive productivity products prof profession "
    "professional professionals professor professors profile profiles profit profitable profits profound program programme programmes programming programs progress progression progressive "
    "prohibited project projected projects prominent promise promised promises promising promote promoted promoting promotion promotional prompt prompted prone pronounced proof propaganda proper "
    "properly properties property prophet proportion proposal proposals propose proposed proposition pros prosecution prosecutor prospect prospective prospects prosperity protect protected "
    "protecting protection protective protein proteins protest protesters protests protocol proud prove proved proven proves provide provided provider providers provides providing province "
    "provinces provincial proving provision provisions proximity psychiatric psychological psychology public publication publications publicity publicly publish published publisher publishers "
    "publishing puerto pull pulled pulling pulls pulse pump punch punish punished punishment punk pupils puppy purchase purchased purchases purchasing pure purely purple purpose purposes purse "
    "pursue pursued pursuing pursuit push pushed pushing pussy putin puts putting puzzle qualification qualifications qualified qualify qualifying qualities quality quantities quantity quarter "
    "quarterback quarterly quarters quebec queen queens queensland quest question questioned questioning questions quick quicker quickly quiet quietly quinn quit quite quote quoted quotes rabbit "
    "race races rachel racial racing racism racist rack radar radiation radical radio radius rage raid raiders raids rail railroad railway railways rain rainbow raise raised raises raising rally "
    "ralph ranch random randomly randy range ranger rangers ranges ranging rank ranked ranking rankings ranks rape raped rapid rapidly rapper rare rarely rate rated rates rather rating ratings "
    "ratio rational rats raymond rays reach reached reaches reaching react reaction reactions read reader readers readily reading readings reads ready reagan real realise realised realistic "
    "reality realize realized realizing really realm rear reason reasonable reasonably reasoning reasons rebecca rebel rebellion rebels rebuild recall recalled receipt receive received receiver "
    "receives receiving recent recently reception recession recipe recipes recipient recognise recognised recognition recognize recognized recommend recommendation recommendations recommended "
    "reconstruction record recorded recording recordings records recover recovered recovery recreation recreational recruit recruiting recruitment reds reduce reduced reduces reducing reduction "
    "reed refer referee reference references referendum referred referring refers reflect reflected reflecting reflection reflects reform reforms refuge refugee refugees refund refuse refused "
    "refuses refusing regard regarded regarding regardless regards regime regiment region regional regions register registered registration regret regular regularly regulate regulated regulation "
    "regulations regulatory rehabilitation reid reign reject rejected rejection relate related relating relation relations relationship relationships relative relatively relatives relax relaxed "
    "relaxing relay release released releases releasing relevant reliability reliable relief relieved religion religions religious rely remain remainder remained remaining remains remarkable "
    "remarks remember remembered remembering remembers remind reminded reminder reminds remix remote removal remove removed removing renaissance rendered renewable renewed renowned rent rental "
    "rented repair repairs repeal repeat repeated repeatedly replace replaced replacement replacing replied replies reply report reported reportedly reporter reporters reporting reports represent "
    "representation representative representatives represented representing represents republic republican republicans reputation request requested requests require required requirement "
    "requirements requires requiring rescue rescued research researcher researchers reservation reserve reserved reserves reservoir residence resident residential residents resign resignation "
    "resigned resist resistance resistant resolution resolve resolved resort resource resources respect respected respective respectively respects respond responded responding response responses "
    "responsibilities responsibility responsible rest restaurant restaurants resting restoration restore restored restricted restrictions result resulted resulting results resume retail retailers "
    "retain retained retire retired retirement retreat return returned returning returns reunion reuters reveal revealed revealing reveals revelation revenge revenue revenues reverse reversed "
    "review reviewed reviewing reviews revised revival revolution revolutionary reward rewards reynolds rhetoric rhythm rice rich richard richards richardson richmond rick ricky rico ride rider "
    "riders rides ridge ridiculous riding rifle right rights riley ring rings riot riots ripped rise risen rises rising risk risks risky ritual rival rivals river rivers road roads roast robbed "
    "robbery robert roberts robertson robin robinson robust rock rocket rockets rocks rocky rode roger rogers rogue role roles roll rolled roller rolling rolls roman romance romans romantic rome "
    "ronald roof rookie room rooms roosevelt root roots rope rose roses ross roster rotation rough roughly round rounded rounds route routes routine rows royal rubber rubbish ruby rude rugby ruin "
    "ruined ruins rule ruled rules ruling rumors runner runners running runs runway rural rush rushed rushing russell russia russian russians ruth ryan sack sacramento sacred sacrifice sadly "
    "sadness safe safely safer safety saga said sail sailing saint saints sake salad salaries salary sale sales sally salmon salon salt salvation same sample samples samsung samuel sanctions "
    "sanctuary sand sanders sandwich sandy sang santa sara sarah satan satisfaction satisfied satisfy satisfying saturday sauce saudi savage save saved saves saving savings saying says scale "
    "scales scam scan scandal scare scared scary scattered scenario scenarios scene scenes schedule scheduled scheme schemes scholar scholars scholarship school schools science sciences "
    "scientific scientist scientists scope score scored scores scoring scotland scott scottish scout scrap scratch scream screaming screen screening screens screw screwed script scroll sculpture "
    "seal sealed seals sean search searched searches searching seas season seasonal seasons seat seated seats seattle sebastian second secondary secondly seconds secret secretary secretly secrets "
    "section sections sector sectors secular secure secured securing securities security seed seeds seeing seek seeking seeks seem seemed seemingly seems seen sees segment segments seized select "
    "selected selection selective self selfish sell seller selling sells semester semi senate senator senators send sending sends senior seniors sensation sense senses sensible sensitive "
    "sensitivity sensor sensors sent sentence sentenced sentences sentiment seoul separate separated separately separation sept september sequel sequence sequences sergeant serial series serious "
    "seriously servant servants serve served server servers serves service services serving session sessions seth sets setting settings settle settled settlement settlements settling setup seven "
    "seventeen seventh several severe severely sexual sexuality sexually sexy shade shades shadow shadows shaft shake shakespeare shaking shall shallow shame shane shanghai shape shaped shapes "
    "share shared shareholders shares sharing shark sharks sharon sharp sharply shaw shed sheep sheer sheet sheets sheffield shelf shell shells shelter shepherd sheriff sherman shield shields "
    "shift shifted shifting shifts shine shining shiny ship shipped shipping ships shirt shirts shit shitty shock shocked shocking shoe shoes shook shoot shooter shooting shoots shop shopping "
    "shops shore short shortage shorter shortly shorts shot shots should shoulder shoulders shout shouting show showcase showed shower showers showing shown shows shut shuttle siblings sick side "
    "sided sides siege sierra sigh sight sign signal signals signature signed significance significant significantly signing signs silence silent silicon silk silly similar similarly simon simple "
    "simply simpson simulation simultaneously since sincerely sing singapore singer singh singing single singles sings sink sins sister sisters site sites sits sitting situated situation "
    "situations sixteen sixth sixty size sized sizes sketch skies skill skilled skills skin skinny skip skirt skull slam slap slave slavery slaves sleep sleeping sleeve slept slice slide sliding "
    "slight slightly slim slip slipped slope slot slow slower slowly small smaller smallest smart smarter smartphone smash smell smells smile smiled smiles smiling smith smoke smoked smoking "
    "smooth snack snacks snake snakes snap sneak snow soap sober soccer social socialism socialist socially societies society socks soda sodium soft software soil solar sold soldier soldiers sole "
    "solely solid solidarity solo solution solutions solve solved solving some somebody someday somehow someone something sometime sometimes somewhat somewhere song songs sonic sons sony soon "
    "sooner sophie sophisticated sore sorry sort sorts sought soul souls sound sounded sounding sounds soundtrack soup sour source sources south southeast southern southwest sovereign sovereignty "
    "soviet space spaces spain spam span spanish spare spark speak speaker speakers speaking speaks special specialist specialists specialized specially specialty species specific specifically "
    "specifications specified spectacular spectrum speculation speech speeches speed speeds spell spelling spencer spend spending spends spent sphere spice spider spike spin spinal spine spinning "
    "spiral spirit spirits spiritual spit spite splash split spoke spoken sponsor sponsored sponsors spoon sport sporting sports spot spotlight spots spotted spouse spray spread spreading spring "
    "springs sprint spurs squad square squeeze stabbed stability stable stack stadium staff stage stages stairs stake stakes stamp stamps stan stance stand standard standards standing stands "
    "stanford stanley star stare staring stark starring stars start started starter starting starts stat state stated statement statements states static stating station stations statistical "
    "statistics stats statue status stay stayed staying stays steady steak steal stealing steam steel steep steering stem step stephen stepped stepping steps sterling stern steve steven stevens "
    "stewart stick sticking sticks stiff still stir stock stocks stole stolen stomach stone stones stood stop stopped stopping stops storage store stored stores stories storm storms story "
    "straight strain strange stranger strangers strategic strategies strategy straw streak stream streaming streams street streets strength strengthen stress stressed stressful stretch stretched "
    "stretching strict strictly strike striker strikes striking string strings strip strips stroke strong stronger strongest strongly struck structural structure structures struggle struggled "
    "struggles struggling stuart stuck student students studied studies studio studios study studying stuff stuffed stunning stunt stupid style styles subject subjected subjects submission submit "
    "submitted subscribe subscribers subscription subsequent subsequently subsidiary substance substances substantial substantially substitute subtle suburban suburbs subway succeed succeeded "
    "success successful successfully succession successive successor such suck sucked sucking sucks sudan sudden suddenly sued suffer suffered suffering sufficient sugar suggest suggested "
    "suggesting suggestion suggestions suggests suicide suit suitable suite suited suits sullivan summary summer summit sums sunday sung sunlight sunny sunset sunshine super superb superhero "
    "superintendent superior superman supernatural supervision supervisor supplement supplied suppliers supplies supply support supported supporter supporters supporting supportive supports "
    "suppose supposed supposedly supreme sure surely surf surface surfaces surgeon surgery surgical surplus surprise surprised surprises surprising surprisingly surrender surrounded surrounding "
    "surveillance survey surveys survival survive survived surviving survivor survivors susan suspect suspected suspects suspended suspension suspicion suspicious sustain sustainable sustained "
    "swallow swap swear sweat sweden swedish sweep sweet swept swift swim swimming swing swiss switch switched switching switzerland sword sworn sydney symbol symbolic symbols sympathy symptoms "
    "sync syndrome synthetic syria syrian system systematic systems table tables tablet tablets tackle tactical tactics tail taiwan take taken takes taking tale talent talented talents tales talk "
    "talked talking talks tall tampa tank tanks tape target targeted targeting targets task tasks taste tastes tattoo taught taxes taxi taxpayer taxpayers taylor teach teacher teachers teaches "
    "teaching team teammates teams tear tears tech technical technically technique techniques technological technologies technology teddy teen teenage teenager teenagers teens teeth telegraph "
    "telephone television tell telling tells temperature temperatures temple temporarily temporary tempted tenants tend tendency tender tends tennessee tennis tens tense tension tent tenth tenure "
    "term terminal terms terrace terrain terrible terribly terrific terrified terrifying territorial territories territory terror terrorism terrorist terrorists terry test testament tested "
    "testimony testing tests texas text texts texture thai thailand than thank thankful thanks thanksgiving that thats theater theaters theatre thee theft their theirs them theme themed themes "
    "themselves then theology theoretical theories theory therapeutic therapist therapy there thereafter thereby therefore theres thermal these thesis they thick thief thin thing things think "
    "thinking thinks third thirds thirteen thirty this thomas thompson thorough thoroughly those thou though thought thoughts thousand thousands thread threads threat threaten threatened "
    "threatening threats three threshold threw thrilled thriller throat throne through throughout throw throwing thrown throws thrust thumb thunder thursday thus ticket tickets tide tied tier "
    "ties tiger tigers tight till timber time timeline timely times timing tiny tips tire tired tires tissue titans title titled titles tits toast tobacco today todd toes together toilet tokyo "
    "told tolerance toll tomato tomatoes tomb tommy tomorrow tone tongue tonight tons tony took tool tools tooth topic topics topped tops torn toronto torture tory toss total totally touch "
    "touchdown touched touches touching tough tour touring tourism tourist tourists tournament tours toward towards towel tower towers town towns township toxic toyota toys trace traces track "
    "tracked tracking tracks trade traded trademark traders trades trading tradition traditional traditionally traditions traffic trafficking tragedy tragic trail trailer trails train trained "
    "trainer training trains traits trans transaction transactions transfer transferred transfers transform transformation transformed transgender transit transition translate translated "
    "translation transmission transmitted transparency transparent transport transportation transported trap trapped trash trauma travel traveled traveling travelled travelling travels travis "
    "treasure treasurer treasury treat treated treating treatment treatments treats treaty tree trees trek tremendous trend trends trevor trial trials triangle tribal tribe tribes tribunal "
    "tribute trick tricks tricky tried tries trigger triggered trilogy trim trinity trio trip triple trips triumph troops trophy tropical trouble troubled troubles troy truck trucks true truly "
    "trump trunk trust trusted truth trying tube tubes tuesday tuition tumor tune tuned tunnel turkey turkish turn turned turner turning turns turtle tweet tweeted tweets twelve twenty twice twin "
    "twins twist twisted twitter tyler type types typical typically uber ugly ukraine ukrainian ultimate ultimately ultra umbrella unable unacceptable unaware unbelievable uncertain uncertainty "
    "uncle unclear uncomfortable uncommon unconscious under undergraduate underground underlying underneath understand understanding understands understood underwater underway underwear "
    "undoubtedly unemployed unemployment unexpected unfair unfortunate unfortunately unhappy unified uniform uniforms union unions unique unit unite united units unity universal universe "
    "universities university unknown unless unlike unlikely unlimited unlock unnecessary unstable until unto unusual upcoming update updated updates upgrade upgraded upload uploaded upon upper "
    "upset upside upstairs urban urge urged urgent usage used useful useless user users uses using usual usually utah utilities utility utterly vacation vaccine vacuum vague valid valley valuable "
    "value valued values valve vampire vancouver variable variables variation variations varied varies varieties variety various vary varying vast vault vector vegan vegas vegetable vegetables "
    "vehicle vehicles velocity venezuela venice venture venue venues verbal verdict verified verify verse version versions versus vertical very vessel vessels veteran veterans viable vibe vice "
    "victim victims victor victoria victorian victory video videos vienna vietnam view viewed viewers viewing views villa village villages villain vince vincent vintage vinyl violated violation "
    "violations violence violent viral virgin virginia virtual virtually virtue visa visible vision visit visited visiting visitor visitors visits visual vital vitamin vladimir vocal vocals voice "
    "voices void voltage volume volumes voluntary volunteer volunteers vote voted voter voters votes voting voyage vulnerable wade wage wages wagon waist wait waited waiting wake waking wales "
    "walk walked walker walking walks wall wallace wallet walls walmart walt walter wang wanna want wanted wanting wants ward warehouse warfare warm warming warn warned warner warning warrant "
    "warren warrior warriors wars wash washed washing washington waste wasted wasting watch watched watches watching water waters watson wave waves wayne ways weak weaker weakness wealth wealthy "
    "weapon weapons wear wearing wears weather website websites wedding wednesday weed week weekend weekends weekly weeks weigh weight weights weird welcome welcomed welfare well wells welsh went "
    "were west western westminster whale what whatever whats whatsoever wheat wheel wheelchair wheels when whenever where whereas wherever whether which while whilst whip whistle white whites "
    "whoever whole wholesale whom whore whose wicked wide widely wider widespread widow width wife wifi wikipedia wild wilderness wildlife will william williams willie willing wilson wind window "
    "windows winds wine wing wings winner winners winning wins winston winter wipe wiped wire wireless wisconsin wisdom wise wish wished wishes wishing witch with withdraw withdrawal withdrawn "
    "within without witness witnessed witnesses wives wizard woke wolf wolves woman women wonder wondered wonderful wondering wonders wont wood wooden woods wool word words wore work worked "
    "worker workers workforce working workout workplace works workshop workshops world worlds worldwide worn worried worries worry worrying worse worship worst worth worthy would wound wounded "
    "wounds wrap wrapped wreck wrestling wright wrist write writer writers writes writing writings written wrong wrote xbox yahoo yale yang yankees yard yards yeah year yearly years yelling "
    "yellow yemen yesterday yield yields yoga york yorkshire young younger youngest your youre yours yourself yourselves youth youtube zealand zero zombie zone zones "
).split())   # Dec 22: "jumps" and "security" were taken for new themes


def everyday(w):
    """True for an ordinary English word in any form (jump, jumps, jumped, jumping)."""
    return any(x in EVERYDAY for x in (w, re.sub(r"(s|es|ed|ing|ly)$", "", w), re.sub(r"(d|es|s)$", "", w), re.sub(r"ing$", "e", w), re.sub(r"(ies|ied)$", "y", w)))


def buzz_note(st, title, srcl, now):
    src = (title.rsplit(" - ", 1)[1] if " - " in title else re.sub(r"https?://(www\.)?([^/]+).*", r"\2", srcl)).lower()[:40]
    body = title.rsplit(" - ", 1)[0]
    for w in set(re.findall(r"[a-z][a-z\-]{4,}", body.lower())) - PLAINWORDS - STOP:
        if everyday(w):
            continue
        b = st["buzz"].setdefault(w, dict(t=now, src=[], title=title[:220]))
        if src not in b["src"] and len(b["src"]) < 8:
            b["src"].append(src)


def new_themes(st, now, today):
    """Words that are new to the radar and suddenly on several sites: ask Yahoo which stocks and coins that word is tied to."""
    import yfinance as yf
    for w in [w for w, b in st["buzz"].items() if now - b["t"] > 3 * 3600]:
        st["lex"][w] = st["lex"].get(w, 0) + (1 if len(st["buzz"][w]["src"]) >= 2 else 0); del st["buzz"][w]
    if len(st["lex"]) > 6000:
        st["lex"] = dict(sorted(st["lex"].items(), key=lambda x: -x[1])[:4000])
    hot = sorted((w for w, b in st["buzz"].items() if len(b["src"]) >= BUZZ_SOURCES and st["lex"].get(w, 0) < 3 and w not in st["looked"]
                  and not any(re.search(rx, w) for _, rx, _ in LINKS)), key=lambda w: -len(st["buzz"][w]["src"]))
    st["looked"] = {w: v for w, v in st["looked"].items() if now - v < 12 * 3600}
    # every hot word gets its own entry; the one whose names are really moving is the one that posts
    for w in hot[:6]:
        st["looked"][w] = now
        cnt = {}
        for x in yf.Search(w, max_results=5, news_count=20).news:
            for t in x.get("relatedTickers") or []:
                t = t[:-4] if t.endswith("-USD") else t
                if t in COINSET or (t.isalpha() and t.isupper() and len(t) <= 5):
                    cnt[t] = cnt.get(t, 0) + 1
        ties = [t for t, c in sorted(cnt.items(), key=lambda x: -x[1]) if c >= 2 and t not in ("SPY", "QQQ", "DIA")][:8]
        if ties and not headline_ticks(st["buzz"][w]["title"])[1]:      # a headline with a known topic already has its own names
            print("new theme?", w, ties)
            hl_note(st, st["buzz"][w]["title"], "https://news.google.com/search?q=" + requests.utils.quote(w), st["buzz"][w]["t"], "buzz", now, theme=(f"new topic: {w}", ties))


def hl_card(h, lead, rest, mv, px, now):
    show = lambda t: f"{'📈' if mv[t] > 0 else '📉'} **{t}** {mv[t]:+.1f}% (${px[t]:,.2f})" + (" 👜" if t in HOLDINGS else "")
    since = "Moving today" if h["moved"] else "Moving since the news"
    extra = [(since, "\n".join(show(t) for t in lead[:6]))]
    if rest:
        extra.append((f"Also moving{' (' + h['topic'] + ')' if h['topic'] else ''}", "\n".join(show(t) for t in rest[:6])))
    ups = sum(mv[t] > 0 for t in lead)
    return dict(ticks=lead, title=h["title"], link=h["link"], summ=h.get("sum", ""), src=source_label(h.get("src", "") + " " + h["link"]), when=ago(h["pub"], now), tag="MOVING STOCKS", plain="",
                read=[f"{h['n']} source{'s' if h['n'] > 1 else ''}"], extra=extra, color=GREEN if ups * 2 > len(lead) else RED)


def headline_watch(st, now):
    """Read prices for every name tied to a live headline and post the headlines that are moving something."""
    import yfinance as yf
    st["hl"] = sorted((h for h in st["hl"] if now < h["end"]), key=lambda h: -h["pub"])[:250]
    st["hl_done"] = {k: v for k, v in st["hl_done"].items() if now - v[0] < 12 * 3600}
    names = []
    for h in st["hl"]:
        names += [t for t in h["named"] + h["tied"] if t not in names]
    names = names[:220]
    if not names or (closed_until(now) != now and not any(t in COINSET for t in names)):
        return 0
    ysym = {t: t + "-USD" if t in COINSET else t for t in names}
    d = yf.download(sorted(set(ysym.values()) | {"SPY"}), period="5d", interval="5m", prepost=True, progress=False, auto_adjust=False)["Close"]
    today = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5))).date()
    bars, prev = {}, {}
    for t, y in {**ysym, "SPY": "SPY"}.items():
        if y in d:
            c = d[y].dropna(); loc = c.index.tz_convert("America/New_York")
            bars[t] = [(x.timestamp(), float(v)) for x, v in zip(c.index, c)]
            old = [float(v) for x, v in zip(loc, c) if x.date() < today and (t in COINSET or (x.hour, x.minute) < (16, 0))]
            prev[t] = old[-1] if old else None
    late_own = lambda: own_moves(st, now, bars, prev)
    ready = []
    for h in st["hl"]:
        mv = {t: move_since(bars.get(t, []), h["pub"], prev.get(t), h["moved"], now) for t in h["named"] + h["tied"]}
        hit = judge(h, mv, move_since(bars.get("SPY", []), h["pub"], prev.get("SPY"), h["moved"], now) or 0)
        if hit:
            ready.append((h, *hit, mv))
    # best explanation first: says why it moved, then trusted source, then more sources
    ready.sort(key=lambda r: (not (r[0]["moved"] and re.search(REASON, r[0]["title"].lower())), r[0]["tier"] if r[0]["named"] else 4, -r[0]["n"]))
    posted = 0
    for h, lead, rest, mv in ready:
        # a name already explained is skipped until it moves 5 more points or flips
        lead = [t for t in lead if t not in st["hl_done"] or (mv[t] > 0) != (st["hl_done"][t][1] > 0) or abs(mv[t]) >= abs(st["hl_done"][t][1]) + 5]
        lead = [t for t in lead if t in HOLDINGS or t in COINSET or abs(mv[t]) >= 5]       # Dec 24: 3-4% moves with an unrelated headline were noise
        lead = [t for t in lead if t not in st["hl_done"] or now - st["hl_done"][t][0] > 3600 and abs(mv[t] - st["hl_done"][t][1]) >= 10 or (mv[t] > 0) != (st["hl_done"][t][1] > 0)]
        if not lead:
            continue
        if not any(t in h["named"] for t in lead):     # only the topic matches: needs a trusted or widely shared story, and names not explained yet
            lead = [t for t in lead if t not in st["hl_done"]] if h["tier"] <= 2 or h["n"] >= 3 or h["topic"].startswith("new topic") else []
            if not h["topic"].startswith("new topic"):
                best = [topic_headline(st, x, now) for x in h["topic"].split(" + ")]
                if len(lead) < 2 or h not in best:       # Dec 24: IREN was "explained" by a French data-center deal, AXTI's drop by a SpaceX order
                    continue
        elif not any(t in WATCH or t in COINSET for t in lead) and max(abs(mv[t]) for t in lead) < 6:
            continue                                  # an unwatched stock needs a real move
        first = h.get("first", h["pub"])
        if now - first > NEW_SECS:                    # older story: only names still moving on it right now
            lead = [t for t in lead if still_moving(t, mv[t], bars.get(t, []), now)]
            rest = [t for t in rest if still_moving(t, mv[t], bars.get(t, []), now)]
            if not lead:
                continue
        if h.get("shown") and lead and max(abs(mv[t]) for t in lead) < h["shown"] + 5:
            continue                                  # this headline already had its card
        if lead and now - h["pub"] > 3 * 3600 and max(abs(mv[t]) for t in lead) < 6 and not any(t in HOLDINGS for t in lead):
            continue                                  # old headline, small move
        own = any(t in HOLDINGS for t in lead)
        if posted >= 4 or not lead or (st["hl_n"] >= HL_PER_DAY and not own):
            continue
        lone = h.get("hunt") and not any(t in WATCH for t in lead) and len(lead) + len(rest) < 3
        if lone and (st["hunt_n"] >= HUNT_PER_DAY or max(abs(mv[t]) for t in lead) < HUNT_POST):
            continue
        keep = []
        for t in lead:
            if t in WATCH or t in COINSET or any(t in k.split() for _, _, k in LINKS):
                keep.append(t); continue
            try:
                if (yf.Ticker(t).fast_info["marketCap"] or 0) >= (HUNT_MIN_CAP if h.get("hunt") else HL_MIN_CAP):
                    keep.append(t)
            except Exception:
                pass
        if not keep:
            continue
        card = hl_card(h, keep, rest, mv, {t: b[-1][1] for t, b in bars.items() if b}, now)
        lh = last_hour(bars.get(keep[0], []), now)
        card["fresh"] = "🆕 **NEW**" if now - first <= NEW_SECS else f"🔄 **STILL MOVING** · news first came out {ago(first, now).split(', ')[1]} · {keep[0]} {lh:+.1f}% in the last hour"
        send(card)
        h["shown"] = max(abs(mv[t]) for t in keep)
        posted += 1; st["hunt_n"] += bool(lone); st["hl_n"] += not own and not lone
        for t in keep + rest:
            st["hl_done"][t] = [now, mv[t]]
    late_own()
    return posted


# ------------------------- BIG NEWS BY KIND (Sako, Dec 31: "catch anything so we won't miss") -------------------------
# Before this, a headline was posted at once only if it was a rumor, a priced deal or one of a few themes. Everything else waited for a price move (impossible
# at night) or was thrown away. Now the KIND of event decides. One card per company and kind per 12 hours. Untested as a trading signal: it is a news alert.
BN_PER_DAY, BN_NIGHT, BN_SAME, BN_MIN_CAP = 30, 10, 12 * 3600, 3e8
BN_FRESH, BN_FRESH_NIGHT = 2 * 3600, 10 * 3600          # how old a story may be: 2 hours, or 10 while premarket and after-hours are closed
NOT_SHORT = set("samsung reuters bloomberg nasdaq trump biden china japan korea india israel canada europe france germany brazil mexico russia taiwan california florida "
                "texas arizona nevada alaska hawaii boston chicago houston denver dallas seattle miami atlanta definitive midcap smallcap analog bullish agility renew inflection activate bitcoin leapfrog stablecoin token perpetuals jackpot pharma gemini wearable regal promis armada catapult marti edison leonardo alexandria "
                "norfolk burlington buckle resolute inland pantheon karat alkaline carpenter friedman bentley tudor piper viper largo prelude harmonic lingerie denali frazier fulton hillman thayer newbridge london paris berlin tokyo madrid advent elliott fairfax "
                "berkshire hunter nathan franklin jefferson hamilton madison marathon monarch phoenix trinity mercury apollo saturn jupiter neptune atlas titan orion".split())
# names people use that are not the start of the SEC name, or are ordinary words. Case matters.
ALIAS = [(re.compile(rx), t) for rx, t in ((r"\bArm(?:'s|’s)?(?= (?:Holdings|stock|shares|revenue|CEO|to|raises|cuts))|\bArm['’]s", "ARM"), (r"\bEli Lilly|\bLilly\b", "LLY"), (r"\bJ&J\b|Johnson & Johnson", "JNJ"), (r"\bBristol[- ]Myers", "BMY"),
         (r"\bJPMorgan", "JPM"), (r"\bGoldman\b", "GS"), (r"\bGeneral Motors\b|\bGM\b", "GM"), (r"\bFord\b(?! Foundation)", "F"), (r"\bAT&T\b", "T"), (r"\b3M\b", "MMM"), (r"\bUnitedHealth", "UNH"), (r"\bNovo Nordisk", "NVO"),
         (r"\bFannie(?: Mae)?\b", "FNMA"), (r"\bFreddie(?: Mac)?\b(?! Mercury)", "FMCC"), (r"\bFreeport(?:-McMoRan|['’]s)", "FCX"), (r"\bTrump Media\b", "DJT"), (r"\bCars\.com\b", "CARS"), (r"\bMcDonald['’]?s\b", "MCD"), (r"\bLowe['’]?s\b", "LOW"),
         (r"\bSportsman['’]s Warehouse", "SPWH"), (r"\bMGM Resorts\b", "MGM"), (r"^Target\b(?= (?:names|cuts|raises|CEO|to|shares|stock))", "TGT"), (r"\bRTX\b|\bRaytheon\b", "RTX"), (r"\bBoeing\b", "BA"), (r"\bUnder Armour\b", "UAA"), (r"\bDisney\b", "DIS"),
         (r"\bWalmart\b", "WMT"), (r"\bNike\b", "NKE"), (r"\bPfizer\b", "PFE"), (r"\bMerck\b(?! KGaA)", "MRK"), (r"\bSuper Micro\b|\bSupermicro\b", "SMCI"), (r"\bWarner Bros", "WBD"), (r"\bUPS\b", "UPS"), (r"\bIBM\b", "IBM"), (r"\bAMD\b", "AMD"), (r"\bNRG\b", "NRG"), (r"\bBP\b", "BP"), (r"\bHoneywell\b(?! Aerospace)", "HON"))]
# topics that only matter when a decision or a shock hits them. Kept apart from LINKS so the price watch and the theme board stay fast.
NEWS_TOPICS = [
    ("drugmakers", r"(prescription |branded |imported )*drugs?\b.{0,25}(price|tariff|import)|(tariff|price|dut(y|ies))\w*.{0,30}\b(drugs?|pharma\w*|medicines?)\b|pharmaceuticals?\b|drugmakers|most.favou?red.nation", "LLY PFE MRK BMY ABBV AMGN NVO AZN"),
    ("health insurers", r"medicare advantage|(medicare|medicaid|aca|obamacare).{0,60}(rate|payment|insurer|cut|subsid|plan)\w*|health insurers?", "UNH HUM CVS ELV CNC MOH OSCR ALHC"),
    ("copper", r"\bcopper (mines?|mining|smelters?|output|producers?)\b", "FCX TGB GUNN IE HBM SCCO TECK ERO"),
    ("solar", r"\bsolar\b|polysilicon", "FSLR ENPH SEDG RUN NXT ARRY SHLS CSIQ TE"),
    ("lithium", r"\blithium\b", "ALB SQM LAC SGML SLI LAR"),
    ("lumber / homebuilders", r"\blumber\b|\btimber\b|homebuild\w+|housing (market|supply|plan|emergency|starts)|new homes?\b", "DHI LEN PHM TOL KBH WY LPX UFPI"),
    ("single-family landlords", r"single.family (homes?|rentals?)|institutional (investors?|landlords?|home)", "INVH AMH BX"),
    ("mortgage", r"mortgage (bonds?|rates?|lenders?|securities)|fannie|freddie", "FNMA FMCC RKT UWMC PFSI OPEN"),
    ("carmakers", r"\b(cars?|autos?|automobiles?|automotive|automakers?|vehicles?|auto parts)\b.{0,40}(tariff|dut(y|ies)|import|mandate|credit|emission)\w*|(tariff|dut(y|ies)|import\w*|credit|emission).{0,40}\b(cars?|autos?|automobiles?|automotive|automakers?|vehicles?|auto parts)\b", "GM F STLA TSLA RIVN TM HMC"),
    ("truck makers", r"\b(heavy(-duty)?|semi)[- ]trucks?\b|\btrucks? (and|tariff|import)", "PCAR CMI OSK ALSN"),
    ("drones", r"\bdrones?\b|unmanned air", "RCAT AVAV KTOS ONDS UMAC DPRO"),
    ("robots", r"\brobot(s|ics)?\b(?!axi)|industrial machinery|humanoid", "SYM ROK TER SERV RR PDYN"),
    ("defense", r"defen[sc]e (budget|spending|contractors?|stocks|companies)|golden dome|missile defen[sc]e|weapons (sale|package|makers?)", "LMT NOC RTX GD LHX HII KTOS AVAV"),
    ("card lenders", r"credit[- ]cards?\b", "COF SYF AXP V MA"),
    ("banks", r"\bbanks?\b.{0,30}(fails?|failure|collapse|run\b|seized|capital (rules?|requirements?)|deregulat)|fdic\b.{0,30}(takes|seizes|closes)|(capital rules?|stress tests?).{0,30}\bbanks?\b", "KEY ZION CFG RF FITB WAL JPM BAC"),
    ("gold miners", r"\bgold\b.{0,30}(record|\$\d,\d{3}|surge|plunge|tumble|crash|tariff)|(tariff|record).{0,25}\bgold\b", "NEM B AEM KGC GFI AU HMY"),
    ("silver miners", r"\bsilver\b.{0,30}(record|surge|plunge|tumble|crash|soar|tariff)|(tariff|record).{0,25}\bsilver\b", "PAAS AG HL CDE EXK SVM"),
    ("natural gas / LNG", r"natural gas|\blng\b|arctic blast|gas exports?", "EQT AR EXE RRC LNG VG CRK"),
    ("shipping", r"red sea|houthis?|suez|panama canal|container (rates|ships?)|freight rates|port (strike|fees)|dockworkers|tankers?\b", "ZIM MATX DAC GSL FRO STNG INSW"),
    ("chip metals (AXTI's materials)", r"\bgallium\b|\bgermanium\b|indium phosphide|\bindium\b|\btungsten\b", "AXTI TECK UAMY COHR LITE"),
    ("batteries / storage", r"\bbatter(y|ies)\b.{0,40}(tariff|dut(y|ies)|import|export|storage|investigation|ban|curb)\w*|(tariff|dut(y|ies)|import|export)\w*.{0,40}\bbatter(y|ies)\b|energy storage", "EOSE FLNC TSLA QS SLDP ENVX"),
    ("aircraft", r"\b(aircraft|jet engines?|airplanes?|planes)\b.{0,40}(tariff|dut(y|ies)|import|parts)\w*|(tariff|dut(y|ies)|import)\w*.{0,40}\b(aircraft|jet engines?|airplanes?|planes)\b", "BA GE HWM TDG HEI"),
    ("furniture / cabinets", r"\b(furniture|kitchen cabinets?|vanities)\b.{0,40}(tariff|dut(y|ies)|import)\w*|(tariff|dut(y|ies)|import)\w*.{0,40}\b(furniture|kitchen cabinets?|vanities)\b", "ETD LZB MBC W RH WSM"),
    ("helium / industrial gases", r"\bhelium\b", "LIN APD"),
    ("vaccines / outbreaks", r"bird flu|avian flu|outbreak|pandemic|public health emergency|\bmpox\b|\bebola\b|new (covid )?variant|vaccine (mandate|schedule|panel|recommendation)", "MRNA NVAX BNTX EBS SIGA PFE"),
    ("betting / prediction markets", r"prediction markets?|sports betting|kalshi|polymarket", "DKNG FLUT HOOD PENN CZR"),
    ("student loans", r"student loans?", "SOFI NAVI NNI"),
    ("private prisons", r"private prisons?|immigration detention|detention (centers?|facilit)", "GEO CXW"),
    ("power grid", r"grid emergency|power grid|electricity (prices|auction|demand)|\bpjm\b|\bferc\b", "VST CEG TLN NRG ETN PWR GEV"),
    ("fertilizer", r"\bfertili[sz]er\b|\bpotash\b", "CF MOS NTR IPI"),
    ("crops / biofuel", r"\bsoybeans?\b|biofuel|ethanol|renewable fuel", "ADM BG CTVA DE"),
    ("retailers and importers", r"(strikes? down|struck down|refund|overturn|exempt)\w*.{0,40}tariffs?|global tariffs?|reciprocal tariffs?|tariffs? on (all|every|most) ", "NKE TGT DLTR FIVE W RH LULU BBY"),
    ("tobacco / vapes", r"\bmenthol\b|\bvapes?\b|e-cigarettes?|nicotine (cap|limit|pouch)", "MO PM BTI TPB"),
    ("oil", r"\bopec|hormuz|(iran|israel).{0,40}(cease ?fire|strikes?|truce|attack)|oil (facility|field|tanker|sanction)s?|refiner(y|ies)|petroleum reserve", "XOM CVX OXY CNQ SU DAL UAL")]
# who decides, and what counts as deciding or announcing (a plain "calls for" by the president moved card lenders, so talk by HIM counts too)
BN_POWER = r"\btrump\b|white house|supreme court|appeals court|\bcourt\b|\bjudge\b|congress|\bsenate\b|\bhouse (votes|passes|approves)|commerce (dep|sec)\w*|treasury|\bbessent\b|\blutnick\b|pentagon|\bfda\b|\bdea\b|\bftc\b|\bfcc\b|\bferc\b|\bepa\b|\bcms\b|medicare|medicaid|\bchina\b|beijing|\bindonesia\b|\bcongo\b|\bchile\b|\brussia\b|\biran\b|\beu\b|\bopec\b|\bopec\+|\bus\b(?= (bans|imposes|to|halts|lifts|orders|launches|strikes|approves))|\bwho\b(?= declares)"
BN_ACT = (r"\b(impos(es?|ed)|orders(?! (from|for|worth|that|under|on hold))|ordered|sign(s|ed)|bans|banned|halts?|halted|lift(s|ed)|cuts|cutting|caps|directs?|directed|strikes? down|struck down|blocks?|blocked|upholds?|rules (that|against|for|in|on|\w+ (is|are|can|must))|ruled|approv(es?|ed)|rejects?|rejected|declares?|declared|propos(es?|ed)|"
          r"calls? for|closes?|closed|agree[ds]?|passes|passed|suspends?|suspended|restricts?|curbs (exports?|imports?|sales|shipments)|exempts?|reclassif\w+|seiz(es|ed)|launch(es|ed) (strikes?|attacks?|(an? )?(\w+ )?(probe|investigation|war))|sets|extends|extended|(?<!-)ends|ended|scraps|(says|said) (he|it|the us|us) (will|to|would)|to (impose|ban|buy|cut|end|block|raise|take(?! effect)))\b")
BN_SHOCK = r"\b(explosion|fire at|shuts?|shut down|halts?|halted|strike at|workers strike|strike hits|mudslide|accident|outage|force majeure|suspends?|attack(s|ed)?|disrupt\w*|closes?|closed|fails?|collapses?|hits? (a )?(new )?(all-time |record )(high|low)?|hits? record|surges?|soars?|plunges?|crash(es)?|tumbles?|output cut)\b"
BN_NOT = (r"price target|\b(up|down)graded\b|\bdowngrades?\b|\bupgrades\b(?! (its|to|network))|analysts?\b|initiat\w+ (at|coverage)|\brating\b|here.s (why|what|how)|^(why|how|what|should|is|are|can|will|does|where|when|who (is|are)|which)\b|\?$|stocks? to (buy|watch|own)|in 20[34]\d|years? ago|history of|opinion|explained|explainer|"
          r"^forget\b|the 10-point|key facts|week in review|daily digest|newsletter|;|#\d|history says|price i.d pay|derailed|senators? (want|push|urge)|pushes\b.{0,20}\bban|trump accounts|funds? needs? to buy|(could|did|do|does|can) not recall|"
          r"preview|ahead of|what to (know|expect)|\bq&a\b|podcast|webinar|sponsor|charit|foundation\b|scholarship|law (firm|offices)|shareholders? (alert|rights)|class action|deadline|investors? (who|with) loss|market (size|to reach|report|update)|closing bell|stocks making|biggest (stock )?mov|"
          r"\b(films?|movie|album|nfl|nba|mlb|nhl|world cup|soccer|football|baseball|basketball|celebrity|actor|actress|singer)\b")
# (kind, label, words, plain sentence, wire release is enough, color)
KINDS = [
    ("bust", "BANKRUPTCY", r"files? for (chapter 11|bankruptcy)|chapter 11 (filing|bankruptcy|protection)|bankruptcy protection|going out of business", "The company says it can't pay its debts. Shareholders usually get little or nothing.", True, RED),
    ("halt", "PRODUCT HALT", r"clinical hold|market withdrawal|withdraws? .{0,30}(drug|product)|\bgrounds?\b.{0,40}(fleet|jets|falcon|737|flights)", "A product or fleet has been stopped.", True, RED),
    ("fda", "FDA DECISION", r"\bfda\b.{0,60}\b(approv\w+|clear(s|ed|ance)|reject\w*|declin\w+|refus\w+|warn\w*|safety review|complete response|breakthrough|priority review|panel|votes?)\b|complete response letter|\b(receives?|wins?|gets?|granted|secures?)\b.{0,40}\bfda\b.{0,30}(approval|clearance|breakthrough)", "The US drug regulator made a decision. For small drug companies this can be most of what the stock is worth.", True, PURPLE),
    ("trial", "TRIAL RESULT", r"(phase (2b?|3|ii|iii|2/3)|late.stage|pivotal|mid.stage)\b.{0,80}\b(met|meets?|did not meet|misse[ds]|fail(s|ed)?|positive|succe(eds|ss\w*)|topline|top-line|halt\w*|stops?|discontinu\w+)\b|(positive|negative) top-?line|(did not|fail(s|ed)? to) meet (its |the )?(primary|main)", "A drug trial has results. These can move a small drug stock by half in a day, either way.", True, PURPLE),
    ("deal", "BUYOUT", r"\bto be (acquired|bought|taken private)|agree[sd]? to (be )?(acquire[d]?|bought|buy)|\bto (acquire|buy)\b(?!.{0,45}\b(shares|back|stock|chips?|the dip|gpus?|bitcoin|airwaves|homes|bonds|power|servers)\b)|\bacquires\b(?!.{0,45}\b(chips?|gpus?|shares|bitcoin|land|property)\b)|takeover (bid|offer)|buyout (offer|deal|bid)|merger agreement|hostile (bid|offer)|rejects? .{0,30}(bid|offer)|all-(cash|stock) deal", "One company is buying another. The company being bought usually jumps to near the offer price at once, so check the price per share.", False, GREEN),
    ("stake", "BIG STAKE", r"\b(takes?|took|buys?|bought|boosts?|raises?|builds?|discloses?|reveals?|acquires?|to take|taking|gets?)\b.{0,45}\bstake\b|invests? \$?[\d.]+ ?(billion|million|bn|m)\b.{0,20}\bin\b", "A government, big company or well-known investor is buying in. Smaller companies tend to react the most.", False, GREEN),
    ("short", "SHORT SELLER REPORT", r"short[- ]?seller|short report|(hindenburg|muddy waters|citron|hunterbrook|fuzzy ?panda|gotham city|culper|spruce point|wolfpack|kerrisdale|viceroy|grizzly|iceberg) (research|capital|report|says|alleges|accuses)", "A firm that profits if the stock falls has accused it of something. Not proven. These often drop fast and sometimes bounce back.", False, RED),
    ("index", "INDEX CHANGE", r"\b(to|will|set to) (join|be added to|enter|replace)\b.{0,40}(s&p|nasdaq-?100|dow jones|russell|midcap)|added to (the )?(s&p|nasdaq-?100|dow)|join(s|ing) (the )?(s&p|nasdaq-?100|dow)|(removed|dropped) from (the )?(s&p|nasdaq-?100|dow)", "Index funds have to buy or sell the stock when this takes effect.", False, GREEN),
    ("guide", "FORECAST CHANGED", r"\b(cuts?|slash(es)?|lowers?|withdraws?|pulls?|raises?|lifts?|boosts?|hikes?|trims?)\b.{0,50}\b(guidance|forecasts?|outlook|profit view|revenue view|sales target)\b|profit warning|warns? (of|on) .{0,30}(profit|sales|revenue|earnings)", "The company changed what it expects to earn or sell. This often matters more than the last quarter's results.", False, ORANGE),
    ("ceo", "CEO CHANGE", r"\b(ceo|chief executive)\b.{0,50}\b(steps? down|stepping down|resign\w*|oust\w*|fired|quits?|exits?|depart\w*|dies|dead|retir\w+|replaced|to leave|return(s|ing)?)\b|\b(names?|appoints?|hires?)\b.{0,40}\b(new )?(ceo|chief executive)\b|(ousts?|fires?|replaces?) .{0,20}(ceo|chief executive)", "The person running the company is changing.", False, ORANGE),
    ("probe", "INVESTIGATION", r"\b(opens?|launch(es)?|begins?|faces?|widens?|under)\b.{0,50}\b(probe|investigation|inquiry)\b|\b(doj|justice department|ftc|sec|eu|china|regulators?|states?|attorney general)\b.{0,20}\b(sues?|charges?|fines?|investigat\w+|probes?)\b|\bfined\b|\bantitrust (suit|lawsuit|case|probe)|\bindict\w+", "Regulators or prosecutors are going after the company. The size of a possible fine is usually unknown at first.", False, RED),
    ("court", "COURT DECISION", r"\b(court|judge|jury|justices)\b.{0,70}\b(rul(es|ed|ing)|strikes? down|struck|blocks?|orders?|sides? with|upholds?|overturns?|toss(es)?|dismiss(es|ed)?|awards?|finds?|shield(s|ed)?|clears?|reject\w*)\b|\bwins? (appeal|case|ruling|lawsuit|trial)|\bloses? (appeal|case|ruling|lawsuit)", "A court made a decision that touches the company.", False, ORANGE),
    ("settle", "SETTLEMENT", r"\bto pay\b.{0,40}\b(settle|fine|penalty)|\b(settles?|settlement|to settle)\b.{0,60}(\$|claims|lawsuit|case|suit|probe)|\$[\d.]+ ?(billion|million).{0,30}settlement", "The company is paying to end a legal fight. Check the size against the company's value.", False, ORANGE),
    ("spin", "BREAKUP", r"\bspin(-|s)? ?off\b|\bto (split|break) (up|into)|\bbreakup\b|separat\w+ into (two|three)|exploring (a )?sale|strategic (review|alternatives)", "The company plans to split up or sell itself or a part.", False, GREEN),
    ("cyber", "HACK OR OUTAGE", r"hit by (a )?(cyber ?attack|ransomware|hack)|\b(cyber ?attack|ransomware|data breach|hack)\b.{0,30}\b(at|on|hits?|disrupts?|shuts?)\b|\boutage\b|\bbreach(ed)?\b.{0,20}(data|systems|customers)", "Systems are down or data was stolen.", False, RED),
    ("safety", "RECALL OR ACCIDENT", r"\brecalls?\b.{0,40}\b(vehicles|cars|trucks|suvs|products?|units|million|\d[\d,]+)|\bexplosion\b|\bplant (fire|shutdown)|\bfire (at|shuts)|\bcrash(es)?\b.{0,20}(jet|plane|737|787)|halts? (production|operations|sales|shipments)|mudslide|force majeure|workers (strike|walk out)|strike (at|hits)", "Something broke or stopped. The question is how much of the business is affected and for how long.", False, RED),
    ("medicare", "PAYMENT RATE", r"\b(cms|medicare|medicaid)\b.{0,60}\b(increas\w+|rais\w+|cuts?|rates?|coverage|covers?|pay(s|ment)?)\b", "The government changed what it pays for this company's product or service.", True, PURPLE),
    ("contract", "BIG ORDER", r"\b(wins?|won|lands?|secures?|signs?|signed|awarded|inks?|strikes?)\b.{0,60}\b(contract|order|deal|agreement|pact|award)\b", "A new customer or a big order. Check its size against the company's yearly sales.", False, GREEN),
    ("trump", "TRUMP NAMES A COMPANY", r"\btrump\b(?! accounts| media)(\W+\w+){0,4}\W+(praises?|touts?|slams?|attacks?|threatens?|calls?|demands?|backs?|blasts?|says?|wants?|orders?|urges?)\b", "The president named the company. The jump or drop is often fast and can reverse the same day.", False, ORANGE)]
BN_MACRO = [("Fed decision", r"\b(fed|federal reserve|fomc)\b.{0,40}\b(cuts?|raises?|hikes?|holds?|leaves?|pauses?|keeps?)\b.{0,30}\b(rates?|steady|unchanged)|federal reserve issues fomc statement|emergency (rate|fed)"),
            ("inflation report", r"\b(cpi|pce|inflation|consumer prices)\b.{0,60}\b(rose|rises?|fell|falls?|cools?|eases?|accelerat\w+|slows?|jumps?|climbs?|hotter|unexpectedly)\b.{0,60}\b(expected|forecasts?|estimates?|january|february|march|april|may|june|july|august|september|october|november|december)\b"),
            ("jobs report", r"\b(payrolls|jobs report|economy (added|lost|adds|loses)|unemployment rate)\b.{0,60}\b(rose|rises?|fell|falls?|added|lost|adds|loses|unexpectedly|jumps?|\d+,\d{3})\b")]


# ------------------------- HIS SETUPS (Sako, Dec 31: "tailor it for those too"). The news that would set off the names he follows, and which way -------------------------
# (what happened, words that must match, words that cancel it, helped, hurt, one plain sentence). Smallest and most direct first: his Dec 25 study found the big
# winners were tiny, beaten down and closest to the news. From past chats, STATE and the RUNBOOK; not a tested signal.
MINE = set("TGB CRML MP USAR UAMY WOLF XRX KODK BB BATL TPET INDO CBRS ASTS FLY OKLO SYM LEU FRMI TZOO RFIL MRAM LINC UTI DMRC IDN AUID LAES ARQQ BTQ CYPH MU S.TO SHERF MITK VKTX".split())
SPARKS = [
    ("US-Iran deal", r"\biran\w*\b.{0,70}\b(deal|agreement|cease ?fire|truce|accord)\b|\b(deal|agreement|cease ?fire|truce|accord)\b.{0,40}\biran\b|hormuz.{0,30}(reopen\w*|opens)", r"\b(no|without|rejects?|rejected|refus\w+|collapse[sd]?|breaks?|broke|violat\w+|unlikely|doubts?|end of|over)\b",
     "TZOO JBLU ULCC AAL", "TPET BATL INDO CNQ SU", "Oil should fall. That helps travel and airlines and hurts small oil stocks."),
    ("Iran escalation", r"\b(us|u\.s\.|trump|israel\w*|american)\b.{0,50}\b(strikes?|struck|bombs?|bombed|attacks?|attacked)\b.{0,40}\biran\w*|\biran\w*\b.{0,50}\b(closes?|blocks?|mines|seizes?|attacks?|strikes?|fires?)\b.{0,40}\b(hormuz|tankers?|ships?|gulf|israel|us base|bases)\b", r"\b(deal|cease ?fire|truce|talks|film|years? ago|anniversary|end(s|ed)?)\b",
     "TPET BATL INDO CNQ XOM", "TZOO JBLU ULCC AAL", "Oil should jump. Small oil stocks spike first and usually give it back the same day."),
    ("Cuba opening", r"\bcuba\w*\b.{0,70}\b(deal|sanctions? (relief|lifted|eased)|transition|reopen\w*|embargo (lifted|ends?)|licen[cs]e|new government)\b|\b(lifts?|eases?|ends?)\b.{0,30}\b(cuba\w*)\b.{0,20}(sanctions?|embargo)?", r"\bmark cuban\b|\b(no|rejects?|refus\w+)\b",
     "SHERF S.TO NCLH CCL RCL", "", "Sherritt has a nickel mine there. Cruise lines are the slower second step."),
    ("quantum-safe push", r"\b(nsa|cisa|nist|white house|pentagon|congress|trump|treasury|jpmorgan|federal)\b.{0,70}\b(post-quantum|quantum[- ](safe|resistant|proof)|pqc)\b|\b(breaks?|cracks?|broke|cracked)\b.{0,40}\b(rsa|encryption|bitcoin|elliptic)\b|quantum\b.{0,40}\b(breaks?|cracks?)\b.{0,30}\b(encryption|rsa)", r"\b(could|may|might|someday|myth|won.t)\b.{0,30}\bbreak",
     "LAES ARQQ BTQ AUID", "", "The tiny security names ran hardest on the last government quantum order (Dec 2). They also sell shares into spikes."),
    ("Zcash vote or upgrade", r"\b(zcash|zec)\b.{0,60}\b(vote|approv\w+|activat\w+|upgrade|etf|passes|passed|listing)\b", r"price (prediction|forecast)|\bcould\b", "CYPH ARQQ LAES", "", "CYPH holds Zcash, so it follows the coin. The vote is due Jan 12."),
    ("AI labels law", r"\b(deepfakes?|content provenance|watermark\w*|ai (labels?|labell?ing))\b.{0,70}\b(law|bill|act|rule|mandate|requires?|signs?|signed|passes|passed|order|takes effect)\b|\b(law|bill|signs?|requires?|mandates?)\b.{0,50}\b(deepfakes?|provenance|watermark\w*)\b", r"\b(blocks?|blocked|strikes? down|delays?|vetoe?[sd]?)\b", "DMRC LAES", "", "Digimarc is the closest small company to AI labels. It has also been selling shares."),
    ("age or ID check law", r"\b(age[- ]verification|age checks?|digital id|id verification|identity verification)\b.{0,70}\b(law|bill|act|rule|mandate|requires?|court|signs?|signed|passes|passed|upholds?|takes effect|contract)\b|\b(law|bill|court|upholds?|requires?|mandates?)\b.{0,50}\b(age[- ]verification|age checks?|digital id)\b", r"\b(blocks?|blocked|strikes? down|struck down|delays?|vetoe?[sd]?)\b", "IDN MITK YOU", "", "These companies sell the checks the law asks for."),
    ("trade school funding", r"\b(trade schools?|vocational|skilled trades|workforce training|pell grants?|title iv|apprentice\w*)\b.{0,70}\b(funding|billion|million|law|bill|order|signs?|signed|expands?|passes|passed|rule)\b|\b(congress|senate|house|trump|education department)\b.{0,60}\b(trade schools?|pell grants?|skilled trades|workforce training)\b", r"\b(cuts?|slash\w*|blocks?|ends?)\b", "LINC UTI", "", "More student aid or funding means more students for both."),
    ("cyberattack on records", r"\b(cyber ?attack|ransomware|hack\w*)\b.{0,80}\b(paper|printing|offline|print(ed|s)? records?|backups?)\b|\b(paper|offline|printed) (records?|backups?)\b.{0,60}\b(cyber ?attack|hack\w*|ransomware|ai)\b", r"\bnewspaper|white paper", "XRX KODK PBI IRM", "", "This is the paper-backup idea that ran XRX. XRX has a lot of debt and may sell shares."),
    ("memory prices", r"\b(dram|hbm|nand|memory( chips?)?)\b.{0,50}\b(prices?|shortage|supply)\b.{0,40}\b(rise|rises|jump|jumps|surge|surges|soar|hike|hikes|raise|raises|tight\w*|shortage|fall|falls|drop|drops|slump|cut|cuts)\b|\b(samsung|sk hynix|micron)\b.{0,50}\b(raises?|hikes?|cuts?)\b.{0,30}\b(prices?|output|production)\b", r"\b(laptops?|phones?|consoles?|pcs?) prices?\b", "MU MRAM SNDK", "", "Higher memory prices help Micron, lower prices hurt it. Check which way this goes."),
    ("nuclear order", r"\b(trump|white house|congress|pentagon)\b.{0,30}\b(signs?|orders?|passes)\b.{0,60}\b(uranium|reactors?|nuclear (power|plants?|energy|fuel))\b|\b(trump|white house|doe|energy department|nrc|pentagon|army|air force)\b.{0,70}\b(nuclear|reactors?|uranium|enrich\w*)\b.{0,50}\b(order|orders|signs?|signed|award\w*|approv\w+|contract|licen[cs]e|billion|million|selects?|bans?)\b|\b(nrc|doe|pentagon)\b.{0,20}\b(approv\w+|selects?|awards?)\b.{0,50}\b(reactors?|uranium|nuclear)\b", r"\b(iran\w*|north korea|weapons?|warheads?|missiles?|test(s|ing)?|russia\w*.{0,20}strike)\b", "OKLO LEU SMR NNE", "", "Government money or approvals move the small nuclear names most."),
    ("satellite-to-phone", r"\b(fcc|at&t|verizon|t-mobile|pentagon|space force)\b.{0,70}\b(direct[- ]to[- ](cell|device|phone)|satellite[- ]to[- ]phone|ast spacemobile|spectrum.{0,20}satellite)\b", r"\b(lawsuit|sues?)\b", "ASTS GSAT", "", "ASTS moves most when a carrier or the FCC names it.")]


def spark(title):
    """(name, helped, hurt, sentence, is it only talk) when a headline is the kind of news his setups wait for."""
    low = outlet_off(title).lower()
    for name, rx, stop, good, bad, why in SPARKS:
        if re.search(rx, low) and not re.search(stop, low):
            return name, good.split(), bad.split(), why, bool(re.search(GR_TALK, low))
    return None


def find_names(title):
    """Companies in a headline, also by short name ("Gilead", "Freddie Mac"). Used only together with a kind of event, so a loose match can't post by itself."""
    t = outlet_off(title)
    out = [x for rx, x in ALIAS if rx.search(t)]
    out += [x for x in headline_ticks(title)[0] if x not in out and x not in COINSET]
    for w in re.findall(r"\b[A-Z][A-Za-z]{4,}\b", t):
        x = SHORT2T.get(w.lower())
        if x and x not in out:
            out.append(x)
    return out[:4]


def news_topic(title):
    """(topic, tickers) for a decision or a shock: the usual themes first, then the topics that only matter on such a day."""
    low = outlet_off(title).lower()
    for n, rx, k in LINKS + NEWS_TOPICS:
        if n not in ("financial data", "design / 3D", "legal", "tax / accounting", "education", "travel", "business software", "drug discovery") and re.search(rx, low):
            return n, k.split()
    return None


def big_news(title, summary="", src=""):
    """What kind of market-moving event is this headline? {kind, label, ticks, topic, plain, wire, color}, or None."""
    t = outlet_off(title); low = t.lower().strip()
    if foreign(title) or re.search(JUNK.replace(r"|tokens\b", "").replace("|recalls|", "|" if re.search(r"recalls? .{0,30}(vehicles|cars|trucks|products?|units|million|\d)", low) else "|recalls|"), title.lower().strip()) or re.search(BN_NOT, low) or re.search(LISTY, low) or "reddit" in src or "sec.gov" in src:
        return None
    sp = spark(title)
    if sp:
        name, good, bad, why, talk = sp
        return dict(kind="spark", label="YOUR SETUP" + (", ONLY TALK" if talk else ""), ticks=good[:9], hurt=bad, topic=name, wire=False, color=ORANGE if talk else GREEN, plain=why)
    for label, rx in BN_MACRO:
        if re.search(rx, low) and not re.search(r"\b(could|may|might|expected to|set to|likely|bets?|odds|traders|official|governor|president [a-z]+ says|should|will)\b", low):
            return dict(kind="macro", label=label.upper(), ticks=["SPY", "QQQ", "IWM"], topic=label, plain="This moves the whole market, not one stock. The first reaction often flips within the hour.", wire=True, color=BLUE)
    power, act = re.search(BN_POWER, low), re.search(BN_ACT, low)
    topic = news_topic(title)
    names = find_names(title)
    # a decision by a government, or a supply shock, for a whole group
    talk = re.search(r"\b(weighs?|considers?|mulls?|may|might|could|sources say|reportedly|expected to|urged? to|asks?|debates?)\b", low)
    if topic and not talk and not re.search(r"\b(wins?|won|awarded|lands|secures)\b", low) and ((power and act) or (re.search(BN_SHOCK, low) and topic[0] in ("copper", "lithium", "oil", "natural gas / LNG", "nuclear", "gold miners", "silver miners", "shipping", "chip metals (AXTI's materials)", "steel / aluminum", "rare earths", "banks", "memory chips"))):
        own = [x for x in names if x not in topic[1]][:2] if not (power and re.search(r"\btrump|white house|court|congress|china|opec|iran\b", power.group(0))) or topic[0] == "mortgage" else []
        return dict(kind="topic", label="DECISION" if power and act else "SUPPLY SHOCK", ticks=list(dict.fromkeys(own + topic[1]))[:9], topic=topic[0], wire=False, color=PURPLE if power and act else ORANGE,
                    plain=f"{'A government or court decision' if power and act else 'A supply problem or a sharp price move'} that touches **{topic[0]}** stocks. The list is the whole group: check who really gains or loses.")
    if topic and talk and power and re.search(GR_LIMIT, low) and any(re.search(rx, low) for rx, _ in SELLS):
        return dict(kind="talk", label="POLICY TALK", ticks=topic[1][:9], topic=topic[0], wire=False, color=ORANGE,
                    plain=f"A government is only talking about this so far. It touches **{topic[0]}** stocks. They can run on talk alone and drop just as fast if it doesn't happen.")
    if not names:
        return None
    for kind, label, rx, plain, wire, color in KINDS:
        m = re.search(rx, low)
        if not m or (kind == "probe" and re.search(r"\b(not|no longer|denies|denied|dropp?(s|ed)|discontinued|ends?|closed|cleared)\b", low)) or (kind == "ceo" and "chair of the board" in low):
            continue
        if kind in ("guide", "cyber", "bust", "index", "spin", "contract", "trial", "settle", "ceo"):      # the company has to be the one doing it, not a name later in the sentence
            who = find_names(t[:m.end() + 12])
            if not who:
                continue
            names = who
        if kind == "deal":                            # "X acquires Y, expands into Apple Ads" is not about Apple
            names = find_names(t[:m.end()] + re.split(r"[,;:]", t[m.end():])[0])
            if not names:
                continue
        if talk and kind in ("deal", "stake", "contract", "court") and not re.search(r"sources say|reportedly", low):
            continue
        if kind == "contract" and money_value(MONEY.search(title)) < 1e8 and not re.search(r"nvidia|openai|anthropic|microsoft|google|amazon|\bmeta\b|apple|spacex|tesla|hyperscaler|data cent|nuclear|pentagon|\barmy\b|\bnavy\b|air force", low):
            continue
        if kind == "trump" and not re.search(r"\btrump\b", low[:low.find(m.group(0)) + 6]):
            continue
        return dict(kind=kind, label=label, ticks=names, topic="", plain=plain, wire=wire, color=color)
    return None


def big_note(st, title, summary, link, url, pub, now):
    """Remember a headline that is big news, and count the sites that carry it."""
    b = big_news(title, summary, url)
    if not b:
        return
    srcl = f"{url} {title.rsplit(' - ', 1)[-1] if ' - ' in title else ''}".lower()
    tier = 1 if re.search(TIER1, srcl) else 2 if re.search(TIER2, srcl) else 3
    wire = source_label(srcl).startswith("📄")
    if wire and not b["wire"] and b["kind"] not in ("deal", "contract", "guide", "ceo", "spin", "settle", "index"):
        return
    if b["kind"] == "deal" and re.search(r"\btalks\b|\bnears\b|nearing|sources|people familiar|reportedly|explor\w+|considers?|weighs?|interest in|approach(es|ed)?", title.lower()):
        b.update(kind="dealtalk", label="BUYOUT TALK", plain="A buyout is being talked about, not signed. If it falls apart the stock usually gives the jump back.", color=ORANGE)
    if b["kind"] not in ("deal", "topic", "talk", "macro", "spark"):       # for these two an earlier rumor must not make the real thing look old
        pub = first_out(st, title, pub, now)
    if b["kind"] == "spark" and re.search(GR_TALK, title.lower()):
        b["topic"] += " (talk)"                        # talk first must not use up the card for the real thing
    key = (b["topic"] + (" (eased)" if re.search(EASE, title.lower()) else "")) if b["topic"] else b["ticks"][0]
    site = outlet(title, srcl) if "outlet" in globals() else srcl
    for x in st["bn"]:
        if x["kind"] == b["kind"] and (x["sent"] or now - x["t"] < 3 * 3600) and (x["key"] == key or (not b["topic"] and set(x["ticks"]) & set(b["ticks"]) and same_story(words(title), set(x["w"]), (key,), (x["key"],)))):
            if site not in x["sites"]:
                x["sites"].append(site)
            x["pub"] = min(x["pub"], pub)
            if tier < x["tier"] and not x["sent"]:
                x.update(tier=tier, title=outlet_off(title)[:220], link=link, src=srcl[:160], sum=summary[:2000])
            return
    st["bn"].append(dict(kind=b["kind"], key=key, ticks=b["ticks"], topic=b["topic"], label=b["label"], hurt=b.get("hurt", []), plain=b["plain"], color=b["color"], w=sorted(words(title)), title=outlet_off(title)[:220], link=link, src=srcl[:160],
                         sum=summary[:2000], tier=tier, wire=wire, sites=[site], pub=pub, t=now, sent=0))


BN_RANK = {"spark": 9, "talk": 8, "dealtalk": 8, "topic": 9, "macro": 9, "deal": 8, "fda": 8, "bust": 8, "stake": 7, "trial": 7, "short": 7, "index": 6, "guide": 6, "court": 6, "trump": 6, "ceo": 5, "probe": 5, "halt": 5, "medicare": 5, "spin": 5, "safety": 4, "cyber": 4, "settle": 4, "contract": 4}


# ------------------------- GRADE (Sako, Dec 31: "make it obvious when an alert is really good or almost") -------------------------
# Four yes/no checks, taken from what made TGB work on the copper tariff: official, a company that sells the thing TODAY, small enough to move, still early.
# It grades the NEWS. It is picked from two winners (TGB, CRML) and untested, so the card says so. nightly.py scores each grade on its own.
GR_SMALL, GR_MIN, GR_MOVED, GR_AGE = 1e10, 1e8, 10.0, 3600
SELLS = [(rx, k.split()) for rx, k in (           # who already sells it, so a tariff or an export ban reaches them now. Projects years away are left out (IE, HBM, CRML)
    (r"\bcopper\b", "TGB FCX"), (r"rare[ -]earths?|\bmagnets?\b", "MP UUUU"), (r"\bantimony\b", "UAMY"), (r"\btungsten\b", "ALM"), (r"\blithium\b", "ALB SGML"), (r"\buranium\b", "UUUU UEC URG LEU CCJ"),
    (r"\bsteel\b", "CLF NUE STLD"), (r"\balumini?um\b", "CENX KALU AA"), (r"\bsolar\b|polysilicon", "TE FSLR"), (r"\bdrones?\b|unmanned air", "UMAC RCAT ONDS AVAV"), (r"\bbatter(y|ies)\b|energy storage", "EOSE FLNC"),
    (r"\blumber\b|\btimber\b", "UFPI WY"), (r"\bfurniture\b|\bcabinets?\b", "MBC ETD LZB"), (r"\btrucks?\b", "PCAR"))]
GR_TALK = r"\b(weighs?|weighing|considers?|considering|mulls?|may|might|could|sources|reportedly|people familiar|threatens?|talks|plans? to|expected to|looks? at|eyes|proposes?|reports? of|possibl[ey]|potential(ly)?(?! (value|\$))|rumou?r\w*)\b"      # Dec 31: "report of possible fresh US strikes on Iran" passed as official
# the headline itself says the price already ran ("Oil prices surge 6% on ..."), so the first move is gone. "raises prices 30%" is the news, not a reaction
GR_RAN = r"\b(surg|jump|soar|spik|rall|skyrocket|climb|gain|plung|tumbl|slump|sink|crash)\w*\b.{0,20}?\b([3-9]|\d\d+)(\.\d+)?\s?(%|percent)"
GR_LIMIT = r"\btariffs?\b|\bdut(y|ies)\b|\bimports?\b|\bexports?\b|export controls?|section 232|\bquotas?\b|price floors?|\bshipments\b"
GR_CUT = r"\b(halts?|suspends?|blocks?|stops?|bans?|curbs?|restricts?|limits?|cuts?|ends?)\W+(\w+\W+){0,5}?(exports?|imports?|shipments)\b(?!\W+(bans?|curbs?|controls?|limits?|restrictions?|tariffs?|dut))"


def off_high(t):
    """% below the 1-year high, 0 if unknown. His study: nearly all big winners were 40-90% below it (so were many losers)."""
    try:
        import yfinance as yf
        f = yf.Ticker(t).fast_info
        return max(0.0, 100 * (1 - f["lastPrice"] / f["yearHigh"]))
    except Exception:
        return 0.0


# Dec 31, first live false alarm: "50% tariffs on Canadian auto and steel goods set to take effect Jan. 1" got 4 of 4, but Trump announced it on Aug 24.
# A start date, a deadline or a reminder is not a new decision, unless the headline also says someone just decided something.
GR_OLD = r"\b(set|due|scheduled|about|poised|expected|slated) to (take effect|begin|start|kick in|rise|hit|go into)|\b(takes?|taking|took|go(es)?|going|went|comes?|coming) (in)?(to )?(effect|force)\b|\bkicks? in\b|\bdeadline\b|\blooms?\b|\bnears\b|\bstarts? (today|tomorrow|this week|next week|(on )?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*)|what (changes|to know)|\bas\b.{0,40}\b(tariffs?|dut(y|ies)) (begin|start|loom)"
GR_NEW = r"\b(signs?|signed|imposes?|imposed|announces?|announced|orders?|ordered|bans|banned|unveils?|declares?|approves?|approved|raises|raised|doubles|doubled|lifts|lifted|halts|halted|launches)\b"


def old_decision(title):
    low = title.lower()
    return bool(re.search(GR_OLD, low)) and not re.search(GR_NEW, low)


def move_after(t, pub, now):
    """% move of a stock since the last price before the news, or None when nothing trades."""
    import yfinance as yf
    c = yf.download(t, period="5d", interval="5m", prepost=True, progress=False, auto_adjust=False)["Close"]
    c = (c[t] if t in getattr(c, "columns", []) else c).dropna()
    if not len(c) or now - c.index[-1].timestamp() > 1800:
        return None
    old = [float(v) for x, v in zip(c.index, c) if x.timestamp() + 300 <= pub]
    return 100 * (float(c.iloc[-1]) / old[-1] - 1) if old else None


def grade(card, now):
    """Adds the banner, the four checks and the names to look at first. Cards without a clear winner get no grade at all."""
    g = card.get("g")
    if not g:
        return card
    low = g["title"].lower(); kind = g["kind"]
    if old_decision(low) and not g.get("gov"):
        return dict(card, read=["Not a new decision: this is the start date or deadline of something announced earlier"] + card.get("read", []))
    talk, hurt = bool(re.search(GR_TALK, low)), False
    if kind in ("topic", "talk"):
        lead = next((k for rx, k in SELLS if re.search(rx, low)), [])
        if "canad" in low and "CLF" in lead:
            lead = [t for t in lead if t != "CLF"]     # it owns the Canadian mills of Stelco, so a tariff on Canada also hurts it
        if not lead or not (re.search(GR_LIMIT, low) or g.get("gov")):
            return card
        hurt = bool(re.search(EASE, low)) and not re.search(GR_CUT, low)
        direct, why = True, f"{', '.join(lead[:3])} already sell{'s' if len(lead) == 1 else ''} it"
    elif kind == "spark":
        lead, direct = g["lead"][:4], True
        why = f"this is the news {', '.join(lead[:2])} {'was' if len(lead) == 1 else 'were'} waiting for"
    elif kind in ("stake", "contract", "fda", "trial"):
        lead = [t for t in card["ticks"] if t not in ("NVDA", "GOOG", "GOOGL", "MSFT", "AMZN", "META", "AAPL")] or card["ticks"]
        if re.search(r"reject|complete response|refus|declin|warn|did not|fail|miss|halt|stop|discontinu|negative|clinical hold|sells?\b|cuts? .{0,20}stake", low):
            return card
        lead, amt = lead[:1], money_value(MONEY.search(g["title"]))
        cap = cap_of(lead[0]); share = 100 * amt / cap if cap and amt else 0
        direct = share >= 5 if kind == "contract" else share >= 5 or bool(re.search(r"\d+(\.\d+)?%", low)) if kind == "stake" else True
        why = f"it is about {lead[0]} itself" + (f", worth {share:.0f}% of the company" if share else "") if direct else "the size against the company is small or not given"
    else:
        return card
    caps = {t: cap_of(t) for t in lead}
    small = [t for t in lead if (1e6 if t in MINE else GR_MIN) <= caps[t] <= GR_SMALL]
    first = (small or lead)[0]
    low52 = off_high(first)
    closed = closed_until(now) != now
    mv = None
    if not closed:
        try:
            mv = move_after(first, g["pub"], now)
        except Exception as e:
            print("grade price error", first, str(e)[:80])
    age = now - g["pub"]
    ran = bool(re.search(GR_RAN, low))
    early = not ran and (closed or age <= GR_AGE and (mv is None and age <= 900 or mv is not None and abs(mv) < GR_MOVED))
    checks = [(g["official"] and not talk, "Official, not just talk", "Only talk so far, nothing signed" if talk else "Not from an official source"), (direct, "Direct: " + why, "Not direct: " + why),
              (bool(small), f"Small enough to move: {first} is worth {dollars(caps[first])}" + (f", {low52:.0f}% below its 1-year high" if low52 >= 20 else "") if small else "", "Big company, moves less" if any(caps.values()) else "Company size not found"),
              (early, "Early: " + ("normal trading is closed, most people can't react yet" if closed else f"{first} {mv:+.1f}% since the news" if mv is not None else "just came out"),
               "Late: the headline says the price already jumped" if ran else f"Late: {first} already moved {mv:+.1f}%" if mv is not None and abs(mv) >= GR_MOVED else f"Late: the news is {age / 3600:.0f}+ hours old" if age > GR_AGE else "Price reaction not found")]
    n = sum(bool(c[0]) for c in checks)
    out = dict(card, extra=[("Check first", " ・ ".join(small + [t for t in lead if t not in small]))] + card.get("extra", []) + [("The 4 checks", "\n".join(f"{'✅' if ok else '❌'} {a if ok else b}" for ok, a, b in checks))])
    if kind in ("topic", "talk"):
        out["ticks"] = list(dict.fromkeys(small + lead + card["ticks"]))[:9]
    if n >= 3 and (checks[0][0] or talk and g.get("tier", 2) <= 2):        # a small site alone never earns a banner
        name = ("STRONG NEWS" if n == 4 else "ALMOST") + (", BAD FOR THESE" if hurt else "")
        icon = ("🔻🔻🔻" if hurt else "🚨🚨🚨") if n == 4 else "🟡"
        miss = "" if n == 4 else " · missing: " + next(b for ok, a, b in checks if not ok).split(":")[0].lower()
        out.update(banner=f"{icon} **{name} · {n} of 4**{miss}", shout=f"{icon} **{name}: {', '.join((small or lead)[:3])}** · {card['title'][:110]}", strong=n == 4, color=0xFF0000 if n == 4 else 0xF1C40F,
                   read=["Grades the news, not a buy signal. Untested so far"] + card.get("read", []))
    return out


BN_SOLID = {"spark", "deal", "index", "fda", "bust", "stake", "trial", "short", "topic", "ceo", "contract"}      # facts that are either true or not: two sites are enough
TIER25 = r"yahoo|benzinga|marketwatch|investing\.com|seeking ?alpha|stocktwits|streetinsider|business insider|insider|globe and mail|quartz|thestreet|barchart|techcrunch|the verge|fortune|forbes|the hill|usa today|the guardian|scmp|south china"
BN_AGAIN = {"topic": 20 * 3600, "talk": 20 * 3600, "spark": 20 * 3600, "macro": 12 * 3600, "index": 20 * 86400, "deal": 3 * 86400, "trump": 6 * 3600}      # the same company and kind again: a government can reverse itself within hours, an index change is news once


def big_ready(st, now, taken=()):
    """Cards for the stories that are fresh, credible and not posted by another part of the radar. taken = (words, kind) of stories other parts already sent."""
    st["bn"] = [x for x in st["bn"] if now - x["t"] < 26 * 3600][-600:]
    closed = closed_until(now) != now
    out = []
    for x in sorted(st["bn"], key=lambda x: (-BN_RANK.get(x["kind"], 3), x["tier"], -len(x["sites"]))):
        if x["sent"] or now - x["t"] > 3 * 3600 or now - x["pub"] > (BN_FRESH_NIGHT if closed else BN_FRESH):
            continue
        own = x["kind"] == "spark" or any(t in HOLDINGS_SET | MINE for t in x["ticks"]) and x["kind"] not in ("topic", "talk", "macro")
        need = 2 if x["kind"] in BN_SOLID or any(re.search(TIER25, z) for z in x["sites"]) else 3
        if not (x["tier"] <= 2 or len(x["sites"]) >= need):
            continue
        minor = BN_RANK.get(x["kind"], 3) <= 5
        if not own and (st["bn_n"] >= (BN_PER_DAY * 0.5 if minor else BN_PER_DAY) or (closed and st["bn_night"] >= BN_NIGHT)):
            continue
        w = set(x["w"])
        if any(len(w & k) >= 3 and len(w & k) >= 0.5 * min(len(w), len(k)) and not (kd == "RUMOR" and x["kind"] in ("deal", "topic")) for k, kd in taken) or (x["kind"] == "topic" and gov_dup(st, x["topic"], x["title"], now)):
            x["sent"] = now; continue
        st["bn_sent"] = {k: v for k, v in st.get("bn_sent", {}).items() if now - v < 21 * 86400}
        if now - st["bn_sent"].get(f"{x['key']}|{x['kind']}", 0) < BN_AGAIN.get(x["kind"], 86400):
            x["sent"] = now; continue
        if any(y is not x and y["sent"] and now - y["sent"] < BN_SAME and (y["kind"] == x["kind"] or not {x["kind"], y["kind"]} & {"deal", "topic", "talk", "spark"}) and (not x["topic"] or y["key"] == x["key"]) and same_story(w, set(y["w"]), (x["key"],), (y["key"],)) for y in st["bn"]):
            x["sent"] = now; continue
        if len(out) >= 4:
            break                                     # the rest goes out in the next run, a minute later
        if x["kind"] not in ("topic", "talk", "macro", "spark"):
            caps = {t: cap_of(t) for t in x["ticks"] if t not in WATCH}
            keep = [t for t in x["ticks"] if t in WATCH or caps[t] >= (2e9 if BN_RANK.get(x["kind"], 3) <= 6 and x["kind"] != "guide" else 1e8 if x["wire"] else BN_MIN_CAP) or (not caps[t] and x["tier"] == 2)]
            if x["kind"] == "contract" and keep and keep[0] not in WATCH:      # a normal order for a giant is not news
                m = money_value(MONEY.search(x["title"]))
                if m and caps.get(keep[0]) and 100 * m / caps[keep[0]] < MIN_DEAL_PCT:
                    keep = []
            if not keep:
                x["sent"] = now; continue
            x["ticks"] = keep
        x["sent"] = st["bn_sent"][f"{x['key']}|{x['kind']}"] = now; st["bn_n"] += not own; st["bn_night"] += closed and not own
        out.append((x, dict(fresh="🆕 **NEW**", ticks=x["ticks"], group=x["kind"] in ("topic", "talk", "macro", "spark"), title=x["title"], link=x["link"], summ=x["sum"], src=source_label(x["src"]), when=ago(x["pub"], now), tag=x["label"],
                            plain=x["plain"] + (" Premarket and after-hours trading are closed right now." if closed else ""), policy=x["kind"] in ("topic", "talk"), extra=[("Could hurt", " ・ ".join(x["hurt"]))] if x.get("hurt") else [], g=dict(kind=x["kind"], tier=x["tier"], lead=x["ticks"], title=x["title"], pub=x["pub"], official=x["tier"] == 1 or x["tier"] == 2 and x["kind"] != "talk"),
                            read=[f"{len(x['sites'])} source{'s' if len(x['sites']) > 1 else ''}", "Posted for the news itself, not for a price move"], color=x["color"])))
    return out


# ---- stocks stopped by Nasdaq because news is coming ----
def halt_card(e, now):
    """One entry of Nasdaq's halt list -> card, only for code T1 (news pending) and companies worth $100M+."""
    sym = str(e.get("ndaq_issuesymbol") or e.get("title", "")).strip().upper()
    code = str(e.get("ndaq_reasoncode") or "").strip().upper() or next(iter(re.findall(r"\bT1\b", re.sub(r"<[^>]+>", " ", e.get("summary", "")))), "")
    name = str(e.get("ndaq_issuename") or "")
    if code != "T1" or not re.fullmatch(r"[A-Z]{1,5}", sym) or re.search(r"acquisition|warrant|\bunits?\b|\betf\b|\bfund\b", name.lower()):
        return None
    when = str(e.get("ndaq_haltdate") or ""), str(e.get("ndaq_halttime") or "")[:5]
    today = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5))).strftime("%m/%d/%Y")
    if when[0] and when[0] != today or str(e.get("ndaq_resumptiontradetime") or "").strip():
        return None
    if sym not in WATCH and cap_of(sym) < 1e8:
        return None
    return dict(fresh="🔥 **HAPPENING NOW**", ticks=[sym], title=f"{name.title() or sym}: trading stopped, news is coming", link="https://www.nasdaqtrader.com/trader.aspx?id=TradeHalts", summ="", what=" ", src="⏸️ Exchange", when=f"{when[1]} ET" if when[1] else "", tag="HALTED, NEWS PENDING",
                plain="The exchange stopped trading because the company is about to release important news. It can be good or bad (a buyout, a trial result, a problem). Nobody can trade it until it reopens, and it can reopen far from the last price.", read=["Direction unknown until the news is out"], color=ORANGE)


# ---- premarket: groups already moving together before the open (copper, Dec 31: up 11-17% at 8:00, first group alert at 9:47) ----
EARLY_EVERY, EARLY_PCT = 1500, 4.0


def early_groups(mv):
    """mv: {ticker: % vs the last close}. {topic: [(ticker, %)]} where 3+ stocks and at least half of the group moved the same way."""
    out = {}
    for n, _, k in LINKS + NEWS_TOPICS:
        g = [(t, mv[t]) for t in dict.fromkeys(k.split()) if mv.get(t) is not None and t not in COINSET]
        for sign in (1, -1):
            hit = sorted((x for x in g if x[1] * sign >= EARLY_PCT), key=lambda x: -abs(x[1]))
            if len(hit) >= 3 and len(hit) * 2 >= len(g) and not any({t for t, _ in hit} <= {t for t, _ in v} for v in out.values()):
                out.setdefault(n, hit)
    return out


def early_scan(st, now):
    import yfinance as yf
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    if closed_until(now) != now or not (4, 10) <= (et.hour, et.minute) <= (9, 25) or now - st.get("early_t", 0) < EARLY_EVERY:
        return 0
    st["early_t"] = now
    names = sorted({t for _, _, k in LINKS + NEWS_TOPICS for t in k.split() if t not in COINSET})
    c = yf.download(names + ["SPY"], period="5d", interval="15m", prepost=True, progress=False, auto_adjust=False)["Close"]
    mv = {}
    for t in names:
        if t in c:
            v = c[t].dropna()
            old = [p for x, p in zip(v.index.tz_convert("America/New_York"), v) if x.date() < et.date() and (x.hour, x.minute) < (16, 0)]
            if len(v) and old and now - v.index[-1].timestamp() < 3600:
                mv[t] = 100 * (float(v.iloc[-1]) / float(old[-1]) - 1)
    n = 0
    st["scanned"] = {k: v for k, v in st.get("scanned", {}).items() if now - v < 30 * 3600}
    print("premarket groups:", len(mv), "priced")
    for name, g in sorted(early_groups(mv).items(), key=lambda x: -len(x[1])):
        if now - st["scanned"].get(name, 0) < 14 * 3600 or n >= 3:
            continue
        st["scanned"][name] = now; n += 1
        h, up = topic_headline(st, name, now), g[0][1] > 0
        send(dict(ticks=[t for t, _ in g[:8]], group=True, title=h["title"] if h else f"{len(g)} {name} stocks are {'up' if up else 'down'} together before the open", link=h["link"] if h else f"https://finance.yahoo.com/quote/{g[0][0]}",
                  summ=h.get("sum", "") if h else "", fresh="🔥 **HAPPENING NOW**", src="Premarket scan", when=name, tag="GROUP MOVING", plain=f"{len(g)} {name} stocks are {'up' if up else 'down'} {EARLY_PCT:.0f}% or more before the market opens. "
                  + ("The headline above may be the reason." if h else "I found no headline yet, so look for one shared cause."), extra=[("Premarket", "\n".join(f"{'📈' if p > 0 else '📉'} **{t}** {p:+.1f}%" for t, p in g[:9]))],
                  read=["Premarket trading is thin, so prices jump around"], color=GREEN if up else RED), THEME_HOOK)
    return n


# ------------------------- VOLUME SPIKE (Sako, Dec 22: a mover alert is fine when volume is exploding, like CYPH) -------------------------
# Reads Yahoo's market-wide screener about once a minute, keeps the last 10 minutes of price + volume per stock, and posts the moment
# trading runs at many times its normal speed while the price is still going the same way. Works for any US stock.
SPIKE_DAY, SPIKE_NOW = 5.0, 2.0         # moved at least this % today, and at least this % within the last 3-10 minutes
SPIKE_VOL, SPIKE_USD = 8.0, 5e5         # trading at this many x its normal speed, and this many dollars per 10 minutes
OWN_DAY, OWN_NOW, OWN_VOL = 3.0, 1.0, 3.0     # drops in stocks Sako owns: easier to trigger, big companies never trade at 8x speed (8x still needed before 10:00)
SPIKE_PER_DAY, SPIKE_COINS_PER_DAY = 24, 4
SPIKE_MORNING = 12                      # at most this many before 11:00, so a busy open can't use up the whole day (Dec 23: the limit was gone at 10:19)
SNAP_FILE = "snap.json"
COINS = {"BTC": (3.0, "MSTR COIN IREN"), "ETH": (4.0, "BMNR COIN"), "SOL": (5.0, "COIN"), "XRP": (5.0, "COIN"),
         "ZEC": (7.0, "CYPH"), "XMR": (6.0, "")}            # % move inside one hour that triggers, and the stocks tied to it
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
        if prev and now - prev[0] < 6 * 3600 and (prev[1] > 0) == (pct > 0) or st["coin_n"] >= SPIKE_COINS_PER_DAY:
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
        head = next((h for h in sorted(st["hl"], key=lambda h: -h["pub"]) if c in h["named"]), None)
        why = head["title"] if head and now - head["pub"] < 6 * 3600 else "no headline yet. The price moved first; I post the headline when it shows up."
        out.append(f"🪙 **{c} {'UP' if pct > 0 else 'DOWN'} {abs(pct)}% IN ONE HOUR** · ${last:,.2f}\n**Stocks tied to it:** {stocks}\n"
                   f"**Why:** {why}\n"
                   f"**Careful:** fast coin moves often give a lot back.")
    return out


def find_spikes(quotes, snap, now):
    """quotes: today's screener rows. snap: {ticker: [[time, price, volume], ...]}, updated in place. Returns the stocks spiking right now."""
    out = {}
    for x in quotes:
        t, px, vol = x["symbol"], x.get("regularMarketPrice"), x.get("regularMarketVolume")
        avg, chg = x.get("averageDailyVolume3Month"), x.get("regularMarketChangePercent")
        if not (px and vol and avg and chg):
            continue
        h = [r for r in snap.get(t, []) if now - r[0] <= 630]
        if h:
            t0, p0, v0 = h[0]; mins = (now - t0) / 60
            w = 100 * (px / p0 - 1)
            speed = (vol - v0) / (avg / 390 * mins) if mins else 0
            day, step, need = SPIKE_DAY, SPIKE_NOW, SPIKE_VOL
            if t in HOLDINGS and chg < 0:
                early = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5))).hour < 10      # the open is always busy
                day, step, need = OWN_DAY, OWN_NOW, SPIKE_VOL if early else OWN_VOL
            if mins >= 2.9 and abs(chg) >= day and abs(w) >= step and (w > 0) == (chg > 0) and speed >= need and (vol - v0) * px >= SPIKE_USD * mins / 10:
                out[t] = dict(pct=round(chg, 1), now=round(w, 1), mins=round(mins), speed=round(speed), px=px, cap=x.get("marketCap") or 0, name=x.get("shortName") or t)
        snap[t] = (h + [[now, px, vol]])[-12:]
    return out


def own_headline(st, t, name, now):
    """Newest fresh headline that names the stock: from the live list first, then from its own Yahoo feed."""
    for h in sorted(st["hl"], key=lambda h: -h["pub"]):
        if t in h["named"] and now - h["pub"] < 14 * 3600:
            return h["title"], h["link"]
    try:
        f = feedparser.parse(requests.get(f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US",
                                          headers={"User-Agent": "Mozilla/5.0 news-radar"}, timeout=15).content)
        for e in f.entries[:15]:
            if fresh(e, now, 14) and names_company(e.get("title", ""), t, name) and not re.search(JUNK, e["title"].lower().strip()):
                hl_note(st, e["title"], e.get("link", ""), calendar.timegm(e.get("published_parsed") or e.get("updated_parsed")), "yahoo", now, about=t)
                return e["title"], e.get("link", "")
    except Exception:
        pass
    return None


def volume_spikes(st, now):
    import yfinance as yf
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    if et.weekday() >= 5 or not (9, 36) <= (et.hour, et.minute) <= (15, 59):
        return 0
    try:
        snap = json.load(open(SNAP_FILE))
    except Exception:
        snap = {}
    q, quotes = yf.EquityQuery, []
    for op, v in (("gt", 3.0), ("lt", -3.0)):
        r = yf.screen(q("and", [q(op, ["percentchange", v]), q("eq", ["region", "us"]), q("gte", ["intradaymarketcap", HL_MIN_CAP]),
                                q("gte", ["intradayprice", 1]), q("gt", ["dayvolume", 200000])]), sortField="percentchange", sortAsc=op == "lt", size=250)
        quotes += [x for x in r["quotes"] if x["symbol"].isalpha()
                   and dt.datetime.fromtimestamp(x.get("regularMarketTime") or 0, et.tzinfo).date() == et.date()]
    hits = {t: h for t, h in find_spikes(quotes, snap, now).items() if h["pct"] > 0 or t in HOLDINGS}      # Sako, Dec 23: spikes UP only, drops just for what he owns
    json.dump({t: v for t, v in snap.items() if now - v[-1][0] < 900}, open(SNAP_FILE, "w"))
    n = spike_groups(st, {t: h for t, h in hits.items() if h["pct"] > 0}, now)
    for t, h in sorted(hits.items(), key=lambda x: (x[0] not in HOLDINGS, -x[1]["speed"])):
        key = t if h["pct"] > 0 else t + " down"        # a jump earlier today must not hide a drop later
        if h["pct"] > 0 and t in st["hl_done"] and now - st["hl_done"][t][0] < 3600:
            st["spiked"].append(key); continue      # its card just went out (Xerox got 5 in 25 minutes)
        if key in st["spiked"] or (st["spike_n"] >= (SPIKE_MORNING if et.hour < 11 else SPIKE_PER_DAY) and t not in HOLDINGS):
            continue
        st["hl_done"][t] = [now, h["pct"]]
        st["spiked"].append(key); st["spike_n"] += t not in HOLDINGS; n += 1
        news = own_headline(st, t, h["name"], now)
        if not news:
            st["want"][t] = [now, h["name"], h["pct"]]
        up = h["pct"] > 0
        send(dict(ticks=[t], title=news[0] if news else f"{h['name']}: no headline yet, I keep checking for an hour", link=news[1] if news else f"https://finance.yahoo.com/quote/{t}", summ="",
                  fresh="🔥 **HAPPENING NOW**", src="⚡ Volume spike", when="right now", tag="UP" if up else "DOWN", plain="" if news else "Trading just exploded and no news explains it yet. The news may be on X, or there may be none.",
                  read=[f"{h['speed']}x its normal trading speed", f"{h['now']:+.1f}% in the last {h['mins']} minutes"], color=GREEN if up else RED))
    return n


def topic_headline(st, topic, now):
    """The headline that best explains this group right now. A decision (truce extended, bill signed) beats talk, newer beats older, more sites beat fewer.
    Dec 23: hours after the truce news the board still showed the morning's 'China weighs ban' story."""
    names = next((set(k.split()) for n, _, k in LINKS if n == topic), set())
    hs = []
    for h in st["hl"]:
        age = (now - h["pub"]) / 3600
        related = topic in h["topic"] or (len(names & set(h["tied"])) >= 3 and re.search(DECISIVE, h["title"].lower()))
        if not related or not 0 <= age < 14 or h["topic"].startswith("new topic") or re.search(LISTY, h["title"].lower()):
            continue
        hs.append((min(h["n"], 10) / 2 + (6 if re.search(DECISIVE, h["title"].lower()) else 0) + (3 if h["tier"] <= 2 else 0) - age, h["pub"], h))
    best = max(hs, key=lambda x: x[:2])[2] if hs else None
    if not best or not re.search(DECISIVE, best["title"].lower()):       # Dec 31: "no headline" for copper, 5 hours after we posted the tariff ourselves
        g = gov_seen(st, topic, now, GOV_KEEP)
        g = g or next((dict(title=x["title"], link=x["link"], pub=x["pub"], topic=x["topic"]) for x in reversed(st.get("bn", [])) if x["topic"] == topic and now - x["t"] < GOV_KEEP), None)
        if g:
            return next((h for h in st["hl"] if h["title"] == g["title"]), None) or dict(title=g["title"], link=g["link"], sum="", pub=g["pub"], n=1, tier=1, topic=g["topic"], tied=[], named=[])
    return best


def spike_groups(st, hits, now):
    """Dec 23: six rare-earth stocks spiked within 15 minutes and got six cards, most saying 'no headline', with the reason already in the feed."""
    n, st["grp"] = 0, {k: v for k, v in st.get("grp", {}).items() if now - v[0] < 3 * 3600}
    for topic, _, names in LINKS:
        now_up = [t for t in names.split() if t in hits and t not in st["spiked"]]
        if not now_up:
            continue
        side = [t for t in now_up if (hits[t]["pct"] > 0) == (hits[now_up[0]]["pct"] > 0)]
        if topic in st["grp"]:
            st["spiked"] += side; continue            # the group already had its card
        news = topic_headline(st, topic, now)
        if len(side) < 2 and not (news and side[0] not in HOLDINGS):
            continue
        st["grp"][topic] = [now]; st.setdefault("hot", {})[topic] = now; st["spiked"] += side; st["spike_n"] += 1; n += 1
        up = hits[side[0]]["pct"] > 0
        send(dict(ticks=side, title=news["title"] if news else f"{len(side)} {topic} stocks are spiking together", link=news["link"] if news else f"https://finance.yahoo.com/quote/{side[0]}",
                  summ=news.get("sum", "") if news else "", fresh="🔥 **HAPPENING NOW**", src="⚡ Volume spike", when=topic, tag="GROUP " + ("UP" if up else "DOWN"),
                  plain="Likely reason: the headline above. It is about this group, not one company." if news else "Several stocks of the same kind jumping at once usually means one story. No headline found yet.",
                  extra=[("Spiking now", "\n".join(f"{'📈' if up else '📉'} **{t}** {hits[t]['pct']:+.1f}% (${hits[t]['px']:,.2f}), {hits[t]['speed']}x speed" for t in side)),
                         ("Same group, watch", ", ".join(t for t in names.split() if t not in side)[:200] or "none")], read=[], color=GREEN if up else RED))
    return n


def drop_now(bars, now):
    """bars: {ticker: [(time, price)] one-minute}. Returns {ticker: % over the last 10 minutes} if the group is falling together, else {}."""
    mv = {}
    for t, b in bars.items():
        old = [p for x, p in b if now - 660 <= x <= now - 120]
        if old and now - b[-1][0] < 420:
            mv[t] = 100 * (b[-1][1] / max(old) - 1)
    v = sorted(mv.values())
    return mv if len(v) >= 3 and v[len(v) // 2] <= -3 and sum(x <= -5 for x in v) >= 2 else {}


def own_moves(st, now, bars, prev):
    """His own stocks moving 6%+: one card a day each, with its own headline or none."""
    day = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5))).date().isoformat()
    for t in HOLDINGS:
        b = bars.get(t) or []
        if not b or not prev.get(t) or now - b[-1][0] > 1200 or st["own_day"].get(t) == day or t in st["hl_done"] and now - st["hl_done"][t][0] < 12 * 3600:
            continue
        m = 100 * (b[-1][1] / prev[t] - 1)
        if abs(m) < 6:
            continue
        st["own_day"][t] = day; st["hl_done"][t] = [now, m]
        hs = [h for h in st["hl"] if t in h["named"] and now - h["pub"] < 14 * 3600]
        h = max(hs, key=lambda h: (h["n"], h["pub"]), default=None)
        send(dict(ticks=[t], title=h["title"] if h else f"{t} is {'up' if m > 0 else 'down'} {abs(m):.1f}% today, no clear headline", link=h["link"] if h else f"https://finance.yahoo.com/quote/{t}", summ=h.get("sum", "") if h else "",
                  fresh="🔥 **HAPPENING NOW**", src="👜 Your stock", when="right now", tag="UP" if m > 0 else "DOWN", plain="" if h else "I found no news that names it. It may be moving with its group.", read=[f"{m:+.1f}% today"], color=GREEN if m > 0 else RED))


def theme_drops(st, now):
    """Dec 23, 3:50pm: rare earths gave back the whole day in one minute on the truce news and nothing was posted. Only watches groups that ran today."""
    hot = [k for k, v in st["hot"].items() if now - v < 10 * 3600]
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    if not hot or et.weekday() >= 5 or not (9, 40) <= (et.hour, et.minute) <= (19, 0):
        return
    import yfinance as yf
    groups = {n: [t for t in k.split() if t not in COINSET] for n, _, k in LINKS if n in hot}
    d = yf.download(sorted({t for g in groups.values() for t in g}), period="1d", interval="1m", prepost=True, progress=False, auto_adjust=False)["Close"]
    for name, g in groups.items():
        mv = drop_now({t: [(x.timestamp(), float(v)) for x, v in d[t].dropna().tail(20).items()] for t in g if t in d}, now)
        if not mv or now - st["dropped"].get(name, 0) < 2 * 3600:
            continue
        st["dropped"][name] = now
        hs = [h for h in st["hl"] if now - h["pub"] < 3600 and (name in h["topic"] or set(h["named"] + h["tied"]) & set(g))]
        news = max(hs, key=lambda h: h["pub"], default=None)
        low = sorted(mv.items(), key=lambda x: x[1])
        send(dict(ticks=[t for t, _ in low[:6]], group=True, title=news["title"] if news else f"{name[:1].upper() + name[1:]} stocks are dropping fast together", link=news["link"] if news else f"https://finance.yahoo.com/quote/{low[0][0]}",
                  summ=news.get("sum", "") if news else "", fresh="🔥 **HAPPENING NOW**", src="⚡ Sudden drop", when=name, tag="THEME REVERSING", plain="This group ran up earlier and is now falling together within minutes. That usually means new news just hit." + ("" if news else " No headline found yet."),
                  extra=[("Last 10 minutes", "\n".join(f"📉 **{t}** {m:+.1f}%" for t, m in low[:7]))], read=[], color=RED))


def late_headlines(st, now):
    """A spike that had no headline: keep looking for an hour, then tell him what it was."""
    for t, (t0, name, pct) in list(st["want"].items()):
        if now - t0 > 3600:
            del st["want"][t]; continue
        news = own_headline(st, t, name, now)
        if news:
            del st["want"][t]
            st["hl_done"][t] = [now, pct]
            send(dict(ticks=[t], title=news[0], link=news[1], summ="", src="📰 Found the headline", when=f"spiked {round((now - t0) / 60)} min ago", tag="FOLLOW-UP", plain="",
                      read=[f"It was {pct:+}% when the spike alert went out"], color=BLUE))


# ------------------------- VOLUME WATCH (Sako, Dec 31: "alert me as soon as volume comes in for them") -------------------------
# The normal spike alert needs a $100M company and $500K in 10 minutes, so it can never see these. Yahoo has no premarket volume: before 9:30 only the price counts.
VOL_WATCH = {"TPET": "Iran / oil", "BATL": "Iran / oil", "INDO": "Iran / oil"}
VOL_UNTIL = "2027-01-15"                    # the list switches itself off after this day
VOL_X, VOL_USD, VOL_PRE, VOL_AGAIN, VOL_PER_DAY, VOL_MORE = 6.0, 5e4, 8.0, 2700, 4, 8.0      # x normal, dollars in 5 minutes, premarket % move, seconds between posts, posts per stock per day, % further than the last post


def vol_hit(bars, base, prev, now):
    """bars: [(time, price, volume)] of 1 minute, base: normal dollars per 5 minutes, prev: last close. Returns what to say, or None."""
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    last = [b for b in bars if 0 <= now - b[0] <= 420]
    if et.weekday() >= 5 or not last or not prev:
        return None
    px, day = last[-1][1], 100 * (last[-1][1] / prev - 1)
    if (9, 30) <= (et.hour, et.minute) < (16, 0):
        last = [b for b in last if b[0] >= now - 360 and dt.datetime.fromtimestamp(b[0], et.tzinfo).strftime("%H:%M") >= "09:30"]
        usd = sum(p * v for _, p, v in last)
        need = max(VOL_USD, VOL_X * base) * (2 if (et.hour, et.minute) < (9, 40) else 1)      # the open is always busy
        return dict(px=px, day=day, usd=usd, x=usd / base if base else 0) if usd >= need else None
    if (4, 0) <= (et.hour, et.minute) < (9, 30) and abs(day) >= VOL_PRE:
        return dict(px=px, day=day, usd=0, x=0)
    return None


def vol_new(last, h):
    """Dec 31: BATL and INDO got 7 cards before 10am saying the same thing. Again only when the first real volume shows up after the open, or the price went another 8% either way."""
    return not last or bool(h["usd"]) and not last[1] or abs(h["px"] / last[0] - 1) * 100 >= VOL_MORE


def vol_watch(st, now):
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    day = et.date().isoformat()
    if day > VOL_UNTIL or et.weekday() >= 5 or not 4 <= et.hour < 16:
        return 0
    import yfinance as yf
    names, vw = list(VOL_WATCH), st.setdefault("vw", {})
    if vw.get("day") != day:
        d = yf.download(names, period="6d", interval="5m", progress=False, auto_adjust=False)
        base, prev = {}, {}
        for t in names:
            c = d["Close"][t].dropna(); c = c[[x.tz_convert(et.tzinfo).date() < et.date() for x in c.index]]
            u = (c * d["Volume"][t].reindex(c.index)).dropna()
            if len(c):
                base[t], prev[t] = float(u.mean()), float(c.iloc[-1])
        if not base:
            return 0
        vw.clear(); vw.update(day=day, base=base, prev=prev, said={})
    d, n = yf.download(names, period="1d", interval="1m", prepost=True, progress=False, auto_adjust=False), 0
    for t in names:
        if t not in vw["base"] or t not in d["Close"]:
            continue
        c = d["Close"][t].dropna()
        h = vol_hit([(x.timestamp(), float(p), float(v)) for x, p, v in zip(c.index, c, d["Volume"][t].reindex(c.index).fillna(0))], vw["base"][t], vw["prev"][t], now)
        said = vw["said"].setdefault(t, [])
        if not h or len(said) >= VOL_PER_DAY or (said and now - said[-1] < VOL_AGAIN):
            continue
        if not vol_new(vw.setdefault("last", {}).get(t), h):
            continue
        vw["last"][t] = [h["px"], bool(h["usd"])]
        said.append(now); n += 1
        news, up = own_headline(st, t, t, now), h["day"] >= 0
        size = f"${h['usd'] / 1000:,.0f}K traded in 5 minutes, {h['x']:.0f}x normal" if h["usd"] else "Premarket: price only, volume is not visible before 9:30"
        send(dict(ticks=[t], title=news[0] if news else f"{t}: {'volume is coming in' if h['usd'] else 'moving before the open'}, no company headline found", link=news[1] if news else f"https://finance.yahoo.com/quote/{t}", summ="",
                  fresh="👀 **ON YOUR VOLUME WATCH**", src="⚡ Volume watch", when="right now", tag="UP" if up else "DOWN", what="" if news else f"{t} is on the watch for {VOL_WATCH[t]} news. Check whether something just broke.", plain="",
                  read=[size, f"{h['day']:+.1f}% since the last close, now ${h['px']:.2f}", "These often open high and fade the same day. Not a buy signal"], color=GREEN if up else RED))
    return n


# ------------------------- TINY COPYCATS (Sako, Jan 1: "u should've let me know": COPR went $0.73 to $1.76 twelve hours after the copper tariff) -------------------------
# When a group is running, traders look for the cheapest stock with the same word in its name, often hours later. Every other alert needs a $75M+ company, so none could see COPR ($11M).
COPY_UP, COPY_USD, COPY_X, COPY_CAP, COPY_LEAD, COPY_EVERY, COPY_PER_DAY = 12.0, 5e5, 5.0, 3e8, 8.0, 110, 4     # up today %, dollars traded, x normal daily volume, biggest size, group leaders up %, seconds between checks
COPY_NAMES = {"copper": r"\bcopper\b", "rare earths": r"rare earth|critical (mineral|metal|material)|antimony|\bmagnets?\b", "lithium": r"lithium", "nuclear": r"nuclear|uranium|atomic|fission", "oil": r"\b(oil|petrol\w*|crude)\b",
              "steel / aluminum": r"\bsteel\b|alumini?um", "drones": r"drone|unmanned|\buav\b", "solar": r"solar", "cannabis": r"cannabis|marijuana|hemp", "gold miners": r"\bgold\b", "silver miners": r"\bsilver\b",
              "batteries / storage": r"batter(y|ies)|energy storage", "space": r"\bspace\b|satellite|orbital|rocket", "robots": r"robot", "natural gas / LNG": r"natural gas|\blng\b", "shipping": r"shipping|tankers?|maritime", "memory chips": r"\bmemory\b"}
QUANTUM = "IONQ RGTI QBTS QUBT LAES ARQQ BTQ"


def copycats(quotes):
    """quotes: [(ticker, name, % today, price, shares traded, normal shares a day, size)]. Returns [(group, leaders, copycats)] for groups where 2+ known names are running."""
    groups = {}
    for name, _, k in LINKS + NEWS_TOPICS + [("quantum", "", QUANTUM)]:
        if name in COPY_NAMES or name == "quantum":
            groups.setdefault(name, set()).update(k.split())
    out = []
    for name, known in groups.items():
        lead = sorted(((q[0], q[2]) for q in quotes if q[0] in known and q[2] >= COPY_LEAD and q[6] >= GR_MIN), key=lambda x: -x[1])
        if len(lead) < 2:
            continue
        rx = COPY_NAMES.get(name, r"quantum")
        tiny = [q for q in quotes if q[0] not in known and re.search(rx, q[1].lower()) and not re.search(r"warrant|\bunits?\b|\brights?\b|acquisition corp|\betf\b|\bfund\b", q[1].lower())
                and not (len(q[0]) == 5 and q[0][-1] in "WRU") and q[2] >= COPY_UP and q[3] * q[4] >= COPY_USD and q[4] >= COPY_X * max(q[5], 1) and 0 < q[6] <= COPY_CAP]
        if tiny:
            out.append((name, lead, sorted(tiny, key=lambda q: -q[3] * q[4])))
    return out


def copycat_watch(st, now):
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    day, cc = et.date().isoformat(), st.setdefault("copy", {})
    if et.weekday() >= 5 or not (9, 32) <= (et.hour, et.minute) < (16, 0) or now - cc.get("t", 0) < COPY_EVERY:
        return 0
    cc["t"] = now
    if cc.get("day") != day:
        cc.update(day=day, said=[])
    if len(cc["said"]) >= COPY_PER_DAY:
        return 0
    import yfinance as yf
    q = yf.EquityQuery
    got = yf.screen(q("and", [q("gt", ["percentchange", COPY_LEAD]), q("eq", ["region", "us"]), q("gte", ["intradayprice", 0.2]), q("gt", ["dayvolume", 100000])]), sortField="dayvolume", sortAsc=False, size=250)["quotes"]
    got = [x for x in got if not x.get("regularMarketTime") or now - x["regularMarketTime"] < 3600]          # on a holiday Yahoo still shows the last day
    rows = [(x["symbol"], x.get("longName") or x.get("shortName") or "", x.get("regularMarketChangePercent") or 0, x.get("regularMarketPrice") or 0, x.get("regularMarketVolume") or 0, x.get("averageDailyVolume3Month") or 0, x.get("marketCap") or 0) for x in got]
    n = 0
    for name, lead, tiny in copycats(rows):
        for t, who, up, px, vol, avg, cap in tiny[:2]:
            if t in cc["said"] or len(cc["said"]) >= COPY_PER_DAY:
                continue
            cc["said"].append(t); n += 1
            h = next((g for g in reversed(st.get("gov", [])) if name in g["topic"]), None) or topic_headline(st, name, now)
            send(dict(ticks=[t], title=h["title"] if h else f"{name.capitalize()} stocks are running and {who} is joining", link=h["link"] if h else f"https://finance.yahoo.com/quote/{t}", summ="", fresh="🐣 **TINY COPYCAT**", src="Copycat watch", when="right now", tag="UP",
                      plain=f"**{who}** is a tiny stock ({dollars(cap)}) with the same word in its name as the {name} group, and traders are now piling in. It may not gain anything from the news itself. These can double or drop just as fast.",
                      extra=[("Real group, moving today", "\n".join(f"📈 **{a}** {b:+.1f}%" for a, b in lead[:4]))],
                      read=[f"{t} {up:+.0f}% today, now ${px:.2f}, {vol / max(avg, 1):.0f}x a normal day's volume", "Tiny companies often sell new shares into a jump", "Not a buy signal. New and untested"], color=ORANGE))
    return n


def spike_watch(st, now):
    try:
        copycat_watch(st, now)
    except Exception as e:
        print("copycat error", str(e)[:160])
    try:
        vol_watch(st, now)
    except Exception as e:
        print("volume watch error", str(e)[:160])
    for part, job in (("spike", lambda: volume_spikes(st, now)), ("late headline", lambda: late_headlines(st, now) if st["want"] and now - st.get("want_t", 0) >= 120 else None)):
        try:
            job()
            if part == "late headline" and now - st.get("want_t", 0) >= 120:
                st["want_t"] = now
        except Exception as e:
            print(part, "error", str(e)[:160])
    try:
        theme_drops(st, now)
    except Exception as e:
        print("theme drop error", str(e)[:160])
    if now - st.get("coin_t", 0) >= 110:
        st["coin_t"] = now
        try:
            for x in coin_alerts(st, now):
                send(x + "\n_Unverified auto-alert. Research only._")
        except Exception as e:
            print("coin error", str(e)[:160])


# ------------------------- SEC FILINGS + PENTAGON CONTRACTS (Sako, Dec 22: "i always get notified from the news and not a press release") -------------------------
# An 8-K's title is only "8-K - COMPANY", so the headline filter never saw a deal in it. The feed does list the item numbers; they say what happened.
ITEMS = {"1.01": ("🟢", "signed an important contract"), "1.02": ("🔴", "an important contract was ended"), "1.03": ("🔴", "filed for bankruptcy"),
         "1.05": ("🔴", "was hacked (serious cyber incident)"), "2.01": ("🟢", "finished buying or selling a business"),
         "2.04": ("🔴", "a debt problem was triggered"), "2.05": ("🔴", "is cutting jobs or closing operations"), "2.06": ("🔴", "is writing down the value of something it owns"),
         "3.01": ("🔴", "got a warning about its stock-exchange listing"), "3.02": ("🔴", "sold new shares privately (each share owns a bit less)"),
         "4.02": ("🔴", "says its old financial results can't be trusted"), "5.01": ("🟢", "has a new controlling owner"), "5.02": ("⚪", "a top executive or director is changing")}
SEC_BIG = {"1.03", "1.05", "4.02", "5.01"}   # worth an alert for any company over $2B, not just watched names
BIG_EVENT = r"fda approv|fda approval|approved by the fda|unsolicited .*(proposal|offer)|to be acquired|to acquire|acquires|definitive (merger )?agreement|merger agreement|tender offer|take.private|added to (the )?(s&p|nasdaq)"
LOAN = r"credit facility|financing agreement|mortgages?\b|credit agreement|loan agreement|indenture|senior notes|notes due|term loan|revolving|underwriting agreement|lease agreement|receivables"
SEC_CAPS = {}


def cap_of(t):
    if t not in SEC_CAPS:
        try:
            import yfinance as yf
            SEC_CAPS[t] = yf.Ticker(t).fast_info["marketCap"] or 0
        except Exception:
            SEC_CAPS[t] = 0
    return SEC_CAPS[t]


def filing_text(link):
    """Plain text of a filing's main document. link = the filing's index page."""
    hdr = {"User-Agent": SEC_UA}
    page = requests.get(link, headers=hdr, timeout=15).text
    m = re.search(r'href="(?:/ix\?doc=)?(/Archives/edgar/data/[^"]+\.html?)"', page)
    if not m:
        return ""
    doc = re.sub(r"(?is)<(script|style|ix:header).*?</\1>", " ", requests.get("https://www.sec.gov" + m.group(1), headers=hdr, timeout=20).text)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", doc)))


def item_text(doc, item):
    """The words under one item of an 8-K."""
    m = list(re.finditer(rf"item\s*{re.escape(item)}\.?", doc, re.I))
    if not m:
        return ""
    body = doc[m[-1].end() if len(m) < 3 else m[0].end():]
    end = re.search(r"item\s*\d\.\d\d", body, re.I)
    return body[:end.start() if end else 4000][:4000].strip()


def biggest_money(text):
    return max([(money_value(m), m.group(0)) for m in MONEY.finditer(text)] or [(0, "")])


def sec_worth(title, summary):
    """Cheap first look, without opening the filing: 0 = skip, 1 = open it, 2 = a watched name, open it first."""
    cik = re.search(r"\((\d{10})\)", title)
    t = CIK2T.get(int(cik.group(1))) if cik else None
    if not t:
        return 0
    if title.startswith("424B5"):
        return 2 if t in WATCH else 0
    if EARN_HOOK and re.search(r"Item\s*2\.02", summary):
        return 2 if t in WATCH else 1
    items = {i for i in re.findall(r"Item\s*(\d\.\d\d)", re.sub("<[^>]+>", " ", summary)) if i in ITEMS}
    return 0 if not items else 2 if t in WATCH else 1 if "1.01" in items or SEC_BIG & items else 0


def sec_filing(e):
    """One EDGAR feed entry -> dict to post, or None. Watched names: any item in ITEMS. Everyone else: a big contract compared with the company's size, or SEC_BIG."""
    title = e.get("title", "")
    form, cik = title.split(" - ")[0].strip(), re.search(r"\((\d{10})\)", title)
    t = CIK2T.get(int(cik.group(1))) if cik else None
    if not t:
        return None
    mine, name = t in WATCH, re.sub(r"\s*\(\d{10}\).*", "", title.split(" - ", 1)[-1]).title()
    if form == "424B5":
        if not mine:
            return None
        top = filing_text(e.get("link", ""))[:6000]
        if not re.search(r"(common stock|ordinary shares|common shares|american depositary shares)", top, re.I) or re.search(r"notes due|% (senior|convertible) ", top[:3000], re.I):
            return None
        atm = bool(re.search(r"at.the.market", top, re.I))
        return dict(t=t, name=name, icon="🔴", what="is selling new shares" + (" bit by bit at market price (an ATM)" if atm else ""), money=biggest_money(top)[1], pct=0, quote="", mine=True)
    if not form.startswith("8-K"):
        return None
    items = [i for i in re.findall(r"Item\s*(\d\.\d\d)", re.sub("<[^>]+>", " ", e.get("summary", ""))) if i in ITEMS]
    if not items or not (mine or "1.01" in items or SEC_BIG & set(items)):
        return None
    doc = filing_text(e.get("link", ""))
    order = sorted(items, key=lambda i: (i not in SEC_BIG, i not in ("3.02", "1.01"), i))
    for i in order:
        body = item_text(doc, i)
        if i == "5.02" and not (re.search(r"resign|depart|terminat|step(ping|s|ped)? down|retire|successor|appointed .{0,60}(chief executive|chief financial)", body, re.I)
                                and re.search(r"chief executive officer|chief financial officer|\bceo\b|\bcfo\b", body, re.I)) or i == "5.02" and re.search(r"(performance|equity|option|stock|rsu) (award|grant)|grant date", body[:900], re.I):
            continue                                  # pay packages and board seats: routine
        amt, money = biggest_money(body) if i in ("1.01", "3.02", "2.01", "2.05", "2.06") else (0, "")
        cap = cap_of(t) if not mine or amt else 0
        pct = 100 * amt / cap if cap and amt else 0
        if not mine:
            if i in SEC_BIG and cap >= 2e9:
                pass
            elif i == "1.01" and cap >= 1e8 and (10 <= pct <= 1000 and amt >= 2.5e7 or cap >= 2e9 and 3 <= pct <= 1000 and amt >= 2.5e8) and not re.search(LOAN, body, re.I):
                pass
            else:
                continue
        icon, what = ITEMS[i]
        if i == "1.01" and re.search(LOAN, body, re.I):
            icon, what = "⚪", "signed a loan or financing deal"
        elif i == "1.01" and re.search(r"agreement and plan of merger|merger agreement", body, re.I):
            what = "signed a merger deal"
        sents = [x.strip() for x in re.split(r"(?<=[a-z)])\.\s+(?=[A-Z])", body)][1:]      # the first one is only the item's heading
        s0 = next((x for x in sents if len(x) > 40), "")
        return dict(t=t, name=name, icon=icon, what=what, money=money, pct=pct, quote=" ".join(sents[sents.index(s0):][:3])[:600] if s0 else "", mine=mine)
    return None


def sec_card(x, when, link):
    read = [x["what"][:1].upper() + x["what"][1:]]
    if x["money"]:
        read.append(f"Money: {x['money']}" + (f", about {x['pct']:.0f}% of what the company is worth" if x["pct"] >= 1 else ""))
    return dict(ticks=[x["t"]], title=f"{x['name'][:70]} {x['what']}", link=link, summ=x["quote"], fresh="🆕 **NEW**", src="🏛️ SEC filing", when=when, tag="FILING", plain="", read=read,
                color={"🟢": GREEN, "🔴": RED}.get(x["icon"], GREY))


def press_release(link):
    """Text of the earnings press release (exhibit 99) attached to an 8-K."""
    hdr = {"User-Agent": SEC_UA}
    page = requests.get(link, headers=hdr, timeout=15).text
    rows = [r for r in re.findall(r"(?is)<tr.*?</tr>", page) if re.search(r"EX-99", r)]
    for r in sorted(rows, key=lambda r: "EX-99.1" not in r):
        m = re.search(r'href="(/Archives/edgar/data/[^"]+\.html?)"', r)
        if m:
            doc = re.sub(r"(?is)<(script|style).*?</\1>", " ", requests.get("https://www.sec.gov" + m.group(1), headers=hdr, timeout=20).text)
            return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?i)</(p|div|li|tr|h\d)>|<br[^>]*>", " . ", doc))))
    return ""


def earnings_lines(text):
    """The few lines of a release that matter: sales, profit per share, and what the company expects next."""
    out, used = [], set()
    parts = [re.sub(r"^[\s.•·●▪–-]+", "", x).strip() for x in re.split(r"(?<=[a-z0-9)%])\s*\.\s+(?=[A-Z•·●▪–-])|\s[•●▪]\s", text[:25000])]
    for name, rx in (("Sales", r"\b(revenues?|net sales|total sales)\b.*\$"), ("Profit", r"(per (diluted )?share|\beps\b).*\$|\$.*(per (diluted )?share|\beps\b)"),
                     ("Next", r"(guidance|outlook|expects?|anticipates?|forecast|raises?|reaffirm).*(\$|%)")):
        for x in parts:
            if 25 <= len(x) <= 420 and x not in used and re.search(rx, x, re.I) and not re.search(r"forward.looking|conference call|non-gaap measure|dividend|repurchase", x, re.I):
                x = x.rstrip(" ."); used.add(x); out.append(f"**{name}:** {x[:260].rsplit(' ', 1)[0] + '…' if len(x) > 260 else x}"); break
    return out


def earnings(st, e, now, final=False):
    """One card per report in #earnings."""
    import yfinance as yf
    cik = re.search(r"\((\d{10})\)", e["title"]); t = CIK2T.get(int(cik.group(1)))
    if not t or t in st["earned"] or len(st["earned"]) >= EARN_PER_DAY and t not in WATCH:
        return False
    cap = cap_of(t)
    y = yf.Ticker(t)
    if t not in WATCH and cap < EARN_BIG:
        if cap < EARN_MID:
            return False
        try:
            b = y.history(period="2d", interval="5m", prepost=True)["Close"].dropna()
            old = b[b.index.map(lambda x: x.timestamp()) <= e["pub"] - 300]
            move = 100 * (b.iloc[-1] / old.iloc[-1] - 1) if len(old) else 0
        except Exception:
            move = 0
        if abs(move) < EARN_MOVE:
            if not final:
                st["earn_wait"].append(dict(e, due=now + 900))     # the reaction takes a few minutes: look once more
            return False
    text = press_release(e["link"])
    lines = earnings_lines(text)
    if not lines:
        return False
    read = []
    try:
        c = y.calendar or {}
        if c.get("Earnings Average") is not None and c.get("Earnings Date") and abs((c["Earnings Date"][0] - dt.date.today()).days) <= 3:     # else it is already next quarter's estimate
            read.append(f"Expected profit: ${c['Earnings Average']:.2f} a share")
            if c.get("Revenue Average"):
                read.append(f"Expected sales: ${big_num(c['Revenue Average'])}")
    except Exception:
        pass
    read.append("Compare that with what the company reported" if read else "Watch how the price reacts over the next hour")
    st["earned"].append(t)
    name = re.sub(r"\s*\(\d{10}\).*", "", e["title"].split(" - ", 1)[-1]).title()
    send(dict(ticks=[t], title=f"{name} reported earnings", link=e["link"], summ="", what="\n".join(lines), src="Earnings", when=ago(e["pub"], now), tag="REPORT", plain="", read=read, color=BLUE), EARN_HOOK)
    return True


def earnings_again(st, now):
    due = [e for e in st["earn_wait"] if now >= e["due"]]
    st["earn_wait"] = [e for e in st["earn_wait"] if now < e["due"]]
    for e in due[:8]:
        try:
            earnings(st, e, now, final=True)
        except Exception as ex:
            print("earnings error", str(ex)[:120])


def pentagon(text):
    """Today's Pentagon contract list -> [(ticker, company, amount text, % of company)] worth showing."""
    out = {}
    for m in re.finditer(r"([A-Z][A-Za-z0-9&.,'\- ]{2,70}?),\s+[A-Z][A-Za-z.\- ]+,\s+[A-Z][A-Za-z. ]+,?\s+(?:\(\w+\)\s*)?(?:is|was|has been|are|were)\s+(?:being\s+)?awarded.{0,120}?\$([\d,]{7,})", text):
        t = (sec_ticks(m.group(1)) or [next((v for k, v in NAMES.items() if k in m.group(1).lower()), None)])[0]
        usd = float(m.group(2).replace(",", ""))
        if not t:
            continue
        cap = cap_of(t)
        pct = 100 * usd / cap if cap else 0
        if (t in WATCH and usd >= 1e7) or (cap >= 1e8 and pct >= 3):
            if usd > out.get(t, (0,))[0]:
                out[t] = (usd, m.group(1).strip(), pct)
    return [(t, n, f"${u / 1e6:,.0f} million", p) for t, (u, n, p) in sorted(out.items(), key=lambda x: -x[1][2])]


def official_alerts(st, now):
    """Reads the filings and contract lists queued by the feed loop. A few per run, so a busy hour can't slow the radar down."""
    alerts, t0 = [], time.time()
    if EARN_HOOK:
        earnings_again(st, now)
    st["sec_q"].sort(key=lambda e: -e["rank"])
    while st["sec_q"] and time.time() - t0 < 25:
        e = st["sec_q"].pop(0)
        when = ago(e["pub"], now)
        try:
            if "war.gov" in e["src"]:
                raw = requests.get(e["link"], headers={"User-Agent": "Mozilla/5.0 news-radar"}, timeout=20).text
                rows = pentagon(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw + " " + e["summary"]))))
                if rows:
                    text = "🟢 **PENTAGON CONTRACTS TODAY**\n🏛️ Government · " + when + "".join(f"\n• **${t}** {n}: {u}" + (f" ({p:.1f}% of the company)" if p >= 0.1 else "") for t, n, u, p in rows[:6]) + f"\n↳ {e['link']}"
                    alerts.append((12, ping([r[0] for r in rows]) + text, None, None, None, "orig"))
                continue
            if EARN_HOOK and re.search(r"Item\s*2\.02", e["summary"]):
                try:
                    earnings(st, e, now)
                except Exception as ex:
                    print("earnings error", str(ex)[:120])
            x = sec_filing(e)
            if x:
                score = 25 if x["t"] in HOLDINGS else 14 if x["mine"] else 10
                alerts.append((score, sec_card(x, when, e["link"]), None, None, None, "orig"))
        except Exception as ex:
            print("official error", e["link"][:80], str(ex)[:120])
    return alerts


def ago(pub, now):
    m = max(0, round((now - pub) / 60))
    return f"{dt.datetime.fromtimestamp(pub, dt.timezone(dt.timedelta(hours=-5))):%H:%M} ET, " + (f"{m} min ago" if m < 90 else f"{m / 60:.0f} hours ago")


SOURCES = [("SEC filings", r"type=8-K"), ("SEC share sales", r"424B5"), ("PR Newswire", r"prnewswire"), ("GlobeNewswire", r"www\.globenewswire"), ("Business Wire", r"feed\.businesswire"),
           ("Business Wire via Google", r"site%3Abusinesswire"), ("GlobeNewswire via Google", r"site%3Aglobenewswire"), ("CoinDesk via Google", r"site%3Acoindesk"), ("Nvidia newsroom", r"nvidianews"), ("Pentagon contracts", r"war\.gov"), ("FDA", r"fda\.gov"), ("White House", r"whitehouse"),
           ("Export rules (Federal Register)", r"federalregister"), ("Google News", r"news\.google.*topic"), ("Yahoo", r"feeds\.finance\.yahoo"), ("CNBC", r"cnbc"),
           ("CoinDesk", r"www\.coindesk"), ("The Block", r"theblock"), ("Cointelegraph", r"cointelegraph"), ("Decrypt", r"decrypt"), ("Reddit", r"reddit")]


def source_check(st, now):
    """Posts which sources answer: once after an update, then only when one stops working for a day or comes back."""
    ok, dead = [], []
    for name, rx in SOURCES:
        last = max([t for u, t in st["feed_ok"].items() if re.search(rx, u)] or [0])
        why = sorted({e for u, e in st["feed_err"].items() if re.search(rx, u) and e})
        (ok if now - last < 86400 else dead).append(name if now - last < 86400 else f"{name} ({', '.join(why) or 'no answer'})")
    if [x.split(" (")[0] for x in dead] != [x.split(" (")[0] for x in st.get("dead") or []] or "dead_v3" not in st:
        st["dead_v3"] = 1
        st["dead"] = dead
        send(f"🔧 **SOURCE CHECK**\n✅ Working ({len(ok)}): {', '.join(ok)}" + (f"\n❌ Not answering: {', '.join(dead)}" if dead else "\nEverything answers."))


# ------------------------- CARDS (Sako, Dec 22: "trend vision like alerts", but with a description of what is happening) -------------------------
BOILER = r"arrow (up|down)|s&p 500 [\d,.]+ [-+]?\d|dow jones [\d,.]+|(nasdaq|dji|russell 2000) [\d,.]+|forward.looking|subscribe|click here|sign up|cookie|all rights reserved|copyright|view (the )?original|safe harbor|media contact|learn more|newsletter|javascript|browser|advertis|read more|continue reading|disclos(es|ure)|get stock|stockstory|is it (too late|time)"


def plain_text(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x or "")))).strip()


def gist(text, title="", limit=380):
    """First few useful sentences of a story, without the dateline, ads or a repeat of the headline."""
    text = re.sub(r"^.{0,200}?(/PRNewswire/|\(GLOBE NEWSWIRE\)|\(BUSINESS WIRE\)|/CNW/|\(Reuters\))\s*(--?|–|—)*\s*", "", plain_text(text))
    out, tw = "", words(title)
    for x in re.split(r"(?<=[a-z0-9)%”\"][.!?])\s+(?=[A-Z“\"])", text):
        w = words(x)
        if len(x) < 40 or re.search(BOILER, x.lower()) or (tw and len(w & tw) >= 0.8 * len(w)):
            continue
        if out and len(out) + len(x) > limit:
            break
        out = f"{out} {x}".strip()
        if len(out) > limit:
            return out[:limit].rsplit(" ", 1)[0] + "…"
    return out


def describe(d):
    """What is happening, in the source's own opening words: feed summary, then the article itself, then Yahoo's copy of the story."""
    got = "" if "news.google" in d["link"] else gist(d.get("summ", ""), d["title"])     # Google's summary is only a list of headlines
    if len(got) >= 60:
        return got
    link = d["link"]
    if not re.search(r"news\.google|sec\.gov|github|yahoo\.com/quote", link):
        try:
            page = requests.get(link, headers={"User-Agent": "Mozilla/5.0 news-radar"}, timeout=10).text[:600000]
            got = gist(" ".join(re.findall(r"(?is)<p[^>]*>(.*?)</p>", re.sub(r"(?is)<(script|style|nav|footer|header)\b.*?</\1>", " ", page))[:25]), d["title"])
            m = re.search(r'(?is)<meta[^>]+(?:name|property)="(?:og:)?description"[^>]+content="([^"]{60,})"', page)
            got = got if len(got) >= 60 else gist(m.group(1)) if m and len(words(m.group(1)) & words(d["title"])) >= 2 else ""
            if len(got) >= 60:
                return got
        except Exception:
            pass
    try:
        import yfinance as yf
        for x in yf.Search(re.sub(r" - [^-]+$", "", d["title"])[:90], max_results=1, news_count=5).news + (yf.Ticker(d["ticks"][0]).news if d["ticks"] and not d.get("group") else []):
            c = x.get("content") or x
            if len(words(c.get("title", "")) & words(d["title"])) >= max(3, 0.5 * len(words(d["title"]))):
                got = gist(c.get("summary") or c.get("description") or "", d["title"])
                if len(got) >= 60:
                    return got
    except Exception:
        pass
    return ""


def big_num(x):
    return next((f"{x / k:.2f}{u}" for k, u in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")) if x >= k), f"{x:.0f}")


def ticker_facts(t):
    """(detail lines, what the company does)"""
    import yfinance as yf
    y, info = yf.Ticker(t + "-USD" if t in COINSET else t), {}
    try:
        info = y.info or {}
    except Exception:
        pass
    try:
        px, prev = info.get("regularMarketPrice"), info.get("regularMarketPreviousClose")
        vol, avg, cap = info.get("regularMarketVolume"), info.get("averageDailyVolume3Month"), info.get("marketCap")
        if not px:
            f = y.fast_info
            px, prev, vol, avg, cap = f["lastPrice"], f["previousClose"], f["lastVolume"], f["threeMonthAverageVolume"], f["marketCap"]
    except Exception:
        return [], ""
    rows = [f"**Price:** ${px:,.2f}"] if px else []
    if px and prev:
        rows.append(f"**Today:** {100 * (px / prev - 1):+.2f}%")
    for k, n in (("preMarketPrice", "Pre-market"), ("postMarketPrice", "After hours")):
        if info.get(k) and px and info.get("marketState", "").startswith(k[:3].upper()):
            rows.append(f"**{n}:** ${info[k]:,.2f} ({100 * (info[k] / px - 1):+.1f}%)")
    if vol:
        rows.append(f"**Volume:** {big_num(vol)}" + (f" ({vol / avg:.1f}x normal)" if avg else ""))
    if cap:
        rows.append(f"**Mkt cap:** {big_num(cap)}")
    if (info.get("shortPercentOfFloat") or 0) >= 0.1:
        rows.append(f"**Shorted:** {100 * info['shortPercentOfFloat']:.0f}% of float")
    about = re.split(r"(?<=[a-z)])\.\s+(?=[A-Z])", info.get("longBusinessSummary") or "")[0]
    return rows, (about[:200].rsplit(" ", 1)[0] + "…" if len(about) > 200 else about)


def chat_link(text):
    """Claude chat link with nothing to encode: Discord turned %20 into literal text in the chat box, which cost Sako usage (Dec 30). Words, dots and plus signs only."""
    text = text.replace("%", " pct ").replace("&", " and ").replace("'", "").replace("\u2019", "")
    return "https://claude.ai/new?q=" + "+".join(re.sub(r"[^A-Za-z0-9.\- ]+", " ", text).split())


def ask_claude(d):
    """A short question about this alert. Never mentions what Sako owns: links can end up in logs. No RUNBOOK read: that doc is long and every click paid for it."""
    title = re.sub(r"\s+", " ", re.sub(r"[*_`]", "", d["title"])).strip()[:110].rsplit(" ", 1)[0] if len(d["title"]) > 110 else re.sub(r"[*_`]", "", d["title"])
    return chat_link(f"{' '.join(d['ticks'][:4]) or 'Market'} news. {title}. Explain simply in under 120 words. Why is it moving, is it priced in, the main risk, what to watch next. Check price and latest news. Research only.")


def build_card(d):
    ticks, facts, about = d["ticks"], [], ""
    what = d.get("what") or describe(d)
    if ticks and not d.get("group"):
        try:
            facts, about = ticker_facts(ticks[0])
        except Exception as e:
            print("facts error", ticks[0], str(e)[:80])
    title = re.sub(r"[\[\]]", "", d["title"])[:240]
    body = (d["banner"] + "\n" if d.get("banner") else "") + (d["fresh"] + "\n" if d.get("fresh") else "") + f"### {'Watch: ' if d.get('group') else ''}{' ・ '.join(ticks[:9]) or 'Big picture'}\n**[{title}]({d['link']})**"
    if what:
        body += f"\n\n**What's happening**\n{what}"
    if d.get("plain"):
        body += f"\n\n**In plain words**\n{d['plain']}"
    if about and ticks[0] not in HOLDINGS:
        body += f"\n\n**Who they are**\n{about}"
    if any(t in HOLDINGS for t in ticks) and not d.get("group"):
        body += "\n\n👜 **You own " + ", ".join(t for t in ticks if t in HOLDINGS) + "**"
    if (mine := [t for t in ticks if t in MINE and t not in HOLDINGS]) and (d.get("banner") or not d.get("group")):
        body += "\n\n👀 **On your list: " + ", ".join(mine[:6]) + "**"
    body = body[:2600] + f"\n\n💬 **[Claude chat]({ask_claude(d)})**"
    fields = [dict(name=n, value=v[:1000], inline=True) for n, v in d.get("extra", [])]
    if facts:
        fields.append(dict(name=f"{ticks[0]} details", value="\n".join("> " + r for r in facts), inline=True))
    if d.get("read"):
        fields.append(dict(name="Our read", value="\n".join("> " + r for r in d["read"])[:1000], inline=True))
    return dict(author=dict(name=f"{d['src']} · {d['tag']}" + (f" · {d['when']}" if d.get("when") else "")), description=body[:4090], color=d["color"], fields=fields,
                footer=dict(text="News Radar · unverified · research only"))


# ------------------------- EVENT PLAYS (Sako, Dec 29: the US struck Cuba, Sherritt ran 92% and the radar said nothing) -------------------------
# Three gaps closed: (1) a world event had no topic, so its headlines were thrown away; (2) only SEC-registered names were known, so Toronto and OTC stocks
# did not exist; (3) nothing followed a stock after it was flagged (XRX: looked at near $1.07, doubled a week later without a word).
EV_PER_DAY, EV_OUTLETS, BIG_PER_DAY = 3, 4, 3
BIG_MOVE, BIG_MIN_USD = 20.0, 1e5          # a headline about a stock we don't know: only if it really moved this much, on this much traded money
PLAY_UP, PLAY_BACK, PLAYS_PER_DAY = (50, 100, 200, 400), 30, 4       # follow-up posts: % since flagged, and % given back from the high
COUNTRIES = {c: rf"\b({rx})\b" for c, rx in {
    "Cuba": "cuban?s?|havana", "Venezuela": "venezuelan?s?|caracas", "Greenland": "greenland", "Panama": "panama", "Colombia": "colombian?s?", "Argentina": "argentin(a|e|ian)s?",
    "Ukraine": "ukrain(e|ian)s?|kyiv", "Russia": "russian?s?|moscow|kremlin", "Iran": "iran(ian)?s?|tehran", "Iraq": "iraqi?s?|kurdistan", "Syria": "syrian?s?", "Lebanon": "lebanon|lebanese",
    "Israel": "israelis?|israel", "Taiwan": "taiwan(ese)?", "North Korea": "north korean?s?|pyongyang", "Mexico": "mexic(o|an)s?", "Bolivia": "bolivian?s?", "Peru": "peru(vian)?s?", "Chile": "chilean?s?",
    "Brazil": "brazil(ian)?s?", "Ecuador": "ecuador(ian|ean)?s?", "Nicaragua": "nicaraguan?s?", "Haiti": "haitian?s?|haiti", "Guyana": "guyan(a|ese)", "Congo": "congo(lese)?|\\bdrc", "Mali": "mali(an)?", "Niger": "niger",
    "Guinea": "guinean?s?", "Burkina Faso": "burkina faso", "Ghana": "ghana(ian)?s?", "Nigeria": "nigerian?s?", "Libya": "libyan?s?", "Sudan": "sudan(ese)?", "Zimbabwe": "zimbabwean?s?", "Zambia": "zambian?s?",
    "Mozambique": "mozambi(que|can)s?", "South Africa": "south african?s?", "Kazakhstan": "kazakh(stan)?s?", "Mongolia": "mongolian?s?", "Myanmar": "myanmar", "Indonesia": "indonesian?s?", "Philippines": "philippines?|filipino",
    "Pakistan": "pakistani?s?", "Afghanistan": "afghan(istan)?s?", "Belarus": "belarus(ian)?s?", "Serbia": "serbian?s?", "Cyprus": "cypr(us|iot)s?", "Yemen": "yemeni?s?|houthis?"}.items()}
EV_WORDS = r"military|air ?strikes?|strikes?|struck|bomb\w*|troops|invasion|invad\w+|regime|coup|blockade|sanction\w*|embargo|nationali[sz]\w+|expropriat\w+|ceasefire|peace deal|leaders?hip|exile|mines?\b|export ban|annex\w*|takeover|ultimatum|overthrow\w*|oust\w*|captur\w+"
EV_DONE = (r"\b(struck|strikes?|airstrikes?|bomb(s|ed)|launch(es|ed)|invad(es|ed)|seiz(es|ed)|captur(es|ed)|oust(s|ed)|toppl(es|ed)|overthrow[ns]?|lift(s|ed)|eas(es|ed)|impos(es|ed)|nationali[sz](es|ed)|sign(s|ed)|agree[sd]?|reopen(s|ed)|"
           r"annex(es|ed)|collaps(es|ed)|resign(s|ed)|bans|banned|halt(s|ed)|declar(es|ed))\b")
EV_TALK = r"\b(threat\w*|warn\w*|weigh\w*|consider\w*|mull\w*|press(es|ed|ure|uring)|talks|negotiat\w*|sources say|plans?|planning|prepar\w+|ultimatum|could|may|might|urg(es|ed)|demand\w*|reportedly|offers?|seeks?|build-?up)\b"
EV_NOT = r"mark cuban|strikes? (a |an )?(\w+ )?(deal|agreement|partnership|gold|oil)\b|cuban (sandwich|cigar)|world cup|football|soccer|baseball|olympic|recipe|tourist|earthquake|hurricane|(workers?|union|teachers?|pilots?|rail|port|nurses?|doctors?).{0,25}strikes?|panama city beach|\d+ years ago|anniversary|obituary"
# known close ties, checked by hand. Everything else is looked up live
EV_SEEDS = {"Cuba": "S.TO SHERF", "Venezuela": "GDRZF", "Panama": "FM.TO", "Greenland": "GRML CRML", "Ukraine": "KYIV", "Argentina": "YPF GGAL", "Colombia": "EC", "Congo": "IVN.TO", "Niger": "GLO.TO"}
PLAY_SEEDS = [("XRX", 1.07, "2026-12-21", "paper backups against AI hackers")]       # Sako and Claude looked at it here on Dec 22
SHARES_OF = re.compile(r"\b(?:[Ss]hares|[Ss]tock) (?:of|in) (?:(?:[Tt]he |Canad\w+|Austral\w+|British |US |U\.S\. )?[a-z\- ]*)((?:[A-Z][\w&.\-]+ ?){1,3})")
OF_SHARES = re.compile(r"((?:[A-Z][\w&.\-]+ ){1,4})(?:[Ss]hares|[Ss]tock)\b")
BIG_WORDS = r"\b(doubl(e|es|ed|ing)|tripl(e|es|ed)|soar(s|ed|ing)?|skyrocket(s|ed)?|rocket(s|ed)?|surg(e|es|ed|ing)|explod(e|es|ed)|jump(s|ed)?)\b|\b(up|climbs?|rises?|gains?) [2-9]\d(\.\d+)?%|\b1\d\d%"
SYM = re.compile(r"[A-Z]{1,5}(\.(TO|V|CN|NE|L|AX))?")
GENERIC = set("mining oil gold silver nickel copper uranium lithium tech chip chips defense crypto bank banks airline airlines cruise cannabis quantum space nuclear retail energy penny meme ai miner miners".split())
NOT_NAME = set("why us u.s the these a an canadian american chinese european global ai small-cap penny otc nasdaq nyse tsx how what is are this exclusive breaking watch premarket".split())


def outlet(title, srcl):
    return (title.rsplit(" - ", 1)[1] if " - " in title else re.sub(r"https?://(www\.)?([^/]+).*", r"\2", srcl)).lower().strip()[:40]


def event_of(title):
    """(country, "done" | "talk") when a headline is about a government-size event in a country, else None."""
    low = outlet_off(title).lower()
    if re.search(EV_NOT, low) or not re.search(EV_WORDS, low):
        return None
    hits = sorted((re.search(rx, low).start(), c) for c, rx in COUNTRIES.items() if re.search(rx, low))
    if not hits:
        return None
    # "US strikes Cuba": the country the thing happens to usually comes last ("Israel strikes Iran", "Russia invades Ukraine")
    kind = "talk" if re.search(EV_TALK, low) else "done" if re.search(EV_DONE, low) else None
    return (hits[-1][1], kind) if kind else None


def event_note(st, title, link, pub, srcl, now):
    got = None if foreign(title) else event_of(title)
    if got:
        c, kind = got
        e = st["ev"].setdefault(f"{c}|{kind}", dict(src=[], best=9, title="", link="", pub=pub, heads=[]))
        o = outlet(title, srcl)
        if o not in [s for s, _ in e["src"]]:
            e["src"].append([o, now])
        src = f"{srcl} {title}".lower()
        tier = 1 if re.search(TIER1, src) else 2 if re.search(TIER2, src) else 3
        if tier <= e["best"]:
            e.update(best=tier, title=title[:220], link=link, pub=pub)
        e["heads"] = (e["heads"] + [title[:200]])[-25:]
    low = outlet_off(title).lower()
    if re.search(BIG_WORDS, low) and re.search(r"\b(shares|stock)\b", low) and not re.search(JUNK, low) and not re.search(LISTY, low) and not foreign(title) and not headline_ticks(title)[0]:
        if len(st["big"]) < 60 and company_names(title):
            st["big"].append(dict(title=title[:220], link=link, pub=pub, src=srcl[:160], t=now))


def company_names(title):
    """Company names a headline ties to a share move, for stocks that are not in the SEC list (Toronto, OTC)."""
    out, title = [], re.sub(r"\([^)]*\)", " ", outlet_off(title)); title = re.sub(r"\s+", " ", title)
    for rx in (SHARES_OF, OF_SHARES):
        for m in rx.findall(title):
            w = m.split()
            while w and re.sub(r"'s$", "", w[0].lower()) in NOT_NAME:
                w.pop(0)
            n = re.sub(r"['’]s$", "", " ".join(w)).strip(" .-")
            if len(n) >= 4 and not all(x in PLAINWORDS or x in GENERIC for x in n.lower().split()) and not any(re.fullmatch(rx2, n.lower()) for rx2 in COUNTRIES.values()) and n not in out:
                out.append(n)
    return out[:2]


def find_symbol(name):
    """Yahoo's symbols for a company name, the US/OTC and Toronto ones only. The name has to match, so a vague word finds nothing."""
    import yfinance as yf
    first, out = _norm(name).split()[:1], []
    for x in yf.Search(name, max_results=8, news_count=0).quotes:
        nm = _norm(f"{x.get('longname') or ''} {x.get('shortname') or ''}")
        if x.get("quoteType") == "EQUITY" and first and first[0] in nm.split() and SYM.fullmatch(x["symbol"]) and not re.search(r"\.(NE|L|AX)$", x["symbol"]):
            out.append(x["symbol"])
    return out[:2]


def play_price(t):
    """(price, % today, % over 5 sessions, traded money today, date, split factor by day) from Yahoo's daily bars."""
    import yfinance as yf
    d = yf.Ticker(t).history(period="3mo", auto_adjust=False)
    c = d["Close"].dropna()
    if len(c) < 7:
        return None
    sp = [(i.date().isoformat(), float(v)) for i, v in d.get("Stock Splits", c * 0).items() if v]
    return dict(px=float(c.iloc[-1]), day=100 * (c.iloc[-1] / c.iloc[-2] - 1), week=100 * (c.iloc[-1] / c.iloc[-6] - 1), usd=float(c.iloc[-1] * d["Volume"].loc[c.index[-1]]),
                date=c.index[-1].date().isoformat(), splits=sp, days=[i.date().isoformat() for i in c.index])


def find_plays(country, heads):
    """Stocks really tied to a country: checked by hand, named in its headlines, or listed by Yahoo on its news AND describing the country in their own business summary."""
    import yfinance as yf
    rx, score = COUNTRIES[country], {t: 5 for t in EV_SEEDS.get(country, "").split()}
    for h in heads:
        for n in company_names(h):
            for t in find_symbol(n):
                score[t] = score.get(t, 0) + 3
    for x in yf.Search(country, max_results=8, news_count=40).news:
        if re.search(rx, (x.get("title") or "").lower()):
            rel = [t for t in x.get("relatedTickers") or [] if SYM.fullmatch(t) and t not in ("SPY", "QQQ", "DIA", "CME", "CL", "GC")]
            for t in rel if len(rel) <= 4 else []:            # a market wrap lists everything and means nothing
                score[t] = score.get(t, 0) + 1
    for t in sorted(score, key=lambda t: -score[t])[:10]:
        if score[t] >= 5:
            continue
        try:
            if re.search(rx, (yf.Ticker(t).info.get("longBusinessSummary") or "").lower()):
                score[t] += 2
        except Exception:
            pass
    return [t for t, s in sorted(score.items(), key=lambda x: -x[1]) if s >= 3][:5]


def play_line(t, q):
    tag = "🔴 already ran" if max(q["day"], q["week"]) >= 20 else "🟠 moving" if max(abs(q["day"]), abs(q["week"])) >= 7 else "🟢 hasn't moved"
    return f"**{t}** ${q['px']:,.2f} · last day {q['day']:+.1f}% · 5 days {q['week']:+.1f}% · {tag} (price from {q['date'][5:]})"


def first_px(q, now):
    """Today's price while the market is open, else None: a play flagged at night is scored from the first price he could really trade at."""
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    return q["px"] if q["date"] == et.date().isoformat() and (9, 30) <= (et.hour, et.minute) < (16, 0) else None


def track_play(st, t, px, day, why):
    if t not in [p["tick"] for p in st["plays"]]:
        st["plays"] = (st["plays"] + [dict(tick=t, px=px, day=day, why=why[:120], best=0.0, hit=0, back=False)])[-40:]


def events_ready(st, now):
    """Events that just became big: enough different sites, one of them a major one, and clearly more than that country usually gets."""
    out, today = [], dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5))).date().isoformat()
    for k, e in list(st["ev"].items()):
        e["src"] = [s for s in e["src"] if now - s[1] < (6 if k.endswith("done") else 24) * 3600]
        if not e["src"]:
            del st["ev"][k]; continue
        n, hist = len(e["src"]), st["ev_base"].setdefault(k, {})
        usual = [v for d, v in hist.items() if d < today][-7:]
        hist[today] = max(hist.get(today, 0), n)
        st["ev_base"][k] = dict(sorted(hist.items())[-8:])
        if k.endswith("talk") and now - st["ev_sent"].get(k.replace("talk", "done"), 0) < 7 * 86400:
            continue                                  # it already happened: talk about it is not early any more
        if n >= EV_OUTLETS and e["best"] <= 2 and (len(usual) < 3 or n >= 2 * sum(usual) / len(usual)) and now - st["ev_sent"].get(k, 0) > (3 if k.endswith("done") else 7) * 86400:
            out.append((k.endswith("done"), n, k, e))
    return sorted(out, key=lambda x: (-x[0], -x[1]))


def event_watch(st, now):
    for _, n, k, e in events_ready(st, now)[:2]:
        if st["ev_n"] >= EV_PER_DAY:
            return
        country, kind = k.split("|")
        plays = find_plays(country, e["heads"])
        st["ev_sent"][k] = now
        rows = []
        for t in plays:
            q = play_price(t)
            if q:
                rows.append((t, q))
        if not rows:
            print("event without a listed play", k, n); continue
        st["ev_n"] += 1
        for t, q in rows:
            track_play(st, t, first_px(q, now), q["date"], f"{country}: {outlet_off(e['title'])}")
        done = kind == "done"
        send(dict(ticks=[t for t, _ in rows], group=True, title=e["title"], link=e["link"], summ="", src="🌍 World event", when=ago(e["pub"], now), tag="IT HAPPENED" if done else "STILL A RUMOR",
                  fresh="🌍 **EVENT PLAY**", plain=f"{'This just happened' if done else 'This is still talk'} and {n} news sites are on it. These listed companies have business or news links to {country}. "
                  + ("The early part may already be over." if done else "It may never happen, and it could hurt these stocks instead of helping them."),
                  extra=[(f"Tied to {country}", "\n".join(play_line(t, q) for t, q in rows))], read=["A link to the news, not a direction: check if it helps or hurts", "Small stocks can lose most of their value"], color=RED if done else BLUE))


def big_watch(st, now):
    """A headline says a stock we have never heard of doubled: find it on Yahoo, check the move is real, post it."""
    st["big_seen"] = {n: v for n, v in st["big_seen"].items() if now - v < 3 * 86400}
    todo, st["big"] = st["big"][:6], st["big"][6:]
    for h in todo:
        for n in company_names(h["title"]):
            if n.lower() in st["big_seen"] or st["big_n"] >= BIG_PER_DAY or now - h["pub"] > 14 * 3600:
                continue
            st["big_seen"][n.lower()] = now
            rows = [(t, q) for t in find_symbol(n) for q in [play_price(t)] if q]
            hot = [(t, q) for t, q in rows if abs(q["day"]) >= BIG_MOVE and q["usd"] >= BIG_MIN_USD and now - dt.datetime.fromisoformat(q["date"]).timestamp() < 4 * 86400]
            if not hot or all(t in [p["tick"] for p in st["plays"]] for t, _ in hot):
                continue                              # no real move, or it already had its card
            st["big_n"] += 1
            for t, q in hot:
                track_play(st, t, first_px(q, now), q["date"], outlet_off(h["title"]))
            send(dict(ticks=[t for t, _ in hot], title=h["title"], link=h["link"], summ="", src=source_label(h["src"] + " " + h["link"]), when=ago(h["pub"], now), tag="BIG MOVE, NEW NAME", fresh="🆕 **NOT ON OUR LIST**",
                      plain="A stock the radar did not know just made a big move, and this headline names it.", extra=[("Prices", "\n".join(play_line(t, q) for t, q in rows))],
                      read=["The first jump is already over", "Followed from here"], color=GREEN if hot[0][1]["day"] > 0 else RED))


def play_step(p, q):
    """What to say about a followed stock now: ("up", %), ("back", % now), ("end", % now) or None. Updates p."""
    f = 1.0
    for d, v in q["splits"]:
        if d > p["day"]:
            f *= v                                    # Yahoo rewrites old prices after a split, so the flagged price has to move too
    g = 100 * (q["px"] / (p["px"] / f) - 1)
    p["best"] = max(p["best"], g)
    lvl = max((x for x in PLAY_UP if g >= x), default=0)
    if len([d for d in q["days"] if d > p["day"]]) >= 20:
        return "end", g
    if lvl > p["hit"]:
        p["hit"], p["back"] = lvl, False
        return "up", g
    if p["hit"] and not p["back"] and (100 + g) <= (100 + p["best"]) * (1 - PLAY_BACK / 100):
        p["back"] = True
        return "back", g
    return None


def follow_plays(st, now):
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    if et.weekday() >= 5 or not (9, 45) <= (et.hour, et.minute) <= (16, 20) or now - st.get("plays_t", 0) < 1500:
        return
    st["plays_t"] = now
    if not st.get("plays_seeded"):
        st["plays_seeded"] = True
        for s in PLAY_SEEDS:
            track_play(st, *s)
    t0 = time.time()
    for p in sorted(st["plays"], key=lambda p: p.get("chk", 0)):      # longest unchecked first; 40 seconds at most, so the news never waits
        if st["play_n"] >= PLAYS_PER_DAY or time.time() - t0 > 40:
            return
        p["chk"] = now
        try:
            q = play_price(p["tick"])
        except Exception:
            continue
        if not q or q["date"] < et.date().isoformat():
            continue
        if p["px"] is None:
            p.update(px=q["px"], day=q["date"])
            continue
        was = dict(p); got = play_step(p, q)
        if not got:
            continue
        what, g = got
        if what == "end":
            st["plays"].remove(p); st["play_log"] = (st["play_log"] + [round(g, 1)])[-200:]
        st["play_n"] += 1
        log = st["play_log"]
        head = {"up": f"{p['tick']} is up {g:.0f}% since we flagged it", "back": f"{p['tick']} is giving it back: {g:+.0f}% since flagged, was {p['best']:+.0f}%", "end": f"{p['tick']} result after 20 sessions: {g:+.0f}% (best {p['best']:+.0f}%)"}[what]
        send(dict(ticks=[p["tick"]], title=head, link=f"https://finance.yahoo.com/quote/{p['tick']}", summ="", what=f"Flagged {was['day']} at ${p['px']:,.2f} on: {p['why']}. Now ${q['px']:,.2f}.", src="🧾 Following a play", when="", tag={"up": "STILL RUNNING", "back": "FADING", "end": "RESULT"}[what],
                  plain={"up": "The move kept going after our first alert. That is a fact about the past, not a reason to chase.", "back": f"It has dropped {PLAY_BACK}% or more from its high since the alert.", "end": f"{len(log)} plays scored so far, {sum(x > 0 for x in log)} finished up, middle result {sorted(log)[len(log) // 2]:+.0f}%." if log else ""}[what],
                  read=[], color=GREEN if what == "up" or g > 0 and what == "end" else RED))


def play_watch(st, now):
    for part, job in (("event", event_watch), ("big move", big_watch), ("follow plays", follow_plays)):
        try:
            job(st, now)
        except Exception as e:
            print(part, "error", str(e)[:160])


def theme_rows(bars, spy, now):
    """bars: {ticker: [(time, price)] hourly, 5 days}. Per theme: middle stock's move today and over 5 days, and its strongest names."""
    et = dt.timezone(dt.timedelta(hours=-5)); today = dt.datetime.fromtimestamp(now, et).date()

    def moves(t):
        b = bars.get(t) or []
        old = [p for x, p in b if dt.datetime.fromtimestamp(x, et).date() < today and dt.datetime.fromtimestamp(x, et).hour < 16]
        return (100 * (b[-1][1] / old[-1] - 1), 100 * (b[-1][1] / old[0] - 1)) if old and dt.datetime.fromtimestamp(b[-1][0], et).date() == today else None
    rows, mid = [], lambda v: sorted(v)[len(v) // 2] if len(v) % 2 else sum(sorted(v)[len(v) // 2 - 1:len(v) // 2 + 1]) / 2
    for name, _, names in LINKS:
        mv = {t: m for t in dict.fromkeys(names.split()) if t not in COINSET and (m := moves(t))}
        if len(mv) >= 3:
            peak = [100 * (bars[t][-1][1] / max(p for x, p in bars[t] if dt.datetime.fromtimestamp(x, et).date() == today) - 1) for t in mv]
            rows.append(dict(name=name, off=mid(peak), day=mid([m[0] for m in mv.values()]), week=mid([m[1] for m in mv.values()]), mv=mv))
    return rows


def theme_stage(row, fresh_news):
    """Plain label for how far along a theme is. My own cut-offs, not a tested signal."""
    d, w = row["day"], row["week"]
    if d <= -2:
        return "🔴 Falling"
    if row.get("off", 0) <= -5:
        return f"🔴 Fading: {-row['off']:.0f}% off today's high"
    if w >= 20:
        return "🟠 Late: already up a lot this week"
    if d >= 2 and w >= 8:
        return "🟢 Running"
    if d >= 1 and fresh_news:
        return "🟢 Early: fresh news, small move so far"
    return ("⚪ Small move" if fresh_news else "⚪ Moving, no clear news") if abs(d) >= 1.5 else "⚪ Quiet"


def follow_rates(closes):
    """closes: {ticker: [daily closes, oldest first, same dates]}. Per theme and stock: of the days the REST of the group rose 2%+ (vs SPY), how often this
    stock rose 1%+ too. {theme: {ticker: [percent, days]}}"""
    ret = lambda v: [100 * (b / a - 1) if a and b else None for a, b in zip(v, v[1:])]
    spy = ret(closes["SPY"])
    x = {t: [None if r is None or q is None else r - q for r, q in zip(ret(v), spy)] for t, v in closes.items()}
    out = {}
    for name, _, names in LINKS:
        g = [t for t in dict.fromkeys(names.split()) if t in x]
        if len(g) < 4:
            continue
        for t in g:
            days = hit = 0
            for i in range(len(spy)):
                o = sorted(x[k][i] for k in g if k != t and x[k][i] is not None)
                if x[t][i] is None or len(o) < 3 or o[len(o) // 2] < 2:
                    continue
                days += 1; hit += x[t][i] >= 1
            if days >= 8:
                out.setdefault(name, {})[t] = [round(100 * hit / days), days]
    return out


def not_moved(row, rates):
    """Stocks in a running theme that barely moved, although they usually follow it. Info only: in a 3-year test (Dec 2026) such names
    beat the market over the next 5 days only 47% of the time, so "hasn't moved yet" is NOT a reason to buy."""
    if row["day"] < 2 and row["week"] < 8:
        return []
    out = []
    for t, (d, w) in row["mv"].items():
        f = rates.get(row["name"], {}).get(t)
        if f and f[0] >= 65 and d < max(1, row["day"] / 3) and w < row["week"] / 3:
            out.append((t, d, w, f[0]))
    return sorted(out, key=lambda x: -x[3])[:4]


# ------------------------- NEW THEME SCAN (Sako, Dec 30: every 30 minutes; the auto-scan only looked at 10:15 and 3:10) -------------------------
SCAN_EVERY, SCAN_PCT, SCAN_USD, SCAN_MAX_CAP, SCAN_PER_DAY = 1790, 8.0, 2e6, 2e10, 5
SCAN_SKIP = r"biotech|drug manufact|shell compan|exchange traded|asset management|closed-end"      # these jump one by one, on their own news
SCAN_BROAD = r"^software|information technology|medical (device|instrument)|^banks|specialty|conglomerate|internet content|electronic components|semiconductors$"      # big mixed groups: 3 names is chance, 5 is not


def group_up(rows):
    """rows = [(ticker, % today, theme from our list or "", industry)]. Returns {group: [(ticker, %)]} for groups big enough to be a theme."""
    g = {}
    for t, pct, topic, ind in rows:
        name = topic or ind
        if name and not (not topic and re.search(SCAN_SKIP, ind.lower())):
            g.setdefault((name, bool(topic)), []).append((t, pct))
    return {k: sorted(v, key=lambda x: -x[1]) for (k, known), v in g.items() if len(v) >= (5 if not known and re.search(SCAN_BROAD, k.lower()) else 3)}


def theme_scan(st, now):
    """Which kinds of small stocks are jumping together right now? Unlike the board it is not limited to our lists: unknown names are grouped by industry."""
    import yfinance as yf
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    if et.weekday() >= 5 or not (9, 45) <= (et.hour, et.minute) <= (15, 55) or now - st.get("scan_t", 0) < SCAN_EVERY:
        return 0
    st["scan_t"] = now
    q = yf.EquityQuery
    r = yf.screen(q("and", [q("gt", ["percentchange", SCAN_PCT]), q("eq", ["region", "us"]), q("btwn", ["intradaymarketcap", 2e7, SCAN_MAX_CAP]),
                            q("gte", ["intradayprice", 1]), q("gt", ["dayvolume", 100000])]), sortField="percentchange", sortAsc=False, size=150)
    up = [x for x in r["quotes"] if x["symbol"].isalpha() and not (len(x["symbol"]) == 5 and x["symbol"][-1] in "WRU") and x.get("quoteType", "EQUITY") == "EQUITY"
          and (x.get("regularMarketPrice") or 0) * (x.get("regularMarketVolume") or 0) >= SCAN_USD
          and dt.datetime.fromtimestamp(x.get("regularMarketTime") or 0, et.tzinfo).date() == et.date()]
    topics, inds = {t: n for n, _, k in reversed(LINKS + NEWS_TOPICS) for t in k.split()}, st.setdefault("ind", {})
    for x in [x for x in up if x["symbol"] not in topics and x["symbol"] not in inds][:40]:
        try:
            inds[x["symbol"]] = yf.Ticker(x["symbol"]).info.get("industry") or ""
        except Exception:
            pass                                   # not saved, so the next scan asks again
    if len(inds) > 1500:
        st["ind"] = inds = dict(list(inds.items())[-1000:])
    names = {x["symbol"]: x.get("shortName") or x["symbol"] for x in up}
    groups = group_up([(x["symbol"], x["regularMarketChangePercent"], topics.get(x["symbol"], ""), inds.get(x["symbol"], "")) for x in up])
    st["scanned"] = {k: v for k, v in st.get("scanned", {}).items() if now - v < 30 * 3600}
    if st.get("scan_day") != et.date().isoformat():
        st.update(scan_day=et.date().isoformat(), scan_n=0)
    n = 0
    print("theme scan:", len(up), "stocks up", {k: len(v) for k, v in groups.items()})
    for name, g in sorted(groups.items(), key=lambda x: -len(x[1])):
        if name in st["scanned"] or name in st.get("grp", {}) or st["scan_n"] >= SCAN_PER_DAY:
            continue                               # already told him about this group
        st["scanned"][name] = now; st["scan_n"] += 1; n += 1
        h = topic_headline(st, name, now)
        news = (h["title"], h["link"]) if h else next((x for x in (own_headline(st, t, names[t], now) for t, _ in g[:3]) if x), None)
        send(dict(ticks=[t for t, _ in g[:6]], group=True, title=news[0] if news else f"{len(g)} {name} stocks are jumping together", link=news[1] if news else f"https://finance.yahoo.com/quote/{g[0][0]}",
                  summ=h.get("sum", "") if h else "", fresh="🔥 **HAPPENING NOW**", src="Theme scan", when=name, tag="NEW GROUP",
                  plain=f"{len(g)} {name} stocks are up {SCAN_PCT:.0f}% or more today. " + ("The headline above may be the reason." if news else "I found no headline that explains it, so it could be chance."),
                  extra=[("Up today", "\n".join(f"📈 **{t}** {p:+.1f}%" for t, p in g[:8]))], read=["Most group jumps fade, so check the reason first"], color=GREEN), THEME_HOOK)
    return n


def theme_board(st, now):
    """One message in #themes that rewrites itself every 10 minutes. A new one starts each trading day."""
    et = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    if et.weekday() >= 5 or not 7 <= et.hour < 20:
        return
    import yfinance as yf
    names = sorted({t for _, _, k in LINKS for t in k.split() if t not in COINSET} | {"SPY"})
    d = yf.download(names, period="5d", interval="60m", prepost=True, progress=False, auto_adjust=False)["Close"]
    bars = {t: [(x.timestamp(), float(v)) for x, v in d[t].dropna().items()] for t in names if t in d}
    rows = theme_rows(bars, bars.get("SPY"), now)
    day0 = et.date().isoformat()
    if st["rates"].get("day") != day0:                 # once a day: how each stock usually behaves when its group runs
        try:
            c = yf.download(names, period="6mo", interval="1d", progress=False, auto_adjust=True)["Close"]
            c = c[c["SPY"].notna()]
            st["rates"] = dict(day=day0, r=follow_rates({t: [None if v != v else float(v) for v in c[t]] for t in names if t in c}))
        except Exception as e:
            print("follow rates error", str(e)[:120])
    if not rows:
        return
    for r in rows:
        if r["day"] >= 4:
            st["hot"][r["name"]] = now
    rows.sort(key=lambda r: -r["day"])
    pick = []
    for r in [r for r in rows if r["day"] >= 1.5][:8] + [r for r in rows[::-1] if r["day"] <= -1.5][:6]:
        if not any(len(set(r["mv"]) & set(o["mv"])) >= 3 for o in pick) and sum((o["day"] > 0) == (r["day"] > 0) for o in pick) < (5 if r["day"] > 0 else 3):
            pick.append(r)                            # two themes with mostly the same stocks count once
    fields, sums = [], st.get("board_sum", {})
    for r in pick:
        news = topic_headline(st, r["name"], now)
        best = sorted(r["mv"].items(), key=lambda x: -x[1][0] if r["day"] > 0 else x[1][0])[:4]
        text = f"{theme_stage(r, bool(news))}\nToday {r['day']:+.1f}%, 5 days {r['week']:+.1f}% (middle stock)\n" + " · ".join(f"**{t}** {m[0]:+.1f}%" for t, m in best)
        quiet = not_moved(r, st["rates"].get("r", {})) if r["day"] > 0 else []
        if quiet:
            text += "\nHasn't moved: " + " · ".join(f"**{t}** {w:+.0f}% in 5 days (usually follows {f}% of the time)" for t, d_, w, f in quiet)
        if news:
            if news["title"] not in sums:
                sums[news["title"]] = describe(dict(title=news["title"], link=news["link"], summ=news.get("sum", ""), ticks=[best[0][0]], group=True))[:200]
            head = re.sub(r"[\[\]]", "", news["title"])[:140]
            text += f"\n_{ago(news.get('first', news['pub']), now).split(', ')[1]}:_"
            text += f"\n[{head}]({news['link']})" if len(news["link"]) < 420 else "\n" + head
            text += f"\n{sums[news['title']]}" if sums[news["title"]] else ""
        else:
            text += "\nNo headline about it yet"
        fields.append(dict(name=r["name"][:1].upper() + r["name"][1:], value=text[:1020], inline=False))
    st["board_sum"] = dict(list(sums.items())[-60:])
    q = f"Theme check. {' and '.join(r['name'] for r in pick[:4]) or 'No theme'}. Explain simply in under 120 words. What drives each, which is early, which is late, what to watch. Check latest news and prices. Research only."
    card = dict(title=f"Theme board · {et:%a %b %d}", color=PURPLE, fields=fields,
                description=("Which groups of stocks are moving together, and why." if pick else "No group is moving much right now.") + f"\n💬 **[Claude chat]({chat_link(q)})**",
                footer=dict(text=f"Updated {et:%H:%M} ET · refreshes every 10 minutes · research only"))
    body = {"embeds": [card], "username": "News Radar", "allowed_mentions": {"parse": []}}
    day = et.date().isoformat()
    if st.get("board", [None])[0] == day:
        r = requests.patch(f"{THEME_HOOK}/messages/{st['board'][1]}", json=body, timeout=15)
        if r.status_code < 300:
            return
        print("board edit", r.status_code)
        if r.status_code != 404:
            return
    r = requests.post(THEME_HOOK + "?wait=true", json=body, timeout=15)
    if r.status_code < 300:
        st["board"] = [day, r.json()["id"]]
    else:
        print("board post", r.status_code, r.text[:150])


def send(text, hook=""):
    """text = a plain message, or a dict that becomes a card."""
    body = {"content": text[:1990]} if isinstance(text, str) else None
    if body is None:
        me = f"<@{PING_USER_ID}> " if PING_USER_ID and text.get("strong") else ping([] if text.get("group") else text["ticks"])      # strong news always pings
        body = {"content": me + text.get("shout", ""), "embeds": [build_card(text)]}
    hook = hook or WEBHOOK
    if hook:
        r = requests.post(hook, json={**body, "username": "News Radar", "allowed_mentions": {"users": [PING_USER_ID] if PING_USER_ID else []}}, timeout=15)
        if r.status_code >= 400 and "embeds" in body:       # a card Discord refuses still goes out as text
            print("card refused", r.status_code, r.text[:200])
            requests.post(hook, json={"content": f"{body['embeds'][0]['author']['name']}\n{body['embeds'][0]['description']}"[:1990], "username": "News Radar"}, timeout=15)
        time.sleep(1.2)
    else:
        print(json.dumps(body, indent=1, ensure_ascii=False) if "embeds" in body else body["content"], "\n---")


def deliver(card):
    """Grade a card and send it where it belongs. Strong news goes to the main channel too."""
    if isinstance(card, dict):
        try:
            card = grade(card, time.time())
        except Exception as e:
            print("grade error", str(e)[:160])
    to = THEME_HOOK if isinstance(card, dict) and card.get("group") else ""     # news about a group of stocks goes to #themes
    if to and (card.get("shout") or (card.get("g") or {}).get("kind") == "spark" or card.get("policy") and set(card["ticks"]) & HOLDINGS_SET):
        send(card); card = {**card, "shout": "", "strong": False}      # one buzz per story. Graded news, and government decisions that touch his own stocks, show up in the main channel too
    send(card, to)


def ping(ticks):
    return f"<@{PING_USER_ID}> " if PING_USER_ID and any(t in HOLDINGS for t in ticks) else ""


def fetch(url):
    try:
        return url, requests.get(url, headers={"User-Agent": SEC_UA if "sec.gov" in url else "Mozilla/5.0 news-radar", "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"}, timeout=20)
    except Exception as e:
        return url, e


def fetch_all(urls):
    """Dec 31: 4 feeds at a time instead of one after the other, so the extra searches don't slow the radar down. Same order as before."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as pool:
        yield from pool.map(fetch, urls)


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
        st.update(day=today, count=0, night=0, news=0, orig=0, earned=[], moves=0, movers={}, vip={})
    if st.get("lab_day") != today:
        st.update(lab_day=today, bn_n=0, bn_night=0, halt_n=0, coin_n=0, spike_n=0, spiked=[], want={}, ai_n=0, hl_n=0, hunt_n=0, ev_n=0, big_n=0, play_n=0)
    for k0, v0 in (("bn", []), ("bn_n", 0), ("bn_night", 0), ("halt_n", 0), ("ev", {}), ("ev_base", {}), ("ev_sent", {}), ("ev_n", 0), ("big", []), ("big_seen", {}), ("big_n", 0), ("plays", []), ("play_log", []), ("play_n", 0), ("ai_hits", {}), ("gh", {}), ("hl", []), ("hl_done", {}), ("coins", {}), ("sec_q", []), ("rates", {}), ("story", []), ("own_day", {}), ("hot", {}), ("dropped", {}), ("earned", []), ("earn_wait", []), ("feed_ok", {}), ("feed_err", {}), ("orig", 0), ("coin_n", 0), ("spike_n", 0), ("spiked", []), ("want", {}), ("hl_n", 0), ("hunt_n", 0), ("hunted", {}), ("buzz", {}), ("lex", {}), ("looked", {}), ("night", 0), ("news", 0), ("moves", 0), ("vip", {})):
        st.setdefault(k0, v0)
    st["posted"] = [p for p in st["posted"] if now - p["t"] < 24 * 3600]
    spike_watch(st, now)                           # first, before the feeds: speed matters most here
    slow = now - st.get("slow_t", 0) >= SLOW_EVERY
    if slow:
        st["slow_t"] = now

    # 1) collect + classify + group into stories
    gov_cards = []
    stories = []                                   # [classification, words, key, n_sources, link]
    due = [url for url in FEEDS if slow or re.search(r"sec\.gov|globenewswire|prnewswire|businesswire|newswire\.com|nvidianews|war\.gov|fda\.gov|whitehouse|federalreserve\.gov|nasdaqtrader", url) or url in FAST_NEWS]
    due.sort(key=lambda u: not re.search(r"whitehouse\.gov/news|federalreserve|nasdaqtrader", u) and not u in FAST_NEWS)
    for url, r in fetch_all(due):
        try:
            if isinstance(r, Exception):
                raise r
            feed = feedparser.parse(r.content)
            st["feed_err"][url] = "" if feed.entries else f"HTTP {r.status_code}" + (": " + " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(style|script).*?</\1>", "", r.text)).split())[:90] if "sec.gov" in url else "") if r.status_code != 200 else "empty"
            if r.status_code != 200:
                continue
        except Exception as e:
            st["feed_err"][url] = type(e).__name__
            print("feed error", url, e); continue
        if feed.entries or feed.feed.get("title"):       # a quiet feed is not a broken one
            st["feed_ok"][url] = now
        if "nasdaqtrader" in url:
            for e in feed.entries[:60]:                # every entry has the same link, so the key is stock + time
                key = hashlib.sha1(f"halt {e.get('title', '')} {e.get('ndaq_haltdate', '')} {e.get('ndaq_halttime', '')}".encode()).hexdigest()
                if key in seen:
                    continue
                seen.add(key); seen_order.append(key)
                try:
                    card = None if first_run else halt_card(e, now)
                    if card and st["halt_n"] < 12:
                        st["halt_n"] += 1; gov_cards.append(card); deliver(card)
                except Exception as ex:
                    print("halt error", str(ex)[:120])
            continue
        official = "sec.gov" in url or "war.gov" in url
        for e in feed.entries[:100 if official else 60]:
            key = hashlib.sha1((e.get("link") or e.get("title", "")).encode()).hexdigest()
            if key in seen:
                continue
            seen.add(key); seen_order.append(key)
            p0 = e.get("published_parsed") or e.get("updated_parsed")
            if official:                               # filings and contract lists are opened and read, not judged by their title
                if fresh(e, now, 8 if "war.gov" in url else 1) and not first_run:
                    rank = 3 if "war.gov" in url else sec_worth(e.get("title", ""), e.get("summary", ""))
                    if rank:
                        st["sec_q"].append(dict(rank=rank, title=e.get("title", ""), link=e.get("link", ""), summary=e.get("summary", "")[:3000], pub=calendar.timegm(p0), src=url))
                continue
            if p0 and not first_run and white_house(e.get("title", ""), url):
                try:
                    card = gov_alert(st, e.get("title", ""), e.get("summary", ""), e.get("link", ""), url, calendar.timegm(p0), now)
                    if card:
                        gov_cards.append(card); deliver(card)      # now, not after the other 200 feeds
                except Exception as ex:
                    print("white house error", str(ex)[:120])
            if p0 and not first_run and fresh(e, now, 10) and not white_house(e.get("title", ""), url):
                try:
                    big_note(st, e.get("title", ""), re.sub("<[^>]+>", " ", e.get("summary", "")), e.get("link", ""), url, calendar.timegm(p0), now)
                except Exception as ex:
                    print("big news error", str(ex)[:120])
            if fresh(e, now):
                buzz_note(st, e.get("title", ""), url, now)
                note_ai(st, e.get("title", ""), e.get("link", ""), url, now)
                event_note(st, e.get("title", ""), e.get("link", ""), calendar.timegm(p0), url, now)
                hl_note(st, e.get("title", ""), e.get("link", ""), calendar.timegm(e.get("published_parsed") or e.get("updated_parsed")), url, now, summ=e.get("summary", ""))
            c = classify(e.get("title", ""), re.sub("<[^>]+>", " ", e.get("summary", "")), url)
            if not c:
                continue
            c["sum"] = e.get("summary", "")[:3000]
            c["pub"] = calendar.timegm(p0) if p0 else now
            c["first"] = first_out(st, c["title"], c["pub"], now)
            c["when"] = ago(calendar.timegm(p0), now) if p0 else ""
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

    alerts, gov_new = official_alerts(st, now), []
    # 4) SCOOP alerts: credible early stories, posted before the stock moves
    for c, w, k, n, link in stories:
        if c["kind"] == "THEME" and not c["tick"] and (big_news(c["title"], "", link) or {}).get("kind") == "cyber":
            continue                                    # the company that was hacked is the news: big_ready() has it
        if c["kind"] in ("THEME", "RUMOR") and not c["tick"]:
            topic = headline_ticks(c["title"])[1]
            if topic and gov_dup(st, topic, c["title"], now):
                continue                                # the White House card for this is already out
            st["topic_t"] = {x: v for x, v in st.get("topic_t", {}).items() if now - v < 12 * 3600}
            if topic in st["topic_t"] and not (re.search(DECISIVE, c["title"].lower()) and now - st["topic_t"][topic] > 600):
                continue
            if topic and is_scoop(c, n) and not already(w, k):
                st["topic_t"][topic] = now
                if c.get("policy"):
                    gov_new.append(dict(t=now, pub=c["pub"], topic=topic, title=outlet_off(c["title"])[:220], link=link))
        if is_scoop(c, n) and not already(w, k):
            if now - c.get("first", now) > NEW_SECS:
                continue                                # old news or a rewrite of it. If stocks still move on it, headline_watch() posts it as STILL MOVING
            if c["kind"] == "DEAL" and c["tick"] and money_value(MONEY.search(c["money"])) and 0 < 100 * money_value(MONEY.search(c["money"])) / max(cap_of(t) or 1e15 for t in c["tick"][:1]) < 0.3 and c["tick"][0] in WATCH:
                continue                                # e.g. a $400M order is 0.01% of Nvidia
            if c["kind"] == "DEAL" and c["tick"] and not any(t in WATCH for t in c["tick"]):
                if re.search(LOAN, c["title"], re.I) or 0 < max(cap_of(t) for t in c["tick"][:3]) < HL_MIN_CAP:
                    continue                            # borrowing money is not a win; under $100M is too small
                amt = money_value(MONEY.search(c["money"]))
                pcts = [100 * amt / cap_of(t) for t in c["tick"][:3] if cap_of(t)]
                if pcts and max(pcts) < MIN_DEAL_PCT:
                    continue                            # pocket change for that company
                c["pct"] = max(pcts) if pcts and max(pcts) <= 1000 else 0
            alerts.append((5 + n + (3 - c["tier"]) + (3 if c["kind"] == "RUMOR" else 0)
                           + (15 if c["kind"] == "RUMOR" and c["stage"] == 2 else 0)
                           + (15 if any(t in HOLDINGS for t in c["tick"]) else 0)
                           + (15 if c["kind"] == "THEME" and re.search(r"\b(house|senate|congress|president|trump)\b", c["title"].lower())
                              and re.search(r"\b(pass(es|ed)?|signs?|signed|vetoe?[sd]?|approves?)\b", c["title"].lower()) else 0),
                           eli5_scoop(c, n, link),
                           (w, k, c["tick"], c["title"]), None, None, "orig" if original(c) else "news"))

    # 4b) BIG NEWS BY KIND: whatever the older rules did not take
    try:
        mine = set(BN_RANK)                             # cards this part sent itself are compared inside big_ready()
        taken = [(set(p["w"]), p["k"][1]) for p in st["posted"] if p["k"][1] not in mine] + [(a[2][0], a[2][1][1]) for a in alerts if a[2]] + [(set(h["w"]), "") for h in st["hl"] if h.get("shown")] + [(words(c["title"]), "") for c in gov_cards]
        for x, card in big_ready(st, now, taken):
            alerts.append((30, card, (set(x["w"]), (x["key"], x["kind"]), x["ticks"] if not x["topic"] else [], x["title"]), None, None, "vip"))
    except Exception as e:
        print("big news error", str(e)[:160])

    # 5) post within budgets
    et = dt.datetime.utcnow() - dt.timedelta(hours=5)
    market = et.weekday() < 5 and (8, 0) <= (et.hour, et.minute) <= (16, 30)
    st["gov"] = st.get("gov", []) + gov_new         # added after the loop, so two topics in one run don't hide each other
    chosen = pick_alerts(alerts, st, market, (et.hour, et.minute) < (9, 30))
    room = len(chosen)
    for _, text, story, t, side, kind in chosen:
        deliver(text if isinstance(text, dict) else text + "\n_Unverified auto-alert. Research only._")
        if story:
            w, k, tick, title = story
            st["posted"].append({"t": now, "w": sorted(w), "k": list(k), "tick": tick, "title": title})
    # 5a) HEADLINE -> WHO IS MOVING: the main product. Prices every 4-5 minutes.
    if slow or now - st.get("hl_t", 0) >= 240:
        st["hl_t"] = now
        for part, job in (("hunt", lambda: hunt(st, now)), ("new themes", lambda: new_themes(st, now, today))):
            try:
                if part != "hunt" or now - st.get("hunt_t", 0) >= 540:
                    if part == "hunt":
                        st["hunt_t"] = now
                    job()
            except Exception as e:
                print(part, "error", str(e)[:160])
        try:
            print("headline moves posted", headline_watch(st, now), "watching", len(st["hl"]))
        except Exception as e:
            print("headline watch error", str(e)[:160])
    if slow:
        play_watch(st, now)                        # world events, unknown names, and stocks flagged earlier
    # 5b) AI LAB + CRYPTO WATCH (own budget)
    try:
        lab_watch(st, now, today)
    except Exception as e:
        print("lab/coin error", str(e)[:120])
    try:
        early_scan(st, now)                        # groups moving together before the open
    except Exception as e:
        print("premarket scan error", str(e)[:160])
    try:
        theme_scan(st, now)                        # new groups, every 30 minutes
    except Exception as e:
        print("theme scan error", str(e)[:160])
    if THEME_HOOK and now - st.get("board_t", 0) >= 580:
        st["board_t"] = now
        try:
            theme_board(st, now)
        except Exception as e:
            print("theme board error", str(e)[:160])
    # 6) SQUEEZE WATCH (own budget). A failure here must never stop the news alerts.
    if slow:
        try:
            squeeze_watch(st, now, today)
        except Exception as e:
            print("squeeze error", str(e)[:120])
    if slow:
        st["feed_ok"] = {u: t for u, t in st["feed_ok"].items() if u in FEEDS}
        source_check(st, now)
    st["seen"] = seen_order[-SEEN_MAX:]
    json.dump(st, open(STATE_FILE, "w"))
    print(f"stories {len(stories)} alerts {len(alerts)} posted {min(len(alerts), max(0, room))}")


def policy_peek(st, now):
    """The White House page again, between two runs. The next full run sees the same page and stays quiet, because gov_alert() remembers the topic."""
    url = "https://www.whitehouse.gov/news/feed/"
    _, r = fetch(url)
    if isinstance(r, Exception) or r.status_code != 200:
        return 0
    n, seen = 0, set(st["seen"][-3000:])
    for e in feedparser.parse(r.content).entries[:15]:
        p = e.get("published_parsed") or e.get("updated_parsed")
        if p and fresh(e, now, 2) and hashlib.sha1((e.get("link") or e.get("title", "")).encode()).hexdigest() not in seen:
            card = gov_alert(st, e.get("title", ""), e.get("summary", ""), e.get("link", ""), url, calendar.timegm(p), now)
            if card:
                deliver(card); n += 1
    return n


def second_look():
    """The server starts a run about every minute. Checking again in between keeps the gap short: the volume watch from 4:00, all spikes from 9:36."""
    et = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5)))
    if not SLOW_EVERY:
        return
    trading = et.weekday() < 5 and (4, 0) <= (et.hour, et.minute) <= (15, 59)
    for last in (False, True):
        time.sleep(15)
        st = json.load(open(STATE_FILE))
        if "spiked" not in st:
            return
        try:
            policy_peek(st, time.time())               # day and night
        except Exception as e:
            print("policy peek error", str(e)[:160])
        if not trading:
            pass
        elif last and (et.hour, et.minute) >= (9, 36):
            spike_watch(st, time.time())               # includes the volume watch
        else:
            try:
                vol_watch(st, time.time())
            except Exception as e:
                print("volume watch error", str(e)[:160])
        json.dump(st, open(STATE_FILE, "w"))


if __name__ == "__main__":
    main()
    second_look()
