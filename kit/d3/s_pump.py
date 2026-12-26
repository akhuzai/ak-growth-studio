from parts import *
st=reset(rim=(1,.5,.08),bg=(.013,.012,.012));SC=bpy.context.scene;lights(st,(0,0,0),1.05,.9)
n=36;N=7;R=1.0;e=.10;Rr=.30;w=.5
P=[]
for i in range(420):
    f=tau*i/420;ps=math.atan2(math.sin((1-N)*f),R/(e*N)-math.cos((1-N)*f));P.append((R*math.cos(f)-Rr*math.cos(f+ps)-e*math.cos(N*f),-R*math.sin(f)+Rr*math.sin(f+ps)+e*math.sin(N*f)))
P=[(x*.988,y*.988) for x,y in P]
inn=extr(P,w,'steel',bev=.012);cut(inn,[cyl(.2,3),(lambda b:b)(box((.12,.5,3),None,at=(0,0,0)))]);
# outer rotor
H=[];oc=extr([(1.30*math.cos(tau*i/160),1.30*math.sin(tau*i/160)) for i in range(160)],w,'brass',bev=.012)
cav=cyl(.90,3,seg=160);rl=[]
for i in range(N):
    a=tau*i/N;c=cyl(Rr,4,seg=64);c.location=(R*math.cos(a),R*math.sin(a),0);rl.append(c)
cut(cav,rl);cut(oc,[cav])
oc.data.materials.clear();oc.data.materials.append(mat('bz',(.85,.50,.18),1,.27))
hs=lathe([(1.315,-.40),(1.62,-.40),(1.62,.27),(1.315,.27)],mt='cast',seg=128);hs.data.materials.append(M['red'])
for p in hs.data.polygons:
    if p.normal[2]>.99 and p.center[2]>.26:p.material_index=1
bl=[]
for i in range(8):
    a=tau*(i+.5)/8;c=cyl(.055,.08,'chrome',seg=6);c.location=(1.47*math.cos(a),1.47*math.sin(a),.29);bl.append(c)
back=cyl(1.6,.1,'dark',seg=96);back.location.z=-.42
# chambers: glowing oil behind the rotors, blue-gold while filling and hot gold while pushing
glow('su',(1,.36,.02),.55);glow('pr',(1,.10,.004),2.2)
def kid(a0,a1,mt):return lathe([(.62,-.30),(.93,-.30),(.93,-.27),(.62,-.27)],a0,a1,40,mt)
k1=kid(rad(20),rad(165),'su');k2=kid(rad(195),rad(340),'pr')
sh=cyl(.195,1.4,'chrome',bev=.02);sh.location.z=.2;ky=box((.11,.44,.9),'chrome',at=(0,0,.05))
par([ky],sh)
root=empty();par([inn,oc,hs,back,k1,k2,sh]+bl,root);root.rotation_euler=(pi/2,0,0)
glow('dr',(1,.30,.01),1.8);random.seed(4);K=[(ball(.02+.018*random.random(),'dr',2),random.random(),random.random(),random.random()) for _ in range(90)]
for o,*_ in K:o.parent=root
for f in range(-1,n+1):
    be=tau/N*f/n;key(oc,f,rot=(0,0,-be));key(inn,f,loc=(e,0,0),rot=(0,0,-be-be/(N-1)));key(sh,f,loc=(e,0,.2),rot=(0,0,-be*N/(N-1)))
def cb(f):
    for o,ph,a,h in K:
        # drops ride in the gaps between the rotors, half a turn with the outer rotor
        k=int(ph*N);an=tau*(k+.5)/N-tau/N*f/n+(a-.5)*.32;r=.80-.10*abs(a-.5);x=(math.cos(an));s=.55+.45*x*-1
        o.location=(r*math.cos(an)*1.0,r*math.sin(an),-.2+.4*h);s=max(0,-math.cos(an)+.35)/1.35;o.scale=(s,)*3
A=sys.argv[1:] or['a','b']
if 'a' in A:cam((-2.0,-7.4,1.7),(0,0,0),50);shoot('pump_a',n,cb)
if 'b' in A:cam((-1.9,-3.3,1.0),(-.25,-.1,.02),44,4.5,(-.4,-.25,.1));shoot('pump_b',n,cb)
