"""Inventory and collect public UM archives. Run via collectors.futures_update."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import time

import numpy as np
import pandas as pd
from collectors.futures_config import (ROOT,KINDS,PRICES,DAY,MINUTE,MEASURES,save,load,space,now,partition)
from collectors.futures_archive import catalog,fetch
from collectors.futures_rest import Failure,pages,METRIC_API
from collectors.futures_metrics import parse
from collectors.futures_resume import cached,publish


def inventory(client,meta,workers):
    symbol = meta["futures_symbol"]
    jobs = [(k,p) for k in KINDS for p in ("monthly","daily")
            if not (p=="daily" and k=="funding") and not (p=="monthly" and k=="metrics")]
    def listing(task):
        k,p = task
        return k,catalog(client,k,symbol,p)
    result = {k:{} for k in KINDS}
    with ThreadPoolExecutor(workers) as pool:
        for k,items in pool.map(listing,jobs):
            result[k].update(items)
    save(ROOT/"manifests"/(symbol+".json"),result)
    return result


def select(items,month):
    return {d:v for d,v in items.items() if d==month or (d.startswith(month+"-") and month not in items)}


def gaps(values,start,end,step):
    times = np.unique(np.asarray(values,dtype="int64"))
    times = times[(times>=start)&(times<end)&(times%step==0)]
    edges = np.r_[start-step,times,end]
    return [(int(edges[i]+step),int(edges[i+1])) for i in np.flatnonzero(np.diff(edges)>step)]


def supplement(client,kind,symbol,f,start,end,records):
    pieces = [f] if len(f) else []
    key = "open_time" if kind in PRICES else "event_time"
    if kind=="funding":
        # Archived settlement frequency takes precedence. Query uncovered tails and anomalous gaps.
        ranges = [(start,end)] if not len(f) else []
        if len(f):
            ts = f.event_time.sort_values().to_numpy()
            edges = np.r_[start-1,ts,end]
            ranges = [(int(a+1),int(b)) for a,b in zip(edges,edges[1:]) if b-a>8*3600000+60000]
            if end>now()-DAY:
                ranges.append((int(ts[-1]+1),end))
    else:
        step = MINUTE if kind in PRICES else 300000
        start = ((start+step-1)//step)*step
        end = end//step*step
        ranges = gaps(f[key] if len(f) else [],start,end,step)
    for a,b in ranges:
        if kind=="metrics" and b<now()-30*DAY:
            continue
        for route in (METRIC_API if kind=="metrics" else [kind]):
            began = time.monotonic()
            for url,rows in pages(client,route,symbol,a,b):
                data = json.dumps(rows,separators=(",",":")).encode()
                records.append(dict(source="REST",source_url=url,checksum=hashlib.sha256(data).hexdigest(),
                    checksum_status="local_digest",row_count=len(rows),retrieved_at=now(),
                    duration=time.monotonic()-began,bytes=len(data),archive_date=None))
                began = time.monotonic()
                if rows:
                    block = parse(route,symbol,rows)
                    pieces.append(block[(block[key]>=a)&(block[key]<b)])
    if not pieces:
        return f
    if kind=="metrics":
        data = pd.concat(pieces,ignore_index=True).groupby(key,as_index=False).first()
        return data.reindex(columns=[key,*MEASURES,"available_time"])
    return pd.concat(pieces,ignore_index=True)


def collect(client,meta,kind,month,items,until,pool,recover=False):
    symbol = meta["futures_symbol"]
    begin = pd.Timestamp(month+"-01",tz="UTC")
    start = max(meta["onboard_date"],begin.value//1000000)
    stop = min(until,(begin+pd.offsets.MonthBegin()).value//1000000)
    if start>=stop:
        return
    selected = select(items,month)
    rest_start = max(start,meta.get("first_rest",{}).get(kind,0))
    keys = {k:v["etag"] for k,v in selected.items()}
    if not recover and cached(kind,symbol,month,keys,stop):
        return
    parts,records,failures = [],[],[]
    tasks = selected
    for date,task in tasks.items():
        try:
            blob,record = fetch(client,task)
            frame = parse(kind,symbol,blob,True)
            records.append(dict(record,archive_date=date,row_count=len(frame)))
            parts.append(frame)
        except Failure as exc:
            if exc.status in ("rate_limited","access_restricted","network_outage"):
                raise
            failures.append(dict(status=exc.status,date=date,detail=str(exc)))
    f = pd.concat(parts,ignore_index=True) if parts else pd.DataFrame()
    key = "open_time" if kind in PRICES else "event_time"
    duplicates = 0
    if len(f):
        f = f[(f[key]>=begin.value//1000000)&(f[key]<stop)].copy()
        duplicates = int(f[key].duplicated().sum())
        f = f.drop_duplicates(key)
    if not failures:
        try:
            if rest_start<stop:
                f = supplement(client,kind,symbol,f,rest_start,stop,records)
        except Failure as e:
            if e.status in ("rate_limited","access_restricted","network_outage"):
                raise
            failures.append(dict(status=e.status,date=month,detail=str(e)))
    status = ROOT/"manifests"/kind/symbol/(month+".json")
    if failures or f.empty:
        save(status,dict(failures=failures or [dict(status="unavailable_history",date=month)],sources=records))
        if failures:
            print(symbol,kind,month,failures[0],flush=True)
        if f.empty:
            return
    else:
        save(status,dict(failures=[],sources=[]))
    duplicates += int(f[key].duplicated().sum())
    f = f.drop_duplicates(key).sort_values(key).reset_index(drop=True)
    if kind=="metrics":
        f = f.reindex(columns=["event_time",*MEASURES,"available_time"])
    target = partition("raw",kind,symbol,month)
    if target.exists():
        old = pd.read_parquet(target)
        if not old[key].isin(f[key]).all():
            raise Failure("coverage_regression",str(target))
    publish(f,kind,symbol,month,keys,stop,records,failures,duplicates)


def schedule(meta,kind,items,cutoff,month=None,recent=False):
    first = pd.Timestamp(meta["onboard_date"],unit="ms",tz="UTC").strftime("%Y-%m")
    last = pd.Timestamp(cutoff,unit="ms",tz="UTC").strftime("%Y-%m")
    if month:
        return [month] if first<=month<=last else []
    if recent:
        first = max(first,pd.Timestamp(cutoff-2*DAY,unit="ms",tz="UTC").strftime("%Y-%m"))
    if kind=="metrics":
        earliest = min(items,default=last)[:7]
        first = max(first,min(earliest,pd.Timestamp(cutoff-29*DAY,unit="ms",tz="UTC").strftime("%Y-%m")))
    if kind in PRICES and items and meta.get("first_rest",{}).get(kind):
        earliest = pd.Timestamp(meta["first_rest"][kind],unit="ms",tz="UTC").strftime("%Y-%m")
        first = max(first,min(earliest,min(items)[:7]))
    return [str(p) for p in pd.period_range(first,last,freq="M")]


