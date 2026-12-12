"""手動GPS情報付与（ステップ3）の画面。

左に写真のサムネイル一覧（GPS の有無のバッジ付き）、右に地図。
地図をクリックするか住所を検索して位置を選び、選んだ写真に書き込む。
CUI 版では別ウィンドウ（PyQt6）だったものを、アプリの中の画面として PySide6 で作り直した。
"""

import logging
import os
from typing import Any, Dict, Optional, Tuple

from PySide6.QtCore import QObject, QSize, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.manual_gps.map_page import MAP_HTML
from photoworkflow_gui.core.manual_gps import GPS_NO, GPS_UNKNOWN, GPS_YES
from photoworkflow_gui.ui.background import BackgroundTask
from photoworkflow_gui.ui.manual_gps.workers import LoadedPhoto, WrittenPhoto, load_photos, write_photos

logger = logging.getLogger(__name__)

#: GPS の状態ごとのバッジ（文字, 地の色の配色での名前）
GPS_BADGES = {
    GPS_YES: ("GPS", "GPS_YES"),
    GPS_NO: ("GPSなし", "GPS_NO"),
    GPS_UNKNOWN: ("GPS ?", "SUBTLE"),
}

ROLE_PATH = Qt.ItemDataRole.UserRole          # ファイルのパス
ROLE_THUMB = Qt.ItemDataRole.UserRole + 1     # バッジを描く前のサムネイル（QPixmap / None）
ROLE_GPS = Qt.ItemDataRole.UserRole + 2       # GPS の状態
ROLE_COORDS = Qt.ItemDataRole.UserRole + 3    # (lat, lng) または None


class MapBridge(QObject):
    """地図（JavaScript）から座標を受け取る橋渡し役（QWebChannel で公開する）。"""

    coords_changed = Signal(float, float)

    @Slot(float, float)
    def updateCoords(self, lat: float, lng: float) -> None:  # noqa: N802 JavaScript から呼ぶ名前
        self.coords_changed.emit(lat, lng)


class ManualGpsPanel(QWidget):
    """手動GPS付与の画面。load_folder() で写真を読み込む。"""

    #: 写真への書き込みが終わった（成功件数, 全体件数）。件数の数え直しに使う
    written = Signal(int, int)
    #: 読み込みが終わった（読み込んだ件数）。届いたときには is_busy() は False
    loaded = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None, thumb_size: int = 150) -> None:
        """左にサムネイルの一覧、右に地図と書き込みのボタンを並べる。地図は初めて開くときに作る。"""
        super().__init__(parent)
        self.thumb_size = thumb_size
        self.config: Any = None
        self.current_dir = ""
        self.selected_coords: Optional[Tuple[float, float]] = None
        self.loader: Optional[BackgroundTask] = None
        self.writer: Optional[BackgroundTask] = None
        self._write_coords: Optional[Tuple[float, float]] = None
        self.items_by_path: Dict[str, QListWidgetItem] = {}
        self.browser = None  # 地図は最初に読み込むときに作る（起動を軽くするため）

        # 左: 状態とサムネイル一覧
        self.only_missing = False
        self.status_lbl = QLabel("写真を読み込んでいます…")
        self.status_lbl.setProperty("class", "mute")
        self.pbar = QProgressBar()
        self.pbar.setFixedHeight(8)
        self.pbar.setTextVisible(False)
        self.list_widget = QListWidget()
        self.list_widget.setObjectName("thumbList")
        self.list_widget.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_widget.setIconSize(QSize(thumb_size, thumb_size))
        self.list_widget.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_widget.setMovement(QListWidget.Movement.Static)
        self.list_widget.setSpacing(8)
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget.itemSelectionChanged.connect(self._on_selection_changed)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)

        self.only_missing_btn = QPushButton("GPSなしだけ選ぶ")
        self.only_missing_btn.clicked.connect(self.select_missing)
        left_top = QHBoxLayout()
        left_top.addWidget(self.status_lbl, 1)
        left_top.addWidget(self.only_missing_btn)

        left = QWidget()
        left_box = QVBoxLayout(left)
        left_box.setContentsMargins(0, 0, 0, 0)
        left_box.addLayout(left_top)
        left_box.addWidget(self.pbar)
        left_box.addWidget(self.list_widget, 1)

        # 右: 地図（あとで作る）
        self.map_holder = QWidget()
        self.map_box = QVBoxLayout(self.map_holder)
        self.map_box.setContentsMargins(0, 0, 0, 0)
        self.map_placeholder = QLabel("地図は写真を読み込むと表示します。")
        self.map_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.map_placeholder.setProperty("class", "mute")
        self.map_box.addWidget(self.map_placeholder)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(left)
        self.splitter.addWidget(self.map_holder)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)

        # 下: 座標と書き込みボタン
        self.coord_lbl = QLabel("緯度: --　経度: --")
        self.coord_lbl.setObjectName("coordLabel")
        self.save_btn = QPushButton("選んだ写真に位置を書き込む")
        self.save_btn.setObjectName("primaryButton")
        self.save_btn.clicked.connect(self.start_writing)
        bottom = QHBoxLayout()
        guide = QLabel("地図をクリックするか、地図の左上で住所を検索して位置を選びます。写真はダブルクリックで大きく表示します。")
        guide.setWordWrap(True)
        bottom.addWidget(guide, 1)
        bottom.addWidget(self.coord_lbl)
        bottom.addSpacing(12)
        bottom.addWidget(self.save_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter, 1)
        layout.addLayout(bottom)
        self.setMinimumHeight(520)
        self._update_buttons()

    # ---- 地図 ----
    def _ensure_map(self) -> None:
        """地図（QWebEngineView）と、地図の JavaScript とやり取りする仕組み（QWebChannel）を作る。"""
        if self.browser is not None:
            return
        # QtWebEngine は重いので、地図が要るときに初めて読み込む
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.browser = QWebEngineView()
        self.bridge = MapBridge()
        self.bridge.coords_changed.connect(self.on_map_clicked)
        self.channel = QWebChannel()
        self.channel.registerObject("bridge", self.bridge)
        self.browser.page().setWebChannel(self.channel)
        # 基準の URL を qrc にする。空（about:blank）のままだと、Qt 6.12 では qrc の
        # qwebchannel.js が読み込まれず、地図のクリックがアプリに届かない
        self.browser.setHtml(MAP_HTML, QUrl("qrc:///"))
        self.map_placeholder.hide()
        self.map_box.addWidget(self.browser)

    def _run_js(self, script: str) -> None:
        if self.browser is not None:
            self.browser.page().runJavaScript(script)

    # ---- 読み込み ----
    def is_busy(self) -> bool:
        return self.loader is not None or self.writer is not None

    def load_folder(self, directory: str, config: Any = None, only_missing: bool = False) -> None:
        """フォルダの写真を読み込んで一覧に並べる。only_missing なら位置情報のない写真だけを並べる。"""
        if self.writer is not None:
            return
        self.stop_loading()
        self.config = config
        self.only_missing = only_missing
        self._ensure_map()
        self.list_widget.clear()
        self.items_by_path = {}
        self.current_dir = directory
        self.pbar.setValue(0)
        self.status_lbl.setText(f"読み込み中: {directory}")
        thumb_size = self.thumb_size
        self.loader = BackgroundTask(lambda control: load_photos(control, directory, thumb_size, config),
                                     self, controlled=True)
        self.loader.progress.connect(self._add_item)
        self.loader.done.connect(self._on_load_finished)
        self.loader.finished.connect(self._on_loader_finished)
        self._loaded_count = 0
        self.loader.start()
        self._update_buttons()

    def stop_loading(self) -> None:
        if self.loader is not None:
            self.loader.cancel()
            self.loader.wait()

    @Slot()
    def _on_loader_finished(self) -> None:
        self.loader = None
        self._update_buttons()
        self.loaded.emit(self._loaded_count)

    @Slot(object)
    def _add_item(self, photo: LoadedPhoto) -> None:
        """読み込んだ写真1枚を一覧に足す。「位置情報なし」だけを出すときは、位置情報がある写真は足さない。"""
        current, total, filename, qimg, gps_info = photo.current, photo.total, photo.filename, photo.image, photo.gps
        self.pbar.setMaximum(total)
        self.pbar.setValue(current)
        self.status_lbl.setText(f"読み込み中 ({current}/{total}): {filename}")
        if self.only_missing and gps_info["state"] == GPS_YES:
            return
        path = os.path.join(self.current_dir, filename)
        item = QListWidgetItem(filename)
        item.setData(ROLE_PATH, path)
        pix = QPixmap.fromImage(qimg) if qimg is not None and not qimg.isNull() else None
        item.setData(ROLE_THUMB, pix)
        item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
        coords = (gps_info["lat"], gps_info["lng"]) if gps_info["state"] == GPS_YES else None
        self.apply_gps_state(item, gps_info["state"], coords)
        self.items_by_path[path] = item
        self.list_widget.addItem(item)

    @Slot(object)
    def _on_load_finished(self, count: int) -> None:
        """写真を読み終えたとき。枚数と、GPS あり・なし・判定できずの数を出す。"""
        n_yes, n_no, n_unknown = self.count_states()
        if count == 0:
            text = "対象の写真がありません。"
        else:
            shown = "位置情報のない写真だけ表示" if self.only_missing else f"{count} 枚"
            text = f"{shown}（GPSあり {n_yes}・GPSなし {n_no}"
            text += f"・判定できず {n_unknown}）" if n_unknown else "）"
        self.status_lbl.setText(text)
        self._loaded_count = count

    def count_states(self) -> Tuple[int, int, int]:
        states = [self.list_widget.item(i).data(ROLE_GPS) for i in range(self.list_widget.count())]
        return states.count(GPS_YES), states.count(GPS_NO), states.count(GPS_UNKNOWN)

    # ---- 表示 ----
    def apply_gps_state(self, item: QListWidgetItem, state: str, coords=None) -> None:
        """GPS の状態を一覧のアイコン・ツールチップに反映する。"""
        item.setData(ROLE_GPS, state)
        item.setData(ROLE_COORDS, coords)
        filename = os.path.basename(item.data(ROLE_PATH))
        item.setIcon(self.make_thumb_icon(item.data(ROLE_THUMB), state))
        if state == GPS_YES and coords:
            tip = f"GPSあり\n緯度: {coords[0]:.6f}\n経度: {coords[1]:.6f}"
        elif state == GPS_NO:
            tip = "GPSなし（手動で付与が必要）"
        else:
            tip = "GPS 情報を読み取れませんでした（ログを確認してください）"
        item.setToolTip(f"{filename}\n{tip}")

    def make_thumb_icon(self, pix: Optional[QPixmap], state: str) -> QIcon:
        """サムネイルを正方形の中央に置き、右上に GPS の状態のバッジを描く。"""
        size = self.thumb_size
        canvas = QPixmap(size, size)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if pix is not None and not pix.isNull():
            painter.drawPixmap((size - pix.width()) // 2, (size - pix.height()) // 2, pix)
        else:
            painter.fillRect(8, 8, size - 16, size - 16, theme.BG)
            painter.setPen(theme.SUBTLE)
            painter.drawText(canvas.rect(), Qt.AlignmentFlag.AlignCenter, "プレビューなし")
        label, color_key = GPS_BADGES[state]
        color = theme.P[color_key]
        font = QFont()
        font.setBold(True)
        font.setPixelSize(max(11, size // 13))
        painter.setFont(font)
        fm = QFontMetrics(font)
        pad_x, pad_y, margin = 7, 3, 6
        bw = fm.horizontalAdvance(label) + pad_x * 2
        bh = fm.height() + pad_y * 2
        bx, by = size - bw - margin, margin
        # 写真の上でもバッジが見えるよう、文字と同じ色の半透明の縁を付ける
        edge = QColor(theme.P["GPS_BADGE_TEXT"])
        edge.setAlpha(220)
        painter.setPen(edge)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(bx, by, bw, bh, bh / 2, bh / 2)
        painter.setPen(QColor(theme.P["GPS_BADGE_TEXT"]))
        painter.drawText(bx, by, bw, bh, Qt.AlignmentFlag.AlignCenter, label)
        painter.end()
        return QIcon(canvas)

    # ---- 選択と地図 ----
    @Slot()
    def select_missing(self) -> None:
        """GPS なしの写真だけを選ぶ。"""
        self.list_widget.clearSelection()
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.data(ROLE_GPS) == GPS_NO:
                item.setSelected(True)

    @Slot()
    def _on_selection_changed(self) -> None:
        """一覧で写真を選んだとき。位置情報がある写真なら、その位置を地図に出す。"""
        self._update_buttons()
        sel = self.list_widget.selectedItems()
        if not sel:
            return
        item = sel[0]
        coords = item.data(ROLE_COORDS)
        if item.data(ROLE_GPS) == GPS_YES and coords:
            lat, lng = coords
            # 写真の位置を地図に出す（地図からの通知はしない）
            self.on_map_clicked(lat, lng)
            self._run_js(f"updateMarker({lat}, {lng}, false);")

    @Slot(float, float)
    def on_map_clicked(self, lat: float, lng: float) -> None:
        """地図のクリック・住所検索で選んだ座標を覚える。"""
        self.selected_coords = (lat, lng)
        self.coord_lbl.setText(f"緯度: {lat:.6f}　経度: {lng:.6f}")
        self._update_buttons()

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        from photoworkflow_gui.ui.manual_gps.preview import PreviewDialog

        PreviewDialog(item.data(ROLE_PATH), self.config, self).exec()

    def _update_buttons(self) -> None:
        busy = self.is_busy()
        has_sel = bool(self.list_widget.selectedItems())
        self.save_btn.setEnabled(not busy and has_sel and self.selected_coords is not None)
        self.only_missing_btn.setEnabled(not busy and self.list_widget.count() > 0)

    # ---- 書き込み ----
    @Slot()
    def start_writing(self, confirm: bool = True) -> bool:
        """選んだ写真に、地図で選んだ位置を別スレッドで書き込む。confirm なら先に確かめる。始めたら True。"""
        selected = self.list_widget.selectedItems()
        if not selected or self.selected_coords is None or self.is_busy():
            return False
        lat, lng = self.selected_coords
        if confirm:
            answer = QMessageBox.question(
                self, "確認", f"{len(selected)} 枚に位置（緯度 {lat:.6f}・経度 {lng:.6f}）を書き込みますか？")
            if answer != QMessageBox.StandardButton.Yes:
                return False
        self.pbar.setMaximum(len(selected))
        self.pbar.setValue(0)
        paths, config = [i.data(ROLE_PATH) for i in selected], self.config
        self._write_coords = (lat, lng)
        self.writer = BackgroundTask(lambda control: write_photos(control, paths, lat, lng, config),
                                     self, controlled=True)
        self.writer.progress.connect(self._on_write_progress)
        self._write_outcome = (0, len(paths))
        self.writer.done.connect(self._on_write_done)
        self.writer.failed.connect(self._on_write_failed)
        self.writer.finished.connect(self._on_writer_finished)
        self.writer.start()
        self._update_buttons()
        return True

    @Slot(object)
    def _on_write_progress(self, photo: WrittenPhoto) -> None:
        self.pbar.setValue(photo.current)
        self.status_lbl.setText(f"書き込み中 ({photo.current}/{photo.total}): {os.path.basename(photo.path)}")
        # 成功したファイルだけ「GPSあり」にする
        item = self.items_by_path.get(photo.path)
        if photo.ok and item is not None:
            self.apply_gps_state(item, GPS_YES, self._write_coords)

    @Slot(object)
    def _on_write_done(self, result) -> None:
        self._write_outcome = (result.written, self._write_outcome[1])

    @Slot(str)
    def _on_write_failed(self, reason: str) -> None:
        logger.error("手動GPS付与の書き込みエラー: %s", reason)

    @Slot()
    def _on_writer_finished(self) -> None:
        self.writer = None
        self._on_write_finished(*self._write_outcome)

    @Slot(int, int)
    def _on_write_finished(self, success: int, total: int) -> None:
        """書き込みが終わったとき。結果を出して written を送る。失敗があれば知らせる。"""
        failed = total - success
        self.status_lbl.setText(
            f"書き込み完了: 成功 {success}・失敗 {failed}" if failed else f"書き込み完了: {success} 枚")
        self._update_buttons()
        self.written.emit(success, total)
        if failed:
            QMessageBox.warning(self, "一部失敗",
                                f"{total} 枚中 {failed} 枚の書き込みに失敗しました。\n"
                                "失敗した写真は「GPSなし」のままです。詳しくはログを見てください。")

    def shutdown(self) -> None:
        """アプリを閉じるとき: 読み込みを止め、書き込みは終わるまで待つ。"""
        self.stop_loading()
        if self.writer is not None:
            self.writer.wait(10 * 60 * 1000)
