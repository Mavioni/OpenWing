"""Run once per fresh interpreter. No real pointer, network or visible window."""
from time import perf_counter

start = perf_counter()
import app
import ctypes as c
from wing import Agent, MockProvider
from win_target import encode


class NoPointer:
    def position(self) -> tuple[int, int]:
        raise AssertionError('Unexpected observation')

    def right(self) -> None:
        raise AssertionError('Unexpected action')

    def forbidden(self, action=None):
        raise AssertionError('Unexpected desktop operation')

    bind = size = capture = down = up = forbidden


class Counters(c.Structure):
    # PROCESS_MEMORY_COUNTERS: two DWORDs followed by eight SIZE_T fields.
    _fields_ = [('cb', c.c_uint32), ('faults', c.c_uint32),
                ('peak', c.c_size_t), ('working_set', c.c_size_t),
                ('quota_and_pagefile', c.c_size_t * 6)]


if __name__ == '__main__':
    root = app.Window()
    root.withdraw()
    panel = app.Panel(root, NoPointer())
    root.update_idletasks()
    elapsed = perf_counter() - start
    counters = Counters()
    counters.cb = c.sizeof(counters)
    # The -1 pseudo-handle refers only to this process. No memory contents read.
    if not c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1), c.byref(counters), counters.cb):
        raise c.WinError()
    reply = Agent(MockProvider()).ask('hello')
    print(f'hidden_ready_ms={elapsed * 1000:.2f} working_set_MiB={counters.working_set / 2**20:.2f} '
          f'mock_in={reply.prompt} mock_out={reply.completion}')
    root.destroy()
    pixels = bytes((40, 80, 120, 0)) * (640 * 480)
    start = perf_counter()
    png = encode(640, 480, pixels)
    print(f'synthetic_solid_640x480_png_ms={(perf_counter() - start) * 1000:.2f} png_bytes={len(png)}')
