"""Lowkey for Windows. Launch Lowkey.exe or run Start.cmd from source."""
import asyncio
import math
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import (QPointF, QRectF, QSettings, Qt, QThreadPool, QTimer, Signal,
                            Slot)
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout,
                               QLabel, QListView, QMenu, QPushButton,
                               QStyle, QStyleOptionButton, QSystemTrayIcon, QVBoxLayout, QWidget)

from airpods import Estimate, INTERVAL, query, receiver

TITLE = "Lowkey"
APP_ID = "Leonardoxfrr.Lowkey.AirPodsPro2"
PAUSE_SECONDS = 90
PARTS = ("Left", "Right", "Case")
ALERT_TIMES = (60, 45, 30, 20, 15, 10, 5)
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


def app_icon(color, level=None):
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    with QPainter(pix) as p:
        if level is None:
            p.setPen(QColor(color))
            glyph(p, QRectF(0, 0, 64, 64), 56, "\ue7f6")
        else:
            # Fit 0 through 100 into a Windows notification icon at any DPI.
            font = QFont("Segoe UI", 40, QFont.Weight.Bold)
            path = QPainterPath()
            path.addText(0, 0, font, str(level))
            box = path.boundingRect()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(32, 32)
            p.scale(min(60 / box.width(), 50 / box.height()), (42 if level == 100 else 50) / box.height())
            p.translate(-box.center())
            p.fillPath(path, QColor(color))
    return QIcon(pix)


class AlertMenu(QMenu):
    """Keep the menu open while selecting multiple times."""
    def mouseReleaseEvent(self, event):
        action = self.actionAt(event.position().toPoint())
        if action and event.button() == Qt.MouseButton.LeftButton:
            action.trigger()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and self.activeAction():
            self.activeAction().trigger()
            return
        super().keyPressEvent(event)


def chevron(widget):
    with QPainter(widget) as p:
        p.setPen(widget.palette().color(widget.foregroundRole()))
        glyph(p, QRectF(widget.width() - 32, 0, 20, widget.height()), 14, "\ue70d")


class TrayChoice(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        chevron(self)


class AlertChoice(QPushButton):
    def paintEvent(self, event):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        option.features &= ~QStyleOptionButton.ButtonFeature.HasMenu
        with QPainter(self) as p:
            self.style().drawControl(QStyle.ControlElement.CE_PushButton, option, p, self)
            p.setPen(self.palette().color(self.foregroundRole()))
            p.drawText(self.rect().adjusted(13, 0, -34, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())
        chevron(self)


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
        self.setFixedSize(512, 476)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, False)
        self.settings = QSettings(str(settings_path()), QSettings.Format.IniFormat)
        for key in ("initial_percent", "full_charge_minutes"):
            self.settings.remove(key)
        self.settings.sync()
        self.tray_key = None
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
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        QApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)

    def build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 20)
        layout.setSpacing(20)
        self.connection = label("", "sub")
        status = row(label("AirPods Pro 2", "title"), None, label("\ue702", "symbol"), self.connection)
        status.setSpacing(4)
        layout.addLayout(status)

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

        self.tray_choice = TrayChoice()
        self.tray_choice.setAccessibleName("Tray percentage")
        self.tray_choice.setFixedHeight(40)
        self.tray_choice.setView(QListView())
        for name, key in (("Lowest active earbud", "auto"), ("Left earbud", "left"),
                          ("Right earbud", "right"), ("Charging case", "case")):
            self.tray_choice.addItem(name, key)
        self.tray_choice.setCurrentIndex(max(0, self.tray_choice.findData(
            self.settings.value("tray_source", "auto"))))
        self.tray_choice.currentIndexChanged.connect(self.configure)

        self.alert = AlertChoice()
        self.alert.setFixedHeight(40)
        self.alert_menu = AlertMenu(self.alert)
        self.alert.setMenu(self.alert_menu)
        stored = str(self.settings.value("alert_minutes", "30")).split()
        chosen = [m for m in ALERT_TIMES if str(m) in stored]
        if not chosen and stored != ["off"]:
            chosen = [30]
        for minutes in ALERT_TIMES:
            action = self.alert_menu.addAction(f"{minutes} min")
            action.setData(minutes)
            action.setCheckable(True)
            action.setChecked(minutes in chosen)
            action.toggled.connect(self.configure)
        self.alert_menu.aboutToShow.connect(
            lambda: self.alert_menu.setFixedWidth(self.alert.width()))
        options = row(column(label("Tray percentage", "sub"), self.tray_choice),
                      column(label("Alert me at", "sub"), self.alert))
        options.setSpacing(16)
        options.setStretch(0, 1)
        options.setStretch(1, 1)
        layout.addLayout(options)

        self.next_label = label("", "schedule")
        self.foot = label("Close to keep running in the tray", "small")
        layout.addLayout(row(self.next_label, None, self.foot))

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
            QLabel#schedule {{ font: 12px "Segoe UI Semibold"; color: {muted}; }}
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
            QMenu::item:checked {{ color: {accent}; font-weight: 600; }}
            QListView::item:selected, QMenu::item:selected {{ background: {accent}; color: {surface}; }}
            QPushButton:hover, QComboBox:hover {{ background: {hover}; border-color: {muted}; }}
            QPushButton:focus, QComboBox:focus {{ border: 2px solid {accent}; }}
            QPushButton:pressed {{ background: {muted}; color: {surface}; }}
        """)
        self.notice.setStyleSheet(self.styleSheet())
        self.notice_icon.setPixmap(self.windowIcon().pixmap(32, 32))
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                light_taskbar = winreg.QueryValueEx(key, "SystemUsesLightTheme")[0]
        except OSError:
            light_taskbar = False
        self.tray_color = LIGHT[2] if light_taskbar else DARK[2]
        if hasattr(self, "tray"):
            self.refresh()

    def tray_setup(self):
        self.tray = QSystemTrayIcon(app_icon(self.tray_color), self)
        menu = QMenu(self)
        menu.addAction("Open", self.reopen)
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
        if QApplication.platformName() == "windows":
            # A hidden Windows launch can suppress the first show even though
            # Qt considers the window visible. Reset Qt's state before retrying.
            from ctypes import c_void_p, windll
            if not windll.user32.IsWindowVisible(c_void_p(int(self.winId()))):
                self.hide()
                self.showNormal()
        frame = self.frameGeometry()
        if QApplication.screenAt(frame.center()) is None:
            frame.moveCenter(QApplication.primaryScreen().availableGeometry().center())
            self.move(frame.topLeft())
        self.raise_()
        self.activateWindow()
        self.next_connection = 0
        self.tick()

    def closeEvent(self, event):
        if self.tray.isSystemTrayAvailable():
            event.ignore()
            self.hide()
        else:
            QApplication.quit()

    def configure(self):
        times = tuple(a.data() for a in self.alert_menu.actions() if a.isChecked())
        summary = ", ".join(map(str, times)) + " min" if times else "Off"
        self.alert.setText(summary if len(times) <= 4 else f"{len(times)} alerts")
        self.alert.setToolTip(f"Time remaining: {summary}\nCheck multiple times or clear all to turn off.")
        self.alert.setAccessibleName(f"Alert me at: {summary}")
        if hasattr(self, "tray"):
            remaining = self.estimate.remaining(time.time())
            if remaining is not None:
                # Choosing a time already passed must not trigger a retroactive alert.
                self.estimate.warned.update(m for m in times if m >= remaining
                                            and m not in self.estimate.thresholds)
            self.settings.setValue("alert_minutes", " ".join(map(str, times)) or "off")
            self.settings.setValue("tray_source", self.tray_choice.currentData())
            self.settings.sync()
        self.estimate.thresholds = times
        if hasattr(self, "tray"):
            self.refresh()

    def update_tray(self, headline, hint):
        index = self.tray_choice.currentIndex() - 1
        level = None
        if index < 0:
            if self.estimate.source in ("ble", "windows"):
                level = self.meter.value
        elif self.reading:
            level = self.reading.levels[index]
        key = (level, self.tray_color)
        if key != self.tray_key:
            self.tray_key = key
            self.tray.setIcon(app_icon(self.tray_color, level))
        title = TITLE if index < 0 else f"{TITLE} · {PARTS[index]}"
        if level is not None:
            title += f" · {level}%"
        lines = [title, headline, hint]
        if self.reading:
            parts = []
            for name, value, charging in zip(PARTS, self.reading.levels, self.reading.charging):
                text = "–" if value is None else f"{value}%" + ("+" if charging else "")
                parts.append(f"{name} {text}")
            lines.insert(1, "   ".join(parts))
        tooltip = "\n".join(lines)
        if self.tray.toolTip() != tooltip:
            self.tray.setToolTip(tooltip)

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
        # The one-second tick checks a memory flag, not the Bluetooth radio.
        if not self.busy and (receiver.updated.is_set() or now >= self.next_connection
                              or now >= self.next_scan):
            self.poll(now >= self.next_scan)
        else:
            self.refresh()

    def poll(self, measure):
        if self.busy:
            return
        self.busy = True
        self.measuring = measure
        self.scan_time = time.time()
        connected_at = self.connected_at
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
        self.meter.low = left is not None and any(left <= m for m in est.thresholds)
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
            schedule = "Updates automatically"
        else:
            schedule = "Checking for AirPods"
        self.next_label.setText(schedule)
        self.update_tray(headline, hint)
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
    window.timer.start()
    if "--tray" not in sys.argv or not window.tray.isSystemTrayAvailable():
        window.reopen()
    else:
        window.tick()
    result = app.exec()
    # Let Windows finish any pending Bluetooth scan.
    QThreadPool.globalInstance().waitForDone()
    receiver.stop()
    return result


if __name__ == "__main__":
    sys.exit(main())
