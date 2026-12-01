"""Research-only independent short-window price marks on adjusted source.
A market cross-section or 260-session admission gate never controls this lane.
No orders and no backfilled registrations.
"""
import math
import pandas as pd

WINDOWS=(5,21,63,126,252)

def advance(state,universe,hist,session,add_sessions,sessions_between):
    day=pd.Timestamp(session).normalize()
    clock=str(day.date())
    reg=state.setdefault("short_history_research",{"assets":{},"scope":"RESEARCH_ONLY_NO_ORDERS"})
    for ticker in sorted(set(universe)):
        track=reg["assets"].setdefault(ticker,{"rules":{},"last_checked":None})
        g=hist.get(ticker)
        if g is None or g.empty:
            track["status"]="WAITING_PRICE"
            continue
        prices=pd.to_numeric(g["close"],errors="coerce").sort_index()
        prices=prices.loc[(prices.index<=day)&~prices.index.duplicated(keep=False)]
        track["last_checked"]=clock
        track["bars"]=len(prices)
        for n in WINDOWS:
            for reverse in (False,True):
                key=f"mom_{n}"+("_reverse" if reverse else "")
                cell=track["rules"].setdefault(key,{"n":0,"missing":0,"sum_signed_gross":0.0,"pending":None,"status":"WAITING_WARMUP"})
                row=cell["pending"]
                if row:
                    entry,exit_=pd.Timestamp(row["entry"]),pd.Timestamp(row["exit"])
                    if day<exit_:continue
                    a,b=prices.get(entry),prices.get(exit_)
                    if a is not None and b is not None and all(math.isfinite(float(x)) and x>0 for x in (a,b)):
                        cell["n"]+=1;cell["sum_signed_gross"]+=row["side"]*(float(b)/float(a)-1)
                    else:
                        cell["missing"]+=1
                    cell["pending"]=None
                    cell["last_settled"]=str(exit_.date())
                if cell.get("last_registered")==clock:continue
                if len(prices)<n+1 or day not in prices.index:continue
                required=list(sessions_between(day-pd.Timedelta(days=2*n+40),day))[-(n+1):]
                if len(required)!=n+1:continue
                if any(t not in prices.index or not math.isfinite(float(prices[t])) or prices[t]<=0 for t in required):continue
                ret=float(prices[day]/prices[required[0]]-1)
                side=int(ret>0)-int(ret<0)
                cell["pending"]={"registered":clock,"entry":str(add_sessions(day,1).date()),
                    "exit":str(add_sessions(day,21).date()),"side":-side if reverse else side}
                cell["last_registered"]=clock;cell["status"]="OBSERVING"
        track["status"]="OBSERVED"
    return {"registered_assets":len(reg["assets"]),"status":"RESEARCH_ONLY_NO_ORDERS",
            "waiting_assets":sum(x.get("status")=="WAITING_PRICE" for x in reg["assets"].values()),
            "rules":sum(len(x["rules"]) for x in reg["assets"].values())}
