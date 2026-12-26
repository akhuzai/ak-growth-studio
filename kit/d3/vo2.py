import sys,json;sys.path.insert(0,'/home/claude/tts');sys.path.insert(0,'/home/claude/d3')
from voice import *
from scripts import S
D4=[4.284082,3.63102,3.082449,4.440816,2.272653,3.474286,3.552653,3.552653,2.429388,2.847347,3.709388,1.802449,2.925714,3.63102,3.552653,3.395918,2.925714,3.239184,3.552653,2.690612,3.970612]
D5=[4.284082,4.127347,3.709388,3.474286,3.160816,3.004082,4.205714,2.925714,4.362449,4.205714,2.586122,3.709388,3.239184,3.395918,3.866122,4.91102,3.552653,3.395918,5.067755,3.709388]
SR=44100;os_=__import__('os');os_.makedirs('vo',exist_ok=True)
for f,D,G in(('v4',D4,['turbo','boxer','v12','planet','clutch']),('v5',D5,['damper','spark','emotor','abs','pump'])):
    x,_=librosa.load(f+'.mp3',sr=SR);t=0;i=0
    for g in G:
        R=asr(S[g][0]);tm=[];o=[np.zeros(int(.1*SR),'f')];p=.1
        for tx,c in S[g][1]:
            y=x[int(t*SR):int((t+D[i])*SR)];t+=D[i];i+=1;y,_=librosa.effects.trim(y,top_db=38);d=len(y)/SR
            tm.append((round(p,3),round(d,3)));o+=[y,np.zeros(int(.28*SR),'f')];p+=d+.28
            print(g,round(d,1),hear(R,y,SR),flush=True)
        sf.write(f'vo/{g}.wav',np.concatenate(o),SR);json.dump({'t':tm,'end':p},open(f'vo/{g}.json','w'));print('==',g,round(p,1))
