from parts import *
st=reset(rim=(.75,.2,1),bg=(.012,.012,.018));SC=bpy.context.scene;lights(st,(0,0,0),.95,.9)
R=1.0;e=.15;H=.62
def epi(t,off=0):
    p=Vector((e*math.cos(3*t)+R*math.cos(t),e*math.sin(3*t)+R*math.sin(t)))
    if off:
        d=Vector((-3*e*math.sin(3*t)-R*math.sin(t),3*e*math.cos(3*t)+R*math.cos(t))).normalized();p+=Vector((d.y,-d.x))*off
    return p
inn=[tuple(epi(tau*i/240,.004)) for i in range(240)]
def oval(off,n=160):
    P=[]
    for i in range(n):
        t=tau*i/n;a=1.15+off;b_=.93+off;q=2.4;c,s=math.cos(t),math.sin(t);P.append((a*abs(c)**(2/q)*(1 if c>0 else -1),b_*abs(s)**(2/q)*(1 if s>0 else -1)))
    return P
hs=extr(oval(.27),H,'cast',bev=.015);C=[extr(inn,H*3)]
bol=[]
for i in range(14):
    t=tau*(i+.5)/14;x,y=1.30*math.cos(t),1.08*math.sin(t);bol.append((x*1.0,y*1.0))
wat=[]
for i in range(14):
    t=tau*i/14;c=cyl(.055,H*3,seg=24);c.location=(1.29*math.cos(t),1.085*math.sin(t),0);c.scale=(1.0,1.0,1);C.append(c)
# ports (upper side y<0 in canonical = exhaust/intake) & plugs at y>0
for x in(-.42,.42):
    c=cyl(.15,1,axis='Y',seg=32);c.location=(x,-1.2,0);C.append(c)
for x in(-.17,.17):
    c=cyl(.05,1,axis='Y',seg=24);c.location=(x,1.2,0);C.append(c)
cut(hs,C)
hs.data.materials.append(M['red'])
for p in hs.data.polygons:
    if p.normal[2]>.99 and abs(p.center[2]-H/2)<2e-3:p.material_index=1
ln=extr(inn,H*.999,'chrome');cut(ln,[extr([tuple(epi(tau*i/240,-.012)) for i in range(240)],H*3)])
for x in(-.42,.42):
    c=cyl(.15,1,axis='Y',seg=32);c.location=(x,-1.2,0);cut(ln,[c])
bk=extr(oval(.27),.12,'dark',z=-H/2-.06);cut(bk,[cyl(.2,2)])
pl=[]
for x in(-.17,.17):
    p=lathe([(0,0),(.045,0),(.045,.28),(.075,.28),(.075,.4),(.05,.4),(.045,.75),(.02,.78),(0,.78)],mt='white');p.data.transform(Matrix.Translation((x,.86,0))@Matrix.Rotation(-pi/2,4,'X'));pl.append(p)
pp=[]
for x in(-.42,.42):
    o=tube([(x,-1.05,0),(x,-1.45,0),(x*1.1,-1.75,.0),(x*1.5,-2.1,0)],.17,'steel',24);pp.append(o)
# rotor
P=[]
m=.685
for k in range(3):
    A=Vector((R*math.cos(tau*k/3),R*math.sin(tau*k/3)));B=Vector((R*math.cos(tau*(k+1)/3),R*math.sin(tau*(k+1)/3)));ch=(B-A).length/2;h=m-R*.5;rr=(ch*ch+h*h)/(2*h);mid=(A+B)/2;nn=mid.normalized();c0=mid-nn*(rr-h);a1=math.asin(ch/rr);na=math.atan2(nn.y,nn.x)
    for i in range(24):
        a=na-a1+2*a1*i/24;P.append((c0.x+rr*math.cos(a),c0.y+rr*math.sin(a)))
rt=extr([(x*.985,y*.985) for x,y in P],H*.97,'alu',bev=.012)
def ig(n,rp):
    mo=2*rp/n;L=[]
    for i in range(n):
        for da,r in((-.27,rp+1.1*mo),(-.17,rp-.4*mo),(-.1,rp-.9*mo),(.1,rp-.9*mo),(.17,rp-.4*mo),(.27,rp+1.1*mo)):
            a=tau*(i+da)/n;L.append((r*math.cos(a),r*math.sin(a)))
    return L
C=[extr(ig(36,.45),H*3)]
pk=[]
for k in range(3):
    a=tau*(k+.5)/3;b=ball(.2,None,3);b.scale=(.5,1.25,.75);b.rotation_euler=(0,0,a);b.location=(.74*math.cos(a),.74*math.sin(a),0);C.append(b)
    for s in(-.32,.32):
        c=cyl(.075,H*3,seg=24);c.location=(.60*math.cos(a+s*1.4),.60*math.sin(a+s*1.4),0);pk.append(c)
cut(rt,C+pk)
sl=[rt]
for k in range(3):
    a=tau*k/3;b=box((.06,.03,H*.98),'brass',at=(.985,0,0));b.data.transform(Matrix.Rotation(a,4,'Z'));sl.append(b)
rt=join(sl)
sg=gear(24,.30,.16,'brass',bore=.18);sg.location.z=H/2-.10
ec=empty();lb=cyl(.40,H*.55,'chrome',bev=.01);lb.location=(e,0,-.12);sh=cyl(.165,2.6,'chrome',bev=.02);sh.location.z=-.55;fl=join([cyl(.03,.06,'dark',seg=6)]);fl.location=(.09,0,H/2+.45);par([lb,sh],ec);bpy.data.objects.remove(fl)
root=empty()
par([hs,ln,bk,rt,sg,ec]+pl+pp,root);root.rotation_euler=(pi/2,0,0)
inner=Matrix.Rotation(-pi/2,4,'Z')  # turn so sparks are on the right
root.matrix_world=Matrix.Rotation(pi/2,4,'X')@Matrix.Rotation(-pi/2,4,'Z')
# gas in the three chambers
G=[];NG=28
for k in range(3):
    bm=bmesh.new();v=[[bm.verts.new((0,0,0)) for _ in range(4)] for _ in range(NG+1)]
    for i in range(NG):
        a,b=v[i],v[i+1]
        for j in range(4):bm.faces.new((a[j],a[(j+1)%4],b[(j+1)%4],b[j]))
    bm.faces.new(v[0]);bm.faces.new(v[-1]);me=bpy.data.meshes.new('g');bm.to_mesh(me);bm.free();o=bpy.data.objects.new('g',me);SC.collection.objects.link(o);o.parent=root
    mm=bpy.data.materials.new('g');mm.use_nodes=True;nt=mm.node_tree;nt.nodes.clear();em=nt.nodes.new('ShaderNodeEmission');tr=nt.nodes.new('ShaderNodeBsdfTransparent');mx=nt.nodes.new('ShaderNodeMixShader');ou=nt.nodes.new('ShaderNodeOutputMaterial');nz=nt.nodes.new('ShaderNodeTexNoise');nz.inputs['Scale'].default_value=5;nz.inputs['Detail'].default_value=3;nz.inputs['Distortion'].default_value=1.5;mr=nt.nodes.new('ShaderNodeMapRange');mr.inputs[1].default_value=.35;mr.inputs[2].default_value=.65;tc=nt.nodes.new('ShaderNodeTexCoord')
    nt.links.new(tc.outputs['Object'],nz.inputs['Vector']);nt.links.new(nz.outputs[0],mr.inputs[0]);nt.links.new(mr.outputs[0],mx.inputs[0]);nt.links.new(tr.outputs[0],mx.inputs[1]);nt.links.new(em.outputs[0],mx.inputs[2]);nt.links.new(mx.outputs[0],ou.inputs[0]);me.materials.append(mm);G.append((o,em,mr))
RP=P
def cb(f):
    al=tau*f/n
    cx,cy=e*math.cos(al),e*math.sin(al);th=al/3
    for k,(o,em,mr) in enumerate(G):
        co=[];q=RP[k*24:k*24+24]+[RP[(k*24+24)%72]];t0=th+tau*k/3
        for i in range(NG+1):
            u=i/NG;x=u*24;j=min(23,int(x));a=Vector(q[j]).lerp(Vector(q[j+1]),x-j)*.985;ca,sa=math.cos(th),math.sin(th);a=Vector((cx+a.x*ca-a.y*sa,cy+a.x*sa+a.y*ca));b=epi(t0+tau/3*u,-.012)
            for p,z in((a,-H/2),(b,-H/2),(b,H/2-.03),(a,H/2-.03)):co+=[p.x,p.y,z]
        o.data.vertices.foreach_set('co',co);o.data.update()
        ph=math.degrees(t0+tau/6)%360
        x=(ph-270)%360  # 0 intake start
        if x<90:c,s,w=(.06,.35,1),.9*min(1,x/25),.25
        elif x<172:c,s,w=(.08,.35,1),.9+1.6*((x-90)/82)**2,.5
        elif x<262:k2=(x-172)/90;c,s,w=(1,.20-.10*k2,.005),2.6*math.exp(-1.3*k2),1
        else:k2=(x-262)/98;c,s,w=(.9,.12,.03),1.0*(1-k2),.2
        em.inputs[0].default_value=(*c,1);em.inputs[1].default_value=s;mr.inputs[3].default_value=w*.55;mr.inputs[4].default_value=min(1,.35+w)
n=int(os.environ.get('N',60))
for f in range(-1,n+1):
    al=tau*f/n;key(rt,f,loc=(e*math.cos(al),e*math.sin(al),0),rot=(0,0,al/3));key(ec,f,rot=(0,0,al))
S=sys.argv[1:] or['a','b']
if 'a' in S:cam((-1.8,-6.9,1.25),(-.06,0,0),62);shoot('rotary_a',n,cb)
if 'b' in S:cam((1.6,-3.6,.6),(.42,-.2,.05),50,4,(.4,-.3,0));shoot('rotary_b',n,cb)
