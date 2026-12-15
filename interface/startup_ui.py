"""English desktop controls for LIA's user service and first-run key setup."""

import sys

from PySide6.QtCore import QProcess, QUrl
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QPlainTextEdit, QVBoxLayout,
)

import desktop_lifecycle as lifecycle
from groq_key import load_key_optional, save_groq_key


def has_key():
    return bool(load_key_optional("GROQ_API_KEY"))


class KeyDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("LIA · API key required")
        self.setMinimumWidth(420)
        self.process = None
        self.tested_value = None

        layout = QVBoxLayout(self)
        description = QLabel("LIA can't start without a Groq API key. Paste your key below to enable conversation and speech recognition.")
        description.setWordWrap(True)
        layout.addWidget(description)
        link = QPushButton("Open Groq key page")
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://console.groq.com/keys")))
        layout.addWidget(link)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Groq API key")
        self.key.setAccessibleName("Groq API key")
        self.key.textChanged.connect(self.key_changed)
        layout.addWidget(self.key)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        row = QHBoxLayout()
        row.addStretch()
        self.test = QPushButton("Test key")
        self.save = QPushButton("Save key")
        cancel = QPushButton("Cancel")
        self.test.clicked.connect(self.test_key)
        self.save.clicked.connect(self.save_key)
        cancel.clicked.connect(self.reject)
        for button in (cancel, self.test, self.save):
            row.addWidget(button)
        layout.addLayout(row)
        self.key_changed()

    def key_changed(self):
        self.tested_value = None
        self.test.setEnabled(bool(self.key.text().strip()))
        self.save.setEnabled(bool(self.key.text().strip()))
        self.message.clear()

    def test_key(self):
        value = self.key.text().strip()
        self.message.setText("Checking the key with Groq…")
        self.key.setEnabled(False)
        self.test.setEnabled(False)
        self.save.setEnabled(False)
        self.process = QProcess(self)
        self.process.started.connect(lambda: self.send_key(value))
        self.process.finished.connect(lambda code, _: self.test_done(value, code))
        self.process.errorOccurred.connect(lambda _: self.test_done(value, 1))
        self.process.start(sys.executable, [str(lifecycle.PROJECT / "groq_key.py"), "--check"])

    def send_key(self, value):
        self.process.write(value.encode("utf-8"))
        self.process.closeWriteChannel()

    def test_done(self, value, exit_code):
        if not self.process:
            return
        result = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        self.process.deleteLater()
        self.process = None
        self.key.setEnabled(True)
        self.test.setEnabled(True)
        self.save.setEnabled(True)
        self.tested_value = value if exit_code == 0 else None
        self.message.setText(result or "Could not test the key. Try again.")

    def save_key(self):
        value = self.key.text().strip()
        if self.tested_value != value:
            answer = QMessageBox.question(self, "Save API key", "Save this key without verifying it?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            save_groq_key(value)
        except (OSError, ValueError) as error:
            self.message.setText(str(error))
            return
        self.accept()

    def done(self, result):
        if self.process:
            self.process.blockSignals(True)
            self.process.kill()
            self.process.waitForFinished(1000)
            self.process = None
        self.key.clear()
        super().done(result)


def launch_from_menu():
    """Start the service, offering the guided key entry only when it is needed."""
    try:
        state, detail, _ = lifecycle.status()
        if state in {"Running", "Listening", "Starting"}:
            QMessageBox.information(None, "LiaSense", detail or f"LIA is already {state.lower()}.")
            return 0
        if not has_key() and not KeyDialog().exec():
            return 0
        lifecycle.start()
    except (OSError, RuntimeError, ValueError) as error:
        QMessageBox.warning(None, "LiaSense", str(error))
        return 1
    return 0


def show_logs(parent):
    dialog = QDialog(parent)
    dialog.setWindowTitle("LIA · Session logs")
    dialog.resize(760, 480)
    layout = QVBoxLayout(dialog)
    entries = QPlainTextEdit()
    entries.setReadOnly(True)
    entries.setPlainText(lifecycle.logs())
    entries.moveCursor(QTextCursor.MoveOperation.End)
    layout.addWidget(entries)
    close = QPushButton("Close")
    close.clicked.connect(dialog.accept)
    layout.addWidget(close)
    dialog.exec()
