"""Research-only BIST price calculation and direction controls.

Use the same genuine adjusted history and exchange sessions as short-history
research. No new requests, no portfolio/sector/ranking/state decisions.
Reference close-to-close marks are not order fills or inflation-adjusted alpha.
One bitmask cohort per horizon; no raw candles or duplicate records in state.
"""
import math
from itertools import product,combinations
import pandas as pd

VERSION="bist_native_challenger_v1"
WINDOWS=(5,21,63,126,252)
FACTORS=("pct","zscore","mean_reference","vwap_reference")
GROUPS=tuple((f,) for f in FACTORS)+tuple(combinations(FACTORS,2))
RULES=tuple(product(WINDOWS,GROUPS,(.5,1.0),("normal","reverse")))
HORIZONS=(5,21,63)
COSTS=(.0025,.005)
N=len(RULES)

def sign(value,cut):
    return int(value>cut)-int(value < -cut)

def values(g,known,n,t):
    ix=known[-(n+1):]
    if len(ix)!=n+1 or not all(i in g.index for i in ix):return {}
    x=g.loc[ix,"close"]
    if not all(math.isfinite(float(v)) and v>0 for v in x):return {}
    p=x.iloc[:-1];c=float(x.iloc[-1])
    out={"pct":sign(c/float(p.iloc[0])-1,.01*t),"mean_reference":sign(c/float(p.mean())-1,.005*t)}
    sd=float(p.std(ddof=0))
    if sd>0:out["zscore"]=sign((c-float(p.mean()))/sd,t)
    if {"high","low","volume"}.issubset(g):
        v=g.loc[ix[:-1],"volume"];h=g.loc[ix[:-1],"high"];l=g.loc[ix[:-1],"low"]
        if all(math.isfinite(float(i)) and i>=0 for i in v) and float(v.sum())>0 and all(math.isfinite(float(i)) and i>0 for i in list(h)+list(l)):
            ref=float((((h+l+p)/3)*v).sum()/v.sum())
            if ref>0:out["vwap_reference"]=sign(c/ref-1,.005*t)
    return out

def masks(g,known):
    available=positive=negative=0;cache={}
    for i,(n,group,t,mode) in enumerate(RULES):
        k=(n,t)
        if k not in cache:cache[k]=values(g,known,n,t)
        vals=cache[k]
        if any(f not in vals for f in group):continue
        side=vals[group[0]] if all(vals[f]==vals[group[0]] for f in group) else 0
        if mode=="reverse":side=-side
        available|=1<<i
        if side>0:positive|=1<<i
        if side<0:negative|=1<<i
    return [format(x,"x") for x in (available,positive,negative)]

def members(bits):
    while bits:
        low=bits&-bits;yield low.bit_length()-1;bits^=low

def advance(state,universe,hist,session,add_sessions,sessions_between):
    day=pd.Timestamp(session).normalize();stamp=str(day.date())
    reg=state.setdefault(VERSION,{"assets":{},"aggregates":{},"schema":VERSION})
    for ticker in sorted(set(universe)):
        track=reg["assets"].setdefault(ticker,{"last_checked":None,"pending":{},"source_status":"WAITING_PRICE"})
        frame=hist.get(ticker)
        if frame is None or frame.empty:
            track["source_status"]="WAITING_PRICE";continue
        frame=frame.loc[(frame.index<=day)&~frame.index.duplicated(keep=False)].sort_index().copy()
        if "close" not in frame or day not in frame.index:continue
        for col in ("close","high","low","volume"):
            if col in frame:frame[col]=pd.to_numeric(frame[col],errors="coerce")
        track["source_status"]="OBSERVED"
        for h in HORIZONS:
            key=str(h);p=track["pending"].get(key)
            if p and day>=pd.Timestamp(p["exit"]):
                a,b=(frame["close"].get(pd.Timestamp(p[k])) for k in ("entry","exit"))
                valid=all(x is not None and math.isfinite(float(x)) and x>0 for x in (a,b))
                avail,pos,neg=(int(x,16) for x in p["masks"])
                for i in members(avail):
                    # Aggregate by rule and horizon rather than retaining
                    # 500 copies of every identical source series.
                    agg=reg["aggregates"].setdefault(f"{h}/{i}",[0,0,0,0.,0.,0.])
                    if not valid:agg[2]+=1;continue
                    side=int(bool(pos&(1<<i)))-int(bool(neg&(1<<i)))
                    gross=side*(float(b)/float(a)-1);agg[0]+=1;agg[1]+=bool(side)
                    agg[3]+=gross;agg[4]+=gross-abs(side)*COSTS[0];agg[5]+=gross-abs(side)*COSTS[1]
                del track["pending"][key]
        if track["last_checked"]==stamp:continue
        ix=list(sessions_between(day-pd.Timedelta(days=600),day))
        if not ix or ix[-1]!=day:continue
        encoded=masks(frame,ix)
        track["available_rules"]=int(encoded[0],16).bit_count()
        track["last_checked"]=stamp
        if not int(encoded[0],16):continue
        entry=str(add_sessions(day,1).date())
        for h in HORIZONS:
            key=str(h)
            if key not in track["pending"]:
                track["pending"][key]={"registered":stamp,"entry":entry,"exit":str(add_sessions(day,h+1).date()),"masks":encoded}
    return {"schema":VERSION,"planned_per_asset":N*len(HORIZONS),
            "registered_assets":len(reg["assets"]),"available_rules":sum(r.get("available_rules",0) for r in reg["assets"].values()),
            "pending_cohorts":sum(len(r["pending"]) for r in reg["assets"].values()),
            "exact_marks":sum(r[0] for r in reg["aggregates"].values()),"active_marks":sum(r[1] for r in reg["aggregates"].values()),
            "missing_marks":sum(r[2] for r in reg["aggregates"].values()),"paper_approved":False,"live_allowed":False}
