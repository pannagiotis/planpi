"""Marking and copying the text of a drawing, run by build/host/python with the memory checkers on."""
import _font, random
faces={}
def get(n):
    if n not in faces: faces[n]=_font.Font(open("/lib/fonts/sans.font","rb").read())
    return faces[n]
d=_font.Drawing("new\ntext 10 20 160 sans #000000 Hello big\ntext 90 20 160 sans #000000 world\ntext 10 40 160 sans #000000 again\nnew\ntext 10 60 160 sans #000000 Καλημέρα\nhand 10 10 30 12 /a b\nhand 50 10 5 5 \n",lambda n:0,get)
assert [d.copy(0,99), d.copy(2,12), d.word(7), d.at(11,18), d.at(500,60), d.hand(12,12), d.hand(51,11), d.hand(0,0), d.text_at(500,60), d.band(0,5)] == ['Hello big world again\nΚαλημέρα', 'llo big wor', (6, 9), 0, 35, '/a b', '', None, None, (5, 25)]
r=random.Random(5)
N=["0","-5","99999999999","-99999999999","12","300","2147483647","x",""]
for i in range(4000):
    L=[]
    for _ in range(r.randrange(90)):
        k=r.choice(["text","text","text","hand","fill","new","picture","junk"]); f=lambda: r.choice(N) if r.random()<.2 else str(r.randrange(-50,900))
        L.append(" ".join([k]+[f() for _ in range(r.choice([3,4,4,2]))]+(["sans","#123456"] if k=="text" else [])+[r.choice(["abc def","ελλ ηνικά","","a","\xa0x  y"])]))
    d=_font.Drawing("\n".join(L),lambda n:0,get)
    for _ in range(6):
        g=lambda: r.choice([-9,0,3,17,60,400,1<<29,-(1<<29)])
        a,b=g(),g(); p=d.at(a,b); q=d.at(b,g()); d.copy(min(p,q),max(p,q)); d.copy(a,b); d.word(p); d.word(a); d.mark(a,b); d.band(a,b); d.hand(a,b); d.text_at(a,b)
print("ok    4000 random drawings, marked and copied")
