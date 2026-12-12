# RoBo Remote PC Controller

Windows desktop launcher controlled from a mobile browser over Tailscale. Run in your signed-in Windows session, not as a service.

## Start
Connect both devices to your tailnet. Run `RoBoRemotePC.exe` (from GitHub Actions artifacts) or `run.bat` with Python 3.12. Open the displayed Tailscale IPv4 URL on your phone and enter the locally generated token. Limit tailnet access to your phone and keep the token private. No public port forwarding. Configure Windows Firewall for the Tailscale interface if needed.

## Commands
Open Claude, Open ChatGPT, Open VS Code, Open LabVIEW, Open PyCharm, Open Downloads, Open Documents, List running apps, Status. Desktop AI apps fall back to their web versions if not detected. Edit `%LOCALAPPDATA%\RoBoRemotePC\config.json` to configure application paths, folder roots and script shortcuts; restart the agent. No arbitrary remote shell or prompt automation. Power actions are opt-in and require confirmation. Launch success means Windows accepted a launch request, not that a window was verified.

## Build and test
`python -m unittest discover -s tests -v`; `build_exe.bat` to build locally. The Windows GitHub Actions workflow runs unit/API tests, packages a one-file EXE and runs a loopback simulation smoke test before uploading the artifact. Actual Tailscale and interactive desktop behavior require testing on your own Windows PC.

`python agent.py --demo` runs a localhost-only simulation. Never distribute config or token files containing private settings.
