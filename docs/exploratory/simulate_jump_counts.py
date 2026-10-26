import sys
"""Scratch: simulate Markov matches, compare 2-minute price-move counts with real kalshi paths."""
import random, sys
from functools import lru_cache
import numpy as np, pandas as pd
sys.setrecursionlimit(10000)
def make(pa,pb):
    @lru_cache(None)
    def V(sa,sb,ga,gb,a,b,srv,tb0):
        # P(A wins match). srv: 0=A serves this game (or point in TB), tb0: who served first TB point
        if sa==2: return 1.0
        if sb==2: return 0.0
        if ga==6 and gb==6:  # tiebreak points a,b
            if a>=7 and a-b>=2: return V(sa+1,sb,0,0,0,0,1-tb0,0)
            if b>=7 and b-a>=2: return V(sa,sb+1,0,0,0,0,1-tb0,0)
            n=a+b; s=tb0 if ((n+1)//2)%2==0 else 1-tb0
            if a>=6 and b>=6 and n>26: return 0.5
            p=pa if s==0 else 1-pb  # prob A wins this point
            return p*V(sa,sb,ga,gb,a+1,b,tb0,tb0)+(1-p)*V(sa,sb,ga,gb,a,b+1,tb0,tb0)
        if min(a,b)>=3: m=min(a,b)-3; a-=m; b-=m  # deuce states depend only on the lead
        # game over?
        if a>=4 and a-b>=2: g='A'
        elif b>=4 and b-a>=2: g='B'
        else: g=None
        if g:
            nga,ngb=ga+(g=='A'),gb+(g=='B')
            if (nga>=6 and nga-ngb>=2) or nga==7: return V(sa+1,sb,0,0,0,0,1-srv,0)
            if (ngb>=6 and ngb-nga>=2) or ngb==7: return V(sa,sb+1,0,0,0,0,1-srv,0)
            ns=1-srv
            return V(sa,sb,nga,ngb,0,0,ns,ns if (nga==6 and ngb==6) else 0)
        p=pa if srv==0 else 1-pb
        W=lambda: V(sa,sb,ga,gb,4,0,srv,tb0); L=lambda: V(sa,sb,ga,gb,0,4,srv,tb0)
        if a==3 and b==3:  # deuce: closed form avoids the deuce-advantage cycle
            d=p*p/(p*p+(1-p)**2); return d*W()+(1-d)*L()
        if (a,b)==(4,3): return p*W()+(1-p)*V(sa,sb,ga,gb,3,3,srv,tb0)
        if (a,b)==(3,4): return p*V(sa,sb,ga,gb,3,3,srv,tb0)+(1-p)*L()
        return p*V(sa,sb,ga,gb,a+1,b,srv,tb0)+(1-p)*V(sa,sb,ga,gb,a,b+1,srv,tb0)
    return V
def simulate(pa,pb,rng):
    V=make(pa,pb); srv=rng.randint(0,1); st=[0,0,0,0,0,0,srv,0]; t=0.0; path=[(0.0,V(*st))]
    while st[0]<2 and st[1]<2:
        sa,sb,ga,gb,a,b,srv,tb0=st
        tbm=(ga==6 and gb==6)
        p=pa if (srv==0 if not tbm else (tb0 if ((a+b+1)//2)%2==0 else 1-tb0)==0) else None
        pw = (pa if ((srv==0) if not tbm else (( (tb0 if ((a+b+1)//2)%2==0 else 1-tb0))==0)) else 1-pb)
        t+=max(10,rng.gauss(33,8))
        if rng.random()<pw: a+=1
        else: b+=1
        st=[sa,sb,ga,gb,a,b,srv,tb0]
        # normalise via V's own game-end handling: advance state until a non-finished state
        # (V handles completed games lazily, so emulate): detect game/TB end
        if tbm:
            if (a>=7 and a-b>=2): st=[sa+1,sb,0,0,0,0,1-tb0,0]; t+=120
            elif (b>=7 and b-a>=2): st=[sa,sb+1,0,0,0,0,1-tb0,0]; t+=120
        else:
            g=None
            if a>=4 and a-b>=2: g='A'
            elif b>=4 and b-a>=2: g='B'
            if g:
                nga,ngb=ga+(g=='A'),gb+(g=='B'); t+=25+(60 if (nga+ngb)%2==1 else 0)
                if (nga>=6 and nga-ngb>=2) or nga==7: st=[sa+1,sb,0,0,0,0,1-srv,0]; t+=120
                elif (ngb>=6 and ngb-nga>=2) or ngb==7: st=[sa,sb+1,0,0,0,0,1-srv,0]; t+=120
                else: ns=1-srv; st=[sa,sb,nga,ngb,0,0,ns,ns if (nga==6 and ngb==6) else 0]
        path.append((t,V(*st)))
    return path
def episodes(m, X, lag=2, gap=2):
    """m: pd.Series on 1-min grid. Count clusters of minutes where |m_t - m_{t-lag}| >= X (clusters closer than gap merge)."""
    d=(m-m.shift(lag)).abs()>=X/100
    idx=np.flatnonzero(d.values)
    if len(idx)==0: return 0
    return 1+int((np.diff(idx)>gap).sum())
def sim_counts(pa,pb,n,seed,Xs):
    rng=random.Random(seed); out=[]
    for _ in range(n):
        pth=simulate(pa,pb,rng); t=np.array([x[0] for x in pth]); v=np.array([x[1] for x in pth])
        grid=np.arange(0,t[-1],60.0); m=pd.Series(v[np.searchsorted(t,grid,side='right')-1])
        out.append({X:episodes(m,X) for X in Xs}|{'minutes':t[-1]/60})
    return pd.DataFrame(out)
if __name__=='__main__':
    Xs=[3,5,8,10,12,15,20]
    P=float(sys.argv[1]) if len(sys.argv)>1 else 0.645
    S=sim_counts(P,P,600,1,Xs); print('SIM equal players, mean minutes',S.minutes.mean().round(0)); print(S[Xs].mean().round(2).to_dict())
    # real
    P=pd.read_csv('data/clean/phase1_matches.csv',parse_dates=['start','end'])
    P=P[(P.pre_mid.between(.4,.6))&(P.best_of==3)]
    ser=pd.read_csv('data/clean/match_series.csv.gz',parse_dates=['t'],usecols=['event_ticker','t','mid'])
    ser=ser[ser.event_ticker.isin(P.event_ticker)]; g={k:d.set_index('t').mid for k,d in ser.groupby('event_ticker')}
    rows=[]
    for r in P.itertuples():
        m=g[r.event_ticker].resample('1min').last().ffill(); m=m[(m.index>r.start)&(m.index<=r.end)]
        sets=len(str(r.score).split()) if pd.notna(r.score) else np.nan
        rows.append({X:episodes(m,X) for X in Xs}|{'sets':sum(1 for tok in str(r.score).split() if '-' in tok)})
    R=pd.DataFrame(rows); print('REAL near-50/50 best-of-3, n=',len(R),'mean sets',R.sets.mean().round(2)); print(R[Xs].mean().round(2).to_dict())
    print('REAL quantiles of episodes at X=8:',R[8].quantile([.1,.5,.9]).tolist(),' SIM:',S[8].quantile([.1,.5,.9]).tolist())
