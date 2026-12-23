"""Read-only Spot reference, validated USD-M partitions and exact comparisons."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from analysis.futures import validate,aggregate,compare
from collectors.futures_config import (ROOT,PRICES,KINDS,MEASURES,MINUTE,DAY,digest,load,parquet,
                                       partition,save,space)
from collectors.futures_history import gaps
from collectors.futures_resume import checkpoint
from collectors.rebuild_features_v2 import feature,audit,version
from collectors.futures_rest import Failure

INTERVALS = ("5m","15m","30m","1h","4h","1d","1w","1mo")


def spot_data(spot):
    manifest = load(ROOT.parent/"v2"/"checkpoints"/(spot+"_1m.json"))
    files = [feature(spot,"1m"),audit(spot,"1m")]
    if manifest["signature"]["config"]!=version("continuity") or manifest["hashes"][:2]!=[digest(p) for p in files]:
        raise ValueError("Unverified Spot reference")
    f = pd.read_parquet(files[0],columns=["close_time","close"])
    valid = pd.read_parquet(files[1],columns=["valid"]).valid
    return f.loc[valid].rename(columns={"close_time":"event_time"}).assign(
        available_time=lambda z:z.event_time+1).reset_index(drop=True)


def prepare(meta,cutoff):
    symbol = meta["futures_symbol"]
    spot = spot_data(meta["spot_symbol"])
    months = sorted({p.stem for kind in KINDS for p in (ROOT/"raw"/kind/symbol).glob("*/*.parquet")})
    summary,missing,stats,outputs = [],[],[],{}
    previous = {}
    depths = ROOT/"metadata"/(symbol+"-depth.json")
    first = load(depths) if depths.exists() else {}
    inventory = load(ROOT/"manifests"/(symbol+".json"))
    if inventory.get("metrics"):
        first["metrics"] = pd.Timestamp(min(inventory["metrics"]),tz="UTC").value//1000000
    config = dict(engine=[digest(Path(p)) for p in ("analysis/futures.py","analysis/data_quality.py",
                   "collectors/futures_prepare.py")],spot=load(ROOT.parent/"v2"/"checkpoints"/(meta["spot_symbol"]+"_1m.json"))["hashes"],
                   multiplier=meta["contract_multiplier"],symbol=symbol,onboard=meta["onboard_date"],depth=first)
    def store(folder,kind,month,f):
        p = partition(folder,kind,symbol,month)
        parquet(p,f)
        outputs[p.relative_to(ROOT).as_posix()] = dict(rows=len(f),sha256=digest(p))
    for month in months:
        space()
        data = {}
        begin = pd.Timestamp(month+"-01",tz="UTC")
        start = max(begin.value//1000000,meta["onboard_date"])
        stop = min((begin+pd.offsets.MonthBegin()).value//1000000,cutoff)
        # Include next month for the last UTC week, and the previous state for segment numbering.
        cache = ROOT/"checkpoints"/"prepared"/symbol/(month+".json")
        nxt_month = (begin+pd.offsets.MonthBegin()).strftime("%Y-%m")
        inputs = [checkpoint(k,symbol,month) for k in KINDS]+[checkpoint("klines",symbol,nxt_month)]
        fingerprint = [digest(p) if p.exists() else None for p in inputs]
        signature = dict(config=config,inputs=fingerprint,month=month,previous=json.loads(json.dumps(previous)),
                         cutoff=min(cutoff,(begin+pd.offsets.MonthBegin()).value//1000000+7*DAY))
        if cache.exists():
            saved = load(cache)
            if (saved["signature"]==signature and all((ROOT/p).exists() and digest(ROOT/p)==r["sha256"]
                    for p,r in saved["outputs"].items()) and all(
                    digest(partition("raw",k,symbol,month))==load(checkpoint(k,symbol,month))["hash"]
                    for k in KINDS if checkpoint(k,symbol,month).exists())):
                previous = saved["previous"]
                summary.extend(saved["summary"])
                missing.extend(saved["missing"])
                stats.extend(saved["stats"])
                outputs.update(saved["outputs"])
                continue
        counts = len(summary),len(missing),len(stats)
        before = set(outputs)
        for kind in KINDS:
            path = partition("raw",kind,symbol,month)
            if not path.exists():
                continue
            state = load(checkpoint(kind,symbol,month))
            if state["symbol"]!=symbol or state["month"]!=month or state["kind"]!=kind or digest(path)!=state["hash"]:
                raise Failure("corrupted_partition",str(path))
            f = pd.read_parquet(path)
            if len(f)!=state["rows"] or f.event_time.duplicated().any() or not f.event_time.is_monotonic_increasing:
                raise ValueError("Rows or event sequence")
            q = validate(f,kind,meta,cutoff)
            key = "open_time" if kind in PRICES else "event_time"
            step = MINUTE if kind in PRICES else 300000
            if kind in previous:
                last,segment = previous[kind]
                contiguous = q.valid.iloc[0] and f[key].iloc[0]==last+step and kind!="funding"
                if kind=="funding":
                    contiguous = q.valid.iloc[0] and abs(f[key].iloc[0]-last-f.funding_interval_hours.iloc[0]*3600000)<60000
                q.loc[q.valid,"segment"] += segment-int(contiguous)
                q.loc[0,"sequence_break"] = not contiguous
            valid = f[q.valid].copy()
            if len(valid):
                previous[kind] = (int(valid[key].iloc[-1]),int(q.segment.max()))
            store("quality",kind,month,q)
            valid["segment"] = q.segment[q.valid]
            data[kind] = valid
            if kind=="metrics":
                for folder,cols in (("open_interest",MEASURES[:2]),("long_short",MEASURES[2:5]),("taker_ratio",MEASURES[5:])):
                    store("raw",folder,month,valid[["event_time","available_time",*cols]])
            if kind=="funding":
                prior = previous.get("last_funding_event")
                valid["observed_interval_hours"] = valid.event_time.diff()/3600000
                if len(valid):
                    if prior is not None:
                        valid.loc[valid.index[0],"observed_interval_hours"] = (valid.event_time.iloc[0]-prior)/3600000
                    previous["last_funding_event"] = int(valid.event_time.iloc[-1])
            store("processed",kind,month,valid)
            observed_start = min(first.get(kind,start),int(f[key].min()))
            available_start = max(start,observed_start)
            a,b = ((available_start+step-1)//step)*step,stop//step*step
            expected = max(0,(b-a)//step) if kind!="funding" else None
            for col in (["metrics",*MEASURES] if kind=="metrics" else [kind]):
                sample = valid if col==kind else valid[valid[col].notna()]
                raw_count = len(f) if col==kind else int(f[col].count())
                summary.append(dict(symbol=symbol,data_type=col,month=month,expected_rows=expected,
                    downloaded_rows=raw_count,valid_rows=len(sample),invalid_rows=raw_count-len(sample),
                    missing_rows=None if expected is None else max(0,expected-len(sample)),
                    earliest=sample[key].min(),latest=sample[key].max(),duplicates=state["duplicates"],
                    disk_bytes=path.stat().st_size if col==kind else 0,
                    **{k:int(q[k].sum()) for k in q.select_dtypes("bool") if k!="valid"}))
                if expected:
                    for left,right in gaps(sample[key],a,b,step):
                        missing.append(dict(symbol=symbol,data_type=col,start_ms=left,end_exclusive_ms=right,
                                            missing_rows=(right-left)//step,reason="unverified_or_invalid_coverage"))
        if "klines" not in data or data["klines"].empty:
            continue
        trade = data["klines"]
        for tf in INTERVALS:
            raw = trade
            if tf=="1w":
                nxt = partition("raw","klines",symbol,(begin+pd.offsets.MonthBegin()).strftime("%Y-%m"))
                if nxt.exists():
                    tail = pd.read_parquet(nxt)
                    tail = tail[tail.open_time<stop+7*DAY]
                    if len(tail):
                        raw = pd.concat([trade,tail[validate(tail,"klines",meta,cutoff).valid]],ignore_index=True)
            bars = aggregate(raw,tf)
            bars = bars[(bars.open_time>=begin.value//1000000)&(bars.open_time<stop)&(bars.close_time<cutoff)]
            store("processed","klines_"+tf,month,bars)
            summary.append(dict(symbol=symbol,data_type="klines_"+tf,month=month,expected_rows=len(bars),
                downloaded_rows=len(bars),valid_rows=int(bars.complete.sum()),invalid_rows=int((~bars.complete).sum()),
                missing_rows=int((~bars.complete).sum()),earliest=bars.open_time[ bars.complete].min(),
                latest=bars.open_time[bars.complete].max(),incomplete=int((~bars.complete).sum())))
        lo,hi = np.searchsorted(spot.available_time,[start,stop+1])
        comparison = compare(trade,spot.iloc[lo:hi],data.get("mark_price",pd.DataFrame()),
                             data.get("index_price",pd.DataFrame()),meta["contract_multiplier"])
        if comparison.decision_time.duplicated().any() or np.isinf(comparison.to_numpy()).any():
            raise ValueError("Invalid comparison")
        store("processed","basis",month,comparison)
        stats.append(dict(symbol=symbol,month=month,rows=len(comparison),synchronized=int(comparison.basis_percent.count()),
                          mean_basis_percent=comparison.basis_percent.mean(),mean_spread_percent=comparison.mark_index_spread_percent.mean()))
        def records(rows):
            return json.loads(pd.DataFrame(rows).to_json(orient="records",double_precision=15))
        save(cache,dict(signature=signature,previous=previous,summary=records(summary[counts[0]:]),
                 missing=records(missing[counts[1]:]),stats=records(stats[counts[2]:]),
                 outputs={k:outputs[k] for k in set(outputs)-before}))
    save(ROOT/"manifests"/(symbol+"-processed.json"),outputs)
    return summary,missing,stats

