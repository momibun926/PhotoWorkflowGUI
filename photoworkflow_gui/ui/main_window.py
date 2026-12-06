"""メイン画面。画面レイアウト「写真整理ワークフロー 画面レイアウト」のメイン画面に合わせている。

上: アプリ名・設定・ボタン / 中: 6つのステップのカードを縦に並べる / 下: ログ欄（黒地）。
カードの入力欄で変えたフォルダなどは、そのカードを実行するときだけ使う（config.json は書き換えない）。
"""

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import QObject, Qt, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup,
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
from photoworkflow_gui.core.config_manager import APP_DIR, ConfigManager
from photoworkflow_gui.core.presets import PRESETS_DIR_NAME, Preset, PresetError, PresetStore, filtered_values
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
from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.frame_preview import FramePreviewDialog
from photoworkflow_gui.ui.folder_flow import FlowValues, FolderFlowDialog, frame_dir_name
from photoworkflow_gui.ui.fields import CheckField, ChoiceField, FolderField, TextField
from photoworkflow_gui.ui.log_panel import ERROR, INFO, WARNING, DetailLogDialog, LogPanel
from photoworkflow_gui.ui.preset_dialogs import PresetsDialog, SaveDialog
from photoworkflow_gui.ui.runner import SignalSink, StepRunner
from photoworkflow_gui.ui.step_card import StepCard

logger = logging.getLogger(__name__)

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")
#: 設定の選択肢の先頭（保存した設定を使わず、config.json の値をそのまま使う）
CONFIG_ITEM = "config.json の値"


def _n(value: Any) -> str:
    """件数を 2,567 の形にする。"""
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return "–"


class _GpsScanWorker(QObject):
    """写真の位置情報の有無を別スレッドで数える。"""

    finished = Signal(object)

    def __init__(self, folder: Path, config: Optional[ConfigManager]) -> None:
        super().__init__()
        self.folder = folder
        self.config = config

    @Slot()
    def run(self) -> None:
        try:
            result = gps_summary(self.folder, self.config)
        except Exception:  # noqa: BLE001 数えられなくても画面は止めない
            logger.warning("位置情報の有無を数えられませんでした: %s", self.folder, exc_info=True)
            result = None
        self.finished.emit(result)


class MainWindow(QMainWindow):
    """アプリのメイン画面。"""

    def __init__(self, config_path: Optional[Path] = None, parent: Optional[QWidget] = None,
                 load_config: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"写真整理ワークフロー {__version__}")
        self.resize(1280, 960)
        self.setStyleSheet(theme.STYLESHEET)

        self.config: Optional[ConfigManager] = None
        self.config_error: Optional[str] = None
        self.store: Optional[PresetStore] = None
        self.current_preset: Optional[Preset] = None
        self.cards: Dict[str, StepCard] = {}
        self._running_key: Optional[str] = None
        self._opened_next: Optional[str] = None
        self._map_written = 0
        self._scan_thread: Optional[QThread] = None
        self._scan_worker: Optional[_GpsScanWorker] = None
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
        self._opened_next = None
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
        card.user_toggled = True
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

    def _card_gpx_import(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("取り込み元", "gpx_import.source_dir"))
        card.add_field(FolderField("保存先", "directories.from_camera"))
        card.add_kv("files", "位置情報ファイル数")
        card.add_kv("latest", "最新のファイル")
        card.add_kv("date", "最新の日付")
        return card

    def _card_gps_tag(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("フォルダ", "directories.from_camera"))
        card.add_field(TextField("時計のずれ補正", "gps.camera_clock_offset", hint="GPS時刻 − カメラ時刻"))
        card.add_kv("targets", "対象ファイル数")
        card.add_kv("with", "位置情報あり")
        self.missing_link = QPushButton("–")
        self.missing_link.setObjectName("linkButton")
        self.missing_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.missing_link.clicked.connect(lambda: self.open_card("manual_gps"))
        card.add_kv_widget("位置情報なし", self.missing_link)
        return card

    def _card_manual_gps(self, step: StepInfo) -> StepCard:
        card = StepCard(step, run_text="地図で開く")
        card.add_field(FolderField("フォルダ", "directories.from_camera"))
        target = QWidget()
        box = QHBoxLayout(target)
        box.setContentsMargins(0, 0, 0, 0)
        self.target_all = QRadioButton("すべて")
        self.target_missing = QRadioButton("位置情報なし")
        self.target_missing.setChecked(True)
        group = QButtonGroup(target)
        group.addButton(self.target_all)
        group.addButton(self.target_missing)
        box.addWidget(self.target_all)
        box.addWidget(self.target_missing)
        box.addStretch(1)
        card.add_widget_row("対象の写真", target)
        card.add_kv("tagged", "地図で付けた写真", "0")
        card.add_kv("remaining", "残り（位置情報なし）")
        return card

    def _card_copy(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("元フォルダ", "directories.from_camera"))
        card.add_field(FolderField("RAW 保存先", "directories.base"))
        card.add_hint("保存先の下に 年\\月\\年月日 のフォルダを作ります")
        for label, key in self._copy_target_fields():
            card.add_field(FolderField(label, key))
        card.add_field(FolderField("note", "directories.to_note"))
        card.add_field(ChoiceField("コピー後の元ファイル", "copy.trash_sources",
                                   [("ゴミ箱へ移す", True), ("そのまま残す", False)], width=200))
        card.add_kv("jpeg", "JPEG コピー")
        card.add_kv("raw", "RAW コピー")
        card.add_kv("unknown", "撮影日なし（unknown）")
        card.add_kv("trashed", "ゴミ箱へ移した元")
        return card

    def _copy_target_fields(self):
        """JPEG の追加のコピー先の欄（ラベル, キー）。config.json の書き方に合わせる。"""
        if self.config is None:
            return []
        targets = self.config.config.get("copy_targets")
        if isinstance(targets, list):
            single = len(targets) == 1
            return [("JPEGバックアップ" if single else f"JPEGバックアップ（{t.get('name', i + 1)}）",
                     f"copy_targets.{i}.path") for i, t in enumerate(targets) if isinstance(t, dict)]
        if (self.config.config.get("directories") or {}).get("to_amazon_jpeg"):
            return [("JPEGバックアップ", "directories.to_amazon_jpeg")]
        return []

    def _card_exif_export(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("元フォルダ", "directories.to_note"))
        card.add_hint("出力先: 元フォルダ\\exif_data（TSV と写真ごとの .exif）")
        card.add_kv("written", "書き出した写真")
        buttons = QWidget()
        box = QHBoxLayout(buttons)
        box.setContentsMargins(0, 4, 0, 0)
        self.open_tsv_button = QPushButton("TSV を開く")
        self.open_tsv_button.clicked.connect(self._open_tsv)
        self.open_exif_folder_button = QPushButton("フォルダを開く")
        self.open_exif_folder_button.clicked.connect(self._open_exif_folder)
        box.addWidget(self.open_tsv_button)
        box.addWidget(self.open_exif_folder_button)
        box.addStretch(1)
        card.add_side_widget(buttons)
        return card

    def _card_frame(self, step: StepInfo) -> StepCard:
        card = StepCard(step)
        card.add_field(FolderField("元フォルダ", "directories.to_note"))
        frame = ChoiceField("フレーム", "external_tools.flame_config", self._frame_options())
        preview = QPushButton("プレビュー")
        preview.setToolTip("元フォルダの写真に、選んだフレームを付けた見た目を見る（ファイルは作りません）")
        preview.clicked.connect(lambda: self.show_frame_preview())
        frame.widgets.append(preview)
        card.add_field(frame)
        card.add_field(CheckField("作成済みの写真も作り直す", "frame.overwrite_existing"))
        card.add_kv("created", "新しく作成")
        card.add_kv("skipped", "作成済みで飛ばした")
        return card

    @staticmethod
    def _frame_options():
        """フレームの選択肢（アプリのフォルダにあるレイアウト YAML）。"""
        options = []
        for path in sorted(APP_DIR.glob("*.yaml")):
            name = path.stem.replace("_example", "").replace("_", " ").title()
            options.append((f"{name}（{path.name}）", path.name))
        return options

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
        self.store = PresetStore(Path(self.config.config_path).parent / PRESETS_DIR_NAME) if self.config else None
        self.current_preset = self.store.startup() if self.store else None
        if self.current_preset is not None:
            self.log_panel.add(f"起動時に使う設定「{self.current_preset.name}」を使います")
        self._fill_preset_combo()
        self._build_cards()
        self.refresh_summaries()
        self._update_controls()
        return self.config is not None

    # ------------------------------------------------------------------
    # 保存した設定
    # ------------------------------------------------------------------
    def _fill_preset_combo(self) -> None:
        self.preset_combo.clear()
        if self.config is None:
            self.preset_combo.addItem("（設定なし）", None)
            return
        self.preset_combo.addItem(CONFIG_ITEM, None)
        for preset in self.store.list() if self.store else []:
            self.preset_combo.addItem(preset.name, preset.name)
        current = self.current_preset.name if self.current_preset else None
        self.preset_combo.setCurrentIndex(max(self.preset_combo.findData(current), 0))

    def current_values(self) -> Dict[str, Dict[str, Any]]:
        """今の欄の値（カード → 設定のキー → 値）。"""
        return {key: card.overrides() for key, card in self.cards.items()}

    def has_unsaved_changes(self) -> bool:
        return any(c.has_changes() for c in self.cards.values())

    @Slot(int)
    def _on_preset_chosen(self, index: int) -> None:
        self.select_preset(self.preset_combo.itemData(index))

    def select_preset(self, name: Optional[str], ask: bool = True) -> bool:
        """設定を切り替える（None なら config.json の値）。変更中なら、捨ててよいか聞く。"""
        if self.runner.is_running() or self.store is None:
            self._fill_preset_combo()
            return False
        if ask and self.has_unsaved_changes():
            answer = QMessageBox.question(self, "設定の切り替え", "保存していない変更があります。捨てて切り替えますか？")
            if answer != QMessageBox.StandardButton.Yes:
                self._fill_preset_combo()
                return False
        self.current_preset = self.store.find(name) if name else None
        self._fill_preset_combo()
        self._load_saved_values()
        self.log_panel.add(f"設定を「{self.current_preset.name if self.current_preset else CONFIG_ITEM}」に切り替えました")
        self.refresh_summaries()
        return True

    @Slot()
    def save_preset(self) -> bool:
        """今の設定に上書き保存する。config.json の値を使っているときは、名前を付けて保存。"""
        if self.current_preset is None:
            return self.save_preset_as()
        preset = self.current_preset
        preset.values = filtered_values(self.current_values(), preset.include)
        return self._store_preset(preset)

    @Slot()
    def save_preset_as(self, dialog: Optional[SaveDialog] = None) -> bool:
        """名前を付けて保存する。dialog を渡すとそれを使う（テスト用）。"""
        if self.store is None:
            return False
        cur = self.current_preset
        if dialog is None:
            dialog = SaveDialog([p.name for p in self.store.list()], name=cur.name if cur else "",
                                memo=cur.memo if cur else "", include=cur.include if cur else None,
                                startup=cur.startup if cur else False, parent=self)
            if dialog.exec() != SaveDialog.DialogCode.Accepted:
                return False
        preset = Preset(name=dialog.name(), memo=dialog.memo(), include=dialog.include(), startup=dialog.startup(),
                        values=filtered_values(self.current_values(), dialog.include()))
        return self._store_preset(preset)

    def _store_preset(self, preset: Preset) -> bool:
        try:
            self.current_preset = self.store.save(preset)
        except (PresetError, OSError) as e:
            QMessageBox.warning(self, "保存", f"設定を保存できませんでした: {e}")
            return False
        self.log_panel.add(f"設定「{preset.name}」を保存しました（{preset.path}）")
        self._fill_preset_combo()
        self._load_saved_values()
        return True

    @Slot()
    def manage_presets(self) -> None:
        if self.store is None:
            return
        dialog = PresetsDialog(self.store, self.current_preset.name if self.current_preset else None, self)
        dialog.changed.connect(self._on_presets_changed)
        dialog.exec()

    @Slot(str, str)
    def _on_presets_changed(self, old: str, new: str) -> None:
        if self.current_preset is not None and old == self.current_preset.name:
            # 使っている設定の名前を変えた・削除した
            found = self.store.find(new) if new else None
            if found is None:
                self.log_panel.add(f"使っていた設定「{old}」を削除したので、{CONFIG_ITEM}に戻しました", WARNING)
                self.current_preset = None
                self._load_saved_values()
            else:
                self.current_preset = found
        elif self.current_preset is not None:
            self.current_preset = self.store.find(self.current_preset.name) or self.current_preset
        self._fill_preset_combo()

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
            frame_dir_name=frame_dir_name(str(self.config.resolve_path(flame))) if flame and self.config else "",
            exif_source=str(get("exif_export", "directories.to_note")),
        )

    @Slot()
    def show_folder_flow(self) -> Optional[FolderFlowDialog]:
        """フォルダの流れを開く。メイン画面と並べて見られるように、閉じるまで操作をふさがない。"""
        if self.config is None:
            return None
        name = self.current_preset.name if self.current_preset else CONFIG_ITEM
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
        """2・3 の「位置情報あり・なし」を数え直す（別スレッド）。"""
        if self.config is None:
            return
        if self._scan_thread is not None:
            self._scan_pending = True
            return
        folder = Path(self.cards["gps_tag"].overrides().get("directories.from_camera") or "")
        if not folder.is_dir():
            self._apply_gps_summary(GpsSummary())
            return
        self._scan_thread = QThread(self)
        self._scan_worker = _GpsScanWorker(folder, self.config)
        self._scan_worker.moveToThread(self._scan_thread)
        self._scan_thread.started.connect(self._scan_worker.run)
        self._scan_worker.finished.connect(self._on_gps_scanned)
        # 数え終わったらスレッドを止める（画面側が待っているときも止まるよう、数えたスレッドで止める）
        self._scan_worker.finished.connect(self._scan_thread.quit, Qt.ConnectionType.DirectConnection)
        self._scan_thread.start()

    @Slot(object)
    def _on_gps_scanned(self, summary: Optional[GpsSummary]) -> None:
        if self._scan_thread is not None:
            self._scan_thread.quit()
            self._scan_thread.wait()
            self._scan_thread.deleteLater()
        if self._scan_worker is not None:
            self._scan_worker.deleteLater()
        self._scan_thread = self._scan_worker = None
        if summary is not None:
            self._apply_gps_summary(summary)
        if self._scan_pending:
            self._scan_pending = False
            self.start_gps_scan()

    def _apply_gps_summary(self, s: GpsSummary) -> None:
        self.gps_counts = s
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
        if self._scan_thread is not None:
            self._scan_thread.wait(msecs)
            from PySide6.QtCore import QCoreApplication

            QCoreApplication.processEvents()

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

    # ---- 5 のボタン ----
    def _exif_dir(self) -> Path:
        folder = self.cards["exif_export"].overrides().get("directories.to_note") or ""
        return Path(folder) / "exif_data"

    @Slot()
    def _open_tsv(self) -> None:
        tsv = Path(getattr(self, "_exif_tsv", "") or self._exif_dir() / EXIF_TSV_NAME)
        if tsv.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(tsv)))

    @Slot()
    def _open_exif_folder(self) -> None:
        folder = Path(getattr(self, "_exif_output", "") or self._exif_dir())
        if not folder.is_dir():
            folder = folder.parent
        if folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ------------------------------------------------------------------
    # ボタンの有効・無効、次のカード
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
        next_marked = False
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
            is_next = (not next_marked and reason is None
                       and card.state not in ("done", "attention", "running"))
            card.set_next(is_next)
            if is_next and key != self._opened_next:
                # 次に実行するカードが変わったら、そのカードを開く。前に自動で開いたカードは、
                # 利用者が開け閉めしていなければたたむ
                previous = self.cards.get(self._opened_next) if self._opened_next else None
                if previous is not None and not previous.user_toggled and previous.state != "running":
                    previous.set_expanded(False)
                self._opened_next = key
                if not card.user_toggled:
                    card.set_expanded(True)
            next_marked = next_marked or is_next
        exif_dir = self._exif_dir() if self.config is not None else None
        self.open_tsv_button.setEnabled(bool(exif_dir and (exif_dir / EXIF_TSV_NAME).is_file()))
        self.open_exif_folder_button.setEnabled(bool(exif_dir and exif_dir.parent.is_dir()))

    # ------------------------------------------------------------------
    def append_log(self, message: str) -> None:
        """ログ欄に1行足す。"""
        self.log_panel.add(message)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.runner.is_running():
            answer = QMessageBox.question(
                self, "実行中です", "処理の途中です。終わるまで待ってから閉じます。よろしいですか？")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.runner.wait(10 * 60 * 1000)
        if self._scan_thread is not None:
            self._scan_thread.wait(30000)
        if self.map_window is not None:
            self.map_window.panel.shutdown()
            self.map_window.close()
        event.accept()
