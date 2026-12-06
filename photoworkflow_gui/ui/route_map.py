"""画面上部の路線図。6つのステップを1本の路線の駅として描き、クリックで選べる。

画面設計（gui-design/photo-workflow-map.html）の路線図をもとにしている。
- 1〜4（from_camera が対象）はグレー、5〜6（to_note が対象）は薄い赤の帯
- 全ステップ実行のとき実行前に確認する駅の手前に、赤いひし形
- 2 から 3 へ「位置を付けられなかった写真」の赤い点線
"""

from typing import Optional, Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from photoworkflow_gui.core.steps import FROM_CAMERA, STEPS, StepInfo
from photoworkflow_gui.ui import theme

_RADIUS = 22.0
_LINE_Y = 96.0
_MARGIN_X = 24.0


class RouteMap(QWidget):
    """ステップを駅として並べた路線図。駅をクリックすると station_selected(番号の添字) を出す。"""

    station_selected = Signal(int)

    def __init__(self, steps: Sequence[StepInfo] = STEPS, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._steps = tuple(steps)
        self._current = 0
        self._hover = -1
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(720)

    # ---- 状態 ----
    def current_index(self) -> int:
        return self._current

    def set_current_index(self, index: int) -> None:
        if 0 <= index < len(self._steps) and index != self._current:
            self._current = index
            self.update()
            self.station_selected.emit(index)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt の名前)
        return QSize(1000, 184)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(720, 184)

    # ---- 位置の計算 ----
    def _station_x(self, index: int) -> float:
        n = len(self._steps)
        usable = self.width() - 2 * _MARGIN_X
        step = usable / n
        return _MARGIN_X + step * (index + 0.5)

    def station_center(self, index: int) -> QPointF:
        return QPointF(self._station_x(index), _LINE_Y)

    def _index_at(self, pos: QPointF) -> int:
        for i in range(len(self._steps)):
            c = self.station_center(i)
            # 円と、その下の名前のあたりまでをクリックできる範囲にする
            if abs(pos.x() - c.x()) <= _RADIUS + 40 and c.y() - _RADIUS - 6 <= pos.y() <= c.y() + 62:
                return i
        return -1

    # ---- マウス ----
    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        hover = self._index_at(event.position())
        if hover != self._hover:
            self._hover = hover
            self.setCursor(Qt.CursorShape.PointingHandCursor if hover >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = -1
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._index_at(event.position())
            if index >= 0:
                self.set_current_index(index)

    # ---- 描画 ----
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), theme.BG)

        self._paint_zones(p)
        self._paint_line(p)
        self._paint_detour(p)
        self._paint_confirm_marks(p)
        for i in range(len(self._steps)):
            self._paint_station(p, i)
        p.end()

    def _font(self, size: float, bold: bool = False) -> QFont:
        f = QFont(self.font())
        f.setPointSizeF(size)
        f.setBold(bold)
        return f

    def _paint_zones(self, p: QPainter) -> None:
        n = len(self._steps)
        half = (self.width() - 2 * _MARGIN_X) / n / 2
        groups = []  # (target, first, last)
        for i, s in enumerate(self._steps):
            if groups and groups[-1][0] == s.target:
                groups[-1][2] = i
            else:
                groups.append([s.target, i, i])
        p.setPen(Qt.PenStyle.NoPen)
        for target, first, last in groups:
            left = self._station_x(first) - half + 4
            right = self._station_x(last) + half - 4
            rect = QRectF(left, 8, right - left, self.height() - 16)
            p.setBrush(theme.ZONE_FROM_CAMERA if target == FROM_CAMERA else theme.ZONE_TO_NOTE)
            p.drawRoundedRect(rect, 4, 4)
            p.setPen(theme.MUTE)
            p.setFont(self._font(9))
            label = "対象: 取り込み元 from_camera" if target == FROM_CAMERA else f"対象: {target}"
            p.drawText(rect.adjusted(10, 6, -10, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, label)
            p.setPen(Qt.PenStyle.NoPen)

    def _paint_line(self, p: QPainter) -> None:
        p.setPen(QPen(theme.INK, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        p.drawLine(self.station_center(0), self.station_center(len(self._steps) - 1))

    def _paint_detour(self, p: QPainter) -> None:
        """2 から 3 へ「位置を付けられなかった写真」の赤い点線。"""
        keys = [s.key for s in self._steps]
        if "gps_tag" not in keys or "manual_gps" not in keys:
            return
        a = self.station_center(keys.index("gps_tag"))
        b = self.station_center(keys.index("manual_gps"))
        start = QPointF(a.x(), a.y() - _RADIUS)
        end = QPointF(b.x(), b.y() - _RADIUS)
        top = a.y() - _RADIUS - 34
        path = QPainterPath(start)
        path.cubicTo(QPointF(start.x(), top), QPointF(end.x(), top), end)
        p.setPen(QPen(theme.RED, 2, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        # 矢印
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.RED)
        p.drawPolygon(QPolygonF([end, QPointF(end.x() - 6, end.y() - 10), QPointF(end.x() + 6, end.y() - 10)]))
        p.setPen(theme.RED)
        p.setFont(self._font(8.5))
        mid = (start.x() + end.x()) / 2
        p.drawText(QRectF(mid - 110, top - 22, 220, 18), Qt.AlignmentFlag.AlignCenter, "位置を付けられなかった写真")

    def _paint_confirm_marks(self, p: QPainter) -> None:
        """実行前に確認する駅の手前に赤いひし形。"""
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.RED)
        for i, s in enumerate(self._steps):
            if not s.confirm or i == 0:
                continue
            x = (self._station_x(i - 1) + self._station_x(i)) / 2
            x = max(x, self._station_x(i) - _RADIUS - 26)
            d = 8.0
            p.drawPolygon(QPolygonF([
                QPointF(x, _LINE_Y - d), QPointF(x + d, _LINE_Y), QPointF(x, _LINE_Y + d), QPointF(x - d, _LINE_Y),
            ]))

    def _paint_station(self, p: QPainter, i: int) -> None:
        s = self._steps[i]
        c = self.station_center(i)
        selected = i == self._current
        hovered = i == self._hover and not selected

        p.setPen(QPen(theme.INK, 5))
        p.setBrush(theme.INK if selected else theme.BG)
        p.drawEllipse(c, _RADIUS, _RADIUS)
        if hovered:
            p.setPen(QPen(theme.RED, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, _RADIUS + 5, _RADIUS + 5)

        p.setPen(theme.BG if selected else theme.INK)
        p.setFont(self._font(15, bold=True))
        p.drawText(QRectF(c.x() - _RADIUS, c.y() - _RADIUS, 2 * _RADIUS, 2 * _RADIUS),
                   Qt.AlignmentFlag.AlignCenter, str(s.number))

        width = 150.0
        p.setPen(theme.INK)
        p.setFont(self._font(10.5, bold=True))
        p.drawText(QRectF(c.x() - width / 2, c.y() + _RADIUS + 8, width, 20),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, s.short_label)
        p.setPen(theme.RED if s.caption_alert else theme.MUTE)
        p.setFont(self._font(8.5))
        p.drawText(QRectF(c.x() - width / 2, c.y() + _RADIUS + 30, width, 18),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, s.caption)
