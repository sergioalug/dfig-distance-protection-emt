import unittest
import numpy as np
from core import timer, directions, summarize


class TimerTests(unittest.TestCase):
    def test_exact_threshold(self):
        self.assertIsNone(timer(np.ones(1607,bool),1600,1)['first'])
        self.assertEqual(timer(np.ones(1608,bool),1600,1)['first'],1607)

    def test_reset_does_not_accumulate(self):
        m=np.r_[np.ones(1000),0,np.ones(1000)]
        self.assertIsNone(timer(m,1600,1)['first'])

    def test_instantaneous_still_qualifies(self):
        self.assertEqual(timer(np.ones(8),1600,0)['first'],7)

    def test_switching_loops_is_not_single_loop_trip(self):
        g=np.zeros((2,1800),bool);g[0,:900]=True;g[1,900:]=True
        s=summarize(g,np.ones_like(g),np.ones_like(g),np.zeros(1800),1600,1)
        self.assertEqual(s['plain_union_first'],1607)
        self.assertIsNone(s['plain_loop_first'])

    def test_psb_resets_timer(self):
        g=np.ones((1,2000),bool); block=np.zeros(2000,bool);block[900:1000]=True
        s=summarize(g,g,g,block,1600,1)
        self.assertIsNotNone(s['plain_union_first'])
        self.assertIsNone(s['psb_union_first'])
        self.assertEqual(s['psb_reset_psb'],1)

    def test_window_boundary_resets(self):
        for window in [np.ones(900),np.ones(900)]:
            self.assertIsNone(timer(window,1600,1)['first'])

    def test_invalid_settings(self):
        with self.assertRaises(ValueError): timer([1],0,1)


class DirectionTests(unittest.TestCase):
    def data(self):
        t=np.arange(-96,320)/32
        v=100*np.exp(2j*np.pi*t);i=v/(10+30j)
        return t,v,i

    def test_forward_reverse(self):
        t,v,i=self.data()
        f,_,_=directions(v,i,v,np.angle(10+30j),t,0,'instant')
        r,_,_=directions(v,-i,v,np.angle(10+30j),t,0,'instant')
        self.assertTrue(f.all());self.assertFalse(r.any())

    def test_low_voltage_after_memory_expires_blocks(self):
        t,v,i=self.data();memory=v.copy();v[t>=0]=0
        f,valid,_=directions(v,i,memory,np.angle(10+30j),t,0,'bounded')
        self.assertTrue(f[(t>=0)&(t<3)].all())
        self.assertFalse(valid[t>=3].any())

    def test_nan_and_zero_current_block(self):
        t,v,i=self.data();i[t>=0]=0;v[t>3]=np.nan
        f,_,_=directions(v,i,v,np.angle(10+30j),t,0,'instant')
        self.assertFalse(f[t>=0].any())

    def test_frequency_drift_legacy_false_reverse(self):
        t=np.arange(-96,3200)/32
        v=100*np.exp(2j*np.pi*t*51/50);i=v/(10+30j)
        mem=100*np.exp(2j*np.pi*t)
        old,_,_=directions(v,i,mem,np.angle(10+30j),t,0,'legacy')
        now,_,_=directions(v,i,mem,np.angle(10+30j),t,0,'instant')
        self.assertTrue(now[t>=0].all());self.assertTrue((~old[t>=0]).any())

    def test_missing_reference_does_not_enable(self):
        t,v,i=self.data();v[t<0]=np.nan
        f,_,_=directions(v,i,v,np.angle(10+30j),t,0,'instant')
        self.assertFalse(f.any())


if __name__=='__main__': unittest.main(verbosity=2)
