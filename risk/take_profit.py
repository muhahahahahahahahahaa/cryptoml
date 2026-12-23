import numpy as np
from .stop_loss import structural

def targets(f,entry,sl,d,c):
    if c.target not in ("fixed","atr","risk"):
        return structural(f,d,c.target)
    scale = {"fixed":entry/100,"atr":f.atr_14.to_numpy(),"risk":d*(entry-sl)}[c.target]
    return entry[:,None]+d*scale[:,None]*(c.target_factor+np.arange(3))
