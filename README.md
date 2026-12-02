# News Radar (free)
Reads free news feeds every ~10 min, keeps headlines about your tickers or big AI partners
(Nvidia, SpaceX, OpenAI...), scores them GOOD / BAD / WATCH and posts to a Discord channel.

Setup:
1. Put news_radar.py and .github/workflows/news-radar.yml in a GitHub repo (public repo = unlimited free Actions minutes; private = 2,000 min/month, ~enough for every 15 min).
2. In Discord: channel settings > Integrations > Webhooks > New Webhook > copy URL.
3. In GitHub: Settings > Secrets and variables > Actions > New secret:
   - DISCORD_WEBHOOK = the webhook URL (treat it like a password)
   - SEC_UA = "your-name your-email" (SEC requires a contact in the User-Agent)
4. Actions tab > news-radar > Run workflow. The first run only builds the "seen" list (posts nothing); later runs post new hits.
Edit WATCH, NAMES, GIANTS and FEEDS in news_radar.py to change what it watches.
