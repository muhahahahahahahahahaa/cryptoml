"""Streaming verification before commit and digest verification after publication."""
from contextlib import ExitStack
from collectors.rebuild_features_v2 import (RAW,ROOT,PAIRS,CANDLE_LIMITS,feature,paths,source_path,
    downstream,contexts,MTFStream,Feed,Metrics,gated,audit,chart,version,digest,pq,pa,np,pd,json,
    FRAMES,REPORTS,NAMES)
from analysis.chart_patterns import PATTERNS


def check_feed(s,t,files):
    with ExitStack() as stack:
        def batches(p,cols=None):
            return stack.enter_context(pq.ParquetFile(p)).iter_batches(49153,columns=cols)
        if pq.read_schema(files[0])!=pq.read_schema(source_path(s,t)) or len(pq.read_schema(files[0]))!=124:
            raise ValueError("Schema mismatch")
        it = [batches(source_path(s,t),RAW),batches(files[0]),batches(files[1])]
        confirmed = 0
        if t in FRAMES:
            it.append(batches(files[2]))
        for raw,body,flags,*extra in zip(*it,strict=True):
            if not raw.equals(body.select(RAW)) or not flags.select([0,1]).equals(raw.select(["open_time","close_time"])):
                raise ValueError("Original fields changed")
            q = flags.to_pandas()
            invalid = ~q.valid.to_numpy()
            if invalid.any() and any(a.filter(pa.array(invalid)).null_count!=int(invalid.sum()) for a in body.columns[10:]):
                raise ValueError("Quarantine leaked")
            f = body.select(["return_1","return_5","obv","ema_200","atr_14"]).to_pandas()
            if f.loc[q.restart,["return_1","return_5","ema_200","atr_14"]].notna().any().any() or (f.obv[q.restart]!=0).any():
                raise ValueError("Reset failure")
            if extra:
                b = extra[0]
                if b.num_columns!=32 or not b.select([0,1]).equals(flags.select([0,1])):
                    raise ValueError("Chart keys")
                a = b.to_pandas()
                if a.loc[invalid,list(PATTERNS)].notna().any().any():
                    raise ValueError("Invalid chart")
                confirmed += int(a.chart_pattern_count.sum())
        if t in FRAMES:
            events = pq.read_table(files[3],columns=["status","formation_time","confirmation_time","pattern_id"]).to_pandas()
            hits = events[events.status=="confirmed"]
            if len(hits)!=confirmed or hits.pattern_id.duplicated().any() or (hits.formation_time>=hits.confirmation_time).any():
                raise ValueError("Chart event mismatch")


def check_mtf(s,files,cutoff):
    stream = MTFStream(s,contexts(s),as_of_ms=cutoff)
    metrics = Metrics(s)
    with ExitStack() as stack:
        it = [stack.enter_context(pq.ParquetFile(p)).iter_batches(40961)
              for p in [feature(s,"15m"),audit(s,"15m"),chart(s,"15m"),*files]]
        for base,q,flags,m,r,log in zip(*it,strict=True):
            if (m.num_columns!=196 or r.num_columns!=226 or not m.select(range(124)).equals(base)
                    or not r.select(range(196)).equals(m) or not r.select(range(196,226)).equals(flags.select(range(2,32)))):
                raise ValueError("Downstream mismatch")
            f,a = stream.update(Feed(s,"15m",gated(base.to_pandas(),q.to_pandas())))
            pd.testing.assert_frame_equal(f.iloc[:,124:],m.to_pandas().iloc[:,124:],check_exact=True)
            pd.testing.assert_frame_equal(a,log.to_pandas(),check_exact=True)
            metrics.add(f,a)
    metrics.finish()


def verify(policy="continuity"):
    cfg = version(policy)
    for s in PAIRS:
        for t in [*CANDLE_LIMITS,None]:
            if t is None:
                inputs = [p for u in FRAMES for p in paths(s,u)[:2]]+[chart(s,"15m"),REPORTS/"mtf_statistics.csv"]
                files,key = downstream(s),"mtf"
            else:
                inputs = [source_path(s,t)]
                if t!="1m":
                    inputs.append(source_path(s,"1m"))
                if t in FRAMES:
                    from collectors.chart_features import outputs
                    inputs.append(outputs(s,t)[0])
                files,key = paths(s,t),feature(s,t).stem
            name = s+"_"+key
            saved = json.loads((ROOT/"checkpoints"/(name+".json")).read_text())
            if (saved["signature"]!=dict(config=cfg,key=name,inputs=[digest(p) for p in inputs])
                    or saved["hashes"]!=[digest(p) for p in files]):
                raise ValueError("Stale checkpoint "+name)
        print("Verified",s,flush=True)
    for name in NAMES:
        frame = pd.read_csv(REPORTS/(name+".csv"))
        if frame.groupby(["symbol","timeframe"]).ngroups!=(7 if name==NAMES[-1] else 63):
            raise ValueError("Report coverage "+name)


if __name__=="__main__":
    verify()

