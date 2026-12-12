"""フォルダの流れ（説明用の画面）。

今の欄の値で、写真がどのフォルダからどこへコピー・移動・変更されるかを図にして見せる。
説明のための画面なので、ここでは設定を変えたり、設定の良し悪しを調べたりはしない。
"""

from __future__ import annotations

import html
import os
from dataclasses import dataclass
from typing import List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Slot
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QTextDocument, QTextOption
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from photoworkflow_gui.core.folder_flow import FlowValues
from photoworkflow_gui.ui import theme

#: 箱の種類 → (背景, 枠, 枠の太さ, 点線か)。色は配色の色の名前（描くときに今の配色の色にする）
OUTSIDE, CHANGED, NORMAL, LIGHT = "outside", "changed", "normal", "light"
BOX_STYLES = {
    OUTSIDE: ("SIDE", "NUMBER", 1, True),          # 外から入ってくる
    CHANGED: ("ACCENT_SOFT", "ACCENT", 2, False),  # 写真が変更される・次の元になる
    NORMAL: ("CARD", "FIELD_LINE", 1, False),
    LIGHT: ("SIDE", "FIELD_LINE", 1, False),
}


def box_style(kind: str) -> Tuple[str, str, int, bool]:
    """箱の種類の (背景, 枠, 枠の太さ, 点線か)。色は今の配色の #rrggbb。"""
    bg, line, width, dashed = BOX_STYLES[kind]
    return theme.P[bg], theme.P[line], width, dashed

MONO = "Consolas, 'BIZ UDGothic', monospace"


def _same(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


@dataclass
class _Box:
    """図の箱1つ（場所・種類・見出し・パス・補足）。"""
    rect: QRectF
    style: str                 # 箱の種類（BOX_STYLES のキー）
    title: str
    path: str = ""
    extra: str = ""
    extra_color: str = "MUTE"  # 配色の色の名前


class FlowCanvas(QWidget):
    """フォルダの箱と矢印を描く。"""

    COL_A, COL_B, COL_C, COL_D = 0.0, 356.0, 776.0, 1136.0
    WIDTH_A, WIDTH_B, WIDTH_C, WIDTH_D = 240.0, 250.0, 260.0, 250.0
    GAP = 32.0

    def __init__(self, values: FlowValues, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.values = values
        self.boxes: List[_Box] = []
        self.arrows: List[Tuple[List[QPointF], bool, bool]] = []  # (点, 矢じり, 点線)
        self.labels: List[Tuple[QRectF, str]] = []
        self._layout()

    # ---- 配置 ----
    def _box(self, x, y, w, h, style, title, path="", extra="", extra_color="MUTE") -> _Box:
        box = _Box(QRectF(x, y, w, h), style, title, path, extra, extra_color)
        self.boxes.append(box)
        return box

    def _arrow(self, points, head=True, dashed=False) -> None:
        self.arrows.append(([QPointF(*p) for p in points], head, dashed))

    def _label(self, x, y, w, text) -> None:
        self.labels.append((QRectF(x, y, w, 18), text))

    def _layout(self) -> None:
        """欄の値から、図の箱・矢印・ラベルの位置を決める（左から、外から入るもの・取り込み元・コピー先・書き出し先の4列）。"""
        v = self.values
        a, b, c, d = self.COL_A, self.COL_B, self.COL_C, self.COL_D

        # 左: 外から入ってくるもの
        gpx = self._box(a, 56, self.WIDTH_A, 88, OUTSIDE, "位置情報ファイル（GPX）",
                        v.gpx_source or "（取り込み元が未設定）")
        cam = self._box(a, 176, self.WIDTH_A, 88, OUTSIDE, "カメラ・SDカード", "", "JPEG と RAW")
        # 中: 取り込み元
        src = self._box(b, 40, self.WIDTH_B, 240, CHANGED, "取り込み元 from_camera", v.from_camera,
                        "② ③ 位置情報をこのフォルダの写真に書き込む", "ACCENT_TEXT")
        self._arrow([(gpx.rect.right(), gpx.rect.center().y()), (b, gpx.rect.center().y())])
        self._label(gpx.rect.right() + 4, gpx.rect.center().y() - 24, b - gpx.rect.right() - 8, "① GPX をコピー")
        self._arrow([(cam.rect.right(), cam.rect.center().y()), (b, cam.rect.center().y())], dashed=True)
        self._label(cam.rect.right() + 4, cam.rect.center().y() + 8, b - cam.rect.right() - 8, "手作業でコピー")

        # 右の列: ④ 写真整理・コピーの行き先
        targets: List[_Box] = []
        y = 30.0  # 上に「④ 写真整理・コピー」の文字を置く

        def add(h, style, title, path="", extra=""):
            nonlocal y
            box = self._box(c, y, self.WIDTH_C, h, style, title, path, extra)
            targets.append(box)
            y += h + self.GAP
            return box

        note = add(96, CHANGED, "④ JPEG → note 用", v.to_note)
        for name, path in v.targets:
            add(80, NORMAL, f"④ JPEG → {name}", path)
        add(80, NORMAL, "④ RAW → 撮影日ごと", os.path.join(v.base, "年", "月", "年月日") if v.base else "")
        add(72, NORMAL, "④ 撮影日がない RAW", os.path.join(v.base, "unknown") if v.base else "")
        if v.trash_sources:
            add(64, LIGHT, "④ コピー後の元ファイル → ゴミ箱")
        else:
            add(64, LIGHT, "④ コピー後の元ファイル", "", "from_camera にそのまま残す")
        trunk_x = (src.rect.right() + c) / 2
        self._arrow([(src.rect.right(), src.rect.center().y()), (trunk_x, src.rect.center().y())], head=False)
        top = min(targets[0].rect.center().y(), src.rect.center().y())
        bottom = max(targets[-1].rect.center().y(), src.rect.center().y())
        self._arrow([(trunk_x, top), (trunk_x, bottom)], head=False)
        for box in targets:
            self._arrow([(trunk_x, box.rect.center().y()), (c, box.rect.center().y())])
        self._label(trunk_x - 66, top - 30, 132, "④ 写真整理・コピー")

        # いちばん右: ⑥ フレーム付与 と ⑤ EXIF 書き出し
        frame_src = v.frame_source or v.to_note
        frame_out = os.path.join(frame_src, v.frame_dir_name) if frame_src and v.frame_dir_name else frame_src
        dy = note.rect.top()
        if _same(frame_src, v.to_note) or not v.frame_source:
            frame = self._box(d, dy, self.WIDTH_D, 96, NORMAL, "⑥ フレーム付き画像", frame_out)
            self._arrow([(note.rect.right(), note.rect.center().y()), (d, frame.rect.center().y())])
            self._label(note.rect.right() + 4, note.rect.center().y() - 24, d - note.rect.right() - 8, "⑥ フレーム")
            dy = frame.rect.bottom() + 84
        else:
            fs = self._box(d, dy, self.WIDTH_D, 88, NORMAL, "⑥ フレームの元フォルダ", v.frame_source)
            frame = self._box(d, fs.rect.bottom() + 60, self.WIDTH_D, 88, NORMAL, "⑥ フレーム付き画像", frame_out)
            self._arrow([(fs.rect.center().x(), fs.rect.bottom()), (fs.rect.center().x(), frame.rect.top())])
            self._label(fs.rect.center().x() + 10, fs.rect.bottom() + 20, 110, "⑥ フレーム")
            dy = frame.rect.bottom() + 84

        exif_src = v.exif_source or v.to_note
        same_note = _same(exif_src, v.to_note)
        es = self._box(d, dy, self.WIDTH_D, 96, NORMAL, "⑤ EXIF の読み込み元", exif_src,
                       "④ の note 用と同じフォルダ" if same_note else "")
        eo = self._box(d, es.rect.bottom() + 60, self.WIDTH_D, 88, NORMAL, "⑤ EXIF の書き出し先",
                       os.path.join(exif_src, "exif_data") if exif_src else "", "TSV と写真ごとの .exif")
        self._arrow([(es.rect.center().x(), es.rect.bottom()), (es.rect.center().x(), eo.rect.top())])
        self._label(es.rect.center().x() + 10, es.rect.bottom() + 20, 120, "⑤ EXIF 書き出し")

        bottom = max(box.rect.bottom() for box in self.boxes)
        self.setFixedSize(QSize(int(d + self.WIDTH_D) + 2, int(bottom) + 2))

    # ---- 描画 ----
    def paintEvent(self, event) -> None:  # noqa: N802
        """矢印・箱・ラベルの順に描く（箱が矢印の上に来るように）。"""
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for points, head, dashed in self.arrows:
            self._draw_arrow(p, points, head, dashed)
        for box in self.boxes:
            self._draw_box(p, box)
        p.setPen(theme.MUTE)
        font = QFont(self.font())
        font.setPixelSize(13)
        p.setFont(font)
        for rect, text in self.labels:
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip, text)
        p.end()

    def _draw_arrow(self, p: QPainter, points: List[QPointF], head: bool, dashed: bool) -> None:
        """points を結ぶ線を描き、head なら最後に矢じりを付ける。dashed なら点線。"""
        arrow = QColor(theme.P["SUBTLE"])
        pen = QPen(arrow, 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if dashed:
            pen.setDashPattern([3, 3])
        p.setPen(pen)
        path = QPainterPath(points[0])
        for pt in points[1:]:
            path.lineTo(pt)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        if head:
            end, before = points[-1], points[-2]
            dx, dy = end.x() - before.x(), end.y() - before.y()
            length = max((dx * dx + dy * dy) ** 0.5, 1)
            ux, uy = dx / length, dy / length
            size = 9
            tri = QPolygonF([end,
                             QPointF(end.x() - ux * size - uy * size / 2, end.y() - uy * size + ux * size / 2),
                             QPointF(end.x() - ux * size + uy * size / 2, end.y() - uy * size - ux * size / 2)])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(arrow)
            p.drawPolygon(tri)

    def _draw_box(self, p: QPainter, box: _Box) -> None:
        """箱を描き、見出し・パス・補足を中に書く。"""
        bg, line, width, dashed = box_style(box.style)
        pen = QPen(QColor(line), width)
        if dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(QColor(bg))
        inset = width / 2
        p.drawRoundedRect(box.rect.adjusted(inset, inset, -inset, -inset), 10, 10)

        parts = [f'<div style="font-size:14px; font-weight:700">{html.escape(box.title)}</div>']
        if box.path:
            parts.append(f'<div style="font-family:{MONO}; font-size:12px; font-weight:700">'
                         f"{html.escape(box.path)}</div>")
        if box.extra:
            parts.append(f'<div style="font-size:12px; color:{theme.P[box.extra_color]}; font-weight:700">'
                         f"{html.escape(box.extra)}</div>")
        doc = QTextDocument()
        doc.setDefaultFont(self.font())
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(option)
        doc.setDocumentMargin(0)
        doc.setHtml(f"<div style=\"color:{theme.INK.name()}\">{''.join(parts)}</div>")
        doc.setTextWidth(box.rect.width() - 28)
        top = box.rect.top() + max((box.rect.height() - doc.size().height()) / 2, 6)
        p.save()
        p.translate(box.rect.left() + 14, top)
        doc.drawContents(p, QRectF(0, 0, box.rect.width() - 28, box.rect.height()))
        p.restore()

    def box_titles(self) -> List[str]:
        """テスト用: 箱の見出しとパス。"""
        return [f"{b.title} {b.path} {b.extra}".strip() for b in self.boxes]


class FolderFlowDialog(QDialog):
    """フォルダの流れ（説明用）。閉じるまでメイン画面と並べて見られる。"""

    def __init__(self, values: FlowValues, setting_name: str, parent: Optional[QWidget] = None) -> None:
        """values: 図に出す欄の値、setting_name: 使っている設定の名前（説明の文に出す）。"""
        super().__init__(parent)
        self.setWindowTitle("フォルダの流れ")
        self.setObjectName("flowDialog")

        title = QLabel("フォルダの流れ")
        title.setObjectName("dialogTitle")
        lead = QLabel(f"設定「{setting_name}」と今の欄の値で、写真がどのフォルダからどこへコピー・移動・変更されるかを"
                      "説明する図です。丸数字はステップ番号です。この画面で設定は変わりません。")
        lead.setWordWrap(True)
        lead.setProperty("class", "lead")

        legend = QHBoxLayout()
        legend.setSpacing(16)
        self._swatches: List[Tuple[QLabel, str]] = []
        for style, text in ((OUTSIDE, "外から入ってくる"), (CHANGED, "写真が変更される・次の元になる"),
                            (NORMAL, "コピー・書き出しの行き先")):
            swatch = QLabel()
            swatch.setFixedSize(18, 13)
            self._swatches.append((swatch, style))
            label = QLabel(text)
            label.setProperty("class", "smallMute")
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(swatch)
            row.addWidget(label)
            legend.addLayout(row)
        legend.addStretch(1)
        self._paint_swatches()
        theme.notifier.changed.connect(self._on_theme_changed)

        self.canvas = FlowCanvas(values)
        page = QWidget()
        page.setObjectName("flowPage")
        page_box = QVBoxLayout(page)
        page_box.setContentsMargins(0, 8, 0, 8)
        page_box.addWidget(self.canvas)
        page_box.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(page)
        scroll.setWidgetResizable(True)

        close = QPushButton("閉じる")
        close.setObjectName("primaryButton")
        close.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(close)

        box = QVBoxLayout(self)
        box.setContentsMargins(32, 24, 32, 20)
        box.setSpacing(10)
        box.addWidget(title)
        box.addWidget(lead)
        box.addLayout(legend)
        box.addWidget(scroll, 1)
        box.addLayout(buttons)
        self.resize(self.canvas.width() + 90, min(self.canvas.height() + 230, 900))

    def _paint_swatches(self) -> None:
        """凡例の小さな箱を、今の配色で塗る。"""
        for swatch, style in self._swatches:
            bg, line, width, dashed = box_style(style)
            swatch.setStyleSheet(f"background: {bg}; border: {width}px {'dashed' if dashed else 'solid'} {line};"
                                 "border-radius: 3px;")

    @Slot()
    def _on_theme_changed(self) -> None:
        self._paint_swatches()
        self.canvas.update()
