from __future__ import annotations

import json
import html
import math
import os
import random
import signal
import sqlite3
import sys
import time
from pathlib import Path

from openai import OpenAI

from PySide6.QtCore import (
    QEasingCurve,
    QDate,
    QObject,
    QThread,
    Signal,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QGuiApplication,
    QIcon,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QPolygon,
    QRegion,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLineEdit,
    QTextBrowser,
    QFrame,
    QSlider,
    QScrollArea,
    QFileDialog,
    QCheckBox,
    QTextEdit,
    QMessageBox,
    QListWidgetItem,
    QListWidget,
    QDateEdit,
    QDialog,
    QCalendarWidget,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)


APP_NAME = "NekoPal"
# NEKOPAL_SETTINGS_UI_FIX
PET_MAX_SIZE = 85
AUTO_ACTIVITY_INTERVAL_MS = 10_000
INERTIA_INTERVAL_MS = 16
BOUNCE_FACTOR = 0.55
FRICTION = 0.94


def project_root() -> Path:
    return Path(__file__).resolve().parent


def app_data_dir() -> Path:
    """Return a writable local-data folder for the current user."""
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        folder = Path(local_app_data) / APP_NAME
    else:
        folder = Path.home() / f".{APP_NAME.lower()}"

    folder.mkdir(parents=True, exist_ok=True)
    return folder


SETTINGS_PATH = app_data_dir() / "settings.json"
PET_SPRITESHEET_PATH = project_root() / "assets" / "pet_idle.png"
PET_FRAMES_DIR = project_root() / "assets" / "pet_idle_frames"
MUSIC_ICONS_DIR = project_root() / "assets" / "icons"


def read_settings() -> dict:
    if not SETTINGS_PATH.exists():
        return {}

    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def write_settings(settings: dict) -> None:
    temporary_path = SETTINGS_PATH.with_suffix(".tmp")
    temporary_path.write_text(
        json.dumps(settings, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temporary_path.replace(SETTINGS_PATH)


def make_placeholder_cat(size: int = 96) -> QPixmap:
    """
    Create a temporary cat icon when assets/pet.png has not been added yet.

    This is only a development placeholder. Replace it with a properly
    licensed transparent PNG before sharing the application.
    """
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    outline = QPen(QColor("#3B302B"))
    outline.setWidth(max(2, size // 28))
    painter.setPen(outline)
    painter.setBrush(QColor("#F4B860"))

    # Ears
    left_ear = QPolygon(
        [
            QPoint(int(size * 0.23), int(size * 0.34)),
            QPoint(int(size * 0.29), int(size * 0.08)),
            QPoint(int(size * 0.45), int(size * 0.29)),
        ]
    )

    right_ear = QPolygon(
        [
            QPoint(int(size * 0.55), int(size * 0.29)),
            QPoint(int(size * 0.72), int(size * 0.08)),
            QPoint(int(size * 0.78), int(size * 0.34)),
        ]
    )

    painter.drawPolygon(left_ear)
    painter.drawPolygon(right_ear)

    # Head and body
    painter.drawEllipse(
        int(size * 0.18),
        int(size * 0.20),
        int(size * 0.64),
        int(size * 0.58),
    )
    painter.drawEllipse(
        int(size * 0.31),
        int(size * 0.62),
        int(size * 0.38),
        int(size * 0.28),
    )

    # Eyes
    painter.setBrush(QColor("#2D2926"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(
        int(size * 0.35),
        int(size * 0.43),
        int(size * 0.07),
        int(size * 0.09),
    )
    painter.drawEllipse(
        int(size * 0.58),
        int(size * 0.43),
        int(size * 0.07),
        int(size * 0.09),
    )

    # Nose
    painter.setBrush(QColor("#E7838F"))
    painter.drawEllipse(
        int(size * 0.47),
        int(size * 0.54),
        int(size * 0.07),
        int(size * 0.05),
    )

    # Tail
    painter.setPen(outline)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(
        int(size * 0.59),
        int(size * 0.62),
        int(size * 0.28),
        int(size * 0.22),
        -30 * 16,
        210 * 16,
    )

    painter.end()
    return pixmap


def trim_transparent_area(pixmap: QPixmap) -> QPixmap:
    if pixmap.isNull():
        return pixmap

    visible_rect = QRegion(pixmap.mask()).boundingRect()

    if visible_rect.isNull():
        return pixmap

    return pixmap.copy(visible_rect)


def make_placeholder_frames() -> list[QPixmap]:
    base = make_placeholder_cat()
    canvas_size = PET_MAX_SIZE
    frames: list[QPixmap] = []

    # Gerakan kecil naik-turun sebagai animasi idle sementara.
    for y_offset in (2, 0, -2, 0):
        frame = QPixmap(canvas_size, canvas_size)
        frame.fill(Qt.GlobalColor.transparent)

        painter = QPainter(frame)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        x = (canvas_size - base.width()) // 2
        y = (canvas_size - base.height()) // 2 + y_offset
        painter.drawPixmap(x, y, base)
        painter.end()

        frames.append(frame)

    return frames


def load_pet_frames() -> list[QPixmap]:
    # Prioritas pertama: baca frame PNG satu per satu.
    if PET_FRAMES_DIR.exists():
        frame_paths = sorted(PET_FRAMES_DIR.glob("*.png"))
        frames: list[QPixmap] = []

        for frame_path in frame_paths:
            frame = QPixmap(str(frame_path))

            if frame.isNull():
                continue

            frame = trim_transparent_area(frame)

            frame = frame.scaled(
                PET_MAX_SIZE,
                PET_MAX_SIZE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            frames.append(frame)

        if frames:
            print(f"Idle animation loaded: {len(frames)} frames")
            return frames

    # Format pet_idle.png: semua frame persegi disusun horizontal.
    if PET_SPRITESHEET_PATH.exists():
        sheet = QPixmap(str(PET_SPRITESHEET_PATH))
        if not sheet.isNull() and sheet.height() > 0:
            frame_size = sheet.height()
            frame_count = sheet.width() // frame_size

            if frame_count >= 1 and sheet.width() % frame_size == 0:
                frames: list[QPixmap] = []

                for index in range(frame_count):
                    frame = sheet.copy(
                        index * frame_size,
                        0,
                        frame_size,
                        frame_size,
                    )
                    frame = trim_transparent_area(frame)

                    frame = frame.scaled(
                        PET_MAX_SIZE,
                        PET_MAX_SIZE,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    frames.append(frame)

                if frames:
                    return frames

    return make_placeholder_frames()


class NotesPage(QWidget):
    """Halaman notes lokal berdasarkan tanggal."""

    def __init__(self) -> None:
        super().__init__()

        self.current_note_id: int | None = None
        self.database_path = app_data_dir() / "nekopal.db"

        self._prepare_database()
        self._build_ui()
        self.load_notes()

    def _prepare_database(self) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note_date TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.commit()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("Notes")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd MMMM yyyy")
        self.date_edit.dateChanged.connect(self.load_notes)
        layout.addWidget(self.date_edit)

        self.notes_list = QListWidget()
        self.notes_list.setMinimumHeight(120)
        self.notes_list.itemClicked.connect(self.open_selected_note)
        layout.addWidget(self.notes_list)

        self.editor = QTextEdit()
        self.editor.setPlaceholderText("Tulis catatan untuk tanggal ini...")
        layout.addWidget(self.editor, 1)

        button_layout = QHBoxLayout()

        new_button = QPushButton("New")
        new_button.clicked.connect(self.new_note)
        button_layout.addWidget(new_button)

        save_button = QPushButton("Save")
        save_button.clicked.connect(self.save_note)
        button_layout.addWidget(save_button)

        delete_button = QPushButton("Delete")
        delete_button.clicked.connect(self.delete_note)
        button_layout.addWidget(delete_button)

        layout.addLayout(button_layout)

        self.status_label = QLabel("")
        self.status_label.setObjectName("pageText")
        layout.addWidget(self.status_label)

        self.setStyleSheet(
            """
            QDateEdit, QListWidget, QTextEdit {
                background: rgba(255, 255, 255, 210);
                color: #233C2A;
                border: 1px solid rgba(58, 92, 66, 70);
                border-radius: 8px;
                padding: 6px;
            }

            QPushButton {
                background: rgba(90, 170, 105, 70);
                color: #23452D;
                border: none;
                border-radius: 8px;
                padding: 8px 12px;
            }

            QPushButton:hover {
                background: rgba(90, 170, 105, 105);
            }
            """
        )

    def selected_date(self) -> str:
        return self.date_edit.date().toString("yyyy-MM-dd")

    def load_notes(self, *_args) -> None:
        self.notes_list.clear()
        self.current_note_id = None
        self.editor.clear()

        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT id, content
                FROM notes
                WHERE note_date = ?
                ORDER BY updated_at DESC, id DESC
                """,
                (self.selected_date(),),
            ).fetchall()

        for note_id, content in rows:
            preview = " ".join(content.split())
            if len(preview) > 55:
                preview = preview[:55] + "..."

            item = QListWidgetItem(preview or "(catatan kosong)")
            item.setData(Qt.ItemDataRole.UserRole, note_id)
            self.notes_list.addItem(item)

        self.status_label.setText(f"{len(rows)} catatan pada tanggal ini.")

    def new_note(self) -> None:
        self.current_note_id = None
        self.notes_list.clearSelection()
        self.editor.clear()
        self.editor.setFocus()
        self.status_label.setText("Membuat catatan baru.")

    def open_selected_note(self, item: QListWidgetItem) -> None:
        note_id = item.data(Qt.ItemDataRole.UserRole)

        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT content FROM notes WHERE id = ?",
                (note_id,),
            ).fetchone()

        if row is None:
            self.load_notes()
            return

        self.current_note_id = int(note_id)
        self.editor.setPlainText(row[0])
        self.status_label.setText("Catatan siap diedit.")

    def save_note(self) -> None:
        content = self.editor.toPlainText().strip()

        if not content:
            QMessageBox.information(
                self,
                "NekoPal Notes",
                "Tulis isi catatan terlebih dahulu.",
            )
            return

        with sqlite3.connect(self.database_path) as connection:
            if self.current_note_id is None:
                cursor = connection.execute(
                    """
                    INSERT INTO notes (note_date, content)
                    VALUES (?, ?)
                    """,
                    (self.selected_date(), content),
                )
                saved_note_id = int(cursor.lastrowid)
            else:
                connection.execute(
                    """
                    UPDATE notes
                    SET note_date = ?,
                        content = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        self.selected_date(),
                        content,
                        self.current_note_id,
                    ),
                )
                saved_note_id = self.current_note_id

            connection.commit()

        self.load_notes()
        self.select_note(saved_note_id)
        self.status_label.setText("Catatan berhasil disimpan.")

    def select_note(self, note_id: int) -> None:
        for index in range(self.notes_list.count()):
            item = self.notes_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole) == note_id:
                self.notes_list.setCurrentItem(item)
                self.open_selected_note(item)
                return

    def delete_note(self) -> None:
        if self.current_note_id is None:
            QMessageBox.information(
                self,
                "NekoPal Notes",
                "Pilih catatan yang ingin dihapus.",
            )
            return

        answer = QMessageBox.question(
            self,
            "Hapus Catatan",
            "Hapus catatan ini?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "DELETE FROM notes WHERE id = ?",
                (self.current_note_id,),
            )
            connection.commit()

        self.load_notes()
        self.status_label.setText("Catatan berhasil dihapus.")


class AIWorker(QObject):
    """Menjalankan chat LM Studio di thread terpisah."""

    finished = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        base_url: str,
        model: str,
        instructions: str,
        messages: list[dict[str, str]],
    ) -> None:
        super().__init__()
        self.base_url = base_url
        self.model = model
        self.instructions = instructions
        self.messages = messages

    def run(self) -> None:
        try:
            client = OpenAI(
                base_url=self.base_url,
                api_key="lm-studio",
            )

            completion = client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": self.instructions,
                    },
                    *self.messages,
                ],
                temperature=0.7,
            )

            answer = completion.choices[0].message.content
            if not answer or not str(answer).strip():
                raise RuntimeError(
                    "Model lokal tidak mengembalikan jawaban teks."
                )

            self.finished.emit(str(answer).strip())
        except Exception as exc:
            self.failed.emit(str(exc))


class SettingsPage(QWidget):
    """Pengaturan identitas NekoPal dan koneksi LM Studio."""

    PERSONALITIES = [
        "Ceria dan aktif",
        "Lembut dan suportif",
        "Usil tetapi perhatian",
        "Pemalas dan lucu",
    ]

    DEFAULT_BASE_URL = "http://127.0.0.1:1234/v1"

    def __init__(self) -> None:
        super().__init__()
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        layout.addWidget(QLabel("Nama pengguna"))
        self.user_name_input = QLineEdit()
        self.user_name_input.setPlaceholderText("Contoh: Riley")
        layout.addWidget(self.user_name_input)

        layout.addWidget(QLabel("Nama kucing"))
        self.pet_name_input = QLineEdit()
        self.pet_name_input.setPlaceholderText("Contoh: Mochi")
        layout.addWidget(self.pet_name_input)

        layout.addWidget(QLabel("Kepribadian"))
        self.personality_combo = QComboBox()
        self.personality_combo.addItems(self.PERSONALITIES)
        layout.addWidget(self.personality_combo)

        layout.addWidget(QLabel("LM Studio server"))
        self.base_url_input = QLineEdit()
        self.base_url_input.setPlaceholderText(self.DEFAULT_BASE_URL)
        layout.addWidget(self.base_url_input)

        layout.addWidget(QLabel("Model lokal"))
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(
            QComboBox.InsertPolicy.NoInsert
        )
        self.model_combo.lineEdit().setPlaceholderText(
            "Klik Refresh Models"
        )
        layout.addWidget(self.model_combo)

        server_buttons = QHBoxLayout()

        refresh_button = QPushButton("Refresh Models")
        refresh_button.clicked.connect(self.refresh_models)
        server_buttons.addWidget(refresh_button)

        test_button = QPushButton("Test Connection")
        test_button.clicked.connect(self.test_connection)
        server_buttons.addWidget(test_button)

        layout.addLayout(server_buttons)

        save_button = QPushButton("Save Settings")
        save_button.clicked.connect(self.save_settings)
        layout.addWidget(save_button)

        self.status_label = QLabel(
            "Nyalakan Local Server di tab Developer LM Studio, "
            "lalu klik Refresh Models."
        )
        self.status_label.setObjectName("pageText")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        notice = QLabel(
            "Chat diproses oleh model lokal di komputermu. "
            "NekoPal tidak membutuhkan OpenAI API key."
        )
        notice.setObjectName("pageText")
        notice.setWordWrap(True)
        layout.addWidget(notice)

        layout.addStretch()

        self.setStyleSheet(
            """
            QLineEdit, QComboBox {
                background: rgba(255, 255, 255, 215);
                color: #233C2A;
                border: 1px solid rgba(58, 92, 66, 70);
                border-radius: 8px;
                padding: 7px;
            }

            QPushButton {
                background: rgba(90, 170, 105, 70);
                color: #23452D;
                border: none;
                border-radius: 8px;
                padding: 8px 10px;
            }

            QPushButton:hover {
                background: rgba(90, 170, 105, 105);
            }
            """
        )

    def normalized_base_url(self) -> str:
        base_url = self.base_url_input.text().strip()
        if not base_url:
            base_url = self.DEFAULT_BASE_URL

        base_url = base_url.rstrip("/")

        if not base_url.startswith(("http://", "https://")):
            base_url = "http://" + base_url

        if not base_url.endswith("/v1"):
            base_url += "/v1"

        return base_url

    def selected_model(self) -> str:
        return self.model_combo.currentText().strip()

    def load_settings(self) -> None:
        settings = read_settings()

        self.user_name_input.setText(
            str(settings.get("user_name", ""))
        )
        self.pet_name_input.setText(
            str(settings.get("pet_name", "Neko"))
        )

        personality = str(
            settings.get("personality", self.PERSONALITIES[0])
        )
        index = self.personality_combo.findText(personality)
        if index >= 0:
            self.personality_combo.setCurrentIndex(index)

        self.base_url_input.setText(
            str(
                settings.get(
                    "local_ai_base_url",
                    self.DEFAULT_BASE_URL,
                )
            )
        )

        saved_model = str(
            settings.get("local_ai_model", "")
        ).strip()

        if saved_model:
            self.model_combo.clear()
            self.model_combo.addItem(saved_model)
            self.model_combo.setCurrentText(saved_model)

    def refresh_models(self) -> None:
        base_url = self.normalized_base_url()
        saved_model = self.selected_model()

        self.status_label.setText(
            "Menghubungkan ke LM Studio..."
        )
        QApplication.processEvents()

        try:
            client = OpenAI(
                base_url=base_url,
                api_key="lm-studio",
                timeout=8.0,
            )
            response = client.models.list()

            model_ids = sorted(
                {
                    str(model.id).strip()
                    for model in response.data
                    if getattr(model, "id", None)
                }
            )
        except Exception as exc:
            self.status_label.setText(
                "Tidak dapat terhubung ke LM Studio. "
                "Pastikan aplikasi LM Studio terbuka dan Local Server aktif. "
                f"Detail: {exc}"
            )
            return

        self.model_combo.clear()
        self.model_combo.addItems(model_ids)

        if saved_model and saved_model in model_ids:
            self.model_combo.setCurrentText(saved_model)

        if model_ids:
            self.status_label.setText(
                f"{len(model_ids)} model ditemukan. "
                "Pilih model lalu klik Save Settings."
            )
        else:
            self.status_label.setText(
                "Server terhubung, tetapi tidak ada model yang tersedia. "
                "Download dan load model di LM Studio."
            )

    def test_connection(self) -> None:
        base_url = self.normalized_base_url()
        model = self.selected_model()

        if not model:
            self.status_label.setText(
                "Pilih model terlebih dahulu."
            )
            return

        self.status_label.setText(
            "Mengetes model lokal..."
        )
        QApplication.processEvents()

        try:
            client = OpenAI(
                base_url=base_url,
                api_key="lm-studio",
                timeout=8.0,
            )
            completion = client.chat.completions.create(
                model=model,
                messages=[
                    {
                        "role": "user",
                        "content": "Balas hanya dengan kata OK.",
                    }
                ],
                temperature=0,
                max_tokens=8,
            )

            answer = completion.choices[0].message.content
        except Exception as exc:
            self.status_label.setText(
                "Tes gagal. Pastikan model sudah di-load dan server aktif. "
                f"Detail: {exc}"
            )
            return

        self.status_label.setText(
            f"Koneksi berhasil. Respons model: "
            f"{str(answer or '').strip() or '(kosong)'}"
        )

    def save_settings(self) -> None:
        model = self.selected_model()
        if not model:
            self.status_label.setText(
                "Pilih atau ketik nama model lokal terlebih dahulu."
            )
            return

        settings = read_settings()
        settings["user_name"] = self.user_name_input.text().strip()
        settings["pet_name"] = (
            self.pet_name_input.text().strip() or "Neko"
        )
        settings["personality"] = (
            self.personality_combo.currentText()
        )
        settings["local_ai_base_url"] = (
            self.normalized_base_url()
        )
        settings["local_ai_model"] = model
        write_settings(settings)

        self.status_label.setText(
            "Settings LM Studio berhasil disimpan."
        )


class ChatPage(QWidget):
    """Chat AI lokal dengan riwayat per hari."""

    DEFAULT_BASE_URL = "http://127.0.0.1:1234/v1"

    def __init__(self) -> None:
        super().__init__()

        self.database_path = app_data_dir() / "nekopal.db"
        self._thread: QThread | None = None
        self._worker: AIWorker | None = None

        self._prepare_database()
        self._build_ui()
        self.refresh()

    def _prepare_database(self) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_date TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.commit()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        title = QLabel("Chat")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        self.chat_view = QTextBrowser()
        self.chat_view.setOpenExternalLinks(False)
        layout.addWidget(self.chat_view, 1)

        self.input_box = QTextEdit()
        self.input_box.setPlaceholderText(
            "Ketik pesan untuk NekoPal..."
        )
        self.input_box.setMaximumHeight(85)
        layout.addWidget(self.input_box)

        controls = QHBoxLayout()

        clear_button = QPushButton("Clear Today")
        clear_button.clicked.connect(self.clear_today)
        controls.addWidget(clear_button)

        controls.addStretch()

        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self.send_message)
        controls.addWidget(self.send_button)

        layout.addLayout(controls)

        self.status_label = QLabel("")
        self.status_label.setObjectName("pageText")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.setStyleSheet(
            """
            QTextBrowser, QTextEdit {
                background: rgba(255, 255, 255, 218);
                color: #233C2A;
                border: 1px solid rgba(58, 92, 66, 70);
                border-radius: 9px;
                padding: 7px;
            }

            QPushButton {
                background: rgba(90, 170, 105, 70);
                color: #23452D;
                border: none;
                border-radius: 8px;
                padding: 8px 12px;
            }

            QPushButton:hover {
                background: rgba(90, 170, 105, 105);
            }

            QPushButton:disabled {
                background: rgba(120, 120, 120, 45);
                color: rgba(60, 60, 60, 120);
            }
            """
        )

    @staticmethod
    def _today() -> str:
        return QDate.currentDate().toString("yyyy-MM-dd")

    def refresh(self) -> None:
        self.chat_view.clear()

        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT role, content
                FROM chat_messages
                WHERE chat_date = ?
                ORDER BY id ASC
                """,
                (self._today(),),
            ).fetchall()

        if not rows:
            self._append_bubble(
                "assistant",
                "Halo! Aktifkan LM Studio, lalu ayo mengobrol. 🐾",
            )
            return

        for role, content in rows:
            self._append_bubble(role, content)

    def _append_bubble(self, role: str, content: str) -> None:
        safe_text = html.escape(content).replace("\n", "<br>")

        if role == "user":
            label = "Kamu"
            background = "#DDF3E2"
            alignment = "right"
        else:
            settings = read_settings()
            label = html.escape(
                str(settings.get("pet_name", "Neko"))
            )
            background = "#F2F7F3"
            alignment = "left"

        bubble = (
            f'<div style="margin:6px 0;text-align:{alignment};">'
            f'<div style="display:inline-block;max-width:85%;'
            f'background:{background};border-radius:10px;'
            f'padding:8px 10px;text-align:left;">'
            f'<b>{label}</b><br>{safe_text}</div></div>'
        )

        self.chat_view.append(bubble)
        scrollbar = self.chat_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _save_message(self, role: str, content: str) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO chat_messages (
                    chat_date,
                    role,
                    content
                )
                VALUES (?, ?, ?)
                """,
                (self._today(), role, content),
            )
            connection.commit()

    def _recent_messages(self) -> list[dict[str, str]]:
        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT role, content
                FROM chat_messages
                WHERE chat_date = ?
                ORDER BY id DESC
                LIMIT 16
                """,
                (self._today(),),
            ).fetchall()

        rows.reverse()
        return [
            {"role": role, "content": content}
            for role, content in rows
            if role in {"user", "assistant"}
        ]

    def _build_instructions(self) -> str:
        settings = read_settings()

        user_name = (
            str(settings.get("user_name", "")).strip()
            or "pengguna"
        )
        pet_name = (
            str(settings.get("pet_name", "Neko")).strip()
            or "Neko"
        )
        personality = str(
            settings.get("personality", "Ceria dan aktif")
        )

        return (
            f"Kamu adalah {pet_name}, seekor kucing desktop hijau mistis "
            f"yang menjadi teman pribadi {user_name}. "
            f"Kepribadianmu: {personality}. "
            "Gunakan Bahasa Indonesia kecuali pengguna memakai bahasa lain. "
            "Untuk obrolan biasa, jawab singkat dan hangat. "
            "Untuk pertanyaan rumit, jawab lebih lengkap. "
            "Boleh memakai emoji secukupnya. "
            "Jangan mengaku sudah membuat reminder, note, file, atau tindakan "
            "lain bila fitur tersebut belum benar-benar dijalankan."
        )

    def send_message(self) -> None:
        if self._thread is not None:
            return

        message = self.input_box.toPlainText().strip()
        if not message:
            return

        settings = read_settings()
        base_url = str(
            settings.get(
                "local_ai_base_url",
                self.DEFAULT_BASE_URL,
            )
        ).strip()
        model = str(
            settings.get("local_ai_model", "")
        ).strip()

        if not model:
            QMessageBox.information(
                self,
                "NekoPal Local AI",
                "Buka Settings, klik Refresh Models, "
                "pilih model LM Studio, lalu Save Settings.",
            )
            return

        self.input_box.clear()
        self._save_message("user", message)
        self._append_bubble("user", message)

        self.send_button.setEnabled(False)
        self.input_box.setEnabled(False)
        self.status_label.setText(
            "NekoPal lokal sedang mengetik..."
        )

        self._thread = QThread(self)
        self._worker = AIWorker(
            base_url=base_url,
            model=model,
            instructions=self._build_instructions(),
            messages=self._recent_messages(),
        )
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_ai_success)
        self._worker.failed.connect(self._on_ai_error)

        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker.failed.connect(self._worker.deleteLater)

        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.finished.connect(self._on_thread_finished)

        self._thread.start()

    def _on_ai_success(self, answer: str) -> None:
        self._save_message("assistant", answer)
        self._append_bubble("assistant", answer)
        self.status_label.setText("")

    def _on_ai_error(self, error_message: str) -> None:
        lowered = error_message.lower()

        if (
            "connection" in lowered
            or "refused" in lowered
            or "failed to establish" in lowered
        ):
            friendly = (
                "Tidak dapat terhubung ke LM Studio. "
                "Pastikan LM Studio terbuka dan Local Server aktif."
            )
        else:
            friendly = (
                "Model lokal tidak dapat menjawab. "
                "Pastikan model sudah di-load di LM Studio."
            )

        self.status_label.setText(
            f"{friendly} Detail: {error_message}"
        )

    def _on_thread_finished(self) -> None:
        self.send_button.setEnabled(True)
        self.input_box.setEnabled(True)
        self.input_box.setFocus()

        self._worker = None
        self._thread = None

    def clear_today(self) -> None:
        answer = QMessageBox.question(
            self,
            "Hapus Chat Hari Ini",
            "Hapus seluruh percakapan hari ini?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "DELETE FROM chat_messages WHERE chat_date = ?",
                (self._today(),),
            )
            connection.commit()

        self.refresh()
        self.status_label.setText(
            "Percakapan hari ini dihapus."
        )


class MusicPage(QWidget):
    """Pemutar musik lokal sederhana untuk NekoPal."""

    SUPPORTED_EXTENSIONS = {
        ".mp3",
        ".wav",
        ".flac",
        ".m4a",
        ".ogg",
    }

    def __init__(self) -> None:
        super().__init__()

        self.song_paths: list[Path] = []
        self.music_folder: Path | None = None

        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.70)

        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.errorOccurred.connect(self._on_player_error)
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)

        self._build_ui()
        self._restore_music_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("Music")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        self.folder_label = QLabel("Belum ada folder musik.")
        self.folder_label.setObjectName("pageText")
        self.folder_label.setWordWrap(True)
        layout.addWidget(self.folder_label)

        folder_button = QPushButton("Choose Music Folder")
        folder_button.clicked.connect(self.choose_music_folder)
        layout.addWidget(folder_button)

        self.include_subfolders = QCheckBox("Include subfolders")
        self.include_subfolders.toggled.connect(self._on_subfolder_option_changed)
        layout.addWidget(self.include_subfolders)

        self.song_list = QListWidget()
        self.song_list.setMinimumHeight(180)
        self.song_list.itemDoubleClicked.connect(self.play_selected_song)
        layout.addWidget(self.song_list, 1)

        controls = QHBoxLayout()
        controls.setAlignment(Qt.AlignmentFlag.AlignCenter)
        controls.setSpacing(10)

        self.previous_button = QPushButton()
        self.previous_button.setObjectName("musicControlButton")
        self.previous_button.setIcon(QIcon(str(MUSIC_ICONS_DIR / "previous.svg")))
        self.previous_button.setIconSize(QSize(22, 22))
        self.previous_button.setFixedSize(42, 42)
        self.previous_button.setToolTip("Previous")
        self.previous_button.clicked.connect(self.play_previous)
        controls.addWidget(self.previous_button)

        self.play_icon = QIcon(str(MUSIC_ICONS_DIR / "play.svg"))
        self.pause_icon = QIcon(str(MUSIC_ICONS_DIR / "pause.svg"))

        self.play_button = QPushButton()
        self.play_button.setObjectName("musicMainButton")
        self.play_button.setIcon(self.play_icon)
        self.play_button.setIconSize(QSize(28, 28))
        self.play_button.setFixedSize(52, 52)
        self.play_button.setToolTip("Play")
        self.play_button.clicked.connect(self.toggle_playback)
        controls.addWidget(self.play_button)

        self.restart_button = QPushButton()
        self.restart_button.setObjectName("musicControlButton")
        self.restart_button.setIcon(QIcon(str(MUSIC_ICONS_DIR / "restart.svg")))
        self.restart_button.setIconSize(QSize(21, 21))
        self.restart_button.setFixedSize(42, 42)
        self.restart_button.setToolTip("Restart song")
        self.restart_button.clicked.connect(self.restart_current_song)
        controls.addWidget(self.restart_button)

        self.next_button = QPushButton()
        self.next_button.setObjectName("musicControlButton")
        self.next_button.setIcon(QIcon(str(MUSIC_ICONS_DIR / "next.svg")))
        self.next_button.setIconSize(QSize(22, 22))
        self.next_button.setFixedSize(42, 42)
        self.next_button.setToolTip("Next")
        self.next_button.clicked.connect(self.play_next)
        controls.addWidget(self.next_button)

        layout.addLayout(controls)

        progress_layout = QVBoxLayout()
        progress_layout.setSpacing(3)

        self.progress_slider = QSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setRange(0, 0)
        self.progress_slider.setEnabled(False)
        self.progress_slider.sliderMoved.connect(self.seek_to_position)
        progress_layout.addWidget(self.progress_slider)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("pageText")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        progress_layout.addWidget(self.time_label)

        layout.addLayout(progress_layout)

        volume_layout = QHBoxLayout()

        volume_label = QLabel("Volume")
        volume_label.setObjectName("pageText")
        volume_layout.addWidget(volume_label)

        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(70)
        self.volume_slider.valueChanged.connect(self.set_volume)
        volume_layout.addWidget(self.volume_slider, 1)

        layout.addLayout(volume_layout)

        self.now_playing_label = QLabel("Nothing playing")
        self.now_playing_label.setObjectName("pageText")
        self.now_playing_label.setWordWrap(True)
        layout.addWidget(self.now_playing_label)

        self.status_label = QLabel("")
        self.status_label.setObjectName("pageText")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.setStyleSheet(
            """
            QListWidget {
                background: rgba(255, 255, 255, 215);
                color: #233C2A;
                border: 1px solid rgba(58, 92, 66, 70);
                border-radius: 8px;
                padding: 4px;
            }

            QCheckBox {
                color: #294D32;
            }

            QSlider::groove:horizontal {
                height: 6px;
                background: rgba(58, 92, 66, 45);
                border-radius: 3px;
            }

            QSlider::handle:horizontal {
                width: 14px;
                margin: -4px 0;
                background: #5AAA69;
                border-radius: 7px;
            }

            QPushButton {
                background: rgba(90, 170, 105, 70);
                color: #23452D;
                border: none;
                border-radius: 8px;
                padding: 8px 10px;
            }

            QPushButton:hover {
                background: rgba(90, 170, 105, 105);
            }

            QPushButton#musicControlButton {
                background: rgba(255, 255, 255, 220);
                border: 1px solid rgba(58, 92, 66, 90);
                border-radius: 21px;
                padding: 0;
            }

            QPushButton#musicControlButton:hover {
                background: rgba(90, 170, 105, 65);
            }

            QPushButton#musicControlButton:pressed {
                background: rgba(90, 170, 105, 115);
            }

            QPushButton#musicMainButton {
                background: rgba(90, 170, 105, 95);
                border: 1px solid rgba(58, 92, 66, 110);
                border-radius: 26px;
                padding: 0;
            }

            QPushButton#musicMainButton:hover {
                background: rgba(90, 170, 105, 135);
            }

            QPushButton#musicMainButton:pressed {
                background: rgba(90, 170, 105, 175);
            }
            """
        )

    def _restore_music_settings(self) -> None:
        settings = read_settings()

        include_subfolders = bool(settings.get("music_include_subfolders", True))
        self.include_subfolders.blockSignals(True)
        self.include_subfolders.setChecked(include_subfolders)
        self.include_subfolders.blockSignals(False)

        saved_folder = settings.get("music_folder")
        if isinstance(saved_folder, str) and saved_folder:
            folder = Path(saved_folder)
            if folder.exists() and folder.is_dir():
                self.music_folder = folder
                self.scan_music_folder()
                return

        self.status_label.setText("Pilih folder musik untuk memulai.")

    def choose_music_folder(self) -> None:
        initial_folder = (
            str(self.music_folder)
            if self.music_folder is not None
            else str(Path.home())
        )

        selected = QFileDialog.getExistingDirectory(
            self.window(),
            "Choose Music Folder",
            initial_folder,
            QFileDialog.Option.ShowDirsOnly,
        )

        if not selected:
            return

        self.music_folder = Path(selected)

        settings = read_settings()
        settings["music_folder"] = str(self.music_folder)
        settings["music_include_subfolders"] = (
            self.include_subfolders.isChecked()
        )
        write_settings(settings)

        self.scan_music_folder()

    def _on_subfolder_option_changed(self, checked: bool) -> None:
        settings = read_settings()
        settings["music_include_subfolders"] = checked
        write_settings(settings)

        if self.music_folder is not None:
            self.scan_music_folder()

    def scan_music_folder(self) -> None:
        self.song_paths.clear()
        self.song_list.clear()

        if self.music_folder is None:
            self.folder_label.setText("Belum ada folder musik.")
            return

        if not self.music_folder.exists():
            self.folder_label.setText("Folder musik tidak ditemukan.")
            self.status_label.setText("Pilih ulang folder musik.")
            return

        if self.include_subfolders.isChecked():
            candidates = self.music_folder.rglob("*")
        else:
            candidates = self.music_folder.glob("*")

        self.song_paths = sorted(
            (
                path
                for path in candidates
                if path.is_file()
                and path.suffix.lower() in self.SUPPORTED_EXTENSIONS
            ),
            key=lambda path: path.name.lower(),
        )

        for song_path in self.song_paths:
            item = QListWidgetItem(song_path.name)
            item.setData(Qt.ItemDataRole.UserRole, str(song_path))
            self.song_list.addItem(item)

        self.folder_label.setText(str(self.music_folder))
        self.status_label.setText(f"{len(self.song_paths)} lagu ditemukan.")

        if self.song_paths and self.song_list.currentRow() < 0:
            self.song_list.setCurrentRow(0)

    def play_selected_song(self, *_args) -> None:
        row = self.song_list.currentRow()
        if row < 0 or row >= len(self.song_paths):
            self.status_label.setText("Pilih lagu terlebih dahulu.")
            return

        self._play_song_at(row)

    def _play_song_at(self, row: int) -> None:
        if row < 0 or row >= len(self.song_paths):
            return

        song_path = self.song_paths[row]

        if not song_path.exists():
            self.status_label.setText("File lagu tidak ditemukan.")
            return

        self.song_list.setCurrentRow(row)
        self.player.setSource(QUrl.fromLocalFile(str(song_path)))
        self.player.play()

        self.play_button.setIcon(self.pause_icon)
        self.play_button.setToolTip("Pause")
        self.now_playing_label.setText(f"Now playing: {song_path.name}")
        self.status_label.setText("")

    def toggle_playback(self) -> None:
        if not self.song_paths:
            self.status_label.setText("Belum ada lagu di library.")
            return

        state = self.player.playbackState()

        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self.play_button.setIcon(self.play_icon)
            self.play_button.setToolTip("Play")
            return

        if self.player.source().isEmpty():
            row = self.song_list.currentRow()
            if row < 0:
                row = 0
            self._play_song_at(row)
        else:
            self.player.play()
            self.play_button.setIcon(self.pause_icon)
            self.play_button.setToolTip("Pause")

    def restart_current_song(self) -> None:
        if self.player.source().isEmpty():
            if self.song_paths:
                row = self.song_list.currentRow()
                if row < 0:
                    row = 0
                self._play_song_at(row)
            return

        self.player.setPosition(0)

        if self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            self.player.play()

        self.play_button.setIcon(self.pause_icon)
        self.play_button.setToolTip("Pause")

    def play_previous(self) -> None:
        if not self.song_paths:
            return

        row = self.song_list.currentRow()
        if row < 0:
            row = 0
        else:
            row = (row - 1) % len(self.song_paths)

        self._play_song_at(row)

    def play_next(self) -> None:
        if not self.song_paths:
            return

        row = self.song_list.currentRow()
        if row < 0:
            row = 0
        else:
            row = (row + 1) % len(self.song_paths)

        self._play_song_at(row)

    @staticmethod
    def _format_time(milliseconds: int) -> str:
        total_seconds = max(0, milliseconds // 1000)
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)

        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

        return f"{minutes:02d}:{seconds:02d}"

    def _update_time_label(self) -> None:
        current = self._format_time(self.player.position())
        total = self._format_time(self.player.duration())
        self.time_label.setText(f"{current} / {total}")

    def _on_position_changed(self, position: int) -> None:
        if not self.progress_slider.isSliderDown():
            self.progress_slider.setValue(position)

        self._update_time_label()

    def _on_duration_changed(self, duration: int) -> None:
        self.progress_slider.setRange(0, max(0, duration))
        self.progress_slider.setEnabled(duration > 0)
        self._update_time_label()

    def seek_to_position(self, position: int) -> None:
        if self.player.isSeekable():
            self.player.setPosition(position)

    def set_volume(self, value: int) -> None:
        self.audio_output.setVolume(value / 100.0)

    def refresh(self) -> None:
        if self.music_folder is not None:
            self.scan_music_folder()

    def _on_media_status_changed(
        self,
        status: QMediaPlayer.MediaStatus,
    ) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.play_next()

    def _on_player_error(
        self,
        error: QMediaPlayer.Error,
        error_string: str,
    ) -> None:
        if error == QMediaPlayer.Error.NoError:
            return

        self.play_button.setIcon(self.play_icon)
        self.play_button.setToolTip("Play")
        self.status_label.setText(
            error_string or "Lagu tidak dapat diputar."
        )


class CalendarPage(QWidget):
    """Kalender lokal yang menampilkan notes pada tanggal terpilih."""

    def __init__(self) -> None:
        super().__init__()

        self.database_path = app_data_dir() / "nekopal.db"
        self._build_ui()
        self.load_notes_for_date(self.calendar.selectedDate())

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("Calendar")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        self.calendar = QCalendarWidget()
        self.calendar.setGridVisible(True)
        self.calendar.selectionChanged.connect(self._on_date_changed)
        layout.addWidget(self.calendar)

        self.selected_date_label = QLabel("")
        self.selected_date_label.setObjectName("pageText")
        layout.addWidget(self.selected_date_label)

        self.notes_list = QListWidget()
        self.notes_list.setMinimumHeight(120)
        layout.addWidget(self.notes_list, 1)

        refresh_button = QPushButton("Refresh")
        refresh_button.clicked.connect(
            lambda: self.load_notes_for_date(self.calendar.selectedDate())
        )
        layout.addWidget(refresh_button)

        self.status_label = QLabel("")
        self.status_label.setObjectName("pageText")
        layout.addWidget(self.status_label)

        self.setStyleSheet(
            """
            QCalendarWidget, QListWidget {
                background: rgba(255, 255, 255, 215);
                color: #233C2A;
                border: 1px solid rgba(58, 92, 66, 70);
                border-radius: 8px;
            }

            QPushButton {
                background: rgba(90, 170, 105, 70);
                color: #23452D;
                border: none;
                border-radius: 8px;
                padding: 8px 12px;
            }

            QPushButton:hover {
                background: rgba(90, 170, 105, 105);
            }
            """
        )

    def _on_date_changed(self) -> None:
        self.load_notes_for_date(self.calendar.selectedDate())

    def refresh(self) -> None:
        self.load_notes_for_date(self.calendar.selectedDate())

    def load_notes_for_date(self, selected_date: QDate) -> None:
        note_date = selected_date.toString("yyyy-MM-dd")
        readable_date = selected_date.toString("dd MMMM yyyy")

        self.selected_date_label.setText(f"Agenda: {readable_date}")
        self.notes_list.clear()

        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute(
                """
                SELECT id, content
                FROM notes
                WHERE note_date = ?
                ORDER BY updated_at DESC, id DESC
                """,
                (note_date,),
            ).fetchall()

        for _note_id, content in rows:
            preview = " ".join(content.split())
            if len(preview) > 80:
                preview = preview[:80] + "..."

            self.notes_list.addItem(preview or "(catatan kosong)")

        if rows:
            self.status_label.setText(f"{len(rows)} catatan pada tanggal ini.")
        else:
            self.status_label.setText("Belum ada catatan pada tanggal ini.")


class QuickMenu(QWidget):
    """Panel kecil NekoPal dengan navigasi di sisi kiri."""

    def __init__(self) -> None:
        super().__init__(None)

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.resize(560, 680)
        self.setMinimumSize(500, 560)

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(8, 8, 8, 8)

        card = QFrame()
        card.setObjectName("menuCard")
        card.setStyleSheet(
            """
            QFrame#menuCard {
                background: rgba(246, 252, 247, 248);
                border: 1px solid rgba(58, 92, 66, 70);
                border-radius: 18px;
            }

            QLabel#titleLabel {
                color: #23452D;
                font-size: 19px;
                font-weight: 700;
                padding: 4px;
            }

            QLabel#pageTitle {
                color: #23452D;
                font-size: 18px;
                font-weight: 700;
            }

            QLabel#pageText {
                color: #5E7163;
                font-size: 12px;
            }

            QPushButton#navButton {
                background: transparent;
                color: #294D32;
                border: none;
                border-radius: 10px;
                padding: 10px 11px;
                text-align: left;
                font-size: 13px;
            }

            QPushButton#navButton:hover {
                background: rgba(90, 170, 105, 45);
            }

            QPushButton#navButton:checked {
                background: rgba(90, 170, 105, 80);
                font-weight: 700;
            }

            QScrollArea#settingsScroll {
                background: transparent;
                border: none;
            }

            QScrollArea#settingsScroll > QWidget > QWidget {
                background: transparent;
            }
            """
        )

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 14, 14, 14)
        card_layout.setSpacing(10)

        title = QLabel("🐾 NekoPal")
        title.setObjectName("titleLabel")
        card_layout.addWidget(title)

        body_layout = QHBoxLayout()
        body_layout.setSpacing(12)

        nav_frame = QFrame()
        nav_frame.setFixedWidth(125)
        nav_layout = QVBoxLayout(nav_frame)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(5)

        self.pages = QStackedWidget()
        self.nav_buttons: list[QPushButton] = []

        items = [
            ("💬", "Chat", "Chat AI akan ditambahkan setelah fitur lokal stabil."),
            ("🎵", "Music", "Pemutar musik lokal akan ditambahkan berikutnya."),
            ("📝", "Notes", ""),
            ("📅", "Calendar", "Kalender lokal akan dibuat setelah Notes."),
            ("⚙", "Settings", "Pengaturan skin, API key, dan folder musik."),
        ]

        for index, (icon, name, description) in enumerate(items):
            button = QPushButton(f"{icon}  {name}")
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda checked=False, page_index=index: self.open_page(page_index)
            )

            nav_layout.addWidget(button)
            self.nav_buttons.append(button)

            if name == "Chat":
                page = ChatPage()
            elif name == "Music":
                page = MusicPage()
            elif name == "Notes":
                page = NotesPage()
            elif name == "Calendar":
                page = CalendarPage()
            elif name == "Settings":
                settings_page = SettingsPage()

                settings_scroll = QScrollArea()
                settings_scroll.setObjectName("settingsScroll")
                settings_scroll.setWidgetResizable(True)
                settings_scroll.setFrameShape(QFrame.Shape.NoFrame)
                settings_scroll.setHorizontalScrollBarPolicy(
                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff
                )
                settings_scroll.setWidget(settings_page)
                page = settings_scroll
            else:
                page = QWidget()
                page_layout = QVBoxLayout(page)
                page_layout.setContentsMargins(14, 14, 14, 14)
                page_layout.setSpacing(10)

                page_title = QLabel(name)
                page_title.setObjectName("pageTitle")
                page_layout.addWidget(page_title)

                page_text = QLabel(description)
                page_text.setObjectName("pageText")
                page_text.setWordWrap(True)
                page_layout.addWidget(page_text)

                page_layout.addStretch()

            self.pages.addWidget(page)

        nav_layout.addStretch()

        body_layout.addWidget(nav_frame)
        body_layout.addWidget(self.pages, 1)

        card_layout.addLayout(body_layout)
        outer_layout.addWidget(card)

        self.open_page(0)

    def open_page(self, index: int) -> None:
        if index < 0 or index >= self.pages.count():
            return

        self.pages.setCurrentIndex(index)

        for button_index, button in enumerate(self.nav_buttons):
            button.setChecked(button_index == index)

        current_page = self.pages.currentWidget()
        if isinstance(current_page, ChatPage):
            current_page.refresh()
        elif isinstance(current_page, MusicPage):
            current_page.refresh()
        elif isinstance(current_page, NotesPage):
            current_page.load_notes()
        elif isinstance(current_page, CalendarPage):
            current_page.refresh()
        elif isinstance(current_page, SettingsPage):
            current_page.load_settings()
        elif isinstance(current_page, QScrollArea):
            scroll_widget = current_page.widget()
            if isinstance(scroll_widget, SettingsPage):
                scroll_widget.load_settings()

    def show_next_to(self, pet: QWidget) -> None:
        screen = QGuiApplication.screenAt(pet.frameGeometry().center())
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is None:
            return

        available = screen.availableGeometry()
        gap = 10

        right_x = pet.x() + pet.width() + gap
        left_x = pet.x() - self.width() - gap

        if right_x + self.width() <= available.right():
            x = right_x
        else:
            x = left_x

        y = pet.y() + (pet.height() - self.height()) // 2

        x = max(available.left(), min(x, available.right() - self.width() + 1))
        y = max(available.top(), min(y, available.bottom() - self.height() + 1))

        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


class PetWindow(QWidget):
    def __init__(self) -> None:
        super().__init__(None)

        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.pet_frames = load_pet_frames()
        self._frame_index = 0
        self.pet_pixmap = self.pet_frames[0]
        self.pet_icon = QIcon(self.pet_pixmap)

        frame_width = max(frame.width() for frame in self.pet_frames)
        frame_height = max(frame.height() for frame in self.pet_frames)

        self.pet_label = QLabel(self)
        self.pet_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pet_label.setPixmap(self.pet_pixmap)
        self.pet_label.setFixedSize(frame_width, frame_height)
        self.pet_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            True,
        )

        self.setFixedSize(frame_width, frame_height)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self._animation_timer = QTimer(self)
        self._animation_timer.setInterval(83)
        self._animation_timer.timeout.connect(self._next_animation_frame)
        self._animation_timer.start()

        self.quick_menu = QuickMenu()

        self._dragging = False
        self._drag_moved = False
        self._drag_offset = QPoint()
        self._last_global_position = QPoint()
        self._last_move_time = 0.0
        self._velocity = QPointF(0.0, 0.0)

        self._inertia_timer = QTimer(self)
        self._inertia_timer.setInterval(INERTIA_INTERVAL_MS)
        self._inertia_timer.timeout.connect(self._apply_inertia)

        self._auto_activity_timer = QTimer(self)
        self._auto_activity_timer.setInterval(AUTO_ACTIVITY_INTERVAL_MS)
        self._auto_activity_timer.timeout.connect(self._auto_activity)
        self._auto_activity_timer.start()

        self._move_animation = QPropertyAnimation(self, b"pos", self)
        self._move_animation.setDuration(650)
        self._move_animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._move_animation.finished.connect(self.save_position)

        self.restore_position()

    def _next_animation_frame(self) -> None:
        if len(self.pet_frames) <= 1:
            return

        self._frame_index = (self._frame_index + 1) % len(self.pet_frames)
        self.pet_pixmap = self.pet_frames[self._frame_index]
        self.pet_label.setPixmap(self.pet_pixmap)

    def current_screen_geometry(self):
        center = self.frameGeometry().center()
        screen = QGuiApplication.screenAt(center)
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen else None

    def clamp_position(self, desired: QPoint) -> QPoint:
        geometry = self.current_screen_geometry()
        if geometry is None:
            return desired

        min_x = geometry.left()
        max_x = geometry.right() - self.width() + 1
        min_y = geometry.top()
        max_y = geometry.bottom() - self.height() + 1

        return QPoint(
            max(min_x, min(desired.x(), max_x)),
            max(min_y, min(desired.y(), max_y)),
        )

    def restore_position(self) -> None:
        settings = read_settings()
        saved_position = settings.get("pet_position")

        if isinstance(saved_position, dict):
            try:
                desired = QPoint(
                    int(saved_position["x"]),
                    int(saved_position["y"]),
                )
                self.move(self.clamp_position(desired))
                return
            except (KeyError, TypeError, ValueError):
                pass

        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.move(100, 100)
            return

        available = screen.availableGeometry()
        margin = 24
        self.move(
            available.right() - self.width() - margin,
            available.bottom() - self.height() - margin,
        )

    def save_position(self) -> None:
        settings = read_settings()
        settings["pet_position"] = {"x": self.x(), "y": self.y()}
        write_settings(settings)

    def open_menu(self) -> None:
        self._inertia_timer.stop()
        self._move_animation.stop()

        if self.quick_menu.isVisible():
            self.quick_menu.close()
        else:
            self.quick_menu.show_next_to(self)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.open_menu()
            event.accept()
            return

        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._move_animation.stop()
            self._inertia_timer.stop()
            self.quick_menu.close()

            self._dragging = True
            self._drag_moved = False
            self._drag_offset = event.position().toPoint()
            self._last_global_position = event.globalPosition().toPoint()
            self._last_move_time = time.perf_counter()
            self._velocity = QPointF(0.0, 0.0)

            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self._dragging:
            super().mouseMoveEvent(event)
            return

        current_global = event.globalPosition().toPoint()
        desired = current_global - self._drag_offset

        if (current_global - self._last_global_position).manhattanLength() > 1:
            self._drag_moved = True

        now = time.perf_counter()
        delta_time = max(now - self._last_move_time, 0.001)
        delta = current_global - self._last_global_position

        raw_velocity = QPointF(
            delta.x() / delta_time,
            delta.y() / delta_time,
        )
        self._velocity = QPointF(
            (self._velocity.x() * 0.65) + (raw_velocity.x() * 0.35),
            (self._velocity.y() * 0.65) + (raw_velocity.y() * 0.35),
        )

        self.move(self.clamp_position(desired))

        self._last_global_position = current_global
        self._last_move_time = now

        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._dragging
        ):
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)

            speed = math.hypot(
                self._velocity.x(),
                self._velocity.y(),
            )

            if self._drag_moved and speed >= 150:
                self._inertia_timer.start()
            else:
                self._velocity = QPointF(0.0, 0.0)
                self.save_position()

            event.accept()
            return

        super().mouseReleaseEvent(event)

    def _apply_inertia(self) -> None:
        geometry = self.current_screen_geometry()
        if geometry is None:
            self._inertia_timer.stop()
            return

        delta_seconds = INERTIA_INTERVAL_MS / 1000.0
        next_x = self.x() + (self._velocity.x() * delta_seconds)
        next_y = self.y() + (self._velocity.y() * delta_seconds)

        min_x = geometry.left()
        max_x = geometry.right() - self.width() + 1
        min_y = geometry.top()
        max_y = geometry.bottom() - self.height() + 1

        velocity_x = self._velocity.x()
        velocity_y = self._velocity.y()

        if next_x < min_x:
            next_x = min_x
            velocity_x = abs(velocity_x) * BOUNCE_FACTOR
        elif next_x > max_x:
            next_x = max_x
            velocity_x = -abs(velocity_x) * BOUNCE_FACTOR

        if next_y < min_y:
            next_y = min_y
            velocity_y = abs(velocity_y) * BOUNCE_FACTOR
        elif next_y > max_y:
            next_y = max_y
            velocity_y = -abs(velocity_y) * BOUNCE_FACTOR

        self.move(round(next_x), round(next_y))

        self._velocity = QPointF(
            velocity_x * FRICTION,
            velocity_y * FRICTION,
        )

        speed = math.hypot(
            self._velocity.x(),
            self._velocity.y(),
        )
        if speed < 20:
            self._inertia_timer.stop()
            self._velocity = QPointF(0.0, 0.0)
            self.save_position()

    def _auto_activity(self) -> None:
        """
        Every 10 seconds, choose a light activity.

        The pet intentionally does not move every time, so it stays cute
        without constantly interrupting the user.
        """
        if (
            self._dragging
            or self._inertia_timer.isActive()
            or self.quick_menu.isVisible()
        ):
            return

        activity = random.choice(("idle", "idle", "idle", "move", "move"))
        if activity == "idle":
            return

        geometry = self.current_screen_geometry()
        if geometry is None:
            return

        delta_x = random.randint(-80, 80)
        delta_y = random.randint(-25, 25)

        target = self.clamp_position(
            QPoint(self.x() + delta_x, self.y() + delta_y)
        )

        if target == self.pos():
            return

        self._move_animation.stop()
        self._move_animation.setStartValue(self.pos())
        self._move_animation.setEndValue(target)
        self._move_animation.start()

    def closeEvent(self, event) -> None:
        self.save_position()
        self.quick_menu.close()
        super().closeEvent(event)


def build_tray_icon(app: QApplication, pet: PetWindow) -> QSystemTrayIcon:
    tray = QSystemTrayIcon(pet.pet_icon, app)
    tray.setToolTip(APP_NAME)

    menu = QMenu()

    toggle_action = QAction("Show / Hide Pet", menu)

    def toggle_pet() -> None:
        if pet.isVisible():
            pet.hide()
            pet.quick_menu.close()
        else:
            pet.show()
            pet.raise_()

    toggle_action.triggered.connect(toggle_pet)
    menu.addAction(toggle_action)

    open_menu_action = QAction("Open Menu", menu)

    def open_pet_menu() -> None:
        if not pet.isVisible():
            pet.show()
        pet.raise_()
        pet.open_menu()

    open_menu_action.triggered.connect(open_pet_menu)
    menu.addAction(open_menu_action)

    menu.addSeparator()

    exit_action = QAction("Exit NekoPal", menu)

    def exit_application() -> None:
        pet.save_position()
        tray.hide()
        app.quit()

    exit_action.triggered.connect(exit_application)
    menu.addAction(exit_action)

    tray.setContextMenu(menu)

    def tray_activated(reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            toggle_pet()

    tray.activated.connect(tray_activated)
    tray.show()
    return tray


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    pet = PetWindow()
    pet.show()

    # Keep this reference alive while the event loop is running.
    app.tray_icon = build_tray_icon(app, pet)  # type: ignore[attr-defined]

    # Membuat Ctrl+C di terminal dapat menutup aplikasi PySide6.
    signal.signal(signal.SIGINT, lambda *_: app.quit())

    app.signal_timer = QTimer(app)  # type: ignore[attr-defined]
    app.signal_timer.setInterval(200)  # type: ignore[attr-defined]
    app.signal_timer.timeout.connect(lambda: None)  # type: ignore[attr-defined]
    app.signal_timer.start()  # type: ignore[attr-defined]

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
