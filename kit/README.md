Voice-over Shorts from the owner's own footage. Not cartoons.
1. pip install --break-system-packages sherpa-onnx soundfile librosa
2. mkdir -p /home/claude/tts; put voice.py there; download and untar there, from github.com/k2-fsa/sherpa-onnx/releases/download :
   tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2 (voice, commercial use allowed) and asr-models/sherpa-onnx-whisper-turbo.tar.bz2 (checks the words)
3. copy CairoBlack.ttf to ~/.fonts and run fc-cache -f. Anton is already installed.
4. python3 make.py spec.json [en|ar]. Voice is speaker 7. English speed 0.95, Arabic 1.03.
Arabic voice: standard Arabic with light vowel marks. Avoid the word that means "flame" (it is misread); write "nar". Read the "heard" line: if a word is wrong, reword it.
