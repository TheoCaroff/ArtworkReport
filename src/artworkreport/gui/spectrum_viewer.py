"""Spectrum viewer: standalone (non-docked) window drawing one measurement.

The canvas is drawn with QPainter only: no plotting dependency. It displays
the same data as the future interactive HTML export, both fed by
``services/spectrum_data.measurement_series``.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from artworkreport.i18n import _

_MARGIN_L = 64
_MARGIN_R = 18
_MARGIN_T = 28
_MARGIN_B = 46
_COLOR_CURVE = QColor(30, 90, 200)
_COLOR_AXIS = QColor(90, 90, 90)


class SpectrumCanvas(QWidget):
    """Minimal auto-scaled curve canvas (spectra and scalar/text series)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(260)
        self._x: list[float] = []
        self._y: list[float] = []
        self._x_label = ""
        self._y_label = ""

    def set_series(self, x: dict, y: dict) -> None:
        self._x = [float(v) for v in x.get("values", [])]
        self._y = [float(v) for v in y.get("values", [])]
        self._x_label = _axis_label(x)
        self._y_label = _axis_label(y)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(255, 255, 255))
        if not self._x or not self._y:
            painter.setPen(QPen(QColor(110, 110, 110)))
            painter.drawText(self.rect(), Qt.AlignCenter, _(_('Aucune série lisible')))
            painter.end()
            return
        count = min(len(self._x), len(self._y))
        xs, ys = self._x[:count], self._y[:count]
        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        if x_max == x_min:
            x_max = x_min + 1.0
        if y_max == y_min:
            y_max = y_min + 1.0
        plot = QRectF(
            _MARGIN_L, _MARGIN_T,
            max(self.width() - _MARGIN_L - _MARGIN_R, 10),
            max(self.height() - _MARGIN_T - _MARGIN_B, 10),
        )

        def px(value: float) -> float:
            return plot.left() + (value - x_min) / (x_max - x_min) * plot.width()

        def py(value: float) -> float:
            return plot.bottom() - (value - y_min) / (y_max - y_min) * plot.height()

        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(QColor(220, 220, 220), 1))
        x_ticks = _ticks(x_min, x_max)
        y_ticks = _ticks(y_min, y_max)
        for value in x_ticks:
            gx = px(value)
            painter.drawLine(QPointF(gx, plot.top()), QPointF(gx, plot.bottom()))
        for value in y_ticks:
            gy = py(value)
            painter.drawLine(QPointF(plot.left(), gy), QPointF(plot.right(), gy))
        painter.setPen(QPen(_COLOR_AXIS, 1))
        painter.drawRect(plot)
        painter.setPen(QPen(_COLOR_CURVE, 1.4))
        painter.drawPolyline(QPolygonF([QPointF(px(a), py(b)) for a, b in zip(xs, ys)]))

        painter.setPen(QPen(QColor(60, 60, 60)))
        font = painter.font()
        font.setPointSizeF(max(font.pointSizeF() - 1, 6))
        painter.setFont(font)
        for value in x_ticks:
            gx = px(value)
            painter.drawLine(QPointF(gx, plot.bottom()), QPointF(gx, plot.bottom() + 4))
            painter.drawText(
                QRectF(gx - 30, plot.bottom() + 5, 60, 14),
                Qt.AlignHCenter | Qt.AlignTop, _fmt(value),
            )
        for value in y_ticks:
            gy = py(value)
            painter.drawLine(QPointF(plot.left() - 4, gy), QPointF(plot.left(), gy))
            painter.drawText(
                QRectF(0, gy - 8, _MARGIN_L - 8, 16),
                Qt.AlignRight | Qt.AlignVCenter, _fmt(value),
            )

        painter.setPen(QPen(QColor(40, 40, 40)))
        bold = painter.font()
        bold.setBold(True)
        painter.setFont(bold)
        painter.drawText(
            QRectF(plot.left(), plot.bottom() + 22, plot.width(), 18),
            Qt.AlignHCenter | Qt.AlignTop, self._x_label,
        )
        painter.save()
        painter.translate(14, plot.center().y())
        painter.rotate(-90)
        painter.drawText(QRectF(-plot.width() / 2, -14, plot.width(), 18),
                         Qt.AlignHCenter | Qt.AlignTop, self._y_label)
        painter.restore()
        painter.end()


def _ticks(value_min: float, value_max: float) -> list[float]:
    """Five evenly spaced tick values including the extremes."""
    return [value_min + i * (value_max - value_min) / 4 for i in range(5)]


def _axis_label(axis: dict) -> str:
    label = str(axis.get("label", "") or "")
    unit = str(axis.get("unit", "") or "")
    if label and unit:
        return f"{label} ({unit})"
    return label or unit


def _fmt(value: float) -> str:
    text = f"{value:.4g}"
    return text


class SpectrumViewerWindow(QMainWindow):
    """Non-modal, non-docked window showing one measurement's series."""

    def __init__(self, panel, panel_dir, measurement_id: str, factory=None, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        from artworkreport.services import spectrum_data

        self._measurement_id = measurement_id
        measurement = panel.measurement(measurement_id)
        if measurement is None:
            series = {"ok": False, "error": _(_('Mesure introuvable.'))}
        else:
            series = spectrum_data.measurement_series(
                panel, measurement, panel_dir, factory
            )
        zone = panel.zone(series.get("zone_id", ""))
        zone_name = zone.name if zone is not None else "?"
        title = series.get("title") or series.get("filename") or measurement_id
        self.setWindowTitle(
            _(_("Spectre — {title} ({zone})")).format(title=title, zone=zone_name)
        )

        central = QWidget(self)
        layout = QVBoxLayout(central)
        header = QLabel(
            _(_("<b>{title}</b> — zone {zone} · ")).format(
                title=title, zone=zone_name
            )
            + " · ".join(
                str(part) for part in (
                    series.get("type"), series.get("status"), series.get("profile")
                ) if part
            )
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        splitter = QSplitter(Qt.Vertical, central)
        self.canvas = SpectrumCanvas(splitter)
        if not series.get("ok"):
            self.canvas.set_series({}, {})
        else:
            self.canvas.set_series(series.get("x", {}), series.get("y", {}))
        info = QTextBrowser(splitter)
        info.setPlainText(self._info_text(series))
        splitter.addWidget(self.canvas)
        splitter.addWidget(info)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)

        bottom = QHBoxLayout()
        self.error_label = QLabel()
        bottom.addWidget(self.error_label, 1)
        layout.addLayout(bottom)
        if not series.get("ok"):
            state = series.get("state", "")
            self.error_label.setText(
                "⚠ " + str(series.get("error", _(_('Lecture impossible'))))
                + (f" [{state}]" if state else "")
            )
        if series.get("warnings"):
            self.error_label.setText("⚠ " + "; ".join(series["warnings"]))
        self.setCentralWidget(central)
        self.resize(860, 620)

    @staticmethod
    def _info_text(series: dict) -> str:
        if not series.get("ok"):
            return (
                _(_("Le fichier n'a pas pu être lu.\n\n"))
                + _(_("Erreur : {error}\n")).format(error=series.get('error', '?'))
                + _(_('Utilisez « Revérifier les fichiers » ou la relocalisation.'))
            )
        lines = [
            _(_("Fichier : {filename}")).format(
                filename=series.get('filename', '')
            ),
            _(_("Représentation : {representation}")).format(
                representation=series.get('representation', '')
            ),
            _(_("Axe X : {label} ({unit}) — {n} points")).format(
                label=series['x'].get('label', ''),
                unit=series['x'].get('unit', ''),
                n=len(series['x'].get('values', [])),
            ),
            _(_("Axe Y : {label} ({unit})")).format(
                label=series['y'].get('label', ''),
                unit=series['y'].get('unit', ''),
            ),
        ]
        metadata = series.get("metadata") or {}
        if metadata:
            lines.append("")
            lines.append(_(_('Métadonnées :')))
            lines.extend(
                f"  {key}: {value}" for key, value in sorted(metadata.items())
                if not str(key).startswith("reader_")
            )
        return "\n".join(lines)
