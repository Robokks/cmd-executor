"""Desktop screenshot and input, only for explicitly enabled local sessions."""
import ctypes as C
from ctypes import wintypes as W
import base64, io, math
from PIL import Image, ImageGrab, ImageDraw

KEYS={'enter':13,'tab':9,'escape':27,'backspace':8,'delete':46,'space':32,'left':37,'up':38,'right':39,'down':40,'home':36,'end':35,'pageup':33,'pagedown':34,'insert':45}
KEYS.update({chr(i).lower():i for i in range(65,91)})
KEYS.update({str(i):48+i for i in range(10)})
KEYS.update({f'f{i}':111+i for i in range(1,13)})
MODS={'ctrl':17,'alt':18,'shift':16,'win':91}
EXTENDED={33,34,35,36,37,38,39,40,45,46,91}
# Explicit Win32 sizes make the structure testable on non-Windows too.
DWORD=C.c_uint32; LONG=C.c_int32; WORD=C.c_uint16; PTR=C.c_size_t
class MOUSEINPUT(C.Structure):
    _fields_=[('dx',LONG),('dy',LONG),('mouseData',DWORD),('dwFlags',DWORD),('time',DWORD),('dwExtraInfo',PTR)]
class KEYBDINPUT(C.Structure):
    _fields_=[('wVk',WORD),('wScan',WORD),('dwFlags',DWORD),('time',DWORD),('dwExtraInfo',PTR)]
class HARDWAREINPUT(C.Structure):
    _fields_=[('uMsg',DWORD),('wParamL',WORD),('wParamH',WORD)]
class UNION(C.Union):
    _fields_=[('mi',MOUSEINPUT),('ki',KEYBDINPUT),('hi',HARDWAREINPUT)]
class INPUT(C.Structure):
    _anonymous_=('u',)
    _fields_=[('type',DWORD),('u',UNION)]

def key_event(vk=0,scan=0,flags=0):
    return INPUT(type=1,u=UNION(ki=KEYBDINPUT(vk,scan,flags,0,0)))
def vk_event(vk,up=False):
    return key_event(vk=vk,flags=(2 if up else 0)|(1 if vk in EXTENDED else 0))
def keyboard_events(request):
    if request.get('mode')=='text':
        text=request.get('text')
        if not isinstance(text,str) or not 1<=len(text)<=1500 or any(ord(c)<32 and c not in '\r\n\t' for c in text): raise ValueError('Enter 1–1500 characters without control characters.')
        events=[]
        for ch in text.replace('\r\n','\n').replace('\r','\n'):
            if ch in '\n\t':
                vk=13 if ch=='\n' else 9;events.extend((vk_event(vk),vk_event(vk,True)))
            else:
                raw=ch.encode('utf-16-le')
                for i in range(0,len(raw),2):
                    unit=int.from_bytes(raw[i:i+2],'little');events.extend((key_event(scan=unit,flags=4),key_event(scan=unit,flags=6)))
        return events
    if request.get('mode')=='key':
        key=request.get('key');mods=request.get('mods',[])
        if not isinstance(key,str) or key not in KEYS or not isinstance(mods,list) or any(not isinstance(m,str) or m not in MODS for m in mods) or len(set(mods))!=len(mods):raise ValueError('Invalid key or modifiers.')
        codes=[MODS[m] for m in mods]+[KEYS[key]]
        return [vk_event(v) for v in codes]+[vk_event(v,True) for v in reversed(codes)]
    raise ValueError('Invalid keyboard mode.')

def mouse_event(x=0,y=0,data=0,flags=0):
    return INPUT(type=0,u=UNION(mi=MOUSEINPUT(x,y,data&0xffffffff,flags,0,0)))
def pointer_events(request):
    x,y=request.get('x'),request.get('y')
    if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in (x,y)):raise ValueError('Pointer must be inside the captured screen.')
    # Absolute coordinates across the entire virtual desktop, including negative monitor origins.
    events=[mouse_event(round(x*65535),round(y*65535),flags=0xC001)]
    kind=request.get('kind')
    if kind in ('click','double','right'):
        down,up=(8,16) if kind=='right' else (2,4)
        events.extend([mouse_event(flags=down),mouse_event(flags=up)]*(2 if kind=='double' else 1))
    elif kind=='scroll':
        delta=request.get('delta')
        if type(delta) is not int or delta not in (-480,-240,-120,120,240,480):raise ValueError('Invalid scroll delta.')
        events.append(mouse_event(data=delta,flags=0x800))
    elif kind!='move':raise ValueError('Invalid pointer action.')
    return events

def foreground():
    u=C.windll.user32;u.GetForegroundWindow.restype=W.HWND
    u.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,C.c_int]
    h=u.GetForegroundWindow()
    if not h:return {'id':'','title':''}
    buf=C.create_unicode_buffer(512);u.GetWindowTextW(h,buf,len(buf))
    return {'id':str(h),'title':buf.value or '(untitled window)'}

def prepare_dpi():
    try:C.windll.user32.SetProcessDpiAwarenessContext(C.c_void_p(-4))
    except (AttributeError,OSError):pass

def desktop_bounds():
    u=C.windll.user32
    return tuple(u.GetSystemMetrics(i) for i in (76,77,78,79))

def send_events(events):
    u=C.WinDLL('user32',use_last_error=True);send=u.SendInput
    send.argtypes=[W.UINT,C.POINTER(INPUT),C.c_int];send.restype=W.UINT
    if any(u.GetAsyncKeyState(v)&0x8000 for v in (16,17,18,91,92,1,2)):raise OSError('Release local modifier or mouse buttons first.')
    if C.sizeof(INPUT)!=(40 if C.sizeof(C.c_void_p)==8 else 28):raise OSError('Unexpected INPUT structure size.')
    arr=(INPUT*len(events))(*events);n=send(len(events),arr,C.sizeof(INPUT))
    if n!=len(events):
        held={}
        for e in events[:n]:
            if e.type==1:
                k=e.ki;ident=(k.wVk,k.wScan,k.dwFlags&~2)
                if k.dwFlags&2:held.pop(ident,None)
                else:held[ident]=key_event(k.wVk,k.wScan,k.dwFlags|2)
            elif e.mi.dwFlags in (2,8):held[('mouse',e.mi.dwFlags)]=mouse_event(flags=e.mi.dwFlags*2)
            elif e.mi.dwFlags in (4,16):held.pop(('mouse',e.mi.dwFlags//2),None)
        if held:
            release=(INPUT*len(held))(*reversed(list(held.values())));send(len(release),release,C.sizeof(INPUT))
        raise OSError('Windows rejected some input; check session lock state, focus or elevation.')

def capture(demo=False,live=False):
    if demo:
        im=Image.new('RGB',(960,540),'#12263e')
        d=ImageDraw.Draw(im);d.rectangle((50,80,910,490),fill='#e9f1fb');d.text((78,108),'RoBo remote desktop - SIMULATION',fill='#12263e')
        bounds=(0,0,960,540)
    else:
        bounds=desktop_bounds();im=ImageGrab.grab(all_screens=True)
        if im.size!=bounds[2:]:
            im.close();raise OSError('Display geometry changed; refresh the desktop.')
    try:
        im.thumbnail((1600,1000) if live else (3840,2160))
        with io.BytesIO() as out:
            fmt='JPEG' if live else 'PNG'
            if live:im.convert('RGB').save(out,format=fmt,quality=65)
            else:im.save(out,format=fmt)
            data=out.getvalue()
        mime='image/jpeg' if live else 'image/png'
        return {'image':'data:'+mime+';base64,'+base64.b64encode(data).decode('ascii'),'width':im.width,'height':im.height,'bounds':list(bounds),'demo':demo}
    finally:im.close()
