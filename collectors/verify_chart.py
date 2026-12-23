"""Replay different chunk sizes and independently validate confirmed breakouts."""
from contextlib import ExitStack
from collectors.chart_features import (ChartStream,CONFIG,FIELDS,COLUMNS,STEPS,source,
    pa,pq,np,pd,digest,EVENT,outputs,REPORT_FILES,ROOT,json,PAIRS,FRAMES)
from collectors.verify_mtf import CSVRows


def verify_one(symbol,tf,paths,cutoff,config=CONFIG):
    stream = ChartStream(symbol,tf,config,as_of_ms=cutoff)
    log = pq.read_table(paths[-1])
    position = 0
    with ExitStack() as ctx:
        def read(path,columns=None):
            f = ctx.enter_context(pq.ParquetFile(path))
            return f.iter_batches(40961,columns=columns)
        charts = read(paths[0])
        if tf=="15m":
            full = read(paths[1])
            reader = CSVRows(paths[2],pq.read_schema(paths[1]))
            ctx.callback(reader.reader.close)
        for batch in read(source(symbol,tf),None if tf=="15m" else FIELDS):
            frame = batch.select(FIELDS).to_pandas()
            extra,events = stream.update(frame)
            check = pa.Table.from_pandas(pd.concat([frame[["open_time","close_time"]],extra],axis=1),
                                         preserve_index=False)
            if not pa.Table.from_batches([next(charts)]).equals(check):
                raise ValueError("Chart mismatch")
            if not log.slice(position,len(events)).equals(pa.Table.from_pylist(events,schema=EVENT)):
                raise ValueError("Lifecycle mismatch")
            position += len(events)
            times = frame.close_time.to_numpy()
            prices = frame.close.to_numpy()
            for e in events:
                if e["status"]!="confirmed":
                    continue
                t = e["confirmation_time"]
                j = np.searchsorted(times,t)
                d = e["direction"]
                m,b = e["upper" if d>0 else "lower"]
                level = m*(t//STEPS[tf])+b+d*config.breakout_buffer_atr*e["atr"]
                if not (max(e["pivot_confirmations"])<=e["formation_time"]<t and times[j]==t
                        and d*(prices[j]-level)>0 and extra[e["pattern_name"]].iat[j]==1
                        and config.minimum_pattern_quality<=e["quality"]<=1):
                    raise ValueError("Invalid confirmed breakout")
            if tf=="15m":
                result = next(full)
                if (result.num_columns!=226 or not result.select(range(196)).equals(batch) or
                    not pa.Table.from_batches([result.select(list(COLUMNS))]).equals(check.select(list(COLUMNS)))):
                    raise ValueError("Research mismatch")
                reader.compare(result)
        if tf=="15m":
            reader.finish()
        if position!=len(log) or next(charts,None) or (tf=="15m" and next(full,None)):
            raise ValueError("Trailing rows")
    return log.to_pandas()


def verify():
    from collectors.resume_chart import signature
    meta = json.loads((ROOT/"manifest.json").read_text())
    for s in PAIRS:
        for tf in FRAMES:
            entry = meta[s+tf]
            if entry["signature"]!=signature(s,tf) or entry["files"]!=[digest(p) for p in outputs(s,tf)]:
                raise ValueError("Modified input, config or output "+s+tf)
    if meta["reports"]!=[digest(p) for p in REPORT_FILES]:
        raise ValueError("Modified reports")
    stats = pd.read_csv(REPORT_FILES[0])
    log = pq.read_table(REPORT_FILES[1],columns=["status","pattern_id"]).to_pandas()
    confirmed = log[log.status=="confirmed"]
    if len(stats)!=560 or confirmed.pattern_id.duplicated().any() or len(confirmed)!=stats.confirmed.sum():
        raise ValueError("Report mismatch")
    print("Verified 28 datasets and 5 reports",len(confirmed),"confirmations")


if __name__=="__main__":
    verify()

