import tkinter as tk
import unittest
from unittest.mock import patch

import dashboard


class DashboardChecks(unittest.TestCase):
    def test_launch_is_idempotent(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        ui = dashboard.Dashboard(root)
        ui.launch()
        bubble = ui.bubble
        ui.launch()
        self.assertIs(ui.bubble, bubble)
        with patch("dashboard.Target"), patch("dashboard.Panel") as panel:
            ui.open_agent()
            agent = ui.agent
            ui.open_agent()
            self.assertIs(ui.agent, agent)
            panel.assert_called_once()
            agent.destroy()
            self.assertIsNone(ui.agent)
            panel.return_value.desktop.stop.assert_called_once()
    def test_home_returns_to_dashboard(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        ui = dashboard.Dashboard(root)
        ui.launch()
        ui.home()
        self.assertIsNone(ui.bubble)
        self.assertEqual(root.state(), "normal")
        ui.launch()
        self.assertIsNotNone(ui.bubble)

    def test_root_destroy_stops_agent(self):
        root = tk.Tk()
        ui = dashboard.Dashboard(root)
        ui.launch()
        with patch("dashboard.Target"), patch("dashboard.Panel") as panel:
            ui.open_agent()
            root.destroy()
            panel.return_value.desktop.stop.assert_called_once()
    def test_destroy_cancels_active_run(self):
        for destroy_root in (False, True):
            with self.subTest(destroy_root=destroy_root):
                root = tk.Tk()
                errors = []
                root.report_callback_exception = lambda *args: errors.append(args)
                ui = dashboard.Dashboard(root)
                ui.launch()
                with patch("dashboard.Target"):
                    ui.open_agent()
                    panel = ui.panel
                    run = unittest.mock.Mock()
                    panel.run = run
                    panel.timer = panel.root.after(60000, lambda: None)
                    if destroy_root:
                        root.destroy()
                    else:
                        ui.agent.destroy()
                        root.destroy()
                    self.assertEqual(errors, [])
                    run.cancel.stop.assert_called_once()
                    self.assertIsNone(panel.run)
                    self.assertIsNone(panel.timer)
