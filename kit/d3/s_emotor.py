from parts import *
st=reset(rim=(.1,.75,1),bg=(.010,.013,.016));SC=bpy.context.scene;lights(st,(0,0,0),1.15,.8)
n=36;NS=12;H=1.0
mat('cu',(.95,.42,.18),1,.24);mat('lam',(.30,.31,.33),1,.45)
P=[]
for i in range(NS):
    p=tau/NS;a=p*i
    for da,r in((-.42,1.12),(-.17,1.12),(-.17,.80),(-.36,.74),(-.36,.70),(0,.695),(.36,.70),(.36,.74),(.17,.80),(.17,1.12),(.42,1.12)):P.append((r*math.cos(a+da*p*(1.12/r if abs(da)==.17 else 1)),r*math.sin(a+da*p*(1.12/r if abs(da)==.17 else 1))))
sl=cyl(1.36,H,None,seg=128);sl.data.materials.append(M['lam']);cut(sl,[extr(P,H*3)])
hs=lathe([(1.36,-.62),(1.50,-.62),(1.50,.62),(1.36,.62)],mt='alu',seg=128)
fn=[]
for i in range(36):
    b=box((.09,.035,1.2),'alu',at=(1.54,0,0));b.data.transform(Matrix.Rotation(tau*i/36,4,'Z'));fn.append(b)
hf=join([hs]+fn)
CO=[]
for i in range(NS):
    L=[]
    for q in range(6):
        for l in range(2):
            x=.83+.048*q;wd=.115+.028*l;z=H/2+.05+.03*l;R=.021
            T=cat([(x,-wd,-z+.05),(x,-wd,0),(x,-wd,z-.05),(x,-wd*.5,z+.03),(x,wd*.5,z+.03),(x,wd,z-.05),(x,wd,0),(x,wd,-z+.05),(x,wd*.5,-z-.03),(x,-wd*.5,-z-.03),(x,-wd,-z+.05)],4)
            L.append(tube(T,R,'cu',8))
    o=join(L);m=M['cu'].copy();o.data.materials.clear();o.data.materials.append(m);b=m.node_tree.nodes['Principled BSDF'];o.rotation_euler=(0,0,tau*i/NS);CO.append((o,b))
rt=[cyl(.60,H*.98,'steel',seg=128)]
rt=cut(rt[0],[ (lambda c:(setattr(c,'location',(.36*math.cos(tau*i/8),.36*math.sin(tau*i/8),0)),c)[1])(cyl(.085,4,seg=24)) for i in range(8)]);L=[rt]
for i in range(8):
    a0=tau*i/8+.05;L.append(lathe([(.60,-.48),(.665,-.48),(.665,.48),(.60,.48)],a0,a0+tau/8-.10,16,'red' if i%2 else 'blue'))
L.append(cyl(.16,2.3,'chrome',bev=.02));k=box((.05,.09,.35),'dark',at=(.15,0,.95));L.append(k);R_=join(L);
root=empty();par([sl,hf,R_]+[o for o,_ in CO],root);root.rotation_euler=(pi/2,0,0)
for f in range(-1,n+1):key(R_,f,rot=(0,0,tau/4*f/n))
def cb(f):
    th=tau/4*f/n
    for i,(o,b) in enumerate(CO):
        s=math.cos(4*(tau*i/NS-th)-.9)      # field a little ahead of the rotor
        c=(1,.05,.01) if s>0 else (.03,.16,1);b.inputs['Emission Color'].default_value=(*c,1);b.inputs['Emission Strength'].default_value=1.5*max(0,abs(s)-.15)
A=sys.argv[1:] or['a','b']
if 'a' in A:cam((-2.5,-7.6,2.0),(0,0,0),50);shoot('emotor_a',n,cb)
if 'b' in A:cam((1.5,-3.3,1.6),(.1,-.3,.12),44,4.5,(.2,-.55,.3));shoot('emotor_b',n,cb)
