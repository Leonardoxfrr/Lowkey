"""Read AirPods Pro 2 battery levels and estimate remaining listening time."""
import asyncio
import re
import time
from dataclasses import dataclass, field, replace
from threading import Event, Lock

INTERVAL = 600
WINDOWS_BATTERY = "{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2"
BATTERY_KEYS = [WINDOWS_BATTERY, "System.Devices.BatteryLife"]
CONTAINER = "System.Devices.ContainerId"


@dataclass(frozen=True)
class Reading:
    levels: tuple[int | None, int | None, int | None]
    charging: tuple[bool, bool, bool]
    active: tuple[bool, bool]
    measured: float = field(default=0, compare=False)

    @property
    def weakest(self):
        return min((v for v, use in zip(self.levels, self.active)
                    if use and v is not None), default=None)


def decode(data: bytes):
    """Decode an Apple Proximity Pairing payload after company ID 0x004C."""
    if len(data) != 27 or data[:2] != b"\x07\x19" or data[3:5] not in (
        b"\x24\x20", b"\x14\x20"  # AirPods Pro 2 USB-C / Lightning
    ):
        return None

    def percent(n):
        return 10 * n if n <= 10 else None

    status, buds, case = data[5:8]
    levels = [percent(buds & 15), percent(buds >> 4)]
    if levels == [None, None]:
        return None
    charging = [bool(case & 0x10), bool(case & 0x20)]
    # The low nibble belongs to the transmitting earbud.
    both = bool(status & 0x04)
    sender_in_case = bool(status & 0x40)
    other_in_case = bool(status & 0x10) and not sender_in_case
    active = [not (both or sender_in_case or charging[0]),
              not (both or other_in_case or charging[1])]
    if not (both or sender_in_case or other_in_case) and status & 0x0A:
        active = [active[0] and bool(status & 2), active[1] and bool(status & 8)]
    if not status & 0x20:
        levels.reverse()
        charging.reverse()
        active.reverse()
    box = percent(case & 15) if (both or sender_in_case or other_in_case) else None
    return Reading((*levels, box), (*charging, box is not None and bool(case & 0x40)),
                   tuple(active))


def select_reading(packets):
    """Earbuds can broadcast separately. Reject conflicting levels."""
    if not packets:
        return None
    readings = list(packets.values())
    for side in (0, 1):
        levels = [r.levels[side] for r in readings if r.levels[side] is not None]
        if levels and max(levels) - min(levels) > 10:
            return None
    return max(readings, key=lambda x: (x.measured, sum(n is not None for n in x.levels[:2])))


class Receiver:
    """Capture brief case-opening broadcasts before audio connects."""

    def __init__(self):
        self.watcher = None
        self.device_id = None
        self.packets = {}
        self.lock = Lock()
        self.updated = Event()

    def start(self):
        from winrt.windows.devices.bluetooth.advertisement import (
            BluetoothLEAdvertisementBytePattern, BluetoothLEAdvertisementWatcher,
            BluetoothLEAdvertisementWatcherStatus as Status, BluetoothLEScanningMode)
        from winrt.windows.storage.streams import DataWriter

        if self.watcher and self.watcher.status in (Status.CREATED, Status.STARTED):
            return
        self.stop()
        watcher = BluetoothLEAdvertisementWatcher()
        watcher.scanning_mode = BluetoothLEScanningMode.PASSIVE
        writer = DataWriter()
        writer.write_bytes(b"\x4c\x00\x07\x19")
        watcher.advertisement_filter.byte_patterns.append(
            BluetoothLEAdvertisementBytePattern(255, 0, writer.detach_buffer()))
        self.token = watcher.add_received(self.receive)
        self.watcher = watcher
        watcher.start()

    def stop(self):
        if self.watcher:
            watcher, self.watcher = self.watcher, None
            watcher.remove_received(self.token)
            watcher.stop()

    def receive(self, sender, event):
        for field in event.advertisement.manufacturer_data:
            if field.company_id == 76:
                self.store(event.bluetooth_address, event.raw_signal_strength_in_dbm,
                           bytes(field.data), time.time())

    def store(self, address, rssi, data, now):
        if not -82 <= rssi < 0:
            return
        reading = decode(data)
        if reading:
            with self.lock:
                previous = self.packets.get(address)
                if previous and now < previous.measured:
                    return
                self.packets[address] = replace(reading, measured=now)
                # Coalesce repeated advertisements, but notice a returning signal.
                if previous is None or previous != reading or now - previous.measured > 5:
                    self.updated.set()

    def recent(self, now):
        with self.lock:
            self.updated.clear()
            self.packets = {a: r for a, r in self.packets.items()
                            if 0 <= now - r.measured <= 60}
            latest = max((r.measured for r in self.packets.values()), default=0)
            return {a: r for a, r in self.packets.items() if latest - r.measured <= 5}

    def clear(self):
        with self.lock:
            self.updated.clear()
            self.packets.clear()
            self.device_id = None


receiver = Receiver()


def windows_value(devices):
    from winrt.system import unbox_uint8
    for device in devices:
        for key in BATTERY_KEYS:
            raw = device.properties.get(key)
            if raw is not None:
                try:
                    value = unbox_uint8(raw)
                except (TypeError, ValueError, OSError):
                    continue
                if 0 <= value <= 100:
                    return value
    return None


async def windows_battery(pod):
    """Windows may expose the battery level on the HFP profile."""
    from winrt.windows.devices.enumeration import DeviceInformation as Info, DeviceInformationKind as Kind
    from winrt.system import unbox_guid

    value = windows_value([pod])
    address = pod.id.rsplit("-", 1)[-1].replace(":", "").upper()
    if value is not None or not re.fullmatch("[0-9A-F]{12}", address):
        return value
    prefix = f"BTHENUM\\DEV_{address}"
    roots = await Info.find_all_async(
        f'System.Devices.DeviceInstanceId:~<"{prefix}"', [CONTAINER, *BATTERY_KEYS], Kind.DEVICE)
    root = next((r for r in roots if r.id.upper().startswith(prefix + "\\")), None)
    if not root or root.properties.get(CONTAINER) is None:
        return None
    guid = "{" + str(unbox_guid(root.properties[CONTAINER])) + "}"
    if guid == "{00000000-0000-0000-0000-000000000000}":
        return None
    container = await Info.create_from_id_async(guid, BATTERY_KEYS, Kind.DEVICE_CONTAINER)
    candidates = [root, container] if container else [root]
    for kind in (Kind.DEVICE, Kind.DEVICE_INTERFACE):
        candidates.extend(await Info.find_all_async(f'{CONTAINER}:="{guid}"', BATTERY_KEYS, kind))
    return windows_value(candidates)


def radio_result(packets, connected_at, now):
    if not packets:
        return None
    reading = select_reading(packets)
    if not reading:
        return "multiple", None
    if reading.weakest is None and any(reading.active):
        # Windows may have a reading for an active earbud with no Bluetooth level.
        return None
    # Only earbud levels from the case-opening packet count toward listening time.
    if reading.weakest is None and reading.measured < connected_at and now - reading.measured >= 10:
        levels = [v for v in reading.levels[:2] if v is not None]
        if len(levels) == 2:
            return "opening", (min(levels), reading.measured)
        return None
    return "ble", reading


async def query(measure: bool, connected_at=0):
    """Check the connection and optionally run a full battery scan."""
    from winrt.windows.devices.bluetooth import BluetoothDevice, BluetoothConnectionStatus
    from winrt.windows.devices.enumeration import DeviceInformation
    from bleak import BleakScanner
    from bleak.exc import BleakError

    try:
        receiver.start()
    except (OSError, RuntimeError):
        receiver.stop()
    selector = BluetoothDevice.get_device_selector_from_connection_status(
        BluetoothConnectionStatus.CONNECTED)

    async def connected(previous_id):
        devices = await DeviceInformation.find_all_async(selector, BATTERY_KEYS)
        pods = [d for d in devices if "airpods pro" in d.name.casefold()]
        if not pods:
            if receiver.device_id is not None:
                receiver.clear()
            return "offline", None
        if len(pods) > 1:
            receiver.clear()
            return "multiple", None
        pod = pods[0]
        if previous_id is not None and previous_id != pod.id:
            receiver.clear()
            return "changed", None
        receiver.device_id = pod.id
        return "connected", pod

    now = time.time()
    packets = receiver.recent(now)
    state, pod = await connected(receiver.device_id)
    if pod is None:
        return state, None
    first = not connected_at
    if first and not measure:
        return "connected", None
    if first:
        connected_at = now
    recent = radio_result(packets, connected_at, now)
    if recent and recent[0] == "ble" and recent[1].weakest is not None:
        return recent
    if not measure:
        if recent and recent[0] != "opening":
            return recent
        level = windows_value([pod])
        if level is not None:
            return "windows", level
        if packets and not recent:
            return "silent", None
        return "connected", None

    def on_packet(device, advertisement):
        receiver.store(int(device.address.replace(":", ""), 16), advertisement.rssi,
                       advertisement.manufacturer_data.get(76, b""), time.time())

    try:
        async with BleakScanner(on_packet, scanning_mode="active"):
            for second in range(15):
                await asyncio.sleep(1)
                if second >= 3 and any(r.weakest is not None for r in receiver.recent(time.time()).values()):
                    break
    except (BleakError, OSError):
        # Try Windows device profiles even when the BLE scan fails.
        pass

    try:
        level = await asyncio.wait_for(windows_battery(pod), 4)
    except (OSError, ValueError, TypeError, TimeoutError):
        level = None
    state, current = await connected(pod.id)
    if current is None:
        return state, None
    now = time.time()
    recent = radio_result(receiver.recent(now), connected_at, now)
    if recent and recent[0] != "opening":
        return recent
    if level is not None:
        return "windows", level
    return recent if first and recent else ("silent", None)


@dataclass
class Estimate:
    full: int = 300
    thresholds: tuple[int, ...] = (30,)
    level: int | None = None
    source: str = ""
    starting: float = 0
    sample: float = 0
    warned: set[int] = field(default_factory=set)

    def set_level(self, level, source, now):
        # An unchanged battery step must not restart the estimate.
        if self.level != level or level is None:
            self.starting = now
            if level is None:
                self.warned.clear()
            elif self.level is not None and level > self.level:
                # Rearm each alert separately after a meaningful recharge.
                self.warned = {m for m in self.warned if level * self.full / 100 <= m + 10}
        self.level, self.source, self.sample = level, source, now

    def signal_lost(self, now):
        """Project from the last reading only during the same Windows connection."""
        if self.source not in ("ble", "windows"):
            return
        minutes = self.remaining(now)
        if minutes is None:
            self.set_level(None, "", now)
            return
        self.starting = now - (self.level * self.full / 100 - minutes) * 60
        self.source = "projection"

    def remaining(self, now):
        if self.level is None:
            return None
        live = self.source in ("ble", "windows")
        if live and now - self.sample > INTERVAL * 2 + 30:
            return None
        elapsed = max(0, now - self.starting) / 60
        if live:
            # Subtract at most one reported step between live readings.
            step = 10 if self.source == "ble" else 1
            elapsed = min(elapsed, step * self.full / 100)
        return max(0, self.level * self.full / 100 - elapsed)

    def needs_warning(self, now):
        remaining = self.remaining(now)
        if remaining is None:
            return False
        # A single coarse battery step may cross several thresholds at once.
        due = {m for m in self.thresholds if remaining <= m} - self.warned
        self.warned.update(due)
        return bool(due)
