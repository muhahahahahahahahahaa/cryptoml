"""Public Binance USD-M only. Timestamps are UTC milliseconds."""
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from collectors.historical import DATA,PAIRS
from collectors.resume_mtf import digest

ROOT = DATA/"futures"
REPORTS = DATA.parent/"reports"
API = "https://fapi.binance.com"
PUBLIC = "https://data.binance.vision/"
LIST = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
KINDS = dict(klines="klines",mark_price="markPriceKlines",index_price="indexPriceKlines",
             premium_index="premiumIndexKlines",funding="fundingRate",metrics="metrics")
PRICES = tuple(KINDS)[:4]
MEASURES = ["open_interest","open_interest_value","top_accounts","top_positions","global_accounts","taker_ratio"]
MINUTE = 60000
DAY = 86400000
VERSION = 1


def now():
    return time.time_ns()//1000000


def space(required=0):
    if shutil.disk_usage(DATA).free<required+2*2**30:
        raise OSError("Futures disk reserve reached")


def atomic(path,write):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,name = tempfile.mkstemp(dir=path.parent,suffix=".part")
    os.close(fd)
    tmp = Path(name)
    try:
        write(tmp)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path,data):
    atomic(path,lambda p:p.write_text(json.dumps(data,allow_nan=False),encoding="utf8"))


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def partition(folder,kind,symbol,month):
    return ROOT/folder/kind/symbol/month[:4]/(month+".parquet")


def parquet(path,frame):
    import pyarrow.parquet as pq
    def write(p):
        frame.to_parquet(p,index=False,compression="zstd")
        if pq.read_metadata(p).num_rows!=len(frame):
            raise ValueError("Parquet row count")
    atomic(path,write)

