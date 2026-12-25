import sys;sys.path.insert(0,'/home/claude/tts')
from voice import *
D=json.load(open('lines.json'));T=tts()
for lang in('en','ar'):
    R=asr(lang)
    for film,d in D.items():
        t=0.0;warp=[[0,0]];parts=[];SR=44100
        for i,l in enumerate(d[lang]):
            x,sr=say(T,l,lang,7,.9 if lang=='en' else 1.04);SR=sr;y,_=librosa.effects.trim(x,top_db=38);print(film,lang,i,round(len(y)/sr,2),hear(R,y,sr),flush=True)
            r=max(t,.12);parts.append((r,y));warp.append([r,d['start'][i]]);t=r+len(y)/sr+.34
        end=t+.35;warp.append([end,d['end']]);out=np.zeros(int(end*SR),'f')
        for r,y in parts:
            a=int(r*SR);out[a:a+len(y)]+=y[:len(out)-a]
        sf.write(f'{film}_{lang}_vo.wav',out,SR);json.dump(warp,open(f'{film}_{lang}.warp.json','w'));print('  total',round(end,2),flush=True)
