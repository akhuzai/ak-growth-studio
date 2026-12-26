from parts import *
st=reset(rim=(1,.35,.1),bg=(.013,.012,.012));SC=bpy.context.scene;lights(st,(0,0,0),1.05,.85)
n=24;mode=os.environ.get('K','open')
gap={'open':1,'closed':0,'burn':.12}[mode]
fr=mat('fric',(.16,.10,.06),0,.8,bump=.5);fb=fr.node_tree.nodes['Principled BSDF'];fb.inputs['Emission Color'].default_value=(1,.10,.004,1)
fst=mat('fst',(.4,.4,.42),1,.3);sb=fst.node_tree.nodes['Principled BSDF'];sb.inputs['Emission Color'].default_value=(1,.05,.001,1)
fw=gear(120,1.32,.14,'steel',bore=.2,mod=.022);fw2=lathe([(.2,-.07),(1.25,-.07),(1.25,.10),(1.2,.115),(.62,.115),(.60,.05),(.2,.05)],mt='fst',seg=128)
L=[fw,fw2]
for i in range(8):
    a=tau*i/8;c=cyl(.045,.1,'dark',seg=6);c.location=(.38*math.cos(a),.38*math.sin(a),.09);L.append(c)
F=join(L)
D=[lathe([(.70,-.05),(1.17,-.05),(1.17,-.012),(.70,-.012)],mt='fric',seg=128),lathe([(.70,.012),(1.17,.012),(1.17,.05),(.70,.05)],mt='fric',seg=128),lathe([(.3,-.012),(1.12,-.012),(1.12,.012),(.3,.012)],mt='steel',seg=128)]
gr=[]
for i in range(24):
    a=tau*i/24;b=box((.6,.022,.05),None,at=(.93,0,.05));b.data.transform(Matrix.Rotation(a,4,'Z')@Matrix.Translation((.93,0,0))@Matrix.Rotation(.3,4,'Z')@Matrix.Translation((-.93,0,0)));b.data.materials.append(M['fric']);gr.append(b)
g=join(gr);cut(D[1],[g])
hub=[lathe([(.12,-.12),(.2,-.12),(.2,-.05),(.62,-.05),(.62,.05),(.2,.05),(.2,.2),(.12,.2)],mt='dark',seg=96)]
for i in range(6):
    a=tau*i/6;s=spring(.075,.26,6,.02,'brass');s.data.transform(Matrix.Translation((0,.13,0))@Matrix.Rotation(pi/2,4,'X'));s.data.transform(Matrix.Rotation(a,4,'Z')@Matrix.Translation((.43,0,.05)));hub.append(s)
for i in range(12):
    a=tau*(i+.5)/12;c=cyl(.022,.13,'brass',seg=16);c.location=(.66*math.cos(a),.66*math.sin(a),0);hub.append(c)
DK=join(D+hub)
P=[lathe([(.68,-.02),(1.2,-.02),(1.2,.10),(1.1,.13),(.72,.13)],mt='fst',seg=128)]
PP=join(P)
cv=[lathe([(.95,.30),(1.20,.26),(1.24,.0),(1.38,-.0),(1.38,.03),(1.28,.04),(1.24,.30),(1.0,.35),(.95,.35)],mt='cast',seg=128)]
for i in range(12):
    a=tau*i/12;c=cyl(.035,.06,'chrome',seg=6);c.location=(1.33*math.cos(a),1.33*math.sin(a),.05);cv.append(c)
for i in range(18):
    a0=tau*i/18;R=[]
    for u in(0,.5,1):
        r=.30+.72*u;h=.42-.14*u+(.0);wd=.045+.105*u
        t=Vector((-math.sin(a0),math.cos(a0),0));c=Vector((r*math.cos(a0),r*math.sin(a0),h));R.append([c-t*wd+Vector((0,0,-.012)),c+t*wd+Vector((0,0,-.012)),c+t*wd+Vector((0,0,.012)),c-t*wd+Vector((0,0,.012))])
    cv.append(mk(loft(R),'steel',30))
CV=join(cv)
sh=cyl(.115,2.4,'chrome',bev=.02);tb=ring(.13,.30,.14,'dark')
zD=.17+.30*gap;zP=zD+.075+.30*gap;zC=zP+.02+.12*gap
root=empty();par([F,DK,PP,CV,sh,tb],root);root.rotation_euler=(pi/2,0,0)
F.location.z=-.45;DK.location.z=-.45+zD;PP.location.z=-.45+zP+0;CV.location.z=-.45+zC;sh.location.z=.6;tb.location.z=-.45+zC+.50
glow('sp',(1,.30,.03),8);random.seed(3);K=[]
if mode=='burn':
    for i in range(70):K.append((ball(.008,'sp',1),random.random(),random.random()*tau,.6+random.random()*1.1,random.random()))
sp={'open':(60,0),'closed':(60,60),'burn':(60,30)}[mode]
for f in range(-1,n+1):
    u=f/n
    for o in(F,PP,CV):key(o,f,rot=(0,0,rad(-sp[0]*u)))
    for o in(DK,sh):key(o,f,rot=(0,0,rad(-sp[1]*u*2 if mode=='burn' else -sp[1]*u)))
if mode=='burn':
    fb.inputs['Emission Strength'].default_value=2.2;sb.inputs['Emission Strength'].default_value=.55
    pl=bpy.data.lights.new('p','POINT');pl.color=(1,.2,.03);pl.energy=60;po=bpy.data.objects.new('p',pl);SC.collection.objects.link(po);po.location=(0,-1.6,1.4)
def cb(f):
    for o,ph,a,v,g in K:
        u=(f/n+ph)%1;p=Vector((1.2*math.cos(a),1.2*math.sin(a),0));t=Vector((math.sin(a),-math.cos(a),0));q=p+t*v*u*1.2+p*.25*u
        o.location=(q.x,.45-zD-.05+(g-.5)*.1,q.y-1.0*u*u);d=t*v*1.2;o.rotation_euler=(0,-math.atan2(d.y-2*u,d.x),0);s=(1-u)*1.2;o.scale=(6*s,s,s)
A=sys.argv[1:] or['a','b']
if 'a' in A:cam((-4.6,-5.9,2.1),(0,-.12,.0),52);shoot(f'clutch_{mode}_a',n,cb)
if 'b' in A:cam((-4.4,-1.75,1.5),(-.55,-.02,.35),50,4,(-1.1,-.1,.4));shoot(f'clutch_{mode}_b',n,cb)
