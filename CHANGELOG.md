# Changelog

## Red number for failed uploads, YouTube limit (26 Dec 2026)
- The daily YouTube limit no longer counts his long videos, and never holds a Reel that he sends himself.
- A failed upload no longer counts as a problem once he rejected that video or it went up on a later try.

## Hide the number plate, his own long videos to YouTube (25 Dec 2026)
- A button above Approve hides the car's number plate in the whole video: a sharp box of the plate's own size, filled from the plate's colours, that moves with the car on every picture. The size is measured per video and per shot. One press brings the plate back; seconds in which no plate was found are named. Approve waits until it is done.
- A finished long video that waits in Movies/AK Studio/YouTube goes up as it is (8K stays 8K). A file that is still being exported or cut short is refused by its size, its age and its own structure. One file goes up once; an upload that broke off is not repeated until somebody has looked at the channel.

## A refused upload goes through a link (25 Dec 2026)
- Instagram's upload host answers "Request processing failed" to good videos (23 Dec once, 25 Dec three times; other projects report the same). The app then lets Instagram fetch the file from the short-lived link that Trial Reels use; if it cannot use the large copy, a 1080 one is sent. The Reel is posted only once, at the end.
- A failed Reel that went up through the queue leaves the approvals page by itself.
- A Reel whose upload failed goes up right away when he approves it again, not at the end of the line, and keeps its 5 Collab names (4 or 5 names no longer block Approve).

## Photos page (25 Dec 2026)
- A page only for photo posts. A folder with a `post.json` in Movies/AK Studio/Photos becomes a post that waits for him: he swipes through the pictures, changes their order, removes some, edits the caption and the time, and approves or rejects with a note. The pictures are copied, so the ones he approved are the ones that go up; his folders are only read.
- An approved post goes up as an ordinary approved item, 19:00 on the first day with nothing else (or his own time). Instagram fetches the pictures from the short-lived link that Trial Reels use; it now serves the pictures of one post. If Instagram's answer is lost after the last step, nothing is sent again by itself.

## More tags by the kind of car, Collab invites that arrive (25 Dec 2026)
- Tags: the maker, its Gulf and Bahrain accounts, the big pages and the owners' groups of that car, up to Instagram's 20. An account that allows no tags is left out instead of stopping the upload.
- Tags, up to 5 Collab partners and the place can change on a Reel he already approved (`POST /api/studio/daily/{id}/people`); it approves nothing. Those partners are invited from Instagram itself after the upload, because an invite named by an app is listed as pending without telling the person.

## Letters keep each company's own name (24 Dec 2026)
- A name or a store visit written in one company's letter was learned as his wording and copied into the next letters. Such changes are no longer learned, and the ones already kept are not used.

## One Reel every two days, sharper uploads (24 Dec 2026)
- Approved Reels go up every second day (setting `studio.daily_every`). Approved ones can get new days in a chosen order; their text and people stay as he approved them.
- Videos made from his album keep the size and frame rate of the original file. Approved ones that were made smaller are rendered again, cut for cut; text, people, day and approval stay.
- Uploads: 1920 wide (the widest Meta's API takes) and up to 22 Mbps instead of 1080 wide and 16.

## No repeated videos (24 Dec 2026)
- Every video gets one look: a typical picture, and the maker, colour, place and light seen by the free model on his own computer. A new video with the same car on the same outing as one he already got is refused for good, before its 4K original is downloaded. "Already got" includes what he rejected.
- When the model has to wait, nothing is offered yet. Waiting videos are checked again at every run.
- Reels he already posted are no longer offered as new edits; only when he asks for one himself.

## Partnerships: one press per company (23 Dec 2026)
- "Approve and open their chat" now copies through the Mac itself (the app window refused the copy), opens the company's chat, records it, and brings the next company with its letter ready. One button takes a letter back that he did not send.
- The page says what happened: the chat was opened. Sending stays his, because Meta lets no app start a conversation; the app still has no access to messages.
- Companies without a known Instagram account are hidden and get no letter. Their account is looked up through Meta's official API and counts only when it names the company's own website.


## 2026-12-23 - Partnership letters in his own words
- First letters follow his two model letters: they open the door, name no single product, date or number of videos, and are shaped by the kind of company. Numbers are rounded down from today's real ones.
- "I sent it" only recorded a letter and looked like sending. It is now "Mark as sent by me", the page says when the app cannot send, and a letter marked by mistake can be brought back. The Sharaf DG letter returns to the waiting list.
- His terms are rules in the central memory. Loans and trial units that go back are recognised in answers and refused. What he changes in a letter is used in the next ones.

## Partnerships: letters to the shops' Instagram (23 Dec 2026)
- "Approve and open their chat" copies the approved letter and opens that shop's chat in his own Instagram; he presses send. The app still has no access to messages (Meta lets no app start a conversation).
- Companies he named himself get a letter without a high score. Prices and offers are cut from product names.

## Brand Collaborations: his own list and tone (23 Dec 2026)
- His list of companies with country and category; an agent and its brand are never both written to. Companies without a known website are looked up as professional accounts through Meta's official API, and the page says when an account was found by name only.
- Every letter in Arabic and English in his own tone; only the version on the screen is sent. Gulf shops get Arabic. Answers in Arabic are understood too.
- Already contacted / Existing partner buttons, costs, usage rights, video idea, full table. His phone number lives in his settings only.
- A website written with https:// is read correctly.

## Partnerships after the first real round (23 Dec 2026)
- The product to ask for is chosen by how it suits his filming (suction, action camera, magnetic, engine sound), not by date alone; phone and fashion items never.
- Shops without a public product list: product pages linked from the home page. Short brand names (SPINN), corrected websites, a "Not proven" tab, and he can enter the right website himself.

## 2.0.47 - 2026-12-23 (installer)
- Repair: the partnerships update used two standard Python modules that the packaged Mac app does not contain, so the app could not start. They are replaced by own small readers
  (`partners/imap.py`, `web.Robots`), and `tests/test_bundle.py` now stops any update that imports something the packaged app lacks.
- Safe mode: an update is confirmed 45 s after the whole app was built, not 45 s after the program began (a slow start used to confirm a broken update).

## Brand Partnerships (23 Dec 2026)
- New page `/partners` and package `akgs/partners`: finds companies, proves them on their own websites (robots.txt respected, public https only), scores them out of 100 with reasons, writes personal letters, follows up twice at most, reads answers and flags terms against the owner's conditions.
- Nothing is sent before the owner approves that exact text. At most 5 letters a day; an interrupted letter is never sent again by itself.
- His mailbox is optional (app password in the secret store, opened read-only, only companies he wrote to).

## Update (23 Dec 2026): a real Reject button
- Approvals: a red Reject next to Approve, and on the videos he already approved. A rejected video never comes back (its footage counts as used)
  and the next one is made at once, until seven wait again. New album videos come first, his archive only when the album has nothing left.
- A new video gets an opening in front only when that shot is stronger than its start; more first lines, so they repeat less.

## Update (23 Dec 2026): new album videos start at the launch
- The exam ran on his Mac: qwen3.5:9b found a strong shot first in 8 of 12 Reels, the measured numbers in 6 of 12, so it is in use.
- A video he never posted starts at its first second when the eye finds the launch clearly stronger than every later shot (before, a weaker shot
  from after the finish line was put in front). New videos with the strongest measured moment come first.

## Update (23 Dec 2026): a course and an exam for the editor
- `studio/eye.py`: a free local model that understands pictures gets a lesson from his own Reels (strong next to weak shots; openings he approves join it),
  then an exam on 12 other Reels labelled by a person. It chooses openings only when it beats the measured numbers; otherwise nothing changes.
  Tests use a mocked model: the real result is known only after the exam ran on his Mac.

## Update (23 Dec 2026): the editor sees
- Strong moments are now also found by eye (glow behind the car, smoke, kerbs, slides), not only by sound; a calm shot can no longer win.
  Measured on 15 of his 2026 Reels labelled by eye: the first pick was a strong shot in 10 instead of 6, the first three in 29 of 45 instead of 15.
  The thresholds were tuned on these same Reels, so expect less on new ones; coloured kerbs are still sometimes taken for flames.
- His approvals and rejections move each sort of opening up or down.

## Update (23 Dec 2026): his 4K originals
- `studio/album.py`: the iCloud album he shared (link in the setting `media.album`) is measured from Apple's small copies and matched to his Reels by sound.
  One original at a time is fetched for an edit and deleted right after. Videos he never posted take turns with the best of the archive.
- When iCloud does not answer, or the file is HDR, the edit is made from Instagram's copy as before.
- YouTube: stitched montages never go up by themselves, and old promo lines never become a title.

## Update (22 Dec 2026): Insta360 word on every edit
- Daily Reels, trial versions and new YouTube edits get the Insta360 word when the source does not already show it (checked on 19 of his Reels by eye: 5 have it, all 5 found, none of the others).
- New edit format: three strong seconds, then the whole clip uncut.

## 2026-12-22 - Trial Reels tests
- **Same Reel, two to five openings, as Trial Reels** (`studio/trials.py`): one card, one approval; same caption; one an hour; compared at the same age (24 h, at the latest 72 h).
  When Instagram does not confirm the first one as a trial, the others are cancelled and trials stop.
- `ig/onelink.py`: Instagram fetches the file from a short-lived public address (Cloudflare quick tunnel, checksum verified) that serves that one file only. The resumable upload ignores trial_params.

## 2026-12-22 - YouTube titles in more languages
- `crosspost/languages.py` (idea from VideoLingo): the local model translates the titles of the most watched public videos into Arabic, Spanish, German, French and Japanese;
  code checks names, numbers, emoji and script; five videos per proposal; written with `localizations` only after the owner approves. The original title and description stay as they are.

## 2.0.46 - 2026-12-22 (installer)
- **Updates from the phone**: a phone can see, approve, reject and revert updates after the owner allowed that phone once on the Mac (Developer page). New code can still only
  be proposed on the Mac, and only the Mac can allow a phone or switch developer mode. `api/routes_dev.py` is a protected file, so this needs an installer.
- Microphone permission for the desktop app (Info.plist). A failed button no longer shows "Done" on the Developer page.

## 2026-12-22 - The company leads itself
- **Own rounds** (`office/lead.py`, every 2 h, night included): code finds what the account needs and starts the employee; every 5 h the local AI looks for one thing nobody prepared.
- **Results** (`office/results.py`): every video judged at the same age against his others, causes written down, the choice of footage follows (`office.strategy`, versioned).
- **Quality instead of task counts**: approvals and real views. Hired employees need a goal that code can measure and leave when far below it after 30 days.
- **Team knowledge**: findings are shared (`tell_team`) and shown to colleagues.
- **Home page**: decisions, what was done meanwhile, what goes up next, results, strategy changes. **Works / trial / broken** list from real use only.
- **Voice**: recording -> text on his computer (Ollama + Gemma 4). Word replies to comments need his approval of real samples.
- Fixed: traits from the sound analysis were compared with Reels that were never analysed (the strongest were analysed first), so their effect was overstated.

## 2026-12-22 - His own AI, 0 dollars
- **Local AI** (`ai/local.py`): the app installs Ollama itself (official release, SHA-256 checked), downloads open models that fit the machine and runs them on its GPU.
  Embeddings run on the CPU. Background work steps aside on battery, when memory is short, or while he waits for an answer.
- **Entrance exam** (`ai/bench.py`): Bahraini reading, choosing the right tool, valid JSON, agreement with real judged comments, speed. The winner is used; repeated every 30 days.
- **`ai.free_only`** (default on): a paid provider is never called. Word replies to comments wait for his approval of the local model's samples (`ai.local_replies`).
- **Memory by meaning** (`office/knowledge.py`): chats, decisions, proposals and Reels; facts about him are kept only with his own words as proof.
- The Mac stays awake while plugged in. Microphone allowed for the app's own page (the header blocked voice input).

## 2026-12-22 - The company and the central AI
- **Central AI** (`office/brain.py`, page Assistant, text and voice): reads real data, starts employees through 19 tools, remembers, follows a task until it is
  finished and reports back. Works with any provider routed to `chat`. Runs as background jobs, so no page has to stay open. It cannot publish, message or change settings.
- **Approvals center** (`office/inbox.py`): every proposal is checked by quality_assurance and brand_voice first; approve / edit / reject with a reason; approval carries it out.
- **Memory** (`office/memory.py`): his rules, his decisions (including the reason of a "no") and measured facts. They change which car comes next and how the caption starts.
- **Research** (`office/research.py`): why Reels win (bootstrap interval), similar accounts, YouTube chart, ideas with a number behind each, sponsor offers with real numbers.
- **Director** (`office/director.py`): every 30 min measures real output, retries failed reads once, moves capacity, hires specialists for proven gaps (max 6), lets go after 10 useless rounds.
- **Day review** after 21:00 Bahrain. Failures on the Agents page are now the last 24 hours only. `studio.auto_publish_recuts` switched off on his Mac: YouTube edits wait for him too.
- Fixed: RSS items lost their date and summary; old template ideas are dismissed.

## 2026-12-22 - A Reel a day, YouTube by itself, new look "Titanium"
- **Daily Instagram Reel** (`studio/daily.py`, job `studio_daily`): a week of finished new edits of his own older footage. Clean picture,
  original sound, caption in his format, his fixed tags, maker / Bahrain dealer tags only after Instagram confirmed the account, Collab
  invites from the partners Instagram lists on his earlier posts. He approves each one (`POST /api/studio/daily/{id}/approve`); it is posted
  at 19:00 Bahrain (or the best measured hour), one a day. What he changes in the tags is remembered per brand.
- **YouTube line** (`studio/factory.py`, job `studio_queue`): checked edits go up one by one within the pacing rules while
  `studio.auto_publish_recuts` is on (his standing approval, YouTube only). Instagram edits can never enter this line.
- **Same footage** (`studio/dupes.py`): recognised by the loudness curve. Cross-posting skips a Reel whose footage is already on YouTube, and
  new edits never use the same take or moment twice. Limit: a take whose sound was replaced by a song is not recognised.
- YouTube edits may open with one line of his own words for 2.4 s (`studio/opening.py`); nothing else is drawn.
- Interface: five places instead of 37 links, the approvals desk is home (`pages/Desk.tsx`), the old Live page is at `/live`.

## Rescue edits (studio/rescue.py) - agent/rescue, 22 Dec 2026
- New: `studio/rescue.py`, job `studio_rescue` (editor, daily, max 2 drafts per Bahrain day), `GET /api/studio/rescue`,
  `POST /api/studio/rescue/make {media_id?}`. Reels whose public Short is >= 24 h old with a known count < 50 views, by
  Instagram views, get one different 12-35 s edit from their own file: opens on the strongest moment that is not
  already the original's opening, ends on the footage right before it (continuous loop), no text on the picture, other
  title/description from his own words. Refused when it does not measurably differ. Publishing = the existing
  studio_publish path and switches (off by default); it waits when `crosspost.core.upload_room` exists and says no.
- Fixed in recuts: clicks at the cuts (12 ms fades); sound up to 0.1 s longer than the picture (whole frames, trim after
  loudnorm); QC let silent stretches through; car label sat low in the frame and was small; Instagram-music Reels were
  used as "original sound"; "Flames" is titled only when his caption/hashtags say so; a failed or cut-off upload is
  looked up on the channel before any retry; the daily number is checked again at upload time; write lock released
  before analysis; a recut on the channel is no longer taken for the YouTube copy of a new Reel (inventory.py).

## Hot patch 2026-12-22
- Replies: gear credited as a handle in the caption (@theghostmount) counts as known; "won't" is no race result; a flag is one emoji. These blocked good answers to real questions.
- Editor: finished edits made outside the app can be added from the project's repo (pinned commit + sha256, QC); only the owner publishes them.
- Editor: state the audio layout around loudnorm (render failed on the Mac for Reel 304); a one-line caption still gets a different title.
- Save one of your own Reels to Movies/AK Reels (official API copy, never overwrites): POST /api/studio/reels/{id}/save.
- Video editor: an always-loud onboard now gets 'highlight' moments measured against itself (41 of 54 analysed Reels had only 'calm', so no recut or rescue was ever made). Checked on two real 4K files. 10 Reels per analysis run (was 3).
- Editor page: watch, publish or discard new edits (GET /api/studio/recuts/{id}/file).
- YouTube uploads are paced: older Reels one at a time (150 min apart, 07-20 Bahrain, under 6 in 24 h) and nothing goes up as the 10th+ video of 24 h. Measured on his channel: 142 Shorts uploaded after 10+ others in 24 h have a median of 6-12 views (correlation, all years).
- Cross-post page shows real watch hours and Shorts views against the YPP limits. Pages reload by themselves after a restart. Network page no longer says 'stopped' while loading.
- YouTube: titles made only of #tags/@mentions now count as raw titles, so old videos get a real title (his own words stay).
- Long videos: a theme whose clip lengths are not known yet is judged by his other Reels, instead of counting as 0 s and being skipped.

## Video editor (studio/) - agent/editor, 21 Dec 2026
- New package `backend/akgs/studio/`: `moments.py` (loudness per 0.25 s, onsets, motion, sharpness, exposure,
  stability, cuts on ~320 px frames at 6 fps; kinds launch/rev/flyby/possible_flames/calm, heuristic documented;
  cached in `Media.features["moments"]` / `LocalAsset.analysis["studio_moments"]` by version + size/mtime),
  `score.py` (0-100 viral-potential ESTIMATE with components hook/quality/sound/motion/rarity/past/fit,
  `recalibrate()` from real Reel views), `recut.py` (new 1080x1920 Shorts 15-45 s from several Reels: series
  engine_sound/launches/flames/car; strongest first, second strongest last, loudnorm, original sound only, car label
  only from verified fact or his own caption via crosspost/cars.py; never one Reel >= 80 %), `qc.py`, `service.py`.
- Agent `editor` (Video editor): jobs studio_analyze (every 30 min, 3 Reels, most viewed first), studio_recut
  (daily, `studio.recuts_per_run` drafts), studio_publish (YouTube via crosspost.youtube.publish, notifySubscribers
  false, policy publish_approved owner_approved=True, idempotent sidecar status).
- Settings: `studio.auto_publish_recuts` False, `studio.recuts_per_day` 2, `studio.recuts_per_run` 2, `studio.weights`.
- API `/api/studio`: GET status, GET moments, GET recuts, POST recuts/make, POST recuts/{id}/publish,
  POST recuts/{id}/discard, POST settings. Tests in tests/test_studio.py (7 new).

## YouTube inventory, duplicate protection, analytics, Content Resurrection (branch agent/inventory) - 2026-12-21
- **Channel inventory** (crosspost/inventory.py): every video on the channel read with the YouTube Data API (about 45 quota units for ~1,050 videos), stored in `<data>/youtube/inventory.json`; daily job `youtube_inventory`; Shorts vs long, raw titles (Insta360 file names, dates, empty), missing descriptions, views/likes/comments (hidden = N/A, never 0).
- **Duplicate protection**: before any YouTube upload (also "Post now") the channel's newest uploads are re-read when older than 15 min and the Reel is matched (his Instagram link, same length +-1 s within -1/+3 days, date title = Bahrain posting date, same first line >= 0.85). A match ends "skipped - Already on YouTube: <url>". Older-Reel uploads (backfill) run only after a full channel read and go most viewed first.
- **Analytics** (crosspost/analytics.py, job `youtube_analytics` every 3 h): YouTube Analytics API v2 (28 days by day; watch time by content type 365 d; Shorts views 90 d), cached 1 h; approximate YouTube Partner Program progress (fan funding 500/3/3,000 h/3M; ads 1,000/4,000 h/10M until 31 Jan 2027, 1,000/8,000 h/20M from 1 Feb 2027) with the note "approximate - YouTube Studio Earn page is the official number". Needs one reconnect of YouTube (new read-only scope yt-analytics.readonly); without it everything is N/A. Views/likes snapshots at 24 h/72 h/7 d/30 d.
- **Content Resurrection v1** (crosspost/revive.py, job `youtube_revive` daily): long raw sessions first (watch hours). Evidence = his Reels posted 1 day before to 4 days after the recording date + an OpenCV check of YouTube's thumbnails against the Reel covers. Long session -> "<cars from his hashtags/verified facts> | onboard POV session (<date>)", "In this session: ..." and the Reels' links; raw Short -> the Reel's YouTube title/description + "Filmed <date>"; Shorts of a session get "Full session: https://youtu.be/<id>" as first line; one playlist per session date (long video + its Shorts). His text is never removed; nothing is deleted. Writes only when the owner presses Apply (or turns on `publishing.youtube_revive_auto`), max 20 video edits and 60 playlist operations per day, full history and rollback.
## Long-video factory v2 (branch agent/factory, backend only) - 2026-12-21
- Why: YouTube watch hours are the urgent goal (Earn page 109 of 3,000 qualified hours; 16 h in the last 28 days). Long, landscape, themed videos made from the owner's own Reels, twice a week, with no work from him.
- `crosspost/compile.py` rewritten (v1 made one vertical pile of the most liked Reels):
  - 1920x1080 landscape: each vertical clip centred over itself scaled to cover and blurred (blur at quarter size), 30 fps, yuv420p, x264 crf 20 veryfast; each clip rendered as an exact-length segment, joined without re-encoding the picture; the joined audio is loudness-normalised once (I -14, TP -1.5, LRA 11; measured first, then applied linearly) -> AAC 160k 48 kHz, faststart. No music, no added sound.
  - Themes from his own data only: cars (Porsche GT3 RS/GT2 RS, Ferrari, Lamborghini, Nissan GT-R, Audi R8, Supra, BMW M, Corvette) from his hashtags/captions/verified facts; formats (flames: fire/flame words, a 🔥 only fills up to 8 min; drag/launch/rolling race; sound); periods (best of last month, best of last year, last N days). Rotation starts with his strongest proven content (ig_top_reels.tsv): Porsche GT, Ferrari, Lamborghini, GT-R, flames, then drag, sound, best of month, best of last year, Audi R8, Supra, BMW M, Corvette.
  - Clips ranked by Instagram views (perf.latest) then likes; order: hook (2nd best), build up, best last; 8-12 min target, skipped under 4 min; no clip reused within 60 days (best-of-year may); never deleted, trial, story, Instagram-music or file-less Reels; possible-child captions left out only when the child-hold switch is on.
  - Small lower-left car-name label for the first 3 s of a clip, only when his caption/hashtags/verified facts name the car (new `crosspost/cars.py`, never guessed); Pillow PNG + overlay (no drawtext).
  - Title <= 70 chars from words his clips support ("Bahrain" only if they say it), e.g. "Porsche GT2 RS & GT3 RS Sound Compilation | Bahrain"; description: one intro line, chapters from his captions (00:00 first, >= 3, each >= 10 s), "Filmed on Insta360" only if his captions say insta360, links to the Reels used, 3 of his hashtags; notifySubscribers on, category 2, privacy from the existing setting.
  - Thumbnail 1280x720 JPEG < 2 MB from the sharpest of 8 frames of the best clip (Laplacian variance), big outlined words ("GT3 RS SOUNDS", "FLAMES", "BEST OF 2025"); `youtube.set_thumbnail` (thumbnails.set). A refused thumbnail (e.g. channel not verified) keeps the video and records the reason.
  - QC before upload (failure = no upload, reason kept + notification): length within 1 s of the plan, frame size, audio, no clip under 3 s, valid chapters, title (non-empty, no '@', no hashtag, no car name his data lacks).
  - Never uploaded twice: an interrupted upload is looked up on the channel by its exact title before any new upload; the rendered file is reused on a retry; one long video is made at a time.
- Schedule: setting `publishing.youtube_long_schedule` (default Tue + Fri 18:00 Bahrain); `compile.schedule_tick` (one line in `core.scan`) queues the next rotation theme once per slot, only while Autopilot, Cross-post and YouTube are on and connected; a run that waited over 24 h is dropped. History in `publishing.crosspost_compilations` (last 50); rotation state in `publishing.youtube_long_state`.
- API: GET /api/crosspost/youtube/long (schedule, next slot, next theme preview with clips + estimated length, history; ?theme= to preview another), POST /api/crosspost/youtube/long/settings, POST /api/crosspost/youtube/compilation now takes {theme?, days?, title?}. The job keeps `ctx.require("publish_approved", owner_approved=True)`; the scheduled run also needs Autopilot (gate not manual).

## Cross-post (on 2.0.45, through the Developer page) - 2026-12-21
- Owner 2026-12-21: "whatever I post on Instagram myself, take it and post it on TikTok and YouTube without me posting it through the app".
- New page **Cross-post** (Content group). Turn it on once (second press confirms): from that moment every new Reel posted on Instagram is re-published by itself, 15 min after posting (setting; time to delete a mistake). Older Reels: "Post now" on each.
- **YouTube** (free, official YouTube Data API v3): the owner's own Google Cloud OAuth client (Desktop app; "Import from Downloads" reads the downloaded client_secret_*.json, or paste id + secret), loopback OAuth with PKCE, resumable upload (resumed once if interrupted), title from the caption's first line, caption + Instagram link + #Shorts as description, hashtags as tags, category Autos & Vehicles, privacy public/unlisted/private. YouTube stopped forcing uploads from unverified API projects to private on 2 Nov 2026 (YouTube API revision history).
- **TikTok**: TikTok lets only audited apps post publicly by themselves (unaudited = private only). Two routes: the owner's own TikTok developer app sends the video to his TikTok inbox (Content Posting API, Upload / video.upload, desktop PKCE with hex SHA-256) and he presses Post in TikTok; or his Upload-Post account (paid plan for TikTok) posts it publicly with no tap.
- The file: the matching Library original when it is the same cut (length within 0.6 s, not landscape), else the Reel file from the Instagram Graph API. Reels with Instagram music are held for the owner (the API gives no file for them and the music is not licensed off Instagram); setting hold / skip / send anyway. Trial reels and stories are left out unless switched on.
- Safety: runs only while Autopilot (emergency stop) and the owner's Cross-post switch are on, or when he presses Post on one Reel; every upload goes through `JobContext.require("publish_approved")` under the new Cross-poster agent; state per Reel and platform on the post (`features.crosspost`), never uploaded twice (an interrupted upload is looked up on the channel first; Upload-Post requests carry an Idempotency-Key); secrets only in the encrypted SecretStore, never returned by the API; OAuth callbacks accept only a state this app created in the last 15 min. No DM scope or path anywhere.
- Fix (same day, after the first real run): a Reel Instagram reports as deleted/archived ("Unsupported get request ... does not exist") is never uploaded - Post now refuses it, a job for it ends as "skipped" instead of retrying and staying "queued", and the Reels list marks it "deleted on Instagram" without a Post button. Other Instagram errors while getting the file retry later.
- YouTube rules from the team's research (21 Dec): titles = first caption line + the car/place from the owner's own hashtags as words ("R35 🔥 | GTR35 · Bahrain"; gear/program tags like insta360 or risingtalents never in titles); descriptions without Instagram @-syntax, 3-5 hashtags incl. #Shorts, the Instagram link; 5-8 tags; owner/team titles per Reel (POST /api/crosspost/meta) win.
- Fix titles of Shorts already posted: POST /api/crosspost/youtube/refresh (videos.update; needs one reconnect for the new edit permission youtube.force-ssl; only changed videos are sent).
- Older Reels push for YouTube money: setting "Older Reels to YouTube each day" (0-20, most liked first, never deleted/trial/Instagram-music), uploaded quietly (notifySubscribers=false); backfills pressed by the owner are quiet too. Channel subscribers/videos/views shown as "Road to YouTube money" (cached 10 min).
- First real run (21 Dec, owner's request "take the last two weeks' Instagram videos and upload them to YouTube"): 10 Reels posted as public Shorts on the owner's channel; 4 were already deleted on Instagram and were skipped; the trial reel was left out.
- API: GET /api/crosspost, POST /api/crosspost/settings, /youtube/client, /youtube/client/import, /youtube/connect, /youtube/disconnect, /tiktok/client, /tiktok/connect, /tiktok/disconnect, /upload-post, /upload-post/disconnect, /items/{id}/{platform}/send, /items/{id}/{platform}/skip, /scan-now; public GET /youtube/callback and /tiktok/callback/. Schedule crosspost_scan every 10 min. UI bundle v3-crosspost.

## v3 (on 2.0.45, through the Developer page) - 2026-12-20
- Like guard (owner 2026-12-21: "every few likes check it works and whether a block happened; if a block happens stop at once"):
  - The first like Instagram refuses as abusive / disallowed / blocked stops automatic likes at once (was: after 5 failures in a row). They stay stopped until the owner presses Resume likes (Live or Inbox); queued likes are kept, nothing is cancelled; notification "Likes stopped".
  - Every 10 likes (setting `comments.like_guard_every`, Automation page; 3 after a start or resume) the app reads like_count on Instagram for the last liked comments. 1+ = likes land. 0 on two of them while a comment liked a day ago shows its likes = likes are not landing -> stop. 0 everywhere = like counts prove nothing: no false stop, the guard keeps stopping on Instagram's error messages.
  - Live page: red banner + Resume when stopped, guard line under Like speed (last check, Check now). API: GET /api/comments/like-guard, POST .../resume, POST .../check-now (read only).
- Page-by-page check (20 Dec, after approval): all 37 pages and their 51 tabs open with no crash, no failed request and no broken value; 162 interface calls all exist on the backend; all 43 settings fields save. Fixed:
  - Activity page reloaded 200 rows for every streamed line, and with a filter on it streamed old lines again (149 requests in 10 s). Now the stream starts at the newest line and a burst causes one reload, at most every 2 s.
  - A reply that vanished because the commenter deleted their comment raised "You removed an AI reply" and a removal lesson. Now it is recorded as `ai_parent_deleted`, without a notification or lesson.
  - "What works" no longer reports "0% vs 0%": Instagram has reported 0 likes on all 681 replies read so far, so styles are compared on whether people wrote back (longer replies 10.9 % vs emoji-only 1.1 %); a difference under 5 points is not reported.
  - Long text values in number tiles (e.g. reply provenance on Brand voice) use a smaller size.
- Fix (after the live check): a reply that vanished because the commenter deleted their comment was counted as "removed by the owner" and shown to the lesson writer as "DELETED BY OWNER". Those are now excluded; other vanished replies are described as "deleted by the owner or removed by Instagram", and the lesson writer may not write one fact for every video (track, car, camera).
Owner: "rebuild the app, professional in everything; the comments must understand and learn before replying, and
understand everything that happens across all the content; research features and add them".

The comment brain (backend, 15 non-protected files, proposed on the Developer page):
- Think before replying (`comments/brain.py`): before each reply the prompt gets who is talking (their earlier
  public comments on the account: first time / returning / regular / superfan, usual language, mood, the replies
  they already got), this post right now (comments, mood, the questions people keep asking and which are open,
  latest numbers), the whole account right now (newest posts, what the audience keeps asking for, hot posts) and
  what was learned (owner-approved rules, measured outcomes). Public comments only.
- Self-check (`comments/critic.py`): every written reply gets a second careful read (cheap model) - does it answer
  what they meant, is it generic, does it invent a fact, could it start trouble. Rewrite once or like only. A person
  never gets the exact same reply twice (free deterministic check, also with the AI off).
- Learning (`comments/learning.py`): likes on our replies are now read with the comment listing (graph.py) and
  kept; outcomes per reply style (emoji / short / asks back / longer): liked back, wrote back, deleted by the owner.
  Measured only, shown with sample size, nothing compared below 20. A daily job turns corrections and deleted
  replies into candidate lessons that wait for the owner's approval; the owner can add his own rules.
- Teach me: questions the brain could not answer (missing car / camera / place...) are grouped per post and topic;
  the owner answers once, a verified Fact is stored (per-video facts only for that post) and every open comment of
  that group is answered again.
- Account pulse (`intel/pulse.py`, every 10 min): comments 24 h vs the day before, mood, new people, busiest and hot
  posts; a pile-on (5+ negative in 3 h and 40 %+ of the post's comments) notifies and pauses automatic replies on
  that post for 6 h (setting `comments.pause_on_negative_spike`).
- Smart like pacing: likes went out in bursts (up to 25 within seconds every 30 s until the hour's limit), the
  pattern Instagram flags as abusive. Now one like about every 3600/limit seconds with jitter, at most 3 back to
  back; an "abusive" block halves the speed (floor 20/h) and every clean day raises it 20 % until the owner's limit.
- Brain API `/api/brain/*` (overview, comment dossier, posts, people, person, lessons, outcomes, gaps, teach, pulse).
- Settings: `comments.brain`, `comments.self_check`, `comments.smart_like_pacing`, `comments.like_pace`,
  `comments.pause_on_negative_spike`. New schedules `brain_pulse` (10 min), `brain_learn` (daily).

New interface "Pit wall" (UI bundle `v3-pit-wall`):
- Design system: Barlow (road-sign heritage) for text, Barlow Condensed for numbers, IBM Plex Sans Arabic; racing
  flags for state (green running, yellow waiting, red stopped, purple best); ink primary buttons, AK red for the brand,
  redlines and stop states. Dark and light themes. Fonts are bundled (no outside requests).
- Shell: grouped sidebar (Overview, Comments, Content, Plan & grow, System, More tools), page search (Cmd/Ctrl+K),
  master switch needs a second press to turn on, Arabic/English with right-to-left layout.
- Live is the home page: rev-counter gauges (done %, left, speed vs the hourly limit with a redline), status tiles,
  newest comments / replies / likes (auto-refresh), live log, account pulse.
- Inbox: list + side panel showing how the brain read the comment (steps, self-check), who the person is, this
  post right now, reply / like / correct.
- Brain page: Teach me, Lessons (approve / reject / add), What works (measured), People (top commenters, profiles),
  Posts (what the app knows per post), and the four switches.
- Research (Meta changelog 2025-2026): Reels skip rate, reposts, Facebook views, AI label and collaborators were
  already supported; added the outcome learning and pacing above. Caption polls / comment prompts and the paid
  partnership label (Facebook-login only) are noted for a later version.

## 2.0.43
- UI bundles through the Developer page: the web interface can now be changed without a new installer. Claude builds it (`scripts/pack_ui.py`), pushes `ui-patches/<name>.zip` to the project's GitHub repo, and `POST /api/dev/propose-ui` downloads it (fixed host and path), checks every file (types, size, no path tricks, no Direct Message API), lists each added/changed/removed file for the owner, and activates it only on Approve (served from `patches/active_ui`). Revert removes it; a new app version retires it. `/api/dev/recovery` is a plain page that can revert a broken UI. Protected files (hotpatch, routes_dev) still need an installer.

## 2.0.42
- Comments that only got a like because the AI was unavailable (credit empty) are answered with an emoji when they are light (no AI needed), once per comment. This also fixes catch-up saying "nothing left" for them.
- Comments page: new "Like scan" row (last 2 days / last month / all posts): scans the posts' comments, the owner's own included, and likes every one without a like. No count limit; hourly and daily pacing still applies. Endpoint `POST /api/comments/like-scan` (with dry_run).
- Emoji-first replies: light comments (praise, jokes, greetings, no question) get a short emoji, no AI call. Questions, business and fact answers still get words. Setting `comments.emoji_first`.
- Every comment we answer is liked too (unless spam, unsafe or negative).
- Like sweep (inside `comment_sync`, at most every 10 min, 60 likes per run, newest first): likes every comment on every post that has no like yet, the owner's own comments included. Settings `comments.like_sweep`, `comments.like_sweep_days`.

## 2.0.41 - page-by-page check
- Fix: "Momentum" alerts (and extra polling) fired for old posts: 80 of 94 alerts were for posts older than 30 days (up to 3.8 years). Only posts under 30 days, or a genuine second wave, can alert now. Test added.
- Fix: while the AI credit is empty the app retried every skipped comment each 30 min and filled the activity log with failures. It now waits an hour after a "credit balance" failure. Test added.
- Fix: Audience > "Posts that tag you" showed "No posts tag you yet" while loading, and called Instagram on every open (20+ s). Now shows Loading, and the list is cached for 10 minutes.
- Fix: Trial marks can be undone (API: is_trial null). Test added.
- Fix: /api/system uptime could be negative.
- Analytics: metrics Instagram only gives as a period total (views, engaged, interactions...) show that total instead of an empty "N/A" chart tile.
- Studio: a published item no longer keeps the error of an earlier failed attempt.
- Developer page is in the main System menu, and has "Approve all & restart once": one press approves every waiting proposal.
- Found, not changed: a one-off "database is locked" error in the server log from 17 Dec (device last_seen update).

## 2.0.40
- New: Developer page (left menu, System). Claude proposes a backend (Python) change, you read the diff and press Approve; the service restarts itself and the version becomes e.g. 2.0.40.1. No new installer for backend fixes. Revert per file or all. Off by default, this computer only, protected files (policy, security, sign-in, config, the dev routes) and anything touching the messaging API are refused; compile check before activation; safe mode quarantines patches if the app does not stay up. A new installed version retires old patches. UI (React) changes still need a new build.

## 2.0.39
- Fix: with the AI unavailable the no-AI fallback reused an old thread reply ("why your account is private but your profile picture is there?...") under an unrelated compliment and posted it. Now, with no AI, the app never writes words in public: only a mirrored emoji, otherwise a like, and the AI answers when it is back. Test added.

## 2.0.38 - Trial Reel safety
- Live finding: a Reel sent as Trial through the resumable upload was published as a normal public Reel. The app now refuses Trial Reels before sending anything and says to post them from the Instagram app. The Studio shows a warning when Trial is ticked.
- Includes 2.0.37: long upload wait, no blind re-upload.

## 2.0.37 - Long uploads no longer restart
- Instagram upload waits up to 15 min for its reply (was 30 s) and is not re-sent blindly; if Instagram already holds the file the publish carries on.

## 2.0.36 - Upload fixes for format
- Instagram-ready copy is now a clean MP4 (brand mp42, no QuickTime metadata). A file that already fits but sits in a QuickTime container is re-wrapped as MP4 without re-encoding.
- When Instagram rejects an upload, the app now asks Instagram for the container status and shows it in the error.

## 2.0.35
- Uploads: Instagram's API accepts Reels up to 300 MB, 1920 px wide, 25 Mbps. A file over those limits now gets a separate Instagram-ready copy (1080x1920 H.264, under 300 MB) made just before upload, with progress shown; a file that already fits is still uploaded byte for byte. Originals and cuts are never changed. Owner approved the quality trade-off on 2026-12-17.

## 2.0.34
- A Studio approval blocked by an owner switch (for example Trial Reels off) no longer sits on "uploading now" forever: it returns to "Needs your OK" with the reason.

## 2.0.33
- Studio board syncs upload results when it loads: a failed upload returns the video to "Needs your OK" with the reason, instead of staying on "Approved".

## 2.0.32
- Studio shows a live upload progress bar with a percentage (upload, Instagram processing, publishing). The video is streamed in chunks instead of loaded whole into memory.

## 2.0.31
- Studio approval card: the form no longer resets itself on the page's auto-refresh, so the time, "Now", caption and cut you choose stay put (it used to snap back to the suggested Saturday slot).
- Publishing errors now show Instagram's real reason (upload-host errors included) instead of a bare "HTTP 400".

## 2.0.30 — 2026-12-17
- **Fix: "AI call failed (image_analysis)" (HTTP 400).** The post-brief schema (video frames + comments) had no `additionalProperties: false`, and Anthropic's structured output rejects that. Fixed in `comments/postbrief.py`, and the Anthropic provider now adds it to every object schema automatically, so a future schema cannot cause the same error.
- **Stricter reply rules** (owner's Brand Voice rules, edited in the app, not in code): never claim actions or states for the owner, never mention the mic, never confirm unknown facts, like-only for criticism and anything unclear.
- Studio caption ending reset to the agreed block (a per-video line had leaked into the setting).

## 2.0.29 — 2026-12-16
- **Fix: opening a ready video in Studio crashed with "Invalid Date".** The suggested posting time already carried a "Z", and the card added another one. Timestamps are now parsed safely, and a bad one is ignored instead of breaking the page.

## 2.0.28 — 2026-12-16
Owner: "Work on the M1 Mac build. Make sure the video before and after the edit is 100% as clear as the original, never changed. Captions end with 'Camera: @insta360 #insta360x6 / Mount: @theghostmount / #risingtalents #Bahrain' plus extra hashtags for the video. Add any other features I can use."
- **Lossless cuts.** Studio cuts are now mathematically lossless: x264 `-qp 0`, or x265 `lossless=1` for 10-bit. Every frame keeps exactly the source pixels (test: PSNR = inf), at the same resolution, frame rate and colour. Only when a lossless file would be over Instagram's 1 GB limit does it fall back to CRF 10, and the card says so. The untouched original is still uploaded byte for byte.
- **Caption ending** (`company.caption_footer`, editable on the Studio page). Every studio caption ends with the owner's exact block, and the AI's own credit lines are removed so the block appears once. Then come up to `company.extra_hashtags` (default 4) hashtags that fit the video, with no duplicates.
- **Cover frame.** The card suggests the strongest moment as the Reel cover, recalculated inside the chosen cut, and the owner can change the second. It is sent as `thumb_offset`. Migration `b3d4f5a6c728`.
- **Live progress (%).** Owner: "Why doesn't it show what % of the video it has finished and how much is left?" Media Library cards show the analysis step and % (reading, quality check, frames, covers, car recognition). Studio cards show the whole job's % (analysis 0-45, lossless cuts 45-80 with "version 2 of 4", then writing, collabs, timing, ready 100). Both refresh every 5 s.
- **Captions come from the video itself.** Owner: "Why is the caption dumb? We said read the video, analyse it, understand it, and write the caption from what's in it, not something it makes up." Captions now wait for the analysis. The AI first looks at up to 6 frames (strongest moments plus moments spread through the video), along with the recognised car and the hook analysis, and writes `what_is_in_the_video`. Every caption line must be about that. With no AI or no frame consent, a video gets no filler captions; the studio card says what to turn on. The generic "sponsored" style was removed.
- **ffmpeg/ffprobe now ship inside the app.** The Mac app logged "No such file or directory: 'ffprobe'" for every video, so nothing was analysed. That is why the captions were blind and there was no preview. The release now bundles static ffmpeg and ffprobe for each platform (npm `@ffmpeg-installer` / `@ffprobe-installer`, ad-hoc signed on macOS) into the sidecar. `media.probe` finds them there, then on PATH, then in Homebrew.
- **Server log fix.** The phone pairing QR and the Network page crashed in the packaged app with `ModuleNotFoundError` on `qrcode.image.svg`, because PyInstaller did not collect it. All `qrcode` submodules are now bundled.
- **Release.** The Apple Silicon DMG moved to the `macos-26` runner. `macos-15` arm jobs sat unassigned and were cancelled on 15 Dec.

## 2.0.27 — 2026-12-15
Owner: "Make it a company that runs my Instagram. I just give it the videos. It analyses and understands them, finds the strongest clip and the best caption, the tags and the collaborators, and uploads the video with my approval of course. Most important: the video keeps 100% of the original quality."
- **Studio ("company").** A new page with an AI team: Producer, Video Director, Editor, Caption Writer, Partnerships and Publishing Strategist. Each video becomes a `Production` that moves through analysis, cut, caption, collabs, timing and then one approval card. Every step is logged with who did it and why.
- **Inbox folder.** One button creates `Movies/AK Studio` (on Windows, `Videos/AK Studio`) and watches it. Every new video dropped there goes through the studio by itself. Media Library also gets a "Send to studio" button.
- **Quality.** The untouched original is always an option and wins when the opening is already strong; it is uploaded byte for byte. Cuts keep the source resolution (no more downscaling), frame rate (passthrough), bit depth and colour. 8-bit sources use H.264 at CRF 14, and 10-bit/HDR sources use HEVC Main10. A bit-rate floor is set at 80% of the source, and audio is AAC 320k. The test cut measured SSIM 0.9993 against the source. There is a fallback for the ffmpeg 4.x bundled on Windows.
- **Collabs and people tags.** Uploads now send `collaborators` (up to 3; each person accepts the invite) and `user_tags`. Suggestions come only from verified facts (car owner, driver), the owner's own past "Owner: @x" credits for the same car, and his gear handles. Nothing is guessed.
- **Approval.** Nothing uploads until the owner approves the card. In "prepare only" mode the card asks once to allow uploads with approval.
- Migration `a1c2e3f4b527` adds the `productions` table and `publish_queue.preview_id/collaborators/user_tags`.
- Tests: `tests/test_studio.py` covers a raw video reaching a ready card, cuts keeping source resolution and fps, nothing queued before approval, and the approved cut and collaborators being sent to Instagram.

## 2.0.26 — 2026-12-05
Owner: "Reply to the earlier ones that never got a reply."
- **Catch-up now covers replies that were meant to go out but never did.** That means comments decided as like + reply whose reply was blocked by QC, cleared in a backlog clean-up, or failed. 967 were found on his app. Each gets a fresh draft with today's knowledge base, and only once (`catchup_at` marker). A comment is skipped if the owner already replied in the thread, or if it is spam, unsafe, hostile, an accusation or legal. Replies the owner cancelled himself stay cancelled unless `redo_cancelled` is sent.

## 2.0.25 — 2026-12-05
Owner: "Why does it still say 'waiting to send: 13 · updating now…'? Why does catch-up on old comments still offer 3000, didn't we finish them? Even the last 2 days gives a few, finishes them, and they come back. What's finished must stay finished, and if there's a problem, show what it is."
- **Waiting reasons.** The refresh panel says why queued likes and replies are waiting: daily limit reached (with the numbers and what to change), hourly limit, paused after failures, or a short wait before a reply goes out. Live cause on 05 Dec: after the night catch-up, 3,462 replies were sent in 24 h, so going back to the 2,000/day cap blocked every new reply. Fixed on his app by setting 6,000/day.
- **"Updating now…" no longer sticks.** A scheduled job waiting for its time no longer counts as busy. Before, the panel said "updating now" all the time.
- **Catch-up never repeats finished work.** A comment is re-checked by catch-up at most once (`catchup_at` marker, which survives processing). Spam, unsafe, hostile, accusation and self-sufficient decisions are never re-queued. The preview explains its numbers: old comments never checked (with the real total, not the 3,000-per-run cap) versus newer comments with no reply. When nothing is left it says so and shows no Start button.
- Tests: a second catch-up queues 0, and the waiting reason names the daily limit.

## 2.0.24 — 2026-12-05
Owner: "Can't you make the comments go faster? Do it and raise it. My account is verified and views are high."
- **Higher owner limits.** The owner can now set up to 600 replies/hour, 10,000 replies/day and 1,500 likes/hour. Before this the limits were 200, 2,000 and 600. The owner accepts the Instagram action-block risk for his verified account. The circuit breaker still pauses replies or likes for an hour after 5 failures in a row.
- **`comments.old_share`** (Automation page) replaces the fixed 30% of each hour kept free for new comments. 1.0 puts full speed on the old backlog. New comments still go first in every run.
- Test: an old-share of 1 gives the old backlog the whole hour, and the new limits are accepted.

## 2.0.23 — 2026-12-04
Owner: "Don't leave anything that needs me, finish them all."
- **Self-sufficient comments (`comments.self_sufficient`, on by default).** A comment whose correct answer needs a fact the app doesn't have (car model, hp, exhaust, speed) no longer waits for the owner. It gets a like and no invented answer. Sensitive or hostile comments get no action. Business leads still appear on the Leads page by their intent. Existing "needs you" items are cleared once at start-up.
- Owner's gear answers were added to the knowledge base: Insta360 X6, Ghost Mount with a telescopic pole, normal settings, editing in the Insta360 app, audio method kept secret.
- Done on the owner's app: the 276 "needs you" comments were finished by hand. 172 were answered in his voice from his knowledge base, and the rest got a like or were dismissed (unverifiable car facts, side arguments, accusations).
- Test: an unverifiable question in self-sufficient mode is not left for the owner and still gets no invented reply.

## 2.0.22 — 2026-12-04
Owner: "1,133 comments need me - why doesn't the AI read and answer them?" Live:
- 874 of the 1,133 were not for the owner at all. The comment agent had reached its daily AI budget ($1.20 of $2), and every comment after that was marked "AI unavailable or over budget - needs your reply".
- 1,099 of the 1,133 were more than 30 days old (a catch-up over old posts).

Changes:
- **Comments waiting for AI budget are no longer "needs you".** They are retried by themselves (any age, 120 per half hour) once budget is available, and the existing ones were taken off the owner's list at start-up.
- **Old comments (3+ days) are answered by Haiku.** A catch-up over thousands of old comments on Sonnet would cost more than the owner's whole credit (4,196 queued ≈ $12.6). New comments keep Sonnet for questions and jokes.
- Done on the owner's app (with his request to finish them all): daily AI budget raised to $5 (monthly limit stays $30); catch-up over all old posts queued (4,196); Sonnet paused for replies during the catch-up (`comments.smart_reply_model` = "", to be set back after this update).
- Tests: old comments use the cheap model, and budget waits leave the owner's list.

## 2.0.21 — 2026-12-04
Live check after installing 2.0.20:
- **Metrics now update (post "🔥🔥": 122K → 132K views at 80 h), but the newest Reels were still waiting.** The start-up "measure everything again" set the timer to "now", and the comment sweep then filled it in with the next checkpoint for busy posts. The comment sweep now never touches the metrics timer, and the start-up re-measure runs once more.
- **Trends "probe: Missing required parameter ig_user_id".** The Instagram Audio API search did not send the account id. It does now.
- Test: a post waiting to be measured stays due after a comment check.

## 2.0.20 — 2026-12-04
- **Second edition: "Growth Studio 2".** The same app as a fully separate copy for another Instagram account. Both can be installed and run side by side.
  - Its own app identity (`com.akgrowth.studio2`) and its own data folder (`AKGrowthStudio2`), so it has its own database, keychain entry, knowledge base and settings.
  - Its own default port (8780), autostart entry and firewall rule.
  - Uninstalling it stops only its own service.
  - Built with `release.yml` → edition = second. Its files are named `Growth-Studio-2-…`.
- **Nothing tied to @akhuzai.** The sidebar shows the connected account and the app name, and Setup speaks of "the Instagram account".
- `/api/ping` and `/api/auth/state` report the app name and edition. The desktop shell accepts only its own edition's service on its port.
- Uninstalling the main app no longer stops a second copy's service (it stops only the service in its own install folder).

## 2.0.19 — 2026-12-04
Live check while reviewing the owner's latest videos: **every metrics sweep measured 0 posts.** The comment sweep (every minute for new posts) re-set each post's *metrics* timer to "now + 5 min" or "now + 6 h" on every pass, so it never came due. The Reels posted on 3 Dec still showed their 7-hour numbers a day later.
- **Fix.** The comment sweep moves only the comment timer. Metrics are measured newest post first, 30 per sweep. At start-up every post (except parked deleted ones) is queued once to be measured again.
- **Video Doctor reviews Trial Reels too.** The owner posts most Reels as trials. Trials are compared with trials and regular Reels with regular Reels, and each card shows a "Trial Reel" badge and the post's age.
- **Recent posts get a verdict.** Posts older than 3 days with no equal-age numbers compare their views so far with the owner's settled (30-day-old) posts. The card says so.
- Test: the comment sweep leaves the metrics timer alone, and the metrics sweep measures the post.

## 2.0.18 — 2026-12-04
Owner: "the comments are in one world and the AI replies in another - make it understand the video, read the comments, then reply". Reviewed 45 live replies. Most fit, but the failures had one cause: the model saw only a 2-word caption.
- "Holy abs" under a near-miss (ABS brakes) got "Haha 😂🔥".
- "Is this sped up?" got "Depends on the shot bro".
- Compliments about the camera or edit ("Camera got wider with every upshift", "البورش… وحش برو ماكس") were left for the owner as "unverified facts".
- Replies copied "@someone" from the owner's thread replies ("@mr.diversvalley As always 💪🏻").

Changes:
- **Video brief per post (new `comments/postbrief.py`).** One AI look at the cover frame (plus 3 video frames when ffmpeg is installed), the caption, the owner's own replies on that post and what commenters keep saying. It records what happens, which cars (only when clear), the setting, notable moments, camera/edit, and the running jokes and slang. It is built once per post and refreshed after 40 new comments. Frames are sent only when "Allow sending video frames to cloud AI" is on; otherwise the brief is text-only.
- **Every reply prompt now has the video brief and the 12 latest other comments on the post** (both as untrusted context). The model is told to answer in the world of the video and to explain slang from it.
- **Compliments are not questions.** "No reply / needs owner" is now only for real questions about a price, booking, date or a fact it doesn't have. If the model still holds back on a comment that isn't a question, it is asked once more to reply to what was said.
- **No reply starts with an @mention.** The handle is removed from the examples and from replies. In a thread the executor itself addresses the commenter.
- Tests: mention stripping, the compliment redraft with the brief and other comments in the prompt, and the brief built once and reused.

## 2.0.17 — 2026-12-03
- **Account Analytics: yesterday and 90 days now have totals.** "yesterday" is Instagram's own total for the Bahrain day. Instagram answers at most 30 days per request, so for 90 days the counts (views, interactions, link taps, follows) are the sum of three exact 30-day totals from Instagram. Reach and accounts engaged count unique people, and adding windows would count the same person twice, so they stay N/A for 90 days. The note says why and shows the 30-day value instead. "All data" and custom ranges say which windows have totals.
- Test: yesterday = one day's total, 90 d = 3 × 30 d for views, and reach at 90 d is never added up.

## 2.0.16 — 2026-12-03
Live (built-in browser, 06:35 Bahrain): 759 actions waiting. In 24 h, 334 comments came in, 678 likes were sent and exactly **200 replies**: the daily reply cap. The account gets more comments than the cap allowed, so the queue grew every day. On top of that, every executor run took the 25 oldest replies first and could only defer them, so new comments and likes waited behind the backlog.
- **New comments first.** Comments younger than 6 h are handled before old ones, newest first, replies and likes alike. The old backlog uses only what is left of the hourly limit, and 30% of every hour stays free for comments still to come. A run picks only as many actions as the limits allow, so deferred replies no longer block likes.
- **Caps match the account.** Replies went from 30/h to 40/h and from 200/day to 600/day. Stored values still at the old defaults are raised; a value the owner set himself is kept.
- **Comments page shows the queue.** New vs old waiting replies and likes, the time to clear the old ones, and the limits.
- **"Cancel old replies · ألغِ القديم".** Two presses cancel the waiting replies to comments older than 24 h, so the app works only on new ones. Likes stay, and Catch up can queue them again later.
- Tests: new before old with likes not starved, cancel-old with the new/old summary, and the cap migration.

## 2.0.15 — 2026-12-03
The owner picked ideas 1, 3, 4 and 5 (no phone alerts) and asked for more without asking.
- **Posts that tag you · البوستات اللي تاقّتك (Audience page).** Public posts by other accounts that tag @akhuzai, from the official `/tags` edge (Facebook Login), with likes, comments and a link. Read-only: the app never likes or comments on other people's posts.
- **Best time by kind of video (Video Doctor).** For each car category with at least 6 measured posts, the two best 3-hour blocks (Bahrain time) relative to the owner's usual views, with n.
- **Part 1 vs Part 2 (Video Doctor).** Captions that say part 2 / pt 2 / الجزء الثاني are grouped, so the owner sees whether the follow-up did better or worse.
- **Recurring questions → video ideas** already exists as Audience Requests (3+ different commenters → an idea).
- Extra:
  - the Daily Command Center shows this week's strongest and weakest Reel with the reason and the next step;
  - the doctor adds what the app's own video analysis saw: "N s long" when people left early, and "little motion in the first 3 s" when they skipped.
- Tests: part detection.

## 2.0.14 — 2026-12-03
- **Video Doctor · دكتور الفيديو (new page, Overview).** For every Reel: the verdict (🔥 winner / below usual / normal / too early) and why, from its real funnel numbers against the owner's own other Reels:
  - skipped in the first 3 s (weak opening);
  - average watch time (too long or slow);
  - shares and saves per 1k views (how far it spreads);
  - comments and follows per view.
  
  Each reason shows its number next to the usual one, then concrete next steps:
  - weak Reels: recut the opening and test it as a Trial Reel, shorten or loop it, or give people a reason to send it;
  - winners: a part 2 within 2–3 days, a Story with a poll, reuse the opening.
  
  "Explain with AI" gives a short Bahraini-Arabic explanation from the same numbers. It runs on request only, because it uses AI credit.
- **The app acts by itself every 2 hours.** A fresh winner (under 4 days old) gets a "Part 2" idea in Ideas and a notification while it is still moving. A fresh weak Reel gets a notification with its main reason. Posting, recutting and reposting stay with the owner (publishing mode).
- Not possible through official APIs, so not built:
  - liking a Story or another person's post;
  - seeing who shared or reposted a video (Instagram gives only the count);
  - story mentions, which Instagram delivers only through Direct Messages, which this app never uses.
- Test: the doctor flags a weak and a winning Reel from mocked real-shape snapshots and does not duplicate the idea.

## 2.0.13 — 2026-12-02
- **Windows: the app opened MediaVault under the AK Growth Studio name.** Both apps use port 8765 by default. The desktop shell took any open port as "our service is already running" and showed whatever answered there. The shell now asks `/api/ping` and accepts the answer only when it says "AK Growth Studio". If another program holds the port, AK Growth Studio moves to the first free port from 8766 to 8799, saves it in its own `config.json`, and starts there. MediaVault is not touched.
- **Account Health problem list.** Problems from before the current version started (already fixed by the update) are hidden and counted, with a button to show them. When nothing new happened it says "No problems since this version started ✓".
- Live check (built-in browser, 2.0.12 running since 12:41 UTC): no failed job. The only new entry is the one-time start-up repair that switched Reels views/reach back on. Viral Radar now lists 191 posts. The comment-count probe works: one sweep saw 2 changed posts and found 1 new comment. Views of "possible trial" reels stay N/A, because Instagram returns no insights for them.

## 2.0.12 — 2026-12-02
Checked live in the built-in browser: no job failed in 36 h, the queue is empty, comments are checked every minute, and replies are posted in the commenter's language (Spanish, Portuguese and Arabic seen).
- **Reels views were N/A everywhere, and Viral Radar and Content DNA stayed empty.** Before 2.0.9, probing the metrics of the deleted post marked every metric "unsupported" for all Reels, so views and reach were never asked again. Core metrics (views, reach, likes, comments, shares, saved, interactions) are now never remembered as unsupported. A failing probe on a deleted post marks only that post. At start-up the wrong list is cleaned and all posts are measured again.
- **Refresh button.** It now spins at once, says "قاعد يحدّث", waits until Instagram has been checked, then reloads every open page and says "✓ تم التحديث" (or shows the error). The backend pulls the waiting scheduled run forward instead of queuing a duplicate.
- **Sidebar.** Pages that need extra setup or are rarely used (Publish Next, Editor, DNA, Calendar, Trends, Competitors, Experiments, Planner, Sponsors, Reports, Agents, Security, Backup, Network) moved under a collapsible "More tools · أدوات ثانية".
- **Cut AI answers.** A comment classification cut mid-JSON ("Unterminated string") gets a second call with more room, and the classifier limit went from 500 to 900 tokens. Both calls are counted in costs.
- **Unrepliable threads.** When Instagram says "This API call does not support the requested response format" on a thread reply, the reply is cancelled quietly. There is no "needs you" alert, because the owner cannot fix it.
- **New comments are noticed in about a minute on every post.** Measured live: once a comment was seen, the like came within 1 min and the reply about 2 min later. The slow part was *seeing* it. Older posts were checked only every 15–60 min, and new replies inside threads ("@akhuzai 🔥🔥") were found 3–5.5 h late. Each minute's check now asks Instagram for the comment count of the latest 100 posts in one call (300 posts every 10 min). A post whose count went up is read right away, and deeper, so a reply in an old thread is found.
- **Replies no longer stop mid-day.** The comment agent had a fixed $0.50/day AI limit, and Sonnet replies (~$0.016 each) hit it, leaving comments with only a like ("AI unavailable or over budget"). It may now use 60% of the owner's daily budget (an owner override still wins). Near that limit it switches to Haiku so every comment still gets a reply. Comments skipped for the budget get their reply automatically within 30 min once AI is available again.
- The wait for a manual owner reply before an auto-reply went from 90 s to 30 s.
- Tests: metrics repair, retry of a cut answer, refresh pulling the scheduled run forward, a thread reply on an old post found in the next minute, the budget scaling with the owner's budget, and the automatic retry of budget skips.

## 2.0.11 — 2026-11-30
Live log on the owner's Mac (2.0.10) showed three red items:
- **Replying to a reply in a thread failed with "(#100) Field is only available for top-level comments".** Instagram threads are one level deep, so the reply now goes into the parent thread and starts with "@username", the way the Instagram app does it. The owner-already-replied check also looks in the parent thread, counting only owner replies addressed to that person.
- **comment_sync/comment_reconcile failed with "UNIQUE constraint failed: comments.ig_comment_id".** Two jobs saw the same new comment at the same moment. The insert is now race-safe: if the other job saved it first, that row is used and the sync carries on.
- **"analyze_published_media paused - waiting for idle hours" flooded the problems list (one line per post).** It is a planned pause, so it is now noted once per 6 hours as info, not as a problem.
- Tests: nested-thread reply (the mock now rejects /replies on a reply, like the real API) and the insert race.

## 2.0.10 — 2026-11-30
- **Replies read the comment before answering** (owner: "the replies are dumb, why doesn't it read and understand first"). The AI now has to write what the comment means (`understood_as`) and what a good reply must address (`what_they_want`) before it writes the reply. The prompt tells it to read the caption and the thread first, read Gulf slang, sarcasm and jokes, and answer that point: an answer for a question, a joke for a joke. A generic "thanks" that could go under any comment counts as a bad reply. The Comments page "why" shows how the comment was understood.
- **A stronger model for comments that need thinking.** Questions, jokes, requests and criticism use Claude Sonnet (setting `comments.smart_reply_model`; empty = off). Plain praise and emojis stay on the cheap Haiku. The reasoning effort for replies goes from low to medium.
- **The knowledge base is cached.** The owner's knowledge base (about 7,000 characters) has moved into the system prompt, which is cached between comments. Later replies read it at about 10% of the price. The cost page counts cache writes and cache reads at their real price.
- **The prompt includes the owner's own past replies to the same person**, so a regular gets an answer that fits how the owner talks to him.
- **Comments that tag friends are liked.** Tagging 4 or more friends counted as "mass mention spam", and the AI sometimes called a tag "spam". Now only many tags plus a pitch or a link count as spam.
- **Catch-up covers every old post.** In Comments you can pick 48 h, 7 days, 30 days or all old posts, see first how many comments have no like/reply and the estimated AI cost, then start. Comments the owner already answered are skipped, and the hourly and daily limits still apply.
- **The reply language matches the comment.** An English comment that got an Arabic reply is now blocked and redrafted in the comment's language. Other languages (Hindi, Urdu, French…) get a reply in that language. The prompt says the knowledge base's Arabic examples show tone, not language.
- **Fewer comments left for the owner.** The AI is told to reply by itself and to ask the owner only when a wrong answer would mislead (a price, a date, a missing fact).
- **Every button says what happened.** Pressing Refresh / Run now / Check now shows "✓ Done · تم" or the error, instead of nothing.
- Tests: two v2.0.8/2.0.9 tests that were wrong are fixed (the deleted-post test did not make the posts due).
- Tests: `test_v2010.py` (smart model only where needed, understanding comes before the reply, cache plus cost), and the knowledge-base prompt test is updated.

## 2.0.9 — 2026-11-30
- **"comment_sync will retry / failed permanently" every minute** (owner screenshots). One post had been deleted or archived on Instagram ("Object with ID … does not exist"). That made the whole comment check fail, so no comments were read, liked or replied to until the app was reinstalled. Such a post is now marked `deleted_on_instagram` and skipped by comment and metrics checks, and every other post goes on normally. If the post reappears in the media list, it is checked again. Test: `test_a_deleted_post_does_not_break_comment_checks`.
- Setup is in the sidebar (System > Setup).

## 2.0.8 — 2026-11-28
- **No likes or replies for up to 20 minutes after each update or restart.** The like/reply executor job of the previous process stayed "running" until its 20-minute lease ran out, and the schedule's duplicate check blocked any new executor run meanwhile. At start-up, every "running" job now belongs to the dead process and is queued again at once. Test: `test_jobs_of_the_previous_process_are_requeued_at_start`.
- **Fewer comments left for the owner.** Of the 119 in "Needs you", 11 were AI replies rejected as repeated, 5 were emoji replies rejected for having 3 emojis, and 48 were left while the daily AI budget was used up. A rejected draft (repeated phrase, too many emojis, wrong language) now gets one more draft with the reason. Emoji-only replies may use 3 emojis. Catch-up also retries comments that were left only because of the budget, a fixable rejection, or an unclear meaning. Test: `test_a_repeated_reply_gets_one_more_draft`.
- **Replies are sent before likes** when both are due. After a catch-up, about 500 queued likes were holding replies back.
- Live check on 2.0.7: the API answers in under 30 ms, there were no database-lock errors after start-up, and liking is authorized and working. The stuck executor job above was found and recovered (it ran at 13:39 UTC and sent 25 actions).

## 2.0.7 — 2026-11-28 (found on the live account right after installing 2.0.6)
- **Likes stopped for everything after one failure.** A like on a comment that had been deleted on Instagram ("comment object could not be loaded") marked "Like public comments" as unavailable, so every later like was skipped. A deleted comment now only cancels that one action, and only a real permission error changes the capability. At start-up, a capability switched off this way is switched back on. Test: `test_a_deleted_comment_does_not_switch_liking_off`.
- **The API still hung under load** ("database is locked", the app slow to open) while the 314 caught-up comments were being processed. Comment processing held the write lock during its AI calls (seconds each, 2–3 at a time). It now commits before each AI call. A signed-in device's "last seen" is written every 10 minutes instead of every minute.
- **Possible duplicate reply.** The comment sync could see our own new reply before the executor saved it, and record it as the owner's own words. The executor's save then failed (UNIQUE constraint), and its retry could post the reply again. Now the existing record is corrected to "AI" and the wrongly learned example is disabled. An action is committed as soon as Instagram accepts it.
- **Catch-up also covers new comments** handled before "reply to every comment" existed that got no reply. A cancelled or failed like/reply can be queued again; an action that is queued or done can never be queued twice. Test: `test_catch_up_also_covers_new_comments_left_without_a_reply`.
- The reply prompt says the owner's current switches (reply to emoji/GIF/spam, reply-to-all) win over the knowledge base where they differ.
- Live state after installing 2.0.6:
  - the setting -8 was repaired to 2;
  - the knowledge file was imported (200 examples, 8 banned phrases, 6,676 characters of rules);
  - the Anthropic test calls were OK (Haiku for comments, Sonnet for chat), and the chat answered in Arabic from real records;
  - catch-up queued 314 comments from the last 48 hours.

## 2.0.6 — 2026-11-28 (owner feedback: stuck on loading, replies, AI, knowledge base, security)
- **App stuck on "loading" / jobs failing with "database is locked"** (seen in the live activity log). Long jobs held the SQLite write lock while hashing files, downloading videos, running FFmpeg or calling Instagram: local file analysis (2,340 files), published-media analysis, the comment sweep, the metrics sweep and the account snapshot. Every other job and the API then waited 30 s and failed. These jobs now commit before slow work and after each post or action.
- **Desktop shell:** if the service process exits by itself, it is restarted (at most 5 times in 10 minutes). A watchdog checks `/api/ping` every 15 s and restarts a service that has not answered for about 2 minutes, after a 5-minute start-up allowance. The splash waits up to 10 minutes.
- **Logs:** the packaged service writes `logs/server.log` (rotated at 5 MB) including C-level crash traces (faulthandler), and failed jobs are logged with their traceback. Account Health shows recent problems and the log, with tokens, keys and passwords masked (`GET /api/system/logs`).
- **Reply to every comment** (owner request; `comments.reply_mode="all"`, the new default). Every safe comment is liked, including ones that get a reply. Every comment gets a short reply in the owner's voice, except:
  - spam (scams are never answered);
  - hostile comments (a calm reply, no like);
  - comments with no text, and friend tags (like only);
  - legal, accusation and sensitive comments, and questions about automation (these go to the owner).

  Emoji-only comments get a matching emoji reply when `comments.reply_to_emoji` is on. Spam gets a reply only when `comments.reply_to_spam` is on (default off, as the owner's knowledge-base file says). When no AI reply is possible, the comment is marked for the owner instead of being left silently. Failed likes and replies raise a notification. Likes skipped while liking was paused are queued again. Business leads get a reply and are flagged.
- **Owner knowledge base** (Brand Voice > Knowledge base). Upload a TXT/Markdown or JSON file:
  - personality and rules become `voice.persona` and are sent with every AI reply;
  - each `comment → reply` line becomes an example (reply, like-only, only-if-verified `[condition]`, or instruction);
  - a forbidden-phrases section adds banned phrases.

  Uploading again replaces the previous knowledge base. The owner's own Instagram replies and corrections are still learned and count more. The owner's file parsed into 200 examples: 138 replies, 9 like-only, 2 no-reply, 16 only-if-verified, 35 instructions, plus 8 banned phrases and 6,676 characters of rules. The AI prompt also gets the replies already used on the post, so it does not repeat them.
- **AI chat commands.** Short instructions are applied at once: "وقف الردود", "شغل اللايكات", "رد على كومنتات أمس", "pause autopilot", "stop AI". Questions are never treated as commands. Actions the AI suggests appear as buttons the owner must press (`POST /api/chat/action`, a fixed list). When the AI fails, the chat shows the real reason instead of "connect an AI provider".
- **AI budget 0 now means AI off** (it meant "no limit"). Removed an unverified Anthropic beta parameter.
- **Settings validation:** the live install had `comments.max_replies_per_thread=-8`, which silently blocked replies in threads. Number settings now have ranges.
- **Security:**
  - password sign-in locks for 15 minutes after 20 wrong passwords in 15 minutes from any address, with a notification;
  - every new device that signs in (password or QR) raises a notification;
  - the data folder is private to the user (0700);
  - log output masks secrets.

## 2.0.5 — 2026-11-28 (second check on the live account)
- **Posting times, Content DNA, conversion, ideas and the publish-next estimate were all empty** ("insufficient data"). They compared posts only at equal age (72h/48h/24h), and an imported history never has those snapshots. When fewer posts have equal-age values, they now compare **lifetime views of posts that were at least 30 days old when measured** (`perf.comparable`). The two bases are never mixed, and every result says which one it used. Test: `test_imported_history_is_analysed_from_30_day_old_posts`.
- **Reels that look like trials stay out of baselines:** reels not shared to the profile feed are left out of averages until the owner marks them as regular. On @akhuzai these reels had 62–1,573 likes; the regular reels had 19K–118K. Test: `test_reels_not_in_the_profile_feed_stay_out_of_baselines`.
- **Older posts kept their import-day like and comment counts.** The new `ig_media_refresh` job re-reads all posts once a day, a few pages per run (about 8 API calls for 200 posts). Test: `test_daily_media_refresh_updates_old_posts_counts`.
- **The newest days showed as 0** (follower_count and reach for the day Meta had not counted yet). Days that ended less than 48 hours ago with a 0 are left out of charts and sums, with a note. The 24-hour total is marked "still counting". Test: `test_newest_uncounted_days_are_not_shown_as_zero`.
- **Follows + unfollows** showed N/A for 30 days. With `breakdown=follow_type`, Meta can send only the parts, so the total is now their sum and the parts are shown.
- **Catch up on earlier comments** (owner request): `POST /api/comments/catch-up {hours}` (at most 72) and a button on Comments. Comments from that window that were stored as history (written before Instagram was connected) go through normal processing, so they get liked and, where appropriate, replied to. Policy, safety screen, QC, hourly and daily limits, thread and loop guards, and the check that the owner has not already replied all still apply. Older history stays learning-only. Test: `test_owner_catch_up_likes_and_replies_to_recent_history`.
- **Comments checked every minute** (owner request): `comment_sync` now runs every 60 s (an install still on the old 2-minute default is updated once at start), and posts under 48 hours old are re-read every minute. Test: `test_comment_checks_run_every_minute`.
- Live check after installing 2.0.4: all 48 read endpoints the UI uses returned 200 in under 3 s. 30-day account views are 5,204,986 (Instagram's own total). Comments stored for recent posts match Instagram's counts (for example 26/26, 152/150, 240/239). Older posts are still being scanned.

## 2.0.4 — 2026-11-28 (numbers checked against the live @akhuzai account)
- **Account totals were wrong** (owner: "Account views 1.6M is not right"). Without `since`/`until`, Meta returns a short default window, not the selected range. The account snapshot now asks Instagram for its own totals for exact windows (24 hours, 7, 14 and 30 days; stored as `period="range_<N>d"`) and a 30-day daily series. Analytics shows Instagram's total for the matching button, and N/A where Instagram has no total (yesterday, 90 days, custom). Unique metrics (reach, accounts engaged) are never summed across days. Old 2-day rows are deleted. Test: `test_account_totals_use_exact_windows_not_metas_two_day_default`.
- **Metric labels corrected from Meta's docs:** `follower_count` counts accounts that followed you each day (not net); `profile_links_taps` counts contact-button taps (not link-in-bio clicks); follows/unfollows shows Instagram's `follow_type` split. Notes say Meta can fill the latest day up to 48 hours late.
- **"Views at equal age" used younger snapshots:** a 33-hour-old reel's views were shown as its 48-hour value. A lone snapshot now counts only within 10% of the checkpoint age, and checkpoint labels use the same 10%. Test: `test_views_at_equal_age_never_uses_a_younger_snapshot`.
- **Units:** watch time is shown in seconds or hours (Instagram sends milliseconds), and skip rate as a percent. Test: `test_media_metrics_carry_units_for_display`.
- **Comments:** on the first scan of an imported post, every comment was treated as history, including comments written after Instagram was connected, so they were never liked or replied to. Now only comments written before connecting are history. History comments get a local rule-based label (language, sentiment, intent; `classifier="heuristic"`, no AI call), so Audience no longer shows "unknown" for all of them. The Comments "All" tab includes history with an "old · learning only" tag and shows the comment's own time. Tests: `test_comments_written_after_connecting_are_live_on_the_first_scan`, `test_history_without_labels_is_labelled_locally`.
- **Comment likes and replies checked against Meta's reference:** like is `POST /<IG_USER_ID>/likes?comment_id=`, unlike is `DELETE` on the same path, and reply is `POST /<COMMENT_ID>/replies?message=`. The code already matched. Meta locks the account for one hour after more than 50 like requests in 5 seconds; the executor sends at most 25 actions per run.
- **Trial Reels vs regular posts:** Meta's API has no field that says whether a reel is a trial (`trial_params` exists only when publishing). A reel now counts as a Trial Reel when this app published it as one or when the owner marks it. Reels that Instagram reports as not shared to the profile feed (`is_shared_to_feed=false`) are listed as "Possible Trial Reels" for the owner to confirm. Reels has a Trial Reels tab, badges, and "This is a Trial Reel" / "Regular reel" buttons. Confirmed trials are left out of baselines and recommendations, because they are shown to non-followers first. New endpoint: `POST /api/media/{id}/trial`. Test: `test_trial_reels_are_told_apart_from_regular_reels`.
- Posts in Reels and Analytics show Instagram's like and comment counts.

## 2.0.3 — 2026-11-28 (first real account: @akhuzai)
- **Fix (Facebook Login):** the account snapshot (followers, media count, daily account insights) and the incremental sync failed with `GraphError: (#100) Tried accessing nonexisting field (account_type)`. `account_type` exists only on the Instagram-Login user node, so `GraphClient.me` now requests it only for `login_type == "instagram"`. The fake Graph API in the tests now rejects it the way Meta does. Test: `test_profile_fields_match_the_login_type`.
- Setup step 3 shows why the last authorization failed (stored as `oauth.last_error` and cleared on success), with an Arabic hint when the cause is a missing Facebook Page link. Step 10, "Start autonomous operation", stays disabled until Instagram is connected.

## 2.0.2 — 2026-11-28 (connecting Instagram from the M1 Mac)
- **OAuth redirect:** defaults to `http://localhost:<port>/api/ig/oauth/callback`. Meta allows `http://localhost` redirects automatically while the Meta app is in Development mode (its settings page says so, and refuses to list them). The old default `https://127.0.0.1:…` cannot be reached by the plain-http server. A redirect saved from a phone (`https://192.168.x.x:…`) was not whitelisted, and Meta answered "URL blocked". Saved https loopback/LAN values now fall back to localhost (`routes_auth._redirect_uri`). Test: `test_oauth_redirect_defaults_to_localhost_over_plain_http`.
- **"Open Instagram authorization" did nothing in the desktop window:** `window.open` and `target=_blank` are ignored inside a webview. The shell now injects a small script and an `on_navigation` handler that open external sites in the default browser. The Setup page refreshes itself until the account shows as connected.
- **Setup step 2:** shows the saved App ID and "App Secret saved ✓", and shows success or errors right under the Save button (they used to appear only at the top of the page). It checks that the App ID is a number and that a secret is present. Step 3 is disabled on the phone, with a note to do it on the computer.
- **OAuth callback page:** bilingual result page with a link back to `http://127.0.0.1:<port>/#/setup` (the signed-in origin). Errors show as a page instead of JSON.
- Test fix: `203.0.113.x` is a documentation range that Python's `ipaddress` counts as private. The pairing test now uses `8.8.8.8` as the public address.

## 2.0.1 — 2026-11-28 (owner feedback from the first real install on an M1 Mac)
- **Phone sign-in by QR code:** Network Access (and a new phone button in the top bar) shows a one-time QR code. Scanning it on a phone on the same Wi-Fi signs that phone in without typing the password. Codes expire after 10 minutes, work once, are stored hashed in memory, and are accepted only from private/LAN addresses. New endpoints: `POST /api/auth/pair` and `POST /api/auth/pair/redeem`. Test: `test_phone_qr_sign_in_is_one_time_and_lan_only`.
- **Readable errors:** validation errors showed as `[object Object]` (for example, a first-run password shorter than 10 characters). `api.errorText` now formats FastAPI `detail` lists and objects. The first-run form also checks the length itself, in English and Arabic.
- **Startup screen:** the desktop window opens immediately with a "Starting…" page (desktop/placeholder) and switches to the dashboard when the service answers (up to 5 min). Before, nothing showed for up to 40 s.

## 2.0.0 build fixes — 2026-11-28
- Release workflow: replaced the retired `macos-13`/`macos-14` runners with `macos-15-intel`/`macos-15` (CI too). The Windows smoke test now finds the app in Tauri's currentUser folder (`%LOCALAPPDATA%\AK Growth Studio`), checks the sidecar is next to it, and fails if the database is missing. The macOS smoke test detects the main binary name. Installers are uploaded under their final names, and a `release` job publishes a GitHub Release on `v*` tags.
- **Fix (Windows and macOS startup):** the database migration crashed with `ValueError: invalid interpolation syntax` whenever the data path needed URL encoding (every Windows path such as `C:\Users\...`, and macOS `Application Support`). `str(engine.url)` percent-encodes the path, and Alembic's ConfigParser treats `%` as interpolation. `migrate.alembic_config` now escapes `%`, and `db._make_engine` builds the URL with `URL.create` instead of parsing a string. Regression test: `test_migrations_work_when_data_path_needs_url_encoding`. Found by the first CI run on windows-latest.
- Release workflow (macOS): missing signing secrets arrived as empty strings, and Tauri then tried to import an empty certificate ("failed to import the signing certificate as a PKCS#12"). Secrets are now exported only when set, and unsigned Mac builds are ad-hoc signed (`-`). The duplicate manual keychain step was removed, since Tauri imports the certificate itself.
- **Fix (Intel Mac):** the packaged server crashed on start with `Symbol not found: _SSL_get0_group_name`. `cryptography` has no Intel-Mac wheel, so pip built it against Homebrew's shared OpenSSL, which clashed in the PyInstaller bundle with Python's older `libssl.3.dylib`. The Intel build now links OpenSSL statically and checks with `otool` that no shared OpenSSL remains.
- Release workflow: the sidecar smoke test now starts the real server (temporary data folder, port 8799) instead of only `--version`, so import and startup errors fail fast, before the Tauri build.
- Release job: if the `v*` release already exists (created on github.com), it attaches the installers to it instead of failing.
- CI: replaced the broken `FedericoCarboni/setup-ffmpeg@v3` action with apt/brew/choco.
- INSTALL.md: new DMG file names and the `xattr -cr` fix for unsigned apps on macOS.

## 2.0.0 — 2026-11-27
First complete build.
- Backend: policy engine with permanent DM exclusion; official Graph API client (backoff, usage headers, pagination); OAuth for both login types; capability matrix; historical and incremental sync; adaptive polling; insights checkpoints; comment engine (screen → understand → decide → QC → idempotent actions → executor with live re-checks); retrieval-based brand voice; media pipeline (FFmpeg/OpenCV/NumPy) with covers and edit previews; intelligence (viral radar, second wave, DNA, fatigue, conversion, posting times, publish next, captions, audience requests, strategy versions, plans, experiments, trends, competitors, events, sponsors, reports, chat); 24 agents; persistent scheduler; backups, verified restore and migration bundles; webhook relay; LAN networking.
- Frontend: 32 sections, setup wizard, English/Arabic RTL, dark/light themes, mobile bottom navigation, PWA.
- Desktop: Tauri 2 tray shell + PyInstaller sidecar; CI and release workflows.
- Fixes found during verification: NumPy values in JSON columns; the job-cancel check discarded handler changes (now a read-only check plus agent-sized leases); action ordering; delayed executor; plans skipped "needs editing" items; costs query; Chat effect cleanup (`scrollIntoView` returns a Promise); per-route error boundary.

## 2.0.43 patch: live dashboard (hot patch + UI bundle `live-dashboard`)
- New `GET /api/comments/progress` (queued/done/speed/time-left for likes and replies) and a new page **Live Dashboard · لوحة مباشرة** that refreshes every 5 s with animated counters, progress bars and a short explanation under every number.
- `policy.py`: likes-per-hour ceiling raised 1500 -> 3000 (installer only; takes effect with the next installer).

- Live dashboard also served by the backend at `/api/comments/live-page` (+ `live.js`) so it works without an installer; `fetch_ui` now uses httpx (the bundled urllib failed CA verification on the Mac, which blocked UI bundles) - needs the next installer.

## 2.0.44
- Installer: everything from the 2.0.43 live-dashboard patches (live page `/api/comments/live-page` updating every second, `/api/comments/progress`, likes ceiling 3000 in policy.py) plus the UI-bundle download fix (httpx CA bundle) so Developer-page UI bundles can load from GitHub. UI bundle `live-dashboard` (sidebar page) can be proposed after this installer.
- Live dashboard v2 (in 2.0.44): animated rings (likes, replies, like speed), status tiles with last-check times, Refresh-now button, live log; polls every 0.5-1 s. Live Dashboard is first in the sidebar.
- Live dashboard rings show the number left and the percent left; the sidebar page (React) now has the same rings, tiles, Refresh button and log as the standalone page.

## 2.0.44 hot patch: likes obey the limits (2026-12-19)
- Instagram refused likes as "abusive / not allowed" after ~15,000 likes (4,600 in 24 h). Cause: likes queued by Like scan / Catch up / Like sweep skipped the hourly cap and the circuit breaker.
- Now every like (owner-queued too) obeys the hourly cap, a new daily cap `comments.max_likes_per_day` (default 1000) and the breaker. When Instagram answers "abusive / disallowed" the breaker pauses likes for 6 hours instead of 1.
- Automation Settings shows "Max likes / day" (UI bundle / next installer). Tests: 166 passed.

## 2.0.45
- Installer with everything: live dashboard (first in the sidebar), likes obey hourly/daily caps and the breaker, 6 h pause on Instagram action blocks, "Max likes / day" field, UI-bundle download fix. Replaces 2.0.44, which was built before the like-limit fix.
