"""V2 lineage, exact replay and independent research preservation checks."""
from contextlib import ExitStack
import json
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from collectors.rebuild_features_v2 import version,feature,audit,downstream,digest,ROOT
from collectors.volume_features import (batches,minutes,CONFIG,COLUMNS,VolumeStream,FRAMES,PAIRS,
                                         destinations,REPORTS,NAMES)
from collectors.verify_mtf import CSVRows


def inputs(s,t):
    result = [feature(s,t),audit(s,t)]
    if t=="15m":
        result.append(downstream(s)[1])
    return result


def verified(s,t):
    def load(key):
        item = json.loads((ROOT/"checkpoints"/(s+"_"+key+".json")).read_text())
        signature = item["signature"]
        if signature["key"]!=s+"_"+key or signature["config"]!=version("continuity"):
            raise ValueError("V2 continuity checkpoint required")
        return item
    expected = load(t)["hashes"][:2]
    if t=="15m":
        mtf = load("mtf")
        if mtf["signature"]["inputs"][:8]!=[v for u in FRAMES for v in load(u)["hashes"][:2]]:
            raise ValueError("Stale research lineage")
        expected.append(mtf["hashes"][1])
    if expected!=[digest(p) for p in inputs(s,t)]:
        raise ValueError("V2 fingerprint mismatch "+s+t)
    return expected


def replay(s,t,minute,files,cfg=CONFIG):
    stream = VolumeStream(s,t,cfg)
    n = 0
    with ExitStack() as stack:
        def read(p):
            return stack.enter_context(pq.ParquetFile(p)).iter_batches(40961)
        volume = read(files[0])
        if t=="15m":
            merged = read(files[1])
            if len(files)==3:
                reader = CSVRows(files[2],pq.read_schema(files[1]))
                stack.callback(reader.reader.close)
        for f,q,original in batches(stack,s,t,40961):
            flags,errors = stream.update(f,q,minute)
            actual = next(volume)
            if (actual.num_columns!=42 or not actual.select([0,1]).equals(pa.RecordBatch.from_pandas(
                f[["open_time","close_time"]],preserve_index=False)) or not actual.select(list(COLUMNS)).equals(
                    pa.RecordBatch.from_pandas(flags,preserve_index=False))):
                raise ValueError("Volume replay")
            if (not flags.delta_ratio.dropna().between(-1.0000000001,1.0000000001).all()
                    or flags.loc[~q.valid].notna().any().any()
                    or (flags.vp_poc>flags.vp_vah).any() or (flags.vp_poc<flags.vp_val).any()
                    or np.isinf(flags.to_numpy(dtype=float,na_value=np.nan)).any()):
                raise ValueError("Output bounds")
            if t=="15m":
                b = next(merged)
                if (b.num_columns!=266 or not b.select(range(226)).equals(original)
                        or not b.select(list(COLUMNS)).equals(actual.select(list(COLUMNS)))):
                    raise ValueError("226-column preservation")
                if len(files)==3:
                    reader.compare(b)
            n += len(f)
        if next(volume,None) or (t=="15m" and next(merged,None)):
            raise ValueError("Extra output rows")
        if len(files)==3:
            reader.finish()
    return n


def verify(cfg=CONFIG):
    from collectors.resume_volume import signature,journal,reusable
    for s in PAIRS:
        hashes = verified(s,"1m")
        for t in FRAMES:
            entry = json.loads(journal(s,t).read_text())
            files = destinations(s,t,entry["export"])
            if not reusable(entry,signature(s,t,cfg,hashes,verified(s,t)),files):
                raise ValueError("Stale volume files "+s+t)
        print(s,"verified",flush=True)
    for name in NAMES:
        f = pd.read_csv(REPORTS/(name+".csv"))
        if f.groupby(["symbol","timeframe"]).ngroups!=28:
            raise ValueError(name)
    print("Verified 28 volume feeds and seven 266-column research files")


if __name__=="__main__":
    verify()

