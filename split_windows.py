"""Open two ordinary Chrome windows, then position them in the primary work area.

No automation browser, debugging port, injected script, login bypass or extension.
Only windows with a matching title or a newly opened Chrome window are moved.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

MONITOR_TITLE = "ECO LUMINOUS SYSTEM MONITORING"
MUSIC_TITLE = "YouTube Music"
MUSIC_URL = "https://music.youtube.com/"

def split_bounds(left, top, right, bottom, ratio=.60):
    width=right-left
    height=bottom-top
    if width<=0 or height<=0 or not .3<=ratio<=.7:
        raise ValueError("invalid work area or split ratio")
    first=round(width*ratio)
    return ((left,top,first,height),(left+first,top,width-first,height))

def chrome_path():
    import winreg
    for root in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
        for flag in (0,winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(root,r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe",0,winreg.KEY_READ|flag) as key:
                    p=Path(winreg.QueryValue(key,None))
                    if p.is_file(): return str(p)
            except OSError: pass
    for key in ("LOCALAPPDATA","PROGRAMFILES","PROGRAMFILES(X86)"):
        if os.environ.get(key):
            p=Path(os.environ[key])/"Google"/"Chrome"/"Application"/"chrome.exe"
            if p.is_file(): return str(p)
    p=shutil.which("chrome.exe")
    if p: return p
    raise RuntimeError("Google Chrome is not installed or cannot be located.")

def run(port=8080,ratio=.60,profile=None):
    if sys.platform!="win32": raise RuntimeError("Windows only")
    import ctypes
    from ctypes import wintypes as w
    user=ctypes.WinDLL("user32",use_last_error=True)
    # This is a separate launcher process. Do not change the server's DPI mode.
    try:
        user.SetProcessDpiAwarenessContext.argtypes=[ctypes.c_void_p]
        user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError,OSError):
        try: user.SetProcessDPIAware()
        except AttributeError: pass
    callback=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    user.EnumWindows.argtypes=[callback,w.LPARAM]
    user.IsWindowVisible.argtypes=[w.HWND]
    user.GetClassNameW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
    user.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
    user.ShowWindow.argtypes=[w.HWND,ctypes.c_int]
    user.MoveWindow.argtypes=[w.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,w.BOOL]
    user.MoveWindow.restype=w.BOOL
    user.SystemParametersInfoW.argtypes=[w.UINT,w.UINT,ctypes.c_void_p,w.UINT]
    def windows():
        found={}
        @callback
        def visit(hwnd,_):
            if user.IsWindowVisible(hwnd):
                cls=ctypes.create_unicode_buffer(128)
                user.GetClassNameW(hwnd,cls,len(cls))
                if cls.value=="Chrome_WidgetWin_1":
                    title=ctypes.create_unicode_buffer(1024)
                    user.GetWindowTextW(hwnd,title,len(title))
                    if title.value: found[int(hwnd)]=title.value
            return True
        user.EnumWindows(visit,0)
        return found
    rect=w.RECT()
    if not user.SystemParametersInfoW(0x0030,0,ctypes.byref(rect),0):
        raise ctypes.WinError(ctypes.get_last_error())
    bounds=split_bounds(rect.left,rect.top,rect.right,rect.bottom,ratio)
    chrome=chrome_path()
    base=[chrome]
    if profile:
        # Only an existing ordinary Chrome profile directory; no new data directory.
        if any(c in profile for c in ('/','\\',':','\x00')) or profile in ('.','..'):
            raise ValueError("Invalid Chrome profile directory name.")
        base+=["--profile-directory="+profile]
    def get_window(url,needle,exclude,area):
        existing=windows()
        matches=[h for h,t in existing.items() if needle.casefold() in t.casefold() and h not in exclude]
        if len(matches)==1:
            return matches[0]
        x,y,width,height=area
        subprocess.Popen(base+["--new-window",f"--window-position={x},{y}",f"--window-size={width},{height}",url])
        # Wait for the matching new top-level Chrome window. Never move an unrelated one.
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            candidates=[h for h,t in windows().items() if h not in existing and h not in exclude and needle.casefold() in t.casefold()]
            if len(candidates)==1: return candidates[0]
            time.sleep(.2)
        raise RuntimeError(f"Chrome window not identified: {needle}. Use Win+Left/Right to snap manually.")
    def position(hwnd,area):
        user.ShowWindow(hwnd,9) # SW_RESTORE (unmaximize)
        if not user.MoveWindow(hwnd,*area,True):
            raise ctypes.WinError(ctypes.get_last_error())
    # The dashboard's title is only available after HTTP server begins serving.
    left=get_window(f"http://127.0.0.1:{port}/",MONITOR_TITLE,set(),bounds[0])
    position(left,bounds[0])
    right=get_window(MUSIC_URL,MUSIC_TITLE,{left},bounds[1])
    position(right,bounds[1])
    print("ECL split: monitoring left / YouTube Music right.",flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8080)
    parser.add_argument("--ratio",type=float,default=.60)
    parser.add_argument("--profile",default=None)
    args=parser.parse_args()
    if not 1<=args.port<=65535: parser.error("invalid port")
    try: run(args.port,args.ratio,args.profile)
    except Exception as e:
        print(f"ECL split: {e}",file=sys.stderr,flush=True)
        sys.exit(1)
