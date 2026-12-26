from parts import *
st=reset(rim=(.25,.5,1),key=(.85,.92,1),bg=(.012,.012,.014));SC=bpy.context.scene;lights(st,(0,0,0),.95,.85)
NS=12
def face(z,t):
    P=[(.62,z-t/2),(1.29,z-t/2),(1.3,z-t/2+.01),(1.3,z+t/2-.01),(1.29,z+t/2),(.62,z+t/2)];o=lathe(P,seg=144,mt='steel')
    H=[]
    for i in range(NS):
        for j,(r,a) in enumerate(((.74,0),(.86,.24),(.98,.48),(1.1,.72),(1.2,.95),(1.18,.35),(.8,.7))):
            an=tau*(i+a)/NS;c=cyl(.028,t*3,seg=14);c.location=(r*math.cos(an),r*math.sin(an),z);H.append(c)
    c=join(H);return cut(o,[c])
F=[face(.11,.07),face(-.11,.07)]
vn=[]
for i in range(48):
    a=tau*i/48;b=box((.58,.03,.16),'dark',at=(.95,0,0));b.data.transform(Matrix.Rotation(a,4,'Z')@Matrix.Translation((.95,0,0))@Matrix.Rotation(.35,4,'Z')@Matrix.Translation((-.95,0,0)));vn.append(b)
V=join(vn)
bell=lathe([(.2,.30),(.52,.30),(.56,.27),(.58,.16),(.66,.15),(.66,.08),(.52,.08),(.50,.22),(.2,.22)],mt='black',seg=96)
bt=[bell]
for i in range(NS):
    a=tau*i/NS;c=cyl(.03,.05,'chrome',seg=6);c.location=(.62*math.cos(a),.62*math.sin(a),.165);bt.append(c)
for i in range(6):
    a=tau*i/6;c=cyl(.035,.4,'chrome',seg=20);c.location=(.34*math.cos(a),.34*math.sin(a),.42);bt.append(c)
bt.append(lathe([(0,.2),(.19,.2),(.19,.46),(.15,.5),(0,.5)],mt='steel'));bl=join(bt)
# glow: emission by radius on both faces
hot=M['steel'].copy();hot.name='hot';M['hot']=hot;hot.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.42,.42,.44,1);hot.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value=.38;nt=hot.node_tree;N=nt.nodes.new;b=nt.nodes['Principled BSDF']
tc=N('ShaderNodeTexCoord');vl=N('ShaderNodeVectorMath');vl.operation='LENGTH';sx=N('ShaderNodeVectorMath');sx.operation='MULTIPLY';sx.inputs[1].default_value=(1,1,0)
nt.links.new(tc.outputs['Object'],sx.inputs[0]);nt.links.new(sx.outputs[0],vl.inputs[0]);cr=N('ShaderNodeValToRGB');e=cr.color_ramp.elements
e[0].position=.50;e[0].color=(0,0,0,1);e[1].position=.985;e[1].color=(.55,.03,.0,1)
for p,c in((.56,(.25,.008,0,1)),(.66,(1,.055,.0,1)),(.76,(1,.13,.004,1)),(.88,(1,.07,.001,1))):
    q=e.new(p);q.color=c
dv=N('ShaderNodeMath');dv.operation='DIVIDE';dv.inputs[1].default_value=1.32;nt.links.new(vl.outputs['Value'],dv.inputs[0]);nt.links.new(dv.outputs[0],cr.inputs[0]);nt.links.new(cr.outputs[0],b.inputs['Emission Color'])
for f in F:f.data.materials[0]=hot
hv=M['dark'].copy();M['hv']=hv;V.data.materials[0]=hv;hb=hv.node_tree.nodes['Principled BSDF'];hb.inputs['Emission Color'].default_value=(1,.09,.004,1)
disc=empty();par(F+[V,bl],disc)
# caliper
a0,a1=rad(18),rad(82)
C=lathe([(.66,.20),(.74,.17),(1.25,.17),(1.34,.13),(1.34,-.13),(1.25,-.17),(.7,-.17),(.7,-.42),(1.3,-.42),(1.5,-.3),(1.55,-.1),(1.55,.16),(1.48,.36),(1.3,.44),(.76,.42),(.66,.36)],a0,a1,40,'blue',bev=.02)
X=[C]
for i,a in enumerate((28,50,72)):
    q=cyl(.13,.05,'blue',bev=.012);q.location=(1.02*math.cos(rad(a)),1.02*math.sin(rad(a)),.45);X.append(q)
    q=cyl(.075,.06,'dark',bev=.01);q.location=(1.02*math.cos(rad(a)),1.02*math.sin(rad(a)),.465);X.append(q)
for a in(22,78):
    for r in(1.42,):
        q=cyl(.05,.1,'chrome',seg=6);q.location=(r*math.cos(rad(a)),r*math.sin(rad(a)),.42);X.append(q)
X.append(tube(cat([(1.5*math.cos(rad(30)),1.5*math.sin(rad(30)),.2),(1.62*math.cos(rad(40)),1.62*math.sin(rad(40)),.25),(1.62*math.cos(rad(62)),1.62*math.sin(rad(62)),.25),(1.5*math.cos(rad(72)),1.5*math.sin(rad(72)),.2)]),.022,'chrome'))
glow('pad',(1,.05,.01),0);pd=lathe([(.7,.15),(1.27,.15),(1.27,.17),(.7,.17)],a0+.05,a1-.05,30,'pad');X.append(pd);cal=join(X)
root=empty();par([disc,cal],root);root.rotation_euler=(pi/2,0,0)

tr=gear(48,.47,.10,'chrome',bore=.36,mod=.021);tr.location.z=.36;tr.parent=disc
sn=[cyl(.075,.5,'black',seg=40),ring(.075,.10,.08,'brass',40,.01)];sn[1].location.z=.12
s=join(sn);s.data.transform(Matrix.Rotation(pi/2,4,'Y')@Matrix.Rotation(0,4,'X'));A_=rad(205);s.rotation_euler=(0,0,A_);s.location=(.79*math.cos(A_),.79*math.sin(A_),.36)
glow('led',(.05,1,.35),0);ld=ring(.076,.09,.05,'led',40,.004);ld.data.transform(Matrix.Rotation(pi/2,4,'Y'));ld.rotation_euler=(0,0,A_);ld.location=(.60*math.cos(A_),.60*math.sin(A_),.36)
c=cat([(1.0*math.cos(A_),1.0*math.sin(A_),.36),(1.35*math.cos(A_),1.35*math.sin(A_),.40),(-1.55,-1.0,.42),(-1.5,-1.9,.35),(-1.2,-2.8,.3)],10);w=tube(c,.032,'black',12)
glow('line',(1,.12,.01),0);ln=tube(cat([(1.35,1.1,.30),(1.75,1.35,.35),(1.95,.6,.4),(1.8,-.8,.35),(1.7,-2.4,.3)],12),.04,'line',12);par([s,ld,w,ln],root)
b.inputs['Emission Strength'].default_value=0;hb.inputs['Emission Strength'].default_value=0
n=int(os.environ.get('N',32))
for f in range(-1,n+1):key(disc,f,rot=(0,0,-tau*(f/n)*2/NS))
def cb(f,pulse=True):
    p=(1 if (f*4//n)%2==0 else 0) if pulse else 0;setglow('pad',es=5*p);setglow('line',es=3.2*p+.12);setglow('led',es=9 if f%4<2 else .4)
S=sys.argv[1:] or['a','b','c']
if 'a' in S:cam((-1.7,-7.8,.7),(.12,0,.0),58);shoot('abs_a',n,cb)
if 'b' in S:cam((-2.1,-2.9,.35),(-.42,-.2,-.12),50,4,(-.5,-.35,-.2));shoot('abs_b',n,cb)
if 'c' in S:cam((2.5,-3.2,1.5),(.5,-.05,.42),48,4,(.6,-.3,.5));shoot('abs_c',n,cb)
