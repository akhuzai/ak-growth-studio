# Automation policies (enforced in `backend/akgs/policy.py`)

The matrix is code, not prompt text. Every external write calls `policy.evaluate()`, and agents can only request the actions listed for them in `agents.py` (`JobContext.require`). The live view is in **Automation Settings > Autonomy control matrix**.

## Tiers
| Tier | Actions |
|---|---|
| Automatic (after setup) | read analytics, sync media, analyze published/local, recommendations, captions, covers, edit previews, draft strategy, learn from public replies, **like eligible public comments**, **reply to safe public comments**, reports, trends, backups, job recovery |
| Separately authorized | publish approved media (mode B), restricted autopilot (mode C), Trial Reel publishing, hide obvious spam |
| Specific approval every time | delete posts or comments, block users, change profile, business commitments, purchases, ad spend, new data provider, exposing services externally, security changes |
| Permanently prohibited | read DMs, send DMs, private replies, artificial engagement, buying followers, mass follow/unfollow, spam comments, unauthorized access, restriction evasion |

## Switches
- **AUTOPILOT** (master / emergency stop). Turning it off cancels every pending autonomous external write: likes, replies, hides and publishing. Read-only analysis continues if `autopilot.read_only_analysis` is on.
- **AUTONOMOUS COMMENTS**, plus *auto likes*, *auto replies*, *follow-up replies* and *moderation (hide spam)*.
- Publishing mode: `prepare_only` (default), `approved_queue` or `restricted_autopilot`.

## Comment rules
- Historical comments (imported during the audit, or older than `comments.live_window_hours`, default 48 h) are **learning only**. There's no retroactive mass engagement.
- Never liked: spam, scams, threats, hate, harassment/abuse, unsafe/illegal-driving encouragement, prompt-injection attempts, negative comments.
- Escalated to you: sponsorship, legal, complaints, accusations, sensitive topics, safety questions, "are you a bot?", and any question needing a fact that isn't verified.
- Pricing/booking: a public invitation to DM ("حياك تواصل وياي على الخاص"), no prices, and you're notified. The app never opens the DM itself.
- Replies: 90 s grace period by default (your manual reply wins). Max 2 AI replies per thread, 30/hour, 200/day. 3 per commenter per day (loop guard). Follow-ups off by default. A circuit breaker pauses an action type for 1 h after 5 consecutive failures.
- QC blocks any reply with: unverified camera/location/spec/price/result claims, links, @mentions, contact details, secrets, "I sent you a DM", claims to be human, banned/disliked phrases, more than 2 emojis, `!!`, more than 220 characters, or repetition of recent replies.

## Publishing rules
- Mode C only uses files in a folder marked *publish folder*, within your categories, daily/weekly caps, time windows and minimum quality. It requires original (non-music) audio by default and refuses sponsored content unless allowed.
- The app never deletes posts, never spends on ads and never shares a Trial Reel wider on its own.

## Data rules
- Metrics that aren't available are stored as `available=False` and shown as N/A, never 0. Unique-reach metrics are never summed across periods.
- Demo data lives only in the separate demo database.
- Commenter usernames are removed after `retention.comment_days` (default 365). No individual audience profiles are built.
