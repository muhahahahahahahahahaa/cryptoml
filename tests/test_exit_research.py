from research.exits.kernel import *
import unittest,numba
from research.exits.config import *

class TestExit(unittest.TestCase):
    def setUp(self):
        self.x=np.tile(np.array([100.,100.1,99.9,100.,1e6,100.,100.1,99.9,0.]),(2000,1))
        self.ev=np.array([[1500.,0,1,.015,202206,.2]])
        self.ts=numba.typed.List()
        self.ts.append(self.x)
    def play(self,mode=0,end=2000,**kwargs):
        cfg=np.array(list(asdict(Risk(**kwargs)).values()),float)
        return simulate(self.ts,self.ev,filters(),cfg,1500,end,mode,0.,.2,.5,5.)
    def test_baseline(self):
        from backtesting.execution import simulate as original
        a,b,c=self.play()
        z=original(self.ts,self.ev,filters(),np.array(list(asdict(Risk()).values()),float),1500,2000)
        for i,j in zip((a[:,:26],b,c),z):np.testing.assert_allclose(i,j,atol=1e-9)
    def test_stop(self):
        self.assertEqual(self.play()[0][0,9],98.5)
    def test_quantity(self):
        a=self.play()[0][0]
        self.assertLessEqual(a[12],5)
        self.assertAlmostEqual(a[6],np.floor(5/1.72*1e5)/1e5)
    def test_confirmed(self):
        self.x[1460,2]=99
        self.assertEqual(levels(self.x,1485)[0],0)
        self.assertEqual(levels(self.x,1500)[0],99)
    def test_levels(self):
        self.x[1460,2]=99
        self.x[1460,1]=101
        self.assertEqual(levels(self.x,1500),(99,99,101))
        self.x[1500:,1]=120
        self.assertEqual(levels(self.x,1500),(99,99,101))
    def test_missing_level(self):
        self.assertEqual(self.play(2)[2][0],19)
    def test_break_even(self):
        self.x[1501,1]=102
        a=self.play(5)[0][0]
        self.assertEqual((a[2],a[8]),(1502,100))
    def test_trail(self):
        self.x[1501,1]=102
        self.assertEqual(self.play(7)[0][0,2],1502)
    def test_partial(self):
        self.x[1501,1]=105
        a=self.play(9)[0][0]
        self.assertEqual(a[29],3)
        self.assertAlmostEqual(sum(a[[34,37,40]]),a[6])
    def test_fees(self):
        self.x[1501,1]=105
        a=self.play(9)[0][0]
        total=a[6]*100+sum(a[i]*a[i+1] for i in (34,37,40))
        self.assertAlmostEqual(a[14:17].sum(),.0006*total)
    def test_stop_first(self):
        self.x[1501,1:3]=[105,97]
        self.assertEqual(self.play()[0][0,20],6)
    def test_gap(self):
        self.x[1502,0]=95
        self.assertEqual(self.play()[0][0,8],95)
    def test_timeout(self):
        self.assertEqual(self.play(hold=30)[0][0,2],1530)
    def test_missing(self):
        self.x[1503]=0
        self.assertEqual(self.play()[0][0,20],9)
    def test_boundary(self):
        self.assertEqual(self.play(end=1740)[2][0],17)
        self.assertEqual(len(self.play(end=1741)[0]),1)
    def test_prefix(self):
        a=self.play()[0]
        self.x[1741:]=0
        np.testing.assert_array_equal(a,self.play()[0])
    def test_cash(self):
        self.x[1502,1]=102
        a,b,_=self.play(8)
        self.assertAlmostEqual(b[-1,0],1000+a[:,19].sum())
    def test_lock(self):
        self.assertEqual(START+N*M,LOCK)
    def test_repeat(self):
        np.testing.assert_array_equal(self.play()[0],self.play()[0])
    def test_checkpoint(self):
        from research.exits.replay import valid
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            self.assertFalse(valid(p,'ok'))
            save(p/'output.json',{})
            save(p/'complete.json',dict(signature='ok',hashes={'output.json':sha(p/'output.json')}))
            self.assertTrue(valid(p,'ok'))
            save(p/'output.json',{'bad':1})
            with self.assertRaises(ValueError):valid(p,'ok')

