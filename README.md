# repaper-linux

[![CI](https://github.com/Guillermo-GJ/repaper-linux/actions/workflows/ci.yml/badge.svg)](https://github.com/Guillermo-GJ/repaper-linux/actions/workflows/ci.yml)

**English** · [Español](README.es.md)

Open client and graphics tablet driver for the **ISKN Repaper and Slate** on Linux, where their
official app does not run. It was written from scratch by reverse engineering the protocol, which is
documented in [docs/PROTOCOL.md](docs/PROTOCOL.md).

- **Graphics tablet mode:** the pen moves the pointer and clicks in any program, on X11 and Wayland.
- **Tablet buttons** send keyboard shortcuts, such as undo.
- **Drawing app** that exports to SVG.
- **Exploration tools** to capture and decode what the tablet sends.

It is plain Python 3, without dependencies. For taking notes with the tablet, see
[Tiza](https://github.com/Guillermo-GJ/tiza), a whiteboard that works well with it.

## Installation

```bash
git clone https://github.com/Guillermo-GJ/repaper-linux && cd repaper-linux
```

Copy the udev rule, which lets you use the tablet without sudo, and reload the rules:

```bash
sudo cp udev/70-repaper.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger
```

Then unplug the tablet and plug it in again.

The drawing app also needs Tkinter:

```bash
sudo apt install python3-tk
```

## Usage

Check that the tablet is detected:

```bash
python3 -m repaper list
```

Use it as a graphics tablet. `--rotate` is how many degrees it is turned clockwise; 270 is landscape
with the USB cable on the left:

```bash
python3 -m repaper tablet --rotate 270
```

In this mode, button 1 sends F9 (it toggles the eraser in Tiza) and button 2 sends Ctrl+Z. Both can
be changed, and `none` turns one off:

```bash
python3 -m repaper tablet --rotate 270 --button1 ctrl+z --button2 ctrl+shift+z
```

The system sees the pen as a mouse that points at exact positions, so there is a single pointer and it
works the same everywhere. With `--pointer tablet` it sees a graphics tablet, whose pointer is another
one. In that case, libinput smooths the movement and it feels like a lag; this turns it off, after
logging out and in again:

```bash
sudo mkdir -p /etc/libinput && sudo cp libinput/local-overrides.quirks /etc/libinput/
```

With several screens, `--screen` tells which part of the desktop to use, as fractions: left, top, width
and height. For the one on the right, if both are the same size:

```bash
python3 -m repaper tablet --rotate 270 --screen 0.5,0,0.5,1
```

Open the drawing app, or try it without a tablet:

```bash
python3 -m repaper draw
```

```bash
python3 -m repaper draw --demo
```

### If nothing arrives

Print the events and save a raw capture, which can be decoded later with
`python3 -m repaper replay capture.bin`:

```bash
python3 -m repaper sniff --raw capture.bin
```

If it stays silent, try the other subscription format (`--fmt new` or `--fmt old`), every bit of the
mask (`--mask 0xffff`) or a specific device (`--dev /dev/hidrawN`).

## Status

| | |
|---|---|
| Block protocol, checked against the official SDK and RepaperStudio | Done |
| Pen, description and battery over USB | Done, tested with a Slate29 (firmware 4.0.25) |
| Graphics tablet mode | Done, tested with the same tablet |
| Buttons as keyboard shortcuts | Done, tested with the same tablet |
| Pen pressure | Pending |
| Drawings stored in the tablet | Pending |
| Bluetooth LE | Pending |

## Development

```bash
python3 -m unittest
```

Some optional tests compare this implementation with ISKN's own library, `libISKN_APId.so` from the
public repository ISKN/Pulse. They run when `ISKN_LIB=/path/to/libISKN_APId.so` is set.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the conventions and the branches, the
[changelog](CHANGELOG.md) for what changed in each version.

## License

Copyright © 2026 Guillermo-GJ. Released under the [GNU General Public License v3.0](LICENSE): you can use,
change and share it, as long as what you distribute stays under the same license.

*This project is not affiliated with ISKN. Repaper, Slate and Repaper Studio are its trademarks.*
