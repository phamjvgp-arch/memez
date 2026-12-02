# Memecoin Radar

A read-only screener for Solana memecoins that messages you on Telegram.

- **Every 2 hours, Monday to Thursday (New York time):** which coin types are hot or cooling, a shortlist of coins that clear your filters with their numbers and red flags, plus Final Stretch, Just Migrated, Established and New Pairs boards, and what dropped off since the last alert.
- **Every day at 9pm:** which types of coins did well, how the coins it showed you actually performed since it showed them, what is still standing, and what to look for tomorrow.

It never trades and never touches your Axiom or FOMO accounts or your wallet. Neither app offers a public API, so the radar reads the same on-chain market data they display from two free public feeds: GeckoTerminal (trending, new pairs, bonding progress, migrations, holders) and DexScreener (coin categories, paid boosts, prices).

The shortlist is a screen, not a buy signal. Every score is plain arithmetic in `radar/scoring.py`.

## Setup (about 15 minutes, all free)

**1. Make your Telegram bot**
1. In Telegram, open **@BotFather**, send `/newbot`, and follow the prompts.
2. Copy the token it gives you. Treat it like a password.
3. Open your new bot and press **Start**.

**2. Put the code on GitHub**
1. Create a free account at github.com, then **New repository**, name it `memecoin-radar`, choose **Private**, and create it.
2. On the empty repository page click **uploading an existing file**. Drag in `config.toml`, `README.md` and the `radar`, `tests` and `setup` folders. Click **Commit changes**.
3. Click **Add file > Create new file**. In the name box type `.github/workflows/radar.yml`. Paste in everything from `setup/radar-workflow.yml`. Click **Commit changes**.

**3. Connect Telegram**
1. In the repository: **Settings > Secrets and variables > Actions > New repository secret**. Name `TELEGRAM_BOT_TOKEN`, value = the token from BotFather.
2. Go to the **Actions** tab, pick **Memecoin Radar**, click **Run workflow**, choose mode **setup**. Your bot messages you your chat ID.
3. Add a second secret named `TELEGRAM_CHAT_ID` with that number.
4. **Run workflow** again with mode **test**. You should get "Radar is connected". Run it once more with mode **alert** to see a real alert.

From then on it runs by itself every hour and decides what to send.

## Tuning it to you

Everything is in `config.toml`. Edit it on GitHub (pencil icon), commit, and the next run uses it.

| Want | Change |
|---|---|
| Fewer, stronger picks | raise `min_early_score` / `min_score` under `[picks]` |
| Only 1 pick per alert | `max = 1` under `[picks]` |
| No message at all when nothing qualifies | `quiet_message = false` under `[picks]` |
| No alerts while you sleep | `quiet_hours = [0, 2, 4, 6]` |
| Favor or hide a type of coin | `favorite_types = ["ai"]`, `avoid_types = ["political"]` |
| Always track specific coins | paste their addresses into `watchlist` |
| Different budget | `monthly_budget_usd` and `positions_per_month` |
| Alerts on other days | `alert_days` |
| Add or edit a narrative | add a line under `[narratives.topics]`, e.g. `"Pokemon" = ["pokemon", "pikachu"]` |
| Fewer / more pings | raise / lower `min_early_score` under `[pings]` |
| No pings while you sleep | `quiet_hours = [1, 2, 3, 4, 5, 6]` under `[pings]` |
| Different "early" range | `min_mcap_usd` / `max_mcap_usd` under `[early]` |

## What runs when

- **Every hour:** the radar scans the market. If something is worth seeing right now, it sends a short **⚡ Radar ping**:
  - **Early runner**: a coin under $500K whose buyers and volume are speeding up, that passed the holder and RugCheck checks.
  - **🎯 Narrative coin**: a new coin (under a day old) on one of your narratives.
  - **🧩 Theme forming**: the same word showing up in several brand-new coins within a few hours.
  The same coin will not ping you again for 6 hours, unless its market cap doubles.
- **Every 2 hours, Mon–Thu:** the full alert, now with Early runners, Your narratives (with news heat) and Themes forming at the top.
- **9pm daily:** the nightly overview, now opening with the **📊 Track record**.

## The track record

Every coin the radar shows you (in an alert or a ping) is logged with its price at that moment, then re-checked every hour for 7 days.
The nightly overview reports how many hit 2x at some point, how many are up or down now, and which kind of pick (early runners,
narrative pings or the shortlist) is working best. Give it a week or two before trusting any one kind more than another.
Peaks come from hourly checks, so a spike between checks can be missed.

## Reading an alert

```
🛰 2 picks · $EARLY 🟢, $MIGA 🟡          <- what your notification shows
Market: AI 🔥 · Cat 🔥 · Brainrot 🧊 · SOL $74 (-1%)

1. 🟢 $EARLY · quick flip                  <- 🟢 strong, 🟡 worth a look
$180K MC · +45% 1h · 3h old
Mostly buys · buyers picking up fast       <- why it was picked, in plain words
✅ Passed safety checks                    <- or the one caution that matters
<address>                                  <- tap to copy, paste into Axiom
```

- **Quick flip** = a small coin (under $500K) that is just starting to move. Fast in, fast out.
- **Swing** = a coin that has already held up for 6+ hours. Steadier, slower.
- Up to 3 picks: normally 2 quick flips and 1 swing. Once the track record has enough history, the radar shifts
  the extra slot toward whichever kind has been hitting 2x more often for you.
- A coin with a serious red flag, one that is crashing, or one already up 150%+ in the hour is never a pick.
- When nothing clears the bar you get one silent line ("Nothing worth your money right now"), no buzz.

## Limits worth knowing

- Narratives match coin names and tickers. A coin that rides a narrative under an unrelated name (like a GTA coin called "Dacity")
  is only caught if you add its word to the topic, or by the early-runner score.
- News comes from Google News headlines, not X/Twitter. Live X data needs a paid API.
- "Early" means less data: fewer holders, no history. RugCheck and the holder check cut obvious traps, not all of them.

- A 2-hour digest is slow for this market. New pairs and final-stretch coins can be gone in minutes, so treat those sections as a read on the market's mood.
- Coin types come from DexScreener's categories plus a simple keyword match on the name, so some coins land in "other".
- The feeds are free and public. If one is down, the message says so and the next run tries again.
- GitHub can start scheduled runs several minutes late. The free plan includes 2,000 minutes a month for private repositories; this uses roughly 700.
- If scheduled runs never start on your private repository, make the repository public. It holds no passwords (those stay in Secrets), but your `config.toml` would be visible.

## Running it yourself (optional)

Needs Python 3.11 or newer, nothing to install.

```
python3 -m radar alert --dry-run     # print an alert instead of sending it
python3 -m unittest tests.test_radar # run the tests
```
