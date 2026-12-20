import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from wing import Agent, Reply
from osa_adapter import OsaProvider, OsaError, ApprovalDenied


class Fake(OsaProvider):
    def __init__(self, mode='normal', **kwargs):
        super().__init__(sys.executable, **kwargs)
        self.mode = mode

    def _launcher(self):
        fixture = Path(__file__).with_name('fake_osa.py').resolve()
        return [sys.executable, '-I', '-B', '-S', str(fixture), self.mode]


class OsaTests(unittest.TestCase):
    def assert_local_session(self, root):
        expected = (Path(os.environ['LOCALAPPDATA']) / 'Temp').resolve(strict=True)
        self.assertEqual(root.parent, expected)
        self.assertFalse(root.is_relative_to(Path(__file__).resolve().parent))

    def assert_refused(self):
        with (patch('osa_adapter.tempfile.TemporaryDirectory', side_effect=AssertionError),
              patch('osa_adapter.subprocess.Popen', side_effect=AssertionError)):
            with self.assertRaisesRegex(OsaError, 'LOCALAPPDATA'), Fake():
                self.fail('Unsafe temp root accepted')

    def test_invalid_temp_root_never_launches_or_falls_back(self):
        local_temp = Path(os.environ['LOCALAPPDATA']) / 'Temp'
        with tempfile.TemporaryDirectory(dir=local_temp) as base:
            for value in (None, '', 'relative', base):
                with self.subTest(value=value), patch.dict(os.environ):
                    if value is None:
                        os.environ.pop('LOCALAPPDATA', None)
                    else:
                        os.environ['LOCALAPPDATA'] = value
                    self.assert_refused()
            (Path(base) / 'Temp').touch()
            with patch.dict(os.environ, LOCALAPPDATA=base):
                self.assert_refused()

    def test_relocated_temp_inside_project_is_refused(self):
        project = Path(__file__).resolve().parent
        candidate = Path(os.environ['LOCALAPPDATA']) / 'Temp'
        resolve = Path.resolve
        for destination in (project, project / '.git'):
            # Simulate a junction without changing the filesystem.
            def relocated(path, strict=False):
                return destination if path == candidate else resolve(path, strict=strict)
            with self.subTest(destination=destination), patch.object(Path, 'resolve', relocated):
                self.assert_refused()

    def test_unwritable_temp_never_launches(self):
        with (patch('osa_adapter.tempfile.TemporaryDirectory', side_effect=PermissionError) as create,
              patch('osa_adapter.subprocess.Popen') as launch):
            with self.assertRaises(OsaError), Fake():
                self.fail('Unexpected launch')
            create.assert_called_once()
            launch.assert_not_called()

    def test_multiturn_isolated_and_clean(self):
        with patch.dict(os.environ, OSA_SETTINGS='dummy', OSA_PRE_TOOL_HOOK='dummy',
                        OPENAI_API_KEY='fixture-only', OSA_HOME='must-not-use'):
            with Fake() as osa:
                agent = Agent(osa)
                self.assertEqual(agent.ask('café 🌱\nnext'), Reply('1:café 🌱\nnext', 7, 2))
                self.assertEqual(agent.ask('/right'), Reply('2:/right', 7, 2))
                self.assertEqual(osa.session_id, 'fake_session')
                root = osa.root
                self.assert_local_session(root.resolve(strict=True))
                self.assertTrue((root / 'work').is_dir())
                proc = osa.process
                self.assertTrue((root / 'home' / 'fixture').is_file())
            self.assertEqual(proc.poll(), 0)
            self.assertFalse(root.exists())
            self.assertEqual(os.environ['OSA_HOME'], 'must-not-use')

    def cleaned(self, osa):
        self.assertIsNotNone(osa.process.poll())
        self.assert_local_session(osa.root)
        self.assertFalse(osa.root.exists())
        self.assertTrue(all(not w.is_alive() for w in osa._workers))
        self.assertTrue(all(s.closed for s in (osa.process.stdin, osa.process.stdout, osa.process.stderr)))

    def test_failure_modes(self):
        for mode, reason in [('malformed', 'Malformed'), ('oversize', 'Oversized'),
                             ('wrong', 'session changed'), ('unsafe', 'default permission'),
                             ('eof', 'before result'), ('truncated', 'incomplete'),
                             ('badnumber', 'Malformed'), ('badbytes', 'Malformed'),
                             ('exit', 'exit 3: fixture startup failed'), ('lateexit', 'exit 1'),
                             ('input_error', 'bad message'), ('error', 'provider unavailable'),
                             ('toolerror', 'tool status'), ('stderr', 'stderr limit'),
                             ('flood', 'output limit'), ('noexit', 'shutdown')]:
            with self.subTest(mode=mode):
                osa = Fake(mode, timeout=3)
                with self.assertRaisesRegex(OsaError, reason), osa:
                    osa.complete('hello')
                self.cleaned(osa)

    def test_denial_surfaces_even_with_success(self):
        with self.assertRaisesRegex(ApprovalDenied, 'Blocked: needs approval'), Fake('denied') as osa:
            osa.complete('hello')
        self.cleaned(osa)

    def test_intermediate_events_not_replayed(self):
        with Fake('events') as osa:
            self.assertEqual(osa.complete('hi'), Reply('1:hi'))
        with Fake('allowed') as osa:
            self.assertEqual(osa.complete('hi').text, '1:hi')

    def test_cancel_in_progress(self):
        with Fake('stall') as osa:
            errors = []
            def send():
                try:
                    osa.complete('hello')
                except Exception as exc:
                    errors.append(exc)
            worker = threading.Thread(target=send)
            worker.start()
            deadline = time.monotonic() + 4
            waiting = osa.root / 'home' / 'waiting'
            while not waiting.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            osa.cancel()
            worker.join(3)
            self.assertFalse(worker.is_alive())
            self.assertIsInstance(errors[0], InterruptedError)
            self.cleaned(osa)

    def test_deadlines(self):
        for mode in ('noinit', 'noread', 'stall'):
            with self.subTest(mode=mode):
                with self.assertRaises(TimeoutError), Fake(mode, timeout=0.4) as osa:
                    osa.complete('🌱' * 8000)
                self.cleaned(osa)

    def test_launch_failure_cleanup(self):
        osa = Fake()
        with patch('osa_adapter.subprocess.Popen', side_effect=FileNotFoundError), self.assertRaisesRegex(OsaError, 'launch'):
            with osa:
                self.fail('unreachable')
        self.assert_local_session(osa.root)
        self.assertFalse(osa.root.exists())

    def test_precancel_and_byte_limit(self):
        with self.assertRaises(InterruptedError), Fake() as osa:
            osa.cancel()
            osa.complete('never sent')
        self.cleaned(osa)
        with self.assertRaisesRegex(ValueError, '32 KiB'), Fake() as osa:
            osa.complete('a' + chr(0) * 7999)
        self.cleaned(osa)

    def test_bound_input_and_launcher(self):
        with self.assertRaises(ValueError):
            OsaProvider('osa')
        with self.assertRaises(ValueError), Fake() as osa:
            osa.complete('x' * 8001)
        self.cleaned(osa)

    def test_text_run_and_no_desktop(self):
        from tools_loop import Run
        with Fake() as osa:
            run = Run(osa, 'hello', False, tools=False)
            self.assertEqual(run.accept(run.request(), None), Reply('1:hello', 7, 2))
            with self.assertRaises(ValueError):
                Run(osa, 'click', False, tools=True).request()
