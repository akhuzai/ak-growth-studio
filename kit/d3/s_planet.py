from parts import *
st=reset(rim=(.25,.55,1),bg=(.012,.013,.016));SC=bpy.context.scene;lights(st,(0,0,0),1.05,.95)
n=int(os.environ.get('N',48));mode=os.environ.get('K','hold');m=2*1.0/54;S_,P_,R_=18,18,54;w=.42
sun=gear(S_,S_*m/2,w,'yellow',bore=.12,mod=m);pls=[]
D=(S_+P_)*m/2
def ig(n,rp):
    L=[]
    for i in range(n):
        for da,r in((-.27,rp+1.12*m),(-.17,rp-.45*m),(-.1,rp-.92*m),(.1,rp-.92*m),(.17,rp-.45*m),(.27,rp+1.12*m)):
            a=tau*(i+.5+da)/n;L.append((r*math.cos(a),r*math.sin(a)))
    return L
rg=extr([(1.27*math.cos(tau*i/144),1.27*math.sin(tau*i/144)) for i in range(144)],w*.96,'red',bev=.015);cut(rg,[extr(ig(R_,1.0),2)])
L=[rg]
for i in range(18):
    a=tau*i/18;t=box((.09,.13,w*.8),'red',at=(1.30,0,0),bev=.012);t.data.transform(Matrix.Rotation(a,4,'Z'));L.append(t)
rg=join(L)
car=empty();pp=[]
for i in range(3):
    a=tau*i/3;p=gear(P_,P_*m/2,w*.95,'steel',bore=.13,mod=m);p.location=(D*math.cos(a),D*math.sin(a),0)
    pp.append((p,a));q=cyl(.115,.75,'chrome',bev=.012);q.location=(D*math.cos(a),D*math.sin(a),-.05);q.parent=car
    h=ring(.12,.2,.05,'dark');h.location=(D*math.cos(a),D*math.sin(a),w/2+.03);h.parent=car
back=extr([(1.0*math.cos(tau*i/96)*(1-.13*(.5+.5*math.cos(3*tau*i/96+pi))),1.0*math.sin(tau*i/96)*(1-.13*(.5+.5*math.cos(3*tau*i/96+pi)))) for i in range(96)],.12,'dark',z=-w/2-.12,bev=.015);back.parent=car
os_=cyl(.24,.9,'dark',bev=.02);os_.location.z=-.75;os_.parent=car
sh=cyl(.115,1.5,'chrome',bev=.015);sh.location.z=.35
root=empty();par([sun,rg,car,sh]+[p for p,_ in pp],root);root.rotation_euler=(pi/2,0,0)
sf=empty();sf.parent=root
for f in range(-1,n+1):
    u=f/n
    if mode=='hold':cs,ss,rs=120*u,480*u,0
    elif mode=='lock':cs=ss=rs=120*u
    else:cs,ss,rs=0,-120*u*3/1,120*u   # carrier held: reverse
    key(car,f,rot=(0,0,rad(cs)));key(sun,f,rot=(0,0,rad(ss)));key(sh,f,rot=(0,0,rad(ss)));key(rg,f,rot=(0,0,rad(rs)))
    for p,a in pp:
        an=a+rad(cs);self=-(ss-cs)*S_/P_+cs;ph=a+a*S_/P_+pi+pi/P_
        key(p,f,loc=(D*math.cos(an),D*math.sin(an),0),rot=(0,0,ph+rad(self)))
A=sys.argv[1:] or['a','b']
if 'a' in A:cam((-2.1,-6.7,1.6),(0,0,0),52);shoot(f'planet_{mode}_a',n)
if 'b' in A:cam((1.6,-2.9,1.3),(.12,-.1,.12),44,4,(.2,-.25,.2));shoot(f'planet_{mode}_b',n)
