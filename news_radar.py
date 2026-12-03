"""
News radar: reads free news feeds, filters for your tickers/keywords,
scores each headline, and posts new hits to a Discord channel via webhook.
Runs every ~5-10 min on GitHub Actions. Research alerts only - no trading.
"""
import os, re, json, hashlib, time
import feedparser, requests

WEBHOOK = os.environ["DISCORD_WEBHOOK"]          # GitHub secret, never in code
SEC_UA = os.environ.get("SEC_UA", "news-radar contact@example.com")  # SEC requires a UA with email
SEEN_FILE = "seen.json"

WATCH = ("NVDA GOOG META TTWO DRAM AXTI IREN MRVL LITE COHR CBRS ANT ASTS FLY OKLO SYM LEU FRMI "
         "BE FCEL TSLA SPCX INTC ISRG SYK ADSK SPGI AVGO TSM MU AMD NBIS CRWV "
         "LAES ARQQ BTQ QUBT IONQ RGTI QBTS PANW ZS CRWD NET FTNT OKTA BAH LDOS "
         "ALAB CRDO AAOI VRT GEV CEG VST SMR RKLB MDB DELL ORCL MSFT AMZN").split()
# Company names (headlines often use the name, not the ticker)
NAMES = {"nvidia": "NVDA", "alphabet": "GOOG", "google": "GOOG", "meta platforms": "META", "take-two": "TTWO", "axt inc": "AXTI", "iren": "IREN",
         "marvell": "MRVL", "lumentum": "LITE", "coherent": "COHR", "cerebras": "CBRS", "ast spacemobile": "ASTS",
         "firefly": "FLY", "oklo": "OKLO", "symbotic": "SYM", "centrus": "LEU", "fermi": "FRMI",
         "bloom energy": "BE", "fuelcell energy": "FCEL", "intuitive surgical": "ISRG", "stryker": "SYK",
         "autodesk": "ADSK", "s&p global": "SPGI", "broadcom": "AVGO", "tsmc": "TSM", "micron": "MU",
         "nebius": "NBIS", "coreweave": "CRWV", "sivers": "SIVE.ST", "tesla": "TSLA", "spacex": "SPCX", "intel": "INTC", "crowdstrike": "CRWD", "zscaler": "ZS", "palo alto networks": "PANW", "cloudflare": "NET", "fortinet": "FTNT", "okta": "OKTA", "sealsq": "LAES", "arqit": "ARQQ", "ionq": "IONQ", "rigetti": "RGTI", "d-wave": "QBTS", "booz allen": "BAH", "leidos": "LDOS", "astera labs": "ALAB", "credo": "CRDO", "vertiv": "VRT", "ge vernova": "GEV", "constellation energy": "CEG", "vistra": "VST", "nuscale": "SMR", "rocket lab": "RKLB", "mongodb": "MDB", "oracle": "ORCL", "microsoft": "MSFT", "amazon": "AMZN"}
# Big partners whose names make a small company's headline important
GIANTS = r"nvidia|openai|anthropic|spacex|xai|microsoft|google|alphabet|amazon|aws|meta|oracle|apple|tesla|broadcom|department of (defense|energy|war)|nasa|space force"
GOOD = r"agreement|acqui|takeover|merger|buyout|contract|order|award|partnership|collaborat|selected|supply|purchase|raises? (guidance|outlook)|record|approval|added to (the )?(s&p|nasdaq)"
BAD = r"offering|at-the-market|dilut|going concern|guidance cut|lowers? (guidance|outlook)|delay|recall|investigation|subpoena|downgrade|terminat"
RUMOR = r"sources say|sources said|people familiar|according to (people|sources)|reportedly|\btalks\b|report of|\bnears?\b|nearing|- report\b|bloomberg reports|reuters reports|exclusive|rumou?r|\bleak(s|ed)?\b|considering|exploring a sale|weighs"
JUNK = r"motley|zacks|should you|here's what i think|is it a buy|stocks? to buy|smart money|reasons to|what a repeat|could make you|millionaire|pelosi|would be worth|betting big|this \$|\?$"
MAX_POSTS = 12   # per run; best scores first, the rest go in one summary line
SOFT = r"memorandum of understanding|\bmou\b|letter of intent|\bloi\b|collaborat|explore|pilot|permit"
MONEY = re.compile(r"\$\s?(\d+(?:\.\d+)?)\s?(billion|million|bn|mn|b|m)\b", re.I)

FEEDS = [
    "https://nvidianews.nvidia.com/releases.xml",
    "https://www.globenewswire.com/RssFeed/subjectcode/27-Mergers%20And%20Acquisitions/feedTitle/GlobeNewswire",
    "https://www.globenewswire.com/RssFeed/industry/9576-Semiconductors/feedTitle/GlobeNewswire",
    "https://www.prnewswire.com/rss/technology-latest-news/technology-latest-news-list.rss",
    "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&count=100&output=atom",
] + [f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US" for t in WATCH]
# Reddit buzz (rumor stage often shows up here first; treat as unverified)
FEEDS += [f"https://www.reddit.com/r/{r}/new/.rss" for r in ["stocks", "wallstreetbets", "investing", "StockMarket"]]
# Google News search feeds catch stories that aren't press releases (e.g. permits, filings dug up by reporters)
for q in ['"Nvidia" partnership', '"SpaceX" OR "xAI" supplier order', 'Bloom Energy SpaceX', 'TCEQ permit data center',
          # rumor hunters: the "sources say" stage, before it's official
          '"sources say" (acquisition OR merger OR deal OR stake)', '"people familiar" (Nvidia OR OpenAI OR Anthropic OR Microsoft OR Amazon OR Google OR Meta)',
          '"in talks" (AI OR chips OR data center OR nuclear OR satellite)', 'exclusive Reuters technology', 'Bloomberg "is said to"',
          # theme hunters: new narratives like PQC
          'post-quantum OR "quantum-safe" OR "encryption broken"', 'NSA OR CISA advisory encryption', 'Pentagon contract award AI OR space OR drone',
          'DOE OR NRC nuclear award OR approval', 'FDA approval OR "breakthrough designation"', '"added to S&P 500" OR "join the S&P 500" OR "Nasdaq-100"']:
    FEEDS.append("https://news.google.com/rss/search?q=" + requests.utils.quote(q + " when:1d") + "&hl=en-US&gl=US&ceid=US:en")


def load_seen():
    try:
        return set(json.load(open(SEEN_FILE)))
    except Exception:
        return set()


# Big world events with no company named: posted as THEME so we can map who benefits
THEMES = (r"encryption (broken|cracked)|break(s|ing)? (rsa|encryption)|post-quantum|quantum.?safe|quantum (breakthrough|advantage)"
          r"|export (ban|control|restriction)|rare earth|tariff|sanction|chip ban"
          r"|grid (emergency|failure)|blackout|power shortage|data center (moratorium|ban)"
          r"|cyber ?attack|ransomware|data breach|outage"
          r"|executive order|national security|pentagon|nato|invasion|missile|ceasefire|war\b"
          r"|pandemic|outbreak|fda approv|breakthrough designation"
          r"|nuclear (approval|license|deal)|uranium|fusion"
          r"|bitcoin (crash|surge)|stablecoin|crypto (bill|ban)"
          r"|ai (breakthrough|model release)|agi\b")
LISTED = re.compile(r"\((?:nasdaq|nyse|nyse american|amex|otcqb|otcqx|tsx|tsxv|cboe)\s*:\s*([a-z.]{1,6})\)", re.I)


def score(title, summary):
    text = f"{title} {summary}".lower()
    raw = f"{title} {summary}"
    AMBIG = {"BE", "MU", "ANT", "FLY", "SYM", "NET", "ON"}  # tickers that are also normal words
    tickers = [t for t in WATCH if (t not in AMBIG and re.search(rf"\b{t.lower()}\b", text))
               or re.search(rf"\${t}\b|\(\w*:?\s?{t}\)", raw)]
    tickers += [t for name, t in NAMES.items() if re.search(rf"\b{re.escape(name)}\b", text) and t not in tickers]
    giant = re.search(GIANTS, text)
    if re.search(JUNK, title.lower().strip()):
        return None
    good, bad, soft = re.search(GOOD, text), re.search(BAD, text), re.search(SOFT, text)
    rumor = re.search(RUMOR, text)
    money = MONEY.search(f"{title} {summary}")
    theme = re.search(THEMES, text)
    other = [m.upper() for m in LISTED.findall(raw) if m.upper() not in tickers]   # any listed company in a release
    if other and (money or good or rumor):
        tickers += [f"{t}(new)" for t in other[:3]]
    if not (tickers or giant):
        if theme and (rumor or bad or good or money or True):
            return dict(tickers=[], giant="", label="THEME", kind=f"theme: {theme.group(0)}", money=money.group(0) if money else "",
                        pts=4 + 2 * bool(rumor))
        return None
    if not (good or bad or money or rumor or (soft and giant)):
        return None
    pts = 2 * bool(tickers) + 2 * bool(giant) + 2 * bool(money) + bool(good) + 2 * bool(rumor) - bool(soft)
    label = "RUMOR" if rumor else ("BAD" if bad and not good else ("GOOD" if good else "WATCH"))
    kind = "SENTIMENT (soft wording)" if soft else ("SIGNED $?" if money and good else "unclear")
    return dict(tickers=tickers, giant=giant.group(0) if giant else "", label=label, kind=kind,
                money=money.group(0) if money else "", pts=pts)


def post(item, s):
    emoji = {"GOOD": "🟢", "BAD": "🔴", "WATCH": "🟡", "RUMOR": "🟠", "THEME": "🟣"}[s["label"]]
    tick = " ".join(f"${t}" for t in s["tickers"]) or "(no watch ticker)"
    msg = (f"{emoji} **{s['label']}** · {tick} · score {s['pts']}\n"
           f"**{item['title'][:220]}**\n"
           f"↳ {s['kind']}{' · ' + s['money'] if s['money'] else ''}{' · partner: ' + s['giant'] if s['giant'] else ''}\n"
           f"↳ {item.get('link', '')}\n_Auto-filtered headline, unverified. Research only._")
    requests.post(WEBHOOK, json={"content": msg[:1990], "username": "News Radar"}, timeout=15)
    time.sleep(1.2)  # stay under Discord's rate limit


def finnhub_items():
    key = os.environ.get("FINNHUB_KEY")
    if not key:
        return []
    out = []
    try:
        for it in requests.get(f"https://finnhub.io/api/v1/news?category=general&token={key}", timeout=20).json()[:100]:
            out.append({"title": it.get("headline", ""), "summary": it.get("summary", ""), "link": it.get("url", "")})
    except Exception as e:
        print("finnhub error", e)
    return out


def main():
    seen = load_seen()
    new_seen = set(seen)
    hits, queue, titles = 0, [], set()
    extra = finnhub_items()
    for url in FEEDS + (["FINNHUB"] if extra else []):
        try:
            headers = {"User-Agent": SEC_UA} if "sec.gov" in url else {"User-Agent": "Mozilla/5.0 news-radar"}
            if url == "FINNHUB":
                feed = feedparser.FeedParserDict(entries=extra)
            else:
                feed = feedparser.parse(requests.get(url, headers=headers, timeout=20).content)
        except Exception as e:
            print("feed error", url, e)
            continue
        for e in feed.entries[:60]:
            key = hashlib.sha1((e.get("link") or e.get("title", "")).encode()).hexdigest()
            if key in seen:
                continue
            new_seen.add(key)
            norm = re.sub(r"[^a-z0-9 ]", "", re.sub(r" - [^-]+$", "", e.get("title", "").lower()))[:80]
            tkey = hashlib.sha1(norm.encode()).hexdigest()
            if norm in titles or tkey in seen:          # same story from another feed/link
                continue
            titles.add(norm); new_seen.add(tkey)
            s = score(e.get("title", ""), re.sub("<[^>]+>", " ", e.get("summary", "")))
            if s and s["pts"] >= 4 and seen:   # first run only builds the seen list
                queue.append((s["pts"] + (3 if s["label"] == "RUMOR" else 0), e, s))
    queue.sort(key=lambda x: -x[0])
    for _, e, s in queue[:MAX_POSTS]:
        post(e, s); hits += 1
    if len(queue) > MAX_POSTS:
        rest = ", ".join(sorted({t for _, _, s in queue[MAX_POSTS:] for t in s["tickers"]}))[:900]
        requests.post(WEBHOOK, json={"content": f"➕ {len(queue)-MAX_POSTS} more lower-score headlines skipped ({rest})", "username": "News Radar"}, timeout=15)
    json.dump(sorted(new_seen)[-5000:], open(SEEN_FILE, "w"))
    print("posted", hits)


if __name__ == "__main__":
    main()
