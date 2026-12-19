# Deploying tradebot on a Contabo server

The bot needs a machine that stays awake during US market hours (09:30–16:00
New York). A Contabo VPS is exactly right for that; the smallest one is plenty
(35 MB RAM, a few MB of network per day).

## 1. Prepare the server (once)

SSH in and install Docker plus rsync:

```bash
ssh root@YOUR_SERVER_IP
apt-get update && apt-get install -y docker.io docker-compose-plugin rsync
systemctl enable --now docker
```

Contabo images are usually Debian/Ubuntu; if `docker.io` is not available, use
Docker's official install script instead. No inbound ports are needed — the bot
only makes outbound HTTPS calls to Alpaca and AnyAPI. A firewall that allows
only SSH is fine.

## 2. Put the files there

From this folder on your laptop:

```bash
bash deploy.sh root@YOUR_SERVER_IP
```

That rsyncs the code to `/opt/tradebot`, builds the image and starts the
container. Re-run it any time you change the code.

## 3. Secrets on the server (once)

`.env` is deliberately not synced, so keys never travel through this repo.

```bash
ssh root@YOUR_SERVER_IP
nano /opt/tradebot/.env      # paste ALPACA_API_KEY, ALPACA_SECRET_KEY, ANYAPI_API_KEY
chmod 600 /opt/tradebot/.env
cd /opt/tradebot && docker compose up -d
```

Use **paper** keys first (`ALPACA_PAPER=1`). They are free at
<https://app.alpaca.markets/paper/dashboard/overview>.

## 4. Watch it

```bash
docker logs -f tradebot            # live log
docker logs --tail 200 tradebot     # last 200 lines
docker compose restart              # restart
docker compose down                 # stop
```

You should see one line per poll (every `POLL_SECONDS`) with equity and day
PnL, `market closed` outside US hours, and `ENTRY long SPY ...` when it trades.
A healthy idle log is just `market closed` — that is not a failure.

## 5. Alternative without Docker (venv + systemd)

```bash
ssh root@YOUR_SERVER_IP
apt-get install -y python3-venv rsync
useradd --create-home --shell /usr/sbin/nologin bot
./deploy.sh root@YOUR_SERVER_IP systemd   # from your laptop
```

The unit file is `deploy/tradebot.service`; it runs as user `bot` from
`/opt/tradebot`. Make sure `/opt/tradebot` is owned by `bot`
(`chown -R bot:bot /opt/tradebot`) and that `/opt/tradebot/.env` is `chmod 600`
and owned by `bot`, otherwise the service cannot read it.

```bash
systemctl status tradebot
journalctl -u tradebot -f
```

## 6. Before any of this: prove it works

```bash
python -m tradebot.selfcheck          # offline, no keys
python -m tradebot.evaluate --days 60 # real history, needs Alpaca paper keys
```

Only then start the live loop. And keep paper trading for a couple of weeks
before touching real money.

## Cost check on AnyAPI

The news filter makes one `google.search` call **only when a signal fires**,
not on every poll. At roughly $0.002 per call that is a few cents a month even
on a busy day. Give the key a spend limit in the AnyAPI dashboard (keys have a
per-day/week/month cap) so the bot can never drain the wallet.
