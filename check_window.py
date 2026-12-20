"""Manual, opt-in native smoke check. No network or disk images. Not test discovery."""
import ctypes as c
from ctypes import wintypes as w
import os
import sys
import time

from app import Window
from tools_loop import Action, dispatch
from wing import Desktop
from win_target import Target, H, I, P, user, api, foreground, focus, ancestor, identity, checked


def check():
    root = Window()
    root.title('OpenWing • generated control check')
    root.geometry('380x110')
    target = Target()
    gate = Desktop(target)
    try:
        root.update()
        parent = root.winfo_id()
        top = ancestor(parent, 2)
        deadline = time.monotonic() + 1.5
        while top and foreground() != top and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        if not top or foreground() != top or identity(top)[0] != os.getpid():
            return 'SKIP: own window not foreground; no capture or input'
        create = api(user, 'CreateWindowExW', H, I, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                     I, I, I, I, H, H, H, P)
        edit = checked(create(0, 'EDIT', 'OPENWING 12345', 0x50000000, 15, 15, 330, 50,
                              parent, None, None, None))
        root.update()
        if foreground() != top:
            return 'SKIP: lost foreground before focus'
        api(user, 'SetFocus', H, H)(edit)
        root.update()
        expected = (top, edit, *identity(edit))
        if expected[2] != os.getpid() or focus() != expected:
            return 'SKIP: generated control not focused'
        # Deliberately bypass external-only pin selection ONLY for our own handles.
        target.bound = expected
        gate.enable()
        gate.share = True  # gate permits capture; no provider, no transport
        send = api(user, 'SendMessageW', w.LPARAM, H, I, w.WPARAM, w.LPARAM)
        send(target.verify(), 0xB1, 0, 0)  # EM_SETSEL
        before = send(target.verify(), 0xB0, 0, 0)
        start = time.perf_counter()
        image = dispatch(gate, Action('capture'))
        elapsed = (time.perf_counter() - start) * 1000
        checked(image and image.startswith(bytes.fromhex('89504e470d0a1a0a')))
        checked(focus() == expected)
        dispatch(gate, Action('key', key='right'))
        root.update()
        after = send(target.verify(), 0xB0, 0, 0)
        checked(before == 0 and after == 0x10001 and not gate.held and not target.pending)
        print(f'PASS own EDIT: PNG {len(image)} bytes in {elapsed:.2f} ms; caret 0 -> 1; released')
        return None
    finally:
        gate.stop()
        root.destroy()


if __name__ == '__main__':
    if sys.argv[1:] != ['--own-window']:
        sys.exit('Requires --own-window')
    sys.exit(check())
