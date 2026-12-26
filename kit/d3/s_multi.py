from parts import *
which=os.environ.get('K','v12');BX=which=='boxer';
st=reset(rim=(1,.12,.05) if BX else (.35,.45,1));SC=bpy.context.scene;lights(st,(0,1.6,.3 if BX else 1.1),1.5,.9)
r=.45;Lr=1.5;n=int(os.environ.get('N',48));SP=.62 if BX else 1.12
TH={'v12':[0,120,240,240,120,0],'boxer':[0,180,120,300,240,60]}[which]
mat('pin',(.9,.9,.92),1,.12);P0=piston();R0=rod()
W=[]
for i,t in enumerate(TH):
    y=i*SP;M_=Matrix.Rotation(rad(t),4,'Y')
    for s in(-1,1):
        w=web(r,.07 if BX else .13);w.data.transform(M_);w.location.y=y+s*(.17 if BX else .27);W.append(w)
    c=cyl(.195,.28 if BX else .44,'pin','Y');c.data.transform(M_@Matrix.Translation((0,0,r)));c.location.y=y;W.append(c)
    j=cyl(.21,SP-(.34 if BX else .54),'chrome','Y',bev=.01);j.location.y=y+SP/2;W.append(j)
j=cyl(.17,.5,'chrome','Y',bev=.015);j.location.y=-.55;W.append(j)
pu=lathe([(.1,-.09),(.42,-.09),(.42,-.05),(.36,-.03),(.42,-.01),(.36,.01),(.42,.03),(.36,.05),(.42,.07),(.42,.1),(.1,.1)],mt='dark');pu.data.transform(Matrix.Rotation(pi/2,4,'X'));pu.location.y=-.62
CK=join(W);P0.hide_render=R0.hide_render=True
def dup(o):
    q=o.copy();SC.collection.objects.link(q);q.hide_render=False;return q
cy=[]
for i,t in enumerate(TH):
    for b,ba in ([(0,-90)] if i%2==0 else [(1,90)]) if BX else ((0,-30),(1,30)):
        p=dup(P0);q=dup(R0);e_=empty();e_.rotation_euler=(0,rad(ba),0);e_.location=(0,i*SP+(0 if BX else (-.1 if b==0 else .1)),0);p.parent=e_;q.parent=e_
        gm=glow(f'x{i}{b}',(1,.2,.01),0);d=ball(.40,f'x{i}{b}',3);d.scale=(1,1,.32);d.parent=e_
        g=lathe([(.505,1.25),(.53,1.25),(.53,2.36),(.505,2.36)],mt=None,seg=48)
        l=bpy.data.lights.new('l','POINT');l.color=(1,.22,.03);l.shadow_soft_size=.25;lo=bpy.data.objects.new('l',l);SC.collection.objects.link(lo);lo.parent=e_
        cy.append((i,b,ba,t,p,q,d,f'x{i}{b}',l,lo,g,e_));g.parent=e_
gmat=bpy.data.materials.new('glass');gmat.use_nodes=True;nt=gmat.node_tree;nt.nodes.clear();tr=nt.nodes.new('ShaderNodeBsdfTransparent');gl=nt.nodes.new('ShaderNodeBsdfGlossy');gl.inputs['Roughness'].default_value=.05;mx=nt.nodes.new('ShaderNodeMixShader');lw=nt.nodes.new('ShaderNodeLayerWeight');lw.inputs[0].default_value=.25;ou=nt.nodes.new('ShaderNodeOutputMaterial');nt.links.new(lw.outputs['Facing'],mx.inputs[0]);nt.links.new(tr.outputs[0],mx.inputs[1]);nt.links.new(gl.outputs[0],mx.inputs[2]);nt.links.new(mx.outputs[0],ou.inputs[0])
for c in cy:c[10].data.materials.append(gmat)
# TDC when crank angle + throw == bank angle (mod 360)
fire={};used=set()
A0=-90 if BX else 30
for ev in range(len(cy)):
    T=ev*720/len(cy)
    for c in cy:
        k=(c[0],c[1]);td=(c[2]-c[3]-A0)%360
        if k in used:continue
        if abs((td-T%360+180)%360-180)<1:fire[k]=T;used.add(k);break
print('fire',which,sorted(fire.items(),key=lambda x:x[1]))
for f in range(-1,n+1):
    a=720*f/n+A0;key(CK,f,rot=(0,rad(a),0));key(pu,f,rot=(0,rad(a),0))
    for i,b,ba,t,p,q,d,g,l,lo,_,e_ in cy:
        x=rad(a+t-ba);z=r*math.cos(x)+math.sqrt(Lr*Lr-(r*math.sin(x))**2);key(p,f,loc=(0,0,z));key(q,f,loc=(0,0,z),rot=(0,-math.asin(r*math.sin(x)/Lr),0));key(d,f,loc=(0,0,z+.42));key(lo,f,loc=(0,0,z+.55))
def cb(f):
    for i,b,ba,t,p,q,d,g,l,lo,_,e_ in cy:
        u=(720*f/n-fire[(i,b)])%720;s=math.exp(-u/45) if u<170 else 0;setglow(g,(1,.10+.18*s,.004+.03*s),9*s);l.energy=90*s;d.hide_render=s<.03;d.scale=(1,1,.18+.25*min(1,u/90))
S=sys.argv[1:] or['a','b']
if BX:
    if 'a' in S:cam((-5.2,-7.0,5.2),(0,1.35,-.1),46);shoot('boxer_a',n,cb)
    if 'b' in S:cam((-.6,-8.6,1.6),(0,1.2,-.05),33);shoot('boxer_b',n,cb)
else:
    if 'a' in S:cam((-5.6,-7.6,4.6),(0,2.6,.8),50);shoot('v12_a',n,cb)
    if 'b' in S:cam((-2.6,-3.4,4.6),(0,2.0,1.2),46);shoot('v12_b',n,cb)
