"""Real footage + human-like voice + word captions. python3 make.py spec.json"""
import sys,json,subprocess;sys.path.insert(0,'/home/claude/tts')
from voice import *
from kok import ktts
S=json.load(open(sys.argv[1]));T=None;J={t:(a,d) for t,a,d in json.load(open('liam.json'))};MX,_=librosa.load('mazen.mp3',sr=44100);LX,LS=librosa.load('liam.mp3',sr=44100);KS=int(__import__('os').environ.get('KS','18'))
_say=say
def say(T,text,lang,sid,speed=1.0,steps=16):
    if lang=='en':
        a,d=J[text];return LX[int(a*LS):int((a+d)*LS)],LS
    a,d=json.load(open('mazen.json'))[text];return MX[int(a*LS):int((a+d)*LS)],LS
def ts(t):return f"{int(t//3600)}:{int(t%3600//60):02d}:{t%60:05.2f}"
for lang,lines in S['lines'].items():
    if len(sys.argv)>2 and lang not in sys.argv[2:]:continue
    ar=lang=='ar';R=asr(lang);font='CairoBlack' if ar else 'Anton';size=165 if ar else 172;SR=44100;ev=[]
    if S['len']=='auto':
        o=[];t=.15
        for text,cap in lines:
            x,sr=say(T,text,lang,7,S['speed'][lang]);y,_=librosa.effects.trim(x,top_db=38);o.append([t,text,cap]);t+=len(y)/sr+.4
        lines=o;L=round(min(S['maxlen'],t+5.5),2)
    else:L=S['len'][lang] if isinstance(S['len'],dict) else S['len']
    vo=np.zeros(int(L*SR),'f')
    for at,text,cap in lines:
        x,sr=say(T,text,lang,7,S.get('speed',{}).get(lang,1.0));y,_=librosa.effects.trim(x,top_db=38);d=len(y)/sr;a=int(at*SR);vo[a:a+len(y)]+=y[:len(vo)-a]
        print(lang,at,round(at+d,2),hear(R,y,sr),flush=True)
        W=[w for c in cap for w in c.split()];tot=sum(len(w)+2 for w in W);t=at
        for c in cap:
            ws=c.split()
            fx=(lambda q:r'{\fnAnton}'+q+r'{\fnCairoBlack}' if ar and q[0].isascii() else q)
            for i,w in enumerate(ws):
                e=t+d*(len(w)+2)/tot;last=(i==len(ws)-1);e2=e+(.25 if last and c is cap[-1] else 0)
                tx=' '.join((r'{\c&H3FD2FF&}'+fx(q)+r'{\c&HFFFFFF&}') if j==i else fx(q) for j,q in enumerate(ws));pop=r'{\fscx86\fscy86\t(0,90,\fscx100\fscy100)}' if i==0 else ''
                ev.append(f"Dialogue: 0,{ts(t)},{ts(e2)},D,,0,0,0,,{pop}{tx}");t=e
    n=f"{S['name']}_{lang}";sf.write(n+'_vo.wav',vo,SR)
    open(n+'.ass','w').write(f"[Script Info]\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\nStyle: D,{font},{size},&HFFFFFF,&HFFFFFF,&H101010,&H80000000,0,0,0,0,100,100,0,0,1,9,3,8,70,110,{S.get('y',400)},{-1 if ar else 1}\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"+'\n'.join(ev)+'\n')
    z=S.get('zoom',1.12);cw=int(720/z)//2*2;ch=int(1280/z)//2*2
    fc=(f"[0:v]crop={cw}:{ch}:(iw-{cw})/2:(ih-{ch})*{S.get('cy',.5)},scale=1080:1920:flags=lanczos,unsharp=5:5:0.5,fps=30,ass={n}.ass,format=yuv420p[v];"
        f"[1:a]highpass=f=75,acompressor=threshold=-20dB:ratio=3:attack=6:release=120:makeup=3,volume=1.5,aresample=48000,aformat=channel_layouts=stereo,asplit[vo][k];[0:a]aresample=48000,aformat=channel_layouts=stereo,volume={S.get('eng',.8)}[e];"
        f"[e][k]sidechaincompress=threshold=0.02:ratio=9:attack=25:release=350[d];[d][vo]amix=inputs=2:normalize=0,loudnorm=I=-14.5:TP=-1.5:LRA=11,afade=t=out:st={L-.25}:d=0.25[a]")
    subprocess.run(['ffmpeg','-v','error','-y','-ss',str(S['in']),'-t',str(L),'-i',S['src'],'-i',n+'_vo.wav','-filter_complex',fc,'-map','[v]','-map','[a]','-c:v','libx264','-crf','18','-preset','medium','-c:a','aac','-ar','48000','-b:a','192k','-movflags','+faststart','-t',str(L),n+'.mp4'],check=True)
    subprocess.run(['ffmpeg','-v','error','-y','-i',n+'.mp4','-ac','1','-ar','16000','/tmp/mix.wav'],check=True);x,sr=librosa.load('/tmp/mix.wav',sr=16000);print('  heard in the mix:',hear(R,x[:int(20*sr)],sr))
