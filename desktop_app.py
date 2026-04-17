# ruff: noqa: E402
import json
import os
import sys
import traceback
from contextlib import suppress
from html import escape

from logger_config import (
    get_logger,
    resolve_writable_app_support_path,
    resolve_writable_log_path,
    setup_logging,
)

setup_logging()
logger = get_logger(__name__)
HISTORY_SCHEMA_VERSION = 2

logger.info("Application starting... Initializing environment.")
logger.info(f"Executable path: {sys.executable}")
logger.info(f"Current working directory: {os.getcwd()}")


def _prepend_to_path(directory):
    path_parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    if directory not in path_parts:
        os.environ["PATH"] = os.pathsep.join([directory, *path_parts])


def _find_bundled_binary(name):
    exe_dir = os.path.dirname(sys.executable)
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = [
        os.path.join(exe_dir, name),
        os.path.join(exe_dir, "_internal", name),
        os.path.join(exe_dir, "ffmpeg-bundle", name),
        os.path.join(exe_dir, "..", "Frameworks", name),
        os.path.join(exe_dir, "..", "Resources", name),
    ]
    if meipass:
        candidates.extend(
            [
                os.path.join(meipass, name),
                os.path.join(meipass, "ffmpeg-bundle", name),
            ]
        )

    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return None


if getattr(sys, "frozen", False):
    exe_dir = os.path.dirname(sys.executable)
    plugin_roots = [
        os.path.normpath(os.path.join(exe_dir, "..", "Frameworks", "PyQt6", "Qt6", "plugins")),
        os.path.join(exe_dir, "_internal", "PyQt6", "Qt6", "plugins"),
        os.path.join(exe_dir, "PyQt6", "Qt6", "plugins"),
    ]
    for plugin_root in plugin_roots:
        if os.path.isdir(plugin_root):
            os.environ.setdefault("QT_PLUGIN_PATH", plugin_root)
            os.environ.setdefault(
                "QT_QPA_PLATFORM_PLUGIN_PATH",
                os.path.join(plugin_root, "platforms"),
            )
            logger.info("Using Qt plugin path: %s", plugin_root)
            break

from PyQt6.QtCore import QObject, QSignalBlocker, Qt, QThread, QUrl, pyqtSignal, pyqtSlot  # noqa: E402
from PyQt6.QtGui import QAction  # noqa: E402
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer  # noqa: E402
from PyQt6.QtNetwork import QNetworkInformation  # noqa: E402,F401
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QSlider,
    QSpinBox,
    QStyle,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)  # noqa: E402

if getattr(sys, "frozen", False):
    try:
        from pydub import AudioSegment, utils as pydub_utils

        ffmpeg_path = _find_bundled_binary("ffmpeg")
        ffprobe_path = _find_bundled_binary("ffprobe")

        for tool_path in (ffmpeg_path, ffprobe_path):
            if tool_path:
                _prepend_to_path(os.path.dirname(tool_path))

        if ffmpeg_path:
            AudioSegment.converter = ffmpeg_path
            logger.info("Using bundled ffmpeg: %s", ffmpeg_path)

        if ffprobe_path:
            pydub_utils.get_prober_name = lambda: ffprobe_path
            logger.info("Using bundled ffprobe: %s", ffprobe_path)
        else:
            logger.warning("Bundled ffprobe not found; compressed formats may fail to open.")
    except Exception as e:
        logger.warning("Failed to configure bundled media tools: %s", e)

import smart_join  # noqa: E402
import smart_slice  # noqa: E402


class LogStream(QObject):
    new_text = pyqtSignal(str)

    def write(self, text):
        self.new_text.emit(str(text))

    def flush(self):
        pass

    def fileno(self):
        return 1


class WorkerThread(QThread):
    finished_signal = pyqtSignal(int)
    progress_signal = pyqtSignal(int, str)  # current_index, filename

    def __init__(self, func, *args, batch_list=None, **kwargs):
        super().__init__()
        self.func = func
        self.args = args
        self.kwargs = kwargs
        self.batch_list = batch_list

    def run(self):
        try:
            if self.batch_list:
                for i, item in enumerate(self.batch_list):
                    self.progress_signal.emit(i + 1, item)
                    # If it's a batch, we replace the first argument with the current item
                    current_args = list(self.args)
                    current_args[0] = item
                    result = self.func(*current_args, **self.kwargs)
                    if result == -1:
                        raise RuntimeError(f"{self.func.__name__} failed for {item}")
                self.finished_signal.emit(0)
            else:
                result = self.func(*self.args, **self.kwargs)
                if result == -1:
                    raise RuntimeError(f"{self.func.__name__} failed")
                self.finished_signal.emit(0)
        except Exception as e:
            err_msg = str(e)
            logger.exception(f"Execution Error: {err_msg}")
            if "Permission denied" in err_msg:
                logger.info(
                    "TIP: The folder you selected might be read-only or owned by 'root' (System). Try creating a brand new output folder or simply use your Desktop/Documents!"
                )
            self.finished_signal.emit(-1)


class AudioChunkerApp(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Audio Chunker")
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint)
        self.resize(488, 596)

        try:
            self.media_player = QMediaPlayer()
            self.audio_output = QAudioOutput()
            self.media_player.setAudioOutput(self.audio_output)
        except Exception as e:
            logger.error(f"Failed to initialize QMediaPlayer: {e}")
            self.media_player = None
            self.audio_output = None
        if self.media_player is None:
            logger.info("Media player not available during init")
        else:
            logger.info("Media player initialized")
        self.chunks = []
        self.current_chunk_idx = -1
        # Only connect playback signals if media player initialized successfully
        if self.media_player is not None:
            try:
                self.media_player.positionChanged.connect(self.update_playback_position)
                self.media_player.durationChanged.connect(self.update_duration)
                self.media_player.playbackStateChanged.connect(self.update_play_button_text)
            except Exception as e:
                logger.warning(f"Error connecting media player signals: {e}")

        # Styling
        self.setStyleSheet("""
            QMainWindow {
                background-color: #1c1c1e;
            }
            QWidget {
                background: transparent;
                color: #e5e5e7;
                font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Helvetica Neue";
                font-size: 13px;
            }
            QLabel {
                background: transparent;
                color: #e5e5e7;
                font-weight: normal;
            }
            QCheckBox {
                background: transparent;
                color: #e5e5e7;
                spacing: 6px;
            }
            QGroupBox {
                border: none;
                border-radius: 10px;
                margin-top: 14px;
                padding: 14px 12px 12px 12px;
                background-color: #2c2c2e;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 14px;
                padding: 0 4px;
                font-size: 11px;
                font-weight: 500;
                color: #8e8e93;
            }
            QGroupBox#sliceGroup, QGroupBox#joinGroup, QGroupBox#logsGroup {
                border: none;
                background-color: #2c2c2e;
            }
            QGroupBox#sliceGroup::title, QGroupBox#joinGroup::title, QGroupBox#logsGroup::title {
                color: #5f8fbe;
            }
            QLineEdit, QSpinBox {
                background-color: #1c1c1e;
                border: 1px solid #3a3a3c;
                border-radius: 6px;
                padding: 5px 8px;
                color: #e5e5e7;
                font-size: 13px;
                selection-background-color: #5f8fbe;
            }
            QLineEdit:focus, QSpinBox:focus {
                border: 1px solid #5f8fbe;
            }
            QLineEdit::placeholder {
                color: #636366;
            }
            QSpinBox::up-button, QSpinBox::down-button {
                width: 0px;
                border: none;
                background: transparent;
            }
            QSlider::groove:horizontal {
                background: #48484a;
                height: 3px;
                border-radius: 1px;
            }
            QSlider::handle:horizontal {
                background: #ffffff;
                width: 14px;
                height: 14px;
                margin: -6px 0;
                border-radius: 7px;
            }
            QSlider::sub-page:horizontal {
                background: #5f8fbe;
                border-radius: 1px;
            }
            QPushButton {
                background-color: #3a3a3c;
                color: #e5e5e7;
                border: none;
                border-radius: 6px;
                padding: 7px 14px;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #48484a;
            }
            QPushButton:pressed {
                background-color: #2c2c2e;
            }
            QPushButton:checked {
                background-color: #5f8fbe;
                color: #ffffff;
            }
            QPushButton:disabled {
                background-color: #2c2c2e;
                color: #48484a;
            }
            QPushButton#btnAction {
                background-color: #5f8fbe;
                color: #ffffff;
                font-weight: 600;
                padding: 8px 14px;
                border-radius: 8px;
            }
            QPushButton#btnAction:hover {
                background-color: #74a2cb;
            }
            QPushButton#btnAction:pressed {
                background-color: #4d79a4;
            }
            QPushButton#btnAction:disabled {
                background-color: #293949;
                color: #667a8f;
            }
            QPushButton#btnFolder {
                background-color: transparent;
                color: #636366;
                border: none;
                padding: 5px;
                font-size: 14px;
            }
            QPushButton#btnFolder:hover {
                color: #aeaeb2;
            }
            QPushButton#btnPreview {
                background-color: #3a3a3c;
                color: #e5e5e7;
                border: none;
                border-radius: 6px;
                padding: 5px 0px;
                font-size: 13px;
            }
            QPushButton#btnPreview:hover {
                background-color: #48484a;
            }
            QPushButton#btnPreview:disabled {
                background-color: #2c2c2e;
                color: #48484a;
            }
            QTextEdit {
                background-color: #1c1c1e;
                border: 1px solid #3a3a3c;
                border-radius: 6px;
                color: #98f07f;
                font-family: 'SF Mono', 'Menlo', monospace;
                font-size: 11px;
                padding: 8px;
            }
            QToolTip {
                background-color: #3a3a3c;
                color: #e5e5e7;
                border: none;
                border-radius: 6px;
                padding: 6px 8px;
                font-size: 12px;
            }
        """)

        self.history_path = resolve_writable_app_support_path("history.json")

        # Load history
        self.history = self.load_history()
        logger.info("History loaded from %s", self.history_path)

        # Defer preview autoload until the preview widgets exist.
        slice_out = self.history.get("slice_out")
        self._pending_preview_folder = None
        if slice_out:
            self._pending_preview_folder = self.resolve_slice_preview_folder(
                slice_out,
                self.history.get("slice_in", ""),
            )

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(16, 8, 16, 16)
        main_layout.setSpacing(10)

        # ====== Slice Block ======
        slice_group = QGroupBox("Slice Audio")
        slice_group.setObjectName("sliceGroup")
        slice_layout = QVBoxLayout(slice_group)
        slice_layout.setContentsMargins(12, 10, 12, 12)
        slice_layout.setSpacing(7)

        self.chk_batch_slice = QCheckBox("Batch process multiple files")
        self.chk_batch_slice.setChecked(self.history.get("slice_batch", False))
        self.chk_batch_slice.stateChanged.connect(self.toggle_batch_slice)
        self.chk_batch_slice.stateChanged.connect(self.save_history)
        slice_layout.addWidget(self.chk_batch_slice)

        slice_in_h = QHBoxLayout()
        slice_in_h.setSpacing(6)
        lbl_slice_in = QLabel("Input")
        lbl_slice_in.setFixedWidth(84)
        self.slice_in_input = QLineEdit(self.history.get("slice_in", ""))
        self.slice_in_input.setPlaceholderText("Use folder icon to browse...")
        self.slice_in_input.textChanged.connect(self.save_history)
        btn_open_slice_in = self.create_file_browse_button(self.slice_in_input)
        slice_in_h.addWidget(lbl_slice_in)
        slice_in_h.addWidget(self.slice_in_input)
        slice_in_h.addWidget(btn_open_slice_in)
        slice_layout.addLayout(slice_in_h)

        slice_out_h = QHBoxLayout()
        slice_out_h.setSpacing(6)
        lbl_slice_out = QLabel("Output")
        lbl_slice_out.setFixedWidth(84)
        self.slice_out_input = QLineEdit(self.history.get("slice_out", ""))
        self.slice_out_input.setPlaceholderText("Will be created automatically...")
        self.slice_out_input.textChanged.connect(self.save_history)
        # Note: Appends standard folder
        btn_open_slice_out = self.create_dir_browse_button(self.slice_out_input, "ready_files")
        slice_out_h.addWidget(lbl_slice_out)
        slice_out_h.addWidget(self.slice_out_input)
        slice_out_h.addWidget(btn_open_slice_out)
        slice_layout.addLayout(slice_out_h)

        silence_settings_widget = QWidget()
        silence_settings_layout = QVBoxLayout(silence_settings_widget)
        silence_settings_layout.setContentsMargins(0, 2, 0, 0)
        silence_settings_layout.setSpacing(4)

        # Settings for Target Length
        size_h = QHBoxLayout()
        self.lbl_size = QLabel("Target Chunk Length (s):")
        self.lbl_size.setToolTip("Preferred chunk length.\nThe actual cut moves to the nearest valid pause.")
        self.slider_size = QSlider(Qt.Orientation.Horizontal)
        self.slider_size.setRange(10, 3600)
        self.slider_size.setSingleStep(1)
        self.slider_size.setValue(self.history.get("slice_target_length_s", 120))

        self.input_size = QSpinBox()
        self.input_size.setRange(10, 3600)
        self.input_size.setSuffix(" s")
        self.input_size.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.input_size.setFixedWidth(70)
        self.input_size.setValue(self.history.get("slice_target_length_s", 120))
        self.bind_slider_and_spinbox(self.slider_size, self.input_size)
        self.lbl_size.setFixedWidth(138)

        size_h.addWidget(self.lbl_size)
        size_h.addWidget(self.slider_size)
        size_h.addWidget(self.input_size)
        silence_settings_layout.addLayout(size_h)

        # Minimum pause used for cut placement
        cut_pause_h = QHBoxLayout()
        self.lbl_silence = QLabel("Min Pause for Cut (ms):")
        self.lbl_silence.setToolTip(
            "Shortest pause that can be used as a cut point.\nLonger values reduce risky cuts on tiny gaps."
        )
        self.slider_silence = QSlider(Qt.Orientation.Horizontal)
        self.slider_silence.setRange(0, 2000)
        self.slider_silence.setSingleStep(10)
        self.slider_silence.setValue(self.history.get("slice_min_pause_ms", 200))
        self.input_silence = QSpinBox()
        self.input_silence.setRange(0, 2000)
        self.input_silence.setSuffix(" ms")
        self.input_silence.setSingleStep(10)
        self.input_silence.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.input_silence.setFixedWidth(84)
        self.input_silence.setValue(self.history.get("slice_min_pause_ms", 200))
        self.bind_slider_and_spinbox(self.slider_silence, self.input_silence)
        self.lbl_silence.setFixedWidth(138)
        cut_pause_h.addWidget(self.lbl_silence)
        cut_pause_h.addWidget(self.slider_silence)
        cut_pause_h.addWidget(self.input_silence)
        silence_settings_layout.addLayout(cut_pause_h)

        # Threshold used to detect pauses
        thresh_h = QHBoxLayout()
        self.lbl_thresh = QLabel("Pause Threshold (dB):")
        self.lbl_thresh.setToolTip("How quiet a region must be to count as a pause.\nLower values are stricter.")
        self.slider_thresh = QSlider(Qt.Orientation.Horizontal)
        self.slider_thresh.setRange(-100, -10)
        self.slider_thresh.setSingleStep(1)
        self.slider_thresh.setValue(self.history.get("slice_pause_threshold_db", -16))
        self.input_thresh = QSpinBox()
        self.input_thresh.setRange(-100, -10)
        self.input_thresh.setSuffix(" dB")
        self.input_thresh.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.input_thresh.setFixedWidth(78)
        self.input_thresh.setValue(self.history.get("slice_pause_threshold_db", -16))
        self.bind_slider_and_spinbox(self.slider_thresh, self.input_thresh)
        self.lbl_thresh.setFixedWidth(138)
        thresh_h.addWidget(self.lbl_thresh)
        thresh_h.addWidget(self.slider_thresh)
        thresh_h.addWidget(self.input_thresh)
        silence_settings_layout.addLayout(thresh_h)

        compression_label = QLabel("Pause Compression")
        compression_label.setStyleSheet("font-size: 11px; color: #8e8e93; font-weight: 600;")
        silence_settings_layout.addWidget(compression_label)

        compress_min_value = max(100, min(5000, self.history.get("slice_pause_compress_min_ms", 400)))
        shorten_by_value = max(0, min(compress_min_value, self.history.get("slice_pause_shorten_ms", 0)))

        compress_min_h = QHBoxLayout()
        self.lbl_compress_min = QLabel("Compress pauses over (ms):")
        self.lbl_compress_min.setToolTip(
            "Only pauses at or above this length will be shortened.\nUse higher values to affect only long pauses."
        )
        self.slider_compress_min = QSlider(Qt.Orientation.Horizontal)
        self.slider_compress_min.setRange(100, 5000)
        self.slider_compress_min.setSingleStep(50)
        self.slider_compress_min.setPageStep(50)
        self.slider_compress_min.setValue(compress_min_value)
        self.input_compress_min = QSpinBox()
        self.input_compress_min.setRange(100, 5000)
        self.input_compress_min.setSuffix(" ms")
        self.input_compress_min.setSingleStep(50)
        self.input_compress_min.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.input_compress_min.setFixedWidth(84)
        self.input_compress_min.setValue(compress_min_value)
        self.bind_slider_and_spinbox(
            self.slider_compress_min,
            self.input_compress_min,
            step=50,
            on_change=self.update_pause_compression_limits,
        )
        self.lbl_compress_min.setFixedWidth(138)
        compress_min_h.addWidget(self.lbl_compress_min)
        compress_min_h.addWidget(self.slider_compress_min)
        compress_min_h.addWidget(self.input_compress_min)
        silence_settings_layout.addLayout(compress_min_h)

        compress_by_h = QHBoxLayout()
        self.lbl_compress_by = QLabel("Shorten pauses by (ms):")
        self.lbl_compress_by.setToolTip(
            "How much to remove from the center of each eligible pause.\n0 ms keeps pauses unchanged."
        )
        self.slider_compress_by = QSlider(Qt.Orientation.Horizontal)
        self.slider_compress_by.setRange(0, compress_min_value)
        self.slider_compress_by.setSingleStep(10)
        self.slider_compress_by.setPageStep(10)
        self.slider_compress_by.setValue(shorten_by_value)
        self.input_compress_by = QSpinBox()
        self.input_compress_by.setRange(0, compress_min_value)
        self.input_compress_by.setSuffix(" ms")
        self.input_compress_by.setSingleStep(10)
        self.input_compress_by.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.input_compress_by.setFixedWidth(84)
        self.input_compress_by.setValue(shorten_by_value)
        self.bind_slider_and_spinbox(self.slider_compress_by, self.input_compress_by, step=10)
        self.update_pause_compression_limits(compress_min_value)
        self.lbl_compress_by.setFixedWidth(138)
        compress_by_h.addWidget(self.lbl_compress_by)
        compress_by_h.addWidget(self.slider_compress_by)
        compress_by_h.addWidget(self.input_compress_by)
        silence_settings_layout.addLayout(compress_by_h)

        slice_layout.addWidget(silence_settings_widget)

        logger.info("Slice block (including pause settings) built")

        self.btn_slice = QPushButton("Start Slicing")
        self.btn_slice.setObjectName("btnAction")
        self.btn_slice.clicked.connect(self.run_slice)
        slice_layout.addWidget(self.btn_slice)

        self.lbl_batch_progress = QLabel("Processing: 0/0")
        self.lbl_batch_progress.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_batch_progress.setHidden(True)
        slice_layout.addWidget(self.lbl_batch_progress)

        self.lbl_chunks_status = QLabel("No chunks loaded")
        self.lbl_chunks_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_chunks_status.setStyleSheet("font-size: 11px; color: #636366;")
        slice_layout.addWidget(self.lbl_chunks_status)

        preview_widget = QWidget()
        preview_layout = QHBoxLayout(preview_widget)
        preview_layout.setContentsMargins(0, 2, 0, 0)
        preview_layout.setSpacing(4)

        self.btn_prev = QPushButton("⏮")
        self.btn_prev.setObjectName("btnPreview")
        self.btn_prev.setFixedWidth(36)
        self.btn_prev.clicked.connect(self.prev_chunk)

        self.btn_play = QPushButton("▶")
        self.btn_play.setObjectName("btnPreview")
        self.btn_play.setFixedWidth(36)
        self.btn_play.clicked.connect(self.toggle_playback)

        self.btn_next = QPushButton("⏭")
        self.btn_next.setObjectName("btnPreview")
        self.btn_next.setFixedWidth(36)
        self.btn_next.clicked.connect(self.next_chunk)

        self.lbl_chunk_name = QLabel("No chunk selected")
        self.lbl_chunk_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_chunk_name.setMinimumWidth(120)
        self.lbl_chunk_name.setStyleSheet("font-size: 11px; color: #636366;")

        preview_layout.addWidget(self.btn_prev)
        preview_layout.addWidget(self.btn_play)
        preview_layout.addWidget(self.btn_next)
        preview_layout.addWidget(self.lbl_chunk_name)
        preview_layout.addStretch()

        slice_layout.addWidget(preview_widget)
        main_layout.addWidget(slice_group)

        # ====== Join Block ======
        join_group = QGroupBox("Join Chunks")
        join_group.setObjectName("joinGroup")
        join_layout = QVBoxLayout(join_group)
        join_layout.setContentsMargins(12, 10, 12, 12)
        join_layout.setSpacing(7)

        self.chk_add_markers = QCheckBox("Add segment markers")
        self.chk_add_markers.setChecked(True)
        join_layout.addWidget(self.chk_add_markers)

        join_in_h = QHBoxLayout()
        join_in_h.setSpacing(6)
        lbl_join_in = QLabel("Input")
        lbl_join_in.setFixedWidth(84)
        self.join_in_input = QLineEdit(self.history.get("join_in", ""))
        self.join_in_input.setPlaceholderText("Browse for chunks...")
        self.join_in_input.textChanged.connect(self.save_history)
        btn_open_join_in = self.create_dir_browse_button(self.join_in_input)
        join_in_h.addWidget(lbl_join_in)
        join_in_h.addWidget(self.join_in_input)
        join_in_h.addWidget(btn_open_join_in)
        join_layout.addLayout(join_in_h)

        join_file_h = QHBoxLayout()
        join_file_h.setSpacing(6)
        lbl_join_file = QLabel("Filename")
        lbl_join_file.setFixedWidth(84)
        self.join_filename_input = QLineEdit("final_audio.wav")
        self.join_filename_input.setPlaceholderText("e.g. final_audio.wav")
        join_file_h.addWidget(lbl_join_file)
        join_file_h.addWidget(self.join_filename_input)
        join_layout.addLayout(join_file_h)

        join_out_h = QHBoxLayout()
        join_out_h.setSpacing(6)
        lbl_join_out = QLabel("Output")
        lbl_join_out.setFixedWidth(84)
        self.join_out_input = QLineEdit(self.history.get("join_out", ""))
        self.join_out_input.setPlaceholderText("Will be created automatically...")
        self.join_out_input.textChanged.connect(self.save_history)
        # Note: Appends standard folder
        btn_open_join_out = self.create_dir_browse_button(self.join_out_input, "joined_files")
        join_out_h.addWidget(lbl_join_out)
        join_out_h.addWidget(self.join_out_input)
        join_out_h.addWidget(btn_open_join_out)
        join_layout.addLayout(join_out_h)

        self.btn_join = QPushButton("Start Joining")
        self.btn_join.setObjectName("btnAction")
        self.btn_join.clicked.connect(self.run_join)
        join_layout.addWidget(self.btn_join)
        main_layout.addWidget(join_group)

        # ====== Console ======
        logs_group = QGroupBox("Logs")
        logs_group.setObjectName("logsGroup")
        logs_layout = QVBoxLayout(logs_group)
        logs_layout.setContentsMargins(10, 8, 10, 10)
        self.console = QTextEdit()
        self.console.setReadOnly(True)
        self.console.setMinimumHeight(92)
        self.console.setMaximumHeight(112)
        self.append_console_message(
            "Awaiting commands...\nClosing the window will minimize the app to the Menu Bar.",
            color="#b7bec7",
        )
        logs_layout.addWidget(self.console)
        main_layout.addWidget(logs_group)

        self.worker = None
        self.init_tray_icon()

        # Redirect standard output to our GUI console!
        self.log_stream = LogStream()
        self.log_stream.new_text.connect(self.log)
        sys.stdout = self.log_stream
        sys.stderr = self.log_stream
        setup_logging(log_file=resolve_writable_log_path("AudioChunker_app.log"))
        logger.info("GUI logging connected.")

        if self._pending_preview_folder:
            self.load_chunks_for_preview(self._pending_preview_folder)
            self._pending_preview_folder = None

    def bind_slider_and_spinbox(self, slider, spinbox, step=None, on_change=None):
        effective_step = max(1, step or spinbox.singleStep() or 1)

        def snap_value(value):
            minimum = spinbox.minimum()
            maximum = spinbox.maximum()
            snapped = minimum + round((value - minimum) / effective_step) * effective_step
            return max(minimum, min(maximum, snapped))

        def sync_from_slider(value):
            snapped = snap_value(value)
            with QSignalBlocker(slider):
                slider.setValue(snapped)
            with QSignalBlocker(spinbox):
                spinbox.setValue(snapped)
            if on_change is not None:
                on_change(snapped)
            self.save_history()

        def sync_from_spinbox(value):
            snapped = snap_value(value)
            with QSignalBlocker(spinbox):
                spinbox.setValue(snapped)
            with QSignalBlocker(slider):
                slider.setValue(snapped)
            if on_change is not None:
                on_change(snapped)
            self.save_history()

        slider.valueChanged.connect(sync_from_slider)
        spinbox.valueChanged.connect(sync_from_spinbox)
        sync_from_spinbox(spinbox.value())

    def update_pause_compression_limits(self, max_shorten_ms):
        max_shorten_ms = max(0, int(max_shorten_ms))

        if not hasattr(self, "slider_compress_by") or not hasattr(self, "input_compress_by"):
            return

        self.slider_compress_by.setMaximum(max_shorten_ms)
        self.input_compress_by.setMaximum(max_shorten_ms)

        if self.input_compress_by.value() > max_shorten_ms:
            self.input_compress_by.setValue(max_shorten_ms)

    def create_file_browse_button(self, line_edit, filter="Audio Files (*.wav *.mp3 *.m4a *.flac);;All Files (*)"):
        btn = QPushButton("…")
        btn.setObjectName("btnFolder")
        btn.setFixedWidth(32)
        btn.clicked.connect(lambda *_: self.browse_file(line_edit, filter))
        return btn

    def create_dir_browse_button(self, line_edit, append_subfolder=None):
        btn = QPushButton("…")
        btn.setObjectName("btnFolder")
        btn.setFixedWidth(32)
        btn.clicked.connect(lambda *_: self.browse_directory(line_edit, append_subfolder))
        return btn

    def browse_file(self, line_edit, filter):
        try:
            if self.chk_batch_slice.isChecked():
                files, _ = QFileDialog.getOpenFileNames(self, "Select Input Files", "", filter)
                if files:
                    line_edit.setText(";".join(files))
            else:
                file_path, _ = QFileDialog.getOpenFileName(self, "Select Input File", "", filter)
                if file_path:
                    line_edit.setText(file_path)
        except Exception as e:
            logger.exception("Browse file failed: %s", e)
            self.show_error_banner(f"Failed to open file picker: {e}")

    def browse_directory(self, line_edit, append_subfolder=None):
        try:
            dir_path = QFileDialog.getExistingDirectory(self, "Select Base Directory")
            if dir_path:
                final_path = os.path.join(dir_path, append_subfolder) if append_subfolder else dir_path
                final_path = os.path.normpath(final_path)
                line_edit.setText(final_path)
        except Exception as e:
            logger.exception("Browse directory failed: %s", e)
            self.show_error_banner(f"Failed to open directory picker: {e}")

    def load_history(self):
        defaults = {
            "schema_version": HISTORY_SCHEMA_VERSION,
            "slice_in": "",
            "slice_out": "",
            "slice_batch": False,
            "slice_target_length_s": 120,
            "slice_min_pause_ms": 200,
            "slice_pause_threshold_db": -20,
            "slice_pause_compress_min_ms": 100,
            "slice_pause_shorten_ms": 0,
            "join_in": "",
            "join_out": "",
        }

        if os.path.exists(self.history_path):
            try:
                if os.path.getsize(self.history_path) == 0:
                    return defaults
                with open(self.history_path, encoding="utf-8") as f:
                    data = json.load(f)

                if data.get("schema_version") != HISTORY_SCHEMA_VERSION:
                    return defaults

                merged = defaults.copy()
                merged.update(data)
                return merged
            except Exception as e:
                logger.warning("Failed to read history from %s: %s", self.history_path, e)
                return defaults
        return defaults

    def save_history(self, *_args):
        history = {
            "schema_version": HISTORY_SCHEMA_VERSION,
            "slice_in": self.slice_in_input.text().strip(),
            "slice_out": self.slice_out_input.text().strip(),
            "slice_batch": self.chk_batch_slice.isChecked() if hasattr(self, "chk_batch_slice") else False,
            "slice_target_length_s": self.input_size.value() if hasattr(self, "input_size") else 120,
            "slice_min_pause_ms": self.input_silence.value() if hasattr(self, "input_silence") else 200,
            "slice_pause_threshold_db": self.input_thresh.value() if hasattr(self, "input_thresh") else -16,
            "slice_pause_compress_min_ms": self.input_compress_min.value()
            if hasattr(self, "input_compress_min")
            else 400,
            "slice_pause_shorten_ms": self.input_compress_by.value() if hasattr(self, "input_compress_by") else 0,
            "join_in": self.join_in_input.text().strip() if hasattr(self, "join_in_input") else "",
            "join_out": self.join_out_input.text().strip() if hasattr(self, "join_out_input") else "",
        }
        try:
            with open(self.history_path, "w", encoding="utf-8") as f:
                json.dump(history, f)
        except Exception as e:
            logger.exception("Failed to save history to %s: %s", self.history_path, e)

    def init_tray_icon(self):
        self.tray_icon = QSystemTrayIcon(self)
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DriveCDIcon)
        self.tray_icon.setIcon(icon)

        tray_menu = QMenu()

        show_action = QAction("Show Window", self)
        show_action.triggered.connect(self.showNormal)
        tray_menu.addAction(show_action)

        hide_action = QAction("Minimize to Tray", self)
        hide_action.triggered.connect(self.hide)
        tray_menu.addAction(hide_action)

        tray_menu.addSeparator()

        quit_action = QAction("Quit Everything", self)
        quit_action.triggered.connect(QApplication.instance().quit)
        tray_menu.addAction(quit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()

        # If multimedia unavailable, disable preview controls so UI doesn't rely on missing backend
        if getattr(self, "media_player", None) is None:
            try:
                self.btn_prev.setEnabled(False)
                self.btn_play.setEnabled(False)
                self.btn_next.setEnabled(False)
                self.lbl_chunks_status.setText("Media preview disabled (multimedia backend missing)")
                logger.info("Multimedia backend not available — preview disabled.")
            except Exception:
                # If preview widgets aren't created yet, ignore
                pass

    def toggle_playback(self):
        if self.media_player is None:
            self.show_error_banner("Media player unavailable in this build. Preview disabled.")
            return
        if self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.media_player.pause()
            self.btn_play.setText("▶")
        else:
            self.play_current()

    def play_current(self):
        if self.media_player is None:
            self.show_error_banner("Media player unavailable in this build. Preview disabled.")
            return
        if self.current_chunk_idx < 0 or not self.chunks:
            return

        chunk_path = self.chunks[self.current_chunk_idx]
        self.media_player.setSource(QUrl.fromLocalFile(chunk_path))
        self.media_player.play()
        self.btn_play.setText("⏸")
        self.lbl_chunk_name.setText(os.path.basename(chunk_path))

    def prev_chunk(self):
        if not self.chunks:
            return
        self.current_chunk_idx = (self.current_chunk_idx - 1) % len(self.chunks)
        self.play_current()

    def next_chunk(self):
        if not self.chunks:
            return
        self.current_chunk_idx = (self.current_chunk_idx + 1) % len(self.chunks)
        self.play_current()

    def update_playback_position(self, position):
        pass

    def update_duration(self, duration):
        pass

    def update_play_button_text(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.btn_play.setText("⏸")
        else:
            self.btn_play.setText("▶")

    def show_error_banner(self, message):
        # Append an error message to the console widget (QTextEdit)
        try:
            self.append_console_message(f"ERROR: {message}", color="#ff7b72")
        except Exception:
            logger.error(message)

    def append_console_message(self, text, color=None, bold=False):
        if not text:
            return

        safe_text = escape(str(text)).replace("\n", "<br>")
        color = color or "#98f07f"
        weight = "600" if bold else "400"
        self.console.append(f'<span style="color:{color}; font-weight:{weight};">{safe_text}</span>')
        self.console.ensureCursorVisible()

    def log(self, text):
        """Append stdout/stderr text to the GUI console."""
        try:
            if text is None:
                return
            s = str(text)
            # Avoid filling console with empty lines
            if s.strip() == "":
                return

            upper = s.upper()
            is_final_success = "PROCESS COMPLETED SUCCESSFULLY!" in upper
            is_final_failure = "PROCESS FAILED" in upper

            if is_final_success:
                color = "#7dff6b"
            elif is_final_failure:
                color = "#ff5f56"
            elif "CRITICAL" in upper or "ERROR" in upper:
                color = "#ff7b72"
            elif "WARNING" in upper or "WARN" in upper:
                color = "#ffd166"
            elif "DONE" in upper or "SUCCESS" in upper or "COMPLETED" in upper or "INFO" in upper:
                color = "#98f07f"
            else:
                color = "#cfd6dd"

            self.append_console_message(s, color=color, bold=is_final_success or is_final_failure)
        except Exception:
            with suppress(Exception):
                logger.info(text)

    def folder_has_chunks(self, folder):
        if not folder or not os.path.isdir(folder):
            return False

        return any(
            entry.lower().endswith((".wav", ".mp3", ".m4a", ".flac", ".ogg")) and not entry.startswith(".")
            for entry in os.listdir(folder)
        )

    def resolve_slice_preview_folder(self, base_folder, source_input=""):
        if not base_folder:
            return base_folder

        if self.folder_has_chunks(base_folder):
            return base_folder

        input_files = [item.strip() for item in source_input.split(";") if item.strip()]
        if input_files:
            preview_folder = smart_slice.resolve_output_folder(input_files[-1], base_folder)
            if self.folder_has_chunks(preview_folder):
                return preview_folder

        if not os.path.isdir(base_folder):
            return base_folder

        candidate_folders = []
        for entry in os.listdir(base_folder):
            entry_path = os.path.join(base_folder, entry)
            if os.path.isdir(entry_path) and self.folder_has_chunks(entry_path):
                candidate_folders.append(entry_path)

        if candidate_folders:
            return max(candidate_folders, key=os.path.getmtime)

        return base_folder

    def load_chunks_for_preview(self, folder):
        if not folder:
            self.chunks = []
            self.current_chunk_idx = -1
            self.lbl_chunks_status.setText("No output folder specified")
            self.lbl_chunk_name.setText("No chunk selected")
            self.btn_prev.setEnabled(False)
            self.btn_next.setEnabled(False)
            return

        if not os.path.exists(folder):
            self.chunks = []
            self.current_chunk_idx = -1
            self.lbl_chunks_status.setText(f"Folder not found: {os.path.basename(folder)}")
            self.lbl_chunk_name.setText("No chunk selected")
            self.btn_prev.setEnabled(False)
            self.btn_next.setEnabled(False)
            return

        self.chunks = sorted(
            [
                os.path.join(folder, f)
                for f in os.listdir(folder)
                if f.lower().endswith((".wav", ".mp3", ".m4a", ".flac", ".ogg")) and not f.startswith(".")
            ]
        )

        if self.chunks:
            self.current_chunk_idx = 0
            self.lbl_chunks_status.setText(f"{len(self.chunks)} chunks loaded from {os.path.basename(folder)}")
            self.lbl_chunk_name.setText(os.path.basename(self.chunks[0]))
            self.btn_prev.setEnabled(len(self.chunks) > 1)
            self.btn_next.setEnabled(len(self.chunks) > 1)
        else:
            self.chunks = []
            self.current_chunk_idx = -1
            self.lbl_chunks_status.setText("No chunks found")
            self.lbl_chunk_name.setText("No chunk selected")
            self.btn_prev.setEnabled(False)
            self.btn_next.setEnabled(False)

    def run_slice(self):
        in_text = self.slice_in_input.text().strip()
        out_folder = self.slice_out_input.text().strip()

        if not in_text or not out_folder:
            logger.error("Please select both Input File(s) and Output Folder first.")
            return

        # Handle batch vs single
        if self.chk_batch_slice.isChecked():
            in_list = in_text.split(";")
            # Basic validation for empty strings resulting from trailing semicolons
            in_list = [f.strip() for f in in_list if f.strip()]
        else:
            in_list = [in_text]

        logger.info(f"Starting Slice Module (Batch: {len(in_list)} files)")
        self.btn_slice.setEnabled(False)
        self.btn_join.setEnabled(False)

        silence_thresh = self.input_thresh.value()
        min_silence_len = self.input_silence.value()
        target_len_ms = self.input_size.value() * 1000
        compress_over_ms = self.input_compress_min.value()
        shorten_pauses_ms = self.input_compress_by.value()

        # Create worker with batch_list
        # We pass the output folder and settings as the base args, then the worker iterates through in_list
        self.worker = WorkerThread(
            smart_slice.prepare_rvc_dataset,
            None,  # Placeholder for input_file, will be replaced by current item in batch
            out_folder,
            target_len_ms,
            silence_thresh,
            min_silence_len,
            compress_over_ms,
            shorten_pauses_ms,
            batch_list=in_list,
        )
        self.worker.progress_signal.connect(self.update_batch_progress)
        self.worker.finished_signal.connect(self.process_finished)
        self.worker.start()

    def toggle_batch_slice(self, state):
        # Simple visual feedback or logic if needed
        pass

    def update_batch_progress(self, index, filename):
        total = len(self.slice_in_input.text().split(";")) if self.chk_batch_slice.isChecked() else 1
        self.lbl_batch_progress.setHidden(False)
        self.lbl_batch_progress.setText(f"Processing: {index}/{total} - {os.path.basename(filename)}")

    def run_join(self):
        in_folder = self.join_in_input.text().strip()
        out_folder = self.join_out_input.text().strip()
        filename = self.join_filename_input.text().strip() or "final_audio.wav"

        if not in_folder or not out_folder:
            logger.error("Please select both Input Folder and Output Folder first.")
            return

        logger.info("Starting Join Module")
        self.btn_slice.setEnabled(False)
        self.btn_join.setEnabled(False)

        # smart_join has smart_join(input_dir, output_dir, output_filename, add_markers)
        self.worker = WorkerThread(
            smart_join.smart_join, in_folder, out_folder, filename, self.chk_add_markers.isChecked()
        )
        self.worker.finished_signal.connect(self.process_finished)
        self.worker.start()

    @pyqtSlot(int)
    def process_finished(self, code):
        self.lbl_batch_progress.setHidden(True)
        if code == 0:
            logger.info("Process completed successfully!")
            if hasattr(self, "slice_out_input"):
                out_folder = self.slice_out_input.text().strip()
                if out_folder:
                    preview_folder = self.resolve_slice_preview_folder(
                        out_folder,
                        self.slice_in_input.text().strip(),
                    )
                    self.load_chunks_for_preview(preview_folder)
        elif code == -1:
            logger.error("Process failed")
        self.btn_slice.setEnabled(True)
        self.btn_join.setEnabled(True)
        self.worker = None


if __name__ == "__main__":
    try:
        app = QApplication(sys.argv)
        app.setQuitOnLastWindowClosed(False)
        window = AudioChunkerApp()
        window.show()
        sys.exit(app.exec())
    except Exception:
        crash_report_path = resolve_writable_log_path("AudioChunker_crash_report.log")
        with open(crash_report_path, "w", encoding="utf-8") as f:
            f.write("--- APPLICATION CRASH REPORT ---\\n")
            f.write(f"Timestamp: {os.popen('date').read()}")
            f.write(f"Python Version: {sys.version}\\n")
            f.write(f"Executable: {sys.executable}\\n")
            f.write(f"Working Dir: {os.getcwd()}\\n\\n")
            f.write("Traceback:\\n")
            f.write(traceback.format_exc())

        # Also attempt to log to the internal app log if possible
        with suppress(Exception):
            logger.critical(
                "Application crashed during startup. Report written to %s.",
                crash_report_path,
                exc_info=True,
            )
