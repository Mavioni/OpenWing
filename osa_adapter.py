"""Opt-in synchronous OSA stream-json adapter for wing.Agent. Text only."""
import ctypes
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from typing import BinaryIO, cast

from wing import Reply, unique


class OsaError(RuntimeError):
    pass


class ApprovalDenied(OsaError):
    pass


def _session_parent() -> Path:
    # Never fall back to the project, cwd or the caller's TEMP/TMP settings.
    base = Path(os.environ.get('LOCALAPPDATA', ''))
    if not base.is_absolute() or base.drive.startswith('\\'):
        raise OsaError('Expected an absolute local LOCALAPPDATA path.')
    try:
        parent = (base / 'Temp').resolve(strict=True)
        project = Path(__file__).resolve(strict=True).parent
    except (OSError, ValueError, RuntimeError) as exc:
        raise OsaError('Cannot resolve LOCALAPPDATA/Temp or the project directory.') from exc
    if parent.drive.startswith('\\') or parent.is_relative_to(project) or not parent.is_dir():
        raise OsaError('LOCALAPPDATA/Temp must be a local directory outside OpenWing.')
    return parent


class OsaProvider:
    """One context = one child/session. Sequential turns; cancel from any thread."""
    def __init__(self, executable, *, timeout=45):
        path = Path(executable)
        if not path.is_absolute() or (os.name == 'nt' and path.suffix.lower() != '.exe'):
            raise ValueError('Specify an absolute native executable path.')
        if not math.isfinite(timeout) or not 0 < timeout <= 600:
            raise ValueError('Expected a timeout in (0, 600] seconds.')
        self.executable = str(path)
        self.timeout = timeout
        self.process = None
        self.session_id = None
        self.closed = False
        self._cancelled = threading.Event()
        self._busy = threading.Lock()
        self._temp = None
        self._workers = []
        self._job = None
        self._stderr = bytearray()
        self._overflow = threading.Event()

    def _launcher(self):
        return [self.executable]

    def __enter__(self):
        if self.closed or self.process:
            raise OsaError('Not a fresh session.')
        try:
            parent = _session_parent()
            self._temp = tempfile.TemporaryDirectory(prefix='.osa-', dir=parent)
            self.root = Path(self._temp.name).resolve(strict=True)
            if self.root.parent != parent:
                raise OsaError('Session directory resolved outside LOCALAPPDATA/Temp.')
            home, work = self.root / 'home', self.root / 'work'
            home.mkdir()
            work.mkdir()
            env = {k: os.environ[k] for k in ('SystemRoot', 'WINDIR') if k in os.environ}
            env.update(OSA_HOME=str(home), HOME=str(home), USERPROFILE=str(home),
                       TEMP=str(home), TMP=str(home), TMPDIR=str(home),
                       OSA_PLATFORM_ENV_FILE=str(home / 'no-platform-env'))
            argv = self._launcher() + ['run', '--input-format', 'stream-json', '--format', 'stream-json']
            self.process = subprocess.Popen(argv, cwd=work, env=env, shell=False, close_fds=True,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self._input = cast(BinaryIO, self.process.stdin)
            self._output = cast(BinaryIO, self.process.stdout)
            self._logs = cast(BinaryIO, self.process.stderr)
            if os.name == 'nt':
                self._attach_job()
            self._log_worker = self._start(self._drain)
            return self
        except OSError as exc:
            self._close(False)
            raise OsaError(f'OSA launch failed: {type(exc).__name__}') from exc
        except BaseException:
            self._close(False)
            raise

    def _attach_job(self):
        # Group the child before sending it a task. No inherited job handle.
        api = ctypes.WinDLL('kernel32', use_last_error=True)
        api.CreateJobObjectW.restype = ctypes.c_void_p
        self._api = api
        self._job = ctypes.c_void_p(api.CreateJobObjectW(None, None))
        if not self._job or not api.AssignProcessToJobObject(
                self._job, ctypes.c_void_p(int(getattr(self.process, '_handle')))):
            raise OsaError('Could not contain OSA in a Windows job.')

    def _start(self, fn):
        thread = threading.Thread(target=fn, daemon=True, name='OpenWing-OSA')
        self._workers = [w for w in self._workers if w.is_alive()]
        thread.start()
        self._workers.append(thread)
        return thread

    def _drain(self):
        total = 0
        while chunk := os.read(self._logs.fileno(), 4096):
            total += len(chunk)
            self._stderr.extend(chunk[:2048 - len(self._stderr)])
            if total > 65536:
                self._overflow.set()
                return

    def _exit_error(self, code):
        detail = bytes(self._stderr).decode('utf8', 'replace')
        return OsaError(f'OSA exit {code}: {clean(detail)}')

    def cancel(self):
        self._cancelled.set()

    def complete(self, prompt: str) -> Reply:
        return self._complete(prompt, None)

    def exchange(self, messages, tools, cancel):
        # OpenWing Run integration is intentionally text-only. The child owns history.
        if (tools is not None or len(messages) != 1 or not isinstance(messages[0], dict)
                or messages[0].get('role') != 'user' or not isinstance(messages[0].get('content'), str)):
            raise ValueError('OSA accepts one text message, no desktop tools or images.')
        reply = self._complete(messages[0]['content'], cancel)
        return {'role': 'assistant', 'content': reply.text}, reply.prompt, reply.completion

    def _complete(self, prompt, cancel):
        if not self._busy.acquire(False):
            raise OsaError('Concurrent OSA turns are not allowed.')
        try:
            if self.closed or not self.process:
                raise OsaError('Use an open OsaProvider context.')
            if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8000:
                raise ValueError('Expected 1–8000 characters.')
            body = {'type': 'user', 'message': {'role': 'user', 'content': prompt}}
            line = (json.dumps(body, ensure_ascii=False) + '\n').encode('utf8')
            if len(line) > 32768:
                raise ValueError('OSA input exceeds 32 KiB.')
            return self._turn(line, cancel)
        except BaseException:
            self._close(False)
            raise
        finally:
            self._busy.release()

    def _turn(self, line, cancel):
        deadline = time.monotonic() + self.timeout
        done = threading.Event()
        outcome = []

        def check():
            if self._cancelled.is_set():
                raise InterruptedError('OSA cancelled.')
            if cancel:
                cancel.check()
            if time.monotonic() >= deadline:
                raise TimeoutError('OSA turn deadline exceeded.')
            if self._overflow.is_set():
                raise OsaError('OSA stderr limit exceeded.')

        def work():
            try:
                outcome.append(self._read_turn(line, check))
            except Exception as exc:
                outcome.append(exc)
            finally:
                done.set()

        check()
        self._start(work)
        while not done.wait(0.01):
            check()
        check()
        value = outcome[0]
        if isinstance(value, Exception):
            raise value
        return value

    def _read_turn(self, line, check):
        self._remaining = 2 * 1024 * 1024
        if self.session_id is None:
            init = self._event()
            if (init.get('type'), init.get('subtype'), init.get('permission_mode')) != (
                    'system', 'init', 'default'):
                raise OsaError('Expected OSA default permission mode at init.')
            self.session_id = init['session_id']
        check()
        try:
            self._input.write(line)
            self._input.flush()
        except OSError as exc:
            raise OsaError('OSA stdin closed before result.') from exc
        for _ in range(4096):
            check()
            event = self._event()
            if event['type'] == 'result':
                return result(event)
            kind = event['type']
            if kind == 'system' and event.get('subtype') == 'input_error':
                raise OsaError('OSA input error: ' + clean(event.get('error')))
            if kind == 'tool_result':
                content = event.get('content')
                if not isinstance(content, str) or type(event.get('is_error')) is not bool:
                    raise OsaError('Malformed OSA tool result.')
                if content.startswith('Blocked:'):
                    raise ApprovalDenied(clean(content))
                if event['is_error']:
                    raise OsaError('OSA tool failed: ' + clean(content))
            elif kind == 'compaction_end':
                if event.get('success') is not True:
                    raise OsaError('OSA compaction failed: ' + clean(event.get('error')))
            elif kind not in ('token', 'thinking', 'assistant', 'usage', 'compaction_start', 'tool_use'):
                raise OsaError('Unexpected OSA event.')
            # Intermediate messages, reasoning and tool requests are never executed or echoed.
        raise OsaError('Too many OSA events.')

    def _event(self):
        raw = self._output.readline(262145)
        self._remaining -= len(raw)
        if self._remaining < 0:
            raise OsaError('OSA turn output limit exceeded.')
        if not raw:
            try:
                assert self.process is not None
                code = self.process.wait(timeout=0.2)
                self._log_worker.join(timeout=0.1)
            except subprocess.TimeoutExpired:
                raise OsaError('OSA closed stdout early.') from None
            if code == 0:
                raise OsaError('OSA exited before result.')
            raise self._exit_error(code)
        if len(raw) > 262144 or not raw.endswith(b'\n'):
            raise OsaError('Oversized or incomplete OSA line.')
        try:
            event = json.loads(raw.decode('utf8'), object_pairs_hook=unique, parse_constant=invalid_number)
            sid = event['session_id']
            if not re.fullmatch('[a-zA-Z0-9_-]{1,128}', sid) or not isinstance(event['type'], str):
                raise ValueError
            if self.session_id and sid != self.session_id:
                raise OsaError('OSA session changed.')
            return event
        except (ValueError, KeyError, TypeError, RecursionError):
            raise OsaError('Malformed OSA event.') from None

    def __exit__(self, kind, exc, tb):
        self._close(kind is None and not self._cancelled.is_set())

    def _close(self, graceful):
        if self.closed:
            return
        self.closed = True
        proc = self.process
        failure = None
        try:
            if proc and graceful:
                try:
                    self._input.close()
                    proc.wait(timeout=1)
                except (OSError, subprocess.TimeoutExpired):
                    failure = OsaError('OSA shutdown failed or timed out.')
        finally:
            if self._job:
                self._api.TerminateJobObject(self._job, 1)
                self._api.CloseHandle(self._job)
            if proc:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=2)
                for worker in self._workers:
                    worker.join(timeout=1)
                for stream in (self._input, self._output, self._logs):
                    try:
                        stream.close()
                    except OSError:
                        pass
            if self._temp:
                self._temp.cleanup()
        if graceful and proc:
            if failure:
                raise failure
            if proc.returncode:
                raise self._exit_error(proc.returncode)
            if self._overflow.is_set():
                raise OsaError('OSA stderr limit exceeded.')


def invalid_number(value):
    raise ValueError('Non-JSON numeric constant.')


def clean(text):
    if not isinstance(text, str):
        return 'No error details.'
    return ''.join(ch if ch.isprintable() else ' ' for ch in text[:512])


def result(event):
    text = event.get('result')
    if event.get('is_error') is not False or event.get('subtype') != 'success':
        raise OsaError('OSA turn failed: ' + clean(event.get('error') or text))
    if not isinstance(text, str) or not text.strip():
        raise OsaError('Missing OSA result.')
    try:
        text.encode('utf8')
    except UnicodeError:
        raise OsaError('Malformed OSA result text.') from None
    usage = event.get('usage') if event.get('usage_complete') is True else None

    def count(name):
        n = usage.get(name) if isinstance(usage, dict) else None
        return n if type(n) is int and n >= 0 else None

    return Reply(text, count('input_tokens'), count('output_tokens'))
