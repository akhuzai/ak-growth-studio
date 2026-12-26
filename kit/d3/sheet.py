import sys,glob
from PIL import Image
F=[]
for p in sys.argv[2:]:F+=sorted(glob.glob(p))
I=[Image.open(f) for f in F];w,h=I[0].size;S=Image.new('RGB',(w*4,h*((len(I)+3)//4)))
for i,m in enumerate(I):S.paste(m.resize((w,h)),(i%4*w,i//4*h))
S.save(sys.argv[1])
