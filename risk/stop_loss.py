import numpy as np

def structural(f,d,method):
    levels = dict(swing=["last_swing_high" if d>0 else "last_swing_low"],
                  sr=[("resistance_" if d>0 else "support_")+str(i) for i in range(1,4)],
                  profile=["vp_val","vp_poc","vp_vah"])
    keys = sum(levels.values(),[]) if method=="hybrid" else levels[method]
    v = f[keys].to_numpy(float)
    dist = (v-f.close.to_numpy()[:,None])*d
    a = np.sort(np.where((v>0)&(dist>0),dist,np.inf),axis=1)
    a = np.column_stack([a,np.full((len(f),3),np.inf)])[:,:3]
    return f.close.to_numpy()[:,None]+d*np.where(np.isfinite(a),a,np.nan)

def stop_loss(f,d,c):
    if c.stop in ("fixed","atr"):
        scale = f.close/100 if c.stop=="fixed" else f.atr_14
        return (f.close-d*scale*c.stop_factor).to_numpy()
    return structural(f,-d,c.stop)[:,0]
