"""
ble_read_cells_cli.py

Read Bluetti per-cell voltages via BLE (Modbus-over-BLE) and print results.
Usage:
  python ble_read_cells_cli.py <MAC> [--start 0x0060] [--count 42] [--timeout 12] [--details]
Example:
  py .\ble_read_cells_cli.py 08:3A:8D:8B:13:7E --start 0x0060 --count 42 --details

Outputs a human-readable block similar to your example and prints pack summary.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
from typing import List, Optional, Tuple

from bleak import BleakClient, BleakScanner
from bleak.backends.characteristic import BleakGATTCharacteristic

LOG = logging.getLogger("ble-read-cells")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc >>= 1
                crc ^= 0xA001
            else:
                crc >>= 1
    return crc


def build_request(start: int, qty: int) -> bytes:
    payload = bytes(
        [
            0x01,
            0x03,
            (start >> 8) & 0xFF,
            start & 0xFF,
            (qty >> 8) & 0xFF,
            qty & 0xFF,
        ]
    )
    crc = crc16_modbus(payload)
    return payload + bytes([crc & 0xFF, (crc >> 8) & 0xFF])


def parse_modbus_response(resp: bytes) -> Optional[List[int]]:
    if len(resp) < 5:
        return None
    byte_count = resp[2]
    data = resp[3 : 3 + byte_count]
    if len(data) % 2 != 0:
        return None
    regs: List[int] = []
    for i in range(0, len(data), 2):
        regs.append((data[i] << 8) | data[i + 1])
    return regs


def _format_voltage(v: float) -> str:
    """Format voltage like 3.32 (strip trailing zeros)."""
    s = f"{v:.3f}"
    s = s.rstrip("0").rstrip(".")
    return s


def try_find_sequences_for_divisor(
    regs: List[int], divisor: float, min_len: int = 3, low: float = 2.5, high: float = 4.5
) -> List[Tuple[int, int, List[float]]]:
    vals = [r / divisor for r in regs]
    res: List[Tuple[int, int, List[float]]] = []
    start: Optional[int] = None
    for i, v in enumerate(vals):
        if low <= v <= high:
            if start is None:
                start = i
        else:
            if start is not None:
                length = i - start
                if length >= min_len:
                    res.append((start, length, vals[start:i]))
                start = None
    if start is not None:
        length = len(vals) - start
        if length >= min_len:
            res.append((start, length, vals[start:]))
    return res


def find_best_cell_sequence(
    regs: List[int],
    divisors: List[float] = (1000.0, 100.0, 10.0, 1.0),
    min_len: int = 3,
) -> Optional[Tuple[float, Tuple[int, int, List[float]]]]:
    """
    Try different divisors and return (divisor, best_seq) where best_seq is (start_idx, length, values)
    Chooses the longest contiguous sequence across divisors (prefers larger divisor in ties).
    """
    best: Optional[Tuple[float, Tuple[int, int, List[float]]]] = None
    for div in divisors:
        seqs = try_find_sequences_for_divisor(regs, div, min_len=min_len)
        if not seqs:
            continue
        # pick longest seq for this divisor
        longest = max(seqs, key=lambda x: x[1])
        if best is None:
            best = (div, longest)
        else:
            _, (_, best_len, _) = best
            if longest[1] > best_len:
                best = (div, longest)
            elif longest[1] == best_len:
                # prefer larger divisor (so /1000 preferred over /100 if same length)
                if div > best[0]:
                    best = (div, longest)
    return best


async def find_device(address: str, scan_timeout: float = 4.0):
    LOG.info("Scanning %.1fs for device %s...", scan_timeout, address)
    devs = await BleakScanner.discover(timeout=scan_timeout)
    for d in devs:
        if d.address.upper() == address.upper():
            LOG.info("Found device: %s name=%s rssi=%s", d.address, d.name, getattr(d, "rssi", "n/a"))
            return d
    LOG.error("Device not found via BLE scanner")
    return None


async def read_window(address: str, start: int, count: int, timeout: float) -> Optional[List[int]]:
    dev = await find_device(address)
    if not dev:
        return None

    client = BleakClient(dev, timeout=30.0, use_cached_services=False)
    await client.connect()
    try:
        svcs = await client.get_services()
        ff01: Optional[BleakGATTCharacteristic] = None
        ff02: Optional[BleakGATTCharacteristic] = None
        for svc in svcs:
            for c in svc.characteristics:
                cu = c.uuid.lower()
                if cu.startswith("0000ff01"):
                    ff01 = c
                elif cu.startswith("0000ff02"):
                    ff02 = c
        if not ff01 or not ff02:
            LOG.error("FF01/FF02 characteristics not found on device")
            return None

        loop = asyncio.get_event_loop()
        fut = loop.create_future()

        def notify_cb(_: BleakGATTCharacteristic, data: bytearray):
            if not fut.done():
                fut.set_result(bytes(data))

        try:
            await client.start_notify(ff01.uuid, notify_cb)
        except Exception as exc:  # pragma: no cover - runtime BLE failures
            LOG.warning("start_notify failed: %s", exc)

        req = build_request(start, count)
        LOG.info("Write request %s", req.hex())
        try:
            await client.write_gatt_char(ff02.uuid, req, response=True)
        except Exception:
            await client.write_gatt_char(ff02.uuid, req, response=False)

        try:
            data = await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError:
            LOG.error("Timeout waiting for notify")
            return None
        finally:
            try:
                await client.stop_notify(ff01.uuid)
            except Exception:
                pass

        LOG.info("Raw resp: %s", data.hex())
        regs = parse_modbus_response(data)
        if regs is None:
            LOG.error("Failed to parse Modbus response")
            return None
        return regs
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


def print_cells_block(start: int, s_idx: int, vals: List[float]) -> None:
    abs_start = start + s_idx
    length = len(vals)
    print("\nDivisor sequences (likely cells):")
    print(
        f"  window idx {s_idx+1}..{s_idx+length} (length={length}) -> "
        f"absolute addresses 0x{abs_start:04X} .. 0x{abs_start + length - 1:04X}"
    )
    for j, v in enumerate(vals, start=1):
        print(f"    cell_{j:02d}: {_format_voltage(v)} V")


def print_pack_summary(vals: List[float]) -> None:
    if not vals:
        return
    total = sum(vals)
    avg = total / len(vals)
    mn = min(vals)
    mx = max(vals)
    print("\nPack summary:")
    print(f"  cells_count: {len(vals)}")
    print(f"  total_voltage: {_format_voltage(total)} V")
    print(f"  average_cell: {_format_voltage(avg)} V")
    print(f"  min_cell: {_format_voltage(mn)} V")
    print(f"  max_cell: {_format_voltage(mx)} V")


async def run_once(address: str, start: int, count: int, timeout: float, details: bool) -> int:
    regs = await read_window(address, start, count, timeout)
    if regs is None:
        return 1

    if details:
        print("\nRaw registers (count=%d):" % len(regs))
        for i, r in enumerate(regs, start=1):
            print(f" R{i:03d}: 0x{r:04X} / {r}")

    best = find_best_cell_sequence(regs, divisors=(1000.0, 100.0, 10.0, 1.0), min_len=3)
    if best:
        div, (s_idx, ln, vals) = best
        # when we found with divisor, ensure pack totals use same values
        print(f"\nDetected divisor: /{int(div)}")
        print_cells_block(start, s_idx, vals)
        print_pack_summary(vals)
    else:
        print("\nNo contiguous cell sequences found with tested divisors.")
        # Show /1000 fallback listing for user reference
        print("\nAll values with /1000:")
        for i, r in enumerate(regs, start=1):
            print(f" {i:03d}: {_format_voltage(r / 1000.0)} V")

    return 0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Read Bluetti per-cell voltages and print them")
    p.add_argument("address", help="BLE MAC (e.g. 08:3A:8D:8B:13:7E)")
    p.add_argument("--start", type=lambda s: int(s, 0), default=0x0060, help="Modbus start register (hex ok)")
    p.add_argument("--count", type=int, default=42, help="register count to read")
    p.add_argument("--timeout", type=float, default=12.0, help="BLE notify timeout seconds")
    p.add_argument("-d", "--details", action="store_true", help="print full register hex/details")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    try:
        code = asyncio.run(run_once(args.address, args.start, args.count, args.timeout, args.details))
        raise SystemExit(code)
    except KeyboardInterrupt:
        LOG.info("Interrupted by user")


if __name__ == "__main__":
    main()
