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
import filecmp
import html
import json
import mimetypes
import pathlib
import shutil

import yaml

from artworkreport.i18n import _, current_language
from artworkreport.model.panel import Panel
from artworkreport.plots.payload import analysis_types, build_analysis_payload
from artworkreport.plots.resources import engine_js_source, plotly_js_source
from artworkreport.profile_service import (
    definition_to_yaml,
    embedded_definitions,
    load_builtin_families,
    load_builtin_profiles,
)
from artworkreport.services import file_integrity

EXPORT_FORMAT = "artworkreport-html-export"
EXPORT_VERSION = 1


def build_export_document(
    panel: Panel, panel_dir, *, include_attachments: bool = True,
    attachments_mode: str | None = None, images_mode: str = "embedded",
    factory=None, output_dir=None,
) -> str:
    """Build the full self-contained HTML export document of ``panel``.

    ``attachments_mode`` drives the measurement source files:
    "embedded" (base64 data URI in the page, the default), "separate"
    (files copied to the shared ``pieces/`` folder next to the HTML,
    together with the separate images) or "none" (metadata listed
    only). The legacy ``include_attachments=False`` maps to "none".
    ``images_mode`` drives the zone and measurement pictures:
    "embedded" (base64 in the page), "separate" (files copied to the
    shared ``pieces/`` folder next to the HTML) or "none" (references
    listed only). ``output_dir`` is the folder that will receive the
    HTML file: the separate pieces/ folder is created there (next to
    the panel directory when not given) — measurements and pictures
    share the same folder. When ``factory`` is given, the definitions
    of the non-builtin reading profiles used by the panel are embedded
    too (``profiles`` block), so an import on another machine reads the
    data exactly as this export does.
    """
    mode = attachments_mode or (
        "embedded" if include_attachments else "none"
    )
    if mode not in ("embedded", "separate", "none"):
        raise ValueError(f"Unknown attachments mode {mode!r}")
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
        "photos": _photos_data(panel, panel_dir, mode != "none"),
        "attachments": _attachments_data(
            panel, panel_dir, mode, factory, output_dir
        ),
        "images": _images_data(panel, panel_dir, images_mode, output_dir),
        "spectra": _spectra_payloads(panel, panel_dir, factory),
        "analysis_sections": _analysis_sections(panel, factory),
        "profiles": _embedded_profiles(panel, factory),
        "analyses": _embedded_families(factory),
    }
    return _render_page(panel, manifest, data)


def _embedded_profiles(panel: Panel, factory) -> dict[str, str]:
    """YAML definitions of the non-builtin profiles used by the panel.

    Definitions already embedded in the panel (imported panels carry
    theirs) travel unchanged; plain keys are resolved through ``factory``
    when it is provided. Builtin profiles ship with the package and are
    never embedded.
    """
    builtin = set(load_builtin_profiles())
    embedded = dict(embedded_definitions(panel.read_profiles))
    if factory is not None:
        for key, value in (panel.read_profiles or {}).items():
            if key in embedded or key in builtin:
                continue
            profile = factory.profiles.get(key)
            if profile is not None:
                embedded[key] = definition_to_yaml(profile)
    return embedded


def _images_data(panel: Panel, panel_dir, mode: str, output_dir=None) -> list[dict]:
    """Collect the pictures attached to zones and measurements.

    Each item carries the owner (zone or measurement) so the page can
    group the pictures per zone, then per measurement.
    """
    items = []
    for zone in panel.zones:
        for image in zone.images:
            items.append({
                "owner_type": "zone",
                "owner_id": zone.id,
                "owner_name": zone.name,
                "label": image.label,
                "notes": image.notes,
                "filename": image.file.filename,
                "src": _image_src(panel, image.file, panel_dir, mode, output_dir),
                "index": len(items),
            })
    for measurement in panel.measurements:
        zone = panel.zone(measurement.zone_id)
        for image in measurement.images:
            items.append({
                "owner_type": "measurement",
                "owner_id": measurement.id,
                "owner_name": measurement.name
                    or measurement.source_file.filename,
                "zone_name": zone.name if zone else "",
                "label": image.label,
                "notes": image.notes,
                "filename": image.file.filename,
                "src": _image_src(panel, image.file, panel_dir, mode, output_dir),
                "index": len(items),
            })
    return items


def _image_src(panel: Panel, ref, panel_dir, mode: str,
               output_dir=None) -> str | None:
    """Resolve one image reference to a displayable source.

    "embedded" returns a base64 data URI; "separate" copies the file to
    a pieces/ folder next to the future HTML (``output_dir``) and
    returns the relative path — two different files sharing a name get
    distinct copies (name_2.ext…), an identical file is reused;
    "none" returns None (reference listed, picture not exported).
    """
    resolved, state = file_integrity.resolve_ref(
        ref, panel_dir,
        file_integrity.resolve_search_dirs(panel, panel_dir),
        panel.data_roots,
    )
    if state != file_integrity.FileRef.RESOLVED or resolved is None:
        return None
    if mode == "embedded":
        return _data_uri(resolved, _photo_mime(resolved))
    if mode == "separate":
        return _copy_to_pieces(resolved, output_dir or pathlib.Path(panel_dir).parent)
    return None


def _copy_to_pieces(resolved: pathlib.Path, output_dir) -> str:
    """Copy one file to the shared ``pieces/`` folder next to the future
    HTML (``output_dir``) and return its relative path.

    Measurements and pictures share the same folder. Two different files
    sharing a name get distinct copies (name_2.ext…), an identical file
    is reused.
    """
    pieces = pathlib.Path(output_dir) / "pieces"
    pieces.mkdir(parents=True, exist_ok=True)
    target = pieces / resolved.name
    relative = f"pieces/{resolved.name}"
    if target.exists() and not filecmp.cmp(resolved, target, shallow=False):
        index = 2
        candidate = pieces / f"{resolved.stem}_{index}{resolved.suffix}"
        while candidate.exists() and not filecmp.cmp(
            resolved, candidate, shallow=False
        ):
            index += 1
            candidate = pieces / f"{resolved.stem}_{index}{resolved.suffix}"
        target = candidate
        relative = f"pieces/{target.name}"
    if not target.exists():
        shutil.copyfile(resolved, target)
    return relative


def write_html_export(
    panel: Panel, panel_dir, path, *, include_attachments: bool = True,
    attachments_mode: str | None = None, images_mode: str = "embedded",
    factory=None,
) -> pathlib.Path:
    """Build the export document (with the dialog options) and write it
    atomically to ``path``; the separate pieces/ folder is created next
    to it."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    # newline="\n": no OS translation, the exported bytes (and the
    # SHA-256 distributed with the report) are reproducible everywhere.
    tmp.write_text(
        build_export_document(
            panel, panel_dir,
            include_attachments=include_attachments,
            attachments_mode=attachments_mode,
            images_mode=images_mode,
            factory=factory,
            output_dir=path.parent,
        ),
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)
    return path


def _resolved_size(ref, panel_dir, panel) -> int:
    """Size in bytes of a referenced file, WITHOUT hashing or directory
    walks (instant estimate): the file is taken where the reference says
    it is; a relocated file falls back to the size stored at enrolment
    (``byte_size``)."""
    candidate = pathlib.Path(panel_dir) / ref.relative
    try:
        if candidate.is_file():
            return candidate.stat().st_size
    except OSError:
        pass
    return int(getattr(ref, "byte_size", 0) or 0)


def _page_overhead(panel: Panel) -> int:
    """Size of the rendered page WITHOUT any embedded payload: CSS, HTML
    structure, photo and picture placeholders, measures table, plotly.js
    and the display engine (pure string building, no file access). The
    embedded payloads live only in the ar-data block: the total is this
    page plus ONCE their base64 footprint."""
    photos = [
        {"id": p.id, "role": p.role, "filename": p.file.filename,
         "sha256": "", "data_uri": None}
        for p in panel.photos
    ]
    attachments = [
        {"measurement_id": m.id,
         "label": m.name or m.source_file.filename,
         "filename": m.source_file.filename, "sha256": "",
         "data_uri": None, "zone": "", "folder": ""}
        for m in panel.measurements
    ]
    images = []
    for zone in panel.zones:
        for image in zone.images:
            images.append({
                "owner_type": "zone", "owner_id": zone.id,
                "owner_name": zone.name, "label": image.label,
                "notes": image.notes, "filename": image.file.filename,
                "src": None, "index": len(images),
            })
    for measurement in panel.measurements:
        for image in measurement.images:
            images.append({
                "owner_type": "measurement", "owner_id": measurement.id,
                "owner_name": measurement.name
                    or measurement.source_file.filename,
                "zone_name": "", "label": image.label,
                "notes": image.notes, "filename": image.file.filename,
                "src": None, "index": len(images),
            })
    data = {
        "panel": panel.to_dict(),
        "photos": photos,
        "attachments": attachments,
        "images": images,
        "spectra": {},
        "analysis_sections": _analysis_sections(panel, None),
    }
    manifest = {"format": EXPORT_FORMAT, "version": EXPORT_VERSION}
    return len(_render_page(panel, manifest, data).encode("utf-8"))


def estimate_export_sizes(
    panel: Panel, panel_dir, *, include_attachments: bool = True,
    attachments_mode: str | None = None, images_mode: str = "embedded",
    factory=None,
) -> dict:
    """Byte sizes of the data sections of the future export.

    Returns ``photo``, ``attachments`` and ``images`` (bytes of the files
    that would be embedded in the page), ``pieces`` (the shared separate
    ``pieces/`` folder when ``images_mode`` or ``attachments_mode`` is
    "separate" — pictures AND measurement files), ``fixed`` (plotly.js +
    display engine, for display) and ``page`` (the rendered page WITHOUT
    payloads — already includes the fixed scripts) and ``total`` (the
    estimated HTML size). The payloads are embedded ONCE (in the ar-data
    block; the page tags are filled by JavaScript at display time), so
    the base64 footprint is counted once. No file is hashed and no
    directory is walked: files in place are measured directly, relocated
    ones use the size stored at enrolment — the estimate stays
    instantaneous even on big trees. The JSON of the spectra series
    (rebuilt from the files at export time) is not included.
    """
    mode = attachments_mode or (
        "embedded" if include_attachments else "none"
    )
    photo = sum(_resolved_size(p.file, panel_dir, panel) for p in panel.photos)
    attachments = (
        sum(_resolved_size(m.source_file, panel_dir, panel)
            for m in panel.measurements)
        if mode == "embedded" else 0
    )
    images = (
        images_bytes_total(panel, panel_dir)
        if images_mode == "embedded" else 0
    )
    pieces = 0
    if images_mode == "separate":
        pieces += images_bytes_total(panel, panel_dir)
    if mode == "separate":
        pieces += sum(_resolved_size(m.source_file, panel_dir, panel)
                      for m in panel.measurements)
    fixed = len(plotly_js_source().encode("utf-8")) + \
        len(engine_js_source().encode("utf-8"))
    page = _page_overhead(panel)
    data = photo + attachments + images
    return {
        "photo": photo,
        "attachments": attachments,
        "images": images,
        "pieces": pieces,
        "fixed": fixed,
        "page": page,
        "total": page + data * 4 // 3,
    }


def images_bytes_total(panel: Panel, panel_dir) -> int:
    """Total bytes of every zone/measurement picture that can be resolved."""
    return (
        sum(_resolved_size(i.file, panel_dir, panel)
            for z in panel.zones for i in z.images)
        + sum(_resolved_size(i.file, panel_dir, panel)
              for m in panel.measurements for i in m.images)
    )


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


def _attachments_data(
    panel: Panel, panel_dir, mode: str, factory=None, output_dir=None,
) -> list[dict]:
    """Attachments section of the export.

    ``mode`` is "embedded" (base64 data URI in the page), "separate"
    (file copied to the shared ``pieces/`` folder; the entry carries the
    relative path — the bootstrap fills the download links with it and
    the HTML re-import reads it back) or "none" (metadata only).
    """
    table = analysis_types(factory)
    result = []
    for measurement in panel.measurements:
        zone = panel.zone(measurement.zone_id)
        family = _family_of(measurement.type, table) or _("Autres")
        family_label = {"xrf": "XRF", "raman": "Raman", "oas": "OAS"}.get(
            family, family
        )
        status_label = {"raw": _("brut"), "processed": _("traité"),
                        "interpreted": _("interprété")}.get(
            measurement.status, measurement.status)
        entry = {
            "measurement_id": measurement.id,
            "label": measurement.name or measurement.source_file.filename,
            "filename": measurement.source_file.filename,
            "sha256": measurement.source_file.sha256,
            "data_uri": None,
            "zone": zone.name if zone else _("(sans zone)"),
            "folder": f"{family_label} {status_label}",
        }
        if mode != "none":
            path, state = file_integrity.resolve_ref(
                measurement.source_file,
                panel_dir,
                file_integrity.resolve_search_dirs(panel, panel_dir),
                panel.data_roots,
            )
            if state == file_integrity.FileRef.RESOLVED and path is not None:
                if mode == "separate":
                    entry["data_uri"] = _copy_to_pieces(
                        path,
                        output_dir if output_dir
                        else pathlib.Path(panel_dir).parent,
                    )
                else:
                    entry["data_uri"] = _data_uri(path, _guess_mime(path))
        result.append(entry)
    return result


def _analysis_families_of(factory=None) -> dict:
    """Family definitions of the export: the factory's when it carries
    some (user families included), the built-ins otherwise."""
    families = getattr(factory, "families", None) if factory is not None else None
    return families if families else load_builtin_families()


def _analysis_sections(panel: Panel, factory=None) -> list[tuple[str, str]]:
    """Ordered (family id, section title) of the families that have
    measurements in the panel — the export tabs."""
    table = analysis_types(factory)
    sections = []
    for family in sorted(
        _analysis_families_of(factory).values(),
        key=lambda family: (family.order, family.id),
    ):
        if any(_family_of(m.type, table) == family.id for m in panel.measurements):
            sections.append(
                (family.id, family.section_label or f"Spectres {family.label}")
            )
    return sections


def _spectra_payloads(panel: Panel, panel_dir, factory=None) -> dict:
    """One shared-engine payload per analysis family present."""
    table = analysis_types(factory)
    payloads = {}
    for key, _title in _analysis_sections(panel, factory):
        measurements = [
            m for m in panel.measurements if _family_of(m.type, table) == key
        ]
        if measurements:
            payloads[key] = build_analysis_payload(
                panel, measurements, panel_dir, key, factory
            )
    return payloads


def _data_uri(path: pathlib.Path, mime: str) -> str:
    payload = base64.b64encode(pathlib.Path(path).read_bytes()).decode("ascii")
    return f"data:{mime};base64,{payload}"


def _photo_mime(path: pathlib.Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def _guess_mime(path: pathlib.Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"





def _family_of(measurement_type: str, table: dict) -> str:
    for family, keys in table.items():
        if measurement_type in keys:
            return family
    return ""


_CSS = """
body { font-family: system-ui, sans-serif; margin: 0; color: #1c2733; }
html { scroll-behavior: smooth; }
.ar-toc { position: sticky; top: 0; z-index: 10; display: flex; gap: 4px;
          flex-wrap: wrap; background: #f4f0e8;
          border-bottom: 1px solid #c9c2b4; padding: 8px 32px; }
.ar-toc a { color: #1c2733; text-decoration: none; padding: 4px 12px;
            border-radius: 4px; }
.ar-toc a:hover { background: #e2dcc9; }
.ar-section { margin: 16px 32px; }
#visualisation { display: flex; gap: 16px; align-items: flex-start;
                 margin: 16px 32px; }
.ar-photo-col { flex: 0 0 33%; max-width: 33%; }
.ar-chart-col { flex: 1 1 auto; min-width: 0; }
.ar-chart { width: 100%; height: 420px; }
img.ar-photo { width: 100%; max-width: 100%; }
.ar-zone-comment { font-style: italic; color: #555; margin: 4px 0 8px 0; }
.ar-tabs { display: flex; gap: 4px; margin-bottom: 0; }
.ar-tab { padding: 6px 16px; border: 1px solid #c9c2b4; border-bottom: none;
          background: #efe9dc; cursor: pointer; }
.ar-tab.ar-tab-active { background: #1c2733; color: #fff; }
.ar-chart-frame { border: 1px solid #c9c2b4; padding: 8px; }
.ar-photo-wrap { margin-bottom: 16px; }
.ar-photo-box { position: relative; }
.ar-photo-box img { display: block; }
.ar-zone-overlay { position: absolute; top: 0; left: 0;
                   width: 100%; height: 100%; pointer-events: none; }
.ar-zone-overlay polygon, .ar-zone-overlay circle { pointer-events: auto;
               cursor: pointer; }
.ar-zone-list { list-style: none; padding: 0; }
.ar-zone-list li { margin: 4px 0; }
#ar-zone-tree { display: flex; flex-wrap: wrap; gap: 16px 32px;
                align-items: flex-start; margin-top: 16px; }
.ar-tree-group { border: 1px solid #d5d5d5; border-radius: 4px;
                 padding: 8px 12px; background: #fafafa;
                 max-width: 100%; }
.ar-tree-children, .ar-tree-subgroup details { display: flex;
                 flex-direction: column; }
.ar-tree-zone { display: block; }
.ar-tree-subgroup { margin-left: 16px; padding-left: 8px;
                    border-left: 2px solid #ddd; }
table { border-collapse: collapse; margin: 12px 0; }
.ar-images { display: flex; flex-wrap: wrap; gap: 12px; }
.ar-images figure { margin: 0; max-width: 240px; }
.ar-images img { max-width: 100%; height: auto; display: block; }
.ar-images figcaption { font-size: 0.85em; color: #555; padding-top: 4px; }
.ar-zone-tip { position: absolute; display: none; background: #fffbe8;
               border: 1px solid #b8a860; padding: 8px 12px;
               z-index: 100; max-width: 280px; }
.ar-row-hl td { background: #fff3bf; }
th, td { border: 1px solid #c9c2b4; padding: 4px 10px; text-align: left; }
th { background: #efe9dc; }
"""

_JS_LABEL_KEYS = (
    "Longueur d'onde (nm)", "Décalage Raman (cm⁻¹)", "Nombre d'onde (cm⁻¹)",
    "Énergie (eV)",
    "Énergie (keV)", "Canal", "Natif", "Absorbance", "Transmittance (%)",
    "Intensité", "Intensité ({unit})",
    "Données brutes", "Erreur d'affichage : ", "Erreur JS : ",
    "(sans groupe)", "(sans zone)", "Aucune", "Aire totale",
    "Soustraire le minimum", "Maximum = 1", "Min soustrait, max = 1",
    "Légende", "Arc-en-ciel",
    "Toutes les longueurs d'onde",
)

_BOOTSTRAP_JS = """
(function () {
    function L(fr) {
        return (window.AR_LABELS && window.AR_LABELS[fr]) || fr;
    }
    try {
    var data = JSON.parse(
        document.getElementById("ar-data").textContent
    );
    // The embedded payloads live ONLY in ar-data: fill the rendered
    // tags (photo, zone/measurement pictures, download links) from it.
    (data.photos || []).forEach(function (p) {
        if (!p.data_uri) return;
        var wrap = document.querySelector('[data-photo-id="' + p.id + '"]');
        if (wrap) {
            var img = wrap.querySelector("img");
            if (img) { img.src = p.data_uri; }
        }
    });
    (data.images || []).forEach(function (im) {
        if (!im.src) return;
        var img = document.querySelector(
            'img[data-ar-image="' + im.index + '"]'
        );
        if (img) { img.src = im.src; }
    });
    (data.attachments || []).forEach(function (a) {
        if (!a.data_uri) return;
        document.querySelectorAll(
            'a[data-ar-download="' + a.measurement_id + '"]'
        ).forEach(function (link) { link.href = a.data_uri; });
    });
    var spectra = data.spectra || {};
    var currentTab = null;
    var treeReady = false;
    var zones = (data.panel && data.panel.zones) || [];
    var built = {};
    var AXES_LABELS = {
        "nm": L("Longueur d'onde (nm)"), "cm^-1": L("Nombre d'onde (cm\u207b\u00b9)"),
        "eV": L("Énergie (eV)"), "keV": L("Énergie (keV)"),
        "canal": L("Canal"), "native": L("Natif"),
        "2theta": "2θ (deg)", "d": "d (Å)",
    };
    var Y_LABELS = {
        "absorbance": L("Absorbance"), "transmittance": L("Transmittance (%)"),
    };

    function axesOf(payload) {
        var out = [];
        payload.series.forEach(function (s) {
            var axes = (s.options && s.options.axes) || [];
            axes.forEach(function (a) {
                if (out.indexOf(a) === -1) out.push(a);
            });
        });
        return out;
    }

    function buildControls(name, payload) {
        var bar = document.getElementById("controls-" + name);
        if (!bar) return;
        var axes = axesOf(payload);
        var yModes = (payload.series[0] &&
                      payload.series[0].options &&
                      payload.series[0].options.y_modes) || [];
        if (axes.length > 1) {
            var sel = document.createElement("select");
            sel.setAttribute("data-opt", "x_mode");
            axes.forEach(function (mode) {
                var opt = document.createElement("option");
                opt.value = mode;
                opt.textContent = AXES_LABELS[mode] || mode;
                sel.appendChild(opt);
            });
            bar.appendChild(sel);
        }
        if (yModes.length) {
            var ysel = document.createElement("select");
            ysel.setAttribute("data-opt", "y_mode");
            yModes.forEach(function (mode) {
                var opt = document.createElement("option");
                opt.value = mode;
                opt.textContent = Y_LABELS[mode] || mode;
                ysel.appendChild(opt);
            });
            bar.appendChild(ysel);
        }
        var lambdas = [];
        payload.series.forEach(function (s) {
            if (s.ok === false || s.wavelength_a == null) return;
            if (lambdas.indexOf(s.wavelength_a) === -1) lambdas.push(s.wavelength_a);
        });
        if (lambdas.length > 1) {
            var lsel = document.createElement("select");
            lsel.setAttribute("data-opt", "wavelength_filter");
            var all = document.createElement("option");
            all.value = "";
            all.textContent = L("Toutes les longueurs d'onde");
            lsel.appendChild(all);
            lambdas.sort(function (a, b) { return a - b; }).forEach(function (value) {
                var opt = document.createElement("option");
                opt.value = String(value);
                opt.textContent = value.toFixed(4) + " Å";
                lsel.appendChild(opt);
            });
            bar.appendChild(lsel);
        }
        var norm = document.createElement("select");
        norm.setAttribute("data-opt", "normalize");
        [
            [L("Aucune"), "none"], [L("Aire totale"), "area"],
            [L("Soustraire le minimum"), "min"],
            [L("Maximum = 1"), "max"], [L("Min soustrait, max = 1"), "min_max"],
        ].forEach(function (pair) {
            var opt = document.createElement("option");
            opt.value = pair[0] === pair[1] ? pair[0] : pair[1];
            opt.textContent = pair[0];
            norm.appendChild(opt);
        });
        bar.appendChild(norm);
        var legend = document.createElement("label");
        legend.innerHTML = '<input type="checkbox" data-opt="legend" checked> ' + L("Légende");
        bar.appendChild(legend);
        var rainbow = document.createElement("label");
        rainbow.innerHTML = '<input type="checkbox" data-opt="rainbow"> ' + L("Arc-en-ciel");
        bar.appendChild(rainbow);
        var raw = document.createElement("label");
        raw.innerHTML = '<input type="checkbox" data-opt="raw"> ' + L("Données brutes");
        bar.appendChild(raw);
        bar.addEventListener("change", refreshChart.bind(null, name));
    }

    function refreshChart(name) {
        var el = document.getElementById("chart-" + name);
        if (!el) return;
        var payload = filteredSpectra(name);
        if (!payload) return;
        var options = refreshOptions(name);
        try {
            ArtworkReportSpectra.render(el, payload, options);
        } catch (err) {
            el.textContent = L("Erreur d'affichage : ") + err;
        }
    }

    function filteredSpectra(name) {
        var payload = spectra[name];
        if (!payload || !payload.series) return payload;
        if (!treeReady) return payload;
        var active = {};
        document.querySelectorAll("#ar-zone-tree input[data-zone]:checked")
            .forEach(function (box) { active[box.dataset.zone] = true; });
        var visible = payload.series.filter(function (s) {
            return active[s.zone_id];
        });
        var copy = Object.assign({}, payload);
        copy.series = visible;
        return copy;
    }

    function refreshOptions(name) {
        var controls = document.getElementById("controls-" + name);
        if (!controls) return {};
        var options = {};
        var x = controls.querySelector('[data-opt="x_mode"]');
        var y = controls.querySelector('[data-opt="y_mode"]');
        var norm = controls.querySelector('[data-opt="normalize"]');
        var rainbow = controls.querySelector('[data-opt="rainbow"]');
        var rawBox = controls.querySelector('[data-opt="raw"]');
        var legend = controls.querySelector('[data-opt="legend"]');
        var lambda = controls.querySelector('[data-opt="wavelength_filter"]');
        if (x) options.x_mode = x.value;
        if (y) options.y_mode = y.value;
        if (norm) options.normalize = norm.value;
        if (legend) options.legend = legend.checked;
        if (rainbow) options.rainbow = rainbow.checked;
        if (rawBox) options.show_raw = rawBox.checked;
        options.wavelength_filter =
            (lambda && lambda.value !== "") ? Number(lambda.value) : null;
        // axis titles of the shared engine, in the page language
        options.labels = window.AR_LABELS || {};
        return options;
    }

    function showTab(name) {
        currentTab = name;
        document.querySelectorAll(".ar-tab-panel").forEach(function (el) {
            el.style.display = (el.dataset.tab === name) ? "block" : "none";
        });
        document.querySelectorAll(".ar-tab").forEach(function (btn) {
            btn.classList.toggle("ar-tab-active", btn.dataset.tab === name);
        });
        if (!built[name]) {
            built[name] = true;
            buildControls(name, spectra[name]);
        }
        refreshChart(name);
    }

    document.querySelectorAll(".ar-tab").forEach(function (btn) {
        btn.addEventListener("click", function () {
            showTab(btn.dataset.tab);
        });
    });
    var first = document.querySelector(".ar-tab");
    if (first) showTab(first.dataset.tab);

    var attachments = data.attachments || [];

    // ---- Téléchargements groupés ----
    var CRC_TABLE = (function () {
        var table = new Uint32Array(256);
        for (var n = 0; n < 256; n++) {
            var c = n;
            for (var k = 0; k < 8; k++) {
                c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
            }
            table[n] = c;
        }
        return table;
    })();

    function b64ToBytes(b64) {
        var bin = atob(b64);
        var bytes = new Uint8Array(bin.length);
        for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        return bytes;
    }

    function crc32(bytes) {
        var crc = 0xFFFFFFFF;
        for (var i = 0; i < bytes.length; i++) {
            crc = (crc >>> 8) ^ CRC_TABLE[(crc ^ bytes[i]) & 0xFF];
        }
        return (crc ^ 0xFFFFFFFF) >>> 0;
    }

    function makeZip(entries) {
        var parts = [];
        var central = [];
        var offset = 0;
        entries.forEach(function (e) {
            var nameBytes = new TextEncoder().encode(e.name);
            var lh = new Uint8Array(30);
            var dv = new DataView(lh.buffer);
            dv.setUint32(0, 0x04034b50, true);
            dv.setUint16(4, 20, true);
            dv.setUint16(6, 0, true);
            dv.setUint16(8, 0, true);
            dv.setUint16(10, 0x21, true);
            dv.setUint16(12, 0x21, true);
            dv.setUint32(14, crc32(e.data), true);
            dv.setUint32(18, e.data.length, true);
            dv.setUint32(22, e.data.length, true);
            dv.setUint16(26, nameBytes.length, true);
            dv.setUint16(28, 0, true);
            parts.push(lh, nameBytes, e.data);
            central.push({name: nameBytes, crc: crc32(e.data),
                          size: e.data.length, offset: offset});
            offset += lh.length + nameBytes.length + e.data.length;
        });
        var centralChunks = [];
        central.forEach(function (c) {
            var cd = new Uint8Array(46 + c.name.length);
            var dv = new DataView(cd.buffer);
            dv.setUint32(0, 0x02014b50, true);
            dv.setUint16(4, 20, true);
            dv.setUint16(6, 20, true);
            dv.setUint16(8, 0, true);
            dv.setUint16(10, 0, true);
            dv.setUint16(12, 0, true);
            dv.setUint16(14, 0, true);
            dv.setUint32(16, c.crc, true);
            dv.setUint32(20, c.size, true);
            dv.setUint32(24, c.size, true);
            dv.setUint16(28, c.name.length, true);
            dv.setUint32(42, c.offset, true);
            cd.set(c.name, 46);
            centralChunks.push(cd);
            offset += cd.length;
        });
        var eocd = new Uint8Array(22);
        var dvE = new DataView(eocd.buffer);
        dvE.setUint32(0, 0x06054b50, true);
        dvE.setUint16(8, central.length, true);
        dvE.setUint16(10, central.length, true);
        dvE.setUint32(12, offset - centralStart(central, offset), true);
        dvE.setUint32(16, centralStart(central, offset), true);
        parts.push.apply(parts, centralChunks);
        parts.push(eocd);
        return new Blob(parts, {type: "application/zip"});
    }

    function centralStart(central, offset) {
        var size = 0;
        central.forEach(function (c) { size += 46 + c.name.length; });
        return offset - size;
    }

    function zipSafeName(value) {
        // A zip entry must never escape its folder (zip-slip) when the
        // recipient extracts the archive: strip separators and parent
        // references from every user-controlled part of the name.
        var safe = String(value).replace(/[\\/\\\\]+/g, "_")
                                .replace(/\\.\\./g, "_")
                                .replace(/^[.\\s]+/, "");
        return safe || "fichier";
    }

    function downloadZip(groupBy) {
        var groups = {};
        attachments.forEach(function (a) {
            if (!a.data_uri) return;
            var folder = groupBy === "zone" ? (a.zone || L("(sans zone)"))
                                            : (a.folder || "Autres");
            if (!groups[folder]) groups[folder] = [];
            groups[folder].push(a);
        });
        var entries = [];
        Object.keys(groups).sort().forEach(function (folder) {
            groups[folder].forEach(function (a) {
                entries.push({name: zipSafeName(folder) + "/" + zipSafeName(a.filename),
                              data: b64ToBytes(
                                  a.data_uri.split(",")[1])});
            });
        });
        var blob = makeZip(entries);
        var url = URL.createObjectURL(blob);
        var link = document.createElement("a");
        link.href = url;
        link.download = groupBy === "zone"
            ? "donnees_par_zone.zip" : "donnees_par_type.zip";
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        setTimeout(function () { URL.revokeObjectURL(url); }, 5000);
    }

    document.getElementById("ar-dl-zone").addEventListener(
        "click", function () { downloadZip("zone"); });
    document.getElementById("ar-dl-type").addEventListener(
        "click", function () { downloadZip("type"); });

    // ---- Zones: tree + SVG overlays ----
    var NS = "http://www.w3.org/2000/svg";
    var ZONE_COLOR = "rgb(80, 160, 255)";

    function buildTree() {
        var root = document.getElementById("ar-zone-tree");
        if (!root) return;
        treeReady = true;

        function groupNode(zoneList, indent) {
            var wrap = document.createElement("div");
            zoneList.forEach(function (zone) {
                var row = document.createElement("label");
                row.className = "ar-tree-row";
                row.style.paddingLeft = (indent * 20) + "px";
                var box = document.createElement("input");
                box.type = "checkbox";
                box.checked = true;
                box.dataset.zone = zone.id;
                row.appendChild(box);
                row.appendChild(document.createTextNode(zone.name));
                wrap.appendChild(row);
            });
            return wrap;
        }

        // groups -> subgroups -> zones
        var byGroup = {};
        zones.forEach(function (zone) {
            var g = zone.color_group || L("(sans groupe)");
            if (!byGroup[g]) byGroup[g] = [];
            byGroup[g].push(zone);
        });

        Object.keys(byGroup).sort().forEach(function (g) {
            var memberZones = byGroup[g];
            var subgroupNames = [];
            memberZones.forEach(function (zone) {
                if (zone.color_subgroup &&
                    subgroupNames.indexOf(zone.color_subgroup) === -1) {
                    subgroupNames.push(zone.color_subgroup);
                }
            });

            var details = document.createElement("details");
            details.open = true;
            details.className = "ar-tree-group";

            var summary = document.createElement("summary");
            summary.textContent = g;
            details.appendChild(summary);

            var groupBox = document.createElement("input");
            groupBox.type = "checkbox";
            groupBox.checked = true;
            summary.appendChild(groupBox);

            var children = document.createElement("div");
            children.className = "ar-tree-children";

            var solo = memberZones.filter(function (zone) {
                return !zone.color_subgroup;
            });
            solo.forEach(function (zone) {
                children.appendChild(zoneNode(zone, 0));
            });

            subgroupNames.sort().forEach(function (sg) {
                var sgDetails = document.createElement("details");
                sgDetails.open = true;
                sgDetails.className = "ar-tree-subgroup";

                var sgSummary = document.createElement("summary");
                sgSummary.textContent = sg;
                sgDetails.appendChild(sgSummary);

                var sgBox = document.createElement("input");
                sgBox.type = "checkbox";
                sgBox.checked = true;
                sgSummary.appendChild(sgBox);

                var sgZones = memberZones.filter(function (zone) {
                    return zone.color_subgroup === sg;
                });
                sgZones.forEach(function (zone) {
                    sgDetails.appendChild(zoneNode(zone, 1));
                });

                children.appendChild(sgDetails);
            });

            details.appendChild(children);
            root.appendChild(details);
        });

        function zoneNode(zone, depth) {
            var label = document.createElement("label");
            label.className = "ar-tree-zone";
            label.style.marginLeft = (depth * 20) + "px";
            var box = document.createElement("input");
            box.type = "checkbox";
            box.checked = true;
            box.dataset.zone = zone.id;
            label.appendChild(box);
            label.appendChild(document.createTextNode(zone.name));
            return label;
        }
    }

    buildTree();

    // Case a cocher groupe : masque/affiche toutes les zones du groupe.
    // Les sous-groupes et zones individuelles suivent la meme logique.
    function setZoneVisible(zoneId, visible) {
        document.querySelectorAll('[data-zone="' + zoneId + '"]')
            .forEach(function (node) {
                node.style.display = visible ? "" : "none";
            });
    }

    document.querySelectorAll("#ar-zone-tree input[type=checkbox]")
        .forEach(function (box) {
            box.addEventListener("change", function () {
                if (box.dataset.zone) {
                    setZoneVisible(box.dataset.zone, box.checked);
                } else {
                    var scope = box.closest("details");
                    if (!scope) return;
                    scope.querySelectorAll("input[data-zone]")
                        .forEach(function (zb) {
                            zb.checked = box.checked;
                            setZoneVisible(zb.dataset.zone, box.checked);
                        });
                }
                refreshChart(currentTab);
            });
        });

    // ---- Dessin des zones sur la photo (SVG overlays) ----
    document.querySelectorAll(".ar-photo-wrap").forEach(function (wrap) {
        var img = wrap.querySelector("img");
        var svg = document.createElementNS(NS, "svg");
        svg.setAttribute("class", "ar-zone-overlay");
        wrap.querySelector(".ar-photo-box").appendChild(svg);
        function draw() {
            while (svg.firstChild) svg.removeChild(svg.firstChild);
            svg.setAttribute("viewBox",
                "0 0 " + img.naturalWidth + " " + img.naturalHeight);
            var photoId = wrap.getAttribute("data-photo-id");
            // The circle radii below are SCREEN pixels, converted to image
            // pixels via the displayed scale: they keep the same apparent
            // size whatever the resolution of the photo.
            var scale = img.naturalWidth
                ? img.naturalWidth / (img.clientWidth || img.naturalWidth)
                : 1;
            zones.forEach(function (zone) {
                // A zone belongs to ONE photo (its own resolution): never
                // draw it on the other photos of the object.
                if (zone.photo_id && photoId && zone.photo_id !== photoId) return;
                var xs = zone.coordinates && zone.coordinates.x || [];
                var ys = zone.coordinates && zone.coordinates.y || [];
                if (zone.shape === "polygon" && xs.length >= 3) {
                    var pts = [];
                    for (var i = 0; i < xs.length; i++) {
                        pts.push(xs[i] + "," + ys[i]);
                    }
                    var poly = document.createElementNS(NS, "polygon");
                    poly.setAttribute("points", pts.join(" "));
                    poly.setAttribute("fill", "rgba(80,160,255,0.15)");
                    poly.setAttribute("stroke", ZONE_COLOR);
                    poly.setAttribute("stroke-width", "3");
                    poly.setAttribute("vector-effect", "non-scaling-stroke");
                    poly.setAttribute("data-zone", zone.id);
                    poly.addEventListener("click", function (ev) {
                        ev.stopPropagation();
                        zoneClick(zone, ev);
                    });
                    svg.appendChild(poly);
                } else if (zone.shape === "point" && xs.length >= 1) {
                    var dot = document.createElementNS(NS, "circle");
                    dot.setAttribute("cx", xs[0]);
                    dot.setAttribute("cy", ys[0]);
                    dot.setAttribute("r", (10 * scale).toFixed(2));
                    dot.setAttribute("fill", "rgba(80,160,255,0.25)");
                    dot.setAttribute("stroke", ZONE_COLOR);
                    dot.setAttribute("stroke-width", "2");
                    dot.setAttribute("vector-effect", "non-scaling-stroke");
                    dot.setAttribute("data-zone", zone.id);
                    dot.addEventListener("click", function (ev) {
                        ev.stopPropagation();
                        zoneClick(zone, ev);
                    });
                    svg.appendChild(dot);
                }
            });
        }
        if (img.complete) draw();
        else img.addEventListener("load", draw);
        window.addEventListener("resize", draw);

        function zoneClick(zone, ev) {
            var tip = document.getElementById("ar-zone-tip");
            var names = [zone.name];
            (zone.alternate_names || []).forEach(function (alt) {
                names.push(alt);
            });
            while (tip.firstChild) tip.removeChild(tip.firstChild);
            var title = document.createElement("strong");
            title.textContent = zone.name;
            tip.appendChild(title);
            if (names.length > 1) {
                var alts = document.createElement("div");
                alts.className = "ar-tip-alt";
                alts.textContent = names.slice(1).join(", ");
                tip.appendChild(alts);
            }
            tip.style.display = "block";
            tip.style.left = (ev.pageX + 12) + "px";
            tip.style.top = (ev.pageY + 12) + "px";
            document.querySelectorAll(".ar-measure-row")
                .forEach(function (row) {
                    row.classList.toggle("ar-row-hl",
                        row.dataset.zoneId === zone.id);
                });
        }
        wrap.addEventListener("click", function () {
            var tip = document.getElementById("ar-zone-tip");
            if (tip) tip.style.display = "none";
            document.querySelectorAll(".ar-measure-row")
                .forEach(function (row) {
                    row.classList.remove("ar-row-hl");
                });
        });
    });
    } catch (e) {
        var errorNote = document.createElement("p");
        errorNote.style.color = "red";
        errorNote.textContent = L("Erreur JS : ") + e.message;
        document.body.appendChild(errorNote);
    }
})();
"""


def _render_page(panel: Panel, manifest: dict, data: dict) -> str:
    """Assemble the final HTML page (static parts + embedded JSON)."""
    title = html.escape(panel.name or _(_('Objet')))
    subtitle = " — ".join(
        part for part in (panel.building or "", panel.location or "") if part
    )
    photos_html = _photos_html(data["photos"])
    spectra_html = _spectra_html(data["spectra"], data["analysis_sections"])
    # analysis_sections is render-time only: it is not embedded data
    embedded_data = {
        key: value for key, value in data.items()
        if key != "analysis_sections"
    }
    attachments_map = {
        entry["measurement_id"]: entry for entry in data["attachments"]
    }
    measures_html = _measures_html(panel, attachments_map)
    toc_items = [
        ("#visualisation", _(_("Visualisation"))),
        ("#zones", _(_("Zones"))),
        ("#mesures", _(_("Mesures"))),
    ]
    if data.get("images"):
        toc_items.append(("#photos", _(_("Photos des zones et mesures"))))
    toc_html = "".join(
        f'<a href="{href}">{html.escape(label)}</a>'
        for href, label in toc_items
    )
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="{current_language()}">\n'
        "<head>\n"
        "<meta charset=\"utf-8\">\n"
        f"<title>{title} — ArtworkReport</title>\n"
        f"<style>{_CSS}</style>\n"
        "</head>\n"
        "<body>\n"
        f"<header><h1>{title}</h1><p>{html.escape(subtitle)}</p></header>\n"
        f'<nav class="ar-toc">{toc_html}</nav>\n'
        '<div class="ar-zone-tip" id="ar-zone-tip"></div>\n'
        "<main>\n"
        "<section id=\"visualisation\">\n"
        f'<div class="ar-photo-col">{photos_html}</div>\n'
        f'<div class="ar-chart-col">{spectra_html}</div>\n'
        "</section>\n"
        '<section id="zones"><h2>Zones</h2>'
        '<div id="ar-zone-tree"></div></section>\n'
        f'<section id="mesures">{measures_html}</section>\n'
        f'<section id="photos">{_images_html(data.get("images", []))}</section>\n'
        "</main>\n"
        "<script id=\"ar-manifest\" type=\"application/json\">"
        f"{_json_block(manifest)}</script>\n"
        "<script id=\"ar-data\" type=\"application/json\">"
        f"{_json_block(embedded_data)}</script>\n"
        f"<script>{plotly_js_source()}</script>\n"
        f"<script>{engine_js_source()}</script>\n"
        "<script>window.AR_LABELS = "
        f'{_json_block({key: _(key) for key in _JS_LABEL_KEYS})}'
        "</script>\n"
        f"<script>{_BOOTSTRAP_JS}</script>\n"
        "</body>\n</html>\n"
    )


def _json_block(obj) -> str:
    dumped = json.dumps(obj, ensure_ascii=False, indent=1)
    return dumped.replace("</", "<\\/").replace("<!--", "<\\u0021--")


def _images_html(items: list[dict]) -> str:
    """Groupe les photos par proprietaire (zone puis mesure)."""
    if not items:
        return ""
    by_owner = {}
    for item in items:
        key = (item["owner_type"], item["owner_name"])
        by_owner.setdefault(key, []).append(item)
    parts = [_("<h3>Photos des zones et mesures</h3>")]
    for (owner_type, owner_name), group in by_owner.items():
        kind = _("Zone") if owner_type == "zone" else _(_('Mesure'))
        parts.append(f"<h4>{kind} : {html.escape(owner_name)}</h4>")
        parts.append('<div class="ar-images">')
        for item in group:
            caption = html.escape(
                item["label"] or item.get("filename") or _("image")
            )
            if item["src"]:
                parts.append(
                    f'<figure><img data-ar-image="{item["index"]}" '
                    f'alt="{caption}">'
                    f"<figcaption>{caption}"
                    f"{(' — ' + html.escape(item['notes'])) if item['notes'] else ''}"
                    "</figcaption></figure>"
                )
            else:
                parts.append(
                    f'<p>Image non résolue : {caption} '
                    "(fichier introuvable).</p>"
                )
        parts.append("</div>")
    return "\n".join(parts)


def _photos_html(photos: list[dict]) -> str:
    parts = []
    for photo in photos:
        caption = html.escape(photo.get("filename") or "")
        if not photo.get("data_uri"):
            parts.append(
                f'<p>Photo non résolue : {caption} '
                "(fichier introuvable — utilisez la relocalisation).</p>"
            )
            continue
        parts.append(
            '<div class="ar-photo-wrap" data-photo-id="'
            f'{html.escape(photo["id"], quote=True)}">'
            '<div class="ar-photo-box">'
            f'<img class="ar-photo" alt="{caption}">'
            "</div>"
            "</div>"
        )
    return "\n".join(parts)


def _embedded_families(factory=None) -> dict[str, str]:
    """YAML definitions of the non-builtin analysis families of the
    factory; they travel with the export so another machine rebuilds the
    same analysis windows (materialized next to the profiles at import)."""
    builtin = load_builtin_families()
    embedded: dict[str, str] = {}
    for key, family in (_analysis_families_of(factory)).items():
        if key in builtin:
            continue
        embedded[key] = yaml.safe_dump(
            {"analysis": {
                "id": family.id, "label": family.label,
                "section_label": family.section_label, "order": family.order,
                "x_modes": list(family.x_modes), "y_modes": list(family.y_modes),
                "default": {"x": family.default_x, "y": family.default_y},
                "features": family.features,
            }},
            allow_unicode=True, sort_keys=False,
        )
    return embedded


def _spectra_html(spectra: dict, sections=None) -> str:
    tabs = []
    panels = []
    for key, chart_title in (sections or []):
        if key not in spectra:
            continue
        safe_key = html.escape(key, quote=True)
        tabs.append(
            f'<button class="ar-tab" data-tab="{safe_key}" type="button">'
            f"{html.escape(_(chart_title))}</button>"
        )
        panels.append(
            f'<div class="ar-tab-panel ar-chart-frame" data-tab="{safe_key}">'
            f'<div class="ar-controls" id="controls-{safe_key}"></div>'
            f'<div class="ar-chart" id="chart-{safe_key}"></div></div>'
        )
    if not tabs:
        return _(_("<p>Aucune série à afficher.</p>"))
    return (
        '<div class="ar-tabs">' + "\n".join(tabs) + "</div>\n"
        + "\n".join(panels)
    )


_STATUS_GROUPS = (
    ("Mesures traitées", ("processed", "interpreted")),
    ("Mesures brutes", ("raw",)),
)


def _measures_html(panel: Panel, attachments: dict) -> str:
    parts = [
        _(_("<h2>Mesures</h2>")),
        '<div class="ar-dl-row">'
        '<button id="ar-dl-zone" type="button">'
        + _(_("Télécharger par zone (zip)</button> "))
        + '<button id="ar-dl-type" type="button">'
        + _(_("Télécharger par type (zip)</button>"))
        + "</div>",
    ]
    for section_title, statuses in _STATUS_GROUPS:
        parts.append(f"<h3>{_(section_title)}</h3>")
        parts.append(_status_group_html(panel, statuses, attachments))
    return "\n".join(parts)


def _status_group_html(panel: Panel, statuses, attachments: dict) -> str:
    blocks = []
    for zone in panel.zones:
        zone_measurements = [
            m for m in panel.measurements
            if m.zone_id == zone.id and m.status in statuses
        ]
        if not zone_measurements:
            continue
        rows = "\n".join(
            _measurement_row(measurement, attachments)
            for measurement in zone_measurements
        )
        blocks.append(
            f'<h4>{html.escape(zone.name)}</h4>\n'
            f'<p class="ar-zone-comment">'
            f"{html.escape(zone.notes or '')}</p>\n"
            + _(_("<table><tr><th>{}</th><th>{}</th><th>{}</th><th>{}</th><th>{}</th></tr>\n")).format(
                _(_("Mesure")), _(_("Type")), _(_("Commentaire")),
                _(_("Fichier source")), _(_(_("Télécharger")))
            )
            + f"{rows}\n</table>"
        )
    if not blocks:
        return _(_("<p>Aucune mesure.</p>"))
    return "\n".join(blocks)


def _measurement_row(measurement, attachments: dict) -> str:
    entry = {
        "id": measurement.id,
        "label": measurement.name or measurement.source_file.filename,
        "type": measurement.type,
        "notes": measurement.notes,
        "filename": measurement.source_file.filename,
    }
    link = ""
    attachment = attachments.get(entry["id"]) or {}
    if attachment.get("data_uri"):
        link = (
            f'<a data-ar-download="{html.escape(entry["id"], quote=True)}" '
            f'href="#" '
            f'download="{html.escape(entry["filename"], quote=True)}">'
            f"Télécharger</a>"
        )
    return (
        '<tr class="ar-measure-row" data-zone-id="'
        + html.escape(measurement.zone_id or "") + '">'
        f'<td>{html.escape(entry["label"])}</td>'
        f'<td>{html.escape(entry["type"])}</td>'
        f'<td>{html.escape(entry["notes"] or "")}</td>'
        f'<td>{html.escape(entry["filename"])}</td>'
        f"<td>{link}</td>"
        "</tr>"
    )
