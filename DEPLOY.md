# Deploying Bol-ke-Order

The app is one Docker container. Any host that can build a Dockerfile from a GitHub repo can run it: Render (`render.yaml` is ready), Railway, Fly.io, DigitalOcean App Platform or a plain VPS. The hackathon rules say "You host it yourself" and the live link is optional, but the phone microphone needs HTTPS, so the shop test needs a deploy. (dostack.ai's home page looked like an AI app builder taking early-access sign-ups, not a Docker host; check before planning on it.)

## What the host needs

| Setting | Value |
|---|---|
| Source | GitHub repo `chetankukreja4/bol-ke-order`, branch `main` |
| Build | `Dockerfile` in the repo root (no build command needed) |
| Port | Container listens on `$PORT`, default `8000`. If the host asks for a port, give `8000`. |
| Health check | `GET /healthz` returns `{"ok": true}` |
| HTTPS | Required for the live microphone in the browser. Turn on the host's free HTTPS / SSL. |
| Disk | Mount a persistent volume at `/data` (orders live in `/data/orders.db`). Without it, orders reset on every redeploy. 1 GB is plenty. |
| Memory | 512 MB should be enough; the voice model (64 MB file) is loaded on the first spoken line. Not measured on a host yet: watch the first day. |
| Env vars | All optional. See below. |

### Environment variables

| Name | Needed? | Purpose |
|---|---|---|
| `SARVAM_API_KEY` | Optional | Speech-to-text (Sarvam `saaras:v4`) for the live mic and uploaded recordings. Without it, the live mic uses the browser's speech recognition and uploads show "Speech key not set". |
| `PORT` | Set by most hosts | Port to listen on. Default `8000`. |
| `DB_PATH` | Optional | Default `/data/orders.db`. |
| `BKO_VOICE_MODEL` | Set by the Dockerfile | Path of the local Hindi voice (Piper). The Docker build downloads it (~64 MB) with `scripts/get_voice.py`. Without it the browser's own voice is used. |
| `BKO_DEMO` | Only for a demo copy | `1` shows Demo reset on the Pilot tab (deletes every order). Never set it on the shop's real app. |
| `BKO_PIN` | Recommended on a public URL | A shop PIN. When set, the app asks for it once on each phone. Without it anyone with the link can see orders. |

Put keys in the host's "secrets" or "environment" screen. Never put them in the repo.

## Steps for a Docker-from-GitHub host

1. Sign in to the host and connect your GitHub account.
2. Create a new app / service → choose **Dockerfile** (or "Docker") as the build type → pick the repo `bol-ke-order`, branch `main`.
3. Set the port to `8000` (or leave it if the host sets `$PORT`).
4. Add a persistent volume mounted at `/data`.
5. Set the health check path to `/healthz`.
6. Add `BKO_PIN` (a shop PIN) and `SARVAM_API_KEY` if you have it. Do not set `BKO_DEMO`.
7. Deploy. Open the HTTPS URL on your phone in Chrome and tap **Order bolo**.
8. Turn on auto-deploy from `main` so each push updates the app.

If the host only accepts `docker-compose.yml`, point it at the one in the repo; it already maps port 8000 and a volume for `/data`.

If the host only accepts a ready image, build and push it yourself:

```bash
docker build -t <registry>/bol-ke-order:latest .
docker push <registry>/bol-ke-order:latest
```

## Plain VPS (Ubuntu)

```bash
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
git clone https://github.com/chetankukreja4/bol-ke-order.git && cd bol-ke-order
cp .env.example .env   # add keys if you have them
sudo docker compose up -d --build
```

For HTTPS (the browser mic does not work over plain http, except on localhost), set `BKO_DOMAIN` in `.env` and start the Caddy service too: `sudo docker compose --profile https up -d --build`. The Oracle section below has every step.

## Oracle Cloud free VPS (Always Free)

Free for ever, enough for one shop. About 30-45 minutes the first time.

1. **Make the machine.** Oracle Cloud → Compute → Instances → Create.
   - Image: **Canonical Ubuntu 24.04** (or 22.04).
   - Shape: **Ampere A1 (VM.Standard.A1.Flex)**, 1-2 OCPU and 6-12 GB RAM, free. The AMD "micro" shape has only 1 GB; avoid it. If A1 says "out of capacity", try another availability domain or try again later.
   - Add your SSH public key, and note the **public IP**.
   - The app's Docker build works on ARM: piper and onnxruntime have ARM (aarch64) wheels.
2. **Open ports 80 and 443 in Oracle's firewall.** Instance → Subnet → Security List → Add Ingress Rules: source `0.0.0.0/0`, TCP, destination port `80`; the same again for `443`. Do **not** open 8000.
3. **Open them on the machine too.** Oracle's Ubuntu image blocks everything except SSH with iptables, so step 2 alone is not enough:
   ```bash
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   ```
4. **A name for HTTPS.** Pick one:
   - your own domain: an `A` record pointing to the public IP;
   - free: a [DuckDNS](https://www.duckdns.org) name pointing to the IP (e.g. `bko-shop.duckdns.org`);
   - no sign-up: `<public-ip>.sslip.io` (e.g. `140.238.1.2.sslip.io`) already points to the IP.
5. **Install and start:**
   ```bash
   sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
   git clone https://github.com/chetankukreja4/bol-ke-order.git && cd bol-ke-order
   cp .env.example .env && nano .env
   ```
   In `.env` set:
   - `BKO_DOMAIN=` the name from step 4;
   - `BKO_PIN=` a shop PIN (needed: the link is public);
   - `SARVAM_API_KEY=` if you have it.

   Never set `BKO_DEMO` here. Then:
   ```bash
   sudo docker compose --profile https up -d --build
   ```
   The first build on ARM takes about 5-10 minutes. Caddy gets the HTTPS certificate by itself in the first minute.
6. **Check:**
   - `https://<BKO_DOMAIN>/healthz` shows `{"ok": true}`;
   - the app asks for the PIN on the phone;
   - **Order bolo** works in Chrome.

   If HTTPS fails, see `sudo docker compose logs caddy`. It is nearly always ports 80/443 (steps 2-3) or the name not pointing to the IP yet.
7. **Move data from the old app (if any):** old app → Pilot tab → download the backup. New app → Pilot tab → Restore (type `RESTORE`). Render free has no disk, so it holds only demo orders; nothing to move from there.
8. **Update later:**
   ```bash
   cd bol-ke-order && git pull && sudo docker compose --profile https up -d --build
   ```
   Orders stay in the `orders-data` volume across updates.
9. **Daily backup during the pilot:** Pilot tab → download backup. If the machine is lost, the volume goes with it.

Note: Oracle can reclaim an Always Free instance that sits idle (very low CPU for 7 days). A shop using it daily is not idle, but keep the daily backup.

## Render

New → Blueprint → pick the repo. `render.yaml` sets the Docker build and the `/healthz` check, and asks for `SARVAM_API_KEY` and `BKO_PIN`.

- Render builds from the `Dockerfile` (not `docker-compose.yml`) and sets `$PORT`; the app already listens on it.
- The Dockerfile's `VOLUME` and `HEALTHCHECK` are ignored on Render; the health check comes from `render.yaml`.
- **Free plan: the disk is temporary** (orders are lost on a restart or redeploy) and the server sleeps after about 15 minutes idle (the first request then takes about a minute). Fine for a demo link. For the shop pilot use a paid plan with a Disk mounted at `/data`.
- If saving fails with a permission error after adding a Disk, the disk is not writable by the container's `appuser`; check Render's logs (not seen yet).

## After deploying, check

- `https://<your-url>/healthz` shows `{"ok":true}`.
- The home screen loads and asks for the PIN once; the header shows which keys are set.
- "Try sample phrases" → the first one → "Kaun sa soap brand?" → Lux → Confirm → parchi; "CSV for billing" downloads.
- On a phone over HTTPS: hold **Order bolo** and speak an order; the read-back is in the local Hindi voice.
- Items tab → "Busy / Excel se items laayein" and "Busy / Excel se parties laayein" with the shop's file (or the blank Excel template, filled). Check the preview, then "Haan": it replaces the whole list, so use one file with all items (not one file per item group).
- With the shop's list loaded, type an order with a size ("<party> ko 10 elbow 1 inch") and check the read-back says "inch".
- Pilot tab shows 0 orders on a fresh `/data`.
