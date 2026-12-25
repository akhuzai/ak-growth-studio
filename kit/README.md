Shorts from the owner's own footage. Not cartoons.
English = Kokoro voice "puck" (speaker 18) + word captions. Arabic = word captions over the real engine sound, NO synthetic voice (he rejected it).
1. pip install --break-system-packages sherpa-onnx soundfile librosa
2. mkdir -p /home/claude/tts /home/claude/real; voice.py goes in tts; make.py, kok.py and the specs in real. Download and untar in /home/claude/tts from
   https://github.com/k2-fsa/sherpa-onnx/releases/download : tts-models/kokoro-multi-lang-v1_0.tar.bz2, tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2 (only times the Arabic captions), asr-models/sherpa-onnx-whisper-turbo.tar.bz2 (checks the words)
3. cat lexicon-extra.txt >> kokoro-multi-lang-v1_0/lexicon-us-en.txt . IMPORTANT: a word missing from the lexicon is silently skipped ("OOV word skipped" in the output), which happens with car names. Add a line for every new name and rebuild until no OOV line is printed.
4. cp CairoBlack.ttf ~/.fonts ; fc-cache -f . Anton is already installed.
5. KS=18 python3 make.py spec.json [en|ar] . Read the "heard" line: it must contain the whole script.

Skills to use (copies, MIT, in kit/skills):
- Before writing a script read skills/instagram-agent/ig-reel/SKILL.md and skills/marketing/video/SKILL.md.
- Score every English hook: cd kit/skills/instagram-agent/ig-reel && python3 -I hookscore.py --hook "..." . Rewrite until 55 or more, but never make a claim untrue to raise the score. It does not score Arabic.

What is breaking out (vidIQ, 25 Dec 2026, car Shorts on channels under 100K subscribers):
- "Ranking ..." lists are the strongest format: "RANKING THE BEST DYNO RUNS" 2.4M views on a 2.1K channel, "Ranking the CRAZIEST Exhaust Sounds" 3.1M, "Ranking crazy exhaust pipes" 325K on 1.9K. Then "why exhausts shoot flames" (6M) and "car A vs car B" sound battles (100K+).
- rank.py makes this format from his own clips (title on top, list 5 to 1 filling in, number 1 last). Make one of the two daily videos a ranking or an "A vs B", each time a new theme and new clips: sounds, launches, night runs, wings, one brand. It is his opinion: never claim measured results.
