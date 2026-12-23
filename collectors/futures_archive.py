"""Binance public listing, SHA-256 cache and ZIP checks."""
import hashlib
import io
import re
import time
import zipfile
import xml.etree.ElementTree as ET
from collectors.futures_config import KINDS,PRICES,PUBLIC,LIST,ROOT,save,load,atomic,space,now
from collectors.futures_rest import Failure


def prefix(kind,symbol,period):
    return f"data/futures/um/{period}/{KINDS[kind]}/{symbol}/"+("1m/" if kind in PRICES else "")


def catalog(client,kind,symbol,period):
    root = prefix(kind,symbol,period)
    marker = ""
    result = {}
    while True:
        response = client.get(LIST,prefix=root,marker=marker)
        xml = ET.fromstring(response.content)
        entries = xml.findall("{*}Contents")
        for item in entries:
            key = item.findtext("{*}Key")
            tail = "1m" if kind in PRICES else KINDS[kind]
            pattern = re.escape(root+symbol+"-"+tail+"-")+r"(\d{4}-\d{2}(?:-\d{2})?)\.zip"
            match = re.fullmatch(pattern,key)
            if match:
                result[match[1]] = dict(key=key,size=int(item.findtext("{*}Size")),etag=item.findtext("{*}ETag"))
        if xml.findtext("{*}IsTruncated")!="true":
            break
        next_key = entries[-1].findtext("{*}Key")
        if next_key<=marker:
            raise Failure("invalid_schema","non-progressing archive list")
        marker = next_key
    return result


def unpack(blob,expected):
    if hashlib.sha256(blob).hexdigest()!=expected:
        raise Failure("corrupted_archive","SHA-256")
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            items = z.infolist()
            if len(items)!=1 or not items[0].filename.lower().endswith(".csv") or items[0].file_size>128*2**20:
                raise Failure("invalid_schema","ZIP members")
            return z.read(items[0])
    except (zipfile.BadZipFile,RuntimeError,EOFError) as exc:
        raise Failure("corrupted_archive",exc) from exc


def fetch(client,item):
    key = item["key"]
    dest = ROOT/"archives"/key
    meta = dest.with_suffix(".json")
    start = time.monotonic()
    if dest.exists() and meta.exists():
        record = load(meta)
        if record.get("etag")==item["etag"]:
            try:
                return unpack(dest.read_bytes(),record["checksum"]),record
            except Failure:
                quarantine = ROOT/"quarantine"/(str(now())+"-"+dest.name)
                quarantine.parent.mkdir(parents=True,exist_ok=True)
                dest.replace(quarantine)
    url = PUBLIC+key
    space(item["size"])
    checksum = client.get(url+".CHECKSUM").text.strip().split()[0].lower()
    if not re.fullmatch("[0-9a-f]{64}",checksum):
        raise Failure("invalid_schema","checksum")
    blob = client.get(url).content
    try:
        csv = unpack(blob,checksum)
    except Failure:
        atomic(ROOT/"quarantine"/(str(now())+"-"+dest.name),lambda p:p.write_bytes(blob))
        raise
    record = dict(source="archive",source_url=url,checksum=checksum,checksum_status="sha256_verified",
        retrieved_at=now(),duration=time.monotonic()-start,bytes=len(blob),etag=item["etag"])
    atomic(dest,lambda p:p.write_bytes(blob))
    save(meta,record)
    return csv,record

