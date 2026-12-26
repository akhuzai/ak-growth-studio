from parts import *
st=reset(rim=(1,.12,.06),key=(1,.95,.9),bg=(.014,.011,.012));SC=bpy.context.scene;lights(st,(0,.9,.6),1.05,.7)
n=int(os.environ.get('N',40));SP=.62;L_=.17
glow('gap',(1,.03,.005),0)
V=[];C=[];S_=[];B=[];G=[]
cs=[]
for i in range(6):
    y=i*SP
    v=valve(Ln=1.3,R=.24);v.location=(0,y,-.35);V.append(v)
    q=spring(.135,.5,6,.024,'steel');q.location=(0,y,.36);S_.append(q)
    s0=ring(.05,.19,.03,'dark');s0.location=(0,y,.345)
    b=lathe([(0,0),(.18,0),(.2,.015),(.2,.13),(.185,.145),(0,.145)],mt='steel');b.location=(0,y,.86);B.append(b)
    c=camlobe(.17,L_,.2,'chrome');c.data.transform(Matrix.Rotation(rad(-60*[0,3,1,4,2,5][i]),4,'Y'));c.location.y=y;cs.append(c)
    g=ring(.045,.08,.34,'brass');g.location=(0,y,.17)
    r=ring(.255,.33,.09,'brass');r.location=(0,y,-.28)
sh=cyl(.10,6*SP+.9,'dark','Y',bev=.01);sh.location.y=2.5*SP;cs.append(sh);ZC=1.005+.17
CM=join(cs);CM.location.z=ZC
hd=box((.62,6*SP+.1,.33),'dark',bev=.02,at=(0,2.5*SP,.165));K=[]
for i in range(6):
    c=cyl(.079,2);c.location=(0,i*SP,.2);K.append(c)
cut(hd,K)
# cut the head in half so the ports show: thin plate only, valve seats float in a lower plate
lo=box((.74,6*SP+.12,.07),'dark',at=(0,2.5*SP,-.255));K=[]
for i in range(6):
    c=cyl(.30,2);c.location=(0,i*SP,-.2);K.append(c)
cut(lo,K)
PS=[]
for i in range(6):
    p=piston(.5);p.scale=(.58,)*3;p.location=(0,i*SP,-1.5);PS.append(p)
mode=os.environ.get('K','ok');OFF=[-60*k for k in[0,3,1,4,2,5]]
for f in range(-1,n+1):
    a=360*f/n;key(CM,f,rot=(0,rad(a),0))
    for i in range(6):
        d=a+OFF[i];l=lift(d,L_)
        if mode=='float':
            dd=(d+180)%360-180
            l=L_*1.25*math.cos(rad(max(-90,min(90,(dd-28)*1.0))))**1.3 if -60<dd<118 else 0
            l=max(l,lift(d,L_))
        y=i*SP;key(V[i],f,loc=(0,y,-.35-l));key(B[i],f,loc=(0,y,.86-l));key(S_[i],f,sc=(1,1,(.5-l)/.5))
        z=-1.02-.30*(1-math.cos(rad(2*(a+OFF[i])+(40 if mode=='float' else 180))))
        key(PS[i],f,loc=(0,y,z))
def redrim(on):
    pass
S=sys.argv[1:] or['a','b']
if mode=='float':
    for i in range(6):
        pass
    vm=M['chrome'].copy();b=vm.node_tree.nodes['Principled BSDF'];b.inputs['Emission Color'].default_value=(1,.03,.004,1);b.inputs['Emission Strength'].default_value=.9;b.inputs['Base Color'].default_value=(.5,.1,.08,1)
    for v in V:v.data.materials[0]=vm
if 'a' in S:cam((-3.5,-4.7,1.7),(-.05,.62,-.12),52,4.5,(0,.1,.5));shoot(f'valves_{mode}_a',n)
if 'b' in S:cam((-2.0,-2.1,.55 if mode=='ok' else -.3),(.0,.12,.32 if mode=='ok' else -.25),42,4,(0,-.1,.3 if mode=='ok' else -.4));shoot(f'valves_{mode}_b',n)
