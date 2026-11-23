"""Photo viewer with zoom/pan and interactive zone drawing.

Image pixels are scene pixels: a zone stored in the panel can be drawn back
at exactly its recorded coordinates. Drawing a polygon ends on double-click
(or Enter); a point zone ends on a single click.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsView,
)

_POINT_RADIUS = 5.0
_EDGE_BRUSH = QColor(255, 200, 40, 90)


class PhotoViewer(QGraphicsView):
    zone_drawn = Signal(str, list)  # "polygon"|"point", [QPointF image pixels]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setRenderHint(QPainter.Antialiasing, True)
        self._pixmap_item = None
        self._zone_items: dict[str, QGraphicsItem] = {}
        self._mode = None
        self._points: list[QPointF] = []
        self._temp_item: QGraphicsPathItem | None = None
        self._zoom = 1.0

    def load_photo(self, path: str | Path) -> bool:
        self.clear_overlays()
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            scene = self.scene()
            if scene is not None:
                scene.clear()
            self._pixmap_item = None
            return False
        scene = self.scene()
        if scene is None:
            from PySide6.QtWidgets import QGraphicsScene

            scene = QGraphicsScene(self)
            self.setScene(scene)
        scene.clear()
        self._pixmap_item = scene.addPixmap(pixmap)
        self.setSceneRect(QRectF(pixmap.rect()))
        self.fit_in_view()
        return True

    def fit_in_view(self) -> None:
        scene = self.scene()
        if scene is not None and not scene.itemsBoundingRect().isEmpty():
            self.fitInView(scene.itemsBoundingRect(), Qt.KeepAspectRatio)

    def zoom_by(self, factor: float) -> None:
        self.scale(factor, factor)
        self._zoom *= factor

    def wheelEvent(self, event) -> None:
        factor = 1.25 if event.angleDelta().y() > 0 else 0.8
        self.zoom_by(factor)

    def set_drawing_mode(self, mode: str | None) -> None:
        """``"polygon"``, ``"point"`` or ``None`` (pan/zoom only)."""
        self._mode = mode
        self._points = []
        self._discard_temp()
        if mode:
            self.setDragMode(QGraphicsView.NoDrag)
        else:
            self.setDragMode(QGraphicsView.ScrollHandDrag)

    def is_drawing(self) -> bool:
        return self._mode is not None

    def mousePressEvent(self, event) -> None:
        if self._mode and event.button() == Qt.LeftButton and self._pixmap_item:
            scene_pos = self.mapToScene(event.position().toPoint())
            if 0 <= scene_pos.x() <= self._pixmap_item.pixmap().width() and 0 <= scene_pos.y() <= self._pixmap_item.pixmap().height():
                self._add_point(QPointF(scene_pos.x(), scene_pos.y()))
                if self._mode == "point":
                    self._finish("point")
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if self._mode == "polygon" and event.button() == Qt.LeftButton:
            self._finish("polygon")
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self._mode == "polygon":
            self._finish("polygon")
            event.accept()
            return
        if event.key() == Qt.Key_Escape:
            self.set_drawing_mode(self._mode)
            event.accept()
            return
        super().keyPressEvent(event)

    def _add_point(self, point: QPointF) -> None:
        self._points.append(point)
        self._discard_temp()
        path = QPainterPath(self._points[0])
        for p in self._points[1:] + ([self._points[-1]] if len(self._points) < 3 else []):
            path.lineTo(p)
        item = QGraphicsPathItem(path)
        pen = QPen(QColor(255, 200, 40), 0)
        item.setPen(pen)
        self.scene().addItem(item)
        self._temp_item = item

    def _finish(self, shape: str) -> None:
        if shape == "polygon" and len(self._points) < 3:
            self.set_drawing_mode(None)
            return
        points = list(self._points)
        self.set_drawing_mode(None)
        self.zone_drawn.emit(shape, points)

    def _discard_temp(self) -> None:
        if self._temp_item is not None:
            self.scene().removeItem(self._temp_item)
            self._temp_item = None

    def clear_overlays(self) -> None:
        self._zone_items = {}

    def display_zones(self, zones, photo_id: str) -> None:
        scene = self.scene()
        if scene is None:
            return
        for item in list(self._zone_items.values()):
            scene.removeItem(item)
        self._zone_items.clear()
        for zone in zones:
            if zone.photo_id != photo_id:
                continue
            if zone.shape == "polygon" and zone.coordinates.get("x"):
                polygon = QPolygonF(
                    [QPointF(x, y) for x, y in zip(zone.coordinates["x"], zone.coordinates["y"])]
                )
                item = QGraphicsPolygonItem(polygon)
                item.setPen(QPen(QColor(80, 160, 255), 0))
                item.setBrush(_EDGE_BRUSH)
            elif zone.shape == "point":
                x_list = zone.coordinates.get("x") or [0]
                y_list = zone.coordinates.get("y") or [0]
                item = QGraphicsEllipseItem(
                    x_list[0] - _POINT_RADIUS, y_list[0] - _POINT_RADIUS,
                    2 * _POINT_RADIUS, 2 * _POINT_RADIUS,
                )
                item.setPen(QPen(QColor(80, 160, 255), 0))
            else:
                continue
            item.setZValue(10)
            scene.addItem(item)
            self._zone_items[zone.id] = item

    def highlight_zone(self, zone_id: str | None) -> None:
        for key, item in self._zone_items.items():
            pen = item.pen()
            pen.setWidthF(0.0 if key != zone_id else 2.0)
            pen.setColor(QColor(80, 160, 255) if key != zone_id else QColor(255, 60, 60))
            item.setPen(pen)
