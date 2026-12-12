# RoBo Remote PC Controller

Windows desktop launcher controlled from a mobile browser over Tailscale. Run in your signed-in Windows session, not as a service.

## Start
Connect both devices to your tailnet. Run `RoBoRemotePC.exe` (from GitHub Actions artifacts) or `run.bat` with Python 3.12. Open the displayed Tailscale IPv4 URL on your phone and enter the locally generated token. Limit tailnet access to your phone and keep the token private. No public port forwarding. Configure Windows Firewall for the Tailscale interface if needed.

## Commands
Open Claude, Open ChatGPT, Open VS Code, Open LabVIEW, Open PyCharm, Open Downloads, Open Documents, List running apps, Status. Desktop AI apps fall back to their web versions if not detected. Edit `%LOCALAPPDATA%\RoBoRemotePC\config.json` to configure application paths, folder roots and script shortcuts; restart the agent. No arbitrary remote shell or prompt automation. Power actions are opt-in and require confirmation. Launch success means Windows accepted a launch request, not that a window was verified.

## Build and test
`python -m unittest discover -s tests -v`; `build_exe.bat` to build locally. The Windows GitHub Actions workflow runs unit/API tests, packages a one-file EXE and runs a loopback simulation smoke test before uploading the artifact. Actual Tailscale and interactive desktop behavior require testing on your own Windows PC.

`python agent.py --demo` runs a localhost-only simulation. Never distribute config or token files containing private settings.

## Remote desktop (v1.2)
Start the EXE with `RoBoRemotePC.exe --remote-control` or set `"allow_remote_control": true` in local config.json and restart. This is deliberately off by default, including for upgraded configurations. In the mobile dashboard, capture a PNG, download/share it, or start live view (JPEG snapshots about once per second). The native share sheet is browser-dependent; HTTP Tailscale IP access commonly requires downloading and sharing through Files. No screenshots or typed text are saved to server history. Enable remote input in the mobile dashboard before touching the screen or sending keys. Tap the screen in left/double/right/move mode; scroll at the last tapped location. Refresh the active window before sending text, Enter, modifier combinations or function keys. Input targets the current interactive desktop; Windows may deny input into elevated or secure windows. The PC must be awake and unlocked. No RDP protocol, sound, drag, clipboard sync or continuous video in this version. This grants desktop control as the logged-in user: restrict tailnet access and never expose it publicly. Stop the agent or disable locally when not needed.

Python source now requires Pillow: `python -m pip install "Pillow>=12,<13"`. The EXE includes it.

## v1.3 desktop enhancements
- Live JPEG presets: Fast (up to 960×540, target interval 250 ms after each response), Balanced and Sharp. Actual FPS depends on capture, network and device performance. This is not a video codec stream.
- Drag mode: swipe source to destination; the agent runs one bounded drag with button release in a finally block.
- Relative touchpad and current-position click/scroll. Expanded desktop view uses a mobile-friendly in-page overlay.
- Explicit two-way Unicode clipboard transfer (up to 1500 characters). Clipboard access requires local remote-control opt-in, token and mobile input confirmation. No background clipboard synchronization; no server history of clipboard text. On plain HTTP, copy using the phone selection menu if browser clipboard access is unavailable.
- Audio, native RDP, file transfer and real continuous video are not implemented. Windows interactive hardware verification remains necessary.
