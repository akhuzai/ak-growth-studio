from parts import *
st=reset(rim=(.3,.55,1));SC=bpy.context.scene;lights(st,(0,0,0),1.15,.85)
mat('rg',(.5,.02,.012),1,.28);mat('bg',(.015,.10,.6),1,.28);glow('gr',(1,.05,.01),0);glow('gb',(.03,.2,1),0)
D=1.0;w=.2;A=[];B_=[];O=[];n=int(os.environ.get('N',30))
TT=[(24,24),(18,30),(28,20)]  # simple counts, same sum 48
Z=[1.15,.62,.09,-.44]
gs=[];items=[]
lay=[('r',16,32,1.32),('b',20,28,.98),('r',24,24,.64),('b',26,22,.30),('r',28,20,-.04),('b',30,18,-.38)]
for c,a,o,z in lay:
    sx=-1 if c=='r' else 1;m=2*D/48
    g=gear(a,a*m/2,w,'rg' if c=='r' else 'bg',bore=.12,twist=.0,mod=m,web=.05 if a>22 else 0);g.location=(sx*D,0,z)
    q=gear(o,o*m/2,w,'steel',bore=.12,mod=m,web=.05 if o>22 else 0);q.location=(0,0,z)
    # mesh phase: input tooth at angle phi0 facing the output, output gap there
    f0=0 if sx<0 else pi;f1=pi if sx<0 else 0
    items.append((g,q,a,o,f0,f1+pi/o))
    for s in(-1,1):
        h=ring(.1,.17,.05,'dark');h.location=(sx*D,0,z+s*.125)
def shaft(x,mt,top,bot,r=.12):
    s=cyl(r,top-bot,mt,bev=.015);s.location=(x,0,(top+bot)/2);return s
sr=shaft(-D,'chrome',1.62,-1.15);sb=shaft(D,'chrome',1.62,-1.15);so=shaft(0,'chrome',2.0,-.75)
cl=[]
for sx,c,gl in((-1,'rg','gr'),(1,'bg','gb')):
    L=[]
    for i in range(7):
        d=ring(.14,.50 if i%2 else .56,.035,'steel' if i%2 else c,96,.006);d.location.z=-1.0-i*.062;L.append(d)
    bk=join([ring(.13,.62,.06,'dark',96)]);bk.location.z=-1.45;L.append(bk)
    for i in range(12):
        a=tau*i/12;b=box((.05,.09,.48),'dark',at=(.595,0,0));b.data.transform(Matrix.Rotation(a,4,'Z'));b.location.z=-1.2;L.append(b)
    gg=ring(.50,.545,.40,gl,96,.004);gg.location.z=-1.19;L.append(gg)
    e_=empty();par(L,e_);e_.location=(sx*D,0,0);cl.append(e_)
for o,x in((sr,-D),(sb,D),(so,0)):
    pass
for f in range(-1,n+1):
    u=f/n;ao=-u*pi/2
    for g,q,a,o,p0,p1 in items:
        key(q,f,rot=(0,0,p1+ao));key(g,f,rot=(0,0,p0-ao*o/a))
    for e_ in cl:key(e_,f,rot=(0,0,u*tau/12*4))
g0=bpy.data.lights.new('p','POINT');go=bpy.data.objects.new('p',g0);SC.collection.objects.link(go);g0.shadow_soft_size=.3
def act(c):
    setglow('gr',es=7 if c=='r' else 0);setglow('gb',es=9 if c=='b' else 0)
    for k,on,col in(('rg',c=='r',(1,.02,.005)),('bg',c=='b',(.01,.12,1))):
        i=M[k].node_tree.nodes['Principled BSDF'].inputs;i['Emission Color'].default_value=(*col,1);i['Emission Strength'].default_value=.55 if on else .0
    g0.energy=60 if c else 0;g0.color=(1,.1,.05) if c=='r' else (.1,.3,1);go.location=((-1 if c=='r' else 1)*D,-1,-1.2)
S=sys.argv[1:] or['n','r','b','cr','cb']
CA=((-1.6,-9.6,3.0),(0,0,.22),62)
for c in 'nrb':
    if c in S:cam(*CA);act(c if c!='n' else '');shoot('dct_'+c,n)
for c in 'rb':
    if 'c'+c in S:
        s=-1 if c=='r' else 1;cam((s*1.9,-3.9,-.1),(s*.72,0,-.72),50,4,(s*.8,-.5,-.8));act(c);shoot('dct_c'+c,n)
