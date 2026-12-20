# OpenWing
🪂 OpenWing aims beyond Skydive: an open-source desktop assistant for any agent, with local models and leaner token use.

## Dashboard preview

On Windows, double-click `launch-openwing.cmd` in this folder. This development launcher is not a packaged executable.
On this PC it uses the existing Hermes-managed Python 3.14.9; otherwise it tries the Windows `py -3` launcher.

Click Launch Agent, then Open chat. The panel starts in offline mock mode with desktop access off.
Close chat to return to the launcher; use Dashboard to return, then close the dashboard to exit.

Voice is not integrated. The OSA adapter below is a Python API, not a dashboard mode. Real OSA, local-model inference and the Open Design UI remain unvalidated.

## OSA headless adapter (experimental, text only)

Based on [OSA's public headless documentation](https://github.com/Miosa-osa/OSA/blob/main/docs/headless.md). No launcher discovery, downloads or automatic startup. Mock remains the UI default. To test **without OSA**, run:

```powershell
python -B -E -S -m unittest -v test_osa
```

The tests launch `fake_osa.py` with the current Python interpreter. Only the fixture simulates responses; it does not invoke a model or perform tool actions. `OsaProvider` implements the `wing.Agent` text contract and also supports `tools_loop.Run(..., tools=False)`. Example API usage for an application supplying a trusted absolute executable path (not a test command):

```python
from osa_adapter import OsaProvider
from wing import Agent

with OsaProvider(executable_path, timeout=45) as provider:
    agent = Agent(provider)
    first = agent.ask('Remember the word violet.')
    second = agent.ask('What word did I give you?')
    session = provider.session_id
```

- One context starts one native executable with `run --input-format stream-json --format stream-json` and no shell or permission flags. It waits for `system/init` with `permission_mode: default` before sending the first task, then sends one UTF-8 user message per line. Each turn ends at `result`. Only per-turn `usage` with `usage_complete: true` is counted. There is no cross-context resume.
- No approval answers, auto-approval, settings hooks or permission bypasses. OpenWing never dispatches OSA's tool events. A `Blocked:` tool result raises `ApprovalDenied` immediately, even if the child would later report success. Other tool, input, protocol and execution failures raise `OsaError`. Nonzero exits can surface **on leaving the context**; handle exceptions around the entire `with` block. No retries. OSA itself may still run tools allowed by its default policy.
- Sequential calls only. Call `provider.cancel()` from another thread to interrupt an active turn (`InterruptedError`). Timeout raises `TimeoutError`. Both invalidate the session. The default 45-second turn deadline covers initialization I/O, writing and reading, not OS process creation or cleanup. Close the context even after cancellation. Normal shutdown sends EOF and waits up to one second before forced cleanup. Windows uses a job object assigned after launch, before submitting tasks; this is not a sandbox or crash-proof process containment.
- Limits: 8,000 characters and 32 KiB per input record, 256 KiB per output line, 2 MiB per turn, 4,096 events after init per turn, and 64 KiB stderr per session with only a bounded diagnostic excerpt. Token, thinking and intermediate assistant events are not displayed.
- On Windows, each context creates `%LOCALAPPDATA%\Temp\.osa-<random>\home` and a sibling `work` directory. The adapter resolves the location before launch and refuses a missing, inaccessible or invalid temp root, or one that resolves to OpenWing or any directory inside it. It does not fall back to the project, `TEMP` or `TMP`.
- The child uses `home` for `OSA_HOME`, profile and temporary paths, and `work` as its working directory. The minimal environment excludes the caller's credentials, settings, hooks, PATH and prior sessions. This may prevent a real launcher or provider from working.
- Normal exit and handled failures clean up the session tree. A crash, forced shutdown or locked file may leave session data behind. Relocation, junctions, backup or sync policies can change where these files are stored or copied; check the resolved location on your PC. Moving the tree does not remove earlier leftovers or synced copies. This is not a sandbox or a guarantee against synchronization. Do not supply sensitive data. Real OSA startup, approvals, model setup and interoperability have not been tested.

## Windows tool-loop prototype

Windows 11, 64-bit Python 3.14 with Tk 9, standard library only. In this directory:

```powershell
python -B -E -S app.py
```

### Start in text mode

Desktop access, tools and image sharing start off. Enter `hello` and press Enter or **Send text**. The mock echoes text offline. Ordinary text requests never authorize a tool call. Only manually typed `/position` and `/right` are special: **Send text** with desktop enabled reads the global pointer coordinates or moves the pointer 10 pixels right. These two legacy commands are local only and **not** scoped to a pinned control. They never run from a provider reply or the tool button.

For an existing trusted local server, select **Local instead of mock**, set `http://127.0.0.1:PORT/v1` and enter the model ID. Only this numeric loopback host, HTTP and a port from 1–65535 are accepted. Requests use `POST /v1/chat/completions`, no credentials, proxy discovery, redirects, streaming or server discovery. The server must return an assistant message; tool mode requires function calling, screenshots additionally require image input. A local server can store or forward anything it receives. Do not use private data or an untrusted model/server.

### Run against one control

1. Use a disposable nonprivate target. For an offline input demo, keep Mock selected and type `demo left`. **This demo sends a real left-arrow message when run with tools.** No other mock prompt requests a tool.
2. Check **Enable desktop input**. Click **1. Pin focus in 4s** and switch to the desired external control within four seconds. OpenWing records the foreground window, focused control, process and thread IDs. It does not read a title or capture an image to pin. Return to OpenWing and review the displayed process and control IDs. If unsure, disable and start over.
3. Optional, local provider only: check **Allow focused control screenshots**. This is separate per-pinned-session consent to capture and send images to the configured server. Endpoint, model and mode are locked while checked. Without this consent the app neither captures nor sends pixels. With it, each requested PNG is held in memory and included as a base64 data URL only on the next provider turn. No screenshot files, transcripts or settings are written by the app. This is not secure memory erasure.
4. Click **2. Run tools in 4s** and return focus to exactly the pinned control. Leave it there. An observed mismatch before an operation aborts the run. A successful run retains permissions for the same pinned session. To end it uncheck desktop or sharing, pause, stop, or close. Re-pinning clears image consent.

**Cancel** cancels the active run and revokes permissions. **Pause** does the same and locks submissions until Resume; Resume is disarmed. **Stop** locks the session until relaunch. Release is attempted immediately in a finally block and retried on revocation/exit. A pending release blocks further desktop use; retry Stop if indicated. The app interrupts an active socket where possible and discards late results. It cannot undo already posted messages, recall bytes already sent, interrupt a synchronous native call midway, or guarantee recovery after a process crash. A server may continue working after cancellation.

### Protocol and limits

- Up to 3 actions and 4 provider requests per run; 45-second cooperative deadline including run countdown, 15-second socket timeout, 1 MiB response limit, 8000 input characters. The UI checks the deadline between operations and while polling. Reported `usage.prompt_tokens` and `completion_tokens` are summed separately; `?` if missing, zero for mock. No token savings claim.
- A tool turn must be one OpenAI `tool_calls` function named `desktop`, with an ID and one JSON arguments string (max 256 characters). Prose is not code. Unknown operations, mixed prose and calls, multiple calls, duplicate fields, extra arguments, invalid types, keys and out-of-range points are rejected. No shell, scripts, free-form typing, global shortcuts, arbitrary holds or background loops.
- Exact argument examples: `{"op":"key","key":"left"}`, `{"op":"click","x":12,"y":8}`, `{"op":"capture"}`. Only `left`, `up`, `right`, `down`. Integer click coordinates start at zero at the focused client origin, strictly within current dimensions. Both dimensions must be 1–2048. A click can still trigger consequential behavior; never pin sensitive controls. There is no per-action confirmation.
- Win32 `PostMessageW` targets arrow and left-button down/up pairs to the pinned HWND, not global hardware input. Success means queued, not proof of application behavior. Release targets the original control even if focus moves. `WM_PRINTCLIENT` requests a client rendering into an in-memory GDI bitmap with a 500 ms message timeout. No whole-desktop fallback. Controls may ignore messages or render blank, partial or stale content; custom, elevated, GPU and cross-process targets may not work. Window identity checks reduce but cannot eliminate handle reuse and focus races.
- `wing.Provider` is the original text contract. A future adapter can implement `exchange(messages, tools, cancel)` returning `(assistant_message, prompt_tokens, completion_tokens)` for the loop. Image sharing is restricted to `LocalProvider`. Hermes integration and compatibility are not tested.

### Verification

```powershell
python -B -E -S -m unittest -v
python -B -E -S measure.py
```

The suite uses withdrawn Tk windows, fake devices, mocked message delivery, synthetic off-screen GDI pixels and a short-lived HTTP server on `127.0.0.1` with an OS-assigned port. No real desktop capture or input in unittest. Measurements cover imports through hidden layout (not interpreter startup or paint), this process's working set, mock usage and synthetic solid-color PNG encoding, not inference or live capture.

Optional separate native smoke check, only on an interactive Windows desktop:

```powershell
python -B -E -S check_window.py --own-window
```

This briefly opens a generated test window, skips with nonzero exit if it cannot establish its own foreground target, and otherwise exercises only its own generated EDIT control, checks a PNG and a right-arrow caret change, then destroys the window. It has no provider or network path. A skip is **not** a pass and a pass would not validate another process.
