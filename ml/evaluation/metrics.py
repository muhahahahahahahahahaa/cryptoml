import numpy as np
from sklearn.metrics import confusion_matrix,precision_recall_fscore_support,roc_auc_score,average_precision_score
from ml.training.config import CLASSES
from .reliability import bins

def losses(y,p):
    return -np.log(np.clip(p[np.arange(len(y)),y],1e-15,1))

def basic(y,p):
    b=np.eye(3)[y]
    return dict(log_loss=float(losses(y,p).mean()),brier=float(((b-p)**2).sum(1).mean()),
                accuracy=float((p.argmax(1)==y).mean()))

def metrics(y,p):
    pred=p.argmax(1)
    cm=confusion_matrix(y,pred,labels=[0,1,2])
    pr,re,f1,n=precision_recall_fscore_support(y,pred,labels=[0,1,2],zero_division=0,average=None)
    cls=[]
    for k,name in enumerate(CLASSES):
        valid=0<n[k]<len(y)
        cls.append(dict(label=name,support=n[k],precision=pr[k] if cm[:,k].sum() else np.nan,
                 recall=re[k] if n[k] else np.nan,f1=f1[k] if n[k] else np.nan,
                 auc=roc_auc_score(y==k,p[:,k]) if valid else np.nan,
                 average_precision=average_precision_score(y==k,p[:,k]) if valid else np.nan))
    return dict(**basic(y,p),n=len(y),macro_f1=f1.mean() if n.min() else np.nan,
                balanced_accuracy=re.mean() if n.min() else np.nan,weighted_f1=np.average(f1,weights=n),
                ece=bins(p.max(1),pred==y)[1]),cls,cm

