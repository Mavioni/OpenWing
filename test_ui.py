import time
import unittest
from unittest.mock import Mock, patch

import app


class HiddenUI(unittest.TestCase):
    def setUp(self):
        self.root = app.Window()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.pointer = Mock(spec=['position', 'right'])
        self.ui = app.Panel(self.root, self.pointer)

    @patch('http.client.HTTPConnection', side_effect=AssertionError)
    def test_mock_and_controls(self, connect):
        ui = self.ui
        ui.request.insert(0, 'hello')
        ui.send.invoke()
        deadline = time.monotonic() + 3
        while ui.busy and time.monotonic() < deadline:
            self.root.update()
        self.assertIn('Mock: hello', ui.output.get('1.0', 'end'))
        self.assertFalse(ui.busy)
        ui.request.delete(0, 'end')
        ui.request.insert(0, '/right')
        ui.send.invoke()
        self.assertFalse(self.pointer.mock_calls)
        ui.consent.invoke()
        ui.send.invoke()
        self.pointer.right.assert_called_once_with()
        ui.pause.invoke()
        ui.pause.invoke()
        ui.send.invoke()
        ui.stop.invoke()
        ui.consent.invoke()
        ui.send.invoke()
        self.assertEqual(ui.desktop.state, 'stopped')
        self.pointer.right.assert_called_once_with()
        connect.assert_not_called()

    def test_late_result_and_inert_reply(self):
        ui = self.ui
        ui.consent.invoke()
        ui.busy = True
        ui.pause.invoke()
        ui.pause.invoke()
        ui.results.put(('stale', 'ignored'))
        ui.poll()
        self.assertNotIn('stale', ui.output.get('1.0', 'end'))
        ui.consent.invoke()
        ui.discard_reply = False
        ui.results.put(('/right', 'test'))
        ui.poll()
        self.assertIn('/right', ui.output.get('1.0', 'end'))
        self.assertFalse(self.pointer.mock_calls)
