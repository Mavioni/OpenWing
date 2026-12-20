from dataclasses import dataclass
from typing import Protocol
import http.client
import json
import re


@dataclass(frozen=True)
class Reply:
    text: str
    prompt: int | None = None
    completion: int | None = None


class Provider(Protocol):
    def complete(self, prompt: str) -> Reply: ...


class MockProvider:
    def complete(self, prompt: str) -> Reply:
        return Reply('Mock: ' + prompt, 0, 0)


@dataclass
class Agent:
    provider: Provider

    def ask(self, text: str) -> Reply:
        prompt = text.strip()
        if not 1 <= len(prompt) <= 8000:
            raise ValueError('Enter 1 to 8000 characters.')
        return self.provider.complete(prompt)


class LocalProvider:
    def __init__(self, url: str, model: str):
        match = re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{0,4})/v1/?', url)
        if not match or int(match[1]) > 65535 or not model.strip():
            raise ValueError('Use http://127.0.0.1:PORT/v1 and a model name.')
        self.port = int(match[1])
        self.model = model.strip()

    def exchange(self, messages, tools=None, cancel=None):
        payload = {'model': self.model, 'stream': False, 'messages': messages}
        if tools:
            payload['tools'] = tools
        body = json.dumps(payload)
        # Direct numeric destination; no proxy discovery or redirect handling.
        client = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        try:
            if cancel:
                cancel.check()
                client.connect()
                cancel.sock = client.sock
                cancel.check()
            client.request('POST', '/v1/chat/completions', body,
                           {'Content-Type': 'application/json'})
            response = client.getresponse()
            if response.status != 200:
                raise ValueError(f'Local HTTP status {response.status}')
            raw = response.read(1048577)
        finally:
            if cancel:
                cancel.sock = None
            client.close()
        if len(raw) > 1048576:
            raise ValueError('Response exceeds 1 MiB.')
        try:
            data = json.loads(raw, object_pairs_hook=unique)
            choices = data['choices']
            if type(choices) is not list or len(choices) != 1:
                raise ValueError
            if choices[0].get('finish_reason') not in (None, 'stop', 'tool_calls'):
                raise ValueError
            message = choices[0]['message']
            if not isinstance(message, dict):
                raise ValueError
        except (ValueError, KeyError, AttributeError, IndexError, TypeError, RecursionError):
            raise ValueError('Invalid local chat response.') from None
        usage = data.get('usage')

        def count(key):
            n = usage.get(key) if isinstance(usage, dict) else None
            return n if type(n) is int and n >= 0 else None

        return message, count('prompt_tokens'), count('completion_tokens')

    def complete(self, prompt: str) -> Reply:
        msg, a, b = self.exchange([{'role': 'user', 'content': prompt}])
        text = msg.get('content')
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Invalid local chat response.')
        text.encode('utf8')
        return Reply(text, a, b)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('Duplicate field.')
    return obj


class Pointer(Protocol):
    def position(self) -> tuple[int, int]: ...
    def right(self) -> None: ...
    def size(self) -> tuple[int, int]: ...
    def capture(self) -> bytes: ...
    def down(self, action) -> None: ...
    def up(self, action) -> None: ...
    def bind(self) -> str: ...


class Desktop:
    """UI-thread only. No pending actions, callbacks or background access."""
    def __init__(self, pointer: Pointer):
        self.held = None
        self.operation = None
        self.share = False
        self._pointer = pointer
        self._state = 'off'

    @property
    def state(self):
        return self._state

    def enable(self):
        if self._state == 'off' and not self.held:
            self._state = 'enabled'

    def release(self):
        if self.held:
            self._pointer.up(self.held)
            self.held = None

    def revoke(self):
        self.share = False
        if self.operation:
            self.operation.stop()
            self.operation = None
        try:
            self.release()
        except OSError:
            # Keep ownership and inhibit re-enabling until a retry succeeds.
            pass

    def disable(self):
        if self._state == 'enabled':
            self._state = 'off'
        self.revoke()

    def target(self):
        if self.state != 'enabled' or self.held:
            raise PermissionError('Desktop not available.')
        return self._pointer

    def pause(self):
        if self._state != 'stopped':
            self._state = 'paused'
            self.revoke()

    def resume(self):
        if self._state == 'paused':
            self._state = 'off'

    def stop(self):
        self._state = 'stopped'
        self.revoke()

    def execute(self, command: str) -> str:
        if self._state != 'enabled':
            raise PermissionError('Desktop access is not enabled.')
        if command == '/position':
            return str(self._pointer.position())
        if command == '/right':
            self._pointer.right()
            return 'Requested pointer move: 10 px right.'
        raise ValueError('Unknown desktop command.')
