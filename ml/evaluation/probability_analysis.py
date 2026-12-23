from .reliability import bins
from ml.training.config import CLASSES

def curves(y,p):
    for k,name in enumerate(CLASSES):
        for q in (False,True):
            rows,ece=bins(p[:,k],y==k,q)
            for r in rows:
                yield dict(**r,label=name,scheme="quantile" if q else "fixed",class_ece=ece)
