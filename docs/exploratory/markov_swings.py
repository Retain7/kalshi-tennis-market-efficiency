"""Scratch: win-probability swings in best-of-3 tennis from a simple point-independent Markov model."""
from functools import lru_cache
import sys
@lru_cache(None)
def game(p,a=0,b=0):  # server wins game, server point prob p
    if a>=4 and a-b>=2: return 1.0
    if b>=4 and b-a>=2: return 0.0
    if a>=3 and b>=3 and a==b: d=p*p/(p*p+(1-p)**2); return d
    if a>=3 and b>=3: return p*(1.0 if a>b else game(p,3,3)) + (1-p)*(game(p,3,3) if a>b else 0.0) if False else (p*game(p,a+1,b)+(1-p)*game(p,a,b+1))
    return p*game(p,a+1,b)+(1-p)*game(p,a,b+1)
def mk(pa,pb):
    # A serves with prob pa on own serve; B serves with pb
    @lru_cache(None)
    def tb(a,b,n):  # tiebreak, A serves first point; n points played; returns P(A wins tb)
        if a>=7 and a-b>=2: return 1.0
        if b>=7 and b-a>=2: return 0.0
        if a>=6 and b>=6 and a==b and n>20: return 0.5
        srv_a = ((n+1)//2)%2==0
        pw = pa if srv_a else 1-pb
        return pw*tb(a+1,b,n+1)+(1-pw)*tb(a,b+1,n+1)
    @lru_cache(None)
    def st(ga,gb,aserve):  # A wins set, game score ga-gb, aserve=A serves next game
        if ga>=6 and ga-gb>=2 or ga==7: return 1.0
        if gb>=6 and gb-ga>=2 or gb==7: return 0.0
        if ga==6 and gb==6: return tb(0,0,0)
        if aserve:
            h=game(pa); return h*st(ga+1,gb,False)+(1-h)*st(ga,gb+1,False)
        h=game(pb); return (1-h)*st(ga+1,gb,True)+h*st(ga,gb+1,True)
    @lru_cache(None)
    def mt(sa,sb,ga,gb,aserve):  # best of 3, A match win prob
        if sa==2: return 1.0
        if sb==2: return 0.0
        if ga==0 and gb==0 and False: pass
        # play current set to the end
        return mset(sa,sb,ga,gb,aserve)
    @lru_cache(None)
    def mset(sa,sb,ga,gb,aserve):
        def after(sa2,sb2,aserve_next): return mt(sa2,sb2,0,0,aserve_next)
        if ga>=6 and ga-gb>=2 or ga==7: return mt(sa+1,sb,0,0,aserve) if sa+1<2 else 1.0
        if gb>=6 and gb-ga>=2 or gb==7: return mt(sa,sb+1,0,0,aserve) if sb+1<2 else 0.0
        if ga==6 and gb==6:
            w=tb(0,0,0); return w*(mt(sa+1,sb,0,0,False) if sa+1<2 else 1.0)+(1-w)*(mt(sa,sb+1,0,0,True) if sb+1<2 else 0.0)
        if aserve:
            h=game(pa); return h*mset(sa,sb,ga+1,gb,False)+(1-h)*mset(sa,sb,ga,gb+1,False)
        h=game(pb); return (1-h)*mset(sa,sb,ga+1,gb,True)+h*mset(sa,sb,ga,gb+1,True)
    return mt
def show(pa,pb,label):
    mt=mk(pa,pb); print(f"== {label}: pA={pa} pB={pb}; pre-match P(A wins)={mt(0,0,0,0,True):.3f}")
    print(" set 1, game outcome swings (A=server hold vs break, price in P(A wins match)):")
    for (ga,gb,aserve) in [(0,0,True),(2,2,True),(3,3,True),(3,3,False),(4,4,True),(5,5,False),(5,4,False)]:
        if aserve: hold=mk(pa,pb)(0,0,ga+1,gb,False); brk=mk(pa,pb)(0,0,ga,gb+1,False); pre=mk(pa,pb)(0,0,ga,gb,True)
        else: hold=mk(pa,pb)(0,0,ga,gb+1,True); brk=mk(pa,pb)(0,0,ga+1,gb,True); pre=mk(pa,pb)(0,0,ga,gb,False)
        print(f"  {ga}-{gb} {'A' if aserve else 'B'} serving: before {pre:.3f}; if hold {hold:.3f}; if break {brk:.3f}; swing break-vs-hold {abs(brk-hold)*100:.0f}c; move on break {abs(brk-pre)*100:.0f}c, on hold {abs(hold-pre)*100:.0f}c")
    w1=mt(1,0,0,0,True); l1=mt(0,1,0,0,True)
    print(f"  after set 1: A won {w1:.3f}, A lost {l1:.3f}; difference {abs(w1-l1)*100:.0f}c")
    print(f"  set 2 end when 1-0 up: A wins match {1:.2f} vs set 3 {mt(1,1,0,0,True):.3f}; when 0-1: A lost match 0 vs {mt(1,1,0,0,True):.3f}")
P=float(sys.argv[1]) if len(sys.argv)>1 else 0.65  # serve-point probability for the evenly matched case
for pa,pb,l in [(P,P,"evenly matched, typical ATP serve"),(0.68,0.62,"A favorite (~65-70% pre-match)"),(0.72,0.72,"big servers (many tiebreaks)")]: show(pa,pb,l)
