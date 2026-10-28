from pathlib import Path
import unittest
import numpy as np
import pandas as pd
from reprocess import load_legacy

BASE=Path(r'D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9')
if not (BASE / 'analyze_event_matrix.py').exists():
    BASE = Path(__file__).resolve().parent.parent / 'pipeline'


class MeasurementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.ns=load_legacy(BASE)

    def test_balanced_known_impedance_all_terminals_and_sample_rates(self):
        ns=self.ns; target=10+30j
        for nc in (64,128):
            t=np.arange(10*nc)/(50*nc); data={}
            for pv,pi,*_ in ns['RELES2'].values():
                for ph,shift in zip('abc',[0,-2*np.pi/3,2*np.pi/3]):
                    data[f'{pi}_{ph}']=np.sqrt(2)*2*np.cos(2*np.pi*50*t+shift)
                    data[f'{pv}_{ph}']=np.sqrt(2)*2*abs(target)*np.cos(2*np.pi*50*t+shift+np.angle(target))
            D=pd.DataFrame(data);cache={}
            for relay in ns['RELES2']:
                z,_,_,_=ns['lazos_rele'](D,nc,relay,cache)
                for loop in z:
                    self.assertLess(np.max(abs(z[loop][160:]-target)),0.002,(nc,relay,loop))

    def test_ground_residual_compensation(self):
        ns=self.ns; relay="DR2'9";pv,pi,line,*_=ns['RELES2'][relay]
        z1,z0=ns['ZL'][line]; k0=(z0-z1)/(3*z1); expected=0.5*z1
        # Independent sequence identity: Ia=I0+I1+I2, Va=m(Z0 I0+Z1 I1+Z1 I2).
        I0,I1,I2=0.3+0.1j,1.2-0.2j,0.4+0.15j
        Ia=I0+I1+I2;Va=0.5*(z0*I0+z1*(I1+I2))
        self.assertAlmostEqual(abs(Va/(Ia+3*k0*I0)-expected),0,places=10)
        a=np.exp(2j*np.pi/3); phasors=[Ia,I0+a*a*I1+a*I2,I0+a*I1+a*a*I2]
        t=np.arange(1280)/6400;data={}
        for ph,ip in zip('abc',phasors):
            data[f'{pi}_{ph}']=np.sqrt(2)*np.real(ip*np.exp(2j*np.pi*50*t))
            vp=Va if ph=='a' else 0j
            data[f'{pv}_{ph}']=np.sqrt(2)*np.real(vp*np.exp(2j*np.pi*50*t))
        z,*_=ns['lazos_rele'](pd.DataFrame(data),128,relay,{})
        self.assertLess(np.max(abs(z['AG'][160:]-expected)),0.002)

    def test_psb_slow_and_fast_crossing(self):
        ns=self.ns; relay='synthetic'
        def square(x):return np.array([[-x,-x],[-x,x],[x,x],[x,-x]])
        ns['POLY_EXT'][relay]=square(2);ns['POLY_INT'][relay]=square(1)
        try:
            for dwell,expected in [(110,True),(10,False)]:
                z=np.r_[np.full(20,3),np.full(dwell,1.5),np.full(100,0.5),np.full(20,3)].astype(complex)
                block,_,detected=ns['bloqueo_psb'](z,relay,96)
                self.assertEqual(detected,expected)
                self.assertEqual(bool(block[20+dwell]),expected)
                self.assertFalse(block[-1])
        finally:
            del ns['POLY_EXT'][relay];del ns['POLY_INT'][relay]


if __name__=='__main__': unittest.main(verbosity=2)
