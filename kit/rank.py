import sys,subprocess;sys.path.insert(0,'/home/claude/real')
from kok import *
P='/mnt/user-data/uploads/AK Reels/reel_%d.mp4'
lang=sys.argv[1];ar=lang=='ar';SR=48000
EN=["Five cars I filmed in Bahrain. Which one sounds best?","Number five. Lotus Evora.","Number four. Porsche G T three R S.","Number three. Ferrari Challenge.","Number two. Lamborghini Revuelto.","And number one... Nissan G T R!","Agree? Drop your ranking."]
AR_T=[(0,4.362),(4.362,3.161),(7.523,3.239),(10.762,2.586),(13.349,2.847),(16.196,2.926),(19.122,2.429)]
vo=[]
if ar:
    x,_=librosa.load('rank_ar_voice.mp3',sr=SR)
    for a,d in AR_T:vo.append(librosa.effects.trim(x[int(a*SR):int((a+d)*SR)],top_db=36)[0])
elif 1:
    x,_=librosa.load('liam.mp3',sr=SR)
    import json
    for _t,a,d in json.load(open('liam.json'))[:7]:vo.append(librosa.effects.trim(x[int(a*SR):int((a+d)*SR)],top_db=36)[0])
else:
    T=ktts()
    for t in EN:
        a=T.generate(t,sid=18,speed=1.0);vo.append(librosa.effects.trim(librosa.resample(np.array(a.samples,dtype='f'),orig_sr=a.sample_rate,target_sr=SR),top_db=38)[0])
D=[len(v)/SR for v in vo];R=asr(lang);print([round(d,2) for d in D]);[print('  ',hear(R,v,SR)) for v in vo]
def loud(i,dur,lo,hi):
    subprocess.run(['ffmpeg','-v','error','-y','-i',P%i,'-ac','1','-ar','16000','/tmp/l.wav'],check=True);x,sr=librosa.load('/tmp/l.wav',sr=16000);c=np.cumsum(x**2);n=int(dur*sr);best=max(range(int(lo*sr),min(int(hi*sr),len(x)-n),sr//4),key=lambda s:c[s+n]-c[s]);return best/sr
cars=[(118,2,125),(39,3,26),(67,3,38),(21,3,24)]
seg=[(95,2.6,D[0]+.25)]
for k,(i,lo,hi) in enumerate(cars):
    d=D[k+1]+2.3;seg.append((i,loud(i,d,lo,hi-d),d))
seg.append((95,8.6,D[5]+D[6]+3.6))
starts=np.cumsum([0]+[s[2] for s in seg]);L=float(starts[-1]);print('len',round(L,2),[(s[0],round(s[1],1),round(s[2],1)) for s in seg])
v=np.zeros(int(L*SR)+SR,'f')
def put(t,y):a=int(t*SR);v[a:a+len(y)]+=y
for k in range(6):put(starts[k]+.12,vo[k])
put(L-D[6]-.3,vo[6]);sf.write('rank_vo.wav',v[:int(L*SR)],SR)
ts=lambda t:f"{int(t//3600)}:{int(t%3600//60):02d}:{t%60:05.2f}"
names=['LOTUS EVORA','PORSCHE GT3 RS','FERRARI 488','REVUELTO','NISSAN GT-R'];nar=['لوتس إيفورا','بورش','فيراري','لامبورغيني','نيسان']
f='CairoBlack' if ar else 'Anton';ev=[]
def E(a,b,x):ev.append(f"Dialogue: 0,{ts(a)},{ts(b)},D,,0,0,0,,{x}")
title=r'{\c&H3FD2FF&}أفضل صوت{\c&HFFFFFF&} محرك' if ar else r'RANKING {\c&H3FD2FF&}ENGINE SOUNDS'
E(0,L,r'{\an8\pos(540,215)\fs%d}%s'%(112 if ar else 118,title))
for r in range(1,6):
    y=375+(r-1)*98;t0=starts[6-r]+.1;x=985 if ar else 80;an=9 if ar else 7
    num=lambda c:r'{\c%s\fnAnton}%d.{\c&HFFFFFF&\fn%s} '%(c,r,f)
    E(0,t0,r'{\an%d\pos(%d,%d)\fs86}'%(an,x,y)+num('&HB0B0B0&'))
    nm=nar[5-r] if ar else names[5-r];E(t0,L,r'{\an%d\pos(%d,%d)\fs86\fscx70\fscy70\t(0,130,\fscx100\fscy100)}'%(an,x,y)+num('&H3FD2FF&')+nm)
open('rank.ass','w').write(f"[Script Info]\nPlayResX: 1080\nPlayResY: 1920\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\nStyle: D,{f},70,&HFFFFFF,&HFFFFFF,&H101010,&H80000000,0,0,0,0,100,100,0,0,1,7,2,8,40,40,40,{-1 if ar else 1}\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"+'\n'.join(ev)+'\n')
cmd=['ffmpeg','-v','error','-y'];fc=''
for j,(i,a,d) in enumerate(seg):
    cmd+=['-ss',str(a),'-t',str(d),'-i',P%i];fc+=f"[{j}:v]scale=720:1280,crop=600:1066:60:(ih-1066)*0.55,scale=1080:1920:flags=lanczos,unsharp=5:5:0.5,fps=30,setsar=1[v{j}];[{j}:a]aresample=48000,aformat=channel_layouts=stereo,dynaudnorm=p=0.6:m=6,afade=t=in:d=0.04,afade=t=out:st={d-.06}:d=0.06[a{j}];"
n=len(seg);cmd+=['-i','rank_vo.wav'];fc+=''.join(f'[v{j}][a{j}]' for j in range(n))+f"concat=n={n}:v=1:a=1[vv][e];[vv]ass=rank.ass,format=yuv420p[v];[{n}:a]acompressor=threshold=-20dB:ratio=3:attack=6:release=120:makeup=3,volume=1.5,aformat=channel_layouts=stereo,asplit[vo][k];[e][k]sidechaincompress=threshold=0.02:ratio=9:attack=25:release=300[d];[d][vo]amix=inputs=2:normalize=0,loudnorm=I=-14.5:TP=-1.5:LRA=11[a]"
o=f'rank_{lang}.mp4';cmd+=['-filter_complex',fc,'-map','[v]','-map','[a]','-c:v','libx264','-crf','20','-preset','medium','-c:a','aac','-ar','48000','-b:a','192k','-movflags','+faststart',o];subprocess.run(cmd,check=True)
