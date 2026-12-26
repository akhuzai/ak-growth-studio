from parts import *
st=reset(rim=(.2,.45,1));SC=bpy.context.scene;lights(st,(0,0,2.0),1.25)
BZ=2.42;r=.45;Lr=1.5
def pz(th):return r*math.cos(th)+math.sqrt(Lr*Lr-(r*math.sin(th))**2)
blk=box((2.1,.8,1.47),'cast',at=(0,.4,.95+.735));cut(blk,[cyl(.5,6),lathe([(.6,1.35),(.8,1.35),(.8,2.28),(.6,2.28)])]);section(blk,'red')
port=lambda s:tube(cat([(s*.24,0,2.5),(s*.24,0,2.75),(s*.36,0,2.95),(s*.7,0,3.03),(s*1.3,0,3.05)],10),.155,seg=24)
hd=box((2.1,.8,.82),'cast',at=(0,.4,2.45+.41))
wj=[]
for x,z,q in((-.62,2.66,.09),(.62,2.66,.09),(-.87,2.7,.07),(.87,2.7,.07)):
    c=cyl(q,3,axis='Y',seg=32);c.location=(x,0,z);wj.append(c)
cut(hd,[lathe([(0,2.3),(.5,2.3),(.5,2.45),(.42,2.54),(0,2.62)]),port(-1),port(1)]+wj);section(hd,'red')
gk=box((2.1,.8,.03),'brass',at=(0,.4,2.435));cut(gk,[cyl(.52,9)])
P=piston();R=rod()
W=[];
for s in(-1,1):
    w=web();w.location.y=s*.2;W.append(w);j=cyl(.17,.8,'chrome','Y',bev=.01);j.location.y=s*.62;W.append(j)
cp=cyl(.195,.3,'chrome','Y');cp.location.z=r;W.append(cp);CK=join(W)
V=[];C=[];SP=[];B=[]
for s in(-1,1):
    v=valve(Ln=1.2);v.location=(s*.24,0,2.555);V.append(v)
    q=spring(.1,.36,5.5,.017,'steel');q.location=(s*.24,0,3.29);SP.append(q)
    b=lathe([(0,0),(.135,0),(.145,.01),(.145,.10),(.135,.11),(0,.11)],mt='steel');b.location=(s*.24,0,3.655);B.append(b)
    c=join([camlobe(),cyl(.075,1.3,'dark','Y')]);c.location=(s*.24,0,3.765+.13);C.append(c)
    g=ring(.036,.065,.3,'brass');g.location=(s*.24,0,3.2);
sp=join([lathe([(0,2.52),(.05,2.52),(.05,2.75),(0,2.75)],mt='dark'),lathe([(0,2.75),(.085,2.75),(.085,2.9),(0,2.9)],seg=6,mt='steel'),lathe([(0,2.9),(.055,2.9),(.05,3.4),(.03,3.42),(0,3.42)],mt='white'),lathe([(0,3.42),(.03,3.42),(.03,3.5),(0,3.5)],mt='steel')])
# fire volume
fd=cyl(.485,1,None);fm=bpy.data.materials.new('fire');fm.use_nodes=True;nt=fm.node_tree;nt.nodes.clear();N=nt.nodes.new
em=N('ShaderNodeEmission');out=N('ShaderNodeOutputMaterial');ab=N('ShaderNodeVolumeAbsorption');ab.inputs[0].default_value=(.02,0,0,1);ad=N('ShaderNodeAddShader');nt.links.new(em.outputs[0],ad.inputs[0]);nt.links.new(ab.outputs[0],ad.inputs[1]);nt.links.new(ad.outputs[0],out.inputs['Volume'])
geo=N('ShaderNodeNewGeometry');mp=N('ShaderNodeMapping');nz=N('ShaderNodeTexNoise');nz.inputs['Scale'].default_value=3.4;nz.inputs['Detail'].default_value=3;nz.inputs['Distortion'].default_value=1.2
rp=N('ShaderNodeValToRGB');rp.color_ramp.elements[0].position=.40;rp.color_ramp.elements[0].color=(1,.05,.0,1);rp.color_ramp.elements[1].position=.68;rp.color_ramp.elements[1].color=(1,.33,.02,1)
mr=N('ShaderNodeMapRange');mr.inputs[1].default_value=.47;mr.inputs[2].default_value=.66;mr.inputs[4].default_value=2.2;mu=N('ShaderNodeMath');mu.operation='MULTIPLY'
nt.links.new(geo.outputs['Position'],mp.inputs[0]);nt.links.new(mp.outputs[0],nz.inputs['Vector']);nt.links.new(nz.outputs[0],rp.inputs[0]);nt.links.new(rp.outputs[0],em.inputs[0]);nt.links.new(nz.outputs[0],mr.inputs[0]);nt.links.new(mr.outputs[0],mu.inputs[0]);nt.links.new(mu.outputs[0],em.inputs[1])
fd.data.materials.append(fm);fl=bpy.data.lights.new('f','POINT');fl.color=(1,.24,.03);fl.shadow_soft_size=.2;fo=bpy.data.objects.new('f',fl);SC.collection.objects.link(fo)
sk=ball(.035,None);sk.data.materials.append(glow('spark',(.6,.8,1),0));sk.location=(0,0,2.49)
glow('air',(.12,.5,1),2.6);glow('exh',(1,.35,.1),.9);random.seed(4)
A=[]
for i in range(110):
    b=ball(.017+random.random()*.012,'air',2);A.append((b,random.random(),random.random()**.5*.44,random.random()*tau,random.random(),cat([(-1.25,(random.random()-.5)*.1,3.05+(random.random()-.5)*.16),(-.7,(random.random()-.5)*.1,3.03+(random.random()-.5)*.16),(-.36,0,2.93),(-.24+(random.random()-.5)*.24,-.02,2.7),(-.24+(random.random()-.5)*.34,(random.random()-.5)*.3,2.42)],8)))
E_=[]
for i in range(90):
    b=ball(.02+random.random()*.016,'exh',2);E_.append((b,random.random(),random.random()**.5*.44,random.random()*tau,random.random(),cat([(.24+(random.random()-.5)*.34,(random.random()-.5)*.3,2.45),(.24+(random.random()-.5)*.2,-.02,2.7),(.36,0,2.93),(.7,(random.random()-.5)*.1,3.03+(random.random()-.5)*.16),(1.3,0,3.05+(random.random()-.5)*.16)],8)))
NF=96
def along(p,u):
    x=max(0,min(.9999,u))*(len(p)-1);i=int(x);return p[i].lerp(p[i+1],x-i)
def crown(th):return pz(th)+.33
for f in range(-1,NF+1):
    d=720*f/NF;th=rad(d);z=pz(th);key(CK,f,rot=(0,th,0));key(P,f,loc=(0,0,z))
    key(R,f,loc=(0,0,z),rot=(0,-math.asin(r*math.sin(th)/Lr),0))
    for i,pk in((0,100),(1,620)):
        ca=((d-pk)/2);l=lift(ca);key(C[i],f,rot=(0,rad(ca),0));key(V[i],f,loc=((-1,1)[i]*.24,0,2.555-l));key(B[i],f,loc=((-1,1)[i]*.24,0,3.655-l));key(SP[i],f,sc=(1,1,(.36-l)/.36))
    zc=crown(th);dd=d%720
    for b,ph,rr,an,h,path in A:
        t0=20+ph*150;x,y=rr*math.cos(an+dd*.004),rr*math.sin(an+dd*.004);cy=Vector((x,y,zc+.02+h*(2.44-zc)*.95))
        if 0<=d<=720 and dd<366:
            u=(dd-t0)/55;p=along(path,u) if u<1 else path[-1].lerp(cy,min(1,(u-1)/.8));s=0 if u<0 else min(1,u*8)
            s*=1 if dd<358 else 0
        else:p=cy;s=0
        key(b,f,loc=p,sc=max(s,1e-4))
    for b,ph,rr,an,h,path in E_:
        cy=Vector((rr*math.cos(an),rr*math.sin(an),zc+.02+h*(2.44-zc)*.95));t0=560+ph*110;u=(dd-t0)/45
        if dd<505:s=0;p=cy
        else:p=cy.lerp(path[0],min(1,max(0,(u+.6)/.6))) if u<0 else along(path,u);s=min(1,(dd-505)/40)*(1 if u<1 else 0)
        key(b,f,loc=p,sc=max(s,1e-4))
def cb(f):
    d=720*f/NF;th=rad(d);zc=crown(th);top=2.6;x=d-358;a=0 if x<0 or x>215 else min(1,(x+4)/14)*math.exp(-max(0,x-30)/75)
    fd.scale=(1,1,max(.02,top-zc));fd.location=(0,0,(top+zc)/2);fd.hide_render=a<.01;mu.inputs[1].default_value=11*a;ab.inputs[1].default_value=5*min(1,a*1.6);mp.inputs['Location'].default_value=(0,d*.006,d*.011)
    fl.energy=30*a;fo.location=(0,-.05,(top+zc)/2);setglow('spark',es=160 if 340<=d<=362 else 0);sk.scale=(1.6,)*3 if 340<=d<=362 else (.01,)*3
S=sys.argv[1:] or['a','b']
if 'a' in S:cam((-2.3,-8.6,3.0),(0,0,1.78),62);shoot('engine_a',NF,cb)
if 'b' in S:cam((1.5,-4.6,3.1),(0,0,2.42),66,4,(0,-.3,2.4));shoot('engine_b',NF,cb)
