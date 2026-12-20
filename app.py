"""Windows UI. Only provider I/O runs in a worker."""
import queue
import threading
import tkinter as tk
from tkinter import ttk

from wing import Desktop, LocalProvider, MockProvider, Pointer
from tools_loop import Run
from win_target import Target


class Window(tk.Tk):
    def readprofile(self, baseName, className):
        # Do not source optional Tk startup files from the home directory.
        pass


def request(run, results):
    try:
        results.put(run.request())
    except Exception:
        results.put(None)


class Panel:
    def __init__(self, root: Window, pointer: Pointer):
        self.root = root
        self.desktop = Desktop(pointer)
        self.busy = False
        self.results = queue.SimpleQueue()
        root.title('OpenWing  /  Local assistant')
        root.minsize(620, 390)
        frame = ttk.Frame(root, padding=20)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(4, weight=1)
        ttk.Label(frame, text='OpenWing', font=('Segoe UI', 18, 'bold')).grid(sticky='w')
        config = ttk.Frame(frame)
        config.grid(row=1, sticky='ew', pady=10)
        self.local = tk.BooleanVar(root, False)
        self.mode = ttk.Checkbutton(config, text='Local instead of mock', variable=self.local,
                        command=self.refresh)
        self.mode.pack(side='left')
        self.url = ttk.Entry(config, width=29)
        self.url.insert(0, 'http://127.0.0.1:1234/v1')
        self.url.pack(side='left', padx=8)
        ttk.Label(config, text='Model').pack(side='left')
        self.model = ttk.Entry(config, width=14)
        self.model.pack(side='left', fill='x', expand=True, padx=4)
        ttk.Label(frame, text='Request   /   Local mode sends this text to the configured server.').grid(row=2, sticky='w')
        line = ttk.Frame(frame)
        line.grid(row=3, sticky='ew', pady=8)
        self.request = ttk.Entry(line, font=('Segoe UI', 11))
        self.request.pack(side='left', expand=True, fill='x')
        self.request.bind('<Return>', lambda event: self.submit())
        self.send = ttk.Button(line, text='Send text', command=self.submit)
        self.send.pack(side='right', padx=(8, 0))
        self.output = tk.Text(frame, width=65, height=9, wrap='word', padx=12, pady=10,
                              font=('Segoe UI', 11), relief='flat', state='disabled')
        self.output.grid(row=4, sticky='nsew')
        self.status = ttk.Label(frame, text='Ready   /   Mock echoes your request offline.')
        self.status.grid(row=5, sticky='w', pady=8)
        ttk.Separator(frame).grid(row=6, sticky='ew', pady=6)
        controls = ttk.Frame(frame)
        controls.grid(row=7, sticky='ew', pady=6)
        self.allowed = tk.BooleanVar(root, False)
        self.consent = ttk.Checkbutton(controls, text='Enable desktop input',
                                       variable=self.allowed, command=self.toggle)
        self.consent.pack(side='left')
        self.indicator = ttk.Label(controls)
        self.indicator.pack(side='left', padx=8)
        self.stop = ttk.Button(controls, text='Stop', command=self.halt)
        self.stop.pack(side='right')
        self.pause = ttk.Button(controls, command=self.freeze)
        self.pause.pack(side='right', padx=6)
        ttk.Label(frame, text='Manual commands:   /position   read coordinates     /right   move 10 px right').grid(row=8, sticky='w')
        self.delay = 4000
        self.timer = None
        self.run = None
        self.pinned = ''
        self.discard_reply = False
        tools = ttk.Frame(frame)
        tools.grid(row=9, sticky='ew', pady=(10, 4))
        self.arm = ttk.Button(tools, text='1. Pin focus in 4s', command=self.pin)
        self.arm.pack(side='left')
        self.go = ttk.Button(tools, text='2. Run tools in 4s', command=lambda: self.submit(True))
        self.go.pack(side='left', padx=6)
        self.label = ttk.Label(tools)
        self.label.pack(side='left')
        self.cancel = ttk.Button(tools, text='Cancel', command=self.abort)
        self.cancel.pack(side='right')
        self.images = tk.BooleanVar(root, False)
        self.sharing = ttk.Checkbutton(frame, variable=self.images, command=self.share,
            text='Allow focused control screenshots to this local server for this pinned session')
        self.sharing.grid(row=10, sticky='w')
        ttk.Label(frame, text='Switch to the target after each button. Up to 3 actions: arrow keys, clicks or capture.').grid(row=11, sticky='w')
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.refresh()

    def refresh(self):
        state = self.desktop.state
        locked = state in ('paused', 'stopped')
        enabled = state == 'enabled'
        self.allowed.set(enabled)
        self.images.set(self.desktop.share)
        self.indicator.configure(text='RELEASE FAILED — retry Stop' if self.desktop.held else state.upper())
        self.consent.configure(state='disabled' if locked or (self.busy and not enabled) else 'normal')
        self.pause.configure(text='Resume' if state == 'paused' else 'Pause',
                             state='disabled' if state == 'stopped' else 'normal')
        self.send.configure(state='disabled' if locked or self.busy else 'normal')
        self.cancel.configure(state='normal' if self.busy else 'disabled')
        self.arm.configure(state='normal' if enabled and not self.busy else 'disabled')
        self.go.configure(state='normal' if enabled and self.pinned and not self.busy else 'disabled')
        self.label.configure(text=self.pinned or 'No target')
        fixed = self.busy or self.desktop.share or locked
        self.mode.configure(state='disabled' if fixed else 'normal')
        for field in (self.url, self.model):
            field.configure(state='normal' if self.local.get() and not fixed else 'disabled')
        can_share = enabled and self.pinned and self.local.get() and not self.busy
        self.sharing.configure(state='normal' if can_share or self.desktop.share else 'disabled')

    def share(self):
        if not self.images.get():
            self.abort()
        elif self.desktop.state == 'enabled' and self.pinned and self.local.get() and not self.busy:
            self.desktop.share = True
        self.refresh()

    def toggle(self):
        if self.allowed.get():
            self.desktop.enable()
            self.refresh()
        else:
            self.abort()

    def freeze(self):
        if self.desktop.state == 'paused':
            self.desktop.resume()
        else:
            self.desktop.pause()
        self.abort()

    def halt(self):
        self.desktop.stop()
        self.abort()

    def close(self):
        self.halt()
        if not self.desktop.held:
            self.root.destroy()

    def cancel_background(self):
        if self.run:
            self.run.cancel.stop()
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.run = None
        self.results = queue.SimpleQueue()
        self.busy = False
        self.discard_reply = True
        self.pinned = ''

    def abort(self):
        self.cancel_background()
        self.desktop.disable()
        self.status.configure(text='Session: ' + self.desktop.state + ' / Permissions revoked.')
        self.refresh()

    def show(self, text, status):
        self.output.configure(state='normal')
        self.output.delete('1.0', 'end')
        self.output.insert('1.0', text)
        self.output.configure(state='disabled')
        self.status.configure(text=status)

    def pin(self):
        self.pinned = ''
        self.desktop.share = False
        self.busy = True
        self.refresh()
        self.status.configure(text='Focus the desired control now. Pinning in 4 seconds…')
        self.timer = self.root.after(self.delay, self.bind_target)

    def bind_target(self):
        self.timer = None
        try:
            self.pinned = self.desktop.target().bind()
            self.busy = False
            self.status.configure(text='Pinned. Return here to review and run.')
            self.refresh()
        except Exception:
            self.abort()
            self.show('Could not pin an external control.', 'Desktop off')

    def submit(self, tools=False):
        if self.busy or self.desktop.state in ('paused', 'stopped'):
            return
        text = self.request.get().strip()
        try:
            if text.startswith('/'):
                if tools:
                    raise ValueError('Manual commands require Send text.')
                self.show(self.desktop.execute(text), 'Desktop only / No model call')
                return
            if tools and not (self.pinned and self.desktop.state == 'enabled'):
                raise PermissionError('Pin a control first.')
            provider = (LocalProvider(self.url.get(), self.model.get())
                        if self.local.get() else MockProvider())
            self.run = Run(provider, text, self.desktop.share, tools)
        except (ValueError, OSError) as error:
            self.show(str(error), 'Not completed')
            return
        self.busy = True
        self.discard_reply = False
        self.refresh()
        if tools:
            self.status.configure(text='Return to the pinned control now. Starting in 4 seconds…')
            self.timer = self.root.after(self.delay, self.launch)
        else:
            self.launch()

    def launch(self):
        self.timer = None
        try:
            if not self.run:
                return
            self.run.cancel.check()
            if self.run.tools:
                self.desktop.target().size()
            self.status.configure(text=f'Waiting for provider / turn {self.run.calls + 1}')
            threading.Thread(target=request, args=(self.run, self.results), daemon=True).start()
            self.timer = self.root.after(20, self.poll)
        except Exception:
            self.failed()

    def failed(self):
        self.abort()
        self.show('Check the pinned focus, permissions, model and action limits.', 'Run failed / Desktop off')

    def poll(self):
        self.timer = None
        try:
            if self.run:
                self.run.cancel.check()
            response = self.results.get_nowait()
            if not self.run:
                if not self.discard_reply:
                    self.show(*response)
            else:
                reply = self.run.accept(response, self.desktop)
                if reply is None:
                    self.launch()
                    return
                counts = [str(n) if n is not None else '?' for n in (reply.prompt, reply.completion)]
                self.show(reply.text, 'Tokens   in: {}   out: {}'.format(*counts))
            self.run = None
            self.busy = False
            self.refresh()
        except queue.Empty:
            self.timer = self.root.after(20, self.poll)
        except Exception:
            self.failed()


if __name__ == '__main__':
    window = Window()
    panel = Panel(window, Target())
    try:
        window.mainloop()
    finally:
        panel.desktop.stop()
