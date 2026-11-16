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
| Fewer, stronger candidates | raise `min_score`, or raise `min_liquidity_usd` under `[filters.migrated]` |
| No alerts while you sleep | `quiet_hours = [0, 2, 4, 6]` |
| Favor or hide a type of coin | `favorite_types = ["ai"]`, `avoid_types = ["political"]` |
| Always track specific coins | paste their addresses into `watchlist` |
| Different budget | `monthly_budget_usd` and `positions_per_month` |
| Alerts on other days | `alert_days` |

## Reading an alert

- **Score, 0 to 100:** momentum (40) + staying power (30) + safety (30).
- **Final stretch %:** bonding-curve progress, as shown in Axiom's Pulse.
- **Migrated Nh ago:** time since it graduated to a real liquidity pool.
- **Top-10 hold:** share held by the ten biggest wallets, including the liquidity pool itself, so a fresh migration sits near 20%.
- Coins with a serious red flag (mint or freeze authority not revoked, thin liquidity, concentrated holders, large dev bag) are kept off the shortlist and appear lower down with a warning.
- Tap the address to copy it, then paste it into Axiom or FOMO.

## Limits worth knowing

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
