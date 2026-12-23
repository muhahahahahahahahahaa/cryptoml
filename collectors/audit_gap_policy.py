"""Streaming baseline vs v2 comparisons."""
from collections import Counter
import numpy as np
import pandas as pd
from analysis.data_quality import NAMES
from analysis.candlestick import PATTERNS
from analysis.market_structure import FLAGS
from analysis.support_resistance import quality

REPORTS = ("gap_policy_comparison","indicator_reset_impact","flat_candle_policy",
           "v2_feature_quality","v2_pattern_comparison","v2_mtf_coverage")


class Audit:
    def __init__(self,symbol,tf,cutoff):
        self.key = dict(symbol=symbol,timeframe=tf)
        self.count = Counter()
        self.cutoff = cutoff
        self.impacts = {k:Counter() for k in NAMES}
        self.prev = self.end = None
        self.old = self.strict = False
        self.last_offset = np.nan
        self.offset = 0.
        self.patterns = {}

    def add(self,old,new,q):
        reasons,gaps = quality(old,self.key["timeframe"],self.cutoff,self.prev,self.end)
        self.prev,self.end = old.open_time.iloc[-1],old.close_time.iloc[-1]
        ok = reasons==0
        strict = q.normal.to_numpy()
        valid = q.valid.to_numpy()
        c = self.count
        c.update(rows=len(q),old_valid=int(ok.sum()),valid=int(valid.sum()),strict_valid=int(strict.sum()),
            old_segments=int((ok&(gaps|~np.r_[self.old,ok[:-1]])).sum()),
            strict_segments=int((strict&(gaps|~np.r_[self.strict,strict[:-1]])).sum()),
            segments=int(q.restart.sum()),recovered=int((q.valid_flat&q.valid&~ok).sum()))
        self.old,self.strict = ok[-1],strict[-1]
        for k in q.select_dtypes(include="bool"):
            if k!="valid":
                c[k] += int(q[k].sum())
        for tag,f,mask in (("old",old,ok),("v2",new,valid)):
            c[tag+"_missing"] += int(f.iloc[:,10:].isna().sum().sum())
            c[tag+"_warmup"] += int((mask&f.ema_200.isna().to_numpy()).sum())
            for side in ("support_1","resistance_1"):
                c[tag+"_"+side] += int(f[side].count())
        for k in (*PATTERNS,*FLAGS):
            counts = self.patterns.setdefault(k,[0,0])
            counts[0] += int(old[k].sum())
            counts[1] += int(new[k].sum())
        for k,d in self.impacts.items():
            a,b = old[k].to_numpy(float),new[k].to_numpy(float)
            common = np.isfinite(a)&np.isfinite(b)
            diff = b-a
            dist = np.abs(diff[common])
            denom = np.abs(a[common])
            rel = denom>0
            d.update(changed=int((~np.isclose(a,b,rtol=1e-10,atol=1e-14,equal_nan=True)).sum()),
                common=int(common.sum()),abs_sum=float(dist.sum()),rel_sum=float((dist[rel]/denom[rel]).sum()),
                relative_n=int(rel.sum()),old_na=int(np.isnan(a).sum()),v2_na=int(np.isnan(b).sum()))
            if k=="obv":
                start = q.restart.to_numpy()
                idx = np.maximum.accumulate(np.where(start,np.arange(len(q))+1,0))
                base = np.r_[self.offset,diff][idx]
                d.update(baseline_shifts=int((start&~np.isclose(diff,0)).sum()),
                         baseline_only_rows=int((common&~np.isclose(base,0)&np.isclose(diff,base,atol=1e-5,rtol=1e-10)).sum()),
                         increment_changes=int((common&~start&~np.isclose(diff,np.r_[self.last_offset,diff[:-1]],
                            rtol=1e-12,atol=1e-5)).sum()))
                self.offset,self.last_offset = base[-1],diff[-1]

    def finish(self):
        c = self.count
        for prefix in ("old_","strict_",""):
            c[prefix+"invalid"] = c["rows"]-c[prefix+"valid"]
        for tag in ("old","v2"):
            c[tag+"_missing_pct"] = 100*c[tag+"_missing"]/c["rows"]/114
        result = {k:[] for k in REPORTS}
        result[REPORTS[0]] = [dict(self.key,**c)]
        result[REPORTS[2]] = [dict(self.key,**{k:c[k] for k in ("flat_positive","flat_zero","valid_flat",
                            "recovered","strict_valid","valid","strict_segments","segments")})]
        result[REPORTS[3]] = [dict(self.key,**c)]
        result[REPORTS[4]] = [dict(self.key,pattern=k,old=a,v2=b) for k,(a,b) in self.patterns.items()]
        for k,d in self.impacts.items():
            result[REPORTS[1]].append(dict(self.key,indicator=k,**d,
                mean_absolute=d["abs_sum"]/d["common"] if d["common"] else None,
                mean_relative=d["rel_sum"]/d["relative_n"] if d["relative_n"] else None))
        return result

