# Deploying tradebot on your Contabo server

The bot needs a machine that stays awake during US market hours (09:30–16:00
New York). A Contabo VPS is exactly right; the smallest one is plenty (the bot
uses ~35 MB RAM and a few MB of network per day).

Everything below is typed **on the server**, over SSH. No inbound ports are
needed: the bot only makes outbound HTTPS calls to Alpaca and AnyAPI, so a
firewall that allows only SSH is fine.

## 0. One-time: get the code onto GitHub

The project lives on the phone, so the server gets the code from GitHub.

1. In the app: Integrations tab → sign in to GitHub (if you have not).
2. Open the project, tap the branch button at the bottom of Files → **Push**.
   That creates `https://github.com/<you>/Tradebot`.
3. Make the repository **public** on GitHub (Settings → General → Visibility).
   It contains no keys (`.env` is gitignored), and a public repo clones on the
   server without any login. Keep it private and you will need a token on the
   server instead.

## 1. Prepare the server (once)

```bash
ssh root@YOUR_SERVER_IP
apt-get update && apt-get install -y docker.io docker-compose-plugin git
systemctl enable --now docker
```

Contabo images are usually Debian/Ubuntu; if `docker.io` is not available, use
Docker's official install script instead.

## 2. Get the code, add keys, start it

Either let the `deploy` GitHub Actions workflow do it for you (Option A),
or type the commands once yourself (Option B). Both end the same way: the
container running `ALPACA_PAPER=1` from `/opt/tradebot` on the server.

### Option A — automatic, from GitHub (nothing to type on the server)

Add these repository secrets in GitHub: Settings → Secrets and variables →
Actions → New repository secret. Then push (or run the `deploy` workflow from
the Actions tab) and it installs Docker, clones the repo, writes `.env`,
builds and starts the container. Re-pushing later re-deploys.

| Secret | Example | Needed |
| --- | --- | --- |
| `SERVER_HOST` | `77.216.249.112` | yes |
| `SERVER_USER` | `root` | yes |
| `SERVER_PASSWORD` | your SSH password | yes (password login must be on) |
| `ALPACA_API_KEY` | paper key | yes |
| `ALPACA_SECRET_KEY` | paper secret | yes |
| `ANYAPI_API_KEY` | getanyapi.com key | optional (news filter) |

### Option B — type it on the server

```bash
git clone https://github.com/<you>/Tradebot.git /opt/tradebot
cd /opt/tradebot

cp .env.example .env
nano .env                      # paste ALPACA_API_KEY and ALPACA_SECRET_KEY
chmod 600 .env                  # ANYAPI_API_KEY is optional

docker compose up -d --build
```

Use **paper** keys first (`ALPACA_PAPER=1`). They are free at
<https://app.alpaca.markets/paper/dashboard/overview>.

## 3. Watch it

```bash
docker logs -f tradebot            # live log (Ctrl-C stops watching, not the bot)
docker logs --tail 200 tradebot     # last 200 lines
docker compose restart              # restart
docker compose down                 # stop
```

You should see one line per poll (every `POLL_SECONDS`) with equity and day
PnL, `market closed` outside US hours, and `ENTRY long SPY ...` when it trades.
A healthy idle log is just `market closed` — that is not a failure.

## 4. After the bot is updated

```bash
cd /opt/tradebot && git pull && docker compose up -d --build
```

## 5. Alternative without Docker (venv + systemd)

```bash
apt-get install -y python3-venv
useradd --create-home --shell /usr/sbin/nologin bot
git clone https://github.com/<you>/Tradebot.git /opt/tradebot
chown -R bot:bot /opt/tradebot
cd /opt/tradebot
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env && chmod 600 .env && chown bot:bot .env
cp deploy/tradebot.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now tradebot
systemctl status tradebot
journalctl -u tradebot -f
```

## 6. Before any of this: prove it works

On the server, inside `/opt/tradebot`, with `.env` loaded:

```bash
docker compose run --rm tradebot python -m tradebot.selfcheck   # offline, no keys
docker compose run --rm tradebot python -m tradebot.evaluate --days 60
```

Only then start the live loop. Keep paper trading for a couple of weeks before
touching real money.

## Cost check on AnyAPI

The news filter makes one `google.news` call **only when a signal fires**, not on
every poll. Checked live on AnyAPI: `$0.59 / 1k requests` ($0.00059 a call), p50
~1.4 s, p99 ~8.4 s. A busy day is a few cents a month. `google.search` is not
used: its results carry no usable publish date. Give the key a spend limit in the
AnyAPI dashboard (keys have a per-day/week/month cap) so the bot can never drain
the wallet.

## Troubleshooting the deploy

The deploy workflow prints in its run summary which repository secrets are
missing, and skips deploying until they are set.

- `can't connect without a private SSH key or password` — `SERVER_PASSWORD` is
  empty, or password SSH login is off on the server. Switch the workflow to a
  key (`key: ${{ secrets.SSH_KEY }}`) if the server only allows keys.
- `ALPACA_API_KEY= / ALPACA_SECRET_KEY=` empty in the log — the container
  starts and exits at once with "Missing ALPACA_API_KEY / ALPACA_SECRET_KEY".
  Check the secret names (Secrets tab, not Variables) and that they have values.
- `docker logs tradebot` shows `equity ... | day pnl ...` once per poll and
  `market closed` outside US hours. That is the bot running correctly.

