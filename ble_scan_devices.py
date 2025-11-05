"""
ble_scan_devices.py

Simple BLE scanner that lists nearby BLE devices (MAC and name).
Usage:
  python ble_scan_devices.py [--timeout 5]
Example:
  python ble_scan_devices.py --timeout 5

Output: human-readable table with index, address, name, rssi.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
from typing import List

from bleak import BleakScanner


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
LOG = logging.getLogger("ble-scan")


async def scan(timeout: float) -> List[dict]:
    LOG.info("Scanning for %.1f seconds...", timeout)
    devices = await BleakScanner.discover(timeout=timeout)
    results = []
    for d in devices:
        results.append({"address": d.address, "name": d.name or "", "rssi": d.rssi})
    return results


def print_table(devs: List[dict]) -> None:
    if not devs:
        print("No BLE devices found.")
        return
    # calculate column widths
    addr_w = max(len(d["address"]) for d in devs)
    name_w = max(len(d["name"]) for d in devs)
    print(f'{"Index":<5} {"Address":<{addr_w}}  {"RSSI":>5}  {"Name":<{name_w}}')
    print("-" * (10 + addr_w + name_w))
    for i, d in enumerate(devs, start=1):
        print(f"{i:<5} {d['address']:<{addr_w}}  {d['rssi']:>5}  {d['name']:<{name_w}}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Scan nearby BLE devices and list address + name + RSSI")
    p.add_argument("--timeout", type=float, default=5.0, help="scan duration in seconds")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    try:
        devs = asyncio.run(scan(args.timeout))
        print_table(devs)
    except KeyboardInterrupt:
        LOG.info("Interrupted by user")


if __name__ == "__main__":
    main()
