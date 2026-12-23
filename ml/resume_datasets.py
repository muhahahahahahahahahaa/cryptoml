import json
from pathlib import Path
from dataclasses import asdict
from collectors.resume_futures_features import pending,commit
from labeling.generate_labels import load,digest
from .config import DATA,CFG

def signature(lineage):
    return dict(version=1,settings=asdict(CFG),source=lineage,
                code={p.name:digest(p) for p in sorted(Path("ml").glob("*"))
                      if p.suffix in (".py",".json") and p.name not in ("verify_dataset.py","reports.py")})

def reusable(j,sig):
    return j.get("signature")==sig and bool(j.get("files")) and all(
        (DATA/k).is_file() and digest(DATA/k)==h for k,h in j["files"].items())

class Stage:
    def __init__(self):
        self.pairs = []
        self.hashes = {}

    def save(self,key,frame):
        dest = DATA/key
        pair = pending([dest])[0]
        if key in self.hashes: raise ValueError("Duplicate output")
        if key.endswith(".json"):
            pair[0].write_text(json.dumps(frame,allow_nan=False,sort_keys=True))
        else:
            frame.to_parquet(pair[0],index=False,compression="zstd",row_group_size=32768)
        self.hashes[key] = digest(pair[0])
        self.pairs.append(pair)

    def publish(self,js,sig,metrics):
        pair = pending([js])[0]
        pair[0].write_text(json.dumps(dict(signature=sig,files=self.hashes,metrics=metrics),allow_nan=False))
        commit(self.pairs+[pair])
