# Instagram API capabilities (researched 2026-11-27)

Sources: Meta Instagram Platform changelog and the developer blog (2025-12-03 and 2026-04-22 posts), Media Insights and Audio API references, as summarized by web search. **`developers.facebook.com` could not be fetched directly from the build environment** (blocked by its network policy), so the points marked ⚠ are unverified. Re-check them against the live docs before App Review. The app *probes* each capability at runtime and shows the real result in **Account Health > Capability matrix**.

| Capability | How the app does it | Login | Permission(s) | Status / notes |
|---|---|---|---|---|
| Account info, media, pagination | `GET /{ig-user-id}`, `/{ig-user-id}/media` | both | `instagram_basic` / `instagram_business_basic` | Standard |
| Insights | `GET /{media-id}/insights`, `/{ig-user-id}/insights` | both | `instagram_manage_insights` / `…business_manage_insights` | Advanced Access + App Review for production |
| Public comments (read, reply, hide) | `/{media-id}/comments`, `POST /{comment-id}/replies`, `POST /{comment-id}?hide=` | both | `instagram_manage_comments` / `…business_manage_comments` | Advanced Access + App Review |
| **Comment likes** (Like Media and Comments API, 2026-04-22) | `POST /{ig-user-id}/likes?comment_id=` (default) or `POST /{comment-id}/likes` (setting `ig.like_endpoint_style`) | Facebook Login | `instagram_manage_engagement` | ⚠ The exact endpoint shape wasn't confirmed from Meta's docs. A third-party source says Facebook Login is required and Stories/private accounts are excluded. The first successful live like marks it *authorized*. A permission/unsupported error marks it *requires App Review/unavailable*, and no workaround is attempted. |
| Content publishing (Reels) | `POST /{ig-user-id}/media` (`media_type=REELS`, `upload_type=resumable`) → `rupload.facebook.com/ig-api-upload/{v}/{container}` → poll `status_code` → `POST /media_publish` | both | `instagram_content_publish` | App Review. Resumable upload means no public media hosting. 50 posts/24 h limit, checked via `content_publishing_limit`. |
| Trial Reels | `trial_params={"graduation_strategy": "MANUAL"\|"SS_PERFORMANCE"}` on container creation | both | as publishing | Announced 2025-12. The app never shares a trial wider by itself. |
| Paid partnership label | — | — | — | June 2026 changelog entry. ⚠ Parameter name not confirmed, so it's **not sent** yet and is a documented TODO. |
| AI-generated disclosure | `is_ai_generated=true` on the container | both | as publishing | Sent only when you tick it |
| Audio API (June 2026) | `GET /ig_audio?audio_type=original_sound\|music` | Facebook Login | ⚠ unconfirmed (probed) | Read-only trend list with licensing type. Never auto-attached. |
| Reposts, shares, saves, skip rate | media insights `reposts`, `shares`, `saved`, `reels_skip_rate` | both | insights | `reels_skip_rate` needs enough views. If it's missing, it's stored as unavailable (N/A). |
| Facebook crossposted views | `crossposted_views` (IG + FB aggregate), `facebook_views` (FB only) | both | insights | Errors for non-crossposted Reels, stored as N/A. Labelled *cross-platform* in the UI. |
| Collaborative media | appears in the media list | both | basic | Read only |
| Stories | `/{ig-user-id}/stories` + insights | both | basic + insights | Only live for 24 h, so it's polled every 4 h |
| Comment webhooks | fields `comments`, `live_comments`, `mentions` | both | comments | Needs a public HTTPS endpoint: use the relay (Option A) or polling (Option B) |
| Business Discovery (competitors) | `GET /{ig-user-id}?fields=business_discovery.username(x){…}` | Facebook Login | `instagram_basic`, `pages_read_engagement` | Public professional accounts only |
| **Direct Messages** | — | — | — | **Permanently excluded.** Messaging scopes are rejected at OAuth time; messaging paths, params and webhook fields are blocked in `policy.py`. |

## Capability statuses shown in the app
`authorized` · `unverified` (permission granted, endpoint not yet exercised) · `requires_permission` · `requires_app_review` · `rate_limited` · `requires_reconnection` · `unavailable` · `not_connected`.

## Polling vs webhooks latency
- **Polling (default):** posts under 48 h old get their comments checked about every 2 min, recent posts every 15 min, older ones hourly or every 6 h. Polling stretches by up to 4× when Meta usage headers show pressure. So the typical delay for a new comment is 1–3 min on new Reels.
- **Relay:** Meta pushes in seconds, and the home app pulls the relay on each comment-sync run (every 2 min, or sooner when triggered). Polling continues at a lower rate to reconcile anything missed.
