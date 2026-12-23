"""Binance USD-M Spot-isolated backfill, recovery and optional foreground scheduler."""
import argparse
import time
import shutil
from concurrent.futures import ThreadPoolExecutor

from collectors.futures_config import ROOT,DATA,PAIRS,KINDS,DAY,load,space,save,now
from collectors.futures_metadata import snapshot
from collectors.futures_rest import Public,Failure
from collectors.futures_history import inventory,schedule,select,collect
from collectors.futures_verify import run,report,availability


def execute(args):
    if args.mode=="verify":
        return run()
    client = Public()
    started = time.monotonic()
    try:
        mappings,cutoff = snapshot(client)
        plan = []
        size = count = 0
        for meta in mappings:
            s = meta["futures_symbol"]
            if args.symbol and args.symbol not in (s,meta["spot_symbol"]):
                continue
            manifest = ROOT/"manifests"/(s+".json")
            reuse = manifest.exists() and (args.cached_inventory or time.time()-manifest.stat().st_mtime<21600)
            listing = load(manifest) if reuse and args.mode!="dry-run" else inventory(client,meta,args.workers)
            first = {}
            for kind in KINDS:
                if kind=="metrics":
                    continue
                params = {"pair" if kind=="index_price" else "symbol":s,"limit":1,"startTime":meta["onboard_date"]}
                if kind!="funding":
                    params["interval"] = "1m"
                hits = client.api("/fapi/v1/"+KINDS[kind],**params)
                if hits:
                    first[kind] = int(hits[0]["fundingTime"] if kind=="funding" else hits[0][0])
            meta["first_rest"] = first
            save(ROOT/"metadata"/(s+"-depth.json"),first)
            for kind,items in listing.items():
                for month in schedule(meta,kind,items,cutoff,args.month,args.mode=="recent"):
                    chosen = select(items,month)
                    size += sum(v["size"] for v in chosen.values())
                    count += len(chosen)
                    plan.append((meta,kind,month,items))
            print(s,"archive bounds",{k:(min(v,default=None),max(v,default=None)) for k,v in listing.items()},flush=True)
        if not plan:
            raise ValueError("No matching contract/month")
        print("Files",count,"compressed",size,"estimated total",size*7,"free",shutil.disk_usage(DATA).free,flush=True)
        report("symbol_mapping",mappings,"spot_symbol")
        report("availability",availability(mappings),"symbol")
        if args.mode=="dry-run":
            return
        space(size*7)
        with ThreadPoolExecutor(args.workers) as pool:
            def process(job):
                meta,kind,month,items = job
                collect(client,meta,kind,month,items,cutoff,None,args.mode=="recover")
            # Bound pending work so any ban or interruption stops the batch quickly.
            for i in range(0,len(plan),args.workers*4):
                jobs = plan[i:i+args.workers*4]
                print(i,len(plan),jobs[0][0]["futures_symbol"],jobs[0][1],jobs[0][2],round(time.monotonic()-started),flush=True)
                list(pool.map(process,jobs))
        run(cutoff)
        print("Elapsed",time.monotonic()-started)
    finally:
        client.close()


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode",choices=["dry-run","backfill","recent","recover","verify","schedule"])
    p.add_argument("--cached-inventory",action="store_true")
    p.add_argument("--symbol",choices=[*PAIRS,"1000SHIBUSDT"])
    p.add_argument("--month",type=lambda x:time.strftime("%Y-%m",time.strptime(x,"%Y-%m")))
    p.add_argument("--workers",type=int,choices=range(1,9),default=4)
    p.add_argument("--minutes",type=int,default=60)
    args = p.parse_args()
    if args.mode=="schedule":
        args.mode = "recent"
        while True:
            execute(args)
            time.sleep(max(args.minutes,5)*60)
    else:
        execute(args)



