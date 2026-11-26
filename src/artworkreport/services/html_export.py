"""Self-contained interactive HTML export of a panel.

One single ``.html`` file carries everything a reader needs offline:
the panel metadata, the zones, the photos, the spectra payloads rendered
by the shared display engine and the original scientific files as
downloadable attachments. The ``ar-manifest`` JSON block makes the file
recognisable and re-importable by ArtworkReport.
"""

from __future__ import annotations

import base64
import datetime
import html
import json
import mimetypes
import pathlib

from artworkreport.model.panel import Panel
from artworkreport.plots.payload import ANALYSIS_TYPES, build_analysis_payload
from artworkreport.plots.resources import engine_js_source, plotly_js_source
from artworkreport.services import file_integrity

EXPORT_FORMAT = "artworkreport-html-export"
EXPORT_VERSION = 1


def build_export_document(panel: Panel, panel_dir, *, include_attachments: bool = True) -> str:
    """Build the full self-contained HTML export document of ``panel``.

    When ``include_attachments`` is true, every measurement source file
    is embedded as a base64 data URI; otherwise only its metadata is
    listed in the attachments section.
    """
    manifest = {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "panel_id": panel.id,
        "panel_name": panel.name,
        "exported_at": datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds"
        ),
    }
    data = {
        "panel": panel.to_dict(),
        "photos": _photos_data(panel, panel_dir, include_attachments),
        "attachments": _attachments_data(panel, panel_dir, include_attachments),
        "spectra": _spectra_payloads(panel, panel_dir),
    }
    return _render_page(panel, manifest, data)


def write_html_export(panel: Panel, panel_dir, path) -> pathlib.Path:
    """Build the export document and write it atomically to ``path``."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(build_export_document(panel, panel_dir), encoding="utf-8")
    tmp.replace(path)
    return path


def _photos_data(panel: Panel, panel_dir, include_attachments: bool) -> list[dict]:
    result = []
    for photo in panel.photos:
        entry = {
            "id": photo.id,
            "role": photo.role,
            "filename": photo.file.filename,
            "sha256": photo.file.sha256,
            "data_uri": None,
        }
        if include_attachments:
            path, state = file_integrity.resolve_ref(
                photo.file,
                panel_dir,
                file_integrity.resolve_search_dirs(panel, panel_dir),
                panel.data_roots,
            )
            if state == file_integrity.FileRef.RESOLVED and path is not None:
                entry["data_uri"] = _data_uri(path, _photo_mime(path))
        result.append(entry)
    return result


def _attachments_data(panel: Panel, panel_dir, include_attachments: bool) -> list[dict]:
    result = []
    for measurement in panel.measurements:
        entry = {
            "measurement_id": measurement.id,
            "label": measurement.name or measurement.source_file.filename,
            "filename": measurement.source_file.filename,
            "sha256": measurement.source_file.sha256,
            "data_uri": None,
        }
        if include_attachments:
            path, state = file_integrity.resolve_ref(
                measurement.source_file,
                panel_dir,
                file_integrity.resolve_search_dirs(panel, panel_dir),
                panel.data_roots,
            )
            if state == file_integrity.FileRef.RESOLVED and path is not None:
                entry["data_uri"] = _data_uri(path, _guess_mime(path))
        result.append(entry)
    return result


def _spectra_payloads(panel: Panel, panel_dir) -> dict:
    """One shared-engine payload per analysis family present."""
    payloads = {}
    for family in _ANALYSIS_SECTIONS:
        key = family[0]
        measurements = [
            m for m in panel.measurements if _family_of(m.type) == key
        ]
        if measurements:
            payloads[key] = build_analysis_payload(
                panel, measurements, panel_dir, key
            )
    return payloads


def _data_uri(path: pathlib.Path, mime: str) -> str:
    payload = base64.b64encode(pathlib.Path(path).read_bytes()).decode("ascii")
    return f"data:{mime};base64,{payload}"


def _photo_mime(path: pathlib.Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def _guess_mime(path: pathlib.Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


_ANALYSIS_SECTIONS = (
    ("xrf", "Spectres XRF"),
    ("raman", "Spectres Raman"),
    ("oas", "Spectres optiques (OAS)"),
)


def _family_of(measurement_type: str) -> str:
    for family, keys in ANALYSIS_TYPES.items():
        if measurement_type in keys:
            return family
    return ""


_CSS = """
body { font-family: system-ui, sans-serif; margin: 0; color: #1c2733; }
.ar-layout { display: flex; }
.ar-nav { width: 240px; flex-shrink: 0; padding: 16px; background: #f4f1ea;
          min-height: 100vh; box-sizing: border-box; }
.ar-nav ul { list-style: none; padding: 0; }
.ar-nav li { margin: 6px 0; }
.ar-main { flex: 1; padding: 16px 32px; max-width: 980px; }
.ar-chart { width: 100%; height: 420px; margin: 12px 0; }
img.ar-photo { max-width: 100%; }
table { border-collapse: collapse; margin: 12px 0; }
th, td { border: 1px solid #c9c2b4; padding: 4px 10px; text-align: left; }
th { background: #efe9dc; }
"""

_BOOTSTRAP_JS = """
(function () {
    var data = JSON.parse(
        document.getElementById("ar-data").textContent
    );
    var spectra = data.spectra || {};
    Object.keys(spectra).forEach(function (key) {
        var el = document.getElementById("chart-" + key);
        if (el && window.ArtworkReportSpectra) {
            try {
                ArtworkReportSpectra.render(el, spectra[key], {});
            } catch (err) {
                el.textContent = "Erreur d'affichage : " + err;
            }
        }
    });
})();
"""


def _render_page(panel: Panel, manifest: dict, data: dict) -> str:
    """Assemble the final HTML page (static parts + embedded JSON)."""
    title = html.escape(panel.name or "Panneau")
    subtitle_parts = [
        html.escape(panel.building or ""),
        html.escape(panel.location or ""),
    ]
    subtitle = " — ".join(p for p in subtitle_parts if p)
    manifest_json = _json_block(manifest)
    data_json = _json_block(data)
    photos_html = _photos_html(data["photos"])
    spectra_html = _spectra_html(data["spectra"])
    zones_html = _zones_html(panel)
    measures_html = _measures_html(panel)
    attachments_html = _attachments_html(data["attachments"])
    return (
        "<!DOCTYPE html>\n"
        '<html lang="fr">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{title} — ArtworkReport</title>\n"
        f"<style>{_CSS}</style>\n"
        "</head>\n"
        "<body>\n"
        f"<header><h1>{title}</h1><p>{subtitle}</p></header>\n"
        "<nav><h2>Sommaire</h2><ul>"
        '<li><a href="#informations">Informations</a></li>'
        '<li><a href="#photos">Photos</a></li>'
        '<li><a href="#spectres">Spectres</a></li>'
        '<li><a href="#mesures">Mesures</a></li>'
        '<li><a href="#pieces-jointes">Pièces jointes</a></li>'
        "</ul></nav>\n"
        "<main>\n"
        '<section id="informations"><h2>Informations</h2>'
        f"<p>{html.escape(panel.notes or '')}</p></section>\n"
        f'<section id="photos">{photos_html}</section>\n'
        f'<section id="spectres">{spectra_html}</section>\n'
        f'<section id="mesures">{measures_html}</section>\n'
        f'<section id="pieces-jointes">{attachments_html}</section>\n'
        "</main>\n"
        '<script id="ar-manifest" type="application/json">'
        f"{manifest_json}</script>\n"
        '<script id="ar-data" type="application/json">'
        f"{data_json}</script>\n"
        f"<script>{plotly_js_source()}</script>\n"
        f"<script>{engine_js_source()}</script>\n"
        f"<script>{_BOOTSTRAP_JS}</script>\n"
        "</body>\n</html>\n"
    )


def _json_block(obj) -> str:
    dumped = json.dumps(obj, ensure_ascii=False, indent=1)
    return dumped.replace("</", "<\\/")


def _photos_html(photos: list[dict]) -> str:
    parts = []
    for photo in photos:
        caption = html.escape(photo.get("filename") or "")
        if photo.get("data_uri"):
            parts.append(
                f'<img class="ar-photo" alt="{caption}" '
                f'src="{photo["data_uri"]}">'
            )
        else:
            parts.append(
                f'<p>Photo non résolue : {caption} '
                "(fichier introuvable — utilisez la relocalisation).</p>"
            )
    return "\n".join(parts)


def _spectra_html(spectra: dict) -> str:
    parts = []
    for key, chart_title in _ANALYSIS_SECTIONS:
        if key not in spectra:
            continue
        parts.append(f"<h2>{html.escape(chart_title)}</h2>")
        parts.append(f'<div class="ar-chart" id="chart-{key}"></div>')
    if not parts:
        parts.append("<p>Aucune série à afficher.</p>")
    return "\n".join(parts)


def _zones_html(panel: Panel) -> str:
    rows = []
    for zone in panel.zones:
        rows.append(
            "<tr>"
            f"<td>{html.escape(zone.name)}</td>"
            f"<td>{html.escape(zone.color_group or '')}</td>"
            f"<td>{html.escape(zone.color_subgroup or '')}</td>"
            f"<td>{html.escape(zone.notes or '')}</td>"
            "</tr>"
        )
    body = "\n".join(rows)
    return (
        "<h2>Zones</h2>"
        "<table><tr><th>Nom</th><th>Groupe</th>"
        "<th>Sous-groupe</th><th>Notes</th></tr>"
        f"{body}</table>"
    )


def _measures_html(panel: Panel) -> str:
    rows = []
    for measurement in panel.measurements:
        zone = panel.zone(measurement.zone_id)
        zone_name = zone.name if zone else ""
        rows.append(
            "<tr>"
            f"<td>{html.escape(measurement.name or '')}</td>"
            f"<td>{html.escape(zone_name)}</td>"
            f"<td>{html.escape(measurement.type)}</td>"
            f"<td>{html.escape(measurement.status)}</td>"
            f"<td>{html.escape(measurement.source_file.filename)}</td>"
            f"<td>{html.escape(measurement.notes or '')}</td>"
            "</tr>"
        )
    body = "\n".join(rows)
    return (
        "<h2>Mesures</h2>"
        "<table><tr><th>Nom</th><th>Zone</th><th>Type</th>"
        "<th>Statut</th><th>Fichier source</th><th>Notes</th></tr>"
        f"{body}</table>"
    )


def _attachments_html(attachments: list[dict]) -> str:
    parts = ["<h2>Pièces jointes</h2>",
             "<table><tr><th>Fichier</th><th>SHA-256</th>"
             "<th>Téléchargement</th></tr>"]
    for attachment in attachments:
        filename = html.escape(attachment.get("filename") or "")
        sha = html.escape(attachment.get("sha256") or "")
        if attachment.get("data_uri"):
            link = (f'<a href="{attachment["data_uri"]}" '
                    f'download="{filename}">Télécharger</a>')
            state = ""
        else:
            link = ""
            state = " (fichier introuvable)"
        parts.append(f"<tr><td>{filename}{state}</td>"
                     f"<td>{sha}</td><td>{link}</td></tr>")
    parts.append("</table>")
    return "\n".join(parts)
