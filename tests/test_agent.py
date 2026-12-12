import copy, http.client, json, tempfile, threading, unittest
from pathlib import Path
from agent import DEFAULT, Controller, DemoBackend, Server, init_data, parse_command

class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.cfg=copy.deepcopy(DEFAULT); self.c=Controller(self.cfg,DemoBackend(),True)
    def test_parse_apps(self):
        for command,ident in [('Open Claude','claude'),('Open Chat GPT','chatgpt'),('Launch LabVIEW','labview'),('start Visual Studio Code','vscode')]:
            self.assertEqual(parse_command(command,self.cfg),{'action':'app','id':ident})
    def test_no_shell(self):
        for s in ['cmd /c whoami','open Claude & shutdown','powershell -Command whoami','run unknown']:
            with self.assertRaises(ValueError): parse_command(s,self.cfg)
    def test_folder_parse(self): self.assertEqual(parse_command(r'Open folder D:\Work space',self.cfg)['path'],r'D:\Work space')
    def test_power_disabled_and_confirmation(self):
        with self.assertRaises(ValueError): self.c.execute({'action':'power','id':'shutdown','confirm':True})
        self.cfg['allow_power_actions']=True
        with self.assertRaises(ValueError): self.c.execute({'action':'power','id':'shutdown','confirm':'true'})
        self.assertIn('DEMO',self.c.execute({'action':'power','id':'shutdown','confirm':True})['message'])
    def test_allowed_folder(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'allowed';root.mkdir(); child=root/'work';child.mkdir();other=Path(d)/'outside';other.mkdir();self.cfg['folder_roots']=[str(root)]
            self.assertIn('DEMO',self.c.execute({'action':'folder_path','path':str(child)})['message'])
            with self.assertRaises(ValueError): self.c.execute({'action':'folder_path','path':str(root/'..'/'outside')})
            with self.assertRaises(ValueError): self.c.execute({'action':'folder_path','path':'relative'})
    def test_history(self):
        self.c.execute({'action':'command','text':'open claude'}); self.assertEqual(self.c.history[0]['name'],'Claude')
    def test_config_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            _,a=init_data(Path(d));_,b=init_data(Path(d));self.assertEqual(a,b);self.assertGreaterEqual(len(a),32)

class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.token='a'*43;self.s=Server(('127.0.0.1',0),Controller(copy.deepcopy(DEFAULT),DemoBackend(),True),self.token);self.t=threading.Thread(target=self.s.serve_forever,daemon=True);self.t.start()
    def tearDown(self):self.s.shutdown();self.s.server_close();self.t.join()
    def req(self,method,path,body=None,auth=True,headers=None):
        h={'Authorization':'Bearer '+self.token} if auth else {};h.update(headers or {});payload=None
        if body is not None:payload=json.dumps(body);h['Content-Type']='application/json'
        c=http.client.HTTPConnection('127.0.0.1',self.s.server_port,timeout=3);c.request(method,path,payload,h);r=c.getresponse();data=r.read();status=r.status;c.close();return status,data
    def test_dashboard_and_assets(self):
        for path in ['/','/app.js','/style.css']: self.assertEqual(self.req('GET',path,auth=False)[0],200)
    def test_auth(self):
        self.assertEqual(self.req('GET','/api/status',auth=False)[0],401);self.assertEqual(self.req('GET','/api/status')[0],200)
    def test_command_roundtrip(self):
        status,raw=self.req('POST','/api/execute',{'action':'command','text':'open claude'});self.assertEqual(status,200);self.assertIn('DEMO',json.loads(raw)['data']['message']);self.assertEqual(json.loads(self.req('GET','/api/history')[1])['data'][0]['name'],'Claude')
    def test_cross_origin_and_host(self):
        self.assertEqual(self.req('POST','/api/execute',{'action':'app','id':'claude'},headers={'Origin':'https://evil.example'})[0],403)
        self.assertEqual(self.req('GET','/',headers={'Host':'evil.example'})[0],403)
    def test_bad_commands(self):
        self.assertEqual(self.req('POST','/api/execute',{'action':'shell','text':'whoami'})[0],400)
        self.assertEqual(self.req('POST','/api/execute',{'action':'app','id':'not-configured'})[0],400)
        self.assertEqual(self.req('POST','/api/execute',{'action':'power','id':'shutdown','confirm':True})[0],400)
    def test_body_limit(self): self.assertEqual(self.req('POST','/api/execute',{'action':'command','text':'a'*9000})[0],413)
    def test_rate_limit(self):
        for _ in range(10):self.assertEqual(self.req('GET','/api/status',auth=False)[0],401)
        self.assertEqual(self.req('GET','/api/status',auth=False)[0],429)

if __name__=='__main__':unittest.main()
