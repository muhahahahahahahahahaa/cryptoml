"""Revalidate downloaded partitions and publish coverage reports."""
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from collectors.futures_config import (ROOT,REPORTS,KINDS,MEASURES,PRICES,load,digest,partition,atomic,now)
from collectors.futures_prepare import prepare


def report(name,rows,cols):
    f = rows if isinstance(rows,pd.DataFrame) else pd.DataFrame(rows)
    if not len(f.columns):
        f = pd.DataFrame(columns=cols.split())
    atomic(REPORTS/("futures_"+name+".csv"),lambda p:f.to_csv(p,index=False))


def availability(mappings):
    rows = []
    for meta in mappings:
        s = meta["futures_symbol"]
        path = ROOT/"manifests"/(s+".json")
        listing = load(path) if path.exists() else {}
        depth = ROOT/"metadata"/(s+"-depth.json")
        first = load(depth) if depth.exists() else {}
        for k in [*KINDS,*MEASURES]:
            group = "metrics" if k in MEASURES else k
            dates = sorted(listing.get(group,{}))
            rows.append(dict(symbol=s,data_type=k,archive_availability=("listed" if dates else
                "not_listed" if path.exists() else "not_checked"),earliest_archive=dates[0] if dates else None,
                latest_archive=dates[-1] if dates else None,archives=len(dates),
                first_rest_ms=first.get(k),first_rest_utc=pd.to_datetime(first.get(k),unit="ms",utc=True),
                prior_coverage="unknown before earliest observed source",
                rest_limit=("latest month, conservative 29d fetch" if group=="metrics" else
                    "bounded pagination, depth not guaranteed"),onboard_date=meta["onboard_date"]))
    return rows


def enrich():
    """Distinguish rejected native observations from absent source samples."""
    gaps = pd.read_csv(REPORTS/"futures_missing_intervals.csv")
    if not gaps.empty:
        gaps["start_utc"] = pd.to_datetime(gaps.start_ms,unit="ms",utc=True)
        gaps["end_exclusive_utc"] = pd.to_datetime(gaps.end_exclusive_ms,unit="ms",utc=True)
        gaps["reason"] = "no_valid_source_sample"
        gaps.loc[gaps.data_type.isin(MEASURES),"reason"] = "metric_unavailable"
        for (s,k,m),group in gaps[gaps.data_type.isin(PRICES)].groupby(
                ["symbol","data_type",gaps.start_utc.dt.strftime("%Y-%m")]):
            f = pd.read_parquet(partition("quality",k,s,m),columns=["event_time","valid"])
            rejected = f.loc[~f.valid,"event_time"].to_numpy()
            for row in group.itertuples():
                n = int(((rejected>=row.start_ms)&(rejected<row.end_exclusive_ms)).sum())
                gaps.loc[row.Index,"reason"] = ("invalid_record" if n==row.missing_rows else
                    "absent_and_invalid" if n else "absent_record")
        report("missing_intervals",gaps,"symbol data_type")
    coverage = pd.read_csv(REPORTS/"futures_coverage.csv")
    if not coverage.empty:
        coverage["source_start_after_listing_ms"] = (coverage.earliest-coverage.onboard_date).clip(lower=0)
        coverage.loc[coverage.data_type=="funding","coverage_pct"] = np.nan
        report("coverage",coverage,"symbol data_type")
        report("metrics_coverage",coverage[coverage.data_type.isin(MEASURES)],"symbol data_type")


def verify_archives():
    from collectors.futures_archive import unpack
    from collectors.futures_config import PUBLIC
    manifest = pd.read_csv(REPORTS/"futures_download_manifest.csv")
    files = manifest[(manifest.source=="archive")&(manifest.status=="verified")]
    for row in files.itertuples():
        key = row.source_url.removeprefix(PUBLIC)
        if not key.startswith("data/futures/um/") or ".." in key:
            raise ValueError("Untrusted archive path")
        unpack((ROOT/"archives"/key).read_bytes(),row.checksum)
    print("SHA-256 and CRC verified",len(files))


def run(cutoff=None):
    mappings = load(ROOT/"metadata"/"contracts.json")
    summary,missing,stats,manifest = [],[],[],[]
    for meta in mappings:
        s = meta["futures_symbol"]
        if not (ROOT/"raw"/"klines"/s).exists() and not any((ROOT/"raw"/k/s).exists() for k in KINDS):
            continue
        for kind in KINDS:
            for folder in ["checkpoints","manifests"]:
                for path in sorted((ROOT/folder/kind/s).glob("*.json")):
                    data = load(path)
                    common = dict(symbol=s,market="usdm",data_type=kind,month=path.stem,schema_version=data.get("version",1))
                    for rec in data["sources"]:
                        manifest.append(dict(common,status="verified" if folder=="checkpoints" else "attempt",**rec))
                    for fail in data["failures"]:
                        manifest.append(dict(common,**fail))
        a,b,c = prepare(meta,cutoff or now())
        summary.extend(a)
        missing.extend(b)
        stats.extend(c)
        for p,record in load(ROOT/"manifests"/(s+"-processed.json")).items():
            if digest(ROOT/p)!=record["sha256"] or pq.read_metadata(ROOT/p).num_rows!=record["rows"]:
                raise ValueError("Output failed verification "+p)
        print(s,"verified partitions",len(a),flush=True)
    report("symbol_mapping",mappings,"spot_symbol futures_symbol")
    report("availability",availability(mappings),"symbol data_type")
    report("download_manifest",manifest,"symbol data_type status")
    report("data_quality",summary,"symbol data_type month")
    report("missing_intervals",missing,"symbol data_type start_ms end_exclusive_ms missing_rows reason")
    report("basis_statistics",stats,"symbol month synchronized")
    coverage = pd.DataFrame()
    if summary:
        f = pd.DataFrame(summary)
        keys = ["symbol","data_type"]
        coverage = f.groupby(keys,as_index=False).agg(dict(earliest="min",latest="max",expected_rows="sum",
            downloaded_rows="sum",valid_rows="sum",invalid_rows="sum",missing_rows="sum",disk_bytes="sum"))
        coverage.loc[coverage.data_type=="funding",["expected_rows","missing_rows"]] = np.nan
        coverage["coverage_pct"] = 100*coverage.valid_rows/coverage.expected_rows.where(coverage.expected_rows>0)
        for k in ("earliest","latest"):
            coverage[k+"_utc"] = pd.to_datetime(coverage[k],unit="ms",utc=True)
        if manifest:
            m = pd.DataFrame(manifest)
            if "duration" in m:
                coverage = coverage.merge(m.groupby(keys,as_index=False).duration.sum(),how="left")
    if summary:
        coverage = coverage.merge(pd.DataFrame(availability(mappings)),on=["symbol","data_type"],how="left")
        coverage["checksum_status"] = "local SHA-256 verified, archive status in manifest"
        coverage["market"] = "usdm"
    report("coverage",coverage,"symbol data_type valid_rows")
    report("metrics_coverage",coverage[coverage.data_type.isin(MEASURES)] if summary else [],
           "symbol data_type valid_rows")


    if summary:
        enrich()


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--archives",action="store_true")
    if parser.parse_args().archives:
        verify_archives()
    else:
        run()


