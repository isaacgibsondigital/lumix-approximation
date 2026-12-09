import unittest,tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from engine import render_array, baseline_array, save_jpeg, decode, LEVELS
class EngineTests(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(list(LEVELS.values()),[1.,1.5,2.])
        a=np.random.default_rng(42).integers(100,64000,(100,150,3),dtype=np.uint16)
        result=[render_array(a,l) for l in LEVELS]
        self.assertTrue(all(r.shape==a.shape and r.dtype==np.uint8 for r in result))
        self.assertFalse(np.array_equal(result[0],result[1]));self.assertFalse(np.array_equal(result[1],result[2]))
    def test_neutral(self):
        a=np.full((30,60,3),18000,np.uint16);r=render_array(a,'I');self.assertLessEqual(np.max(np.ptp(r.astype(int),axis=2)),1)
    def test_export(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'colour test é.jpg';a=np.full((20,30,3),15000,np.uint16);save_jpeg(render_array(a),p)
            with Image.open(p) as im:self.assertEqual(im.size,(30,20));self.assertTrue(im.info.get('icc_profile'))
            self.assertEqual(decode(p).shape,a.shape)
    def test_baseline(self):
        a=np.zeros((25,30,3),np.uint16);self.assertEqual(int(baseline_array(a).max()),0)
if __name__=='__main__':unittest.main()
