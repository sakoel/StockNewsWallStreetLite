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
         "BE FCEL ISRG SYK ADSK SPGI AVGO TSM MU AMD NBIS CRWV").split()
# Company names (headlines often use the name, not the ticker)
NAMES = {"nvidia": "NVDA", "alphabet": "GOOG", "take-two": "TTWO", "axt inc": "AXTI", "iren": "IREN",
         "marvell": "MRVL", "lumentum": "LITE", "coherent": "COHR", "cerebras": "CBRS", "ast spacemobile": "ASTS",
         "firefly": "FLY", "oklo": "OKLO", "symbotic": "SYM", "centrus": "LEU", "fermi": "FRMI",
         "bloom energy": "BE", "fuelcell energy": "FCEL", "intuitive surgical": "ISRG", "stryker": "SYK",
         "autodesk": "ADSK", "s&p global": "SPGI", "broadcom": "AVGO", "tsmc": "TSM", "micron": "MU",
         "nebius": "NBIS", "coreweave": "CRWV", "sivers": "SIVE.ST"}
# Big partners whose names make a small company's headline important
GIANTS = r"nvidia|openai|anthropic|spacex|xai|microsoft|google|alphabet|amazon|aws|meta|oracle|apple|tesla|broadcom|department of (defense|energy|war)|nasa|space force"
GOOD = r"agreement|contract|order|award|partnership|collaborat|selected|supply|purchase|raises? (guidance|outlook)|record|approval|added to (the )?(s&p|nasdaq)"
BAD = r"offering|at-the-market|dilut|going concern|guidance cut|lowers? (guidance|outlook)|delay|recall|investigation|subpoena|downgrade|terminat"
SOFT = r"memorandum of understanding|\bmou\b|letter of intent|\bloi\b|collaborat|explore|pilot|permit"
MONEY = re.compile(r"\$\s?(\d+(?:\.\d+)?)\s?(billion|million|bn|mn|b|m)\b", re.I)

FEEDS = [
    "https://nvidianews.nvidia.com/releases.xml",
    "https://www.globenewswire.com/RssFeed/subjectcode/27-Mergers%20And%20Acquisitions/feedTitle/GlobeNewswire",
    "https://www.globenewswire.com/RssFeed/industry/9576-Semiconductors/feedTitle/GlobeNewswire",
    "https://www.prnewswire.com/rss/technology-latest-news/technology-latest-news-list.rss",
    "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&count=100&output=atom",
] + [f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={t}&region=US&lang=en-US" for t in WATCH]
# Google News search feeds catch stories that aren't press releases (e.g. permits, filings dug up by reporters)
for q in ['"Nvidia" partnership', '"SpaceX" OR "xAI" supplier order', 'Bloom Energy SpaceX', 'TCEQ permit data center']:
    FEEDS.append("https://news.google.com/rss/search?q=" + requests.utils.quote(q + " when:1d") + "&hl=en-US&gl=US&ceid=US:en")


def load_seen():
    try:
        return set(json.load(open(SEEN_FILE)))
    except Exception:
        return set()


def score(title, summary):
    text = f"{title} {summary}".lower()
    tickers = [t for t in WATCH if re.search(rf"\b{t.lower()}\b", text) or re.search(rf"\(\w*:?\s?{t}\)", f"{title} {summary}")]
    tickers += [t for name, t in NAMES.items() if name in text and t not in tickers]
    giant = re.search(GIANTS, text)
    good, bad, soft = re.search(GOOD, text), re.search(BAD, text), re.search(SOFT, text)
    money = MONEY.search(f"{title} {summary}")
    if not (tickers or giant):
        return None
    if not (good or bad or money or (soft and giant)):
        return None
    pts = 2 * bool(tickers) + 2 * bool(giant) + 2 * bool(money) + bool(good) - bool(soft)
    label = "BAD" if bad and not good else ("GOOD" if good else "WATCH")
    kind = "SENTIMENT (soft wording)" if soft else ("SIGNED $?" if money and good else "unclear")
    return dict(tickers=tickers, giant=giant.group(0) if giant else "", label=label, kind=kind,
                money=money.group(0) if money else "", pts=pts)


def post(item, s):
    emoji = {"GOOD": "🟢", "BAD": "🔴", "WATCH": "🟡"}[s["label"]]
    tick = " ".join(f"${t}" for t in s["tickers"]) or "(no watch ticker)"
    msg = (f"{emoji} **{s['label']}** · {tick} · score {s['pts']}\n"
           f"**{item['title'][:220]}**\n"
           f"↳ {s['kind']}{' · ' + s['money'] if s['money'] else ''}{' · partner: ' + s['giant'] if s['giant'] else ''}\n"
           f"↳ {item.get('link', '')}\n_Auto-filtered headline, unverified. Research only._")
    requests.post(WEBHOOK, json={"content": msg[:1990], "username": "News Radar"}, timeout=15)
    time.sleep(1.2)  # stay under Discord's rate limit


def main():
    seen = load_seen()
    new_seen = set(seen)
    hits = 0
    for url in FEEDS:
        try:
            headers = {"User-Agent": SEC_UA} if "sec.gov" in url else {"User-Agent": "Mozilla/5.0 news-radar"}
            feed = feedparser.parse(requests.get(url, headers=headers, timeout=20).content)
        except Exception as e:
            print("feed error", url, e)
            continue
        for e in feed.entries[:60]:
            key = hashlib.sha1((e.get("link") or e.get("title", "")).encode()).hexdigest()
            if key in seen:
                continue
            new_seen.add(key)
            s = score(e.get("title", ""), re.sub("<[^>]+>", " ", e.get("summary", "")))
            if s and s["pts"] >= 3 and seen:   # skip posting on the very first run (just builds the seen list)
                post(e, s)
                hits += 1
    json.dump(sorted(new_seen)[-5000:], open(SEEN_FILE, "w"))
    print("posted", hits)


if __name__ == "__main__":
    main()
