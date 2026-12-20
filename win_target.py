"""Narrow Win32 adapter. No global keyboard/mouse injection or desktop DC."""
import ctypes as c
from ctypes import wintypes as w
import os
import struct
import zlib

from tools_loop import KEYS

user = c.WinDLL('user32', use_last_error=True)
gdi = c.WinDLL('gdi32', use_last_error=True)
H = w.HANDLE
I = c.c_int
P = c.c_void_p


def api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.argtypes = args
    fn.restype = result
    return fn


foreground = api(user, 'GetForegroundWindow', H)
owner = api(user, 'GetWindowThreadProcessId', w.DWORD, H, P)
thread_info = api(user, 'GetGUIThreadInfo', I, w.DWORD, P)
ancestor = api(user, 'GetAncestor', H, H, I)
rect = api(user, 'GetClientRect', I, H, P)
post_message = api(user, 'PostMessageW', I, H, I, w.WPARAM, w.LPARAM)
paint = api(user, 'SendMessageTimeoutW', w.LPARAM, H, I, w.WPARAM, w.LPARAM, I, I, P)
new_dc = api(gdi, 'CreateCompatibleDC', H, H)
new_bitmap = api(gdi, 'CreateDIBSection', H, H, P, I, P, H, I)
select = api(gdi, 'SelectObject', H, H, H)
delete = api(gdi, 'DeleteObject', I, H)
delete_dc = api(gdi, 'DeleteDC', I, H)


class Info(c.Structure):
    _fields_ = [('cb', w.DWORD), ('flags', w.DWORD), ('active', H), ('focus', H),
                ('capture', H), ('menu', H), ('move', H), ('caret', H), ('box', w.RECT)]


def checked(value):
    if not value:
        raise OSError('Windows target unavailable or operation refused.')
    return value


def identity(hwnd):
    pid = w.DWORD()
    tid = checked(owner(hwnd, c.byref(pid)))
    return pid.value, tid


def focus():
    top = checked(foreground())
    pid, tid = identity(top)
    info = Info()
    info.cb = c.sizeof(info)
    checked(thread_info(tid, c.byref(info)))
    checked(info.focus and not (info.capture or info.menu or info.move))
    checked(ancestor(info.focus, 2) == top and identity(info.focus) == (pid, tid))
    return top, info.focus, pid, tid


def size(hwnd):
    r = w.RECT()
    checked(rect(hwnd, c.byref(r)))
    checked(0 < r.right <= 2048 and 0 < r.bottom <= 2048)
    return r.right, r.bottom


def post(hwnd, message, code, param):
    checked(post_message(hwnd, message, code, param))


def encode(width, height, pixels):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = bytearray()
    stride = 4 * width
    for i in range(0, len(pixels), stride):
        row = pixels[i:i + stride]
        rgb = bytearray(3 * width)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[0::4]
        rows.append(0)
        rows.extend(rgb)
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return (bytes.fromhex('89504e470d0a1a0a') + chunk(b'IHDR', header)
            + chunk(b'IDAT', zlib.compress(rows, 1)) + chunk(b'IEND', b''))


class Target:
    def __init__(self):
        self.bound = None
        self.pending = None

    def bind(self):
        checked(not self.pending)
        target = focus()
        checked(target[2] != os.getpid())
        self.bound = target
        return f'PID {target[2]} / control {target[1]:X}'

    def verify(self):
        if not self.bound or focus() != self.bound:
            raise OSError('Target changed.')
        return self.bound[1]

    def size(self):
        return size(self.verify())

    def down(self, action):
        checked(not self.pending)
        action.validate(*self.size())
        if action.op == 'key':
            vk = 0x25 + KEYS.index(action.key)
            scan = user.MapVirtualKeyW(vk, 0)
            param = 1 | (scan << 16) | (1 << 24)
            down, up = (256, vk, param), (257, vk, param | 0xC0000000)
        elif action.op == 'click':
            param = action.x | (action.y << 16)
            down, up = (513, 1, param), (514, 0, param)
        else:
            raise ValueError('Not an input.')
        hwnd = self.verify()
        assert self.bound is not None
        post(hwnd, *down)
        self.pending = (self.bound, up)

    def up(self, action):
        if self.pending:
            bound, up = self.pending
            # A release follows the original control, never the new foreground.
            checked(identity(bound[1]) == bound[2:])
            post(bound[1], *up)
            self.pending = None

    def capture(self):
        width, height = self.size()
        header = struct.pack('<IiiHHIIiiII', 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = P()
        dc = checked(new_dc(None))
        bitmap = old = None
        try:
            bitmap = checked(new_bitmap(dc, header, 0, c.byref(bits), None, 0))
            old = checked(select(dc, bitmap))
            length = width * height * 4
            c.memset(bits, 0, length)
            # WM_PRINTCLIENT / PRF_CLIENT only. Never fall back to the screen.
            result = w.LPARAM()
            checked(paint(self.verify(), 0x318, dc, 4, 0x23, 500, c.byref(result)))
            checked(gdi.GdiFlush())
            checked(self.size() == (width, height))
            pixels = c.string_at(bits, length)
            checked(pixels.count(0) != length)
            return encode(width, height, pixels)
        finally:
            if old:
                select(dc, old)
            if bitmap:
                delete(bitmap)
            delete_dc(dc)

    def position(self):
        point = w.POINT()
        checked(user.GetCursorPos(c.byref(point)))
        return point.x, point.y

    def right(self):
        x, y = self.position()
        checked(x + 10 < user.GetSystemMetrics(76) + user.GetSystemMetrics(78))
        checked(user.SetCursorPos(x + 10, y))
