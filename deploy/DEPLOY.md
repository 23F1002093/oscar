# Deploying Oscar to a VPS

One user (you), one small Linux server, HTTPS, password login.
Tested commands are for **Ubuntu 22.04 or 24.04**.

## What you need

| | Notes |
|---|---|
| **A VPS** | 1 vCPU / 1 GB RAM is enough (~$5/month). DigitalOcean, Hetzner, AWS Lightsail, Azure… The **GitHub Student Developer Pack** includes free credits on some of them. |
| **A domain name** | Needed for HTTPS. Free options: a subdomain from **DuckDNS** (`yourname.duckdns.org`), or a free domain from the Student Pack. Point it (A record) at the server's IP. |
| **Your keys** | The same ones as on your laptop: LLM API key, Recall.ai, Discord. |

## 1. Get the code onto the server

From GitHub (recommended):
```bash
sudo git clone https://github.com/<you>/oscar.git /opt/oscar
```
(or upload the folder with `scp -r`, without `.venv` and `data`).

## 2. Settings: `.env`

On the server, create `/opt/oscar/.env` from `.env.example`. Differences from your laptop:

```ini
# Server mode: the dashboard asks for this password
DASHBOARD_PASSWORD=<a long password>
# Signs the login cookie. Generate one with:  openssl rand -hex 32
SESSION_SECRET=<64 random hex characters>
# Your domain, so Recall.ai sends the live transcript here (no ngrok on the server)
PUBLIC_BASE_URL=https://yourname.duckdns.org
```
Copy the rest (`ANTHROPIC_API_KEY`, `RECALL_*`, `DISCORD_*`, `USER_NAME`) from your laptop's `.env`.

## 3. Google (optional)

On the server, Google sign-in happens in your browser, through the dashboard.

1. In Google Cloud Console > **Clients** > **Create client**, choose **Web application**.
2. Under **Authorized redirect URIs**, add `https://yourname.duckdns.org/auth/google/callback`.
3. Download the JSON and upload it as `/opt/oscar/config/google_client_secret.json`.
4. After setup, click **Connect Google** in the dashboard sidebar.

> While your Google app is in **Testing** mode, Google ends the sign-in after **7 days**. The dashboard then shows
> "Connect Google" again; one click reconnects. Publishing the app ("In production") avoids this, but Gmail
> access is a *restricted* scope that Google may require verification for; for personal use, reconnecting weekly is fine.

## 4. Copy your rules and past meetings (optional)

```bash
scp config/rules.yaml        you@server:/tmp/   && sudo mv /tmp/rules.yaml /opt/oscar/config/
scp -r data/meetings         you@server:/tmp/   && sudo mv /tmp/meetings /opt/oscar/data/
```

## 5. Run the setup script

```bash
sudo bash /opt/oscar/deploy/setup.sh yourname.duckdns.org
```
It installs Python and Caddy (automatic HTTPS), creates a locked-down service user, installs the app as a
system service (starts on boot, restarts if it crashes), and opens only ports 22, 80 and 443.

Open `https://yourname.duckdns.org` and sign in.

## Day to day

| Task | Command |
|---|---|
| Live logs | `sudo journalctl -u oscar -f` |
| Restart | `sudo systemctl restart oscar` |
| Update the code | `sudo git -C /opt/oscar pull && sudo bash /opt/oscar/deploy/setup.sh yourname.duckdns.org` |
| Back up meetings | copy `/opt/oscar/data/` |

## Important

- **Run one copy only.** Don't keep the laptop version running at the same time: both would answer Discord and
  receive webhooks. Scheduled meetings remember the address they were created with, so re-send the assistant for
  meetings you scheduled on the laptop.
- **Restart during a meeting?** Scheduled and live meetings are picked up again automatically; anything said
  while the app was restarting isn't captured.
- **Secrets** live only in `/opt/oscar/.env` and `config/` (readable only by the service user). Never commit them.
