import sherpa_onnx as s,numpy as np,soundfile as sf,sys,json,librosa
M='/home/claude/tts/sherpa-onnx-supertonic-3-tts-int8-2026-05-11/'
def tts():
    c=s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(supertonic=s.OfflineTtsSupertonicModelConfig(M+'duration_predictor.int8.onnx',M+'text_encoder.int8.onnx',M+'vector_estimator.int8.onnx',M+'vocoder.int8.onnx',M+'tts.json',M+'unicode_indexer.bin',M+'voice.bin'),num_threads=2));return s.OfflineTts(c)
def say(T,text,lang,sid,speed=1.0,steps=16):
    g=s.GenerationConfig();g.sid=sid;g.speed=speed;g.num_steps=steps;g.extra={'lang':lang};a=T.generate(text,g);return np.array(a.samples,dtype=np.float32),a.sample_rate
def asr(lang):
    W='/home/claude/tts/sherpa-onnx-whisper-turbo/turbo-';return s.OfflineRecognizer.from_whisper(encoder=W+'encoder.int8.onnx',decoder=W+'decoder.int8.onnx',tokens=W+'tokens.txt',language=lang,num_threads=2)
def hear(R,x,sr):
    y=librosa.resample(x,orig_sr=sr,target_sr=16000);y=np.concatenate([np.zeros(4000,'f'),y,np.zeros(8000,'f')]);st=R.create_stream();st.accept_waveform(16000,y);R.decode_stream(st);return st.result.text.strip()
