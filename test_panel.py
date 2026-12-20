import time
import unittest
from unittest.mock import Mock

import app
from tools_loop import Action


class PanelChecks(unittest.TestCase):
    def setUp(self):
        self.root = app.Window()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.target = Mock()
        self.target.bind.return_value = 'test'
        self.target.size.return_value = (20, 20)
        self.ui = app.Panel(self.root, self.target)
        self.ui.delay = 1
        self.ui.request.insert(0, 'demo left')

    def drain(self):
        deadline = time.monotonic() + 3
        while self.ui.busy and time.monotonic() < deadline:
            self.root.update()
        self.assertFalse(self.ui.busy)

    def test_arm_run(self):
        ui = self.ui
        ui.arm.invoke()
        self.target.bind.assert_not_called()
        ui.consent.invoke()
        ui.arm.invoke()
        self.drain()
        ui.go.invoke()
        self.drain()
        self.target.down.assert_called_once_with(Action('key', key='left'))
        self.target.up.assert_called_once()
        self.assertIn('tool completed', ui.output.get('1.0', 'end'))

    def test_stop_countdown(self):
        self.ui.consent.invoke()
        self.ui.arm.invoke()
        self.ui.stop.invoke()
        self.drain()
        self.root.update()
        self.target.bind.assert_not_called()
        self.assertFalse(self.ui.desktop.share)

    def test_tool_button_never_routes_manual_pointer(self):
        ui = self.ui
        ui.consent.invoke()
        ui.arm.invoke()
        self.drain()
        ui.request.delete(0, 'end')
        ui.request.insert(0, '/right')
        ui.go.invoke()
        self.target.right.assert_not_called()

    def test_scope_sharing(self):
        ui = self.ui
        ui.mode.invoke()
        ui.consent.invoke()
        ui.sharing.invoke()
        self.assertFalse(ui.desktop.share)
        ui.arm.invoke()
        self.drain()
        ui.sharing.invoke()
        self.assertTrue(ui.desktop.share)
        self.assertTrue(ui.url.instate(['disabled']))
        self.assertTrue(ui.mode.instate(['disabled']))
        ui.pause.invoke()
        self.assertFalse(ui.desktop.share)
        self.assertFalse(ui.pinned)
