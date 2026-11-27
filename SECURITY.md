# Security

## Threat model
A single-owner app on a home LAN. Main risks: other devices on the Wi-Fi, malicious comment text (prompt injection), malicious files in watched folders, token theft, and accidental public exposure.

## Controls
| Area | Control |
|---|---|
| Network | Binds to the LAN. Middleware refuses non-private client IPs. No router port-forwarding. Optional HTTPS with a self-signed LAN certificate. CORS is off unless origins are configured. A strict CSP; `X-Frame-Options: DENY`; `nosniff`; `no-referrer`. |
| Authentication | App password hashed with scrypt (n=2^15, r=8, p=1), minimum 10 characters. Login is rate-limited to 8 attempts per 5 min per IP. Sessions are HttpOnly, SameSite=Strict cookies lasting 30 days, tied to revocable *devices*. Changing the password revokes all other sessions. |
| CSRF | A per-session token is required in `X-CSRF-Token` on every state-changing request from a cookie session. |
| Secrets | Instagram tokens, the app secret, AI keys and the relay secret are encrypted with Fernet. The master key is kept in the OS keychain (Windows Credential Manager, macOS Keychain, Secret Service), with a `0600` key file as fallback. Secrets are never returned to the browser; the UI only shows "key saved". Tokens go in `Authorization` headers, never in URLs. |
| DM exclusion | Messaging scopes are rejected when OAuth URLs are built and when tokens are exchanged. The Graph client blocks messaging, private-reply and follow paths, params and fields before any network call. Webhook messaging fields and entries are dropped (and the relay discards them). No settings key containing "dm"/"messag" can be created. |
| Prompt injection | All external text is wrapped as `<untrusted>` data with a system guard. AI has no tools and only returns schema-bound JSON. Code decides every action. A deterministic screen flags injection, which never gets a like or reply. QC rejects replies mentioning keys, tokens or passwords. |
| Files | Only owner-authorized folders are read. Home, drive roots and credential directories are refused. Symlinks and paths outside the root are skipped. File serving resolves inside the data dir only (path-traversal tests). FFmpeg is called with argv lists, never a shell. 200 GB per-file cap; 5 MB request-body cap. |
| Webhooks | HMAC-SHA256 `X-Hub-Signature-256` is verified with constant-time compare. Events are deduplicated. Events older than 7 days are rejected (replay). The relay pull is HMAC-authenticated with a 5-minute timestamp window. |
| Feeds | `defusedxml` is used for RSS/Atom. 3 MB limit; http(s) only. |
| AI data | Sending frames to cloud AI needs explicit consent (`ai.allow_cloud_media`, off by default). Enabling a provider is an explicit, audited owner action. Budgets prevent runaway spend. |
| Audit | `security_events` records logins, failures, device revocations, settings changes, OAuth, restores, webhook signature failures and prohibited-setting attempts. |
| Self-modification | Agents can't change settings, credentials or code. Updates go only through signed installers. |

## Reporting
This is a private app. Record findings in `TODO.md` and fix them first.
