<div align="center">
<h1>OpenWing</h1>
<p><strong>A desktop assistant exploring local intelligence, explicit control and leaner token use.</strong></p>
<p><a href="#getting-started">Getting started</a> · <a href="#project-status">Status</a> · <a href="docs/prototype.md">Prototype guide</a> · <a href="LICENSE">MIT License</a></p>
</div>

> **Early prototype:** OpenWing is not yet a complete desktop agent. The default chat is a mock; real model inference and integrated voice remain unvalidated.

## Project status

- **Dashboard:** Windows Tk preview; mock chat and desktop access off by default.
- **Providers:** Localhost HTTP and an experimental OSA adapter; live integrations are not validated.
- **Tools:** Experimental, opt-in scoped desktop controls. Read the guide before use.
- **Experiments:** A standalone Kokoro worker and a scripted HTML design concept, neither integrated.

## Getting started

On Windows 11 with 64-bit Python 3.14 and Tk, run `py -3 -B -E -S dashboard.py` from the repository root.

Click **Launch Agent**, then **Open chat**. The mock echoes text; see the [prototype guide](docs/prototype.md) for controls and local-server details.

## Verification

Run `py -3 -B -E -S -m unittest -v`. The suite uses mocks, synthetic pixels and loopback HTTP; passing it does not prove live agent functionality.

## Explore

[Prototype guide](docs/prototype.md) · [Voice experiment](voice-runtime/) · [Design concept](design-concept/export/) · [License](LICENSE)

OpenWing is MIT-licensed. Third-party dependencies and model weights retain their own licenses.
