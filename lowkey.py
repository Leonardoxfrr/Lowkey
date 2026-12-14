"""Lowkey for Windows. Launch Lowkey.exe or run Start.cmd from source."""
import asyncio
import math
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import (QPointF, QRectF, QSettings, QSize, Qt, QThreadPool, QTimer, Signal,
                            Slot)
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout,
                               QLabel, QListView, QMenu, QPushButton,
                               QSystemTrayIcon, QVBoxLayout, QWidget)

from airpods import Estimate, INTERVAL, query, receiver

TITLE = "Lowkey"
APP_ID = "Leonardoxfrr.Lowkey.AirPodsPro2"
PAUSE_SECONDS = 90
PARTS = ("Left", "Right", "Case")
CENTER = Qt.AlignmentFlag.AlignCenter
LIGHT = ("#f3f5f5", "#fdfefe", "#192321", "#50605d", "#dce3e1", "#087453")
DARK = ("#141718", "#202425", "#eff4f2", "#b4bfbc", "#383f3d", "#71dbb0")


def settings_path():
    if getattr(sys, "frozen", False):
        # A one-file executable unpacks into a temporary directory on each run.
        return Path(os.environ["LOCALAPPDATA"]) / TITLE / "settings.ini"
    return Path(__file__).with_name("settings.ini")


def clock(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def duration(minutes, *, rich=False):
    total = max(0, math.ceil(minutes))
    h, m = divmod(total, 60)
    parts = [(h, "hr")] if h else []
    if m or not h:
        parts.append((m, "min"))
    if rich:
        return " &nbsp;".join(
            f'<span style="font-size:48px">{number}</span> <span style="font-size:20px">{unit}</span>'
            for number, unit in parts)
    return " ".join(f"{number} {unit}" for number, unit in parts)


def glyph(painter, rect, size, character):
    font = QFont("Segoe Fluent Icons")
    font.setPixelSize(size)
    painter.setFont(font)
    painter.drawText(rect, CENTER, character)


def app_icon(color, character="\ue7f6"):
    pix = QPixmap(64 if character == "\ue7f6" else 84, 64)
    pix.fill(Qt.GlobalColor.transparent)
    with QPainter(pix) as p:
        p.setPen(QColor(color))
        glyph(p, QRectF(0, 0, 64, 64), 56, character)
    return QIcon(pix)


class TimeChoice(QComboBox):
    """Keep native keyboard controls and focus behavior."""
    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as p:
            p.setPen(self.palette().color(self.foregroundRole()))
            glyph(p, QRectF(self.width() - 32, 0, 20, self.height()), 14, "\ue70d")


class Meter(QWidget):
    """Each of the ten groups represents one Bluetooth battery step."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(136, 136)
        self.value = None
        self.low = False
        self.colors = LIGHT

    def paintEvent(self, event):
        _, _, ink, muted, line, accent = self.colors
        if self.low:
            accent = "#a74b13" if self.colors == LIGHT else "#ffbd80"
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(68, 68)
            for i in range(50):
                p.save()
                p.rotate(6 + (i // 5) * 36 + (i % 5) * 6)
                pen = QPen(QColor(accent if i * 2 < (self.value or 0) else line))
                pen.setWidthF(3.6)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(QPointF(0, -64), QPointF(0, -51))
                p.restore()
            p.resetTransform()
            if self.value is None:
                p.setPen(QColor(muted))
                glyph(p, self.rect(), 36, "\ue7f6")
            else:
                p.setPen(QColor(muted))
                glyph(p, QRectF(0, 38, 136, 24), 20, "\ue7f6")
                p.setPen(QColor(ink))
                font = QFont("Segoe UI Semibold")
                font.setPixelSize(24)
                p.setFont(font)
                p.drawText(QRectF(0, 60, 136, 36), CENTER, f"{self.value}%")


def label(text="", name=""):
    widget = QLabel(text)
    widget.setObjectName(name)
    return widget


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(12)
    for item in items:
        if item is None:
            layout.addStretch()
        elif isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    return layout


def column(*items):
    layout = QVBoxLayout()
    layout.setSpacing(4)
    for item in items:
        if isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    return layout


def divider():
    widget = QFrame()
    widget.setObjectName("divider")
    widget.setFixedHeight(1)
    return widget


class Window(QWidget):
    result = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.setObjectName("main")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedSize(512, 520)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, False)
        self.settings = QSettings(str(settings_path()), QSettings.Format.IniFormat)
        if self.settings.contains("initial_percent"):
            self.settings.remove("initial_percent")
            self.settings.sync()
        self.estimate = Estimate()
        self.status = "starting"
        self.reading = None
        self.connected = False
        self.connected_at = 0
        self.busy = False
        self.measuring = False
        self.scan_time = None
        self.next_scan = 0
        self.next_connection = 0
        self.last_tick = time.time()
        self.build()
        self.build_notice()
        self.apply_theme()
        self.configure()
        self.tray_setup()
        self.result.connect(self.received)
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.tick)
        QApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)

    def build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 20)
        layout.setSpacing(20)
        self.connection = label("", "sub")
        status = row(label("\ue702", "symbol"), self.connection, None)
        status.setSpacing(4)
        self.check = QPushButton("Check now")
        self.check.setObjectName("primary")
        self.check.setFixedSize(144, 40)
        QShortcut("F5", self, activated=self.check.click)
        self.check.setToolTip("Check battery level (F5)")
        self.check.clicked.connect(lambda: self.poll(True))
        layout.addLayout(row(column(label("AirPods Pro 2", "title"), status),
                             None, self.check))

        panel = QFrame()
        panel.setObjectName("panel")
        summary = QVBoxLayout(panel)
        summary.setContentsMargins(24, 16, 24, 20)
        summary.setSpacing(16)
        self.caption = label("Estimated listening time", "sub")
        self.headline = label("", "headline")
        self.headline.setFixedHeight(68)
        self.info = label("", "sub")
        self.info.setWordWrap(True)
        self.meter = Meter()
        time_block = column(self.caption, self.headline, self.info)
        time_block.setSpacing(0)
        time_block.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        main_row = row(time_block, self.meter)
        main_row.setStretch(0, 1)
        summary.addLayout(main_row)
        summary.addWidget(divider())

        self.detail = QWidget()
        self.values = [label("", "value") for _ in PARTS]
        details = QHBoxLayout(self.detail)
        details.setSpacing(20)
        details.setContentsMargins(0, 0, 0, 0)
        for name, value in zip(PARTS, self.values):
            details.addLayout(column(label(name, "sub"), value), 1)
        summary.addWidget(self.detail)
        layout.addWidget(panel)

        self.alert = TimeChoice()
        self.capacity = TimeChoice()
        for combo, name, key, values, default in (
            (self.alert, "Alert me at", "alert_minutes", [10, 15, 20, 30, 45, 60], 30),
            (self.capacity, "Full charge lasts", "full_charge_minutes", range(60, 481, 30), 300)
        ):
            combo.setAccessibleName(name)
            combo.setFixedHeight(40)
            combo.setView(QListView())
            combo.setMaxVisibleItems(8)
            combo.addItems([duration(value) for value in values])
            for i, value in enumerate(values):
                combo.setItemData(i, value)
            stored = self.settings.value(key, str(default))
            combo.setCurrentIndex(next((i for i, v in enumerate(values)
                                        if str(v) == str(stored)), values.index(default)))
            combo.currentIndexChanged.connect(self.configure)
        options = row(column(label("Alert me at", "sub"), self.alert),
                      column(label("Full charge lasts", "sub"), self.capacity))
        options.setSpacing(16)
        options.setStretch(0, 1)
        options.setStretch(1, 1)
        layout.addLayout(options)

        self.next_label = label("", "schedule")
        self.test = QPushButton("Test alert")
        self.test.setFixedHeight(36)
        self.test.clicked.connect(self.test_message)
        self.foot = label("Close to keep running in the system tray", "small")
        layout.addLayout(row(column(self.next_label, self.foot), None, self.test))

    def build_notice(self):
        flags = Qt.WindowType
        self.notice = QFrame(None, flags.Tool | flags.FramelessWindowHint |
                             flags.WindowStaysOnTopHint | flags.WindowDoesNotAcceptFocus)
        self.notice.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.notice.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.notice.setObjectName("notice")
        outer = QVBoxLayout(self.notice)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame()
        panel.setObjectName("panel")
        outer.addWidget(panel)
        self.notice_icon = label()
        self.notice_title = label("", "noticeTitle")
        self.notice_text = label("", "sub")
        self.notice_text.setFixedWidth(264)
        self.notice_text.setWordWrap(True)
        dismiss = QPushButton("OK")
        dismiss.setFixedSize(48, 36)
        dismiss.setAccessibleName("Dismiss alert")
        dismiss.clicked.connect(self.notice.hide)
        layout = row(self.notice_icon, column(self.notice_title, self.notice_text), dismiss)
        layout.setContentsMargins(20, 16, 16, 16)
        panel.setLayout(layout)
        self.notice_timer = QTimer(self.notice)
        self.notice_timer.setSingleShot(True)
        self.notice_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.notice_timer.timeout.connect(self.notice.hide)

    def apply_theme(self, scheme=None):
        if scheme is None:
            scheme = QApplication.styleHints().colorScheme()
        dark = scheme == Qt.ColorScheme.Dark
        colors = DARK if dark else LIGHT
        self.meter.colors = colors
        self.meter.update()
        bg, surface, ink, muted, line, accent = colors
        hover = "#303737" if dark else "#e5ebe9"
        self.setWindowIcon(app_icon(accent))
        self.setStyleSheet(f"""
            QWidget {{ color: {ink}; font: 14px "Segoe UI"; }}
            QWidget#main {{ background: {bg}; }}
            QFrame#panel {{ background: {surface}; border: 1px solid {line}; border-radius: 16px; }}
            QLabel#title {{ font: 22px "Segoe UI Semibold"; }}
            QLabel#value {{ font: 18px "Segoe UI Semibold"; min-height: 28px; }}
            QLabel#value[missing="true"] {{ color: {muted}; font: 14px "Segoe UI"; }}
            QLabel#noticeTitle {{ font: 16px "Segoe UI Semibold"; }}
            QLabel#schedule {{ font: 14px "Segoe UI Semibold"; }}
            QLabel#sub, QLabel#small {{ color: {muted}; font-size: 13px; }}
            QLabel#small {{ font-size: 12px; }}
            QLabel#symbol {{ color: {muted}; font: 14px "Segoe Fluent Icons"; }}
            QLabel#headline {{ font: 26px "Segoe UI Semibold"; }}
            QFrame#divider {{ background: {line}; }}
            QPushButton, QComboBox {{
                border: 1px solid {line}; border-radius: 10px; background: {surface};
                padding: 0 12px; font: 14px "Segoe UI Semibold";
            }}
            QComboBox {{ padding-right: 36px; }}
            QComboBox::drop-down {{ border: none; width: 36px; }}
            QComboBox::down-arrow {{ image: none; width: 0px; height: 0px; }}
            QComboBox QAbstractItemView, QMenu {{
                background: {surface}; selection-background-color: {accent};
                selection-color: {surface}; border: 1px solid {line}; padding: 4px;
            }}
            QListView::item, QMenu::item {{ height: 32px; padding: 0 12px; border-radius: 6px; }}
            QListView::item:selected, QMenu::item:selected {{ background: {accent}; color: {surface}; }}
            QPushButton:hover, QComboBox:hover {{ background: {hover}; border-color: {muted}; }}
            QPushButton#primary {{ background: {ink}; color: {surface}; border-color: {ink}; }}
            QPushButton#primary:hover {{ background: {accent}; border-color: {accent}; }}
            QPushButton:focus, QComboBox:focus {{ border: 2px solid {accent}; }}
            QPushButton#primary:focus {{ border: 2px solid {accent}; }}
            QPushButton:pressed, QPushButton#primary:pressed {{ background: {muted}; color: {surface}; }}
            QPushButton#primary:disabled {{ background: {hover}; color: {muted}; border-color: {line}; }}
        """)
        self.notice.setStyleSheet(self.styleSheet())
        self.notice_icon.setPixmap(self.windowIcon().pixmap(32, 32))
        self.check.setIcon(app_icon(surface, "\ue72c"))
        self.test.setIcon(app_icon(ink, "\uea8f"))
        for button in (self.check, self.test):
            button.setIconSize(QSize(24, 18))

    def tray_setup(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                light_taskbar = winreg.QueryValueEx(key, "SystemUsesLightTheme")[0]
        except OSError:
            light_taskbar = False
        self.tray = QSystemTrayIcon(app_icon(LIGHT[2] if light_taskbar else DARK[2]), self)
        menu = QMenu(self)
        menu.addAction("Open", self.reopen)
        menu.addAction("Check now", lambda: self.poll(True))
        menu.addSeparator()
        menu.addAction("Quit", QApplication.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_clicked)
        self.tray.setToolTip(TITLE)
        self.tray.show()
        if not self.tray.isSystemTrayAvailable():
            self.foot.setText("Closing this window quits Lowkey")

    def tray_clicked(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.reopen()

    def reopen(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.tick()

    def closeEvent(self, event):
        if self.tray.isSystemTrayAvailable():
            event.ignore()
            self.hide()
        else:
            QApplication.quit()

    def configure(self):
        self.estimate.full = self.capacity.currentData()
        self.estimate.threshold = self.alert.currentData()
        if hasattr(self, "tray"):
            self.settings.setValue("alert_minutes", self.estimate.threshold)
            self.settings.setValue("full_charge_minutes", self.estimate.full)
            self.settings.sync()
            self.refresh()

    def test_message(self):
        self.notify("Lowkey test alert",
                    f"Alert set for about {duration(self.estimate.threshold)} remaining")

    def notify(self, title, message):
        self.notice.setWindowTitle(title)
        self.notice_title.setText(title)
        self.notice_text.setText(message)
        self.notice.adjustSize()
        area = QApplication.primaryScreen().availableGeometry()
        self.notice.move(area.right() - self.notice.width() - 15,
                         area.bottom() - self.notice.height() - 15)
        self.notice.show()
        self.notice_timer.start(10_000)

    def tick(self):
        now = time.time()
        if not 0 <= now - self.last_tick <= PAUSE_SECONDS:
            self.scan_time = None
            self.clear()
            self.status = "starting"
            self.next_scan = self.next_connection = 0
        self.last_tick = now
        if not self.busy and (now >= self.next_connection or now >= self.next_scan):
            self.poll(now >= self.next_scan)
        self.refresh()

    def poll(self, measure):
        if self.busy:
            return
        self.busy = True
        self.measuring = measure
        self.scan_time = time.time()
        connected_at = self.connected_at
        self.check.setEnabled(False)
        self.check.setText("Checking…" if measure else "Check now")
        self.refresh()

        def run():
            try:
                status, data = asyncio.run(asyncio.wait_for(query(measure, connected_at), timeout=26))
            except Exception as exc:
                status, data = "error", f"{type(exc).__name__}  {exc}"
            self.result.emit(status, data)

        QThreadPool.globalInstance().start(run)

    def clear(self):
        self.reading = None
        receiver.clear()
        self.connected = False
        self.connected_at = 0
        self.estimate.set_level(None, "", time.time())

    @Slot(str, object)
    def received(self, status, data):
        now = time.time()
        self.busy = False
        self.check.setEnabled(True)
        self.check.setText("Check now")
        if self.scan_time is None or not 0 <= now - self.scan_time <= PAUSE_SECONDS or status == "changed":
            # Ignore results from before sleep or a device switch.
            self.clear()
            self.status = "starting"
            self.next_scan = self.next_connection = 0
            self.refresh()
            return
        self.next_connection = now + 30
        if status == "connected":
            if not self.connected:
                self.poll(True)
            else:
                self.refresh()
            return

        was_connected = self.connected
        self.status = status
        if self.measuring or not was_connected:
            self.next_scan = self.scan_time + INTERVAL
        if status in ("ble", "windows", "silent", "opening"):
            self.connected = True
            if not was_connected:
                self.connected_at = self.scan_time
        self.info.setToolTip(data if status == "error" else "")
        if status == "ble":
            self.reading = data
            self.estimate.set_level(data.weakest, status, data.measured or now)
        elif status == "opening":
            self.reading = None
            level, measured = data
            self.estimate.set_level(level, status, measured)
        elif status == "windows":
            self.reading = None
            self.estimate.set_level(data, status, now)
        elif status == "silent":
            self.estimate.signal_lost(now)
            self.reading = None
            if not was_connected and not self.isVisible():
                self.notify("No battery reading yet", "Open the case near your PC. Lowkey will keep checking.")
        elif status == "error":
            # A timeout does not confirm a disconnect. Keep the existing alert state.
            self.reading = None
            self.next_scan = self.next_connection
        elif status != "offline" or was_connected:
            self.clear()
        self.refresh()

    def refresh(self):
        now = time.time()
        est = self.estimate
        left = None if self.status == "error" else est.remaining(now)
        projection = est.source in ("opening", "projection")
        if self.status == "starting":
            state = "Checking connection"
        elif self.status == "error":
            state = "Bluetooth unavailable"
        elif self.connected:
            state = "Connected"
        elif self.status == "multiple":
            state = "Multiple devices"
        else:
            state = "Not connected"
        self.connection.setText(state)
        self.caption.setText("Estimated listening time" if left is not None else "Listening time")
        self.meter.value = None
        self.meter.low = left is not None and left <= est.threshold
        if left is not None:
            headline = duration(left) if left > 0 else "Battery almost empty"
            if projection:
                self.caption.setText("Projected listening time")
                self.meter.value = est.level
                hint = f"Last measured {est.level}% at {clock(est.sample)}"
            else:
                self.meter.value = est.level
                if est.source == "ble":
                    hint = f"Bluetooth · {clock(est.sample)}"
                else:
                    hint = f"Windows · {clock(est.sample)}"
        elif self.status == "ble" and self.reading and not any(self.reading.active):
            headline, hint = "In the case", "Alerts pause while charging"
        elif self.busy and self.measuring:
            headline, hint = "Checking…", "This may take a few seconds"
        else:
            headline, hint = {
                "offline": ("Waiting for AirPods", "Connect your AirPods to this PC"),
                "multiple": ("Multiple signals", "Keep only one pair near your PC"),
                "error": ("Check Bluetooth", "Check your connection and try again"),
                "silent": ("No battery data", "Open the case near your PC"),
            }.get(self.status, ("Waiting for data", "Open the case near your PC"))
        self.headline.setText(duration(left, rich=True) if left is not None and left > 0 else headline)
        self.headline.setAccessibleName(headline)
        self.info.setText(hint)
        self.meter.setToolTip("Bluetooth reports 10% steps. The active earbud with the lowest charge sets the estimate."
                              if est.source == "ble" else hint)
        self.meter.setAccessibleName("No reading" if self.meter.value is None
                                     else f"{self.meter.value} percent")
        self.meter.update()
        for i, (name, field) in enumerate(zip(PARTS, self.values)):
            value = self.reading.levels[i] if self.reading else None
            text = "No reading" if value is None else f"{value}%"
            if value is not None and self.reading.charging[i]:
                text += " charging"
            if field.property("missing") != (value is None):
                field.setProperty("missing", value is None)
                field.style().polish(field)
            field.setText(text if self.reading else "-")
            field.setAccessibleName(f"{name}, {text}")
        if self.measuring and self.busy:
            schedule = "Checking battery level"
        elif self.connected:
            schedule = f"Next check at {clock(self.next_scan)}"
        else:
            schedule = "Checking for AirPods automatically"
        self.next_label.setText(schedule)
        self.tray.setToolTip(f"{TITLE}\n{headline}\n{hint}")
        if left is not None and self.connected and not self.busy and est.needs_warning(now):
            message = f"About {duration(left)} of listening time left." if left > 0 else "Charge your AirPods now."
            if projection:
                message += f" Based on {est.level}% at {clock(est.sample)}."
            self.notify("AirPods battery low", message)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(TITLE)
    app.setQuitOnLastWindowClosed(False)
    socket = QLocalSocket()
    socket.connectToServer(APP_ID)
    if socket.waitForConnected(500):
        socket.disconnectFromServer()
        return 0
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(APP_ID):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.warning(None, TITLE, server.errorString())
        return 1
    window = Window()

    def show_existing():
        client = server.nextPendingConnection()
        if client:
            client.deleteLater()
        window.reopen()

    server.newConnection.connect(show_existing)
    if "--tray" not in sys.argv or not window.tray.isSystemTrayAvailable():
        window.show()
    window.timer.start()
    window.tick()
    result = app.exec()
    # Let Windows finish any pending Bluetooth scan.
    QThreadPool.globalInstance().waitForDone()
    receiver.stop()
    return result


if __name__ == "__main__":
    sys.exit(main())
