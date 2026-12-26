import sys,json;sys.path.insert(0,'/home/claude/tts');sys.path.insert(0,'/home/claude/d3')
from voice import *
from scripts import S
D1=[4.284082,4.04898,3.63102,2.690612,3.970612,5.067755,2.847347,3.552653,3.787755,4.284082,3.160816,3.474286,2.507755,3.787755,4.832653,2.586122,3.63102,3.866122]
D2=[2.925714,3.63102,3.63102,3.474286,4.04898,1.959184,5.407347,1.410612,4.205714,3.970612,3.552653,1.802449,3.552653,2.76898,3.474286,2.847347,2.690612,3.709388]
D3=[4.127347,5.146122,4.127347,3.970612,3.160816,3.395918,4.362449,5.642449,5.485714,3.63102,4.440816,2.690612,4.04898,3.552653,4.91102,3.317551,3.552653,3.709388,4.04898,4.362449]
SR=44100;os_=__import__('os');os_.makedirs('vo',exist_ok=True)
for f,D,G in(('v1',D1,['engine','brakes','rotary']),('v2',D2,['dct','v8','wing']),('v3',D3,['valves','diff','tyre','super'])):
    x,_=librosa.load(f+'.mp3',sr=SR);t=0;i=0
    for g in G:
        R=asr(S[g][0]);tm=[];o=[np.zeros(int(.1*SR),'f')];p=.1
        for tx,c in S[g][1]:
            y=x[int(t*SR):int((t+D[i])*SR)];t+=D[i];i+=1;y,_=librosa.effects.trim(y,top_db=38);d=len(y)/SR
            tm.append((round(p,3),round(d,3)));o+=[y,np.zeros(int(.28*SR),'f')];p+=d+.28
            print(g,round(d,1),hear(R,y,SR),flush=True)
        sf.write(f'vo/{g}.wav',np.concatenate(o),SR);json.dump({'t':tm,'end':p},open(f'vo/{g}.json','w'));print('==',g,round(p,1))
