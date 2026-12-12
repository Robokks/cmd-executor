import base64, copy, ctypes, unittest
from agent import Controller, DemoBackend, DEFAULT
from remote import INPUT, keyboard_events, pointer_events, capture
class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.c=Controller(copy.deepcopy(DEFAULT),DemoBackend(),True)
    def test_layout(self):self.assertEqual(ctypes.sizeof(INPUT),40 if ctypes.sizeof(ctypes.c_void_p)==8 else 28)
    def test_unicode_and_enter(self):
        ev=keyboard_events({'mode':'text','text':'A😀\n'})
        self.assertEqual(len(ev),8);self.assertEqual(ev[-2].ki.wVk,13)
    def test_modifiers_released(self):
        ev=keyboard_events({'mode':'key','key':'c','mods':['ctrl']})
        self.assertEqual([e.ki.wVk for e in ev],[17,67,67,17]);self.assertEqual(ev[-1].ki.dwFlags,2)
    def test_bad_keys(self):
        for body in [{'mode':'key','key':'bogus'},{'mode':'key','key':'a','mods':['ctrl','ctrl']},{'mode':'text','text':'\x00'}]:
            with self.assertRaises(ValueError):keyboard_events(body)
    def test_pointer(self):
        ev=pointer_events({'kind':'double','x':1,'y':0})
        self.assertEqual(ev[0].mi.dx,65535);self.assertEqual(len(ev),5)
        with self.assertRaises(ValueError):pointer_events({'kind':'click','x':2,'y':0})
    def test_png_and_jpeg(self):
        for live,sig in [(False,b'\x89PNG'),(True,b'\xff\xd8')]:
            f=capture(True,live);self.assertTrue(base64.b64decode(f['image'].split(',')[1]).startswith(sig));self.assertEqual(f['bounds'],[0,0,960,540])
    def test_local_opt_in(self):
        c=Controller(copy.deepcopy(DEFAULT),DemoBackend(),False)
        with self.assertRaises(ValueError):c.execute({'action':'screenshot'})
    def test_input_confirmation_and_target(self):
        b={'action':'keyboard','mode':'text','text':'private','target':{'id':'demo','title':'Demo window'}}
        with self.assertRaises(ValueError):self.c.execute(b)
        with self.assertRaises(ValueError):self.c.execute(dict(b,confirm=True,target={'id':'wrong'}))
        self.c.execute(dict(b,confirm=True));self.assertEqual(len(self.c.history),0)
    def test_pointer_geometry(self):
        b={'action':'pointer','kind':'click','x':.5,'y':.5,'confirm':True}
        with self.assertRaises(ValueError):self.c.execute(dict(b,bounds=[0,0,1,1]))
        self.c.execute(dict(b,bounds=[0,0,960,540]))
    def test_screenshot_command(self):
        self.assertTrue(self.c.execute({'action':'command','text':'take screenshot'})['screenshot']['demo'])
        with self.assertRaises(ValueError):self.c.execute({'action':'screenshot'})
