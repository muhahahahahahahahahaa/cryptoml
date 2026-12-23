"""OOF-only calibration, conditional execution and decision rules."""
import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import softmax, xlogy
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from ml.training.prediction_store import validate
from ml.training.config import require, CFG, CLASSES
from strategies.config import Experiment, RULES

METHODS = ('raw', 'temperature', 'logistic', 'isotonic')
C = Experiment()
RULE_NAMES = tuple(RULES)
PROBS = ('p_tp','p_sl','p_timeout')


def earlier(frame, start):
    require(start < CFG.lock and (frame.label_end_time >= frame.decision_time).all(), 'time')
    return frame[(frame.label_end_time < start) & (frame.decision_time < start)]


def normalize(p):
    p = np.asarray(p, float)
    require(np.isfinite(p).all() and (p >= 0).all(), 'bad scores')
    p = np.maximum(p, 1e-12)
    p /= p.sum(1,keepdims=True)
    validate(p)
    return p


def fit(p, y):
    validate(p)
    require(np.array_equal(np.unique(y), np.arange(3)), 'missing class')
    log = lambda q: np.log(np.maximum(q,1e-12))
    x = log(p)
    def loss(t):
        return -log(softmax(x/t,axis=1)[np.arange(len(y)),y]).mean()
    temp = minimize_scalar(loss, bounds=(.15,10), method='bounded')
    require(temp.success, 'temperature')
    lr = LogisticRegression(max_iter=400).fit(x,y)
    iso = [IsotonicRegression(out_of_bounds='clip').fit(p[:,i],y==i) for i in range(3)]
    def isotonic(q):
        a = np.column_stack([m.predict(q[:,i]) for i,m in enumerate(iso)])
        zero = a.sum(1)==0
        a[zero] = q[zero]
        return normalize(a)
    return (lambda q:q, lambda q:softmax(log(q)/temp.x,axis=1),
            lambda q:lr.predict_proba(log(q)), isotonic)


def costs(gross, side):
    require(side in (-1,1),'side')
    ratio = 1 + side*gross
    return C.entry_fee+C.exit_fee*ratio, (1+ratio)*C.spread/2, (1+ratio)*C.slippage


def execution(history, risk, side, spot):
    require(not spot or side==1,'spot short')
    y = history.y.to_numpy()
    r = history.risk.to_numpy()
    g = history.gross_return.to_numpy()
    require(np.isfinite(r).all() and (r>0).all(), 'historical risk')
    # Mean deviations from planned barrier fills, including gaps and latency.
    planned = np.array([C.target_factor,-1.,0.])
    residual = g/r - planned[y]
    means = [np.mean(residual[y==i]) for i in range(3)]
    funding = g-history.net_return.to_numpy()-sum(costs(g,side))
    f = 0. if spot else np.nanmean(funding)
    require(np.isfinite([*means,f]).all(),'conditional estimates')
    return risk[:,None]*(planned+means), f


def forecast(p, pay, funding, risk, side):
    validate(p)
    gross = (p*pay).sum(1)
    commission, spread, slip = costs(gross,side)
    net = gross-commission-spread-slip-funding
    return dict(expected_gross_return=gross,expected_commission=commission,expected_spread=spread,
                expected_slippage=slip,expected_net_return=net,expected_net_r=net/risk,
                prediction_entropy=-xlogy(p,p).sum(1))


def policies(ev, tp, cuts, valid, thresholds):
    rules = {'all':valid, 'positive':valid & (ev>0), 'no_trade':np.zeros(len(ev),bool)}
    rules.update({f'R>{t:g}':valid & (ev>t) for t in thresholds})
    rules.update({f'top{n}':valid & (ev>=cut) for n,cut in zip((20,10,5,1),cuts[:4])})
    rules['tp_top10'] = valid & (tp>=cuts[4])
    return rules


def thresholds(ev,tp):
    return [*np.quantile(ev,[.8,.9,.95,.99]),np.quantile(tp,.9),*np.quantile(ev,np.arange(1,10)/10)]

