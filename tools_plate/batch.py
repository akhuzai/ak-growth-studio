# usage: batch.py id,id,... ; tracks, then judges on the original and on the blurred picture
import sys,time,os,numpy as np,cv2,types
from pathlib import Path
HERE=Path(os.environ.get('PL','/tmp/plate')); sys.path.insert(0,str(HERE))
import importlib.util
if 'akgs' not in sys.modules:
    pr=types.ModuleType('akgs.media.probe'); pr.ffmpeg_bin=lambda:'ffmpeg'; pr.ffprobe=None
    for m in ('akgs','akgs.media','akgs.studio'): sys.modules[m]=types.ModuleType(m); sys.modules[m].__path__=[]
    sys.modules['akgs.media.probe']=pr; mo=types.ModuleType('akgs.models'); mo.utcnow=None; sys.modules['akgs.models']=mo
sp=importlib.util.spec_from_file_location('akgs.studio.plate',HERE/'plate.py'); P=importlib.util.module_from_spec(sp); sys.modules['akgs.studio.plate']=P; sp.loader.exec_module(P)
V=os.environ.get('VID','/mnt/user-data/uploads/Movies/AK Reels/reel_%s.mp4')
det=P.Detector(HERE/'yolo-v9-t-384-license-plates-end2end.onnx',HERE/'yolo-v9-s-608-license-plates-end2end.onnx')
cv2.setNumThreads(int(os.environ.get('TH','2')))
def inside(box,d,n=9):
    cx,cy,w,h,a=box; a=np.radians(a); ix,iy=.07*(d[2]-d[0]),.16*(d[3]-d[1]); X,Y=np.meshgrid(np.linspace(d[0]+ix,d[2]-ix,n*2),np.linspace(d[1]+iy,d[3]-iy,n)); X=X-cx;Y=Y-cy
    return float(np.mean((np.abs(X*np.cos(a)+Y*np.sin(a))<=w/2)&(np.abs(-X*np.sin(a)+Y*np.cos(a))<=h/2)))
T0=time.time(); MODE=os.environ.get('MODE','both')
for i in sys.argv[1].split(','):
    if MODE=='track' and ((HERE/f'{i}.npy').exists() or (HERE/f'{i}.none').exists() or time.time()-T0>float(os.environ.get('STOP','1e9'))): continue
    src=V%i; c=cv2.VideoCapture(src); size=(int(c.get(3)),int(c.get(4))); t=time.time()
    r=P.track(Path(src),size,det)
    if r is None: print(i,'NO PLATE','s',round(time.time()-t),flush=True); (HERE/f'{i}.none').touch(); continue
    b=r['box']; np.save(HERE/f'{i}.npy',b); [np.save(HERE/f'{i}_more{j}.npy',m) for j,m in enumerate(r['more'])]; t=time.time()-t
    if MODE=='track': print(i,'n',len(b),'cuts',r['cuts'],'seen %.2f cov %.4f lost %d'%(r['seen'],r['covered'],len(r['lost'])),r['lost'][:4],'more',len(r['more']),'s',round(t),flush=True); continue
    n=len(b); cov=[]; left=[]; size_j=[]
    k=-1
    while True:
        ok,im=c.read(); k+=1
        if not ok or k>=n: break
        if k%11: continue
        x=b[k]
        if not np.isfinite(x).all(): continue
        w=x[2]
        for side in (3.2,5.0):
            for d in det.crop(im,x[0],x[1],side*w,1,.5):
                if abs((d[0]+d[2])/2-x[0])<w and abs((d[1]+d[3])/2-x[1])<w and (d[2]-d[0])>.5*w: cov.append((inside(x,d),k))
        P.hide(im,x); [P.hide(im,m[k]) for m in r['more']]
        for d in det.crop(im,x[0],x[1],3.6*w,1,.35):
            if (d[2]-d[0])>.4*w and abs((d[0]+d[2])/2-x[0])<w: left.append((round(d[4],2),k,round(inside(x,d),2)))
    cc=np.array([a for a,_ in cov]) if cov else np.array([1.]); low=sorted(cov)[:4]
    v=np.abs(np.diff(b[:,:2],axis=0)).max(1)/b[:-1,2]
    print(i,'n',n,'cuts',r['cuts'],'seen %.2f cov %.3f lost %d'%(r['seen'],r['covered'],len(r['lost'])),'more',len(r['more']),'| judged',len(cov),'full %.3f'%np.mean(cc>.97),'low',[(round(a,2),k) for a,k in low],'| after',[l for l in left if l[2]<.9][:4],len(left),'| step %.2f'%np.nanmax(v),'s',round(t),flush=True)
