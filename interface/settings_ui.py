"""Desktop settings panel for Lia."""
import sys
import os
import math
import json
import shutil
import threading
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# Prefer native Wayland when available; otherwise Qt uses its XCB plugin for
# X11. The installer provides libxcb-cursor, required by Qt 6.5+ on X11.
if os.environ.get("WAYLAND_DISPLAY"):
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland")

from user_settings import initialize_settings, save_settings, TONES, ACCENT_COLORS
from personal_memory import records, memory_lock, write_records, SECRET
import oauth_connections as oauth

from PySide6.QtCore import Qt, QElapsedTimer, QRectF, QTimer, QProcess, QLocale, QLockFile, QThread
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QListWidget, QInputDialog, QFileDialog, QDialog, QPushButton, QScrollArea, QSlider,
    QStackedWidget, QTextEdit, QVBoxLayout, QWidget,
)


import desktop_lifecycle as lifecycle
from interface.startup_ui import KeyDialog, has_key, launch_from_menu, show_logs
from groq_key import load_key_optional, save_tavily_key


class ReactorLogo(QWidget):
    """Compact rendering of the background reactor: core, arcs and markers."""
    def __init__(self, size=112, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAccessibleName("Animated LIA reactor logo")
        self.accent = QColor("#67e8f9")
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.update)

    def showEvent(self, event):
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def setAccent(self, color):
        self.accent = QColor(color)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        painter.scale(self.width() / 320, self.height() / 320)
        t = self.clock.elapsed() / 1000
        base = 73.6
        def color(alpha):
            c = QColor(self.accent)
            c.setAlphaF(alpha)
            return c
        halo = QRadialGradient(0, 0, base * 1.9)
        halo.setColorAt(0, color(.55))
        halo.setColorAt(.45, color(.15))
        halo.setColorAt(1, color(0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(QRectF(-140, -140, 280, 280))
        core = QColor(min(255, self.accent.red() + 120),
                      min(255, self.accent.green() + 120),
                      min(255, self.accent.blue() + 120), 230)
        painter.setBrush(core)
        painter.drawEllipse(QRectF(-33, -33, 66, 66))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(color(.9), 3.2))
        painter.drawEllipse(QRectF(-base, -base, base * 2, base * 2))
        rot = t * .35
        painter.setPen(QPen(color(.85), 8, Qt.SolidLine, Qt.RoundCap))
        radius = base + 46
        for i in range(10):
            angle = rot + i * math.tau / 10
            painter.drawArc(QRectF(-radius, -radius, radius * 2, radius * 2),
                            int(-math.degrees(angle) * 16), int(-math.degrees(.42) * 16))
        painter.setPen(QPen(color(.45), 2.4))
        for i in range(36):
            angle = -rot * .4 + i * math.tau / 36
            r1, r2 = base + 87.4, base + 101.2
            # Scale the outer markers into the compact logo bounds.
            r1, r2 = r1 * .86, r2 * .86
            from PySide6.QtCore import QPointF
            painter.drawLine(QPointF(math.cos(angle) * r1, math.sin(angle) * r1),
                             QPointF(math.cos(angle) * r2, math.sin(angle) * r2))


class SettingsWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LIA · Settings")
        self.resize(1100, 760)
        self.setMinimumSize(900, 640)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(218)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(24, 32, 24, 24)
        self.logo_reactor = ReactorLogo(112)
        side.addWidget(self.logo_reactor, 0, Qt.AlignHCenter)
        logo = QLabel("LIA")
        logo.setAlignment(Qt.AlignCenter)
        logo.setObjectName("logo")
        side.addWidget(logo)
        side.addWidget(self.label("Your settings", "muted"))
        side.addSpacing(36)
        side.addWidget(self.label("PERSONALIZATION", "eyebrow"))
        self.pages = QStackedWidget()
        self.nav = QButtonGroup(self)
        for index, title in enumerate(["Identity", "Personality", "Memory", "Appearance", "Connections", "Startup"]):
            button = QPushButton(title)
            button.setCheckable(True)
            button.setObjectName("nav")
            self.nav.addButton(button, index)
            side.addWidget(button)
        self.nav.idClicked.connect(self.pages.setCurrentIndex)
        self.nav.button(0).setChecked(True)
        side.addStretch()
        side.addWidget(self.label("LOCAL SETTINGS", "eyebrow"))
        note = self.label("Settings are stored on this computer.", "muted")
        side.addWidget(note)
        layout.addWidget(sidebar)
        center = QWidget()
        content = QVBoxLayout(center)
        content.setContentsMargins(32, 28, 32, 20)
        content.addWidget(self.label("LIA SETTINGS", "eyebrow"))
        content.addWidget(self.pages, 1)
        self.status = self.label("Save to apply your changes.", "muted")
        footer = QHBoxLayout()
        reset = QPushButton("Reload saved settings")
        reset.clicked.connect(self.load_saved)
        footer.addWidget(reset)
        footer.addStretch()
        close = QPushButton("Save settings")
        close.setObjectName("primary")
        close.clicked.connect(self.save)
        footer.addWidget(close)
        content.addWidget(self.status)
        content.addLayout(footer)
        layout.addWidget(center, 1)
        self.identity()
        self.personality()
        self.memory()
        self.appearance()
        self.oauth_executor = ThreadPoolExecutor(max_workers=1)
        self.oauth_job = None
        self.oauth_timer = QTimer(self, interval=150)
        self.oauth_timer.timeout.connect(self.oauth_complete)
        self.connections()
        self.startup()
        self.load_saved()
        self.update_preview()

    @staticmethod
    def label(text, kind=""):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setObjectName(kind)
        return label

    def page(self, title, subtitle):
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 18, 8, 20)
        col.setSpacing(16)
        col.addWidget(self.label(title, "title"))
        col.addWidget(self.label(subtitle, "muted"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(body)
        self.pages.addWidget(scroll)
        return col

    def card(self, parent, title, description=""):
        frame = QFrame()
        frame.setObjectName("card")
        col = QVBoxLayout(frame)
        col.setContentsMargins(20, 18, 20, 18)
        col.setSpacing(12)
        col.addWidget(self.label(title, "heading"))
        if description:
            col.addWidget(self.label(description, "muted"))
        parent.addWidget(frame)
        return col

    def field(self, parent, title, placeholder):
        parent.addWidget(self.label(title))
        field = QLineEdit()
        field.setPlaceholderText(placeholder)
        field.textChanged.connect(self.update_preview)
        parent.addWidget(field)
        return field

    def identity(self):
        col = self.page("Identity", "Choose your assistant's name and how it addresses you.")
        fields = self.card(col, "Assistant identity")
        self.agent = self.field(fields, "Assistant name", "Lia")
        fields = self.card(col, "How should Lia address you?", "Enter a name, nickname, or title.")
        self.user = self.field(fields, "Your name or nickname", "e.g. Alex")
        self.address = self.field(fields, "Preferred form of address", "e.g. boss or sir")
        preview = self.card(col, "CONVERSATION PREVIEW")
        self.preview = self.label("", "preview")
        self.preview.setTextFormat(Qt.PlainText)
        preview.addWidget(self.preview)
        col.addStretch()

    def personality(self):
        col = self.page("Personality", "Adjust how Lia responds and add your own style preferences.")
        card = self.card(col, "Conversation tone")
        self.tone = QComboBox()
        self.tone.addItems(TONES)
        self.tone.currentTextChanged.connect(self.update_preview)
        card.addWidget(self.tone)
        self.sliders = []
        for title, left, right in [("Detail", "Brief answers", "Detailed answers"), ("Humor", "More serious", "More playful"), ("Initiative", "Wait for requests", "Suggest next steps")]:
            card.addWidget(self.label(title))
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, 100)
            slider.setValue(50)
            card.addWidget(slider)
            ends = QHBoxLayout()
            ends.addWidget(self.label(left, "muted"))
            ends.addStretch()
            ends.addWidget(self.label(right, "muted"))
            card.addLayout(ends)
            self.sliders.append(slider)
        custom = self.card(col, "Additional preferences", "Describe how you would like Lia to respond.")
        self.instructions = QTextEdit()
        self.instructions.setPlaceholderText("e.g. Explain with practical examples and keep answers brief.")
        self.instructions.setMaximumHeight(100)
        custom.addWidget(self.instructions)
        col.addStretch()

    def memory(self):
        col = self.page("Memory", "Choose when Lia saves memories and manage existing entries.")
        card = self.card(col, "When to save memories")
        self.memory_mode = QComboBox()
        self.memory_mode.addItems(["Save relevant information automatically", "Ask before saving", "Save only when I ask"])
        card.addWidget(self.memory_mode)
        card.addWidget(self.label("Lia looks for lasting information about you.", "muted"))
        saved = self.card(col, "Saved memories", "Edits and deletions take effect immediately.")
        self.memory_list = QListWidget()
        self.memory_list.setMinimumHeight(160)
        saved.addWidget(self.memory_list)
        row = QHBoxLayout()
        for text, action in [("Refresh list", self.refresh_memories), ("Edit selected", self.edit_memory), ("Delete selected", self.delete_memory)]:
            button = QPushButton(text)
            button.clicked.connect(action)
            row.addWidget(button)
        saved.addLayout(row)
        col.addStretch()

    def refresh_memories(self):
        self.memory_list.clear()
        try:
            self.loaded_memories = records()
            for item in self.loaded_memories:
                self.memory_list.addItem(f'{item["category"]} · {item["fato"]}')
        except (OSError, ValueError) as error:
            self.loaded_memories = []
            self.status.setText("Could not read memories: " + str(error))

    def change_memory(self, delete=False):
        index = self.memory_list.currentRow()
        if index < 0:
            self.status.setText("Select a memory first.")
            return
        original = self.loaded_memories[index]
        value = None
        if delete:
            if QMessageBox.question(self, "Delete memory", "Delete the selected memory?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        else:
            value, ok = QInputDialog.getMultiLineText(self, "Edit memory", "New value for " + original["category"], original["fato"])
            if not ok:
                return
            value = value.strip()
            if not value or len(value) > 2000 or SECRET.search(value):
                QMessageBox.warning(self, "Invalid value", "Enter up to 2,000 characters and omit credentials.")
                return
        try:
            with memory_lock():
                items = records()
                if original not in items:
                    raise ValueError("This memory changed while you were editing it. Refresh the list.")
                if delete:
                    items.remove(original)
                else:
                    items[items.index(original)] = dict(original, fato=value, source="corrected", data=date.today().isoformat(), topics=[])
                write_records(items)
            self.status.setText("Memory deleted." if delete else "Memory updated.")
            self.refresh_memories()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not update memory", str(error))

    def edit_memory(self):
        self.change_memory()

    def delete_memory(self):
        self.change_memory(delete=True)

    def appearance(self):
        col = self.page("Appearance", "Choose an accent color for Lia.")
        card = self.card(col, "Accent color")
        row = QHBoxLayout()
        self.colors = QButtonGroup(self)
        for i, (name, color) in enumerate(zip(("Cyan", "Lilac", "Green"), ACCENT_COLORS)):
            button = QPushButton(name)
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, c=color: self.set_accent(c))
            self.colors.addButton(button, i)
            row.addWidget(button)
        self.colors.button(0).setChecked(True)
        card.addLayout(row)
        self.orb = ReactorLogo(180)
        card.addWidget(self.orb, 0, Qt.AlignHCenter)
        card.addWidget(self.label("Preview the accent above. Save to apply it to the desktop reactor and pop-up on your next interaction.", "muted"))
        card = self.card(col, "Desktop reactor")
        card.addWidget(self.label("Desktop reactor on the HDMI display", "preview"))
        card.addWidget(self.label("Lia uses the pop-up when the desktop reactor is covered.", "muted"))
        col.addStretch()

    def connections(self):
        col = self.page("Connections", "Check which services Lia can access.")
        overview = self.card(col, "Service access", "External accounts require provider setup and authorization. Google data is fetched only when Lia answers a matching request.")
        overview.addWidget(self.label("Google content used in an answer is sent to Groq for response generation. Lia reads Gmail bodies, Classroom posts and assignments, and supported text files from Drive. Email text drafted by Lia is sent to Groq and Gmail only after you confirm the recipient and complete message.", "muted"))
        filters = QHBoxLayout()
        self.service_search = QLineEdit()
        self.service_search.setPlaceholderText("Search services…")
        self.service_category = QComboBox()
        self.service_category.addItems(["All", "Calendars and alarms", "Email", "Education", "Files"])
        filters.addWidget(self.service_search, 1)
        filters.addWidget(self.service_category)
        col.addLayout(filters)
        self.service_cards = []
        self.oauth_labels = {}
        services = [
            ("System Calendar", "Calendars and alarms", "Local integration · KDE", "View events from local calendars and accounts configured in KDE.", "Lia reads calendars through Akonadi and konsolekalendar.", "View upcoming events"),
            ("Google Calendar", "Calendars and alarms", "Authorization required", "Authorize read access to calendar events.", "Lia can read upcoming events from the primary calendar on demand.", "Connection details"),
            ("System Alarms", "Calendars and alarms", "Compatibility check", "Check for supported alarm apps on this computer.", "Alarm support depends on the desktop application.", "Check compatibility"),
            ("Gmail", "Email", "Authorization required", "Authorize Gmail reading and sending.", "Lia can read full message text. Each outgoing email requires confirmation of the recipient and full message.", "Connection details"),
            ("Outlook", "Email", "Authorization required", "Authorize access to basic mailbox information.", "Work and school accounts may require administrator approval.", "Connection details"),
            ("Outlook Calendar", "Calendars and alarms", "Authorization required", "Authorize access to basic calendar event information.", "Work and school accounts may require administrator approval.", "Connection details"),
            ("Google Classroom", "Education", "Depends on school policy", "Authorize read access to your classes.", "Lia can read course descriptions, assignments, announcements, and supported linked Drive documents. Access depends on your role, permissions, and school policy.", "Connection details"),
            ("Google Drive", "Files", "Authorization required", "Authorize read access to Google Drive.", "Lia can read Google Docs, Sheets, and text-file contents. Binary formats such as PDFs are not text-extracted.", "Connection details"),
            ("OneDrive", "Files", "Authorization required", "Find and open authorized files in your Microsoft account.", "OneDrive uses Microsoft Graph. Access depends on your account and organization policy.", "Connection details"),
        ]
        for name, category, state, description, detail, action in services:
            frame = QFrame()
            frame.setObjectName("card")
            box = QVBoxLayout(frame)
            box.setContentsMargins(20, 18, 20, 18)
            box.setSpacing(10)
            header = QHBoxLayout()
            header.addWidget(self.label(name, "heading"), 1)
            header.addWidget(self.label(category.upper(), "eyebrow"))
            box.addLayout(header)
            box.addWidget(self.label(description, "muted"))
            row = QHBoxLayout()
            status = self.label(state, "muted")
            row.addWidget(status, 1)
            if name in oauth.SERVICES:
                self.oauth_labels[name] = status
                action = "Manage connection"
            button = QPushButton(action)
            button.clicked.connect(lambda checked=False, n=name, d=description, info=detail: self.service_details(n, d, info))
            row.addWidget(button)
            box.addLayout(row)
            col.addWidget(frame)
            self.service_cards.append((frame, name, category))
        self.no_services = self.label("No services found. Try another name or category.", "muted")
        self.no_services.hide()
        col.addWidget(self.no_services)
        self.refresh_oauth_status()
        self.service_search.textChanged.connect(self.filter_services)
        self.service_category.currentTextChanged.connect(self.filter_services)
        col.addStretch()

    def filter_services(self):
        query = self.service_search.text().strip().casefold()
        category = self.service_category.currentText()
        count = 0
        for frame, name, group in self.service_cards:
            visible = query in name.casefold() and (category == "All" or category == group)
            frame.setVisible(visible)
            count += visible
        self.no_services.setVisible(count == 0)

    def service_details(self, name, description, detail):
        if name == "System Calendar":
            self.check_calendar()
            return
        if name == "System Alarms":
            installed = [tool for tool in ("kalarm", "kclock") if shutil.which(tool)]
            QMessageBox.information(self, name, "Apps found: " + (", ".join(installed) or "no compatible apps found") + "\nLia's reminders work separately. Desktop alarm control is pending.")
            return
        self.manage_oauth(name, detail)

    def refresh_oauth_status(self):
        for name, label in self.oauth_labels.items():
            try:
                label.setText(oauth.status(oauth.SERVICES[name]))
            except oauth.ConnectionError:
                label.setText("Local configuration unavailable")

    def manage_oauth(self, name, detail):
        if self.oauth_job is not None:
            self.status.setText("A connection is already in progress.")
            return
        service = oauth.SERVICES[name]
        dialog = QDialog(self)
        dialog.setWindowTitle(name)
        content = QVBoxLayout(dialog)
        content.addWidget(self.label(detail))
        provider = "Google" if service.provider == "google" else "Microsoft"
        if service.provider == "google":
            setup = ('<a href="https://console.cloud.google.com/auth/clients">Google Cloud OAuth clients</a>'
                     '<br>Create a Desktop app client, enable this service’s API, and import the downloaded JSON.')
        else:
            setup = ('<a href="https://entra.microsoft.com/">Microsoft Entra app registrations</a>'
                     '<br>Register a public desktop app with a <b>http://localhost</b> redirect and the delegated permission for this service.')
        setup_note = self.label(setup)
        setup_note.setOpenExternalLinks(True)
        content.addWidget(setup_note)
        status = self.label("")
        content.addWidget(status)
        buttons = QHBoxLayout()
        configure = QPushButton("Import Desktop client JSON" if service.provider == "google" else "Set Application (client) ID")
        connect = QPushButton("Connect")
        verify = QPushButton("Test access")
        forget = QPushButton("Remove local access")
        for button in (configure, connect, verify, forget):
            buttons.addWidget(button)
        content.addLayout(buttons)

        def update():
            try:
                state = oauth.status(service)
            except oauth.ConnectionError as error:
                state = "Local configuration unavailable"
                status.setText(str(error))
            else:
                status.setText(state)
            connect.setEnabled(state in {"Not connected", "Authorized locally"})
            verify.setEnabled(state == "Authorized locally")
            forget.setEnabled(state == "Authorized locally")

        def configure_client():
            try:
                if service.provider == "google":
                    file, _ = QFileDialog.getOpenFileName(dialog, "Import Google Desktop OAuth client", "", "JSON files (*.json)")
                    if not file:
                        return
                    oauth.configure_google(json.loads(Path(file).read_text(encoding="utf-8")))
                else:
                    client_id, ok = QInputDialog.getText(dialog, provider, "Application (client) ID")
                    if not ok:
                        return
                    oauth.configure_microsoft(client_id)
            except (OSError, ValueError, oauth.ConnectionError) as error:
                message = str(error) if isinstance(error, oauth.ConnectionError) else "Could not read this client JSON."
                QMessageBox.warning(dialog, "OAuth app setup", message)
            update()
            self.refresh_oauth_status()

        def remove_local():
            answer = QMessageBox.question(dialog, "Remove local access", "Remove this service’s saved authorization from Lia? You can also revoke consent in your provider’s account settings.")
            if answer != QMessageBox.Yes:
                return
            try:
                oauth.forget(service)
            except oauth.ConnectionError as error:
                QMessageBox.warning(dialog, "Remove local access", str(error))
            update()
            self.refresh_oauth_status()

        def start(authorize):
            dialog.accept()
            self.start_oauth(name, service, authorize)

        configure.clicked.connect(configure_client)
        connect.clicked.connect(lambda: start(True))
        verify.clicked.connect(lambda: start(False))
        forget.clicked.connect(remove_local)
        update()
        dialog.exec()

    def start_oauth(self, name, service, authorize):
        cancelled = threading.Event()
        self.oauth_cancel = cancelled
        progress = QMessageBox(self)
        progress.setWindowTitle(name)
        progress.setText("Complete sign-in in your browser." if authorize else "Checking access with the provider…")
        progress.setStandardButtons(QMessageBox.Cancel)
        progress.rejected.connect(cancelled.set)
        self.oauth_progress = progress

        def open_browser(url):
            if not webbrowser.open(url):
                raise oauth.ConnectionError("Could not open the system browser.")

        if authorize:
            job = self.oauth_executor.submit(oauth.connect, service, open_browser, cancelled)
        else:
            job = self.oauth_executor.submit(oauth.verify, service)
        self.oauth_job = (name, job)
        progress.show()
        self.oauth_timer.start()

    def oauth_complete(self):
        name, job = self.oauth_job
        if not job.done():
            return
        self.oauth_timer.stop()
        self.oauth_job = None
        cancelled = self.oauth_cancel.is_set()
        self.oauth_progress.accept()
        self.oauth_progress.deleteLater()
        self.refresh_oauth_status()
        if cancelled:
            self.status.setText("Connection dialog closed.")
            return
        try:
            job.result()
        except oauth.ConnectionError as error:
            self.status.setText(name + ": " + str(error))
            QMessageBox.warning(self, name, str(error))
        except Exception:
            self.status.setText(name + ": Unexpected connection error.")
            QMessageBox.warning(self, name, "Unexpected connection error. Try again.")
        else:
            self.status.setText(name + ": Access verified.")
            QMessageBox.information(self, name, "Access verified with the provider.")

    def closeEvent(self, event):
        if self.oauth_job is not None:
            self.oauth_cancel.set()
        self.oauth_executor.shutdown(wait=False, cancel_futures=True)
        super().closeEvent(event)

    def check_calendar(self):
        if hasattr(self, "calendar_process") and self.calendar_process.state() != QProcess.NotRunning:
            return
        self.status.setText("Checking the system calendar…")
        if hasattr(self, "calendar_process"):
            self.calendar_process.deleteLater()
        self.calendar_process = QProcess(self)
        self.calendar_process.setWorkingDirectory(str(Path(__file__).resolve().parent.parent))
        self.calendar_process.finished.connect(self.calendar_result)
        self.calendar_process.errorOccurred.connect(lambda _: self.status.setText("Could not start the calendar query."))
        self.calendar_process.start(sys.executable, ["-c", "import json; from calendar_tools import tool_query_calendars; print(json.dumps(tool_query_calendars(7)))"])

    def calendar_result(self):
        try:
            result = json.loads(bytes(self.calendar_process.readAllStandardOutput()).decode())
            text = result.get("events") if result.get("success") else result.get("error", "Could not read the calendar.")
            self.status.setText("Calendar query complete." if result.get("success") else "Calendar query failed.")
            QMessageBox.information(self, "System Calendar · next 7 days", str(text))
        except (ValueError, UnicodeError):
            self.status.setText("The calendar returned an invalid response.")

    def startup(self):
        col = self.page("Startup", "Start or stop LIA and choose what happens when you sign in.")
        runtime = self.card(col, "LIA status")
        self.runtime_state = self.label("Checking status…", "heading")
        self.runtime_detail = self.label("", "muted")
        runtime.addWidget(self.runtime_state)
        runtime.addWidget(self.runtime_detail)
        controls = QHBoxLayout()
        self.start_button = QPushButton("Start LIA")
        self.stop_button = QPushButton("Stop LIA")
        logs_button = QPushButton("View logs")
        self.start_button.clicked.connect(self.start_lia)
        self.stop_button.clicked.connect(lambda: self.run_lifecycle(lifecycle.stop))
        logs_button.clicked.connect(lambda: self.run_lifecycle(lambda: show_logs(self)))
        for button in (self.start_button, self.stop_button, logs_button):
            controls.addWidget(button)
        controls.addStretch()
        runtime.addLayout(controls)

        login = self.card(col, "Sign-in")
        self.start_on_login = QCheckBox("Start LIA when I sign in")
        self.start_on_login.setChecked(lifecycle.autostart_enabled())
        self.start_on_login.toggled.connect(self.change_autostart)
        login.addWidget(self.start_on_login)
        login.addWidget(self.label("This applies the next time you sign in.", "muted"))

        account = self.card(col, "Groq API key")
        self.key_status = self.label("", "muted")
        account.addWidget(self.key_status)
        key_button = QPushButton("Configure API key")
        key_button.clicked.connect(self.configure_key)
        account.addWidget(key_button)

        tavily = self.card(col, "Tavily search API key")
        self.tavily_key_status = self.label("", "muted")
        tavily.addWidget(self.tavily_key_status)
        tavily_button = QPushButton("Configure Tavily key")
        tavily_button.clicked.connect(self.configure_tavily_key)
        tavily.addWidget(tavily_button)
        col.addStretch()
        self.update_key_status()
        self.update_tavily_key_status()
        self.refresh_startup()
        self.startup_timer = QTimer(self, interval=1200)
        self.startup_timer.timeout.connect(self.refresh_startup)

        def page_changed(index):
            if index == 5:
                self.refresh_startup()
                self.startup_timer.start()
            else:
                self.startup_timer.stop()

        self.pages.currentChanged.connect(page_changed)

    def run_lifecycle(self, action):
        try:
            action()
        except (OSError, RuntimeError, ValueError) as error:
            QMessageBox.warning(self, "LIA startup", str(error))
        self.refresh_startup()

    def update_key_status(self):
        self.key_status.setText("A key is configured." if has_key() else "Add your API key before starting LIA.")

    def configure_key(self):
        dialog = KeyDialog(self)
        accepted = bool(dialog.exec())
        dialog.deleteLater()
        self.update_key_status()
        if accepted:
            self.status.setText("Key saved. LIA will use it the next time it starts.")
        return accepted

    def update_tavily_key_status(self):
        configured = bool(load_key_optional("TAVILY_API_KEY"))
        self.tavily_key_status.setText(
            "A key is configured." if configured
            else "Add a key to enable web search."
        )

    def configure_tavily_key(self):
        value, accepted = QInputDialog.getText(
            self,
            "Tavily search API key",
            "Paste your Tavily API key:",
            QLineEdit.EchoMode.Password,
        )
        if not accepted:
            return False
        try:
            save_tavily_key(value.strip())
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Tavily API key", str(error))
            return False
        self.update_tavily_key_status()
        self.status.setText("Tavily key saved. Web search is ready.")
        return True

    def start_lia(self):
        if has_key() or self.configure_key():
            self.run_lifecycle(lifecycle.start)

    def change_autostart(self, enabled):
        self.run_lifecycle(lambda: lifecycle.set_autostart(enabled))
        self.start_on_login.blockSignals(True)
        self.start_on_login.setChecked(lifecycle.autostart_enabled())
        self.start_on_login.blockSignals(False)

    def refresh_startup(self):
        try:
            state, detail, _ = lifecycle.status()
        except (OSError, RuntimeError):
            state, detail = "Unavailable", "Could not reach the user service manager."
        self.runtime_state.setText(state)
        self.runtime_detail.setText(detail)
        self.start_button.setText("Try again" if state == "Error" else "Start LIA")
        self.start_button.setEnabled(state in {"Stopped", "Error"})
        self.stop_button.setEnabled(state in {"Starting", "Listening", "Running"})

    def load_saved(self):
        try:
            settings = initialize_settings()
            self.agent.setText(settings.get("agent_name", "Lia"))
            self.user.setText(settings["name"])
            self.address.setText(settings["form_of_address"])
            self.tone.setCurrentText(settings["tone"])
            self.instructions.setPlainText(settings["personality_notes"])
            for slider, key in zip(self.sliders, ("detail_level", "humor_level", "initiative_level")):
                slider.setValue(int(settings[key]))
            self.memory_mode.setCurrentIndex({"auto": 0, "ask": 1, "manual": 2}.get(settings["memory_mode"], 0))
            color = settings["accent_color"]
            self.colors.button(ACCENT_COLORS.index(color) if color in ACCENT_COLORS else 0).click()
            self.refresh_memories()
            self.status.setText("Settings loaded.")
        except (OSError, ValueError, KeyError) as error:
            QMessageBox.warning(self, "Could not load settings", str(error))

    def save(self):
        changes = dict(agent_name=self.agent.text(), name=self.user.text(), form_of_address=self.address.text(),
                       tone=self.tone.currentText(), personality_notes=self.instructions.toPlainText(),
                       memory_mode=["auto", "ask", "manual"][self.memory_mode.currentIndex()],
                       accent_color=self.logo_reactor.accent.name())
        changes.update({key: str(slider.value()) for key, slider in zip(("detail_level", "humor_level", "initiative_level"), self.sliders)})
        try:
            save_settings(changes)
            self.status.setText("Settings saved. Lia will use them on your next interaction.")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not save settings", str(error))

    def set_accent(self, color):
        self.logo_reactor.setAccent(color)
        self.orb.setAccent(color)
        accent = QColor(color)
        self.setStyleSheet(
            STYLE.replace("#67e8f9", accent.name())
            .replace("#84e6f4", accent.name())
            .replace("#8be9f5", accent.name())
            .replace("#a5e7ef", accent.lighter(115).name())
            .replace("#c0f5fc", accent.lighter(130).name())
        )

    def update_preview(self):
        if not hasattr(self, "preview"):
            return
        name = self.agent.text().strip() or "Lia"
        user = self.address.text().strip() or self.user.text().strip()
        greeting = f"Hello, {user}!" if user else "Hello!"
        self.preview.setText(f"{name}\n{greeting} I'm here. How can I help?")



STYLE = """
QWidget { background: #10151f; color: #e5edf6; font-family: 'Noto Sans'; font-size: 13px; }
QFrame#sidebar { background: #0b1019; border-right: 1px solid #243041; }
QFrame#sidebar QLabel { background: transparent; }
QLabel#logo { color: #67e8f9; font-size: 30px; font-weight: 700; }
QLabel#title { font-size: 26px; font-weight: 650; }
QLabel#heading { font-size: 15px; font-weight: 600; }
QLabel#muted { color: #9baec3; font-size: 12px; }
QLabel#eyebrow { color: #7890a9; font-size: 10px; font-weight: 600; }
QFrame#card { background: #171f2c; border: 1px solid #2a3749; border-radius: 12px; }
QFrame#card QLabel { background: transparent; border: none; }
QLabel#preview { color: #a5e7ef; padding: 12px; background: #111a27; border-radius: 8px; }
QLabel#orb { color: #67e8f9; font-size: 72px; }
QPushButton { background: #202d40; border: 1px solid #34455b; border-radius: 7px; padding: 10px 15px; }
QPushButton:hover { background: #2a3d53; }
QPushButton:checked { background: #183d49; color: #8be9f5; border-color: #418596; }
QPushButton#nav { text-align: left; background: transparent; border: none; padding: 13px 10px; }
QPushButton#nav:checked { background: #19313f; color: #84e6f4; }
QPushButton#primary { color: #09202a; background: #67e8f9; font-weight: 600; border: none; }
QLineEdit, QTextEdit, QComboBox { background: #0f1723; border: 1px solid #3a4b61; border-radius: 7px; padding: 10px; selection-background-color: #286379; }
QLineEdit:focus, QTextEdit:focus, QComboBox:focus { border-color: #67e8f9; }
QComboBox QAbstractItemView { background: #172334; selection-background-color: #285264; }
QSlider::groove:horizontal { height: 5px; background: #35445a; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #67e8f9; border-radius: 2px; }
QSlider::handle:horizontal { background: #c0f5fc; width: 16px; margin: -6px 0; border-radius: 8px; }
QScrollBar:vertical { background: #10151f; width: 8px; }
QScrollBar::handle:vertical { background: #34455b; min-height: 30px; border-radius: 4px; }
"""

def _show_existing(socket_path):
    client = QLocalSocket()
    for _ in range(12):
        client.connectToServer(socket_path)
        if client.waitForConnected(125):
            client.disconnectFromServer()
            return True
        QThread.msleep(50)
    return False


def main():
    QLocale.setDefault(QLocale(QLocale.English, QLocale.UnitedStates))
    app = QApplication(sys.argv)
    app.setApplicationName("lia-settings")
    app.setDesktopFileName("lia-settings")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    if "--launch" in sys.argv:
        return launch_from_menu()

    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or Path.home() / ".cache") / "lia"
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = str(runtime / "settings.sock")
    lock = QLockFile(str(runtime / "settings.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        return 0 if _show_existing(name) else 1

    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(name)
    if not server.listen(name):
        print("Could not open the LIA Settings socket.", file=sys.stderr)
        return 1
    window = SettingsWindow()

    def activate():
        while server.hasPendingConnections():
            connection = server.nextPendingConnection()
            connection.deleteLater()
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()
        if window.windowHandle():
            window.windowHandle().requestActivate()

    server.newConnection.connect(activate)
    if "--connections" in sys.argv:
        window.nav.button(4).click()
    elif "--startup" in sys.argv:
        window.nav.button(5).click()
    window.show()
    if "--startup" in sys.argv and not has_key():
        # First-run setup opens the settings panel and immediately explains
        # the required Groq key, so the assistant is not left unusable silently.
        QTimer.singleShot(0, window.configure_key)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
