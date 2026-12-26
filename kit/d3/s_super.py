from parts import *
st=reset(rim=(.1,.6,1),bg=(.012,.014,.017));SC=bpy.context.scene;lights(st,(0,0,.1),1.2,.95)
n=int(os.environ.get('N',30));H=2.1;rp=.5;am=.185;PH=pi/3
def prof(k):return [((rp+am*math.cos(3*t))*math.cos(t),(rp+am*math.cos(3*t))*math.sin(t)) for t in [tau*i/144 for i in range(144)]]
rA=extr(prof(0),H,'alu',twist=rad(110),layers=40,smooth=50);rB=extr(prof(0),H,'alu',twist=-rad(110),layers=40,smooth=50)
rA.data.materials[0]=mat('coat',(.62,.64,.66),1,.24);rB.data.materials[0]=M['coat']
sA=cyl(.11,3.1,'chrome',bev=.01);sB=cyl(.11,2.5,'chrome',bev=.01);sA.location=(-rp,0,.25);sB.location=(rp,0,0)
gA=gear(30,rp,.16,'brass',bore=.1);gB=gear(30,rp,.16,'brass',bore=.1);gA.location=(-rp,0,H/2+.20);gB.location=(rp,0,H/2+.20)
# case: back half, cut on y=0
ca=box((2.35,.98,H+.1),'cast',at=(0,.49,0))
K=[]
for s in(-1,1):
    c=cyl(rp+am+.012,H+.012,seg=96);c.location=(s*rp,0,0);K.append(c)
cut(ca,K);section(ca,'red')
for z in(-1,1):
    pl=box((2.35,1.0,.05),'dark',at=(0,.5,z*(H/2+.075)),bev=.008)
fn=[]
for i in range(9):
    b=box((.03,.12,H*.9),'cast',at=(-1.0+.25*i,1.03,0));fn.append(b)
for s in(-1,1):
    for z in(-.85,-.3,.3,.85):
        c=cyl(.045,.05,'chrome','Y',seg=6);c.location=(s*1.10,-.02,z);fn.append(c)
pu=lathe([(.1,-.11),(.36,-.11),(.36,-.085),(.32,-.07),(.35,-.055),(.32,-.04),(.35,-.025),(.32,-.01),(.35,.005),(.32,.02),(.35,.035),(.32,.05),(.35,.065),(.36,.085),(.36,.11),(.1,.11)],mt='dark',seg=96)
L=[pu]
for i in range(5):
    a=tau*i/5;c=cyl(.03,.25,'chrome',seg=6);c.location=(.22*math.cos(a),.22*math.sin(a),0);L.append(c)
pu=join(L);pu.location=(-rp,0,H/2+.62)
# belt loop to a big pulley far behind
C2=Vector((1.5,2.2));C1=Vector((-rp,0));r1=.365;r2=.6;d=(C2-C1);ang=math.atan2(d.y,d.x);be=math.asin((r2-r1)/d.length);P=[]
for i in range(25):
    a=ang+pi/2+be+(pi-2*be)*i/24;P.append((C1.x+r1*math.cos(a),C1.y+r1*math.sin(a)))
for i in range(25):
    a=ang-pi/2-be+(pi+2*be)*i/24;P.append((C2.x+r2*math.cos(a),C2.y+r2*math.sin(a)))
P2=[];ctr=(C1+C2)/2
m_=len(P)
for i in range(m_):
    p=Vector(P[i]);t=(Vector(P[(i+1)%m_])-Vector(P[i-1])).normalized();P2.append(tuple(p+Vector((t.y,-t.x))*.03))
bm=bmesh.new();vs=[]
for (x,y),(x2,y2) in zip(P,P2):vs.append([bm.verts.new(q) for q in((x,y,-.075),(x2,y2,-.075),(x2,y2,.075),(x,y,.075))])
for i in range(m_):
    a,b=vs[i],vs[(i+1)%m_]
    for j in range(4):bm.faces.new((a[j],b[j],b[(j+1)%4],a[(j+1)%4]))
bt=mk(bm,'rubber',30);bt.location.z=H/2+.62
p2=ring(.1,.6,.2,'dark');p2.location=(C2.x,C2.y,H/2+.62)
glow('air',(.10,.5,1),3.2);random.seed(5);A=[]
for i in range(110):
    A.append((ball(.016+.012*random.random(),'air',2),random.random(),random.choice((-1,1)),random.random(),random.random()))
# air: comes in from above-front, is carried round the outside of each rotor, leaves at the bottom front
def path(s,u,a,b):
    R_=rp+am*.55+.10*(a-.5)
    if u<.28:
        k=u/.28;return Vector((s*(.15+.35*a)*(1-k)+s*rp*k*1.0,-1.5+1.5*k-.62*k,(1.9*(1-k)+.55*k)+(b-.5)*.5))
    if u<.72:
        k=(u-.28)/.44;an=-pi/2+s*(-1 if s<0 else 1)*0;t=-pi/2+(pi*.62)*k*1.0;return Vector((s*(rp+ (R_)*math.cos(t)*1.0),-abs(R_*math.sin(t))*1.0-.06,.55-1.0*k+(b-.5)*.5))
    k=(u-.72)/.28;t=-pi/2+pi*.62;x0=s*(rp+R_*math.cos(t));return Vector((x0*(1-k)+s*.2*k,-.06-abs(R_*math.sin(t))-.9*k,-.45-1.5*k+(b-.5)*.5*(1-k)))
for f in range(-1,n+1):
    u=f/n;a=tau/3*u;key(rA,f,rot=(0,0,a));key(rB,f,rot=(0,0,pi+pi/3-pi/3*0-a+0));key(sA,f,rot=(0,0,a));key(gA,f,rot=(0,0,a));key(gB,f,rot=(0,0,pi+pi/30-a));key(pu,f,rot=(0,0,tau/5*u*2))
    for o,ph,s,q,w in A:
        v=(u+ph)%1;o.location=path(s,v,q,w)
def cb(f):
    u=f/n
    for o,ph,s,q,w in A:
        v=(u+ph)%1;o.location=path(s,v,q,w);o.scale=(min(1,v*8,(1-v)*8),)*3
S=sys.argv[1:] or['a','b','c']
if 'a' in S:cam((-2.0,-7.6,2.4),(.0,0,.22),55);shoot('super_a',n,cb)
if 'c' in S:cam((-2.4,-3.6,3.3),(-.1,.25,1.35),50,5,(-.4,-.2,1.6));shoot('super_c',n,cb)
if 'b' in S:cam((1.1,-3.0,.5),(.0,0,.1),46,4,(0,-.4,.1));shoot('super_b',n,cb)
