"""Ivory bone, cartilage and translucent organ details for the internal chart."""
from .anatomy_plate import INK,LIGHT

BONE=(228,209,169)
MID=(178,155,120)
DEEP=(104,92,76)
LINE=(53,51,49)
IVORY=(252,239,204)
TEAL=(77,147,152)
ORGAN=(166,78,64)
ROSE=(223,126,93)


def _bone(b,a,z,w):
    """Long bones narrow at the shaft and flare on the articular surfaces."""
    x,y=a
    u,v=z
    for c,dx,width in ((LINE,0,w+1.6),(MID,0,w),(BONE,-.5,w*.63)):
        b.stroke(c,width,(x+dx,y),(u+dx,v))
        for m,n in (a,z):
            b.oval(c,m+dx,n,width*.72,width*.58)
    b.stroke(IVORY,w*.22,(x-w*.23,y+1),(u-w*.23,v-2))


def _skull(b):
    b.shape(MID,LINE,(-17,30),(-18,16),(-11,6),(0,4),(11,6),(18,16),(17,30),
            (12,34),(10,44),(5,48),(-5,48),(-10,44),(-12,34))
    b.oval(BONE,-1,18,15,13)
    # Brain and its central fissure are visible through the cut skull.
    for b.side in (-1,1):
        b.oval(ORGAN,6,16,7.5,7.5)
        b.oval(ROSE,6,15,6.9,6.6)
        for j in range(3):
            b.stroke((137,66,57),1,(3+j*3,11),(5+j*3,14),(2+j*3,17),(5+j*3,21),smooth=True)
            b.stroke((248,174,121),.6,(2+j*3,11),(4+j*3,14),(2+j*3,16),smooth=True)
        b.stroke(BONE,2,(13,20),(9,24),(3,24))
        b.oval(LINE,7.5,29,5.4,4.7)
        b.oval((22,36,36),7.5,29.6,4.2,3.8)
        b.stroke(IVORY,1.1,(2,27),(7,23),(12,24),smooth=True)
        b.stroke(BONE,2,(14,32),(8,36),(7,40))
        b.stroke(IVORY,1.4,(10,39),(7,45),(0,47))
    b.fill(LINE,(0,30),(-3,36),(0,35),(3,36))
    b.oval(DEEP,0,41,8,3)
    for x in range(-6,7,2):
        b.stroke(IVORY,1.45,(x,38.5),(x,40.6))
        b.stroke(BONE,1.45,(x,42),(x,43.2))


def _trunk(b):
    for i in range(20):
        y=47+i*5.6
        width=4 if y<72 else 6.3
        b.oval(DEEP,0,y,width+1,3.2)
        b.oval(BONE,-.5,y-.5,width,2.2)
        b.stroke(IVORY,.7,(-width+2,y-1),(width-2,y-1))
    for b.side in (-1,1):
        _bone(b,(3,68),(31,65),3.6)
        b.stroke(BONE,2.7,(29,66),(34,67),(36,70),smooth=True)
        b.shape(MID,DEEP,(30,70),(22,85),(11,78),(14,69))
        b.shape(ORGAN,LINE,(3,81),(10,66),(17,69),(25,82),(25,101),
                (20,111),(4,104))
        b.fill((200,102,84),(7,76),(14,70),(21,82),(24,101),(12,98),rounded=True)
        b.stroke((250,157,110),1.2,(14,73),(20,82),(22,96),smooth=True)
        b.stroke(TEAL,2.8,(0,70),(6,80),(13,87))
        for y in (83,89):
            b.stroke((112,181,174),1.2,(10,y),(16,y-1),(18,y-4))
            b.stroke(TEAL,1,(10,y),(12,y+6),(15,y+8))
    b.stroke((61,99,109),5.5,(0,46),(0,73))
    b.stroke((116,194,187),2.8,(0,47),(0,73))
    for y in range(50,71,3):
        b.stroke((166,212,191),.7,(-2,y),(2,y))
    b.stroke((159,39,43),4,(5,97),(5,86),(8,83),(9,87),smooth=True)
    b.shape((165,47,43),LINE,(-1,94),(4,89),(11,92),(13,99),(10,108),
            (4,104),(-1,98))
    b.stroke(ROSE,2,(5,95),(6,100),(10,105),smooth=True)
    b.shape((147,67,42),LINE,(-21,113),(-16,107),(5,109),(10,115),(-2,123),(-20,127))
    b.stroke((211,99,61),2,(-18,113),(-10,110),(4,112),smooth=True)
    b.shape(ROSE,LINE,(8,111),(16,112),(20,118),(18,126),(6,129),(-3,124),(9,121))
    b.oval((103,58,53),0,139,17,15)
    b.stroke((179,94,67),5,(-14,146),(-15,126),(15,128),(13,144),(6,144),(1,151),smooth=True)
    b.stroke((238,151,100),2.5,(-8,131),(10,132),(10,136),(-9,135),(-9,140),
             (10,140),(6,144),(-4,144),(-2,148),smooth=True)
    # Sweep distinct ribs over the organ layer, with a lower floating pair.
    for b.side in (-1,1):
        for i in range(10):
            y=71+4*i
            w=17+min(i*2,9)-max(0,i-6)
            end=4 if i<7 else 7+(i-7)*3
            points=((end,y+4),(w-8,y-2),(w-1,y),(w+1,y+6),(w-2,y+10))
            b.stroke(DEEP,2.3,*points,smooth=True)
            b.stroke(BONE,1.4,*[(x,v-.6) for x,v in points],smooth=True)
            b.stroke(IVORY,.8,*points[1:4],smooth=True)
        b.stroke(BONE,1.7,(4,101),(15,113),(22,117))
    b.stroke(MID,5,(0,72),(0,99))
    b.stroke(IVORY,2,(0,72),(0,98))
    for b.side in (-1,1):
        b.shape(BONE,LINE,(2,165),(5,154),(17,148),(27,149),(28,159),
                (21,170),(23,177),(10,182),(1,177))
        b.fill(MID,(5,158),(18,151),(26,152),(21,161),(14,166),(5,163),rounded=True)
        b.stroke(IVORY,1.6,(5,155),(17,147),(25,150),smooth=True)
        b.oval(LINE,10,172,5,4)
        b.stroke(MID,1.5,(4,167),(12,165),(19,168))
    b.fill(MID,(-6,152),(6,152),(5,163),(0,169),(-5,163))
    for y in range(154,164,3):
        b.stroke(BONE,.9,(-3,y),(3,y))


def skeleton(b):
    _trunk(b)
    _skull(b)
    for b.side in (-1,1):
        _bone(b,(34,73),(47,115),5.1)
        _bone(b,(46,120),(58,159),2.8)
        _bone(b,(51,119),(63,158),2.6)
        _bone(b,(17,173),(22,180),6.5)
        _bone(b,(22,181),(18,244),7)
        b.oval(DEEP,18,249,6,5)
        b.oval(BONE,17,248,4.6,4.3)
        b.oval(IVORY,16,247,3,2)
        _bone(b,(16,254),(22,325),4.8)
        _bone(b,(22,255),(27,326),2.6)
        for i in range(3):
            b.oval(BONE,59+i*2.5,162,1.4,2)
            b.oval(MID,21+i*3,330,2,2.7)
        for i in range(4):
            x=59+i*4
            _bone(b,(59+i*2,165),(x,177),1.6)
            _bone(b,(x,180),(x+i*.5,186),1.3)
            _bone(b,(x+i*.5,187),(x+i,193-abs(i-1)*2),1.1)
        _bone(b,(58,165),(55,172),1.9)
        _bone(b,(55,173),(52,178),1.5)
        for i in range(5):
            _bone(b,(21+i*1.6,332),(24+i*3.5,341),1.9)
            _bone(b,(24+i*3.5,343),(26+i*4,347),1.6)
