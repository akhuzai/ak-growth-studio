from parts import *
st=reset(rim=(1,.55,.1),bg=(.012,.013,.016));SC=bpy.context.scene;lights(st,(0,0,0),1.25,.85)
n=48
mat('spr',(.75,.03,.02),0,.3,coat=.7)
# tube: back half shell, z -1.5..0.35
def half(prof,mt,mt2):
    o=lathe(prof,mt=mt,seg=96);H=box((6,3,8),mt);H.location=(0,-1.5,0);cut(o,[H]);section(o,mt2);return o
tb=half([(0,-1.55),(.46,-1.55),(.46,.45),(.13,.45),(.13,.33),(.38,.33),(.38,-1.42),(0,-1.42)],'cast','yellow')
pk=ring(.105,.20,.14,'black');pk.location.z=.52
seat=lathe([(.46,-.35),(.86,-.35),(.90,-.30),(.90,-.22),(.86,-.22),(.84,-.29),(.46,-.29)],mt='dark',seg=96)
ey=join([ring(.13,.24,.32,'dark',64,.015,'Y'),cyl(.13,.4,'chrome','Y',bev=.01)]);ey.location.z=-1.74
# oil
om=bpy.data.materials.new('oil');om.use_nodes=True;nt=om.node_tree;nt.nodes.clear();N=nt.nodes.new;em=N('ShaderNodeEmission');em.inputs[0].default_value=(1,.32,.02,1);em.inputs[1].default_value=.55;gl=N('ShaderNodeBsdfGlossy');gl.inputs['Roughness'].default_value=.08;tr=N('ShaderNodeBsdfTransparent');tr.inputs[0].default_value=(1,.80,.45,1);a_=N('ShaderNodeMixShader');b_=N('ShaderNodeMixShader');lw=N('ShaderNodeLayerWeight');lw.inputs[0].default_value=.25;b_.inputs[0].default_value=.10;ou=N('ShaderNodeOutputMaterial')
nt.links.new(tr.outputs[0],b_.inputs[1]);nt.links.new(em.outputs[0],b_.inputs[2]);nt.links.new(lw.outputs['Fresnel'],a_.inputs[0]);nt.links.new(b_.outputs[0],a_.inputs[1]);nt.links.new(gl.outputs[0],a_.inputs[2]);nt.links.new(a_.outputs[0],ou.inputs[0])
oil=cyl(.372,1.72,None,seg=96);oil.data.materials.append(om);oil.location.z=-.55
# piston with holes + rod + top mount
pi_=lathe([(0,-.09),(.35,-.09),(.366,-.075),(.366,.075),(.35,.09),(0,.09)],mt='chrome',seg=96);H=[]
for i in range(8):
    a=tau*i/8+.2;c=cyl(.045,1,seg=20);c.location=(.24*math.cos(a),.24*math.sin(a),0);H.append(c)
cut(pi_,H);nt_=cyl(.10,.1,'brass',seg=6);nt_.location.z=-.13
rd=cyl(.095,2.4,'chrome',bev=.01);rd.location.z=1.2
tp=lathe([(0,2.12),(.90,2.12),(.93,2.16),(.93,2.24),(.5,2.30),(.4,2.42),(0,2.42)],mt='dark',seg=96);bl=[]
for i in range(3):
    a=tau*i/3+.5;c=cyl(.05,.35,'chrome',seg=20);c.location=(.6*math.cos(a),.6*math.sin(a),2.4);bl.append(c)
mv=join([pi_,nt_,rd,tp]+bl)
S0=2.4;sp_=tube([(.70*math.cos(tau*7*i/210),.70*math.sin(tau*7*i/210),S0*i/210) for i in range(211)],.065,'spr',14);sp_.location.z=-.22
glow('oi',(1,.30,.02),1.6);random.seed(2);K=[(ball(.017+.012*random.random(),'oi',2),random.random(),random.randrange(8),random.random(),random.random()) for _ in range(90)]
def zz(f):return -.62-.42*math.sin(tau*f/n)
for f in range(-1,n+1):
    z=zz(f);key(mv,f,loc=(0,0,z));key(sp_,f,sc=(1,1,(z+2.12+.22-.05)/S0))
def cb(f):
    z=zz(f);v=(zz(f+.5)-zz(f-.5))
    for o,ph,h,w,q in K:
        # each droplet has a fixed height in the tube; near the piston it squeezes through a hole
        zf=-1.38+1.66*ph;a=tau*h/8+.2;d=abs(zf-z);k=max(0,1-d/.28);k=k*k*(3-2*k);r=.10+.25*w**.5;an=tau*q
        P0=Vector((r*math.cos(an),r*math.sin(an),0));P1=Vector((.24*math.cos(a),.24*math.sin(a),0));p=P0.lerp(P1,k);o.location=(p.x,p.y,zf);o.scale=(1,1,1+k*3.0)
A=sys.argv[1:] or['a','b']
if 'a' in A:cam((-2.4,-8.4,1.7),(0,0,.12),52);shoot('damper_a',n,cb)
if 'b' in A:cam((-.9,-3.7,.35),(0,0,-.62),48,5,(0,-.3,-.6));shoot('damper_b',n,cb)
