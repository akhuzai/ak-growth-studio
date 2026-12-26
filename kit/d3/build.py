import sys,json,subprocess,glob,os,cv2,numpy as np,soundfile as sf,librosa
from scripts import S
SR=48000;FPS=30
R='/mnt/user-data/uploads/AK Reels/reel_%d.mp4'
# per line: list of (shot, speed, zoom0, zoom1, cx, cy)
def z(s,sp=1,a=1.0,b=1.08,cx=.5,cy=.42,o=0):return(s,sp,a,b,cx,cy,o)
PLAN={
'engine':[[z('engine_b',.22,1.02,1.10,.5,.45,47)],[z('engine_a',.38,1,1.08,o=3)],[z('engine_b',.3,1.0,1.1,.5,.4,44)],[z('engine_b',.28,1.08,1.0,.5,.6,50)],[z('engine_a',.45,1.08,1.0,o=45)],[z('engine_a',4,1,1.12),z('engine_b',4,1,1.1)]],
'brakes':[[z('brakes_hot')],[('mix:brakes_cold:brakes_hot',1,1,1.1,.5,.4)],[z('brakes_close',1,1,1.1)],[z('brakes_hot',1,1.1,1.02,.4,.5)],[z('brakes_edge',1,1,1.1,.4,.45)],[('mix:brakes_cold:brakes_hot',1,1.1,1,.5,.4)]],
'rotary':[[z('rotary_a')],[z('rotary_b',1)],[z('rotary_a',1,1.0,1.12,.5,.45)],[z('rotary_b',1.5,1.1,1)],[z('rotary_a',3,1.1,1.0)],[z('rotary_b',3,1,1.1),z('rotary_a',4,1,1.12)]],
'dct':[[z('dct_n')],[z('dct_n',1,1.08,1)],[z('dct_r',1,1,1.05),z('dct_b',1,1.05,1.1)],[z('dct_r',1,1.1,1,.3,.4),z('dct_cb',1,1,1.08)],[z('dct_cr',1),z('dct_cb',1.5)],[z('dct_b',2,1,1.12)]],
'v8':[[z('v8_cross_a',1),z('v8_flat_a',2)],[z('v8_cross_b',1)],[z('v8_cross_b',.6,1.02,1.12)],[z('v8_cross_a',1.5,1.1,1)],[z('v8_flat_b',.8),z('v8_flat_a',1.5)],[z('v8_flat_a',3,1,1.12)]],
'wing':[[z('wing_down_a')],[z('wing_down_b')],[z('wing_down_b',1,1.1,1.02,.6,.4)],[z('wing_down_a',1,1.1,1)],[z('wing_down_a',1.5,1,1.12,.4,.4)],[z('wing_drs_a',1),z('wing_drs_b',1.5)]],
'valves':[[z('valves_ok_b')],[z('valves_ok_a',1)],[z('valves_ok_a',2.5,1.1,1),z('valves_float_a',2)],[z('valves_float_b',1)],[z('valves_float_a',2,1,1.12)]],
'diff':[[z('diff_straight_a')],[z('diff_turn_a',1,1,1.1)],[z('diff_turn_b',1),z('diff_turn_a',1,1.1,1)],[z('diff_slip_a',1.5,1,1.12,.7,.45)],[z('diff_turn_b',1,1.1,1)]],
'tyre':[[z('tyre_a')],[z('tyre_b',1,1,1.12,.5,.45)],[z('tyre_b',1.5,1.1,1),],[z('tyre_a',1.5,1,1.12,.7,.5)],[z('tyre_a_slick',1.5),z('tyre_b_slick',1.5)]],
'super':[[z('super_a')],[z('super_b',1)],[z('super_b',.5,1.02,1.12)],[z('super_c',1)],[z('super_a',2,1,1.12)]],
}
PLAN.update({
'turbo':[[z('turbo_a')],[z('turbo_b',1,1,1.1)],[z('turbo_c',1,1,1.1)],[z('turbo_a',2,1.02,1.12,.8,.42),z('turbo_b',2,1.1,1)]],
'boxer':[[z('boxer_b',.8)],[z('boxer_a',.8,1,1.1)],[z('boxer_b',1.5,1.1,1)],[z('boxer_a',2.5,1.1,1)]],
'v12':[[z('v12_a',.8)],[z('v12_b',.7,1,1.08)],[z('v12_a',1,1.1,1)],[z('v12_b',2.5,1,1.1)]],
'planet':[[z('planet_hold_a')],[z('planet_hold_b',.7,1,1.08)],[z('planet_hold_a',.8,1.02,1.12,.5,.45)],[z('planet_lock_a',1,1.1,1.02)],[z('planet_hold_b',2),z('planet_hold_a',2.5)]],
'clutch':[[z('clutch_open_b',1,1.02,1.1)],[z('clutch_open_a',1),z('clutch_open_b',2,1.08,1)],[z('clutch_closed_b',1,1,1.06),z('clutch_closed_a',1.5)],[z('clutch_burn_b',1,1,1.08),z('clutch_burn_a',1,1,1.1)]],
'damper':[[z('damper_a')],[z('damper_a',1.2,1.02,1.12,.5,.5)],[z('damper_b',1)],[z('damper_a',2.6,1.1,1)]],
'spark':[[z('spark_b',1,1.02,1.12,.55,.55)],[z('spark_a')],[z('spark_b',.5,1.1,1.02,.55,.55)],[z('spark_a',2,1,1.12,.5,.6),z('spark_b',2,1.02,1.1,.55,.55)]],
'emotor':[[z('emotor_a')],[z('emotor_b',.8,1,1.08)],[z('emotor_a',1.3,1,1.12,.5,.45)],[z('emotor_b',2),z('emotor_a',3)]],
'abs':[[z('abs_c',1)],[z('abs_b',1,1,1.1)],[z('abs_a',1,1,1.1,.6,.4)],[z('abs_c',1.5,1,1.08),z('abs_a',2,1.1,1)]],
'pump':[[z('pump_a')],[z('pump_b',.8)],[z('pump_a',.8,1.02,1.12,.5,.45),z('pump_b',1,1.08,1)],[z('pump_a',2,1.1,1)]],
})
CLIP={'engine':(39,29.0,'PORSCHE GT3 RS|9,000 RPM'),'brakes':(67,24.0,'FERRARI 488|CHALLENGE'),'dct':(95,14.2,'NISSAN GT-R|DUAL CLUTCH'),'v8':(67,16.0,'FERRARI 488|FLAT-PLANE V8'),'wing':(39,9.0,'PORSCHE GT3 RS|860 KG'),'valves':(39,12.0,'بورش GT3 RS|9000 دورة')}
CLIP.update({'turbo':(95,14.4,'NISSAN GT-R|TWIN TURBO'),'boxer':(39,14.0,'PORSCHE GT3 RS|FLAT-SIX'),'v12':(21,16.2,'LAMBORGHINI|REVUELTO V12'),'clutch':(53,3.3,'NISSAN SKYLINE|GT-R R34')})
BED={'engine':'eng:39:15','brakes':'fric','rotary':'whir:95','dct':'whir:140','v8':'eng:67:8','wing':'wind','valves':'eng:39:18','diff':'whir:70','tyre':'road','super':'whine'}
def lc(n,o,d):
    x=np.frombuffer(subprocess.run(['ffmpeg','-v','error','-ss',str(o),'-t',str(d),'-i',R%int(n),'-ac','1','-ar',str(SR),'-f','f32le','-'],capture_output=True).stdout,'<f4');return x
BED.update({'turbo':'whine2','boxer':'eng:39:17','v12':'eng:21:4','planet':'whir:85','clutch':'whir:60','damper':'whir:32','spark':'zap','emotor':'whine','abs':'whir:75','pump':'whir:50'})
def ts(t):return f"{int(t//3600)}:{int(t%3600//60):02d}:{t%60:05.2f}"
def noise(n,lo,hi,seed=1):
    x=np.random.default_rng(seed).standard_normal(n);X=np.fft.rfft(x);f=np.fft.rfftfreq(n,1/SR);X*=1/(1+np.exp(-(f-lo)/(lo*.15+1)))/(1+np.exp((f-hi)/(hi*.15)));y=np.fft.irfft(X,n);return y/np.abs(y).max()
def bed(k,n,cuts):
    t=np.arange(n)/SR;k,*a=k.split(':')
    if k=='eng':
        x=lc(a[0],a[1],n/SR+.1);x=np.resize(x,n);return x/np.abs(x).max()*.30
    if k=='whir':
        f=float(a[0])*(1+.25*t/t[-1]);ph=2*np.pi*np.cumsum(f)/SR;y=sum(np.sin(ph*h+h)/h**1.1 for h in(1,2,3,5,8));y*=(1+.25*np.sin(2*np.pi*3.1*t));return .05*y+.05*noise(n,300,2600)
    if k=='whine':
        f=420+260*np.clip(np.sin(2*np.pi*t/5.5),-.3,1);ph=2*np.pi*np.cumsum(f)/SR;y=np.sin(ph)+.5*np.sin(2*ph+1)+.35*np.sin(3*ph)+.8*np.sin(ph/3);return .055*y+.05*noise(n,150,900)
    if k=='whine2':
        f=1500+1500*np.clip(t/t[-1]*1.6,0,1);ph=2*np.pi*np.cumsum(f)/SR;return .022*np.sin(ph)+.012*np.sin(2*ph)+.12*noise(n,300,3000)*(.6+.4*t/t[-1])
    if k=='zap':
        g_=(np.floor(t*30)%12<9);y=noise(n,1200,9000)*(np.random.default_rng(3).random(n//40+1).repeat(40)[:n]>.55);y2=np.sign(np.sin(2*np.pi*100*t))*.3;e=np.exp(-((t*2.5)%1)*5);return g_*(.10*y*(.4+e)+.03*y2)+.03*noise(n,60,200,2)
    if k=='wind':return .16*noise(n,120,1300)*(1+.35*np.sin(2*np.pi*.31*t))+.05*noise(n,1500,5000,2)
    if k=='road':return .14*noise(n,60,420)+.05*noise(n,700,2600,2)
    if k=='fric':return .10*noise(n,1800,6000)*(.6+.4*np.sin(2*np.pi*7*t))+.10*noise(n,60,300,2)
FL={}
def tween(nm,F,i,j,x):
    A,B=F[i],F[j];h,w=A.shape[:2]
    if (nm,i) not in FL:
        D=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM);FL[(nm,i)]=D.calc(cv2.cvtColor(A,6),cv2.cvtColor(B,6),None)
    f=FL[(nm,i)];X,Y=np.meshgrid(np.arange(w,dtype='f4'),np.arange(h,dtype='f4'))
    a=cv2.remap(A,X-x*f[...,0],Y-x*f[...,1],1,borderMode=1);b=cv2.remap(B,X+(1-x)*f[...,0],Y+(1-x)*f[...,1],1,borderMode=1);return cv2.addWeighted(a,1-x,b,x,0)
def main(g):
    lang,L=S[g];ar=lang=='ar';J=json.load(open(f'vo/{g}.json'));T=J['t'];end=J['end'];clip=CLIP.get(g);tail=3.2 if clip else .9;tot=end+tail;N=round(tot*FPS)
    st=[0]+[t-.10 for t,_ in T[1:]]+[end];segs=[]
    for i,p in enumerate(PLAN[g]):
        a,b=st[i],st[i+1]
        if i==len(PLAN[g])-1 and not clip:b=tot
        for j,s in enumerate(p):segs.append((a+(b-a)*j/len(p),a+(b-a)*(j+1)/len(p),s))
    cache={}
    def sh(n):
        if n not in cache:cache[n]=[cv2.imread(f) for f in sorted(glob.glob(f'out/{n}/*.jpg'))];assert cache[n],n
        return cache[n]
    ev=[];font='CairoBlack' if ar else 'Anton';fx=lambda q:r'{\fnAnton}'+q+r'{\fnCairoBlack}' if ar and (q[0].isascii()) else q
    for (t0,d),(tx,cap) in zip(T,L):
        C=[c.split() for c in cap.split('|')];W=[w for c in C for w in c];tt=sum(len(w)+2 for w in W);t=t0
        for c in C:
            for i,w in enumerate(c):
                e=t+d*(len(w)+2)/tt;e2=e+(.22 if i==len(c)-1 and c is C[-1] else 0);q=' '.join((r'{\c&H3FD2FF&}'+fx(q)+r'{\c&HFFFFFF&}') if j==i else fx(q) for j,q in enumerate(c));pop=r'{\fscx84\fscy84\t(0,100,\fscx100\fscy100)}' if i==0 else ''
                ev.append(f"Dialogue: 0,{ts(t)},{ts(e2)},D,,0,0,0,,{pop}{q}");t=e
    if clip:
        cs=clip[2].split('|');q=r'\N'.join(' '.join(fx(w) for w in c.split()) for c in cs);ev.append(f"Dialogue: 0,{ts(end+.15)},{ts(tot)},D,,0,0,0,,{{\\fscx84\\fscy84\\t(0,120,\\fscx100\\fscy100)}}{q}")
    sz=150 if ar else 160
    open(f'{g}.ass','w').write(f"[Script Info]\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\nStyle: D,{font},{sz},&HFFFFFF,&HFFFFFF,&H101010,&H80000000,0,0,0,0,100,100,0,0,1,9,3,8,60,110,1290,{-1 if ar else 1}\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"+'\n'.join(ev)+'\n')
    # audio
    n=int(tot*SR);ne=int(end*SR);vo,_=librosa.load(f'vo/{g}.wav',sr=SR);v=np.zeros(n);v[:min(n,len(vo))]=vo[:n]
    b=np.zeros(n);m=ne if clip else n;b[:m]=bed(BED[g],m,None);k=int(.15*SR);b[:k]*=np.linspace(0,1,k)
    if not clip:k=int(.5*SR);b[-k:]*=np.linspace(1,0,k)
    fxs=np.zeros(n)
    for a,_,_ in segs[1:]+([(end,0,0)] if clip else []):
        w=int(.36*SR);i=int(a*SR)-int(.2*SR);e=np.hanning(w);y=noise(w,500,5200,int(a*10))*e*.13
        if i>0 and i+w<n:fxs[i:i+w]+=y
    def hit(at,am):
        w=int(.7*SR);t=np.arange(w)/SR;y=np.sin(2*np.pi*(48*t+32*(1-np.exp(-t*18))/18*3))*np.exp(-t*7)*am;i=int(at*SR);y=y[:n-i];fxs[i:i+len(y)]+=y
    hit(0,.45)
    if clip:hit(end,.5)
    cl=np.zeros(n)
    if clip:
        x=lc(clip[0],clip[1],tail+.2);x=x/np.abs(x).max()*.8;cl[ne:]=np.resize(x,n-ne)
    sf.write(f'/tmp/{g}_v.wav',v,SR);sf.write(f'/tmp/{g}_b.wav',b+fxs,SR);sf.write(f'/tmp/{g}_c.wav',cl,SR)
    out=f'final/{g}_{lang}.mp4';os.makedirs('final',exist_ok=True)
    fc=(f"[0:v]ass={g}.ass,format=yuv420p[v];[1:a]highpass=f=75,acompressor=threshold=-20dB:ratio=3:attack=6:release=120:makeup=3,volume=1.5,aformat=channel_layouts=stereo,asplit[vo][k];[2:a]aformat=channel_layouts=stereo[b];[b][k]sidechaincompress=threshold=0.03:ratio=5:attack=20:release=300[d];[3:a]aformat=channel_layouts=stereo[c];"
        f"[d][vo][c]amix=inputs=3:normalize=0,loudnorm=I=-14.5:TP=-1.5:LRA=11,aresample=48000,afade=t=out:st={tot-.25}:d=0.25[a]")
    P=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1080x1920','-r','30','-i','-','-i',f'/tmp/{g}_v.wav','-i',f'/tmp/{g}_b.wav','-i',f'/tmp/{g}_c.wav','-filter_complex',fc,'-map','[v]','-map','[a]','-c:v','libx264','-crf','17','-preset','medium','-c:a','aac','-b:a','192k','-movflags','+faststart','-t',f'{tot:.3f}',out],stdin=subprocess.PIPE)
    rc=None
    if clip:rc=subprocess.Popen(['ffmpeg','-v','error','-ss',str(clip[1]),'-i',R%clip[0],'-vf','crop=610:1084:(iw-610)/2:(ih-1084)*.6,scale=1080:1920:flags=lanczos,unsharp=5:5:0.5,fps=30','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE)
    last=None
    for f in range(N):
        t=f/FPS
        if clip and t>=end:
            d=rc.stdout.read(1080*1920*3)
            if len(d)==1080*1920*3:last=d
            P.stdin.write(last);continue
        a,b_,s=next((q for q in segs if q[0]<=t<q[1]),segs[-1]);nm,sp,z0,z1,cx,cy=s[:6];u=(t-a)/(b_-a);k=int((t-a)*FPS*sp)+(s[6] if len(s)>6 else 0)
        if nm.startswith('mix:'):
            _,A,B=nm.split(':');X,Y=sh(A),sh(B);w=np.clip((u-.15)/.7,0,1);w=w*w*(3-2*w);im=cv2.addWeighted(X[k%len(X)],1-w,Y[k%len(Y)],w,0)
        else:
            F=sh(nm)
            x=(t-a)*FPS*sp-int((t-a)*FPS*sp);im=F[k%len(F)]
            if sp<1 and x>.01:im=tween(nm,F,k%len(F),(k+1)%len(F),x)
            if sp>=2:
                i2=F[(k+1)%len(F)];im=cv2.addWeighted(im,.6,i2,.4,0)
        zz=z0+(z1-z0)*(u*u*(3-2*u))+.10*np.exp(-(t-a)*14)
        h,w_=im.shape[:2];sc=1080/w_*zz;M=np.float32([[sc,0,540-(sc*w_*(cx) if 0 else 0)],[0,sc,0]]);M[0,2]=-(sc*w_-1080)*cx;M[1,2]=-(sc*h-1920)*cy
        im=cv2.warpAffine(im,M,(1080,1920),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE);bl=cv2.GaussianBlur(im,(0,0),1.8);im=cv2.addWeighted(im,1.55,bl,-.55,0)
        P.stdin.write(cv2.cvtColor(im,cv2.COLOR_BGR2RGB).tobytes())
    P.stdin.close();P.wait();FL.clear();rc and rc.kill();print(out,round(tot,1),flush=True)
for g in sys.argv[1:]:main(g)
