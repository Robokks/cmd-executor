"""Desktop screenshot and input, only for explicitly enabled local sessions."""
import ctypes as C
from ctypes import wintypes as W
import base64, io, math, time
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
    kind=request.get('kind')
    if kind=='relative':
        dx,dy=request.get('dx'),request.get('dy')
        if any(type(v) is not int or not -500<=v<=500 for v in (dx,dy)):raise ValueError('Invalid touchpad movement.')
        return [mouse_event(dx,dy,flags=0x2001)]
    if kind in ('current_click','current_right','current_double'):
        down,up=(8,16) if kind=='current_right' else (2,4)
        return [mouse_event(flags=down),mouse_event(flags=up)]*(2 if kind=='current_double' else 1)
    if kind=='current_scroll':
        delta=request.get('delta')
        if type(delta) is not int or delta not in (-480,-240,-120,120,240,480):raise ValueError('Invalid scroll delta.')
        return [mouse_event(data=delta,flags=0x800)]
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

def send_events(events,check_local=True):
    u=C.WinDLL('user32',use_last_error=True);send=u.SendInput
    send.argtypes=[W.UINT,C.POINTER(INPUT),C.c_int];send.restype=W.UINT
    if check_local and any(u.GetAsyncKeyState(v)&0x8000 for v in (16,17,18,91,92,1,2)):raise OSError('Release local modifier or mouse buttons first.')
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

def drag_events(request):
    values=[request.get(k) for k in ('x','y','end_x','end_y')]
    if any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in values):raise ValueError('Invalid drag coordinates.')
    x,y,ex,ey=values
    if math.hypot(ex-x,ey-y)<.002:raise ValueError('Drag distance too small.')
    move=lambda a,b:mouse_event(round(a*65535),round(b*65535),flags=0xE001)
    return [move(x,y),mouse_event(flags=2)]+[move(x+(ex-x)*i/12,y+(ey-y)*i/12) for i in range(1,13)]+[mouse_event(flags=4)]

def send_drag(events):
    # A complete drag is one bounded server operation, not a held button across network requests.
    send_events(events[:1])
    try:
        send_events(events[1:2])
        time.sleep(.06)
        for e in events[2:-1]:
            send_events([e],check_local=False)
            time.sleep(.025)
    finally:
        send_events([events[-1]],check_local=False)

MAX_CLIPBOARD_CHARS=1500
def validate_clipboard(text):
    if not isinstance(text,str) or len(text)>MAX_CLIPBOARD_CHARS or '\0' in text:raise ValueError('Clipboard accepts up to 1500 text characters without NUL.')
    try:return text.encode('utf-16-le')+b'\0\0'
    except UnicodeError as e:raise ValueError('Invalid Unicode text.') from e

def clipboard_win(write=None):
    u=C.WinDLL('user32',use_last_error=True);k=C.WinDLL('kernel32',use_last_error=True)
    u.OpenClipboard.argtypes=[W.HWND];u.OpenClipboard.restype=W.BOOL
    u.CloseClipboard.restype=W.BOOL
    u.EmptyClipboard.restype=W.BOOL
    u.GetClipboardData.argtypes=[W.UINT];u.GetClipboardData.restype=W.HANDLE
    u.SetClipboardData.argtypes=[W.UINT,W.HANDLE];u.SetClipboardData.restype=W.HANDLE
    u.IsClipboardFormatAvailable.argtypes=[W.UINT];u.IsClipboardFormatAvailable.restype=W.BOOL
    u.GetForegroundWindow.restype=W.HWND
    u.CreateWindowExW.argtypes=[DWORD,W.LPCWSTR,W.LPCWSTR,DWORD,C.c_int,C.c_int,C.c_int,C.c_int,W.HWND,W.HMENU,W.HINSTANCE,C.c_void_p]
    u.CreateWindowExW.restype=W.HWND
    u.DestroyWindow.argtypes=[W.HWND];u.DestroyWindow.restype=W.BOOL
    k.GlobalAlloc.argtypes=[W.UINT,C.c_size_t];k.GlobalAlloc.restype=W.HANDLE
    k.GlobalLock.argtypes=[W.HANDLE];k.GlobalLock.restype=C.c_void_p
    k.GlobalUnlock.argtypes=[W.HANDLE];k.GlobalUnlock.restype=W.BOOL
    k.GlobalSize.argtypes=[W.HANDLE];k.GlobalSize.restype=C.c_size_t
    k.GlobalFree.argtypes=[W.HANDLE];k.GlobalFree.restype=W.HANDLE
    # Use a hidden window owned by this thread for clipboard ownership, not a foreign HWND.
    hwnd=u.CreateWindowExW(0,'STATIC','RoBo Clipboard',0,0,0,0,0,None,None,None,None)
    if not hwnd:raise OSError('Cannot create clipboard owner.')
    opened=False;mem=None
    try:
        for _ in range(8):
            if u.OpenClipboard(hwnd):opened=True;break
            time.sleep(.025)
        if not opened:raise OSError('Windows clipboard is busy.')
        if write is None:
            if not u.IsClipboardFormatAvailable(13):return ''
            handle=u.GetClipboardData(13)
            if not handle:raise OSError('Cannot read clipboard.')
            size=k.GlobalSize(handle)
            if size>65536:raise ValueError('Clipboard text too large.')
            ptr=k.GlobalLock(handle)
            if not ptr:raise OSError('Cannot lock clipboard.')
            try:
                data=C.string_at(ptr,size)
                value=data[:len(data)//2*2].decode('utf-16-le',errors='replace').split('\0',1)[0]
            finally:k.GlobalUnlock(handle)
            validate_clipboard(value)
            return value
        data=validate_clipboard(write)
        mem=k.GlobalAlloc(0x0002,len(data))
        if not mem:raise OSError('Clipboard allocation failed.')
        ptr=k.GlobalLock(mem)
        if not ptr:raise OSError('Clipboard lock failed.')
        try:C.memmove(ptr,data,len(data))
        finally:k.GlobalUnlock(mem)
        if not u.EmptyClipboard() or not u.SetClipboardData(13,mem):raise OSError('Clipboard write failed.')
        mem=None # Ownership transferred to Windows.
        return None
    finally:
        if mem:k.GlobalFree(mem)
        if opened:u.CloseClipboard()
        u.DestroyWindow(hwnd)

PRESETS={'fast':((960,540),45),'balanced':((1600,1000),65),'sharp':((2560,1440),82)}
def capture(demo=False,live=False,quality='balanced'):
    if not isinstance(quality,str) or quality not in PRESETS:raise ValueError('Unknown display quality.')
    if demo:
        im=Image.new('RGB',(960,540),'#12263e')
        d=ImageDraw.Draw(im);d.rectangle((50,80,910,490),fill='#e9f1fb');d.text((78,108),'RoBo remote desktop - SIMULATION',fill='#12263e')
        bounds=(0,0,960,540)
    else:
        bounds=desktop_bounds();im=ImageGrab.grab(all_screens=True)
        if im.size!=bounds[2:]:
            im.close();raise OSError('Display geometry changed; refresh the desktop.')
    try:
        im.thumbnail(PRESETS[quality][0] if live else (3840,2160))
        with io.BytesIO() as out:
            fmt='JPEG' if live else 'PNG'
            if live:im.convert('RGB').save(out,format=fmt,quality=PRESETS[quality][1])
            else:im.save(out,format=fmt)
            data=out.getvalue()
        mime='image/jpeg' if live else 'image/png'
        return {'image':'data:'+mime+';base64,'+base64.b64encode(data).decode('ascii'),'width':im.width,'height':im.height,'bounds':list(bounds),'demo':demo}
    finally:im.close()
