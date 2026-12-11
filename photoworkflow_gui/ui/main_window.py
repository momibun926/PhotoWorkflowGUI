"""メイン画面。画面レイアウト「写真整理ワークフロー 画面レイアウト」のメイン画面に合わせている。

上: アプリ名・設定・ボタン / 中: 6つのステップのカードを縦に並べる / 下: ログ欄（黒地）。
カードの入力欄で変えたフォルダなどは、そのカードを実行するときだけ使う（config.json は書き換えない）。
"""

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui import __version__
from photoworkflow_gui.core.config_manager import ConfigManager
from photoworkflow_gui.core.presets import (
    Preset,
    PresetStore,
)
from photoworkflow_gui.core.steps import STEPS, StepInfo, step_by_key
from photoworkflow_gui.core.workflow import (
    EXIF_TSV_NAME,
    ConfigError,
    GpsSummary,
    cannot_run_reason,
    config_value,
    context_from_config,
    gps_summary,
    gpx_summary,
    load_config,
    with_overrides,
)
from photoworkflow_gui.ui.background import BackgroundTask
from photoworkflow_gui.ui.folder_flow import (
    FlowValues,
    FolderFlowDialog,
    frame_dir_name,
)
from photoworkflow_gui.ui.frame_preview import FramePreviewDialog
from photoworkflow_gui.ui.log_panel import (
    ERROR,
    INFO,
    WARNING,
    DetailLogDialog,
    LogPanel,
)
from photoworkflow_gui.ui.main_cards import CardsMixin
from photoworkflow_gui.ui.main_presets import PresetsMixin
from photoworkflow_gui.ui.runner import SignalSink, StepRunner
from photoworkflow_gui.ui.step_card import StepCard

logger = logging.getLogger(__name__)

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def _n(value: Any) -> str:
    """件数を 2,567 の形にする。"""
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return "–"


class MainWindow(CardsMixin, PresetsMixin, QMainWindow):
    """アプリのメイン画面。"""

    def __init__(self, config_path: Optional[Path] = None, parent: Optional[QWidget] = None,
                 load_config: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"写真整理ワークフロー {__version__}")
        self.resize(1280, 960)

        self.config: Optional[ConfigManager] = None
        self.config_error: Optional[str] = None
        self.store: Optional[PresetStore] = None
        self.current_preset: Optional[Preset] = None
        self.cards: Dict[str, StepCard] = {}
        self._running_key: Optional[str] = None
        self._map_written = 0
        self._scan_task: Optional[BackgroundTask] = None
        self._scan_pending = False
        self.map_window = None  # 3「地図で開く」で初めて作る

        self.sink = SignalSink(self)
        self.runner = StepRunner(self.sink, self)
        self.detail_dialog = DetailLogDialog(self)

        central = QWidget()
        central.setObjectName("central")
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())

        self.page = QWidget()
        self.page.setObjectName("page")
        self.page_box = QVBoxLayout(self.page)
        self.page_box.setContentsMargins(24, 14, 24, 10)
        self.page_box.setSpacing(8)
        self.cards_box = QVBoxLayout()
        self.cards_box.setSpacing(8)
        self.page_box.addLayout(self.cards_box)
        self.page_box.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("mainScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.page)
        # ログ欄は下に置き、境目をドラッグして高さを変えられるようにする（初めは低め）
        self.log_panel = LogPanel()
        self.log_panel.setMinimumHeight(90)
        log_holder = QWidget()
        log_holder.setObjectName("page")
        log_box = QVBoxLayout(log_holder)
        log_box.setContentsMargins(24, 0, 24, 12)
        log_box.addWidget(self.log_panel)
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setObjectName("mainSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(8)
        self.splitter.addWidget(self.scroll)
        self.splitter.addWidget(log_holder)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes([10000, 130])
        outer.addWidget(self.splitter, 1)
        self.setCentralWidget(central)

        self.sink.line_written.connect(self.detail_dialog.view.append_line)
        self.sink.line_written.connect(self._on_line)
        self.sink.log_record.connect(self._on_log_record)
        self.sink.progress_changed.connect(self._on_progress)
        self.sink.reported.connect(self._on_report)
        self.runner.started.connect(self._on_step_started)
        self.runner.finished.connect(self._on_step_finished)
        self._last_report: Dict[str, Any] = {}

        self._build_menu()
        self._build_cards()
        if load_config:
            self.load_config(config_path)
        else:
            self._update_controls()

    # ------------------------------------------------------------------
    # 上部
    # ------------------------------------------------------------------
    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("header")
        box = QHBoxLayout(header)
        box.setContentsMargins(24, 12, 24, 12)
        box.setSpacing(10)
        title = QLabel("写真整理ワークフロー")
        title.setObjectName("appTitle")
        box.addWidget(title, 1)

        box.addWidget(QLabel("設定"))
        self.preset_combo = QComboBox()
        self.preset_combo.setMinimumWidth(230)
        self.preset_combo.setAccessibleName("設定")
        self.preset_combo.activated.connect(self._on_preset_chosen)
        box.addWidget(self.preset_combo)
        self.unsaved_badge = QLabel("変更あり・未保存")
        self.unsaved_badge.setObjectName("unsavedBadge")
        self.unsaved_badge.hide()
        box.addWidget(self.unsaved_badge)

        self.save_button = QPushButton("保存")
        self.save_button.setObjectName("primaryButton")
        self.save_as_button = QPushButton("名前を付けて保存…")
        self.presets_button = QPushButton("設定の管理…")
        self.flow_button = QPushButton("フォルダの流れ")
        self.save_button.clicked.connect(lambda: self.save_preset())
        self.save_as_button.clicked.connect(lambda: self.save_preset_as())
        self.presets_button.clicked.connect(lambda: self.manage_presets())
        self.flow_button.setToolTip("今の設定で、写真がどのフォルダからどこへ行くかを図で見る（説明用）")
        self.flow_button.clicked.connect(lambda: self.show_folder_flow())
        for b in (self.save_button, self.save_as_button, self.presets_button, self.flow_button):
            box.addWidget(b)
        self.log_button = QPushButton("ログを開く")
        self.log_button.clicked.connect(self.show_detail_log)
        box.addWidget(self.log_button)
        return header

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("ファイル(&F)")
        self.open_config_action = QAction("設定ファイルを開く(&O)...", self)
        self.open_config_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_config_action.triggered.connect(self._choose_config)
        file_menu.addAction(self.open_config_action)
        self.reload_action = QAction("設定を読み直す(&R)", self)
        self.reload_action.setShortcut(QKeySequence.StandardKey.Refresh)
        self.reload_action.triggered.connect(lambda: self.load_config(self._config_path()))
        file_menu.addAction(self.reload_action)
        file_menu.addSeparator()
        quit_action = QAction("終了(&X)", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

    @Slot()
    def show_detail_log(self) -> None:
        self.detail_dialog.show()
        self.detail_dialog.raise_()

    # ------------------------------------------------------------------
    # カード
    # ------------------------------------------------------------------
    def _build_cards(self) -> None:
        """6枚のカードを作り直す（設定を読むたびに。コピー先の数が設定で変わるため）。"""
        while self.cards_box.count():
            item = self.cards_box.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()  # 消えるまでの間、古いカードが残って見えないように
                item.widget().deleteLater()
        self.cards = {}
        builders = {
            "gpx_import": self._card_gpx_import,
            "gps_tag": self._card_gps_tag,
            "manual_gps": self._card_manual_gps,
            "copy": self._card_copy,
            "exif_export": self._card_exif_export,
            "frame": self._card_frame,
        }
        for step in STEPS:
            card = builders[step.key](step)
            card.run_requested.connect(lambda s=step: self.run_step(s.key))
            card.fields_changed.connect(self._on_fields_changed)
            self.cards[step.key] = card
            self.cards_box.addWidget(card)
        self._load_saved_values()

    def open_card(self, key: str) -> None:
        """カードを開いて、見える位置までスクロールする。"""
        card = self.cards.get(key)
        if card is None:
            return
        card.set_expanded(True)
        QTimer.singleShot(0, lambda: self.scroll.ensureWidgetVisible(card, 0, 40))

    def _load_saved_values(self) -> None:
        """カードの欄に「保存した値」を入れる。config.json の値に、選んでいる設定の値を重ねる。"""
        if self.config is None:
            return
        preset_values = self.current_preset.values if self.current_preset else {}
        for key, card in self.cards.items():
            values = {f.key: config_value(self.config, f.key) for f in card.fields if f.key}
            values.update(preset_values.get(key, {}))
            card.load_fields(values)
        self._on_fields_changed()

    # ------------------------------------------------------------------
    # 設定
    # ------------------------------------------------------------------
    def _config_path(self) -> Optional[Path]:
        return Path(self.config.config_path) if self.config is not None else None

    @Slot()
    def _choose_config(self) -> None:
        start = str(self._config_path().parent) if self._config_path() else ""
        path, _ = QFileDialog.getOpenFileName(self, "設定ファイルを開く", start, "設定ファイル (*.json)")
        if path:
            self.load_config(Path(path))

    def load_config(self, config_path: Optional[Path] = None) -> bool:
        """config.json を読み、カードの欄に値を入れる。読めなければ理由をログ欄に出す。"""
        if self.runner.is_running():
            return False
        try:
            self.config = load_config(config_path)
            self.config_error = None
            self.log_panel.add(f"設定ファイルを読みました: {self.config.config_path}")
            logger.info("設定ファイルを読み込み: %s", self.config.config_path)
        except ConfigError as e:
            self.config = None
            self.config_error = str(e)
            self.log_panel.add(f"[エラー] {e}", ERROR)
            logger.warning("設定読み込みエラー: %s", e, extra={"shown_on_screen": True})
        self._open_preset_store()
        self._build_cards()
        self.refresh_summaries()
        self._update_controls()
        return self.config is not None

    # ------------------------------------------------------------------
    # フレームのプレビュー
    # ------------------------------------------------------------------
    @Slot()
    def show_frame_preview(self) -> Optional[FramePreviewDialog]:
        """6 フレーム付与のカードの元フォルダの写真で、フレームのプレビューを開く。"""
        card = self.cards.get("frame")
        if card is None or self.config is None:
            return None
        values = card.overrides()
        folder = values.get("directories.to_note")
        frame_field = next(f for f in card.fields if f.key == "external_tools.flame_config")
        options = [(frame_field.combo.itemText(i), frame_field.combo.itemData(i))
                   for i in range(frame_field.combo.count())]
        dialog = FramePreviewDialog(options, values.get("external_tools.flame_config"),
                                    Path(folder) if folder else None, self.config, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.use_frame.connect(frame_field.set_value)
        dialog.show()
        self._preview_dialog = dialog
        return dialog

    # ------------------------------------------------------------------
    # フォルダの流れ（説明用）
    # ------------------------------------------------------------------
    def flow_values(self) -> FlowValues:
        """今の欄の値から、フォルダの流れの図に出すフォルダを集める。"""
        values = self.current_values()

        def get(card: str, key: str, default: Any = "") -> Any:
            value = values.get(card, {}).get(key)
            return default if value is None or value == "" else value

        targets = []
        labels = dict((key, label) for label, key in self._copy_target_fields())
        for key, label in labels.items():
            name = label.replace("JPEGバックアップ", "バックアップ").replace("（", " ").replace("）", "").strip()
            targets.append((name, str(get("copy", key))))
        flame = get("frame", "external_tools.flame_config")
        return FlowValues(
            gpx_source=str(get("gpx_import", "gpx_import.source_dir")),
            from_camera=str(get("copy", "directories.from_camera")),
            base=str(get("copy", "directories.base")),
            to_note=str(get("copy", "directories.to_note")),
            targets=targets,
            trash_sources=bool(get("copy", "copy.trash_sources", True)),
            frame_source=str(get("frame", "directories.to_note")),
            frame_dir_name=frame_dir_name(str(self.config.resolve_frame(flame))) if flame and self.config else "",
            exif_source=str(get("exif_export", "directories.to_note")),
        )

    @Slot()
    def show_folder_flow(self) -> Optional[FolderFlowDialog]:
        """フォルダの流れを開く。メイン画面と並べて見られるように、閉じるまで操作をふさがない。"""
        if self.config is None:
            return None
        name = self.current_name()
        dialog = FolderFlowDialog(self.flow_values(), name, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.show()
        self._flow_dialog = dialog
        return dialog

    # ------------------------------------------------------------------
    # まとめ欄（実行しなくても数えられるもの）
    # ------------------------------------------------------------------
    def refresh_summaries(self) -> None:
        if self.config is None:
            return
        card = self.cards["gpx_import"]
        folder = Path(card.overrides().get("directories.from_camera") or "")
        gpx = gpx_summary(folder, self.config) if str(folder) not in ("", ".") else None
        if gpx is not None:
            new = self._last_new_gpx if hasattr(self, "_last_new_gpx") else None
            card.set_kv("files", f"{gpx.count} 件" + (f"（新規 {new}）" if new is not None else ""))
            card.set_kv("latest", gpx.latest_name or "–")
            card.set_kv("date", gpx.latest_date or "–")
        self.start_gps_scan()

    def start_gps_scan(self) -> None:
        """2・3 の「位置情報あり・なし」を数え直す（別スレッド）。数えている間に頼まれたら、終わってからもう一度。"""
        if self.config is None:
            return
        if self._scan_task is not None:
            self._scan_pending = True
            return
        folder = Path(self.cards["gps_tag"].overrides().get("directories.from_camera") or "")
        if not folder.is_dir():
            self._apply_gps_summary(GpsSummary())
            return
        config = self.config
        self._scan_task = BackgroundTask(lambda: gps_summary(folder, config), self)
        self._scan_task.done.connect(self._apply_gps_summary)
        self._scan_task.failed.connect(
            lambda e: logger.warning("位置情報の有無を数えられませんでした: %s (%s)", folder, e))
        self._scan_task.finished.connect(self._on_gps_scan_finished)
        self._scan_task.start()

    @Slot()
    def _on_gps_scan_finished(self) -> None:
        self._scan_task = None
        if self._scan_pending:
            self._scan_pending = False
            self.start_gps_scan()

    @Slot(object)
    def _apply_gps_summary(self, s: GpsSummary) -> None:
        card2 = self.cards["gps_tag"]
        card2.set_kv("targets", _n(s.total))
        card2.set_kv("with", _n(s.with_gps))
        self.missing_link.setText(f"{_n(s.without_gps)} → 手動で付ける" if s.without_gps else _n(s.without_gps))
        self.missing_link.setEnabled(bool(s.without_gps))
        self.target_all.setText(f"すべて（{_n(s.total)}）")
        self.target_missing.setText(f"位置情報なし（{_n(s.without_gps)}）")
        self.cards["manual_gps"].set_kv("remaining", _n(s.without_gps))

    def wait_for_scan(self, msecs: int = 30000) -> None:
        """位置情報の数え直しが終わるまで待つ（テスト用）。"""
        if self._scan_task is not None:
            self._scan_task.wait(msecs)

    # ------------------------------------------------------------------
    # 実行
    # ------------------------------------------------------------------
    def _card_context(self, key: str):
        """カードの欄の値で実行の状態を作る。作れなければ (None, 理由)。"""
        if self.config is None:
            return None, self.config_error or "設定ファイルが読めていません。"
        card = self.cards[key]
        try:
            ctx = context_from_config(with_overrides(self.config, card.overrides()))
        except ConfigError as e:
            return None, str(e)
        return ctx, cannot_run_reason(ctx, card.step)

    def run_step(self, key: str) -> bool:
        """カードの「実行」。3 は地図のウィンドウを開く。始められなければ False。"""
        if self.runner.is_running():
            return False
        ctx, reason = self._card_context(key)
        card = self.cards[key]
        if reason or ctx is None:
            card.set_notice(reason)
            self.log_panel.add(f"[{card.step.number}] {card.step.short_label}　実行できません: {reason}", WARNING)
            return False
        if key == "manual_gps":
            return self.open_map(ctx)
        return self.runner.start(ctx, card.step)

    def open_map(self, ctx) -> bool:
        from photoworkflow_gui.ui.manual_gps.window import MapWindow

        if self.map_window is None:
            self.map_window = MapWindow(self)
            self.map_window.panel.written.connect(self._on_gps_written)
        self.map_window.open_folder(str(ctx.from_camera_dir), ctx.config, self.target_missing.isChecked())
        self.log_panel.add(f"[3] 手動GPS情報付与　地図を開きました（{ctx.from_camera_dir}）")
        return True

    @Slot(int, int)
    def _on_gps_written(self, success: int, total: int) -> None:
        self._map_written += success
        card = self.cards["manual_gps"]
        card.set_kv("tagged", _n(self._map_written))
        card.set_state("done" if success == total else "attention", datetime.now().strftime("%H:%M"))
        level = INFO if success == total else WARNING
        self.log_panel.add(f"[3] 手動GPS情報付与　{total} 枚中 {success} 枚に位置情報を書き込みました", level)
        self.start_gps_scan()
        self._update_controls()

    @Slot(object)
    def _on_step_started(self, step: StepInfo) -> None:
        self._running_key = step.key
        self._last_report = {}
        self.cards[step.key].set_notice(None)
        self.cards[step.key].set_state("running")
        self.detail_dialog.view.append_line("")
        self._update_controls()

    @Slot(str)
    def _on_line(self, text: str) -> None:
        """処理の表示のうち、ステップ全体の警告・エラーだけをログ欄にも出す（写真1枚ごとのものは出さない）。"""
        plain = _ANSI_RE.sub("", text).strip()
        prefix = f"[{step_by_key(self._running_key).number}] " if self._running_key else ""
        if plain.startswith("-> [エラー]"):
            self.log_panel.add(prefix + plain[len("-> "):], ERROR)
        elif plain.startswith("-> [警告]"):
            self.log_panel.add(prefix + plain[len("-> "):], WARNING)

    @Slot(str, str)
    def _on_log_record(self, level: str, text: str) -> None:
        self.detail_dialog.view.append_line(text)
        self.log_panel.add(text, ERROR if level == "error" else WARNING)

    @Slot(str, int, int, str)
    def _on_progress(self, label: str, current: int, total: int, name: str) -> None:
        if self._running_key:
            self.cards[self._running_key].show_progress(label, current, total, name)

    @Slot(dict)
    def _on_report(self, values: dict) -> None:
        self._last_report = values

    @Slot(object, bool)
    def _on_step_finished(self, step: StepInfo, ok: bool) -> None:
        self._running_key = None
        card = self.cards[step.key]
        r = self._last_report
        state, detail, level = self._apply_report(step, card, r, ok)
        card.set_state(state, datetime.now().strftime("%H:%M"))
        word = {"done": "完了", "attention": "完了（要確認あり）", "failed": "失敗"}[state]
        self.log_panel.add(f"[{step.number}] {step.short_label}　{word}{detail}", level)
        self.refresh_summaries()
        self._update_controls()

    def _apply_report(self, step: StepInfo, card: StepCard, r: Dict[str, Any], ok: bool):
        """ステップの結果をまとめ欄に入れ、(状態, ログの補足, ログの種類) を返す。"""
        if not ok:
            return "failed", "", ERROR
        attention = False
        detail = ""
        if step.key == "gpx_import" and r:
            self._last_new_gpx = r.get("new", 0)
            attention = bool(r.get("conflicts"))
            detail = f"（新規 {r.get('new', 0)} 件）"
        elif step.key == "gps_tag" and r:
            written = r.get("updated", 0) + r.get("skipped_existing", 0)
            missing = r.get("not_tagged", 0)
            attention = bool(missing or r.get("error_files"))
            detail = f"（{_n(written)} / {_n(written + missing)}）"
            if missing:
                reasons = "、".join(f"{k} {v}" for k, v in (r.get("reasons") or {}).items())
                self.log_panel.add(f"[警告] {_n(missing)} 枚に位置情報を付けられませんでした"
                                   + (f"（{reasons}）" if reasons else ""), WARNING)
        elif step.key == "copy" and r:
            card.set_kv("jpeg", f"{_n(r.get('jpeg_copied'))} / {_n(r.get('jpeg_total'))}")
            card.set_kv("raw", f"{_n(r.get('raw_copied'))} / {_n(r.get('raw_total'))}")
            card.set_kv("unknown", _n(r.get("unknown_date")))
            card.set_kv("trashed", _n(r.get("trashed")) if r.get("trash_sources", True) else "残しました")
            attention = bool(r.get("unknown_date") or r.get("trash_failed"))
            detail = f"（JPEG {_n(r.get('jpeg_copied'))}・RAW {_n(r.get('raw_copied'))}）"
        elif step.key == "exif_export" and r:
            card.set_kv("written", _n(r.get("written")))
            self._exif_output = r.get("output_dir") or ""
            self._exif_tsv = r.get("tsv_path") or ""
            detail = f"（{_n(r.get('written'))} 枚）"
        elif step.key == "frame" and r:
            card.set_kv("created", _n(r.get("created")))
            card.set_kv("skipped", _n(r.get("skipped")))
            detail = f"（新しく作成 {_n(r.get('created'))}）"
        return ("attention" if attention else "done"), detail, (WARNING if attention else INFO)

    # ------------------------------------------------------------------
    # ボタンの有効・無効
    # ------------------------------------------------------------------
    @Slot()
    def _on_fields_changed(self) -> None:
        self.unsaved_badge.setVisible(self.has_unsaved_changes())
        self._update_controls()

    def _update_controls(self) -> None:
        running = self.runner.is_running()
        self.open_config_action.setEnabled(not running)
        self.reload_action.setEnabled(not running)
        has_config = self.config is not None
        self.preset_combo.setEnabled(has_config and not running)
        self.save_button.setEnabled(has_config and not running and self.has_unsaved_changes())
        self.save_as_button.setEnabled(has_config and not running)
        self.presets_button.setEnabled(has_config and not running)
        self.flow_button.setEnabled(has_config)
        for key, card in self.cards.items():
            if self.config is None:
                reason = self.config_error or "設定ファイルが読めていません。"
            elif card.state == "running":
                reason = None
            else:
                _, reason = self._card_context(key)
            if card.state != "running":
                card.set_notice(reason)
            card.run_button.setEnabled(not running and reason is None)
            for f in card.fields:
                for w in f.widgets:
                    w.setEnabled(not running)
        exif_dir = self._exif_dir() if self.config is not None else None
        self.open_tsv_button.setEnabled(bool(exif_dir and (exif_dir / EXIF_TSV_NAME).is_file()))
        self.open_exif_folder_button.setEnabled(bool(exif_dir and exif_dir.parent.is_dir()))

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.runner.is_running():
            answer = QMessageBox.question(
                self, "実行中です", "処理の途中です。終わるまで待ってから閉じます。よろしいですか？")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.runner.wait(10 * 60 * 1000)
        self.wait_for_scan()
        if self.map_window is not None:
            self.map_window.panel.shutdown()
            self.map_window.close()
        event.accept()
