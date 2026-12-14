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
        path.write_text("[General]\ninitial_percent=100\nalert_minutes=30\nfull_charge_minutes=420\n")
        with patch.object(ui, "__file__", str(path)), patch.object(ui.Window, "tray_setup"):
            self.w = ui.Window()
        self.w.tray = Mock()
        self.w.notify = Mock()
        self.w.scan_time = time.time()
        self.w.measuring = True
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.notice.deleteLater)
        self.addCleanup(airpods.receiver.clear)

    def test_open_from_tray_and_after_close_or_minimize(self):
        w = self.w
        w.tick = Mock()
        with patch.object(ui.QSystemTrayIcon, "show"):
            w.tray_setup()
        menu = w.tray.contextMenu()
        action = menu.actions()[0]
        self.assertEqual(action.text(), "Open")
        self.assertFalse(w.isVisible())
        with patch.object(ui.QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
            for attempt in range(3):
                action.trigger()
                self.assertTrue(w.isVisible())
                self.assertFalse(w.isMinimized())
                if attempt == 0:
                    w.close()
                    self.assertFalse(w.isVisible())
                elif attempt == 1:
                    w.showMinimized()
            w.move(-10000, -10000)
            for reason in (ui.QSystemTrayIcon.ActivationReason.Trigger,
                           ui.QSystemTrayIcon.ActivationReason.DoubleClick):
                w.close()
                w.tray.activated.emit(reason)
                self.assertTrue(w.isVisible())
                self.assertIsNotNone(self.app.screenAt(w.frameGeometry().center()))
            position = w.pos()
            action.trigger()
            self.assertEqual(w.pos(), position)
        w.hide()

    def test_open_retries_only_if_windows_kept_the_window_hidden(self):
        from ctypes import windll
        w = self.w
        w.tick = Mock()
        with (patch.object(ui.QApplication, "platformName", return_value="windows"),
              patch.object(windll.user32, "IsWindowVisible", side_effect=[0, 1]),
              patch.object(w, "showNormal", wraps=w.showNormal) as show):
            w.reopen()
            self.assertEqual(show.call_count, 2)
            self.assertTrue(w.isVisible())
            w.reopen()
            self.assertEqual(show.call_count, 3)
        w.hide()

    def test_notice_in_tray_mode(self):
        w = self.w
        del w.notify
        w.received("windows", 10)
        self.app.processEvents()
        self.assertTrue(w.notice.isVisible())
        self.assertFalse(w.isVisible())
        self.assertIn("30 min", w.notice_text.text())
        self.assertEqual(w.notice_timer.interval(), 10_000)
        self.assertTrue(w.notice.windowFlags() & ui.Qt.WindowType.WindowDoesNotAcceptFocus)
        self.assertEqual(w.notice_title.text(), "AirPods battery low")
        w.notice.findChild(ui.QPushButton).click()
        self.assertFalse(w.notice.isVisible())

    def test_exe_settings_survive_relaunch(self):
        with (tempfile.TemporaryDirectory() as folder,
              patch.dict(os.environ, LOCALAPPDATA=folder),
              patch.object(ui.sys, "frozen", True, create=True),
              patch.object(ui.Window, "tray_setup")):
            for expected, source in [((30,), "auto"), ((30, 15, 5), "case"), ((), "case")]:
                w = ui.Window()
                w.tray = Mock()
                self.assertEqual(w.estimate.thresholds, expected)
                self.assertEqual(w.tray_choice.currentData(), source)
                w.tray_choice.setCurrentIndex(3)
                for a in w.alert_menu.actions():
                    a.setChecked(bool(source == "auto" and a.data() in (30, 15, 5)))
                w.notice.deleteLater()
                w.deleteLater()
            self.assertTrue((Path(folder) / "Lowkey" / "settings.ini").is_file())

    def test_old_settings_and_missing_value(self):
        w = self.w
        self.assertFalse(w.settings.contains("initial_percent"))
        self.assertFalse(w.settings.contains("full_charge_minutes"))
        self.assertEqual((w.estimate.thresholds, w.estimate.full), ((30,), 300))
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
        for action in w.alert_menu.actions():
            action.setChecked(action.data() == 20)
        self.assertEqual(w.estimate.thresholds, (20,))
        self.assertFalse(w.meter.low)
        self.assertEqual(int(w.settings.value("alert_minutes")), 20)
        with patch.object(w, "poll") as poll:
            QTest.keyClick(w, ui.Qt.Key.Key_F5)
            poll.assert_not_called()
        self.assertEqual([b.text() for b in w.findChildren(ui.QPushButton)], ["20 min"])
        w.hide()

    def test_select_multiple_alerts_without_closing_menu(self):
        from PySide6.QtTest import QTest
        w = self.w
        menu = w.alert_menu
        w.show()
        menu.popup(w.alert.mapToGlobal(w.alert.rect().bottomLeft()))
        self.app.processEvents()
        try:
            a = next(a for a in menu.actions() if a.data() == 15)
            QTest.mouseClick(menu, ui.Qt.MouseButton.LeftButton, pos=menu.actionGeometry(a).center())
            self.assertTrue(menu.isVisible())
            menu.setActiveAction(menu.actions()[-1])
            QTest.keyClick(menu, ui.Qt.Key.Key_Space)
            self.assertEqual(w.estimate.thresholds, (30, 15, 5))
            self.assertEqual(w.alert.text(), "30, 15, 5 min")
            QTest.keyClick(menu, ui.Qt.Key.Key_Escape)
            self.assertFalse(menu.isVisible())
        finally:
            menu.hide()
            w.hide()

    def test_tray_percentage_and_missing_sources(self):
        w = self.w
        w.received("ble", airpods.decode(frame(0x2A, 0x76)))
        self.assertEqual(w.tray_key[0], 60)
        tooltip = w.tray.setToolTip.call_args.args[0]
        for part in ("Left 60%", "Right 70%", "Case –", "3 hr"):
            self.assertIn(part, tooltip)
        w.tray.setIcon.reset_mock()
        w.refresh()
        w.tray.setIcon.assert_not_called()
        for i, value in [(2, 70), (1, 60), (3, None)]:
            w.tray_choice.setCurrentIndex(i)
            self.assertEqual(w.tray_key[0], value)
        w.received("ble", airpods.decode(frame(0x75, 0x76, 0x38)))
        self.assertEqual(w.tray_key[0], 80)
        self.assertIn("Case 80%", w.tray.setToolTip.call_args.args[0])
        w.received("windows", 72)
        self.assertIsNone(w.tray_key[0])
        w.tray_choice.setCurrentIndex(0)
        self.assertEqual(w.tray_key[0], 72)
        w.received("silent", None)
        self.assertIsNone(w.tray_key[0])
        self.assertIn("Last measured 72%", w.tray.setToolTip.call_args.args[0])
        w.received("offline", None)
        self.assertNotIn("72%", w.tray.setToolTip.call_args.args[0])
        w.received("windows", 0)
        self.assertEqual(w.tray_key[0], 0)

    def test_alert_changes_do_not_fire_when_time_has_passed(self):
        w = self.w
        w.received("windows", 10)
        w.alert_menu.actions()[0].trigger()
        w.refresh()
        self.assertEqual(w.notify.call_count, 1)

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
