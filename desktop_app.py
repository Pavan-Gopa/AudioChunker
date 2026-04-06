import sys
import os
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, 
                               QTextEdit, QSystemTrayIcon, QMenu, QStyle, QGroupBox, QFileDialog, QCheckBox, QSlider)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, pyqtSlot, QObject, QUrl, QTimer, QTimer
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
import os
import sys
import json

# Import the actual scripts so PyInstaller bundles them!
import smart_slice
import smart_join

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
    
    def __init__(self, func, *args, **kwargs):
        super().__init__()
        self.func = func
        self.args = args
        self.kwargs = kwargs
        
    def run(self):
        try:
            self.func(*self.args, **self.kwargs)
            self.finished_signal.emit(0)
        except Exception as e:
            err_msg = str(e)
            print(f"\n❌ Execution Error: {err_msg}\n")
            if "Permission denied" in err_msg:
                print("💡 TIP: The folder you selected might be read-only or owned by 'root' (System).\nTry creating a brand new output folder or simply use your Desktop/Documents!")
            self.finished_signal.emit(-1)

class AudioChunkerApp(QMainWindow):
    def __init__(self):
        super().__init__()
        
        self.setWindowTitle("Audio Chunker")
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint)
        self.resize(500, 650) # Made wider for large paths
        
        self.media_player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.media_player.setAudioOutput(self.audio_output)
        self.chunks = []
        self.current_chunk_idx = -1
        
        self.media_player.positionChanged.connect(self.update_playback_position)
        self.media_player.durationChanged.connect(self.update_duration)
        self.media_player.playbackStateChanged.connect(self.update_play_button_text)
        
        # Styling
        self.setStyleSheet("""
            QMainWindow, QWidget { 
                background-color: #1e1e2e; 
                color: #cdd6f4;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial;
            }
            QGroupBox {
                border: 1px solid #313244;
                border-radius: 8px;
                margin-top: 15px;
                font-weight: bold;
                padding-top: 15px;
                background-color: #181825;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            QLineEdit {
                background-color: #11111b;
                border: 1px solid #45475a;
                border-radius: 4px;
                padding: 8px;
                color: #cdd6f4;
                font-size: 13px;
            }
            QPushButton {
                background-color: #89b4fa;
                color: #11111b;
                border: none;
                border-radius: 6px;
                padding: 10px 16px;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #b4befe;
            }
            QPushButton:disabled {
                background-color: #45475a;
                color: #a6adc8;
            }
            QPushButton#btnFolder {
                background-color: #313244;
                color: #cdd6f4;
                padding: 8px;
            }
            QPushButton#btnFolder:hover {
                background-color: #45475a;
            }
            QTextEdit {
                background-color: #11111b;
                border: 1px solid #313244;
                border-radius: 6px;
                color: #a6e3a1;
                font-family: 'SF Mono', 'Menlo', monospace;
                font-size: 12px;
                padding: 5px;
            }
        """)
        
        # Load history
        self.history = self.load_history()
        
        # Slice inputs
        self.slice_in_input = QLineEdit(self.history.get("slice_in", ""))
        self.slice_in_input.setPlaceholderText("Use folder icon to browse...")
        self.slice_in_input.textChanged.connect(self.save_history)
        
        self.slice_out_input = QLineEdit(self.history.get("slice_out", ""))
        self.slice_out_input.setPlaceholderText("Will be created automatically...")
        self.slice_out_input.textChanged.connect(self.save_history)
        
        # Join inputs
        
        # Load history
        self.setStyleSheet("""
            QMainWindow, QWidget { 
                background-color: #1e1e2e; 
                color: #cdd6f4;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial;
            }
            QGroupBox {
                border: 1px solid #313244;
                border-radius: 8px;
                margin-top: 15px;
                font-weight: bold;
                padding-top: 15px;
                background-color: #181825;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            QLineEdit {
                background-color: #11111b;
                border: 1px solid #45475a;
                border-radius: 4px;
                padding: 8px;
                color: #cdd6f4;
                font-size: 13px;
            }
            QPushButton {
                background-color: #89b4fa;
                color: #11111b;
                border: none;
                border-radius: 6px;
                padding: 10px 16px;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #b4befe;
            }
            QPushButton:disabled {
                background-color: #45475a;
                color: #a6adc8;
            }
            QPushButton#btnFolder {
                background-color: #313244;
                color: #cdd6f4;
                padding: 8px;
            }
            QPushButton#btnFolder:hover {
                background-color: #45475a;
            }
            QTextEdit {
                background-color: #11111b;
                border: 1px solid #313244;
                border-radius: 6px;
                color: #a6e3a1;
                font-family: 'SF Mono', 'Menlo', monospace;
                font-size: 12px;
                padding: 5px;
            }
        """)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(10)

        # ====== Slice Block ======
        slice_group = QGroupBox("Slice Audio")
        slice_layout = QVBoxLayout(slice_group)
        
        slice_layout.addWidget(QLabel("Input File:"))
        slice_in_h = QHBoxLayout()
        self.slice_in_input = QLineEdit(self.history.get("slice_in", ""))
        self.slice_in_input.setPlaceholderText("Use folder icon to browse...")
        btn_open_slice_in = self.create_file_browse_button(self.slice_in_input)
        slice_in_h.addWidget(self.slice_in_input)
        slice_in_h.addWidget(btn_open_slice_in)
        slice_layout.addLayout(slice_in_h)
        
        slice_layout.addWidget(QLabel("Output Base Folder:"))
        slice_out_h = QHBoxLayout()
        self.slice_out_input = QLineEdit(self.history.get("slice_out", ""))
        self.slice_out_input.setPlaceholderText("Will be created automatically...")
        # Note: Appends standard folder
        btn_open_slice_out = self.create_dir_browse_button(self.slice_out_input, "ready_files/chunks")
        slice_out_h.addWidget(self.slice_out_input)
        slice_out_h.addWidget(btn_open_slice_out)
        slice_layout.addLayout(slice_out_h)

       # Settings for Silence
        self.chk_keep_silence = QCheckBox("Preserve Original Silences (No cutting)")
        self.chk_keep_silence.setChecked(True)
        self.chk_keep_silence.stateChanged.connect(self.toggle_silence_settings)
        slice_layout.addWidget(self.chk_keep_silence)
        
        silence_settings_widget = QWidget()
        silence_settings_layout = QVBoxLayout(silence_settings_widget)
        silence_settings_layout.setContentsMargins(0, 5, 0, 0)
        silence_settings_layout.setSpacing(5)
        
        # Silence threshold slider
        thresh_h = QHBoxLayout()
        self.lbl_thresh = QLabel("Silence Threshold:")
        self.slider_thresh = QSlider(Qt.Orientation.Horizontal)
        self.slider_thresh.setRange(-60, -10)
        self.slider_thresh.setValue(-16)
        self.lbl_thresh_val = QLabel("-16 dB")
        self.lbl_thresh_val.setFixedWidth(60)
        self.slider_thresh.valueChanged.connect(lambda v: self.lbl_thresh_val.setText(f"{v} dB"))
        thresh_h.addWidget(self.lbl_thresh)
        thresh_h.addWidget(self.slider_thresh)
        thresh_h.addWidget(self.lbl_thresh_val)
        silence_settings_layout.addLayout(thresh_h)
        
        # Silence gap slider
        gap_h = QHBoxLayout()
        self.lbl_silence = QLabel("Silence Gap Size:")
        self.slider_silence = QSlider(Qt.Orientation.Horizontal)
        self.slider_silence.setRange(0, 1000)
        self.slider_silence.setSingleStep(50)
        self.slider_silence.setValue(200)
        self.lbl_silence_val = QLabel("200 ms")
        self.lbl_silence_val.setFixedWidth(60)
        self.slider_silence.valueChanged.connect(lambda v: self.lbl_silence_val.setText(f"{v} ms"))
        gap_h.addWidget(self.lbl_silence)
        gap_h.addWidget(self.slider_silence)
        gap_h.addWidget(self.lbl_silence_val)
        silence_settings_layout.addLayout(gap_h)
        
        slice_layout.addWidget(silence_settings_widget)
        silence_settings_widget.setDisabled(True)
        self.silence_settings_widget = silence_settings_widget

        # Settings for Target Length
        size_h = QHBoxLayout()
        self.lbl_size = QLabel("Target Chunk Length:")
        self.slider_size = QSlider(Qt.Orientation.Horizontal)
        self.slider_size.setRange(10, 3600)
        self.slider_size.setSingleStep(10)
        self.slider_size.setValue(120) # 120s = 2 min default
        
        self.lbl_size_val = QLabel("120 s")
        self.lbl_size_val.setFixedWidth(55)
        self.slider_size.valueChanged.connect(lambda v: self.lbl_size_val.setText(f"{v} s"))

        size_h.addWidget(self.lbl_size)
        size_h.addWidget(self.slider_size)
        size_h.addWidget(self.lbl_size_val)
        slice_layout.addLayout(size_h)
        
        self.btn_slice = QPushButton("▶ Start Slicing")
        self.btn_slice.clicked.connect(self.run_slice)
        slice_layout.addWidget(self.btn_slice)
        
        self.lbl_chunks_status = QLabel("No chunks loaded")
        self.lbl_chunks_status.setFixedWidth(400)
        self.lbl_chunks_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        slice_layout.addWidget(self.lbl_chunks_status)
        
        preview_widget = QWidget()
        preview_layout = QHBoxLayout(preview_widget)
        preview_layout.setContentsMargins(0, 5, 0, 0)
        preview_layout.setSpacing(5)
        
        self.btn_prev = QPushButton("Prev")
        self.btn_prev.setFixedWidth(60)
        self.btn_prev.clicked.connect(self.prev_chunk)
        
        self.btn_play = QPushButton("Play")
        self.btn_play.setFixedWidth(60)
        self.btn_play.clicked.connect(self.toggle_playback)
        
        self.btn_next = QPushButton("Next")
        self.btn_next.setFixedWidth(60)
        self.btn_next.clicked.connect(self.next_chunk)
        
        self.lbl_chunk_name = QLabel("No chunk selected")
        self.lbl_chunk_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_chunk_name.setMinimumWidth(200)
        self.lbl_chunk_name.setStyleSheet("font-size: 10px; color: #a6adc8;")
        
        preview_layout.addWidget(self.btn_prev)
        preview_layout.addWidget(self.btn_play)
        preview_layout.addWidget(self.btn_next)
        preview_layout.addWidget(self.lbl_chunk_name)
        preview_layout.addStretch()
        
        slice_layout.addWidget(preview_widget)
        main_layout.addWidget(slice_group)

        # ====== Join Block ======
        join_group = QGroupBox("Join Chunks")
        join_layout = QVBoxLayout(join_group)
        
        self.chk_add_markers = QCheckBox("Add segment markers")
        self.chk_add_markers.setChecked(True)
        join_layout.addWidget(self.chk_add_markers)
        
        join_layout.addWidget(QLabel("Input Folder:"))
        join_in_h = QHBoxLayout()
      self.join_in_input = QLineEdit(self.history.get("join_in", ""))
        self.join_in_input.setPlaceholderText("Browse for chunks...")
        btn_open_join_in = self.create_dir_browse_button(self.join_in_input)
        join_in_h.addWidget(self.join_in_input)
        join_in_h.addWidget(btn_open_join_in)
        join_layout.addLayout(join_in_h)
        
        join_layout.addWidget(QLabel("Output Base Folder:"))
        join_out_h = QHBoxLayout()
        self.join_out_input = QLineEdit(self.history.get("join_out", ""))
        self.join_out_input.setPlaceholderText("Will be created automatically...")
        # Note: Appends standard folder
        btn_open_join_out = self.create_dir_browse_button(self.join_out_input, "readyfile")
        join_out_h.addWidget(self.join_out_input)
        join_out_h.addWidget(btn_open_join_out)
        join_layout.addLayout(join_out_h)
        
        self.btn_join = QPushButton("▶ Start Joining")
        self.btn_join.clicked.connect(self.run_join)
        join_layout.addWidget(self.btn_join)
        main_layout.addWidget(join_group)

        # ====== Console ======
        self.console = QTextEdit()
        self.console.setReadOnly(True)
        self.console.append("Awaiting commands...\nClosing the window will minimize the app to the Menu Bar.\n")
        main_layout.addWidget(QLabel("Logs:"))
        main_layout.addWidget(self.console)

        self.worker = None
        self.init_tray_icon()

        # Redirect standard output to our GUI console!
        self.log_stream = LogStream()
        self.log_stream.new_text.connect(self.log)
        sys.stdout = self.log_stream
        sys.stderr = self.log_stream

    def create_file_browse_button(self, line_edit, filter="Audio Files (*.wav *.mp3 *.m4a *.flac);;All Files (*)"):
        btn = QPushButton("📁")
        btn.setObjectName("btnFolder")
        btn.setFixedWidth(36)
        btn.clicked.connect(lambda: self.browse_file(line_edit, filter))
        return btn

    def create_dir_browse_button(self, line_edit, append_subfolder=None):
        btn = QPushButton("📁")
        btn.setObjectName("btnFolder")
        btn.setFixedWidth(36)
        btn.clicked.connect(lambda: self.browse_directory(line_edit, append_subfolder))
        return btn

    def browse_file(self, line_edit, filter):
        file_path, _ = QFileDialog.getOpenFileName(self, "Select Input File", "", filter)
        if file_path:
            line_edit.setText(file_path)

    def browse_directory(self, line_edit, append_subfolder=None):
        dir_path = QFileDialog.getExistingDirectory(self, "Select Base Directory")
        if dir_path:
            if append_subfolder:
                # Appends universal subfolder names automatically for the friend
                final_path = os.path.join(dir_path, append_subfolder)
            else:
                final_path = dir_path
            
            final_path = os.path.normpath(final_path)
            line_edit.setText(final_path)

    def load_history(self):
        if os.path.exists("history.json"):
            try:
                with open("history.json", "r") as f:
                    return json.load(f)
            except:
                return {}
        return {"slice_in": "", "slice_out": "", "join_in": "", "join_out": ""}

    def save_history(self):
        history = {
            "slice_in": self.slice_in_input.text().strip(),
            "slice_out": self.slice_out_input.text().strip(),
            "join_in": self.join_in_input.text().strip(),
            "join_out": self.join_out_input.text().strip(),
        }
        with open("history.json", "w") as f:
            json.dump(history, f)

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

    def toggle_playback(self):
        if self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.media_player.pause()
            self.btn_play.setText("Play")
        else:
            self.play_current()

    def play_current(self):
        if self.current_chunk_idx < 0 or not self.chunks:
            return
        
        chunk_path = self.chunks[self.current_chunk_idx]
        self.media_player.setSource(QUrl.fromLocalFile(chunk_path))
        self.media_player.play()
        self.btn_play.setText("Pause")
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
            self.btn_play.setText("Pause")
        else:
            self.btn_play.setText("Play")
    
    def show_error_banner(self, message):
        banner = QLabel(message)
        banner.setStyleSheet("background-color: #f38ba8; color: #11111b; font-weight: bold; padding: 5px; border-radius: 4px;")
        banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        banner.setWordWrap(True)
        self.console.insertWidget(0, banner)
        QTimer.singleShot(5000, lambda: banner.setHidden(True))
    
    def load_chunks_for_preview(self, folder):
        if not folder or not os.path.exists(folder):
            return
        
        self.chunks = sorted([
            os.path.join(folder, f)
            for f in os.listdir(folder)
            if f.lower().endswith(('.wav', '.mp3', '.m4a', '.flac', '.ogg'))
            and not f.startswith('.')
        ])
        
        if self.chunks:
            self.current_chunk_idx = 0
            self.lbl_chunks_status.setText(f"{len(self.chunks)} chunks loaded")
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
        in_file = self.slice_in_input.text().strip()
        out_folder = self.slice_out_input.text().strip()
        
        if not in_file or not out_folder:
            print("⚠️ ERROR: Please select both Input File and Output Folder first.")
            return
        
        print(f"\n--- Starting Slice Module ---")
        self.btn_slice.setEnabled(False)
        self.btn_join.setEnabled(False)
        
        if self.chk_keep_silence.isChecked():
            keep_sil_val = True
        else:
            # slider value is total gap in ms. split_on_silence edge padding is half of that
            keep_sil_val = int(self.slider_silence.value() / 2)
            
        silence_thresh = self.slider_thresh.value()
        
        # Target length is in seconds from slider, script expects ms
        target_len_ms = self.slider_size.value() * 1000
            
        # Execute python function directly (no subprocess needed!)
        self.worker = WorkerThread(smart_slice.prepare_rvc_dataset, in_file, out_folder, keep_sil_val, target_len_ms, silence_thresh)
        self.worker.finished_signal.connect(self.process_finished)
        self.worker.start()

   def run_join(self):
        in_folder = self.join_in_input.text().strip()
        out_folder = self.join_out_input.text().strip()
        filename = self.join_filename_input.text().strip() or "final_audio.wav"
        
        if not in_folder or not out_folder:
            print("⚠️ ERROR: Please select both Input Folder and Output Folder first.")
            return
        
        print(f"\n--- Starting Join Module ---")
        self.btn_slice.setEnabled(False)
        self.btn_join.setEnabled(False)
        
        # smart_join has smart_join(input_dir, output_dir, output_filename, add_markers)
        self.worker = WorkerThread(smart_join.smart_join, in_folder, out_folder, filename, self.chk_add_markers.isChecked())
        self.worker.finished_signal.connect(self.process_finished)
        self.worker.start()

    @pyqtSlot(int)
    def process_finished(self, code):
        if code == 0:
            print(f"\n--- Process completed successfully! ---")
            if hasattr(self, "slice_out_input"):
                out_folder = self.slice_out_input.text().strip()
                self.load_chunks_for_preview(out_folder)
        self.btn_slice.setEnabled(True)
        self.btn_join.setEnabled(True)
        self.worker = None

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    window = AudioChunkerApp()
    window.show()
    sys.exit(app.exec())
