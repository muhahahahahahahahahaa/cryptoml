"""Resume a local interrupted structure migration from fully verified temporary files."""
import json
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from analysis.market_structure import COLUMNS, FLAGS, INPUTS
from collectors.structure_features import (
    EVENTS, EVENT_SCHEMA, STATS, REPORTS, KEYS, Statistics, stage, target,
    temporary, commit, check_names, audit,
)
from collectors.verify_structure import independent, check_reports

JOURNAL = REPORTS / ".structure-progress.json"


def recover(path, saved, stats, cutoff, writer):
    # Only adopt files that passed the original two-pass replay before interruption.
    # Recheck every original column and recover the interrupted event log from flags.
    prior = {}
    with pq.ParquetFile(path) as src, pq.ParquetFile(saved) as cached:
        check_names(cached.schema_arrow.names)
        if cached.metadata.num_rows != src.metadata.num_rows:
            raise ValueError("Incomplete staged file")
        base = src.schema_arrow.names[:74]
        for original, block in zip(src.iter_batches(120000, columns=base),
                                   cached.iter_batches(120000), strict=True):
            if not original.equals(block.select(base)):
                raise ValueError("Changed source or wrong checkpoint")
            f, valid = independent(block.select(INPUTS + list(COLUMNS)), stats.code, cutoff, prior)
            stats.add(f,valid)
            t = block.column("open_time").to_numpy()
            end = block.column("close_time").to_numpy()
            parts = []
            for side, label in enumerate(("high", "low")):
                name = "swing_"+label
                active = f[name].to_numpy(dtype=bool,na_value=False)
                pivots = np.flatnonzero(active)
                origins = np.r_[prior.get("tail_t", np.zeros(3,dtype="int64")), t][pivots]
                prices = f["last_"+name].to_numpy()[pivots]
                old_time, old_price = prior.get(name,(-1, np.nan))
                all_origins = np.r_[old_time, origins]
                all_prices = np.r_[old_price, prices]
                prior[name] = all_origins[-1], all_prices[-1]
                for event in (name, FLAGS[8+side], FLAGS[10+side]):
                    ix = np.flatnonzero(f[event].to_numpy(dtype=bool,na_value=False))
                    if not len(ix):
                        continue
                    # Breaks refer to the prior identity even if a pivot confirms now.
                    indexes = np.searchsorted(pivots, ix, side="right" if event==name else "left")
                    parts.append(pd.DataFrame(dict(symbol=stats.pair,timeframe=stats.code,event=event,
                                  pivot_open_ms=all_origins[indexes],level=all_prices[indexes],
                                  confirmation_open_ms=t[ix],confirmation_close_ms=end[ix])))
            prior["tail_t"] = t[-3:].copy()
            if parts:
                log = pd.concat(parts).sort_values("confirmation_open_ms",kind="stable")
                writer.write_table(pa.Table.from_pandas(log,schema=EVENT_SCHEMA,preserve_index=False))


def run():
    start = time.perf_counter()
    audit()
    cutoff = time.time_ns()//1000000
    journal = json.loads(JOURNAL.read_text()) if JOURNAL.exists() else {}
    pending = []
    records = []
    for pair, code in KEYS:
        key = pair+"/"+code
        csv, parquet = [target(pair,code,ext) for ext in (".csv",".parquet")]
        sources = [csv,parquet]
        stamps = [p.stat() for p in sources]
        signature = [[s.st_size,s.st_mtime_ns] for s in stamps]
        entry = journal.get(key,{})
        if entry.get("signature") != signature:
            stats = Statistics(pair, code)
            csv_tmp = stage(csv,csv,stats,cutoff)
            event_tmp = temporary(EVENTS)
            with pq.ParquetWriter(event_tmp, EVENT_SCHEMA, compression="zstd") as writer:
                if "adopt" in entry:
                    parquet_tmp = parquet.with_name(entry["adopt"])
                    recover(parquet,parquet_tmp,stats,cutoff,writer)
                else:
                    parquet_tmp = stage(parquet,parquet,stats,cutoff,writer)
            entry = dict(signature=signature, csv=csv_tmp.name, pq=parquet_tmp.name,
                         log=event_tmp.name, record=stats.record())
            entry["sizes"] = [p.stat().st_size for p in (csv_tmp,parquet_tmp,event_tmp)]
            journal[key] = entry
            tmp = JOURNAL.with_suffix(".tmp")
            tmp.write_text(json.dumps(journal))
            tmp.replace(JOURNAL)
        paths = [csv.with_name(entry["csv"]),parquet.with_name(entry["pq"]),EVENTS.with_name(entry["log"])]
        if any(not p.name.endswith(".structure.tmp") for p in paths) or [p.stat().st_size for p in paths]!=entry["sizes"]:
            raise ValueError("Invalid checkpoint "+key)
        pending.extend(zip(paths[:2],sources,stamps))
        records.append(entry["record"])
        print(key,len(records),round(time.perf_counter()-start,1),flush=True)
    events, stats_path = temporary(EVENTS),temporary(STATS)
    with pq.ParquetWriter(events,EVENT_SCHEMA,compression="zstd") as writer:
        for key in KEYS:
            with pq.ParquetFile(EVENTS.with_name(journal["/".join(key)]["log"])) as pf:
                for batch in pf.iter_batches(100000):
                    writer.write_batch(batch)
    pd.DataFrame(records).to_csv(stats_path,index=False)
    check_reports(stats_path,events,KEYS)
    for tmp, dest in ((events,EVENTS),(stats_path,STATS)):
        pending.append((tmp,dest,dest.stat() if dest.exists() else None))
    commit(pending)
    for entry in journal.values():
        EVENTS.with_name(entry["log"]).unlink()
    JOURNAL.unlink()
    print("Recovery seconds",time.perf_counter()-start)


if __name__ == "__main__":
    run()
