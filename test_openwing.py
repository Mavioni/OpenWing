import json
import unittest
from unittest.mock import Mock, patch

import wing


class AgentTests(unittest.TestCase):
    def test_mock_round_trip(self):
        agent = wing.Agent(wing.MockProvider())
        self.assertEqual(agent.ask('  Hello  '), wing.Reply('Mock: Hello', 0, 0))
        with self.assertRaises(ValueError):
            agent.ask('  ')


@patch('http.client.HTTPConnection')
class LocalTests(unittest.TestCase):
    def test_reject(self, connect):
        for host in ('localhost:80', '127.0.0.1:80@evil', '127.0.0.1:0',
                     '127.0.0.1:65536', '10.0.0.1:80', '127.0.0.1:80/?q'):
            with self.assertRaises(ValueError):
                wing.LocalProvider('http://' + host + '/v1', 'm').complete('x')
        connect.assert_not_called()

    def test_wire(self, connect):
        c = connect.return_value
        r = c.getresponse.return_value
        r.status = 200
        data = {'choices': [{'message': {'content': '/right'}}]}
        r.read.return_value = json.dumps(data).encode()
        agent = wing.Agent(wing.LocalProvider('http://127.0.0.1:1234/v1', 'm'))
        self.assertEqual(agent.ask('hi'), wing.Reply('/right'))
        connect.assert_called_once_with('127.0.0.1', 1234, timeout=15)
        method, path, body, headers = c.request.call_args.args
        self.assertEqual((method, path), ('POST', '/v1/chat/completions'))
        self.assertEqual(headers, {'Content-Type': 'application/json'})
        self.assertEqual(json.loads(body), {'model': 'm', 'stream': False,
                         'messages': [{'role': 'user', 'content': 'hi'}]})
        data['usage'] = {'prompt_tokens': 7, 'completion_tokens': 2}
        r.read.return_value = json.dumps(data).encode()
        self.assertEqual(agent.ask('hi'), wing.Reply('/right', 7, 2))

    def test_errors(self, connect):
        r = connect.return_value.getresponse.return_value
        provider = wing.LocalProvider('http://127.0.0.1:8080/v1', 'm')
        for r.status, r.read.return_value in [(302, b''), (200, b'{}'),
                (200, b'x' * 1048577), (200, b'not json')]:
            with self.assertRaises(ValueError):
                provider.complete('hi')
        self.assertEqual(connect.call_count, 4)
        self.assertEqual(connect.return_value.close.call_count, 4)


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.device = Mock(spec=['position', 'right'])
        self.device.position.return_value = (7, 8)
        self.gate = wing.Desktop(self.device)

    def blocked(self):
        for command in ('/position', '/right'):
            with self.assertRaises(PermissionError):
                self.gate.execute(command)
        self.assertFalse(self.device.mock_calls)

    def test_default_and_revocation(self):
        self.blocked()
        self.gate.enable()
        self.gate.disable()
        self.blocked()

    def test_allowlist(self):
        self.gate.enable()
        with self.assertRaises(ValueError):
            self.gate.execute('/right; click')
        self.assertEqual(self.gate.execute('/position'), '(7, 8)')
        self.gate.execute('/right')
        self.device.position.assert_called_once_with()
        self.device.right.assert_called_once_with()

    def test_pause_requires_new_consent(self):
        self.gate.enable()
        self.gate.pause()
        self.gate.enable()
        self.blocked()
        self.gate.resume()
        self.blocked()
        self.gate.enable()
        self.gate.execute('/right')
        self.device.right.assert_called_once_with()

    def test_terminal_stop(self):
        self.gate.enable()
        self.gate.stop()
        self.gate.pause()
        self.gate.resume()
        self.gate.enable()
        self.blocked()
