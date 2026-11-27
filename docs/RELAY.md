# Optional webhook relay (Option A: near real-time comments)

Meta delivers webhooks only to a public HTTPS URL. Instead of exposing your home computer, you can deploy `relay/relay_app.py` on any small HTTPS host.

How it works: Meta posts comment events to the relay. The relay checks Meta's signature, keeps only the `comments`, `live_comments` and `mentions` fields, drops all messaging events, and stores events for at most 7 days. Your home app then **pulls** them with an HMAC-signed request. Nothing connects into your network, and the dashboard and media library are never exposed.

## Deploy (example: any container host)
```bash
pip install fastapi uvicorn
export META_APP_SECRET=...   META_VERIFY_TOKEN=<random>   RELAY_SHARED_SECRET=<random 32+ chars>
uvicorn relay_app:app --host 0.0.0.0 --port 8080        # behind HTTPS (the host's TLS or Caddy)
```

## Connect
1. **Meta app → Webhooks → Instagram:** callback `https://<relay>/webhook`, verify token = `META_VERIFY_TOKEN`. Subscribe **only** to `comments` (and optionally `live_comments`, `mentions`).
2. **AK Growth Studio → Automation Settings → Comment monitoring:** *Option A — relay*, then set the Relay URL.
3. Enter the same `RELAY_SHARED_SECRET` in the **Shared secret** field and click **Save relay**. It is stored encrypted.

**Latency:** comments arrive in seconds on the relay and are picked up on the next comment-sync run (about every 2 min, plus on demand). Polling keeps running at a lower rate, so nothing is missed if the relay is down.
