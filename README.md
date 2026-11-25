# Quipkey

**Press a hotkey, speak, press it again: the text is typed into whatever app you're using.**
Speech recognition runs on your own computer. No cloud, no account, no subscription.

![A "Listening" pill at the bottom of the screen, then the dictated sentence appears in a text editor](docs/demo.gif)

- Works in any app: editors, browsers, chat, terminals, office apps.
- Fast and accurate: NVIDIA's [Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) English model, about 0.2–0.5 s to transcribe a sentence on an ordinary CPU.
- Private: audio never leaves your computer. The only network access is the one-time model download.
- Small and quiet: a pill appears at the bottom of the screen while you talk, and nothing else. It never takes the keyboard focus away from your app.
- Pick the microphone from the pill while you talk.
- Three dictation styles: **Verbatim** (word for word), **Clean** (without "um", "uh" and repeated words) or **Polished** (grammar and punctuation fixed by a language model that also runs on your computer, through [Ollama](https://ollama.com) or [LM Studio](https://lmstudio.ai)).
- Uses your graphics card when it can, and the CPU otherwise.
- A simple settings window: shortcut, microphone, GPU, dictation style, start at sign-in.
- **Windows 10/11** and **Linux** (developed on KDE Plasma 6 on Wayland; GNOME and X11 also work). macOS is planned.

## Install

### Windows

1. Download `quipkey-…-windows-x64-setup.exe` from the [latest release](https://github.com/SamuelCGilbert/quipkey/releases/latest) and run it. It installs for your user only and doesn't need admin rights.
   Windows SmartScreen may warn that the app is unrecognized, because it isn't code-signed. Click **More info → Run anyway**.
2. On first start, Quipkey downloads the speech model: about 2.5 GB to run on your graphics card, or 650 MB on a computer without a DirectX 12 GPU. A pill shows the progress, and the settings window opens.
3. Press **Ctrl+Shift+D** in any app, speak, then press **Ctrl+Shift+D** again. Press **Esc** to cancel.

Quipkey sits in the notification area (system tray). Click its icon to open the settings. Its menu also has **Copy last transcript** and **Quit**. Starting Quipkey again from the Start menu while it runs also opens the settings.

Quipkey types into the window you were in when you started dictating, even if you switch to another window while it transcribes. If that window is closed, or Windows won't let Quipkey type into it (for example, an app that runs as administrator), the text goes on the clipboard instead and a notification tells you to paste it.

No installer wanted? Use the `-portable.zip`: unzip it anywhere and run `quipkey.exe`.

### Linux

You need an x86_64 system with glibc 2.35 or newer (Ubuntu 22.04+, Debian 12+, Fedora 36+, and similar) and systemd.

```sh
tar -xzf quipkey-*-linux-x86_64.tar.gz
cd quipkey-*-linux-x86_64
./install.sh
```

`install.sh` installs for your user only (into `~/.local/share/quipkey`, with the `quipkey` command in `~/.local/bin`) and:

- starts Quipkey as a systemd user service that runs whenever you're logged in,
- adds **Quipkey** to your app menu: it opens the settings window (so does `quipkey settings`),
- sets up the **Ctrl+Shift+D** shortcut on **KDE Plasma** and **GNOME** (`--shortcut Meta+H` for another one). On other desktops, bind a shortcut to `quipkey toggle` yourself,
- checks that Quipkey may use `/dev/uinput` to press the paste keys, and offers to fix it.

On Linux, Wayland doesn't let apps type into other apps directly, so Quipkey puts the text on the clipboard, presses the paste keys through a virtual keyboard (`/dev/uinput`), and then restores what was on your clipboard before. It uses [CopyQ](https://hluk.github.io/CopyQ/) or KDE's Klipper when they're running (they keep images on the clipboard intact), or `wl-clipboard` otherwise. In terminals it presses Shift+Insert instead of Ctrl+V (KDE detects the terminal automatically).

To uninstall: `~/.local/share/quipkey/install.sh --uninstall` (add `--purge` to delete your settings and the model as well).

### From source (any platform, for developers)

```sh
pipx install git+https://github.com/SamuelCGilbert/quipkey
quipkey
```

On Linux you also need PortAudio (`libportaudio2`) and Tk (`python3-tk`), and you bind `quipkey toggle` to a shortcut yourself.

## Settings

Open the settings window from the tray icon (Windows) or from your app menu or `quipkey settings` (Linux). Changes apply right away:

- **Shortcut** (Windows; on Linux your desktop's keyboard settings own the shortcut) and **Microphone**
- **Start when I sign in**
- **Use the GPU**
- **Dictation style** (also in the tray menu) and **Add a space after each dictation**. See [Dictation styles](#dictation-styles).
- **Apps that keep the shortcut** (Windows): while one of these is in front, the shortcut goes to that app instead of Quipkey.

Everything is saved in `config.json`, which also has a few advanced settings. Open it with **Settings file** at the bottom of the settings window (on Linux it's `~/.config/quipkey/config.json`; `quipkey paths` shows where everything is). Restart Quipkey after you edit the file by hand (Windows: **Quit** in the tray menu, then start it from the Start menu; Linux: `systemctl --user restart quipkey`).

Only put the settings you want to change in the file, for example:

```json
{
  "hotkey": "ctrl+alt+space",
  "style": "verbatim"
}
```

| Setting | Default | What it does |
|---|---|---|
| `hotkey` | `"ctrl+shift+d"` | Windows only. Modifiers `ctrl`, `shift`, `alt`, `win` plus a letter, digit, `f1`–`f24` or `space`. On Linux, change the shortcut in your desktop's settings. |
| `model` | `"nemo-parakeet-tdt-0.6b-v2"` | Any [onnx-asr](https://github.com/istupakov/onnx-asr) model. `"nemo-parakeet-tdt-0.6b-v3"` understands 25 European languages. |
| `quantization` | `"auto"` | `"auto"` uses the smaller `int8` model on the CPU (650 MB) and the full model on a GPU (2.5 GB). `"int8"`, or `null` for the full model. |
| `device` | `"auto"` | `"auto"` uses the GPU when it can: CUDA (source installs with `onnxruntime-gpu`), else DirectML (Windows: any DirectX 12 GPU), else the CPU. Or `"cpu"`, `"directml"`, `"cuda"`. |
| `style` | `"clean"` | `"verbatim"`, `"clean"` or `"polished"`. See [Dictation styles](#dictation-styles). (Replaces `remove_fillers` from 0.1; an old `"remove_fillers": false` means `"verbatim"`.) |
| `polish_url` | `"http://localhost:11434/v1"` | Polished: the OpenAI-compatible address of your model server. Ollama is `http://localhost:11434/v1`, LM Studio `http://localhost:1234/v1`. Only addresses on your computer or your local network are allowed. |
| `polish_model` | `""` | Polished: the model name on that server. `""` uses the first model the server lists. |
| `polish_timeout` | `30` | Polished: seconds to wait for the model before typing the Clean text instead. |
| `trailing_space` | `true` | Add a space after the text, so dictations in a row join up. |
| `input_device` | `null` | Microphone to use when you haven't picked one in the pill. `null` = the system default. |
| `passthrough_apps` | T3 Code | Windows: while one of these programs (exe names) has focus, the hotkey goes to that program instead. |
| `paste_apps` | Notepad | Windows: programs (exe names) that scramble text typed quickly. Quipkey pastes into these instead and then puts back what was on your clipboard. |
| `pulse_source` | `null` | Linux: preferred PulseAudio/PipeWire source name, or a list (the first one that's plugged in wins). See `pactl list short sources`. |
| `linux_paste_keys` | `"auto"` | Linux: `"ctrl+v"`, `"shift+insert"` or `"ctrl+shift+v"` to always use those keys. |
| `linux_typer` | `"auto"` | Linux: `"uinput"`, `"wtype"`, `"ydotool"`, or `"clipboard"` (only copy the text). |

### Dictation styles

- **Verbatim**: exactly what the speech model heard.
- **Clean** (the default): without filler words ("um", "uh", "er") and words said twice by accident ("I I think" becomes "I think"). Words that are often doubled on purpose stay ("I know that that works").
- **Polished**: Clean, then a language model fixes grammar, punctuation and false starts, so the text reads as if you'd typed it. It keeps your words and meaning, and doesn't answer questions you dictate.

Polished needs a language model server on your computer; Quipkey doesn't include one:

1. Install [Ollama](https://ollama.com) and run `ollama pull gemma3:4b` (3.3 GB; on an RTX 4070 it polishes a sentence in about 0.3 s, and it's usable on a CPU). `llama3.2` (2 GB) is a little faster but sometimes keeps the wrong half of a self-correction ("at two, no wait, at three"). Or use [LM Studio](https://lmstudio.ai): download a model and start its server (Developer tab).
2. In the settings, set **Dictation style** to **Polished** and pick the **Model server**. The settings window shows whether it found the server and which model it uses.

Your text goes only to that server. Quipkey refuses addresses outside your computer and local network, and ignores proxy settings for it. If the server isn't running or takes too long, Quipkey types the Clean text and tells you once. Quipkey asks the server to load the model as soon as you start talking, so the first dictation after a break isn't slow (Ollama unloads a model after 5 idle minutes). Dictations of one or two words aren't polished. A model on the GPU competes with the speech model for video memory.

### CPU or GPU?

Quipkey uses the GPU when it can: on Windows that's any DirectX 12 graphics card, through DirectML. Long dictations are several times faster there. The GPU needs the full 2.5 GB model and keeps about 2.5 GB of video memory in use while Quipkey runs. To leave your graphics card alone (for games, for example), turn off **Use the GPU** in the settings: Quipkey then uses a smaller 650 MB model on the CPU, which is still fast for normal sentences. If the GPU fails to load the model, Quipkey falls back to the CPU on its own.

On computers with only an integrated graphics chip, the CPU may be as fast as the GPU; try both. The Linux builds use the CPU.

Time to transcribe, Windows desktop (Intel i5-13600KF, NVIDIA RTX 4070):

| Audio | CPU, int8 | GPU (DirectML), full model (default) |
|---|---|---|
| 3 s | 0.13–0.46 s | 0.19 s |
| 9 s | 0.22–0.44 s | 0.17 s |
| 27 s | 0.97 s | 0.24 s |

On a laptop with an AMD Ryzen 5 7640U, the CPU takes about 0.2–0.35 s for a typical sentence.

## Troubleshooting

- **Nothing happens when I press the hotkey (Windows).** Another app may own Ctrl+Shift+D; Quipkey then shows an error at startup. Pick another shortcut in the settings (or `hotkey` in the settings file). Apps running as administrator can't receive typed text from a normal app; run Quipkey as administrator too if you need that.
- **Nothing happens (Linux).** Check the service: `systemctl --user status quipkey`, and run `quipkey toggle` in a terminal. If it says quipkey isn't running, see `journalctl --user -u quipkey`.
- **The text isn't typed (Linux).** See the log (`~/.local/state/quipkey/quipkey.log`). Usually `/dev/uinput` isn't writable: run `install.sh` again and accept the fix, or add the udev rule it prints. If a paste fails, quipkey shows the text in a notification so it isn't lost.
- **Ctrl+V goes into a terminal as `^V`.** quipkey detects terminals on KDE. Elsewhere, set `"linux_paste_keys": "shift+insert"`, or add your terminal's window class to `linux_terminal_apps`.
- **Typed text comes out scrambled (Windows), like `Testing.sssss`.** Some apps can't keep up when Quipkey types a whole sentence at once; Windows 11 Notepad is one. Add the program's exe name to `paste_apps` in the settings file, and Quipkey pastes into it instead (Notepad is already on the list).
- **Wrong microphone.** Click the microphone name on the pill while it's listening and pick another one. Quipkey remembers it.
- **The model download fails.** Check your internet connection and look in the log. The next time you press the hotkey, quipkey tries again. Models are kept in `%LOCALAPPDATA%\quipkey\models` (Windows) or `~/.local/share/quipkey/models` (Linux).

The log file is in `%LOCALAPPDATA%\quipkey` (Windows; settings window → **Log folder**) or `~/.local/state/quipkey` (Linux). It contains the text you dictated, so read it before you share it.

## Feedback and contributing

- Found a bug? [Open a bug report](https://github.com/SamuelCGilbert/quipkey/issues/new?template=bug_report.yml).
- Have an idea? [Suggest a feature](https://github.com/SamuelCGilbert/quipkey/issues/new?template=feature_request.yml), or start a thread in [Discussions](https://github.com/SamuelCGilbert/quipkey/discussions).
- Want to help? See [CONTRIBUTING.md](CONTRIBUTING.md). macOS support and more Linux desktops are especially welcome. Contributors sign a short [CLA](CLA.md) once, on their first pull request.

## Credits

- Speech model: [NVIDIA Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2), licensed [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/). Quipkey downloads the [ONNX conversion by Ilya Stupakov](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx) at first start; the weights aren't part of this repository or the releases.
- [onnx-asr](https://github.com/istupakov/onnx-asr) (MIT) runs the model with [ONNX Runtime](https://onnxruntime.ai/) (MIT).
- Audio: [sounddevice](https://github.com/spatialaudio/python-sounddevice) (MIT) and [PortAudio](https://www.portaudio.com/) (MIT). Tray icon on Windows: [pystray](https://github.com/moses-palmer/pystray) (LGPL-3.0). Icons and the settings window's shapes: [Pillow](https://python-pillow.org/) (MIT-CMU). Also [NumPy](https://numpy.org/) (BSD) and [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) (Apache-2.0).

## License

Quipkey is free software, licensed under the [GNU General Public License v3.0 or later](LICENSE). The name and logo aren't covered by that license: see [TRADEMARKS.md](TRADEMARKS.md).
