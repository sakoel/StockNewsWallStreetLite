# News Radar v8 (price-first, swing-trader style)

Goal: catch stories at stage 1-3 (rumor -> credible leak -> official) early enough for a swing/long-term entry.
Quiet by default. The bot FINDS; Claude's scheduled runs JUDGE.

## What it posts (only two kinds)
- MOVER: a watched stock moves >=5% on >=2x normal volume pace -> the move + the headline behind it.
- SQUEEZE WATCH (Dec 22): 25%+ of float short, up 12%+ on 3x volume, price $0.50+, cap $75M+, $5M+ traded. Max 2/day. First 20 are a paper test, each scored after 3 sessions.
- SCOOP: credible early story before the stock moves: Reuters/Bloomberg/CNBC "sources say", an SEC/company
  release with a $ amount, a big world theme, or a dilution/risk story on a holding.
Everything else goes to headlines.csv (archive; open it on GitHub to look back).
Limits: 4 alerts per run, 12 per day. The same story is grouped ("5 sources") and never reposted within 24h.

## Settings (top of news_radar.py)
MOVE_PCT, VOL_MULT, MAX_ALERTS_PER_RUN, MAX_ALERTS_PER_DAY, HOLDINGS, BASKET, keyword lists. Change these, not the code.

## Phone pings (optional)
GitHub secret PING_USER_ID = your Discord user ID (Settings > Advanced > Developer Mode > right-click your name > Copy User ID).
The bot @mentions you only when an alert touches HOLDINGS.

## Rules for changes
1. Edit SETTINGS only.
2. test_radar.py runs before every scan; if a change breaks a known case, the run stops and nothing posts.
3. Review once a week (what posted vs what moved), then tune once.

## Files
news_radar.py, test_radar.py, .github/workflows/news-radar.yml.
Old seen.json / recent.json can be deleted; memory now lives in state.json (first run rebuilds it and posts nothing).

## Event plays (Dec 29, 2026)
- **EVENT PLAY**: a strike, sanction, coup or similar in a country, on 4+ sites including a major one and more than usual for that country. Two stages: STILL A RUMOR and IT HAPPENED. Lists the companies tied to the country and whether they already ran.
- **BIG MOVE, NEW NAME**: a headline says a stock the radar does not know (Toronto, OTC) made a big move. Posts only if the move is 20%+ on $100k+ traded.
- **Following a play**: flagged stocks are followed for 20 sessions. Posts at +50/100/200/400%, when 30% is given back, and a final result.
