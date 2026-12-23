import unittest,tempfile
from research.combined.selection import *
import numba
class Combined(unittest.TestCase):
    def setUp(self):
        self.x=np.tile(np.array([100.,100.1,99.9,100.,1e6,100.,100.1,99.9,0.]),(2000,1))
        self.ts=numba.typed.List();self.ts.append(self.x)
        self.f=pd.DataFrame(dict(signal=[1500],asset=0,risk=.015,fold=202206,score=.2))
    def play(self,p='P00',last=2000,**kw):
        return simulate(self.ts,events(self.f,p),filters(),np.array(list(asdict(Risk(**kw)).values()),float),1500,last)
    def test_unique(self):self.assertEqual(len(set(tuple(x.values()) for x in POL.values())),16)
    def test_base(self):
        from backtesting.execution import simulate as old
        x=self.play()
        y=old(self.ts,events(self.f,'P00')[:,:6].copy(),filters(),np.array(list(asdict(Risk()).values()),float),1500,2000)
        np.testing.assert_allclose(x[0][:,:26],y[0])
        np.testing.assert_allclose(x[1][:,:11],y[1])
    def test_stop(self):self.assertEqual(self.play('P08')[0][0,9],98)
    def test_target(self):self.assertEqual(self.play('P04')[0][0,10],104.5)
    def test_six(self):self.assertEqual(self.play('P15')[0][0,10],106)
    def test_cap(self):
        self.f.risk=.007
        self.assertEqual(self.play('P01')[2][0],21)
        self.assertEqual(self.play('P15',costs=2.)[2][0],0)
    def test_size(self):self.assertLess(self.play('P15')[0][0,6],self.play()[0][0,6])
    def test_hold(self):self.assertEqual(self.play('P15')[0][0,2],1860)
    def test_missing(self):
        self.x[1505]=0
        self.assertEqual(self.play()[0][0,25],1)
    def test_frozen(self):
        a=events(self.f,'P00')
        for p in POL:np.testing.assert_array_equal(a[:,:6],events(self.f,p)[:,:6])
    def test_delay(self):self.assertEqual(self.play(latency=5)[0][0,1],1505)
    def test_cost(self):
        a=self.play(costs=2.)[0][0]
        self.assertAlmostEqual(a[14],.0008*a[6]*200)
    def test_selection(self):
        h={p:[(30,30,10,10,.05)]*3 for p in POL}
        self.assertEqual(choose(h,1)[0],'cash')
        self.assertEqual(choose(h,2)[0],'P00')
        h['P15'][2]=(100,100,999,999,0.)
        self.assertEqual(choose(h,2)[0],'P00')
    def test_future(self):
        a=self.play()[0];self.x[1741:]=0
        np.testing.assert_array_equal(a,self.play()[0])
    def test_lock(self):
        self.assertEqual(self.play('P15',1860)[2][0],17)
        self.assertEqual((CUTOFF+365)*M+START,LOCK)
    def test_accounting(self):
        l,b,_=self.play()
        self.assertAlmostEqual(b[-1,0],1000+l[:,19].sum())
    def test_repeat(self):np.testing.assert_array_equal(self.play()[0],self.play()[0])
    def test_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            self.assertFalse(valid(p,'s'))
            save(p/'complete.json',dict(signature='s',hashes={}))
            self.assertTrue(valid(p,'s'))
            with self.assertRaises(ValueError):valid(p,'changed')
    def test_unknown_liquidity(self):
        from research.combined.metrics import liquid
        self.assertEqual(liquid(np.array([50.]),np.array([np.nan]))[0],'unknown')
    def test_crossing(self):
        ev=events(pd.concat([self.f,self.f.assign(asset=1,signal=1515)]),'P00')
        ev[1,8]=360
        self.ts.append(self.x)
        a=simulate(self.ts,ev,filters(),np.array(list(asdict(Risk()).values()),float),1500,2000)[0]
        np.testing.assert_array_equal(a[:,2]-a[:,1]+1,[240,360])

