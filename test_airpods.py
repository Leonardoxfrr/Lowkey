"""Run with python -m unittest. No Bluetooth access required."""
import unittest
from types import SimpleNamespace

from airpods import (BATTERY_KEYS, Estimate, INTERVAL, Receiver, decode, radio_result,
                     select_reading, windows_value)


def frame(status, buds, case=0x0F):
    return b"\x07\x19\x01\x24\x20" + bytes([status, buds, case]) + bytes(19)


class AirPodsTests(unittest.TestCase):
    def test_sides(self):
        left = decode(frame(0x2A, 0x45))
        right = decode(frame(0x0A, 0x54))
        self.assertEqual(left, right)
        self.assertEqual(left.levels, (50, 40, None))
        self.assertEqual(left.weakest, 40)

    def test_charge(self):
        # Left earbud in the case, right earbud active.
        pair = decode(frame(0x70, 0x81, 0x56))
        self.assertEqual(pair.levels, (10, 80, 60))
        self.assertEqual(pair.charging, (True, False, True))
        self.assertEqual(pair.weakest, 80)
        self.assertEqual(decode(frame(0x10, 0x18, 0x66)), pair)
        self.assertIsNone(decode(frame(0x75, 0x12, 0x38)).weakest)

    def test_missing_and_empty(self):
        self.assertEqual(decode(frame(0x02, 0xF0)).weakest, 0)
        self.assertEqual(decode(frame(0x02, 0x19)).weakest, 90)
        self.assertIsNone(decode(frame(0, 0xFF)))
        self.assertIsNone(decode(b"\x07\x19"))
        self.assertIsNone(decode(frame(0, 0x95).replace(b"\x24", b"\x27")))

    def test_conflicting_pairs(self):
        a, b = decode(frame(0x2A, 0x21)), decode(frame(0x2A, 0x89))
        self.assertIsNone(select_reading({1: a, 2: b}))
        radio = Receiver()
        for t, value in enumerate((0x44, 0x66, 0x55), 1):
            radio.store(t, -50, frame(0x2A, value), t)
        self.assertEqual(radio_result(radio.recent(3), 1, 3), ("multiple", None))

    def test_opening_before_audio_connection(self):
        radio = Receiver()
        radio.store(1, -48, frame(0x75, 0x98, 0x31), 10)
        # Both earbuds are in the case. The case itself has only 10 percent left.
        self.assertEqual(radio_result(radio.recent(12), 11, 12)[0], "ble")
        self.assertEqual(radio_result(radio.recent(32), 20, 32), ("opening", (80, 10)))
        self.assertEqual(radio_result(radio.recent(32), 5, 32)[0], "ble")
        self.assertIsNone(radio_result(radio.recent(71), 70, 71))

    def test_filter_and_newest_measurement(self):
        radio = Receiver()
        radio.store(1, -90, frame(0x2A, 0x85), 12)
        radio.store(2, -42, b"unrelated", 14)
        self.assertFalse(radio.recent(15))
        radio.store(3, -45, frame(0x75, 0x53, 0x31), 16)
        radio.store(4, -52, frame(0x2A, 0x53), 18)
        state, reading = radio_result(radio.recent(20), 19, 20)
        self.assertEqual((state, reading.weakest, reading.measured), ("ble", 30, 18))
        radio.store(5, -63, frame(0x2A, 0x88), 19)
        self.assertEqual(radio_result(radio.recent(22),19,22), ("multiple", None))
        radio.clear()
        self.assertFalse(radio.recent(23))

    def test_change_flag_tracks_earbuds_case_and_signal_gaps(self):
        radio = Receiver()
        radio.store(1, -95, frame(0x2A, 0x55), 1)
        radio.store(1, -50, b"unrelated", 2)
        self.assertFalse(radio.updated.is_set())
        for timestamp, status, buds, case in (
            (3, 0x2A, 0x55, 0x0F), (4, 0x2A, 0x54, 0x0F),
            (5, 0x75, 0x54, 0x38), (6, 0x75, 0x54, 0x39),
            (7, 0x75, 0x54, 0x19),
        ):
            radio.store(1, -50, frame(status, buds, case), timestamp)
            self.assertTrue(radio.updated.is_set())
            radio.recent(timestamp)
            self.assertFalse(radio.updated.is_set())
        radio.store(1, -60, frame(0x75, 0x54, 0x19), 8)
        radio.store(1, -55, frame(0x2A, 0x11), 4)
        self.assertFalse(radio.updated.is_set())
        self.assertEqual(radio.recent(8)[1].measured, 8)
        radio.store(1, -50, frame(0x75, 0x54, 0x19), 20)
        self.assertTrue(radio.updated.is_set())
        radio.clear()
        self.assertFalse(radio.updated.is_set())

    def test_windows_battery_fields(self):
        try:
            from winrt.system import box_uint8
        except ImportError:
            self.skipTest("Windows Runtime is not installed")
        for key in BATTERY_KEYS:
            empty = SimpleNamespace(properties={key: None})
            invalid = SimpleNamespace(properties={key: box_uint8(255)})
            self.assertIsNone(windows_value([empty, invalid]))
            for value in (0, 47, 100):
                pod = SimpleNamespace(properties={key: box_uint8(value)})
                self.assertEqual(windows_value([empty, invalid, pod]), value)

    def test_measured_start_and_silence(self):
        timer = Estimate()
        timer.signal_lost(100)
        self.assertIsNone(timer.remaining(100))
        timer.set_level(40, "opening", 100)
        self.assertEqual(timer.remaining(100 + 50 * 60), 70)
        timer.set_level(30, "ble", 3500)
        timer.signal_lost(4100)
        self.assertEqual(timer.source, "projection")
        self.assertEqual(timer.remaining(4100), 80)
        self.assertTrue(timer.needs_warning(7100))
        timer.signal_lost(7300)
        self.assertFalse(timer.needs_warning(7300))
        timer.set_level(None, "", 7500)
        self.assertIsNone(timer.remaining(7600))

    def test_return_after_signal_loss(self):
        estimate = Estimate()
        estimate.set_level(20, "ble", 0)
        estimate.signal_lost(615)
        estimate.set_level(20, "ble", 1200)
        self.assertEqual(estimate.remaining(1200), 40)
        self.assertTrue(estimate.needs_warning(1800))

    def test_alarm_once(self):
        self.assertEqual(INTERVAL, 10 * 60)
        timer = Estimate()
        self.assertIsNone(timer.remaining(0))
        timer.set_level(10, "ble", 0)
        self.assertEqual(timer.remaining(0), 30)
        self.assertTrue(timer.needs_warning(0))
        timer.set_level(10, "ble", INTERVAL)
        self.assertEqual(timer.remaining(INTERVAL), 20)
        self.assertFalse(timer.needs_warning(INTERVAL))
        timer.set_level(None, "", 700)
        self.assertFalse(timer.needs_warning(700))
        timer.set_level(0, "ble", 800)
        self.assertTrue(timer.needs_warning(800))

    def test_multiple_alerts_and_recharge(self):
        timer = Estimate(thresholds=(30, 15, 5))
        timer.set_level(10, "ble", 10)
        for seconds in (0, 900, 1500):
            now = seconds + 10
            timer.set_level(10, "ble", now)
            self.assertTrue(timer.needs_warning(now))
            self.assertFalse(timer.needs_warning(now + 1))
        self.assertEqual(timer.warned, {30, 15, 5})
        timer.set_level(50, "ble", 1800)
        self.assertFalse(timer.warned)
        timer.set_level(10, "ble", 2000)
        self.assertTrue(timer.needs_warning(2000))

    def test_skipped_levels_produce_one_alert_and_off_stays_quiet(self):
        timer = Estimate(thresholds=(60, 30, 15, 5))
        timer.set_level(2, "windows", 10)
        self.assertTrue(timer.needs_warning(10))
        self.assertEqual(timer.warned, {60, 30, 15})
        self.assertFalse(timer.needs_warning(11))
        timer.signal_lost(12)
        self.assertTrue(timer.needs_warning(311))
        timer.set_level(None, "", 400)
        self.assertFalse(timer.warned)
        timer.thresholds = ()
        timer.set_level(0, "ble", 401)
        self.assertFalse(timer.needs_warning(401))

    def test_no_assumption_without_measurement(self):
        timer = Estimate()
        for minutes in (0, 10, 270, 300, 360):
            timer.signal_lost(minutes * 60)
            self.assertIsNone(timer.remaining(minutes * 60))
            self.assertFalse(timer.needs_warning(minutes * 60))

    def test_opening_and_automatic_takeover(self):
        timer = Estimate(full=360)
        timer.set_level(50, "opening", 0)
        self.assertFalse(timer.needs_warning(149 * 60))
        self.assertTrue(timer.needs_warning(150 * 60))
        timer.set_level(60, "ble", 155 * 60)
        self.assertEqual(timer.remaining(155 * 60), 216)
        timer.set_level(10, "ble", 160 * 60)
        self.assertFalse(timer.needs_warning(160 * 60))
        self.assertTrue(timer.needs_warning(166 * 60))

    def test_stale_data(self):
        timer = Estimate()
        timer.set_level(10, "ble", 0)
        self.assertIsNone(timer.remaining(21 * 60))
        self.assertFalse(timer.needs_warning(21 * 60))
        timer.set_level(80, "ble", 1500)
        timer.set_level(80, "ble", 3600)
        self.assertEqual(timer.remaining(3600), 210)


if __name__ == "__main__":
    unittest.main()
