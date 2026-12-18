import contextlib
import time
import unittest
from unittest.mock import patch

import numpy as np
import rp52p as wire
from speaker import Frames, Speaker, adapter_mac


class ProtocolTests(unittest.TestCase):
    def test_control_bytes(self):
        self.assertEqual(wire.volume(10,15).hex(),'00050a0001000002080f07')
        self.assertEqual(wire.volume(12,20).hex(),'00050c000100000208141c')
        self.assertEqual(wire.start(16,30).hex(),'007710000100001108433030363034101e00bb80100104c345df')
        mac=adapter_mac('127.0.0.1','02-00-00-00-00-01')
        self.assertEqual(wire.stop(234,mac).hex(),'0018ea00010000071002000000000113')

    def test_audio(self):
        data=wire.audio(273,bytes(320))
        self.assertEqual(len(data),335)
        self.assertEqual(data[:14].hex(),'0178110001000146433030363034')
        self.assertEqual(data[-1],0x71)
        with self.assertRaises(ValueError): wire.audio(1,b'')

    def test_frame_sizes(self):
        for rate in (44100,48000):
            buf=Frames()
            frames=[frame for block in np.array_split(np.ones(rate),43)
                    for frame in buf.add(block,rate)]
            self.assertEqual(len(frames),50)
            self.assertTrue(all(f.shape==(960,) for f in frames))

    def test_defaults_and_simulation(self):
        sp=Speaker({})
        self.assertEqual(sp.state()['mode'],'off')
        with self.assertRaises(ValueError): sp.apply(dict(action='test'))
        for bad in (-1,101,False,3.2):
            with self.assertRaises(ValueError): sp.apply(dict(action='volume',level=bad))
        with self.assertRaises(ValueError): Speaker({'_simulate':True}).apply({'action':'stop'})

    def test_worker(self):
        events=[]
        class MockLink:
            report=last_ack=None
            sock=True
            def __init__(self,*args): pass
            def open(self): pass
            def close(self): pass
            def poll(self): pass
            def send(self,cmd,arg): events.append(cmd.__name__)
            def finish(self):
                events.append('stop')
                return True

        def wait_for(predicate):
            end=time.monotonic()+1.5
            while not predicate() and time.monotonic()<end:
                time.sleep(.01)
            self.assertTrue(predicate(),events)

        with patch.object(wire,'Link',MockLink), patch.object(wire,'encoder',lambda:contextlib.nullcontext(lambda x:bytes(320))):
            sp=Speaker({'speaker_pc_mac':'020000000001'})
            sp.thread.start()
            try:
                sp.permit(True,1)
                sp.apply({'action':'live'})
                sp.push(np.ones(1024),48000)
                wait_for(lambda: 'audio' in events)
                sp.permit(False,0)
                wait_for(lambda: 'stop' in events)
                self.assertEqual(events[0],'start')
                self.assertEqual(sp.state()['mode'],'live')
                sp.permit(True,1)
                sp.push(np.ones(1024),48000)
                wait_for(lambda: events.count('start')==2)
                sp.apply({'action':'stop'})
                wait_for(lambda: events.count('stop')==2)
                self.assertEqual(sp.state()['mode'],'off')
            finally:
                sp.close()
