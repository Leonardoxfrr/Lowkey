"""Test the window and Windows queries without radio access or visible alerts."""
import asyncio
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import airpods
import lowkey as ui
from test_airpods import frame


class MonitorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "settings.ini"
        path.write_text("[General]\ninitial_percent=100\nalert_minutes=30\nfull_charge_minutes=300\n")
        with patch.object(ui, "__file__", str(path)), patch.object(ui.Window, "tray_setup"):
            self.w = ui.Window()
        self.w.tray = Mock()
        self.w.notify = Mock()
        self.w.scan_time = time.time()
        self.w.measuring = True
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.notice.deleteLater)
        self.addCleanup(airpods.receiver.clear)

    def test_notice_in_tray_mode(self):
        w = self.w
        del w.notify
        w.test.click()
        self.app.processEvents()
        self.assertTrue(w.notice.isVisible())
        self.assertFalse(w.isVisible())
        self.assertIn("30 min", w.notice_text.text())
        self.assertEqual(w.notice_timer.interval(), 10_000)
        self.assertTrue(w.notice.windowFlags() & ui.Qt.WindowType.WindowDoesNotAcceptFocus)
        w.received("windows", 10)
        self.assertEqual(w.notice_title.text(), "AirPods battery low")
        w.notice.findChild(ui.QPushButton).click()
        self.assertFalse(w.notice.isVisible())

    def test_exe_settings_survive_relaunch(self):
        with (tempfile.TemporaryDirectory() as folder,
              patch.dict(os.environ, LOCALAPPDATA=folder),
              patch.object(ui.sys, "frozen", True, create=True),
              patch.object(ui.Window, "tray_setup")):
            for expected in (30, 45):
                w = ui.Window()
                w.tray = Mock()
                self.assertEqual(w.estimate.threshold, expected)
                w.alert.setCurrentIndex(w.alert.findData(45))
                w.notice.deleteLater()
                w.deleteLater()
            self.assertTrue((Path(folder) / "Lowkey" / "settings.ini").is_file())

    def test_old_settings_and_missing_value(self):
        w = self.w
        self.assertFalse(w.settings.contains("initial_percent"))
        self.assertEqual((w.estimate.threshold, w.estimate.full), (30, 300))
        w.received("silent", None)
        self.assertEqual(w.notify.call_args.args[0], "No battery reading yet")
        w.received("ble", airpods.decode(frame(0x02, 0x1F)))
        self.assertNotEqual(w.headline.text(), "In the case")
        self.assertIsNone(w.estimate.level)
        self.assertEqual(w.notify.call_count, 1)

    def test_reading_display_and_keyboard(self):
        from PySide6.QtTest import QTest
        w = self.w
        w.show()
        self.app.processEvents()
        w.received("silent", None)
        height = w.height()
        self.assertIn("No reading", w.values[0].accessibleName())
        w.received("ble", airpods.decode(frame(0x2A, 0x76)))
        self.assertEqual(w.headline.accessibleName(), "3 hr")
        self.assertEqual(w.height(), height)
        self.assertEqual([v.text() for v in w.values], ["60%", "70%", "No reading"])
        self.assertFalse(w.meter.low)
        w.received("windows", 10)
        self.assertTrue(w.meter.low)
        self.assertEqual(w.headline.accessibleName(), "30 min")
        self.assertIn("No reading", w.values[0].accessibleName())
        w.alert.setFocus()
        QTest.keyClick(w.alert, ui.Qt.Key.Key_Up)
        self.assertEqual(w.estimate.threshold, 20)
        self.assertFalse(w.meter.low)
        self.assertEqual(int(w.settings.value("alert_minutes")), 20)
        with patch.object(w, "poll") as poll:
            QTest.keyClick(w, ui.Qt.Key.Key_F5)
            poll.assert_not_called()
        self.assertEqual([b.text() for b in w.findChildren(ui.QPushButton)], ["Test alert"])
        w.hide()

    def test_automatic_update_in_tray(self):
        w = self.w
        self.assertFalse(w.isVisible())
        self.assertLessEqual(w.timer.interval(), 1000)
        w.received("windows", 60)
        due = w.next_scan
        pod = SimpleNamespace(name="AirPods Pro", id="A", properties={})
        with (patch.object(airpods.receiver, "start"),
              patch("winrt.windows.devices.bluetooth.BluetoothDevice"),
              patch("winrt.windows.devices.enumeration.DeviceInformation") as info,
              patch("bleak.BleakScanner") as scanner,
              patch.object(ui.QThreadPool, "globalInstance") as pool):
            info.find_all_async = AsyncMock(return_value=[pod])
            pool.return_value.start.side_effect = lambda job: job()
            w.tick()
            pool.return_value.start.assert_not_called()
            for value in (0x55, 0x21):
                airpods.receiver.store(1, -48, frame(0x2A, value), time.time())
            w.timer.timeout.emit()
            self.assertEqual([v.text() for v in w.values], ["10%", "20%", "No reading"])
            self.assertEqual(w.headline.accessibleName(), "30 min")
            self.assertEqual(w.next_scan, due)
            w.notify.assert_called_once()
            airpods.receiver.store(1, -48, frame(0x2A, 0x21), time.time())
            w.tick()
            pool.return_value.start.assert_called_once()
            scanner.assert_not_called()
            info.find_all_async.return_value = []
            airpods.receiver.store(1, -48, frame(0x2A, 0x44), time.time())
            w.tick()
            self.assertFalse(w.connected)
            self.assertIsNone(w.estimate.level)
            self.assertFalse(airpods.receiver.updated.is_set())

    def test_pending_change_and_periodic_fallback(self):
        w = self.w
        w.received("windows", 70)
        w.busy = True
        airpods.receiver.store(1, -50, frame(0x2A, 0x76), time.time())
        with patch.object(w, "poll") as poll:
            w.tick()
            poll.assert_not_called()
            w.received("connected", None)
            w.tick()
            poll.assert_called_once_with(False)
            airpods.receiver.clear()
            w.next_scan = 0
            w.tick()
            self.assertEqual(poll.call_args.args, (True,))

    def test_retry_and_real_disconnect(self):
        w = self.w
        w.received("windows", 10)
        w.received("error", "TimeoutError")
        self.assertIsNone(w.meter.value)
        w.received("windows", 10)
        self.assertEqual(w.notify.call_count, 1)
        w.received("offline", None)
        w.received("windows", 10)
        self.assertEqual(w.notify.call_count, 2)

    def test_standby(self):
        w = self.w
        w.received("windows", 80)
        w.busy = True
        w.last_tick -= 150
        w.tick()
        w.received("windows", 10)
        self.assertFalse(w.connected)
        self.assertEqual(w.next_scan, 0)
        w.notify.assert_not_called()

    def test_windows_fallback_and_device_change(self):
        from winrt.system import box_uint8
        a = SimpleNamespace(name="AirPods Pro", id="A", properties={airpods.BATTERY_KEYS[0]: box_uint8(10)})
        b = SimpleNamespace(name="AirPods Pro", id="B", properties={})
        radio = airpods.receiver
        w = self.w
        w.received("windows", 20)
        radio.store(1, -50, frame(0x02, 0x1F), time.time())
        with (patch.object(radio, "start"), patch("bleak.BleakScanner"),
              patch("asyncio.sleep", new_callable=AsyncMock),
              patch("winrt.windows.devices.bluetooth.BluetoothDevice"),
              patch("winrt.windows.devices.enumeration.DeviceInformation") as info):
            info.find_all_async = AsyncMock(return_value=[a])
            for measure in (False, True):
                w.received(*asyncio.run(airpods.query(measure, w.connected_at)))
                self.assertEqual((w.status, w.estimate.level), ("windows", 10))
            self.assertEqual(w.notify.call_count, 1)
            info.find_all_async.return_value = [b]
            w.received(*asyncio.run(airpods.query(False, w.connected_at)))
            self.assertIsNone(w.estimate.level)
            self.assertFalse(radio.packets)
            self.assertFalse(w.estimate.warned)
            w.received(*asyncio.run(airpods.query(True, w.connected_at)))
            self.assertEqual((w.status, w.estimate.level), ("silent", None))
