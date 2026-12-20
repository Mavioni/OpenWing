import base64
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import Mock

from wing import Desktop, LocalProvider, MockProvider
from tools_loop import Action, Cancel, Run, decode, dispatch


def call(args, name='desktop'):
    return {'role': 'assistant', 'content': None, 'tool_calls': [
        {'type': 'function', 'id': 'c1', 'function': {'name': name, 'arguments': args}}]}


class Rules(unittest.TestCase):
    def test_strict(self):
        for raw in ['{"op":"click","x":true,"y":1}', '{"op":"click","x":1.0,"y":2}',
                    '{"op":"click","x":-1,"y":0}', '{"op":"key","key":"ALT"}',
                    '{"op":"key","key":"left","extra":0}', '{"op":"shell"}',
                    '{"op":"capture","op":"capture"}', '[]', 'null', 'NaN']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode(call(raw))
        multi = call('{"op":"capture"}')
        multi['tool_calls'] *= 2
        for msg in [multi, call('{}', 'shell'), dict(call('{}'), content='also text')]:
            with self.assertRaises(ValueError):
                decode(msg)
        self.assertEqual(decode(call('{"op":"key","key":"left"}')), Action('key', key='left'))

    def setUp(self):
        self.device = Mock()
        self.device.size.return_value = (10, 8)
        self.gate = Desktop(self.device)

    def test_consent_and_bounds(self):
        with self.assertRaises(PermissionError):
            dispatch(self.gate, Action('capture'))
        self.gate.enable()
        with self.assertRaises(PermissionError):
            dispatch(self.gate, Action('capture'))
        self.device.capture.assert_not_called()
        for action in (Action('click', 10, 0), Action('click', 1, 8), Action('key', key='win')):
            with self.assertRaises(ValueError):
                dispatch(self.gate, action)
        self.device.down.assert_not_called()

    def test_release_and_revoke(self):
        self.gate.enable()
        action = Action('click', 9, 7)
        self.device.down.side_effect = OSError
        with self.assertRaises(OSError):
            dispatch(self.gate, action)
        self.device.up.assert_called_once_with(action)
        self.assertEqual(self.gate.state, 'off')

    def test_retry_release(self):
        self.gate.enable()
        self.device.up.side_effect = [OSError, OSError, None]
        with self.assertRaises(OSError):
            dispatch(self.gate, Action('key', key='up'))
        self.assertTrue(self.gate.held)
        self.gate.stop()
        self.assertFalse(self.gate.held)


class Server(HTTPServer):
    requests: list
    script: list

    def server_bind(self):
        # Avoid HTTPServer's reverse DNS lookup.
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()


class Handler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert isinstance(self.server, Server)
        self.server.requests.append((self.path, body))
        msg = self.server.script.pop(0)
        data = json.dumps({'choices': [{'message': msg}], 'usage': {
            'prompt_tokens': 6, 'completion_tokens': 3}}).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Loop(unittest.TestCase):
    def setUp(self):
        server = self.server = Server(('127.0.0.1', 0), Handler)
        server.requests = []
        server.script = []
        worker = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        provider = LocalProvider(f'http://127.0.0.1:{server.server_address[1]}/v1', 'test')
        self.device = Mock()
        self.device.size.return_value = (20, 15)
        self.gate = Desktop(self.device)
        self.gate.enable()
        self.runloop = Run(provider, 'go', True)

    def step(self):
        r = self.runloop
        return r.accept(r.request(), self.gate)

    def test_end_to_end(self):
        self.gate.share = True
        self.device.capture.return_value = b'generated'
        self.server.script = [call('{"op":"capture"}'), call('{"op":"key","key":"up"}'),
                              {'role': 'assistant', 'content': '/right'}]
        self.assertIsNone(self.step())
        self.assertIsNone(self.step())
        reply = self.step()
        self.assertEqual((reply.text, reply.prompt, reply.completion), ('/right', 18, 9))
        self.device.down.assert_called_once_with(Action('key', key='up'))
        self.device.up.assert_called_once()
        self.device.right.assert_not_called()
        first, second, third = self.server.requests
        self.assertEqual(first[0], '/v1/chat/completions')
        self.assertIn('tools', first[1])
        self.assertIn(base64.b64encode(b'generated').decode(), json.dumps(second))
        self.assertNotIn('image_url', json.dumps(third))

    def test_limit(self):
        self.server.script = [call('{"op":"click","x":1,"y":2}')] * 4
        for _ in range(3):
            self.step()
        with self.assertRaises(ValueError):
            self.step()
        self.assertEqual(self.device.down.call_count, 3)
        self.assertEqual(len(self.server.requests), 4)

    def test_cancel_after_response(self):
        self.server.script = [call('{"op":"key","key":"down"}')]
        result = self.runloop.request()
        self.runloop.cancel.stop()
        with self.assertRaises(InterruptedError):
            self.runloop.accept(result, self.gate)
        self.device.down.assert_not_called()

    def test_no_share(self):
        self.server.script = [call('{"op":"capture"}')]
        with self.assertRaises(PermissionError):
            self.step()
        self.device.capture.assert_not_called()
        self.assertEqual(len(self.server.requests), 1)

    def test_mock(self):
        self.runloop = Run(MockProvider(), 'demo left', False)
        self.step()
        self.assertEqual(self.step().text, 'Mock: tool completed.')
        self.device.up.assert_called_once_with(Action('key', key='left'))
        self.assertFalse(self.server.requests)

    def test_revocation_before_image_upload(self):
        self.gate.share = True
        self.device.capture.return_value = b'generated'
        self.server.script = [call('{"op":"capture"}'), {'role': 'assistant', 'content': 'late'}]
        self.step()
        self.gate.pause()
        self.gate.resume()
        self.gate.enable()
        with self.assertRaises(InterruptedError):
            self.runloop.request()
        self.assertEqual(len(self.server.requests), 1)

    def test_expiry(self):
        self.runloop.cancel.deadline = 0
        with self.assertRaises(InterruptedError):
            self.step()
        self.assertFalse(self.server.requests)

    def test_no_tool_in_text_mode(self):
        self.runloop.tools = False
        self.server.script = [call('{"op":"click","x":0,"y":0}')]
        with self.assertRaises(ValueError):
            self.step()
        self.device.down.assert_not_called()

    def test_socket_cancel(self):
        token = Cancel()
        token.sock = Mock()
        token.stop()
        token.sock.shutdown.assert_called_once()
        with self.assertRaises(InterruptedError):
            token.check()
