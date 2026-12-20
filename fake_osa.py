"""Test fixture, never launches a program or executes a tool."""
import json
import os
from pathlib import Path
import sys
import time


def emit(kind, **fields):
    print(json.dumps(dict(type=kind, session_id='fake_session', **fields)), flush=True)


def main():
    mode = sys.argv[1]
    assert sys.argv[2:] == ['run', '--input-format', 'stream-json', '--format', 'stream-json']
    home = Path(os.environ['OSA_HOME'])
    assert home.is_dir() and home == Path.home() and Path.cwd().parent == home.parent
    assert not any(k in os.environ for k in ('OSA_SETTINGS', 'OSA_PRE_TOOL_HOOK', 'OPENAI_API_KEY'))
    (home / 'fixture').write_bytes(b'test')
    if mode == 'noinit':
        time.sleep(60)
    if mode == 'exit':
        print('fixture startup failed', file=sys.stderr, flush=True)
        sys.exit(3)
    emit('system', subtype='init', permission_mode='bypassPermissions' if mode == 'unsafe' else 'default')
    if mode == 'noread':
        time.sleep(60)
    for i, line in enumerate(sys.stdin.buffer, 1):
        msg = json.loads(line)
        text = msg['message']['content']
        assert msg == {'type': 'user', 'message': {'role': 'user', 'content': text}}
        if mode == 'stall':
            (home / 'waiting').touch()
            time.sleep(60)
        if mode == 'truncated':
            sys.stdout.buffer.write(b'{"type":"result"')
            return
        if mode == 'eof':
            return
        if mode == 'badnumber':
            print('{"type":"usage","session_id":"fake_session","usage":NaN}', flush=True)
        if mode == 'badbytes':
            sys.stdout.buffer.write(bytes([255, 10]))
            sys.stdout.flush()
        if mode == 'malformed':
            print('{invalid', flush=True)
        if mode == 'oversize':
            sys.stdout.buffer.write(b'x' * 300000)
            sys.stdout.flush()
        if mode == 'stderr':
            sys.stderr.buffer.write(b'x' * 80000)
            sys.stderr.flush()
        if mode == 'flood':
            for _ in range(30):
                emit('token', delta='t' * 100000)
        if mode == 'wrong':
            print('{"type":"token","session_id":"other","delta":"x"}', flush=True)
        if mode == 'input_error':
            emit('system', subtype='input_error', error='bad message')
        if mode == 'error':
            emit('result', subtype='error_during_execution', is_error=True,
                 error='provider unavailable', result='partial')
        if mode in ('denied', 'toolerror', 'allowed'):
            emit('tool_use', id='t1', name='fixture', input={'example': 'data only'})
            emit('tool_result', tool_use_id='t1', name='fixture', is_error=mode != 'allowed',
                 content='Blocked: needs approval' if mode == 'denied' else 'tool status', truncated=False)
        if mode == 'events':
            emit('thinking', delta='ignore')
            emit('assistant', message={'role': 'assistant', 'content': []})
            emit('usage', usage={'input_tokens': 20, 'output_tokens': 2})
            emit('compaction_start', trigger='auto', tokens_before=20)
            emit('compaction_end', success=True)
        emit('token', delta='partial')
        emit('result', subtype='success', is_error=False, result=f'{i}:{text}',
             usage={'input_tokens': 7, 'output_tokens': 2}, usage_complete=mode != 'events')
    if mode == 'lateexit':
        sys.exit(1)
    if mode == 'noexit':
        time.sleep(60)


if __name__ == '__main__':
    main()
