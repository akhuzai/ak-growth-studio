Shorts from the owner's own footage. Not cartoons.
VOICE (26 Dec 2026): he found the Kokoro and Supertonic voices weak. Use vidIQ mcp__vidIQ__vidiq_voiceover_generate only:
- English = Liam TX3LPaxmHKxFdv7VOQHJ. Arabic = Mazen rPNcQ53R703tTmtue1AT (simple standard Arabic; never the word that means "flame", write "nar").
- One call costs 14 credits for up to 1000 characters TOTAL, however many lines. Free plan: 150 a month plus a small daily claim (vidiq_daily_credits_claim). So write scripts for 4 videos of one language at once, send every line in one scriptLines call with output "url_and_audio" and maxCredits 14: the MP3 is saved to a local file and the reply gives startSeconds and durationSeconds of each line.
- Save the MP3 as liam.mp3 or mazen.mp3 and the line times as liam.json ([text,start,duration] list) or mazen.json ({key:[start,duration]}); see the examples. make.py reads them.
- If credits run out, make captions over the real engine sound with no voice. Never go back to the old voices.
1. pip install --break-system-packages sherpa-onnx soundfile librosa
2. mkdir -p /home/claude/tts /home/claude/real; voice.py goes in tts; make.py, kok.py and the specs in real. Download and untar in /home/claude/tts from
   https://github.com/k2-fsa/sherpa-onnx/releases/download : tts-models/kokoro-multi-lang-v1_0.tar.bz2, tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2 (only times the Arabic captions), asr-models/sherpa-onnx-whisper-turbo.tar.bz2 (checks the words)
3. cat lexicon-extra.txt >> kokoro-multi-lang-v1_0/lexicon-us-en.txt . IMPORTANT: a word missing from the lexicon is silently skipped ("OOV word skipped" in the output), which happens with car names. Add a line for every new name and rebuild until no OOV line is printed.
4. cp CairoBlack.ttf ~/.fonts ; fc-cache -f . Anton is already installed.
5. python3 make.py spec.json [en|ar] . Read the "heard" line: it must contain the whole script.

Skills to use (copies, MIT, in kit/skills):
- Before writing a script read skills/instagram-agent/ig-reel/SKILL.md and skills/marketing/video/SKILL.md.
- Score every English hook: cd kit/skills/instagram-agent/ig-reel && python3 -I hookscore.py --hook "..." . Rewrite until 55 or more, but never make a claim untrue to raise the score. It does not score Arabic.

What is breaking out (vidIQ, 25 Dec 2026, car Shorts on channels under 100K subscribers):
- "Ranking ..." lists are the strongest format: "RANKING THE BEST DYNO RUNS" 2.4M views on a 2.1K channel, "Ranking the CRAZIEST Exhaust Sounds" 3.1M, "Ranking crazy exhaust pipes" 325K on 1.9K. Then "why exhausts shoot flames" (6M) and "car A vs car B" sound battles (100K+).
- rank.py makes this format from his own clips (title on top, list 5 to 1 filling in, number 1 last). Make one of the two daily videos a ranking or an "A vs B", each time a new theme and new clips: sounds, launches, night runs, wings, one brand. It is his opinion: never claim measured results.

## 3D Shorts (kit/d3), added 26 Dec 2026: the owner asked for realistic 3D
Real Blender renders. `uv venv --python 3.13 v && uv pip install --python v/bin/python bpy pillow`; copy kit/d3 to a work folder.
- `lib.py`, `parts.py`: lights, metals, gears, pistons, valves, tyres. `s_*.py`: one scene file per topic, loops that repeat without a seam. `TEST=0.1,0.5 v/bin/python s_x.py` renders single test frames: always look at them before the full render. About 6 s a frame on 2 cores, so keep each video under about 100 frames.
- `scripts.py` texts and captions, `vo.py`/`vo2.py` cut the voice file by the line durations that vidIQ returns and check each line with Whisper, `build.py NAME` assembles picture, captions, sound and the 3 s real-car ending, `meta.py` titles and descriptions.
- Done, do not repeat: fire in the cylinder, glowing brakes, rotary, dual clutch, V8 cranks, rear wing, valve float, differential, contact patch, supercharger, turbo, boxer, V12, planetary gears, clutch, damper, spark plug, electric motor, ABS, oil pump.
- vidIQ: free account gets +20 credits a day through vidiq_daily_credits_claim (after 03:00 Bahrain). One batch of up to 1,000 characters costs 14, enough for about five 13-16 s scripts.
- When many finished videos are waiting in the app, only publish: prefer the 3D ones, one Arabic and one English a day, and make nothing new.
