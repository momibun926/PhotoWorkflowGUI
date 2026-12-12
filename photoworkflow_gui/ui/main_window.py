"""メイン画面。画面レイアウト「写真整理ワークフロー 画面レイアウト」のメイン画面に合わせている。

上: アプリ名・設定・ボタン / 中: 6つのステップのカードを縦に並べる / 下: ログ欄（黒地）。
カードの入力欄で変えたフォルダなどは、そのカードを実行するときだけ使う（config.json は書き換えない）。
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui import __version__
from photoworkflow_gui.application.session import AppSession
from photoworkflow_gui.application.steps import count, definition
from photoworkflow_gui.core.config_manager import ConfigManager
from photoworkflow_gui.core.folder_flow import FlowValues, build_flow_values
from photoworkflow_gui.core.events import ExifExportResult, GpxImportResult, Level, ManualGpsResult, StepResult
from photoworkflow_gui.core.steps import STEPS, StepInfo, step_by_key
from photoworkflow_gui.core.workflow import EXIF_TSV_NAME, GpsSummary, gps_summary, gpx_summary, with_overrides
from photoworkflow_gui.ui import preferences, theme
from photoworkflow_gui.ui.background import BackgroundTask
from photoworkflow_gui.ui.folder_flow import FolderFlowDialog
from photoworkflow_gui.ui.frame_preview import FramePreviewDialog
from photoworkflow_gui.ui.log_panel import (
    ERROR,
    INFO,
    WARNING,
    DetailLogDialog,
    LogPanel,
)
from photoworkflow_gui.ui.main_cards import MainCards
from photoworkflow_gui.ui.main_presets import PresetsController
from photoworkflow_gui.ui.preset_dialogs import SaveDialog
from photoworkflow_gui.ui.runner import SignalSink, StepRunner
from photoworkflow_gui.ui.step_card import StepCard

logger = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    """アプリのメイン画面。"""

    def __init__(self, config_path: Optional[Path] = None, parent: Optional[QWidget] = None,
                 load_config: bool = True) -> None:
        """config_path: 読む config.json（省略するとアプリのフォルダから探す）、load_config: False ならまだ読まない（テスト用）。"""
        super().__init__(parent)
        self.setWindowTitle(f"写真整理ワークフロー {__version__}")
        self.resize(1280, 960)

        #: アプリの状態（設定・保存した設定・結果）と判断。画面はこれを描くだけにする
        self.session = AppSession()
        self.cards: Dict[str, StepCard] = {}
        self.main_cards: Optional[MainCards] = None
        self._running_key: Optional[str] = None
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
        self.sink.notice_posted.connect(self._on_notice)
        self.sink.log_record.connect(self._on_log_record)
        self.sink.progress_changed.connect(self._on_progress)
        self.sink.result_reported.connect(self._on_result)
        self.runner.started.connect(self._on_step_started)
        self.runner.finished.connect(self._on_step_finished)
        self._last_result: Optional[StepResult] = None

        self.presets = PresetsController(
            self.session, self, self.log_panel, self.preset_combo,
            is_running=lambda: self.runner.is_running(),
            current_values=self.current_values,
            has_unsaved_changes=self.has_unsaved_changes,
            load_saved_values=self._load_saved_values,
            refresh_summaries=lambda: self.refresh_summaries(),
        )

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
        """画面上部の帯（アプリ名・設定の選択・保存ボタン・フォルダの流れ）を作る。"""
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
        self.save_button.clicked.connect(lambda: self.presets.save())
        self.save_as_button.clicked.connect(lambda: self.presets.save_as())
        self.presets_button.clicked.connect(lambda: self.presets.manage())
        self.flow_button.setToolTip("今の設定で、写真がどのフォルダからどこへ行くかを図で見る（説明用）")
        self.flow_button.clicked.connect(lambda: self.show_folder_flow())
        for b in (self.save_button, self.save_as_button, self.presets_button, self.flow_button):
            box.addWidget(b)
        self.log_button = QPushButton("ログを開く")
        self.log_button.clicked.connect(self.show_detail_log)
        box.addWidget(self.log_button)
        return header

    def _build_menu(self) -> None:
        """メニュー（ファイル・表示）を作る。"""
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

        view_menu = self.menuBar().addMenu("表示(&V)")
        theme_menu = view_menu.addMenu("配色(&C)")
        group = QActionGroup(self)
        group.setExclusive(True)
        self.theme_actions: Dict[str, QAction] = {}
        for name, label in theme.THEME_LABELS.items():
            action = QAction(label, self, checkable=True)
            action.setChecked(name == theme.THEME_NAME)
            action.setData(name)
            group.addAction(action)
            theme_menu.addAction(action)
            self.theme_actions[name] = action
        group.triggered.connect(self._on_theme_chosen)

    @Slot(QAction)
    def _on_theme_chosen(self, action: QAction) -> None:
        self.set_theme(action.data())

    def set_theme(self, name: str) -> None:
        """配色を切り替えて覚えておく（次に起動したときもこの配色。環境変数 PHOTOWORKFLOW_THEME があればそちら）。"""
        theme.set_theme(name, QApplication.instance())
        self.theme_actions[name].setChecked(True)
        preferences.save_theme(name)
        logger.info("配色を %s に切り替えました", name)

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
        self.main_cards = MainCards(
            self.config,
            open_card=self.open_card,
            show_frame_preview=self.show_frame_preview,
            open_tsv=self._open_tsv,
            open_exif_folder=self._open_exif_folder,
        )
        self.cards = {}
        for step in STEPS:
            card = self.main_cards.cards[step.key]
            card.run_requested.connect(lambda s=step: self.run_step(s.key))
            card.fields_changed.connect(self._on_fields_changed)
            self.cards[step.key] = card
            self.cards_box.addWidget(card)
        self._load_saved_values()

    # ---- カードの中の部品（MainCards が持つ） ----
    @property
    def missing_link(self) -> QPushButton:
        return self.main_cards.missing_link

    @property
    def target_all(self) -> QRadioButton:
        return self.main_cards.target_all

    @property
    def target_missing(self) -> QRadioButton:
        return self.main_cards.target_missing

    @property
    def open_tsv_button(self) -> QPushButton:
        return self.main_cards.open_tsv_button

    @property
    def open_exif_folder_button(self) -> QPushButton:
        return self.main_cards.open_exif_folder_button

    # ---- 5 のボタン ----
    def _exif_dir(self) -> Path:
        folder = self.cards["exif_export"].overrides().get("directories.to_note") or ""
        return Path(folder) / "exif_data"

    def _exif_result(self) -> Optional[ExifExportResult]:
        """最後に実行した 5 EXIF抽出・書き出しの結果。まだ実行していなければ None。"""
        return self.session.last_result("exif_export", ExifExportResult)

    @Slot()
    def _open_tsv(self) -> None:
        last = self._exif_result()
        tsv = Path(last.tsv_path if last and last.tsv_path else self._exif_dir() / EXIF_TSV_NAME)
        if tsv.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(tsv)))

    @Slot()
    def _open_exif_folder(self) -> None:
        last = self._exif_result()
        folder = Path(last.output_dir if last and last.output_dir else self._exif_dir())
        if not folder.is_dir():
            folder = folder.parent
        if folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def open_card(self, key: str) -> None:
        """カードを開いて、見える位置までスクロールする。"""
        card = self.cards.get(key)
        if card is None:
            return
        card.set_expanded(True)
        QTimer.singleShot(0, lambda: self.scroll.ensureWidgetVisible(card, 0, 40))

    # ---- 状態は session が持つ（読み取り用の近道） ----
    @property
    def config(self) -> Optional[ConfigManager]:
        return self.session.config

    @property
    def config_error(self) -> Optional[str]:
        return self.session.config_error

    @property
    def current_preset(self):
        return self.session.current_preset

    @property
    def results(self) -> Dict[str, StepResult]:
        return self.session.results

    # ---- 保存した設定（PresetsController が受け持つ） ----
    def current_name(self) -> str:
        """使っている設定の名前（保存した設定を使っていなければ CONFIG_ITEM）。"""
        return self.session.current_name()

    def current_values(self) -> Dict[str, Dict[str, Any]]:
        """今の欄の値（カード → 設定のキー → 値）。"""
        return {key: card.overrides() for key, card in self.cards.items()}

    def has_unsaved_changes(self) -> bool:
        return any(c.has_changes() for c in self.cards.values())

    def select_preset(self, name: Optional[str], ask: bool = True) -> bool:
        """設定を切り替える（None なら config.json の値）。変更中なら、捨ててよいか聞く。"""
        return self.presets.select(name, ask)

    def save_preset(self) -> bool:
        return self.presets.save()

    def save_preset_as(self, dialog: Optional[SaveDialog] = None) -> bool:
        return self.presets.save_as(dialog)

    def manage_presets(self) -> None:
        self.presets.manage()

    def _load_saved_values(self) -> None:
        """カードの欄に「保存した値」を入れる。config.json の値に、選んでいる設定の値を重ねる。"""
        if self.config is None:
            return
        for key, card in self.cards.items():
            card.load_fields(self.session.saved_values(key, [f.key for f in card.fields if f.key]))
        self._on_fields_changed()

    # ------------------------------------------------------------------
    # 設定
    # ------------------------------------------------------------------
    def _config_path(self) -> Optional[Path]:
        return self.session.config_path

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
        if self.session.load_config(config_path):
            self.log_panel.add(f"設定ファイルを読みました: {self.config.config_path}")
        else:
            self.log_panel.add(f"[エラー] {self.config_error}", ERROR)
        self.presets.announce_startup_preset()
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
        # カードの「フォント」欄もプレビューに映す
        config = with_overrides(self.config, {"frame.font": values.get("frame.font") or ""})
        dialog = FramePreviewDialog(options, values.get("external_tools.flame_config"),
                                    Path(folder) if folder else None, config, self)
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
        return build_flow_values(self.current_values(), self.config)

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
        """カードの状態の欄（GPX の件数・最新のファイルなど）を、今の欄の値で更新する。位置情報の数え直しも始める。"""
        if self.config is None:
            return
        card = self.cards["gpx_import"]
        folder = Path(card.overrides().get("directories.from_camera") or "")
        gpx = gpx_summary(folder, self.config) if str(folder) not in ("", ".") else None
        if gpx is not None:
            last = self.session.last_result("gpx_import", GpxImportResult)
            new = last.new if last is not None else None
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
        """位置情報の数え直しの結果を、位置情報書き込み・手動GPS情報付与のカードに出す。"""
        card2 = self.cards["gps_tag"]
        card2.set_kv("targets", count(s.total))
        card2.set_kv("with", count(s.with_gps))
        self.missing_link.setText(f"{count(s.without_gps)} → 手動で付ける" if s.without_gps else count(s.without_gps))
        self.missing_link.setEnabled(bool(s.without_gps))
        self.target_all.setText(f"すべて（{count(s.total)}）")
        self.target_missing.setText(f"位置情報なし（{count(s.without_gps)}）")
        self.cards["manual_gps"].set_kv("remaining", count(s.without_gps))

    def wait_for_scan(self, msecs: int = 30000) -> None:
        """位置情報の数え直しが終わるまで待つ（テスト用）。"""
        if self._scan_task is not None:
            self._scan_task.wait(msecs)

    # ------------------------------------------------------------------
    # 実行
    # ------------------------------------------------------------------
    def _card_context(self, key: str):
        """カードの欄の値で実行の状態を作る。作れなければ (None, 理由)。"""
        check = self.session.check(key, self.cards[key].overrides())
        return check.context, check.reason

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
        """手動GPS情報付与: 取り込み元のフォルダで地図のウィンドウを開く。"""
        from photoworkflow_gui.ui.manual_gps.window import MapWindow

        if self.map_window is None:
            self.map_window = MapWindow(self)
            self.map_window.panel.written.connect(self._on_gps_written)
        self.map_window.open_folder(str(ctx.from_camera_dir), ctx.config, self.target_missing.isChecked())
        self.log_panel.add(f"[3] 手動GPS情報付与　地図を開きました（{ctx.from_camera_dir}）")
        return True

    @Slot(int, int)
    def _on_gps_written(self, success: int, total: int) -> None:
        """地図のウィンドウで位置情報を書き込んだとき。カードの状態とログを更新し、位置情報を数え直す。"""
        written = self.session.record_manual_gps(ManualGpsResult(written=success, failed=total - success))
        card = self.cards["manual_gps"]
        card.set_kv("tagged", count(written))
        card.set_state("done" if success == total else "attention", datetime.now().strftime("%H:%M"))
        level = INFO if success == total else WARNING
        self.log_panel.add(f"[3] 手動GPS情報付与　{total} 枚中 {success} 枚に位置情報を書き込みました", level)
        self.start_gps_scan()
        self._update_controls()

    @Slot(object)
    def _on_step_started(self, step: StepInfo) -> None:
        self._running_key = step.key
        self._last_result = None
        self.cards[step.key].set_notice(None)
        self.cards[step.key].set_state("running")
        self.detail_dialog.view.append_line("")
        self._update_controls()

    @Slot(str, str)
    def _on_notice(self, level: str, text: str) -> None:
        """ステップ全体の警告・エラーをログ欄に出す（写真1枚ごとのものは詳しいログにだけ出る）。"""
        prefix = f"[{step_by_key(self._running_key).number}] " if self._running_key else ""
        if level == Level.ERROR.value:
            self.log_panel.add(f"{prefix}[エラー] {text}", ERROR)
        elif level == Level.WARNING.value:
            self.log_panel.add(f"{prefix}[警告] {text}", WARNING)

    @Slot(str, str)
    def _on_log_record(self, level: str, text: str) -> None:
        self.detail_dialog.view.append_line(text)
        self.log_panel.add(text, ERROR if level == "error" else WARNING)

    @Slot(str, int, int, str)
    def _on_progress(self, label: str, current: int, total: int, name: str) -> None:
        if self._running_key:
            self.cards[self._running_key].show_progress(label, current, total, name)

    @Slot(object)
    def _on_result(self, result: StepResult) -> None:
        self._last_result = result

    @Slot(object, bool)
    def _on_step_finished(self, step: StepInfo, ok: bool) -> None:
        """ステップが終わったとき。結果を記録し、カードの状態・ログ・状態の欄を更新する。"""
        self._running_key = None
        card = self.cards[step.key]
        result = self._last_result
        self.session.record_result(step.key, result)
        state, detail, level = self._apply_result(card, result, ok)
        card.set_state(state, datetime.now().strftime("%H:%M"))
        word = {"done": "完了", "attention": "完了（要確認あり）", "failed": "失敗"}[state]
        self.log_panel.add(f"[{step.number}] {step.short_label}　{word}{detail}", level)
        self.refresh_summaries()
        self._update_controls()

    def _apply_result(self, card: StepCard, r: Optional[StepResult], ok: bool):
        """ステップの結果をまとめ欄に入れ、(状態, ログの補足, ログの種類) を返す。出し方はステップの宣言にある。"""
        if not ok:
            return "failed", "", ERROR
        outcome = definition(card.step.key).describe(r)
        for warning in outcome.warnings:
            self.log_panel.add(f"[警告] {warning}", WARNING)
        for name, value in outcome.values.items():
            card.set_kv(name, value)
        attention = r is not None and r.attention
        return ("attention" if attention else "done"), outcome.detail, (WARNING if attention else INFO)

    # ------------------------------------------------------------------
    # ボタンの有効・無効
    # ------------------------------------------------------------------
    @Slot()
    def _on_fields_changed(self) -> None:
        self.unsaved_badge.setVisible(self.has_unsaved_changes())
        self._update_controls()

    def _update_controls(self) -> None:
        """実行中かどうか・設定があるかどうかに合わせて、ボタンやメニューを使える・使えないにする。"""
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
                reason = self.session.unavailable_reason()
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
        """閉じる前に、実行中の処理・位置情報の数え直し・地図のウィンドウを止める。"""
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
