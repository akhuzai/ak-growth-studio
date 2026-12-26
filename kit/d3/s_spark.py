from parts import *
st=reset(rim=(.2,.4,1),key=(.85,.9,1),bg=(.010,.011,.016));SC=bpy.context.scene;lights(st,(0,0,.2),1.0,.55)
n=24
# plug hangs tip-down like in the engine
mat('cer',(.85,.84,.80),0,.18,coat=.8)
P=[lathe([(0,-.62),(.045,-.62),(.055,-.60),(.055,-.3),(0,-.3)],mt='chrome',seg=48),lathe([(0,-.50),(.075,-.50),(.10,-.44),(.17,.1),(0,.1)],mt='cer',seg=64),
 lathe([(.24,-.36),(.29,-.36),(.31,-.33),(.31,.55),(.20,.55),(.20,-.2)],mt='steel',seg=64)]
for i in range(13):P.append(ring(.29,.335,.03,'steel',64,.012));P[-1].location.z=-.27+i*.062
P+=[ring(.30,.42,.05,'brass',64,.02),lathe([(0,.58),(.50,.58),(.52,.60),(.52,.92),(.50,.94),(0,.94)],seg=6,mt='steel'),lathe([(0,.94),(.34,.94),(.34,1.06),(.30,1.10),(.24,1.12),(.24,1.24),(.21,1.27),(.24,1.30),(.24,1.42),(.21,1.45),(.24,1.48),(.24,1.60),(.20,1.66),(.17,2.0),(0,2.0)],mt='cer',seg=64),lathe([(0,2.0),(.09,2.0),(.11,2.05),(.11,2.16),(.08,2.19),(.11,2.22),(.11,2.3),(0,2.33)],mt='chrome',seg=48)]
P[-4].location.z=.565
gs=tube(cat([(.265,0,-.34),(.265,0,-.60),(.245,0,-.72),(.17,0,-.775),(-.045,0,-.78)],10),.042,'steel',16);gs.scale=(1,1.35,1);P.append(gs)
glow('arc',(.35,.55,1),40);glow('halo',(.15,.25,1),1);pl=bpy.data.lights.new('p','POINT');pl.color=(.45,.6,1);pl.shadow_soft_size=.03;po=bpy.data.objects.new('p',pl);SC.collection.objects.link(po);po.location=(0,-.05,-.68)
arc=[]
def mkarc(seed,r):
    R=random.Random(seed);P=[];z0,z1=-.62,-.742
    a=R.uniform(-.03,.03);b=R.uniform(-.03,.03)
    for i in range(11):
        u=i/10;w=math.sin(pi*u);P.append((a+(b-a)*u+w*R.uniform(-.028,.028),-.01+w*R.uniform(-.028,.012),z0+(z1-z0)*u))
    return tube(P,lambda u:r*(.6+.4*math.sin(pi*u)),'arc',6)
glow('ember',(1,.4,.08),20);random.seed(6);K=[(ball(.0035,'ember',1),random.random(),Vector((random.gauss(0,1),random.gauss(0,1)-.4,random.gauss(0,.6))).normalized()*random.uniform(.25,.8)) for _ in range(46)]
SC.render.use_motion_blur=False
def cb(f):
    global arc
    for o in arc:bpy.data.objects.remove(o)
    k=f%12;on=k<9;s=(1.0 if k<2 else .45+.35*random.Random(f).random()) if on else 0
    arc=[mkarc(f*7+1,.0065*(1.4 if k<2 else 1)),mkarc(f*7+2,.0028),mkarc(f*7+3,.0022)] if on else []
    pl.energy=16*s;setglow('arc',es=60 if k<2 else 34)
    for o,ph,v in K:
        u=(k/12+ph*.15);p=Vector((0,-.02,-.68))+v*u*.75+Vector((0,0,-.35*u*u));o.location=p;q=max(0,1-u)*(1 if on or u>.3 else 1);o.scale=(q,)*3
A=sys.argv[1:] or['a','b']
if 'b' in A:cam((-.35,-1.62,-.52),(.02,0,-.60),50,2.8,(0,-.02,-.68));shoot('spark_b',n,cb)
if 'a' in A:cam((-1.5,-5.6,.6),(0,0,.62),50);shoot('spark_a',n,cb)
