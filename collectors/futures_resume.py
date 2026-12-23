"""Dataset checkpoints bind archive inventory, schema and source fingerprints."""
from collectors.futures_config import ROOT,load,save,digest,VERSION,partition,parquet,now
import pyarrow.parquet as pq


def checkpoint(kind,symbol,month):
    return ROOT/"checkpoints"/kind/symbol/(month+".json")


def cached(kind,symbol,month,keys,until):
    path = checkpoint(kind,symbol,month)
    if not path.exists():
        return None
    state = load(path)
    if (state["version"]!=VERSION or state["keys"]!=keys or state["until"]<until or
            state.get("failures") or state.get("symbol")!=symbol):
        return None
    target = partition("raw",kind,symbol,month)
    if not target.exists() or digest(target)!=state["hash"]:
        return None
    if pq.read_metadata(target).num_rows!=state["rows"]:
        return None
    return state


def publish(f,kind,symbol,month,keys,until,sources,failures,duplicates):
    target = partition("raw",kind,symbol,month)
    if failures and target.exists():
        return
    parquet(target,f)
    state = dict(version=VERSION,symbol=symbol,market="usdm",kind=kind,month=month,keys=keys,
                 until=int(until),rows=len(f),hash=digest(target),sources=sources,failures=failures,
                 duplicates=int(duplicates),retrieved_at=now())
    save(checkpoint(kind,symbol,month),state)

