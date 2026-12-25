import sys;sys.path.insert(0,'/home/claude/tts')
from voice import *
import subprocess
K='/home/claude/tts/kokoro-multi-lang-v1_0/'
def ktts():
    return s.OfflineTts(s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(kokoro=s.OfflineTtsKokoroModelConfig(model=K+'model.onnx',voices=K+'voices.bin',tokens=K+'tokens.txt',data_dir=K+'espeak-ng-data',lexicon=K+'lexicon-us-en.txt',dict_dir=K+'dict'),num_threads=2)))
if __name__=='__main__':
    T=ktts();R=asr('en');print(T.num_speakers)
    t="This G T R is literally breathing fire! Under the hood, a twin turbo V6. Every single engine was built by hand, by one master craftsman. And only nine people were ever trusted to do it. Now... listen."
    for n,i in (('michael',16),('fenrir',14),('puck',18),('george',26),('heart',3)):
        a=T.generate(t,sid=i,speed=1.0);x=np.array(a.samples,dtype='f');f0=librosa.yin(x,fmin=60,fmax=400,sr=a.sample_rate);rms=librosa.feature.rms(y=x)[0];m=min(len(f0),len(rms));v=f0[:m][rms[:m]>.03]
        print(n,round(len(x)/a.sample_rate,2),'f0',int(np.median(v)),'spread',round(float(np.std(12*np.log2(v/np.median(v)))),1),hear(R,x,a.sample_rate),flush=True);sf.write(f'k_{n}.wav',x,a.sample_rate)
