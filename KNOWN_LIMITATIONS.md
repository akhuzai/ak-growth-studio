# Known limitations (honest list)

## Not verified against a live Instagram account
Every Instagram interaction was tested against a **mocked** Graph API that mirrors the documented request/response shapes. Nothing has run against a real @Akhuzai token yet. Things to confirm on the first live connection:
- The exact **comment-like endpoint** for `instagram_manage_engagement` (we default to `POST /{ig-user-id}/likes?comment_id=` and can switch to `POST /{comment-id}/likes` with the `ig.like_endpoint_style` setting). Meta's docs couldn't be fetched from the build environment. The capability stays *unverified* until a live like succeeds.
- Which media insight metrics Meta returns for your account and API version (`reposts`, `reels_skip_rate`, `crossposted_views`, `facebook_views`, `follows`, `profile_visits`). Unsupported ones are learned automatically and shown as N/A.
- Audio API permission and response fields; the Trial Reels `is_trial` field name on media objects.
- The **paid partnership label** parameter name (June 2026) isn't implemented until confirmed.

## Platform constraints
- Instagram only provides insights from the moment this app starts recording snapshots. Follower *history* before installation isn't available and is never reconstructed.
- Instagram doesn't expose per-comment URLs, so the app links to the post instead.
- Instagram doesn't allow editing replies. The "AI reply edited by owner" case shows up as owner deletes plus a new human reply, and both are recorded.
- Stories and their metrics are only available for 24 hours.
- Media URLs can be missing (copyright restrictions, some collaborations). The app then analyses only the thumbnail and metadata, or the matching local original, and labels the analysis as partial.
- Webhooks need a public HTTPS endpoint: use the relay, or accept polling latency of roughly 1–3 minutes on new Reels.

## Analysis quality
- Audio classes (engine/exhaust-like, speech-like, music-like) are **signal heuristics**, not a trained classifier. They're labelled as such in the UI.
- Vehicle recognition needs an AI vision provider *and* your consent to send frames (or a local Ollama vision model). Otherwise recognition reports *unknown*, and caption text is shown only as a hint.
- Text-overlay detection needs AI vision. It isn't estimated locally.
- Local speech transcription (Whisper) isn't bundled yet.
- Content DNA, posting times and estimates need measured posts. With fewer than 3–5 posts per group they report *insufficient data*.

## Packaging
- The Windows `.exe` and macOS `.dmg` are produced by the GitHub Actions release workflow on native runners. They weren't built in the Linux development container. Code signing and notarization need your certificates (docs/BUILD.md).
- FFmpeg isn't bundled; install it with winget or brew.
- PWA offline install needs HTTPS: enable the self-signed LAN certificate and trust it on each phone.

## Other
- One owner per installation (by design).
- Competitor *discovery* (auto-finding accounts) isn't implemented, because it needs hashtag search access. You add accounts manually, then they're analysed via Business Discovery.
- Event calendars depend on the sources you add. There's no built-in Bahrain International Circuit feed URL.
