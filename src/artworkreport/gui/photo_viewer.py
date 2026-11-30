"""Photo viewer with zoom/pan and interactive zone drawing.

Image pixels are scene pixels: a zone stored in the panel can be drawn back
at exactly its recorded coordinates. Drawing a polygon ends on double-click
(or Enter); a point zone ends on a single click.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
    QGraphicsView,
)

from artworkreport.i18n import _

_POINT_RADIUS = 5.0
_HANDLE_RADIUS = 6.0
_MEASURE_RADIUS = 7.0
_EDGE_BRUSH = QColor(255, 200, 40, 90)

# Overlay items carrying this flag keep a CONSTANT SCREEN size: their
# radius (in device px above) is independent of the photo resolution and
# of the zoom level.
_IGNORE_TRANSFORMS = QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations


class PhotoViewer(QGraphicsView):
    zone_drawn = Signal(str, list)  # "polygon"|"point", [QPointF image pixels]
    zone_resized = Signal(str, list)  # zone id, new [QPointF] in image pixels
    zone_clicked = Signal(str)      # zone id picked with the mouse in the image
    measurement_point_placed = Signal(str, float, float)  # id, x, y (image pixels)
    measurement_point_clicked = Signal(str)  # measurement id picked in the image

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
        self._visible: dict[str, bool] = {}
        self._edit_zone: str | None = None
        self._handles: list[QGraphicsRectItem] = []
        self._drag_index: int | None = None
        self._point_items: dict[str, QGraphicsItem] = {}
        self._point_zones: dict[str, str] = {}
        self._point_visible: dict[str, bool] = {}
        self._highlighted_point: str | None = None
        self._placing_measurement: str | None = None
        self._rect_start: QPointF | None = None
        self._rect_current: QPointF | None = None
        self._user_zoomed = False
        self._points_visible = True
        self._drag_moved = False
        self._press_scene_pos: QPointF | None = None
        self._edit_backup: list[QPointF] | None = None
        self._edit_pen: QPen | None = None
        # When True (standalone image viewer), any resize refits the photo
        # so its size always follows the window; the main photo viewer of
        # the main window keeps manual zoom through resizes.
        self.auto_fit = False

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
        self._user_zoomed = False

    def zoom_by(self, factor: float) -> None:
        self.scale(factor, factor)
        self._zoom *= factor
        if factor != 1.0:
            self._user_zoomed = True

    def rotate_90(self, clockwise: bool = True) -> None:
        """Rotate the display by 90° (view transform only — non destructive:
        the file and the stored image coordinates are untouched)."""
        self.rotate(90 if clockwise else -90)
        self.fit_in_view()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # auto_fit (standalone viewers): follow the window size UNTIL the
        # user zoomed manually — a manual zoom must survive a window resize.
        if (
            getattr(self, "auto_fit", False)
            and not self._user_zoomed
            and self._pixmap_item is not None
        ):
            self.fit_in_view()

    def wheelEvent(self, event) -> None:
        factor = 1.25 if event.angleDelta().y() > 0 else 0.8
        self.zoom_by(factor)

    def set_drawing_mode(self, mode: str | None) -> None:
        """``"polygon"``, ``"rectangle"``, ``"point"`` or ``None``
        (pan/zoom only)."""
        self._mode = mode
        self._points = []
        self._rect_start = None
        self._rect_current = None
        self._discard_temp()
        if mode:
            self.setDragMode(QGraphicsView.NoDrag)
        else:
            self.setDragMode(QGraphicsView.ScrollHandDrag)

    def set_placing_mode(self, measurement_id: str | None) -> None:
        """Enter/leave point placement for a measurement localization point."""
        self._placing_measurement = measurement_id
        if measurement_id:
            self.set_drawing_mode(None)
            self.setDragMode(QGraphicsView.NoDrag)
        else:
            self.setDragMode(QGraphicsView.ScrollHandDrag)

    def is_placing(self) -> bool:
        return self._placing_measurement is not None

    def mousePressEvent(self, event) -> None:
        scene_pos = self.mapToScene(event.position().toPoint())
        if (self._placing_measurement is not None and event.button() == Qt.LeftButton
                and self._pixmap_item is not None):
            if 0 <= scene_pos.x() <= self._pixmap_item.pixmap().width() and 0 <= scene_pos.y() <= self._pixmap_item.pixmap().height():
                measurement_id = self._placing_measurement
                self.set_placing_mode(None)
                self.measurement_point_placed.emit(measurement_id, scene_pos.x(), scene_pos.y())
                event.accept()
                return
        if (self._mode is None and self._edit_zone is None
                and event.button() == Qt.LeftButton and self.scene() is not None):
            point_id = self._measurement_point_at(scene_pos)
            if point_id:
                self.measurement_point_clicked.emit(point_id)
                event.accept()
                return
            if self._zone_items:
                zone_id = self._zone_id_at(scene_pos)
                if zone_id:
                    self.zone_clicked.emit(zone_id)
                    event.accept()
                    return
        if self._edit_zone is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            if event.button() == Qt.LeftButton:
                # left press starts a drag of the vertex (move only)
                index = self._handle_at(scene_pos)
                if index is not None:
                    self._drag_index = index
                    self._press_scene_pos = QPointF(scene_pos)
                    self._drag_moved = False
                    self.setDragMode(QGraphicsView.NoDrag)
                    event.accept()
                    return
            elif event.button() == Qt.RightButton:
                # right click on a vertex removes it, on the outline
                # between two vertices it inserts one there
                index = self._handle_at(scene_pos)
                if index is not None:
                    self._delete_vertex(index)
                    polygon = self._edit_polygon()
                    if polygon is not None:
                        self.zone_resized.emit(
                            self._edit_zone, [QPointF(p) for p in polygon]
                        )
                    event.accept()
                    return
                if self._insert_vertex_on_edge(scene_pos):
                    polygon = self._edit_polygon()
                    if polygon is not None:
                        self.zone_resized.emit(
                            self._edit_zone, [QPointF(p) for p in polygon]
                        )
                    event.accept()
                    return
        if self._mode and event.button() == Qt.LeftButton and self._pixmap_item:
            scene_pos = self.mapToScene(event.position().toPoint())
            if 0 <= scene_pos.x() <= self._pixmap_item.pixmap().width() and 0 <= scene_pos.y() <= self._pixmap_item.pixmap().height():
                if self._mode == "rectangle":
                    self._rect_start = QPointF(scene_pos)
                    self._show_rect_preview(scene_pos)
                    event.accept()
                    return
                self._add_point(QPointF(scene_pos.x(), scene_pos.y()))
                if self._mode == "point":
                    self._finish("point")
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._mode == "rectangle" and self._rect_start is not None:
            self._show_rect_preview(self.mapToScene(event.position().toPoint()))
            event.accept()
            return
        if self._edit_zone is not None and self._drag_index is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            if (not self._drag_moved and self._press_scene_pos is not None
                    and (scene_pos - self._press_scene_pos).manhattanLength() > 3):
                self._drag_moved = True
            self._move_vertex(self._drag_index, scene_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def _complete_drag(self, moved: bool) -> None:
        """Shared tail of a left drag: forget the drag state and emit the
        new geometry only when the vertex actually moved (a left click
        without movement changes nothing)."""
        self._drag_index = None
        self._drag_moved = False
        self._press_scene_pos = None
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        if moved:
            polygon = self._edit_polygon()
            if polygon is not None:
                self.zone_resized.emit(
                    self._edit_zone, [QPointF(p) for p in polygon]
                )
                # The geometry is now committed to the model (the main
                # window wrote it): Escape must cancel back to THIS state,
                # not to the pre-edit geometry (which would show the old
                # contour until the next refresh).
                self._edit_backup = [QPointF(p) for p in polygon]

    def mouseReleaseEvent(self, event) -> None:
        if (self._mode == "rectangle" and self._rect_start is not None
                and event.button() == Qt.LeftButton):
            self._finish("rectangle")
            event.accept()
            return
        if self._edit_zone is not None and self._drag_index is not None:
            self._complete_drag(self._drag_moved)
            event.accept()
            return
        super().mouseReleaseEvent(event)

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
            if self._placing_measurement is not None:
                self.set_placing_mode(None)
            elif self._edit_zone is not None:
                self._cancel_edit()  # handles disappear, geometry restored
            else:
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
        if shape == "rectangle":
            self._finish_rectangle()
            return
        if shape == "polygon" and len(self._points) < 3:
            self.set_drawing_mode(None)
            return
        points = list(self._points)
        self.set_drawing_mode(None)
        self.zone_drawn.emit(shape, points)

    def _show_rect_preview(self, pos: QPointF) -> None:
        """Live preview of the rectangle being dragged."""
        self._rect_current = QPointF(pos)
        scene = self.scene()
        if scene is None or self._rect_start is None:
            return
        rect = QRectF(self._rect_start, pos).normalized()
        if self._temp_item is None:
            self._temp_item = QGraphicsRectItem(rect)
            self._temp_item.setPen(QPen(QColor(80, 160, 255), 0))
            self._temp_item.setBrush(_EDGE_BRUSH)
            self._temp_item.setZValue(12)
            scene.addItem(self._temp_item)
        else:
            self._temp_item.setRect(rect)

    def _finish_rectangle(self) -> None:
        """Turn the dragged rectangle into a 4-corner polygon zone (a
        regular polygon zone: edition, visibility and export all apply)."""
        if self._rect_start is None or self._rect_current is None:
            self.set_drawing_mode(None)
            return
        rect = QRectF(self._rect_start, self._rect_current).normalized()
        if self._pixmap_item is not None:
            rect = rect.intersected(
                QRectF(self._pixmap_item.pixmap().rect())
            )
        if rect.width() < 2 or rect.height() < 2:
            self.set_drawing_mode(None)
            return
        corners = [
            rect.topLeft(), rect.topRight(),
            rect.bottomRight(), rect.bottomLeft(),
        ]
        self.set_drawing_mode(None)
        self.zone_drawn.emit("polygon", corners)

    def _discard_temp(self) -> None:
        if self._temp_item is not None:
            self.scene().removeItem(self._temp_item)
            self._temp_item = None

    def clear_overlays(self) -> None:
        self._zone_items = {}
        self._point_items = {}
        self._point_zones = {}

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
                # centered on its position: constant screen size (the
                # circle must not shrink on a high-resolution photo)
                item = QGraphicsEllipseItem(
                    -_POINT_RADIUS, -_POINT_RADIUS,
                    2 * _POINT_RADIUS, 2 * _POINT_RADIUS,
                )
                item.setPos(x_list[0], y_list[0])
                item.setFlag(_IGNORE_TRANSFORMS)
                item.setPen(QPen(QColor(80, 160, 255), 0))
            else:
                continue
            item.setZValue(10)
            item.setVisible(self._visible.get(zone.id, True))
            scene.addItem(item)
            self._zone_items[zone.id] = item

    def highlight_zone(self, zone_id: str | None) -> None:
        for key, item in self._zone_items.items():
            pen = item.pen()
            pen.setWidthF(0.0 if key != zone_id else 2.0)
            pen.setColor(QColor(80, 160, 255) if key != zone_id else QColor(255, 60, 60))
            item.setPen(pen)

    def highlight_point(self, measurement_id: str | None) -> None:
        """Highlight the localization point of the selected measurement
        (red marker + label); ``None`` clears the highlight."""
        self._highlighted_point = measurement_id
        self._apply_point_highlight()

    def _apply_point_highlight(self) -> None:
        """Reapply the point highlight (after a redraw as well: the markers
        are rebuilt by ``display_measurement_points``)."""
        for key, item in self._point_items.items():
            is_label = key.endswith("#label")
            base = key[:-len("#label")] if is_label else key
            selected = base == self._highlighted_point
            if is_label:
                item.setBrush(
                    QColor(255, 60, 60) if selected else QColor(20, 120, 50)
                )
                continue
            item.setBrush(
                QColor(255, 60, 60, 230) if selected else QColor(40, 180, 80, 200)
            )
            pen = item.pen()
            pen.setWidthF(2.0 if selected else 0.0)
            pen.setColor(QColor(255, 60, 60) if selected else QColor(20, 120, 50))
            item.setPen(pen)

    # ---------- zone resize (edit mode) ----------

    def enter_edit_mode(self, zone_id: str) -> bool:
        """Show draggable handles on every vertex of ``zone_id``.

        Editing gestures: left-drag a handle to move a vertex, right-click
        a handle to remove that vertex, right-click the outline between two
        vertices to insert one there, Escape to cancel (handles disappear
        and the original geometry is restored).
        """
        if self.scene() is None:
            return False
        self.leave_edit_mode()
        item = self._zone_items.get(zone_id)
        if item is None:
            return False
        if isinstance(item, QGraphicsPolygonItem):
            vertices = [QPointF(p) for p in item.polygon()]
            self._edit_backup = [QPointF(p) for p in vertices]
        else:
            vertices = [QPointF(item.pos())]
            self._edit_backup = None
        if not vertices:
            return False
        self._edit_pen = QPen(item.pen())
        item.setPen(QPen(QColor(255, 60, 60), 2.0))
        self._create_handles(vertices)
        self._edit_zone = zone_id
        self.setDragMode(QGraphicsView.NoDrag)
        return True

    def _create_handles(self, vertices) -> None:
        scene = self.scene()
        for point in vertices:
            # centered on its position, constant screen size: a handle
            # stays grabbable whatever the photo resolution or the zoom
            handle = QGraphicsRectItem(
                -_HANDLE_RADIUS, -_HANDLE_RADIUS,
                2 * _HANDLE_RADIUS, 2 * _HANDLE_RADIUS,
            )
            handle.setPos(point.x(), point.y())
            handle.setFlag(_IGNORE_TRANSFORMS)
            handle.setBrush(QColor(255, 60, 60))
            handle.setPen(QPen(QColor(255, 255, 255), 0))
            handle.setToolTip(_(_("Sommet {n}")).format(n=len(self._handles) + 1))
            handle.setZValue(20)
            scene.addItem(handle)
            self._handles.append(handle)

    def _rebuild_handles(self) -> None:
        """Recreate the handles from the current geometry (after an
        insertion or a removal of a vertex)."""
        scene = self.scene()
        for handle in self._handles:
            if scene is not None:
                try:
                    scene.removeItem(handle)
                except RuntimeError:
                    pass
        self._handles = []
        item = self._zone_items.get(self._edit_zone)
        if item is None:
            return
        if isinstance(item, QGraphicsPolygonItem):
            self._create_handles([QPointF(p) for p in item.polygon()])
        else:
            self._create_handles([item.rect().center()])

    def leave_edit_mode(self) -> None:
        scene = self.scene()
        for handle in self._handles:
            if scene is not None:
                try:
                    scene.removeItem(handle)
                except RuntimeError:
                    pass
        self._handles = []
        self._drag_index = None
        self._drag_moved = False
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        if self._edit_zone is not None:
            self._edit_zone = None

    def _cancel_edit(self) -> None:
        """Escape: discard the in-progress geometry and hide the handles."""
        item = self._zone_items.get(self._edit_zone) if self._edit_zone else None
        if item is not None and self._edit_backup is not None:
            if isinstance(item, QGraphicsPolygonItem):
                item.setPolygon(QPolygonF(self._edit_backup))
        if item is not None and self._edit_pen is not None:
            item.setPen(QPen(self._edit_pen))
        self._edit_backup = None
        self._edit_pen = None
        self.leave_edit_mode()

    def is_editing(self) -> bool:
        return self._edit_zone is not None

    def _handle_at(self, scene_pos: QPointF) -> int | None:
        tolerance = self._screen_tolerance(_HANDLE_RADIUS * 1.5)
        for index, handle in enumerate(self._handles):
            center = QPointF(handle.pos())
            if (abs(scene_pos.x() - center.x()) <= tolerance
                    and abs(scene_pos.y() - center.y()) <= tolerance):
                return index
        return None

    def _delete_vertex(self, index: int) -> bool:
        """Remove vertex ``index`` of the edited polygon (never below a
        triangle). Returns True when the geometry changed."""
        item = self._zone_items.get(self._edit_zone)
        if item is None or not isinstance(item, QGraphicsPolygonItem):
            return False
        polygon = item.polygon()
        if polygon.count() <= 3 or index >= polygon.count():
            return False
        polygon.remove(index)
        item.setPolygon(polygon)
        self._rebuild_handles()
        return True

    def _insert_vertex_on_edge(self, scene_pos: QPointF) -> bool:
        """Insert a vertex on the outline at the position nearest to
        ``scene_pos`` when the click is close to a segment (between the
        segment's two vertices). Screen-space tolerance (8 px)."""
        item = self._zone_items.get(self._edit_zone)
        if item is None or not isinstance(item, QGraphicsPolygonItem):
            return False
        polygon = item.polygon()
        count = polygon.count()
        if count < 2:
            return False
        scale = max(abs(self.transform().m11()), 0.05)
        tolerance = 8.0 / scale
        best = (None, tolerance)  # (insert index, squared distance)
        for i in range(count):
            a = polygon[i]
            b = polygon[(i + 1) % count]
            ab = b - a
            length_squared = ab.x() * ab.x() + ab.y() * ab.y()
            if length_squared <= 0:
                continue
            t = ((scene_pos.x() - a.x()) * ab.x()
                 + (scene_pos.y() - a.y()) * ab.y()) / length_squared
            t = max(0.0, min(1.0, t))
            projection = QPointF(a.x() + t * ab.x(), a.y() + t * ab.y())
            distance = (scene_pos - projection).manhattanLength()
            if distance < best[1]:
                best = (i + 1, distance)
        if best[0] is None:
            return False
        polygon.insert(best[0], scene_pos)
        item.setPolygon(polygon)
        self._rebuild_handles()
        return True

    def _move_vertex(self, index: int, scene_pos: QPointF) -> None:
        scene = self.scene()
        if scene is None or self._edit_zone is None:
            return
        item = self._zone_items.get(self._edit_zone)
        if item is None or index >= len(self._handles):
            return
        if isinstance(item, QGraphicsPolygonItem):
            polygon = item.polygon()
            polygon[index] = scene_pos
            item.setPolygon(polygon)
        else:
            item.setPos(scene_pos)
        handle = self._handles[index]
        handle.setPos(scene_pos)

    def _edit_polygon(self):
        item = self._zone_items.get(self._edit_zone)
        if item is None:
            return None
        if isinstance(item, QGraphicsPolygonItem):
            return [QPointF(p) for p in item.polygon()]
        return [QPointF(item.pos())]

    # ---------- measurement localization points ----------

    def display_measurement_points(self, points, photo_id: str) -> None:
        """Draw measurement localization points; ``points`` is a list of
        dicts {"id", "name", "x", "y", "zone_id"} in image pixels."""
        scene = self.scene()
        if scene is None:
            return
        for item in list(self._point_items.values()):
            try:
                scene.removeItem(item)
            except RuntimeError:
                pass
        self._point_items.clear()
        self._point_zones.clear()
        self._point_visible.clear()
        for point in points:
            if point.get("photo_id", photo_id) != photo_id or point.get("x") is None:
                continue
            x, y = float(point["x"]), float(point["y"])
            marker = QGraphicsEllipseItem(
                -_MEASURE_RADIUS, -_MEASURE_RADIUS,
                2 * _MEASURE_RADIUS, 2 * _MEASURE_RADIUS,
            )
            marker.setPos(x, y)
            marker.setFlag(_IGNORE_TRANSFORMS)
            marker.setBrush(QColor(40, 180, 80, 200))
            marker.setPen(QPen(QColor(20, 120, 50), 0))
            marker.setZValue(15)
            marker.setToolTip(point.get("name") or point["id"])
            scene.addItem(marker)
            self._point_items[point["id"]] = marker
            label = QGraphicsSimpleTextItem(point.get("name") or point["id"])
            label.setPos(x, y)
            label.setFlag(_IGNORE_TRANSFORMS)
            # the offset lives in the item's own transform: a DEVICE offset
            # (the text stays next to the marker at any zoom)
            label.setTransform(QTransform.fromTranslate(
                _MEASURE_RADIUS + 3, -2 * _MEASURE_RADIUS - 3
            ))
            label.setBrush(QColor(20, 120, 50))
            label.setZValue(16)
            scene.addItem(label)
            self._point_items[point["id"] + "#label"] = label
            self._point_zones[point["id"]] = point.get("zone_id", "")
            self._point_visible[point["id"]] = bool(point.get("visible", True))
        self._apply_point_visibility()
        self._apply_point_highlight()

    def set_points_visible(self, visible: bool) -> None:
        self._points_visible = visible
        self._apply_point_visibility()

    def set_point_visible(self, measurement_id: str, visible: bool) -> None:
        """Show/hide one measurement localization point (zone-tree checkbox)."""
        self._point_visible[measurement_id] = bool(visible)
        self._apply_point_visibility()

    def set_zone_visible(self, zone_id: str, visible: bool) -> None:
        self._visible[zone_id] = visible
        item = self._zone_items.get(zone_id)
        if item is not None:
            item.setVisible(visible)
        self._apply_point_visibility()
        if not visible and self._edit_zone == zone_id:
            self.leave_edit_mode()

    def _apply_point_visibility(self) -> None:
        """A point shows only when the global toggle is on AND its zone is
        visible AND the point itself is checked in the zone tree."""
        for measurement_id, item in self._point_items.items():
            base = measurement_id.removesuffix("#label")
            zone_id = self._point_zones.get(base, "")
            item.setVisible(
                self._points_visible
                and self._visible.get(zone_id, True)
                and self._point_visible.get(base, True)
            )

    def is_zone_visible(self, zone_id: str) -> bool:
        return self._visible.get(zone_id, True)

    def _screen_tolerance(self, device_px: float) -> float:
        """How many IMAGE pixels correspond to ``device_px`` SCREEN pixels
        at the current zoom (click tolerance independent of the view)."""
        scale = abs(self.transform().m11())
        return device_px / scale if scale > 0 else device_px

    def _measurement_point_at(self, scene_pos: QPointF) -> str | None:
        tolerance = self._screen_tolerance(_MEASURE_RADIUS * 1.5)
        for measurement_id, item in self._point_items.items():
            if measurement_id.endswith("#label") or not item.isVisible():
                continue
            center = QPointF(item.pos())
            if (abs(scene_pos.x() - center.x()) <= tolerance
                    and abs(scene_pos.y() - center.y()) <= tolerance):
                return measurement_id
        return None

    def _zone_id_at(self, scene_pos: QPointF) -> str | None:
        scene = self.scene()
        if scene is None:
            return None
        for item in scene.items(scene_pos):
            for zone_id, zone_item in self._zone_items.items():
                if zone_item is item:
                    return zone_id
        # Point zones ignore the view transform: the item query can miss
        # them, so test the distance explicitly.
        tolerance = self._screen_tolerance(_POINT_RADIUS * 1.5)
        for zone_id, zone_item in self._zone_items.items():
            if not isinstance(zone_item, QGraphicsEllipseItem):
                continue
            if not zone_item.isVisible():
                continue
            center = QPointF(zone_item.pos())
            if (abs(scene_pos.x() - center.x()) <= tolerance
                    and abs(scene_pos.y() - center.y()) <= tolerance):
                return zone_id
        return None
