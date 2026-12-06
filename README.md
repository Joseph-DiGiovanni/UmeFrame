# UmeFrame

**Camera hand tracking for the Valve Steam Frame.** UmeFrame uses the Frame's own tracking cameras to follow your
hands, and gives them to the Frame's SteamVR as real tracked hands: finger tracking in games that support it, pinches
as button presses in everything else, and gestures for the dashboard and passthrough.

> Status: early release. It works well day to day for us and our testers, but expect rough edges, and expect a
> Steam or SteamOS update to break something now and then.

## What it does

- **Hands in SteamVR**: two tracked hands with a full finger skeleton, in the Frame's SteamVR.
- **Pinch to click**: point with the laser and pinch to click, in the SteamVR dashboard and in games.
- **Controller and hand switching**: pick up a Frame controller and it takes over that hand; put it down and your
  hand takes over again, one hand at a time.
- **Gestures**: open the dashboard and toggle passthrough without a controller.
- **A hand you can see**: a hand model drawn over your real hand in the dashboard and SteamVR Home. Use the default
  see-through hand, Valve's glove, The Lab's robot hands (from your own copy), or [your own `.glb`](docs/HAND_MODELS.md).
- **A settings page** in the SteamVR dashboard: tracking on/off, models, hand model and colour, gestures.

## Where it works

| Where | What you get |
|---|---|
| SteamVR games running on the Frame | Full hands. Games that read SteamVR's finger tracking (The Lab and others) get your fingers; other games get pinches as controller buttons. |
| Standalone OpenXR games on the Frame (including Android ones) | Pinches as Frame controller buttons. Finger tracking only if the game asks SteamVR for hand tracking; most don't yet (VRChat's Frame build doesn't). |
| Quest ports that use Meta's own hand tracking add-ons | No hands: those add-ons aren't available on SteamVR. |
| PC games streamed to the Frame with Steam Link | No hands from UmeFrame: it runs only on the Frame. |

Pinches as buttons, when a game only knows controllers:

| Gesture | Button |
|---|---|
| Index pinch | Trigger |
| Fist | Grip |
| Middle pinch | B (left hand: Y) |
| Ring pinch | A (left hand: X) |
| Pinky pinch | Menu (Frame controller games) |
| Thumb swipes (Meta's models) | Thumbstick |

## How it works

```
 Frame's tracking cameras ──> camera tap ──> tracker (fht-trackerd) ──> SteamVR driver on the Frame
                                              │  finds hands, runs the
                                              │  hand model, gestures
                                              └──> hand view (the hand you see) + settings page
```

1. **Camera tap**: a small library that copies the Frame's tracking camera images as Valve's own tracking service
   receives them. It only reads; it changes nothing (see [docs/CAMTAP.md](docs/CAMTAP.md)).
2. **Tracker** (`fht-trackerd`, a service on the Frame): finds hands in up to four cameras, runs a hand tracking
   model on them, follows each hand in room space and works out pinches and gestures.
3. **SteamVR driver** (`fht`): runs in the Frame's SteamVR. It turns the hand
   data into SteamVR hands: a skeleton fitted to Valve's hand (so game hand models fit), a laser, button inputs, and
   the switching between hands and controllers.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/TRACKERD.md](docs/TRACKERD.md),
[docs/STEAMVR_DRIVER.md](docs/STEAMVR_DRIVER.md).

### The hand tracking models

UmeFrame doesn't ship any hand tracking model of its own. The installer builds one on your PC:

| Models | What they are | Notes |
|---|---|---|
| **UmeTrack** (default) | Meta's public research model, [facebookresearch/UmeTrack](https://github.com/facebookresearch/UmeTrack) | Downloaded from Meta's GitHub and built on your PC. CC BY-NC 4.0: non-commercial use only. Always installed, as the fallback. |
| **Meta's Quest 3 models** | The models Meta's Quest 3 uses | The best tracking, plus thumb swipes and taps. Built on your PC from Quest 3 firmware *you* provide. Nothing of Meta's is in this repo or its downloads. |
| **MediaPipe** | Google's MediaPipe Hands | Lighter but less accurate. Shipped with UmeFrame (Apache-2.0). |

## Requirements

- A **Steam Frame** with SSH enabled, on the same network as your PC.
- A **PC** with Windows 10/11 (64-bit) or 64-bit Linux and an OpenSSH client, to run the installer. It builds the
  models and copies everything to the Frame; the only things it leaves on the PC are the model build (its own Python
  and the built models, in one folder) and ssh's usual known_hosts entry for the Frame.
- Free space on the PC for the model build: the installer fetches its own Python, PyTorch (CPU) and a few packages the first time.

## Install

1. Download the latest **UmeFrame** release for your PC from the [Releases](https://github.com/Minty245/UmeFrame/releases) page and unpack it.
2. Run the installer: **Windows**: double-click `install.bat`. **Linux**: run `./install.sh` in a terminal.
3. Answer its questions (the Frame's address, which models, the camera tap). Then it builds the models, copies
   everything to the Frame, installs it there and restarts SteamVR on the Frame. Type the Frame's password when
   ssh asks for it.

The download's `README.txt` has every option, including installing without questions.
To update, run the newer installer the same way: it reuses the models it built before. To remove it: run
`uninstall.bat` (Linux: `./uninstall.sh`). It asks whether to keep your settings files for a later reinstall. On the
Frame itself, `~/.local/bin/umeframe-uninstall` removes absolutely everything, settings included. On the PC, the
model build is in one folder (Windows: `%LOCALAPPDATA%\frame-hand-tracking`, Linux:
`~/.local/share/frame-hand-tracking-installer`); `--purge` deletes it too.

## Using it

**Gestures**

| Gesture | What it does |
|---|---|
| Point, pinch thumb and index | Click with the laser |
| Pinky pinch | Right click (dashboard) / menu (games) |
| Open palm towards you, pinch | Open or close the SteamVR dashboard |
| Both open palms towards you, pinch both, hold still a moment | Toggle passthrough |
| Thumb swipes (Meta's models) | Scroll |

**Controllers**: just pick one up. That hand switches to the controller as soon as it moves in your hand, and back
to your hand a second or two after you put it down and your hand is in view.

**Settings page**: open **UmeFrame** from your apps on the Frame, or from the SteamVR dashboard's window list.
Tracking on/off, which models, the hand model and its colour, which hand opens the dashboard and the laser direction.
Most changes apply straight away.

**Settings files** on the Frame, for everything else (each setting is explained in the file):
`~/.config/frame-hand-tracking/handtracking.conf` (tracking) and `~/.config/frame-hand-tracking/driver.txt` (SteamVR driver, hand model).

**Your own hand model**: [docs/HAND_MODELS.md](docs/HAND_MODELS.md).

## Troubleshooting

| Problem | Try |
|---|---|
| No hands on the Frame | Open the settings page: is tracking on? Check the tracker's log: `journalctl --user -u fht-trackerd -f` on the Frame. |
| Hands drop out | Light helps: very dark or very bright rooms make tracking harder. Keep your hands in front of you, not low at your sides. |

When reporting a problem, please attach the tracker log (`journalctl --user -u fht-trackerd --since "20 min ago" --no-pager > ~/fht_trackerd.txt`)
and the Frame's SteamVR `vrserver.txt`.

## Building from source

The release workflow (`.github/workflows/release.yml`) builds everything: the Frame's programs on an ARM64 Linux
runner. To build and install onto a Frame from a checkout instead, see
`installer/install_frame.ps1` and [docs/STEAMVR_DRIVER.md](docs/STEAMVR_DRIVER.md). The C++ code builds with CMake;
`fht_tests` runs the unit tests.

## Credits and licences

UmeFrame is made by **Minty** and **Lumince**, and released under the [MIT licence](LICENSE).

It stands on other people's work:
- **Meta**: [UmeTrack](https://github.com/facebookresearch/UmeTrack) (CC BY-NC 4.0, built on your PC, not shipped), and
  the Quest 3 hand tracking models (built on your PC from your own firmware, not shipped).
- **Google**: [MediaPipe Hands](https://github.com/google-ai-edge/mediapipe) models (Apache-2.0).
- **Ultraleap**: the GenericHand model (Apache-2.0).
- **Valve**: the glove model from the SteamVR Unity Plugin (BSD-3-Clause) and the OpenVR SDK headers (BSD-3-Clause).
- [ONNX Runtime](https://github.com/microsoft/onnxruntime) (MIT), [ncnn](https://github.com/Tencent/ncnn) (BSD-3-Clause),
  [RmlUi](https://github.com/mikke89/RmlUi) (MIT),
  [stb](https://github.com/nothings/stb) (MIT / public domain), the Inter and JetBrains Mono fonts (OFL),
  [uv](https://github.com/astral-sh/uv) (MIT / Apache-2.0).

Each folder in `third_party/` has its source and licence. What may and may not go in this repo: [docs/LEGAL.md](docs/LEGAL.md).
UmeFrame isn't affiliated with or endorsed by Valve or Meta.

## AI disclosure

UmeFrame was built with substantial help from AI. Minty and Lumince led it: they decided what it should do and how it
should feel, did the research, tested it on real headsets with a group of testers, and made the calls. Claude
(Anthropic's AI assistant) wrote much of the code and documentation under their direction, and helped read logs and
track down bugs.

## To do

- [ ] Demo video showing it all off
