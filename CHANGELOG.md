# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
follows [Semantic Versioning](https://semver.org/).

## [0.3.0] - 2026-12-30

### Added

- `tablet --screen` uses only a part of the desktop, like one of several screens.
- `tablet --log FILE` writes what the pen does, to study it.

### Changed

- In graphics tablet mode, the pen moves the usual pointer instead of one of its own. `--pointer tablet`
  brings the previous behavior back.
- The pen moves the pointer from up to 40 mm above the tablet, instead of 20.
- The buttons are tested with a tablet, and they also work if it reports when they go down instead of
  complete presses.

### Fixed

- A second pointer stayed on the corner of the screen or on top of the usual one.
- A pen left beside the tablet, too high or still on it is not in use until it moves again.

## [0.2.1] - 2026-12-27

### Added

- License: GNU General Public License v3.0.

## [0.2.0] - 2026-12-27

### Added

- In graphics tablet mode, the buttons of the tablet send keyboard shortcuts: F9 and Ctrl+Z, or the
  ones given with `--button1` and `--button2`. Not tested with a tablet yet.

### Changed

- The code, the documentation and the output of the commands are in English.

## [0.1.0] - 2026-12-07

### Added

- Block protocol, with `hidraw` and serial transports.
- `list`, `sniff` and `replay` commands to explore what the tablet sends.
- Drawing app that exports to SVG.
- Graphics tablet mode, tested with a Slate29.

[0.3.0]: https://github.com/Guillermo-GJ/repaper-linux/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/Guillermo-GJ/repaper-linux/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/Guillermo-GJ/repaper-linux/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Guillermo-GJ/repaper-linux/releases/tag/v0.1.0
