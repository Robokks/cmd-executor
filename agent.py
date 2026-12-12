"""RoBo Remote PC Controller: authenticated, tailnet-only Windows launcher."""
from __future__ import annotations
import argparse, ctypes, hmac, ipaddress, json, logging, os, re, secrets, shutil, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from collections import deque

VERSION = '1.3.0'
from remote import capture, keyboard_events, pointer_events, send_events, foreground, desktop_bounds, prepare_dpi, drag_events, send_drag, clipboard_win, validate_clipboard
BASE = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
DATA = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'RoBoRemotePC'
CGNAT = ipaddress.ip_network('100.64.0.0/10')
LOG = logging.getLogger('robo')
MAX_BODY = 8192

DEFAULT = {
 'port': 8765, 'allow_power_actions': False, 'allow_remote_control': False,
 'apps': [
  {'id':'claude','name':'Claude','type':'start_app','match':['Claude','Claude Desktop'],'fallback':'https://claude.ai/new','aliases':['claude desktop']},
  {'id':'chatgpt','name':'ChatGPT','type':'start_app','match':['ChatGPT'],'fallback':'https://chatgpt.com/','aliases':['chat gpt','chatgpt desktop']},
  {'id':'vscode','name':'VS Code','type':'exe','paths':[r'%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe',r'%ProgramFiles%\Microsoft VS Code\Code.exe'],'aliases':['visual studio code','code']},
  {'id':'labview','name':'LabVIEW','type':'exe_glob','paths':[r'%ProgramFiles%\National Instruments\LabVIEW *\LabVIEW.exe',r'%ProgramFiles(x86)%\National Instruments\LabVIEW *\LabVIEW.exe'],'aliases':[]},
  {'id':'pycharm','name':'PyCharm','type':'exe_glob','paths':[r'%ProgramFiles%\JetBrains\PyCharm*\bin\pycharm64.exe',r'%LOCALAPPDATA%\Programs\PyCharm*\bin\pycharm64.exe'],'aliases':[]},
  {'id':'explorer','name':'Explorer','type':'system','target':'explorer.exe','aliases':['file explorer']},
  {'id':'powershell','name':'PowerShell','type':'system','target':'powershell.exe','aliases':[]},
  {'id':'taskmgr','name':'Task Manager','type':'system','target':'Taskmgr.exe','aliases':[]},
 ],
 'folders': [
  {'id':'downloads','name':'Downloads','path':r'%USERPROFILE%\Downloads'},
  {'id':'documents','name':'Documents','path':r'%USERPROFILE%\Documents'},
 ],
 'folder_roots':[r'%USERPROFILE%'],
 'scripts':[],
}

def atomic_json(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=2), encoding='utf-8')
    os.replace(tmp, path)

def init_data(data):
    data.mkdir(parents=True, exist_ok=True)
    cfg = data/'config.json'; token = data/'token.txt'
    if not cfg.exists(): atomic_json(cfg, DEFAULT)
    if not token.exists():
        try:
            with token.open('x',encoding='ascii') as f: f.write(secrets.token_urlsafe(32)+'\n')
        except FileExistsError: pass
    key = token.read_text(encoding='ascii').strip()
    if len(key) < 32: raise ValueError('Invalid token.txt; delete it to regenerate a strong token.')
    config = json.loads(cfg.read_text(encoding='utf-8-sig'))
    validate_config(config)
    return config, key

def validate_config(config):
    if not isinstance(config,dict): raise ValueError('config must be an object')
    if type(config.get('port')) is not int or not 1024 <= config['port'] <= 65535: raise ValueError('port must be 1024–65535')
    seen=set()
    for group in ('apps','folders','scripts'):
        if not isinstance(config.get(group),list): raise ValueError(f'{group} must be a list')
        for item in config[group]:
            if not isinstance(item,dict) or not re.fullmatch(r'[a-z0-9_-]+',str(item.get('id',''))) or not isinstance(item.get('name'),str) or not item['name'].strip(): raise ValueError(f'Invalid entry in {group}')
            if item['id'] in seen: raise ValueError('Duplicate shortcut id: '+item['id'])
            seen.add(item['id'])
    if not isinstance(config.get('folder_roots'),list): raise ValueError('folder_roots must be a list')

def expand(s): return os.path.expanduser(os.path.expandvars(s))

def tailscale_ip():
    candidates=[shutil.which('tailscale'),str(Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Tailscale'/'tailscale.exe')]
    for candidate in candidates:
        if not candidate or not Path(candidate).is_file(): continue
        try:
            out=subprocess.check_output([candidate,'ip','-4'],text=True,timeout=5,stderr=subprocess.DEVNULL).strip()
            for line in out.splitlines():
                if ipaddress.ip_address(line.strip()) in CGNAT: return line.strip()
        except (OSError,ValueError,subprocess.SubprocessError): pass
    raise RuntimeError('No active Tailscale IPv4 found. Connect Tailscale on this PC first.')

def normalized(s): return ' '.join(s.casefold().strip().split())

def parse_command(text,cfg):
    text=text.strip(); n=normalized(text)
    if not n: raise ValueError('Enter a command.')
    if n in ('screenshot','take screenshot','take a screenshot','capture screen'): return {'action':'screenshot'}
    if n in ('status','check status','pc status','check pc'): return {'action':'status'}
    if n in ('list running apps','list processes','running apps'): return {'action':'processes'}
    if n in ('lock','lock pc','restart','restart pc','shutdown','shutdown pc'):
        return {'action':'power','id':n.split()[0]}
    folder_match=re.match(r'^open\s+(?:folder|directory)\s+(.+)$',text,re.I)
    if folder_match:
        original=folder_match.group(1).strip().strip('"')
        if re.match(r'^[a-zA-Z]:[\\/]',original): return {'action':'folder_path','path':original}
    target=re.sub(r'^(?:open|launch|start|run)\s+','',n)
    for group,action in [('apps','app'),('folders','folder'),('scripts','script')]:
        for item in cfg[group]:
            if target in [normalized(s) for s in [item['id'],item['name'],*item.get('aliases',[])]]:
                return {'action':action,'id':item['id']}
    raise ValueError('Unknown command. Use a configured shortcut or “open folder D:\\path”.')

class WindowsBackend:
    def screenshot(self,live=False,quality='balanced'): return capture(False,live,quality)
    def drag(self,events): send_drag(events)
    def clipboard(self,value=None): return clipboard_win(value)
    def foreground(self): return foreground()
    def bounds(self): return desktop_bounds()
    def input(self,events): send_events(events)
    def __init__(self):
        if os.name != 'nt': raise RuntimeError('The real launcher requires Windows.')
        prepare_dpi()
        self.windows=Path(os.environ.get('SystemRoot',r'C:\Windows')); self.system=self.windows/'System32'
    def launch(self,exe,args=(),cwd=None):
        subprocess.Popen([str(exe),*map(str,args)],cwd=cwd,close_fds=True)
    def ps(self,script):
        return subprocess.check_output([str(self.system/'WindowsPowerShell/v1.0/powershell.exe'),'-NoProfile','-NonInteractive','-Command',script],timeout=12,encoding='utf-8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW)
    def start_app(self,item):
        try:
            raw=self.ps('[Console]::OutputEncoding=[Text.Encoding]::UTF8; @(Get-StartApps | Select-Object Name,AppID) | ConvertTo-Json -Compress')
            apps=json.loads(raw or '[]') or []; apps=apps if isinstance(apps,list) else [apps]
            wanted={normalized(x) for x in item['match']}
            for app in apps:
                if normalized(app.get('Name','')) in wanted and app.get('AppID'):
                    self.launch(self.windows/'explorer.exe',['shell:AppsFolder\\'+app['AppID']]); return 'Launch requested via Windows Start Apps.'
        except (OSError,ValueError,subprocess.SubprocessError): LOG.warning('Start Apps lookup failed',exc_info=True)
        fallback=item.get('fallback')
        if fallback and urlsplit(fallback).scheme=='https':
            os.startfile(fallback); return 'Desktop app not found; opened web version instead.'
        raise ValueError('Installed app not found. Configure its executable path.')
    def app(self,item):
        kind=item['type']
        if kind=='start_app': return self.start_app(item)
        if kind=='system':
            target=item['target']
            if target not in ('explorer.exe','powershell.exe','Taskmgr.exe'): raise ValueError('Unknown system application.')
            exe=self.windows/'explorer.exe' if target=='explorer.exe' else self.system/('WindowsPowerShell/v1.0/powershell.exe' if target=='powershell.exe' else target)
        elif kind in ('exe','exe_glob'):
            import glob
            paths=[]
            for p in item['paths']:
                paths.extend(sorted(glob.glob(expand(p)),reverse=True) if kind=='exe_glob' else [expand(p)])
            exe=next((Path(p) for p in paths if Path(p).is_file() and Path(p).suffix.lower()=='.exe'),None)
            if exe is None: raise ValueError('Application not found. Edit paths in config.json.')
        else: raise ValueError('Unsupported app type.')
        self.launch(exe,item.get('args',[])); return 'Application launch requested.'
    def folder(self,path):
        self.launch(self.windows/'explorer.exe',[str(path)]); return 'Folder open requested.'
    def script(self,item):
        path=Path(expand(item['path'])).resolve(strict=True)
        if not path.is_file(): raise ValueError('Script not found.')
        if str(path).startswith('\\\\'): raise ValueError('Network scripts are not supported.')
        ext=path.suffix.lower(); args=item.get('args',[])
        if ext=='.exe': self.launch(path,args,str(path.parent))
        elif ext=='.py':
            interpreter=Path(expand(item['python_exe'])).resolve(strict=True)
            if interpreter.suffix.lower()!='.exe': raise ValueError('Configure a Python executable.')
            self.launch(interpreter,[str(path),*args],str(path.parent))
        elif ext=='.ps1': self.launch(self.system/'WindowsPowerShell/v1.0/powershell.exe',['-NoProfile','-File',str(path),*args],str(path.parent))
        elif ext in ('.bat','.cmd'):
            if args: raise ValueError('BAT/CMD shortcuts do not accept arguments; use a locally written wrapper.')
            os.startfile(str(path))
        else: raise ValueError('Unsupported script extension.')
        return 'Configured script launch requested; completion is not tracked.'
    def processes(self):
        raw=self.ps('[Console]::OutputEncoding=[Text.Encoding]::UTF8; @(Get-Process | Where-Object {$_.MainWindowTitle} | Select-Object -First 100 ProcessName,Id,MainWindowTitle) | ConvertTo-Json -Compress')
        result=json.loads(raw or '[]') or []; return result if isinstance(result,list) else [result]
    def power(self,action):
        if action=='lock':
            if not ctypes.windll.user32.LockWorkStation(): raise OSError('Windows refused lock request.')
        else: self.launch(self.system/'shutdown.exe',['/r' if action=='restart' else '/s','/t','0'])
        return 'Windows power action requested.'

class DemoBackend:
    def screenshot(self,live=False,quality='balanced'): return capture(True,live,quality)
    def drag(self,events): pass
    def clipboard(self,value=None):
        if value is not None:self.clip=value;return None
        return getattr(self,'clip','')
    def foreground(self): return {'id':'demo','title':'Demo window'}
    def bounds(self): return (0,0,960,540)
    def input(self,events): pass
    def app(self,item): return 'DEMO: launch '+item['name']
    def folder(self,path): return 'DEMO: open '+str(path)
    def script(self,item): return 'DEMO: run '+item['name']
    def processes(self): return [{'ProcessName':'demo','Id':0,'MainWindowTitle':'Demo only'}]
    def power(self,action): return 'DEMO: '+action

class Controller:
    def __init__(self,cfg,backend,demo=False):
        self.cfg=cfg; self.backend=backend; self.demo=demo; self.history=deque(maxlen=100); self.lock=threading.Lock(); self.started=time.monotonic(); self.last_capture=0
    def status(self): return {'version':VERSION,'computer':os.environ.get('COMPUTERNAME','Local computer'),'demo':self.demo,'uptime_s':int(time.monotonic()-self.started)}
    def catalog(self):
        return {g:[{k:i[k] for k in ('id','name')} for i in self.cfg[g]] for g in ('apps','folders','scripts')} | {'allow_power_actions':self.cfg.get('allow_power_actions') is True,'allow_remote_control':self.cfg.get('allow_remote_control') is True or self.demo}
    def folder_path(self,raw,restrict):
        expanded=expand(raw)
        if expanded.startswith(('\\\\','//')): raise ValueError('Network and device paths are not allowed.')
        p=Path(expanded)
        if not p.is_absolute(): raise ValueError('Use an absolute folder path.')
        p=p.resolve(strict=True)
        if str(p).startswith(('\\\\','//')): raise ValueError('Network and device paths are not allowed.')
        if not p.is_dir(): raise ValueError('Folder does not exist.')
        if restrict:
            roots=[Path(expand(r)).resolve() for r in self.cfg['folder_roots']]
            if not any(p.is_relative_to(r) for r in roots): raise ValueError('Folder is outside the configured allowed roots.')
        return p
    def execute(self,request):
        if not isinstance(request,dict): raise ValueError('Expected a JSON object.')
        action=request.get('action'); ident=request.get('id')
        if action=='command':
            if not isinstance(request.get('text'),str): raise ValueError('Command text required.')
            request=parse_command(request['text'],self.cfg) | {'confirm':request.get('confirm')}; action=request['action']; ident=request.get('id')
        if action=='status': return {'message':'Agent is responding.','status':self.status()}
        if action=='processes': return {'message':'Visible-window process list.','processes':self.backend.processes()}
        with self.lock:
            if action in ('screenshot','foreground','keyboard','pointer','drag','clipboard_read','clipboard_write'):
                if not (self.demo or self.cfg.get('allow_remote_control') is True):
                    raise ValueError('Remote desktop disabled. Enable locally in config.json or launch with --remote-control.')
                if action=='foreground':
                    return {'message':'Active window checked.','foreground':self.backend.foreground()}
                if action=='screenshot':
                    now=time.monotonic()
                    if now-self.last_capture<0.20: raise ValueError('Capture rate limited. Try again.')
                    self.last_capture=now
                    frame=self.backend.screenshot(request.get('live') is True,request.get('quality','balanced'))
                    return {'message':'Screenshot captured.','screenshot':frame,'foreground':self.backend.foreground()}
                if request.get('confirm') is not True: raise ValueError('Enable remote input for this session first.')
                if action=='clipboard_read':
                    return {'message':'Clipboard text received.','text':self.backend.clipboard()}
                if action=='clipboard_write':
                    value=request.get('text');validate_clipboard(value);self.backend.clipboard(value)
                    return {'message':'PC clipboard updated.'}
                if action=='drag':
                    if request.get('bounds')!=list(self.backend.bounds()):raise ValueError('Display layout changed. Refresh screenshot.')
                    self.backend.drag(drag_events(request))
                    return {'message':'Drag completed.','foreground':self.backend.foreground()}
                if action=='keyboard':
                    events=keyboard_events(request); target=self.backend.foreground()
                    if not target['id'] or request.get('target')!=target: raise ValueError('Active window changed. Refresh the screen or window before typing.')
                else:
                    if request.get('bounds')!=list(self.backend.bounds()): raise ValueError('Display layout changed. Refresh screenshot.')
                    events=pointer_events(request)
                self.backend.input(events)
                # Do not log typed text, screenshots or foreground titles.
                return {'message':'Remote input sent.','foreground':self.backend.foreground()}
            if action in ('app','folder','script'):
                group={'app':'apps','folder':'folders','script':'scripts'}[action]
                item=next((i for i in self.cfg[group] if i['id']==ident),None)
                if item is None: raise ValueError('Shortcut not found.')
                msg=self.backend.folder(self.folder_path(item['path'],False)) if action=='folder' else getattr(self.backend,action)(item)
                label=item['name']
            elif action=='folder_path':
                if not isinstance(request.get('path'),str): raise ValueError('Folder path required.')
                p=self.folder_path(request['path'],True); msg=self.backend.folder(p); label=str(p)
            elif action=='power':
                if self.cfg.get('allow_power_actions') is not True: raise ValueError('Power actions disabled in config.json.')
                if ident not in ('lock','restart','shutdown') or request.get('confirm') is not True: raise ValueError('Power action requires explicit confirmation.')
                msg=self.backend.power(ident); label=ident
            else: raise ValueError('Unsupported command.')
            record={'time':time.strftime('%Y-%m-%d %H:%M:%S'),'action':action,'name':label,'message':msg}; self.history.appendleft(record)
            LOG.info('%s %s: %s',action,label,msg)
            return {'message':msg,'record':record}

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,addr,controller,token):
        super().__init__(addr,Handler); self.controller=controller; self.token=token; self.hosts={f'{addr[0]}:{self.server_port}',addr[0]}; self.failures={}; self.auth_lock=threading.Lock()
    def get_request(self):
        sock,addr=super().get_request(); sock.settimeout(10); return sock,addr

class Handler(BaseHTTPRequestHandler):
    server_version='RoBoRemotePC'; sys_version=''
    def log_message(self,fmt,*args): LOG.debug(fmt,*args)
    def send(self,status,content,kind='application/json; charset=utf-8'):
        data=content if isinstance(content,bytes) else json.dumps(content,ensure_ascii=False).encode('utf-8')
        self.send_response(status); self.send_header('Content-Type',kind); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"); self.end_headers(); self.wfile.write(data)
    def error(self,status,msg): self.send(status,{'ok':False,'error':msg})
    def check_host(self):
        if self.headers.get('Host','').lower() not in self.server.hosts: self.error(403,'Use the displayed Tailscale IP address.'); return False
        origin=self.headers.get('Origin')
        if origin and origin.lower() != 'http://'+self.headers.get('Host','').lower(): self.error(403,'Cross-origin requests are not allowed.'); return False
        return True
    def auth(self):
        address=self.client_address[0]; now=time.monotonic()
        with self.server.auth_lock:
            old=[t for t in self.server.failures.get(address,[]) if now-t<60]
            if len(old)>=10: self.error(429,'Too many attempts. Try again in one minute.'); return False
            value=self.headers.get('Authorization','')
            if not hmac.compare_digest(value.encode('utf-8'),('Bearer '+self.server.token).encode('utf-8')):
                self.server.failures[address]=old+[now]; self.error(401,'Invalid access token.'); return False
            self.server.failures.pop(address,None)
        return True
    def do_GET(self):
        if not self.check_host(): return
        routes={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','application/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8')}
        if self.path in routes:
            name,kind=routes[self.path]; self.send(200,(BASE/'web'/name).read_bytes(),kind); return
        if self.path not in ('/api/status','/api/catalog','/api/history'): self.error(404,'Not found.'); return
        if not self.auth(): return
        c=self.server.controller
        if self.path=='/api/status': data=c.status()
        elif self.path=='/api/catalog': data=c.catalog()
        else:
            with c.lock: data=list(c.history)
        self.send(200,{'ok':True,'data':data})
    def do_POST(self):
        if not self.check_host(): return
        if self.path!='/api/execute': self.error(404,'Not found.'); return
        if not self.auth(): return
        if self.headers.get('Content-Type','').split(';')[0].strip()!='application/json': self.error(415,'Use application/json.'); return
        try: size=int(self.headers.get('Content-Length','0'))
        except ValueError: self.error(400,'Invalid content length.'); return
        if not 0<size<=MAX_BODY: self.error(413,'Request size invalid.'); return
        try:
            request=json.loads(self.rfile.read(size)); result=self.server.controller.execute(request)
        except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as e: self.error(400,str(e)); return
        except Exception: LOG.exception('Unhandled command error'); self.error(500,'Command failed; see agent log.'); return
        self.send(200,{'ok':True,'data':result})

def main():
    p=argparse.ArgumentParser(); p.add_argument('--demo',action='store_true',help='Localhost simulation only; never launches apps.'); p.add_argument('--data-dir',type=Path,default=DATA); p.add_argument('--show-token',action='store_true'); p.add_argument('--port',type=int); p.add_argument('--remote-control',action='store_true',help='Enable screenshot and remote input for this run.'); args=p.parse_args()
    config,token=init_data(args.data_dir)
    if args.remote_control: config['allow_remote_control']=True
    if args.show_token: print(token); return
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',handlers=[logging.StreamHandler(),logging.FileHandler(args.data_dir/'agent.log',encoding='utf-8')])
    ip='127.0.0.1' if args.demo else tailscale_ip(); port=args.port or config['port']
    c=Controller(config,DemoBackend() if args.demo else WindowsBackend(),args.demo)
    server=Server((ip,port),c,token)
    print(f'RoBo Remote PC Controller {VERSION}\nOpen http://{ip}:{server.server_port}\nAccess token: {token}\nSettings: {args.data_dir / "config.json"}\nRemote desktop enabled: {c.catalog()["allow_remote_control"]}\nKeep this window running. Press Ctrl+C to stop.',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=='__main__':
    try: main()
    except Exception as e: print(f'ERROR: {e}',file=sys.stderr); sys.exit(1)
