from parts import *
st=reset(rim=(.35,.55,1),key=(.9,.95,1),bg=(.012,.013,.018));SC=bpy.context.scene;lights(st,(0,.2,.4),1.35,.62);b=box((40,.1,40),mt='back');b.location=(0,-7,0);area((0,-5,-2.5),(0,-7,1.0),3,520,(1,.12,.05));area((-3.5,4.5,2.5),(0,.5,.6),2.2,500,(1,.95,.9))
n=int(os.environ.get('N',30));mode=os.environ.get('K','down')
cf=mat('carbon',(.016,.017,.019),0,.28,coat=.8);nt=cf.node_tree;ck=nt.nodes.new('ShaderNodeTexChecker');ck.inputs['Scale'].default_value=70;ck.inputs['Color1'].default_value=(.012,.013,.015,1);ck.inputs['Color2'].default_value=(.045,.047,.052,1);tc=nt.nodes.new('ShaderNodeTexCoord');nt.links.new(tc.outputs['Object'],ck.inputs[0]);nt.links.new(ck.outputs[0],nt.nodes['Principled BSDF'].inputs['Base Color'])
mat('body',(.05,.052,.058),.3,.3,coat=1)
# wing spans X; air flows along +Y -> car faces -Y... camera sees it from behind/side
def foil(ch,th,camb,N_=30):
    U=[];L=[]
    for i in range(N_+1):
        x=.5*(1-math.cos(pi*i/N_));t=5*th*(.2969*math.sqrt(x)-.126*x-.3516*x*x+.2843*x**3-.1036*x**4);c=-camb*4*x*(1-x);U.append((x*ch,(c+t)*ch));L.append((x*ch,(c-t)*ch))
    return U+L[-2:0:-1]
def wing(ch,th,cb_,span,mt):
    P=foil(ch,th,cb_);R=[]
    for k in range(25):
        x=-span/2+span*k/24;R.append([(x,y,z) for y,z in P])
    return mk(loft(R),mt,40)
SPN=2.7
w1=wing(.85,.11,.07,SPN,'carbon');w2=wing(.42,.10,.07,SPN,'carbon');Z0=1.0
fa=rad(30 if mode=='down' else 2);w1.location=(0,0,Z0);w1.rotation_euler=(rad(10 if mode=='down' else 1),0,0)
w2.location=(0,.80,Z0+(.19 if mode=='down' else .07));w2.rotation_euler=(fa,0,0)
for s in(-1,1):
    e=extr([(-.12,-.24),(1.05,-.24),(1.28,.0),(1.28,.42),(.75,.42),(-.12,.16)],.035,'carbon',bev=.006);e.data.transform(Matrix.Rotation(pi/2,4,'Z')@Matrix.Rotation(pi/2,4,'X'));e.location=(s*SPN/2,0,Z0)
    # swan neck supports hang from above
    p=tube(cat([(s*.72,.62,.18),(s*.72,.30,.45),(s*.72,-.02,.85),(s*.72,-.05,1.12),(s*.72,.15,1.22),(s*.72,.33,1.05)],10),.045,'dark',14)
    a=cyl(.03,.12,'red','X',seg=6);a.location=(s*(SPN/2+.02),.75,Z0+.1)
# rear deck of the car
pr=[(-2.6,.55),(-1.6,.42),(-.6,.26),(.2,.17),(.75,.15),(.98,.12),(1.06,.02),(1.04,-.25),(1.0,-.55),(.9,-.85),(-2.6,-.85)]
R_=[]
for k in range(33):
    x=-1.55+3.1*k/32;v=abs(x/1.55);sh=(1-v**6*.35);R_.append([(x,y-(.32*v**4 if y>.3 else 0),(z+.0 if z<0 else z*sh)-.10*v**3) for y,z in pr])
bd=mk(loft(R_),'body',28,)
lb=[]
glow('tail',(1,.012,.003),4);P=[(x,1.055-.32*abs(x/1.55)**4,-.03-.10*abs(x/1.55)**3) for x in [-1.42+2.84*i/40 for i in range(41)]];tube(P,.022,'tail',10)
for s in(-1,1):
    t=tube([(s*.2,.95,-.5),(s*.2,1.14,-.5)],.11,'dark',32);t2=ring(.10,.125,.12,'chrome',64,.004,'Y');t2.location=(s*.2,1.12,-.5)
# streamlines
glow('hi',(.04,.32,1),1.7);glow('lo',(1,.07,.003),1.9)
def sl(x,h,u):
    y=-2.4+5.2*u
    b=math.exp(-((y-.45)/.75)**2);dn=1/(1+math.exp(-(y-.75)/.22));k=math.exp(-abs(h)/.55)
    if mode=='down':
        z=Z0+h+.05-(0.16*b*k if h>0 else .20*b*k)*1.0+dn*k*(.62*(.25+max(0,y-.75)*.42))+(.0)
        if h>0:z+=.17*b*k+.10*b*k*max(0,min(1,(y)/.9))
    else:z=Z0+h+.02+.05*b*k*(1 if h>0 else -1)
    return Vector((x,y,z))
Q=[];random.seed(3)
for i in range(16):
    x=-1.22+2.44*i/15
    for h,c in((.16,'hi'),(.42,'hi'),(-.17,'lo'),(-.36,'lo')):
        Q.append((x+random.uniform(-.03,.03),h+random.uniform(-.03,.03),c if mode=='down' else 'hi',random.random()))
def seg(c):
    bm=bmesh.new();me=bpy.data.meshes.new('s');K=12;v=[[bm.verts.new((0,0,0)) for _ in range(5)] for _ in range(K)]
    for a,b in zip(v,v[1:]):
        for j in range(5):bm.faces.new((a[j],a[(j+1)%5],b[(j+1)%5],b[j]))
    bm.to_mesh(me);bm.free();o=bpy.data.objects.new('s',me);SC.collection.objects.link(o);me.materials.append(M[c]);return o
Q=[(q,seg(q[2]),seg(q[2])) for q in Q]
def cb(f):
    for (x,h,c,ph),*O in Q:
        for d,o in enumerate(O):
            u=(f/n+ph+d)/2%1 if False else ((f/n*.5+ph+d*.5)%1);co=[];ln=.17
            for k in range(12):
                s=k/11;p=sl(x,h,u-ln*(1-s)+.0);r=.010*math.sin(pi*min(1,max(0,s*.9+.05)))*(1 if 0<=u-ln*(1-s)<=1 else .02)
                for j in range(5):co+=[p.x+r*math.cos(tau*j/5),p.y,p.z+r*math.sin(tau*j/5)]
            o.data.vertices.foreach_set('co',co);o.data.update()
arrow=None
if mode=='down':
    glow('arr',(1,.02,.003),1.5);AR=[]
    for x in(-.85,0,.85):
        a=join([cyl(.035,.34,'arr',seg=20),lathe([(0,-.36),(.10,-.17),(0,-.17)],mt='arr',seg=24)]);AR.append((a,x))
def cc(f):
    cb(f)
    if mode=='down':
        for a,x in AR:u=(f/n)%1;a.location=(x,.40,Z0+.78-.10*math.sin(pi*u)**2)
S=sys.argv[1:] or['a','b']
SC.render.use_motion_blur=False
if 'a' in S:cam((3.5,5.6,2.7),(.0,.2,.55),50);shoot(f'wing_{mode}_a',2*n,cc)
if 'b' in S:cam((3.3,-4.3,1.75),(.35,.2,.98),58,5,(.9,0,1));shoot(f'wing_{mode}_b',2*n,cc)
