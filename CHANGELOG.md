# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `tablet --log FILE` writes what the pen does, to study it.

### Fixed

- In graphics tablet mode, a pen left beside the tablet, too high or still on it kept a second pointer
  on the screen. Now it is released until it moves over the tablet again, and the pointer that GNOME
  leaves behind is taken out of sight.

### Changed

- The pen moves the pointer from up to 40 mm above the tablet, instead of 20.
- The buttons also work if the tablet reports when they go down instead of complete presses.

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

[0.2.1]: https://github.com/Guillermo-GJ/repaper-linux/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/Guillermo-GJ/repaper-linux/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Guillermo-GJ/repaper-linux/releases/tag/v0.1.0
