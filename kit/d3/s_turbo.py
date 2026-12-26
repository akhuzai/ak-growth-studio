from parts import *
st=reset(rim=(1,.3,.06),bg=(.012,.012,.015));SC=bpy.context.scene;lights(st,(0,0,0),1.0,.75)
n=int(os.environ.get('N',24))
def wheel(nb,mt,h=.5,ri=.40,ro=.60,sweep=70,back=35,name=0):
    hub=lathe([(0,h+.08),(.07,h+.07),(.10,h),(.13,h*.7),(.22,h*.36),(.40,h*.12),(ro,.035),(ro,0),(0,0)],mt=mt,seg=64);L=[hub]
    for i in range(nb):
        R=[]
        for k in range(13):
            u=k/12;rh=.10+.02*u+(ro-.14)*u**2.2;zh=h*(1-u)**1.7+.02;rt=ri+(ro-ri)*u**2.2;zt=h*(1-u**1.35)+.02+.115*u
            a=tau*i/nb+rad(sweep)*(1-(1-u)**1.0)*(1-.35*u)-rad(back)*u*u;q=[]
            for r,z,s in((rh,zh,-1),(rt,zt,-1),(rt,zt,1),(rh,zh,1)):
                th=(.012 if r==rt else .02)*s/r;q.append((r*math.cos(a+th),r*math.sin(a+th),z))
            R.append(q)
        L.append(mk(loft(R),mt,40))
    return join(L)
hot=mat('hotm',(.13,.12,.12),1,.4);b=hot.node_tree.nodes['Principled BSDF'];nt=hot.node_tree;lw=nt.nodes.new('ShaderNodeLayerWeight');lw.inputs[0].default_value=.4;cr=nt.nodes.new('ShaderNodeValToRGB');cr.color_ramp.elements[0].color=(1,.10,.004,1);cr.color_ramp.elements[1].color=(.55,.015,0,1);nt.links.new(lw.outputs['Facing'],cr.inputs[0]);nt.links.new(cr.outputs[0],b.inputs['Emission Color'])
T=wheel(10,'hotm');C=wheel(12,'alu')
T.data.transform(Matrix.Rotation(-pi/2,4,'Y'));C.data.transform(Matrix.Rotation(pi/2,4,'Y'));T.location.x=-.62;C.location.x=.62
ax=join([cyl(.085,1.3,'chrome','X'),cyl(.05,2.5,'steel','X'),cyl(.09,.12,'brass','X',seg=6)]);ax.data.vertices
nut=cyl(.085,.12,'brass','X',seg=6);nut.location.x=1.27
def volute(sx,mt,mt2):
    x0=sx*.70;bm=bmesh.new();R1=[];R2=[]
    for k in range(41):
        t=.5+.5*k/40;a=pi*(t-.5)*2-pi/2;rv=.10+.17*t;rc=.66+rv;e=Vector((0,math.cos(a-0),math.sin(a-0)));c=Vector((x0,0,0))+e*rc
        for L,r in((R1,rv+.055),(R2,rv)):L.append([bm.verts.new(c+e*r*math.cos(b_)+Vector((r*math.sin(b_),0,0))) for b_ in [tau*j/32 for j in range(32)]])
    for L in(R1,R2):
        for A_,B_ in zip(L,L[1:]):
            for q in range(32):bm.faces.new((A_[q],A_[(q+1)%32],B_[(q+1)%32],B_[q]))
    ends=[]
    for k in(0,-1):
        for q in range(32):ends.append(bm.faces.new((R1[k][q],R1[k][(q+1)%32],R2[k][(q+1)%32],R2[k][q])))
    for f_ in ends:f_.material_index=1
    V=mk(bm,mt,60);V.data.materials.append(M[mt2])
    core=lathe([(0,-.17),(.75,-.17),(.75,.10),(.66,.10),(.52,.24),(.47,.4),(.47,.85),(0,.85)] ,seg=72,mt=mt);core.data.transform(Matrix.Rotation(sx*pi/2,4,'Y'));core.location.x=sx*.60
    W=lathe([(0,-.12),(.95,-.12),(.95,.055),(.645,.115),(.62,.15),(.50,.27),(.425,.45),(.425,2),(0,2)],seg=72);W.data.transform(Matrix.Rotation(sx*pi/2,4,'Y'));W.location.x=sx*.60
    W2=lathe([(0,-.12),(.80,-.12),(.80,.055),(.645,.115),(.62,.15),(.50,.27),(.425,.45),(.425,2),(0,2)],seg=72);W2.data.transform(Matrix.Rotation(sx*pi/2,4,'Y'));W2.location.x=sx*.60
    H=box((6,3,6),mt);H.location=(0,-1.5,0)
    cut(core,[W2,H]);section(core,mt2);bpy.data.objects.remove(W)
    return V
volute(-1,'cast','red');volute(1,'alu','blue')
ch=lathe([(.10,-.46),(.42,-.46),(.42,-.36),(.27,-.30),(.27,.30),(.42,.36),(.42,.46),(.10,.46)],mt='cast');ch.data.transform(Matrix.Rotation(pi/2,4,'Y'));H=box((6,3,6),None,at=(0,-1.5,0));H.data.materials.append(M['cast']);j=cyl(.17,.4,None,'X');j.data.materials.append(M['cast']);cut(ch,[H]);section(ch,'steel');bpy.data.objects.remove(j)
br=[ring(.087,.17,.12,'brass',48,.01,'X') for _ in(0,1)];br[0].location.x=-.25;br[1].location.x=.25
glow('ex',(1,.13,.008),2.2);glow('co',(.05,.33,1),2.0);random.seed(1);K=[]
for i in range(120):
    s=-1 if i%2 else 1;K.append((ball(.013+.012*random.random(),'ex' if s<0 else 'co',2),random.random(),s,random.random(),random.random()))
def path(s,u,a,w):
    if s>0:u=1-u
    # u:0 far volute -> 1 axial outlet
    if u<.6:
        t=1-u/.6*.5;ang=pi*(t-.5)*2-pi/2;rv=.10+.17*t;rc=.66+rv;return Vector((s*.70+(a-.5)*rv*1.2,rc*math.cos(ang)+0,rc*math.sin(ang)+(w-.5)*rv))
    k=(u-.6)/.4;ang=-pi/2+tau*.6*k+w*tau*k;r=.78*(1-k)+.27*k;return Vector((s*(.68+1.3*k**1.6),r*math.cos(ang),r*math.sin(ang)))
for f in range(-1,n+1):
    a=pi*f/n;key(T,f,rot=(a,0,0));key(C,f,rot=(a,0,0));key(ax,f,rot=(a,0,0));key(nut,f,rot=(a,0,0))
pl=bpy.data.lights.new('p','POINT');pl.color=(1,.2,.03);pl.energy=40;pl.shadow_soft_size=.3;po=bpy.data.objects.new('p',pl);SC.collection.objects.link(po);po.location=(-1.1,-.4,0)
def cb(f):
    for o,ph,s,a,w in K:
        u=(f/n+ph)%1;p=path(s,u,a,w);o.location=p;o.scale=(min(1,u*8,(1-u)*8)*(1 if p.y>-.6 else .6),)*3
b.inputs['Emission Strength'].default_value=.95
S=sys.argv[1:] or['a','b','c']
if 'a' in S:cam((-1.9,-7.4,2.0),(0,0,-.05),52);shoot('turbo_a',n,cb)
if 'b' in S:cam((-2.9,-2.9,.9),(-.72,0,.02),52,4,(-.9,-.3,0));shoot('turbo_b',n,cb)
if 'c' in S:cam((2.9,-2.9,.8),(.74,0,.02),52,4,(.9,-.3,0));shoot('turbo_c',n,cb)
