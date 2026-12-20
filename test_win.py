import struct
import unittest
import zlib
from unittest.mock import patch

import win_target as win
from tools_loop import Action


class Native(unittest.TestCase):
    def test_png(self):
        png = win.encode(2, 1, bytes((0, 0, 255, 0, 255, 0, 0, 0)))
        self.assertEqual(struct.unpack('>II', png[16:24]), (2, 1))
        self.assertEqual(zlib.decompress(png[41:-16]), bytes((0, 255, 0, 0, 0, 0, 255)))

    @patch('win_target.post')
    @patch('win_target.focus')
    def test_foreground_and_release(self, focus, post):
        target = win.Target()
        focus.return_value = (10, 11, 12, 13)
        target.bind()
        focus.return_value = (20, 21, 12, 13)
        key = Action('key', key='left')
        with self.assertRaises(OSError):
            target.down(key)
        post.assert_not_called()
        focus.return_value = (10, 11, 12, 13)
        with patch('win_target.size', return_value=(10, 10)):
            target.down(key)
        focus.return_value = (20, 21, 12, 13)
        with patch('win_target.identity', return_value=(12, 13)):
            target.up(key)
        self.assertEqual([c.args[:2] for c in post.call_args_list], [(11, 256), (11, 257)])

    @patch('win_target.focus', return_value=(10, 11, 12, 13))
    @patch('win_target.size', return_value=(32, 16))
    def test_offscreen_dib(self, size, focus):
        # Exercise real memory-only GDI allocation and cleanup, never a window DC.
        def synthetic(hwnd, msg, dc, *args):
            self.assertEqual((hwnd, msg), (11, 0x318))
            fill = win.api(win.gdi, 'PatBlt', win.I, win.H, win.I, win.I, win.I, win.I, win.I)
            return fill(dc, 0, 0, 32, 16, 0x00FF0062)  # WHITENESS
        target = win.Target()
        target.bind()
        with patch('win_target.paint', side_effect=synthetic):
            png = target.capture()
            self.assertEqual(zlib.decompress(png[41:-16]), (bytes([0]) + bytes([255]) * 96) * 16)
        with patch('win_target.paint', return_value=0):
            with self.assertRaises(OSError):
                target.capture()

    @patch('win_target.post')
    @patch('win_target.focus', return_value=(10, 11, 12, 13))
    @patch('win_target.size', return_value=(12, 14))
    @patch('win_target.identity', return_value=(12, 13))
    def test_click_encoding(self, identity, size, focus, post):
        target = win.Target()
        target.bind()
        action = Action('click', 11, 13)
        target.down(action)
        target.up(action)
        self.assertEqual([c.args for c in post.call_args_list],
                         [(11, 513, 1, 13 << 16 | 11), (11, 514, 0, 13 << 16 | 11)])
