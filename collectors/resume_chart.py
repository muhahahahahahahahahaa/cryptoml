"""Checkpoint complete datasets. Publish only after successful replay."""
import argparse
import shutil
from dataclasses import asdict
from pathlib import Path
from collectors.chart_features import (CONFIG,ROOT,REPORT_FILES,PAIRS,FRAMES,EVENT,source,outputs,
    generate,diagnose,statistics,examples,html,digest,time,json,pd,pq)
from collectors.verify_chart import verify_one,verify
from collectors.structure_features import commit
from collectors.resume_mtf import manifest_path,dependencies
from collectors.mtf_features import CONFIG as MTF_CONFIG

STAGE = ROOT/".stage"


def signature(s,tf):
    src = source(s,tf)
    return dict(symbol=s,timeframe=tf,market="spot",venue="binance",version=1,
                config=json.dumps(asdict(CONFIG),sort_keys=True),schema=str(pq.read_schema(src)),
                source=digest(src),engine=digest(Path("analysis/chart_patterns.py")))


def reusable(entry,sig,paths):
    return (entry.get("signature")==sig and all(p.is_file() and not p.is_symlink() for p in paths)
            and entry.get("hashes")==[digest(p) for p in paths])


def run(pilot=False):
    start = time.perf_counter()
    STAGE.mkdir(parents=True,exist_ok=True)
    mtf = json.loads(manifest_path().read_text())
    free = shutil.disk_usage(ROOT).free
    budget = sum(source(s,"15m").stat().st_size for s in PAIRS)*9+2**30
    print("Free / budget bytes",free,budget,flush=True)
    if not pilot and free<budget:
        raise OSError("Insufficient disk")
    stats,checks,picks,pending,logs,journals = [],[],[],[],[],[]
    meta = {}
    def stage(tmp,dest):
        dest.parent.mkdir(exist_ok=True,parents=True)
        pending.append((tmp,dest,dest.stat() if dest.exists() else None))
    cutoff = time.time_ns()//1000000
    for s in (["BTCUSDT"] if pilot else PAIRS):
        if mtf[s]["signature"]!=dependencies(s,MTF_CONFIG):
            raise ValueError("Stale MTF "+s)
        for tf in (["15m"] if pilot else FRAMES):
            key = s+tf
            sig = signature(s,tf)
            if tf=="15m" and sig["source"]!=mtf[s]["digests"][0]:
                raise ValueError("Unverified MTF")
            dests = outputs(s,tf)
            paths = [STAGE/(key+str(i)+".tmp") for i in range(len(dests)+1)]
            journal = STAGE/(key+".json")
            journals.append(journal)
            entry = json.loads(journal.read_text()) if journal.exists() else {}
            if reusable(entry,sig,paths):
                metrics = entry["metrics"]
                events = pq.read_table(paths[-1]).to_pandas()
            else:
                metrics = generate(s,tf,paths,cutoff)
                events = verify_one(s,tf,paths,cutoff)
                entry = dict(signature=sig,hashes=[digest(p) for p in paths],metrics=metrics)
                tmp = journal.with_suffix(".new")
                tmp.write_text(json.dumps(entry))
                tmp.replace(journal)
            meta[key] = dict(signature=sig,files=entry["hashes"][:-1])
            logs.append(paths[-1])
            for tmp,dest in zip(paths,dests):
                stage(tmp,dest)
            stats.extend(statistics(s,tf,events,metrics))
            picks.extend(examples(s,tf,events))
            checks.append(diagnose(s,tf,cutoff))
            print(key,len(events),len(picks),"examples",round(time.perf_counter()-start,1),flush=True)
            if pilot:
                html(STAGE/"pilot.html",picks)
                print("Pilot bytes",sum(p.stat().st_size for p in paths),"confirmed",sum(r["confirmed"] for r in stats))
                return
    for dest in REPORT_FILES+[ROOT/"manifest.json"]:
        stage(STAGE/dest.name,dest)
    summary,log,quality,issues,report,manifest = [p[0] for p in pending[-6:]]
    table = pd.DataFrame(stats)
    table.to_csv(summary,index=False)
    table[["symbol","timeframe","pattern","confirmed","average_quality","average_duration",
           "average_height_atr","volume_confirmation_frequency"]].to_csv(quality,index=False)
    pd.DataFrame(checks).to_csv(issues,index=False)
    html(report,picks)
    with pq.ParquetWriter(log,EVENT,compression="zstd") as writer:
        for path in logs:
            writer.write_table(pq.read_table(path))
    if set(table.loc[table.confirmed>0,"pattern"])!={p["name"] for p in picks}:
        raise ValueError("Missing examples")
    if pq.read_metadata(log).num_rows!=sum(pq.read_metadata(p).num_rows for p in logs):
        raise ValueError("Lost events")
    meta["reports"] = [digest(t[0]) for t in pending[-6:-1]]
    manifest.write_text(json.dumps(meta,indent=2))
    for s in PAIRS:
        for tf in FRAMES:
            if signature(s,tf)!=meta[s+tf]["signature"]:
                raise ValueError("Source changed during run")
    commit(pending)
    verify()
    for path in journals+logs:
        path.unlink(missing_ok=True)
    print("Elapsed",time.perf_counter()-start)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot",action="store_true")
    run(parser.parse_args().pilot)

