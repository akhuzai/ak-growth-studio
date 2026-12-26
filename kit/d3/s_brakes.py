from parts import *
st=reset(rim=(1,.32,.1),key=(.85,.92,1),bg=(.012,.012,.014));SC=bpy.context.scene;lights(st,(0,0,0),.95,.5)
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
hot=M['steel'].copy();hot.name='hot';M['hot']=hot;hot.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.16,.16,.17,1);hot.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value=.38;nt=hot.node_tree;N=nt.nodes.new;b=nt.nodes['Principled BSDF']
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
C=lathe([(.66,.20),(.74,.17),(1.25,.17),(1.34,.13),(1.34,-.13),(1.25,-.17),(.7,-.17),(.7,-.42),(1.3,-.42),(1.5,-.3),(1.55,-.1),(1.55,.16),(1.48,.36),(1.3,.44),(.76,.42),(.66,.36)],a0,a1,40,'yellow',bev=.02)
X=[C]
for i,a in enumerate((28,50,72)):
    q=cyl(.13,.05,'yellow',bev=.012);q.location=(1.02*math.cos(rad(a)),1.02*math.sin(rad(a)),.45);X.append(q)
    q=cyl(.075,.06,'dark',bev=.01);q.location=(1.02*math.cos(rad(a)),1.02*math.sin(rad(a)),.465);X.append(q)
for a in(22,78):
    for r in(1.42,):
        q=cyl(.05,.1,'chrome',seg=6);q.location=(r*math.cos(rad(a)),r*math.sin(rad(a)),.42);X.append(q)
X.append(tube(cat([(1.5*math.cos(rad(30)),1.5*math.sin(rad(30)),.2),(1.62*math.cos(rad(40)),1.62*math.sin(rad(40)),.25),(1.62*math.cos(rad(62)),1.62*math.sin(rad(62)),.25),(1.5*math.cos(rad(72)),1.5*math.sin(rad(72)),.2)]),.022,'chrome'))
pd=lathe([(.7,.15),(1.27,.15),(1.27,.17),(.7,.17)],a0+.05,a1-.05,30,'dark');X.append(pd);cal=join(X)
root=empty();par([disc,cal],root);root.rotation_euler=(pi/2,0,0)
# sparks
glow('spk',(1,.42,.08),30);random.seed(2);K=[]
for i in range(46):
    o=ball(.007,'spk',1);o.scale=(6,1,1);K.append((o,random.random(),rad(18+random.random()*6),.72+random.random()*.55,1.2+random.random()*1.4,(random.random()-.5)*.7,random.random()*.5))
n=int(os.environ.get('N',24))
for f in range(-1,n+1):key(disc,f,rot=(0,0,-tau*(f/n)*2/NS))
def heat(h):
    b.inputs['Emission Strength'].default_value=1.5*h;hb.inputs['Emission Strength'].default_value=1.4*h
def cb(f,sp=True):
    for o,ph,a,r,v,vy,g in K:
        u=(f/n+ph)%1;p=Vector((r*math.cos(a),r*math.sin(a),0));d=Vector((math.sin(a),-math.cos(a),0))
        q=p+d*v*u*1.3;o.location=(q.x,-.16-abs(vy)*u,q.y-1.2*u*u*g*1.5)
        o.rotation_euler=(0,-math.atan2(d.y-2*u*g,d.x),0);s=(1-u)*(1.3) if sp else 1e-4;o.scale=(6*s,s,s)
S=sys.argv[1:] or['cold','hot','close']
CA=((-1.7,-7.6,.7),(.12,0,.1),62)
if 'cold' in S:cam(*CA);heat(0.02);shoot('brakes_cold',n,lambda f:cb(f,False))
if 'hot' in S:cam(*CA);heat(1);shoot('brakes_hot',n,cb)
if 'close' in S:cam((2.5,-3.0,1.5),(.4,-.05,.38),48,3.5,(.6,-.3,.5));heat(1);shoot('brakes_close',n,cb)
if 'edge' in S or len(sys.argv)<2:cam((-3.9,-2.2,.9),(-.42,0,.05),56,3.5,(-1.2,0,.2));heat(.75);shoot('brakes_edge',n,lambda f:cb(f,False))
