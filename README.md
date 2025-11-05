This project was built to provide per-cell battery visibility for Bluetti stations where such data isn’t available in the official interface, specifically the AC200L and related models. It was created out of personal enthusiasm and does not require any hardware modification, so your device warranty remains intact.

## Overview
Purpose: Inspect detailed battery status for Bluetti power stations without physical intervention.

Motivation: The lack of per-cell battery view on the Bluetti AC200L prompted development of this script.

## Key Features
- Per-cell and pack-level insights where supported by the device and data source.

- Read-only operation; no internal disassembly or firmware changes required.

- Safe by design: avoids actions that could void manufacturer warranty.

## Compatibility
Confirmed on: AC200 MAX (AC200M), AC200L.

Other models: May work, but behavior and data availability can differ by firmware/hardware.

## Disclaimer
Community-driven, provided as-is with no guarantees.

Use at your own discretion; verify results before relying on them operationally.

Getting Started
Ensure your environment meets the project’s Python and dependency requirements.

Follow the setup steps in this README to run the script and view your station’s battery data.

## Requirements

- Bluetooth module on the host device.

- **Python 3.10**.

## Usage:

- `python ble_scan_devices.py [--timeout 5]`
*Scanner script: Scans nearby devices to help you identify the correct MAC address.*

- `python ble_read_cells_cli.py <MAC> [--start 0x0060] [--count 42] [--timeout 12] [--details]`
*Query script: Uses the discovered MAC address to send a request and retrieve data.*