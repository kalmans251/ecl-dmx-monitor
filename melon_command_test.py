"""Explicit, manual Windows media-command compatibility test. Not a production backend."""
import argparse
import ctypes
from ctypes import wintypes as w
import json
import sys
import time
from melon_desktop import desktop_state
from melon_media import desktop_check

COMMANDS={"play":46,"pause":47,"next":11,"previous":12,"stop":13,"toggle":14}

def send(action):
    if sys.platform!="win32": raise RuntimeError("Windows only")
    state,win,pids=desktop_state(desktop_check())
    if win is None: raise RuntimeError(state["error"])
    user=ctypes.WinDLL("user32",use_last_error=True)
    user.IsWindow.argtypes=[w.HWND]
    user.IsWindow.restype=w.BOOL
    user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    user.GetWindowThreadProcessId.restype=w.DWORD
    user.SendMessageTimeoutW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM,w.UINT,w.UINT,ctypes.POINTER(ctypes.c_size_t)]
    user.SendMessageTimeoutW.restype=ctypes.c_ssize_t
    hwnd=win["hwnd"]
    pid=w.DWORD()
    if not user.IsWindow(hwnd) or not user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or pid.value!=win["pid"] or pid.value not in pids:
        raise RuntimeError("Melon target window changed")
    result=ctypes.c_size_t()
    ctypes.set_last_error(0)
    # Single targeted message, no global key injection, no repeat.
    # Windows can forward an unhandled APPCOMMAND to the shell.
    delivered=bool(user.SendMessageTimeoutW(hwnd,0x0319,hwnd,COMMANDS[action]<<16,0x0001|0x0002|0x0020,1500,ctypes.byref(result)))
    err=ctypes.get_last_error()
    time.sleep(1)
    after,_,_=desktop_state(desktop_check())
    return {"action":action,"pid":pid.value,"delivered":delivered,"message_result":result.value if delivered else None,
            "win32_error":err if not delivered else 0,"before":state.get("window_title"),"after":after.get("window_title"),
            "playback_verified":False,"note":"Message result does not prove actual playback. Check Melon manually. No automatic retry."}

def main():
    p=argparse.ArgumentParser(description="Manual Melon compatibility test; close all other media players first")
    p.add_argument("action",choices=sorted(COMMANDS))
    p.add_argument("--confirm",action="store_true",help="Confirm other media applications are closed and send one command")
    a=p.parse_args()
    if not a.confirm: p.error("Close other media players, then add --confirm.")
    print("Sending one test command to Melon...",flush=True)
    try:
        print(json.dumps(send(a.action),ensure_ascii=False,indent=2),flush=True)
        return 0
    except Exception as e:
        print(json.dumps({"error":str(e)},ensure_ascii=False,indent=2),flush=True)
        return 1
if __name__=="__main__": sys.exit(main())
