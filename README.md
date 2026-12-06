# ArtworkReport

A Python application (Windows, Linux, macOS) for documenting, archiving and
publishing — in open science — the scientific analyses carried out on works
of art. It creates an HTML report containing all the analyses performed, the
associated comments and, where relevant, detail views. For the time being,
analysis visualisation is limited to 1D techniques (XRF, Raman, optical
absorption, XRD, etc.). Chemical compositions are not yet supported.

The software performs no scientific processing: it centralises, organises,
visualises and publishes measurements acquired and processed with other
software.

- **JSON database per object**: each object is materialised by a single JSON
  file, human-readable and independent of the software.
- **Files left untouched**: scientific files and images stay in their
  original directories, never moved or modified. Files are linked by
  relative path; an anchor file is placed in the measurement directories so
  that data can be relocated after directories (or the JSON database) are
  renamed or moved.
- **Objects and zones**: integrates a photograph of the object with zoom and
  pan, manual zone drawing (polygons, rectangles or points) in the GUI,
  permanent zone identifiers independent of names, free classification into
  groups and subgroups, and free-form comments.
- **Measurements**: measurements are attached to zones. An option associates
  measurements with zones automatically (matching between file names, zone
  names and zone alternate names). When a measurement is named XXX-AY where
  Y is a digit, it is attached to zone XXX-A (e.g. Vert_C2 is attached to
  zone Vert_C). Measurements can also be imported manually into a zone; the
  measurement type is recognised through YAML profiles (see below). Each
  measurement family has two statuses: raw and processed.
- **Reading profiles**: currently CSV, TXT, MCA, textual and XRDML
  (PANalytical diffractometry) formats are supported, interpreted through
  declarative YAML profiles (encoding, separators, decimals, metadata,
  quantities and units) without touching the Python code — so that a
  reading profile can be adapted to each file.
- **Self-contained interactive HTML export**: a single `.html` file (or a
  `pieces/` folder next to it) including the photograph and the defined
  zones. Compatible measurements are plotted with Plotly through the same
  renderer as the main application. Tables and photos of zones and
  measurements are exported too, and the HTML allows downloading the
  original data files — viewable in a browser with no installation, no
  server and no Internet connection. The HTML report can also be imported
  back (see below).

## Installation, tests and running

Python ≥ 3.10 is required.

```bash
# Install with the GUI
pip install -e .[gui]

# Install with the development tools (tests) as well
pip install -e .[dev,gui]

# Run the test suite
python -m pytest tests -q

# Run the GUI
artworkreport-gui
# or
python -m artworkreport.gui.main_window
```

## The GUI at a glance

The screen is made of freely arrangeable dockable windows: the Object list
(zone tree), the Panel view (photo), Analysis zones, Measurements, and one
analysis window per technique (XRF, OAS, Raman, XRD). Each window can be
moved, docked to the main window, grouped into tabs or floated as an
independent window. The layout is remembered between sessions; **View →
"Restore default layout"** restores the factory arrangement.

Each title bar carries dedicated buttons:

- **🔒 Lock**: freezes the window in its current position — it cannot be
  moved by mistake; click again to unlock.
- **⚓ Undockable**: floats the window if needed and forbids any further
  re-docking to the main window, so it can rest freely above it; no docking
  area appears while dragging. Click again to allow docking again.
- **⧉ Float / re-dock** and **✕ Close** (reopen from the View menu).

The interface is bilingual (French/English): the language is detected at
startup (system locale) and can be set manually — persistently — in
**View → Language**.

## Basic workflow

1. **Create an object and import the photo** — File → "New panel…" picks a
   working directory; the photograph of the object is referenced (never
   copied or modified) and displayed with zoom and pan.
2. **Draw analysis zones** — Zone menu: polygon (vertex by vertex),
   click-and-drag rectangle or point zone. Contours are edited with
   handles; visibility is controlled from the tree checkboxes (Object
   list). Each zone carries a name, a group (e.g. the colour), a subgroup,
   a comment and **alternate names**.
3. **Name smartly** — a zone's alternate names let every file whose name
   mentions one of them be attached automatically (they take priority over
   zone names). Useful when files come from several instruments with
   different naming conventions, without renaming either files or zones.
4. **Batch import measurements** — Tools → "Import data by type…": declare
   one or more directories per instrumental block (raw Raman, raw OAS —
   TVIS and TNIR in the same folder —, XRF, XRD, archives…). Only files
   whose name matches an already identified zone (or one of its alternate
   names) are attached; the report is short: imports, ambiguities,
   unrecognised formats. A file already present (same SHA-256) is never
   imported twice.
5. **Locate measurements on the photo** — each measurement can receive a
   localisation point (name + pixel position); the point appears under its
   zone in the tree, is selected by clicking the photo, and drives the
   curve display.
6. **Inspect** — double-click a measurement to open the **spectrum viewer**
   (an independent window) and plot the curve. Zones and measurements can
   both carry free images (SEM, detail, XRF map…) with a label and a
   zoom/pan/rotate viewer.
7. **Export the HTML report** — File → "Export HTML report…" produces the
   self-contained report described below. At the end of the export, the
   **SHA-256 of the `.html` file** is shown in a copyable field: distribute
   it with the report so the recipient can verify the file has not been
   altered between the export and the diffusion (the separate `pieces/`
   folder is not covered). Unsaved changes are reported when the
   application closes.

## Multiple objects in parallel and HTML re-import

Several objects can be open at the same time, and an exported HTML report
can become a working object again:

- **Object list**: each open object appears as an "Object: name" root
  carrying its groups, zones and points; each branch's checkboxes control
  the visibility of that object only.
- **One view window per object**: the window showing an object's image is
  titled with the object's name; views are grouped in tabs by default and
  can later be floated like any dockable window.
- **Active object**: the last interaction (tree, photo, curve) drives
  Analysis zones, Measurements, the menus, HTML export/import and the
  analysis windows.
- **Multi-object analysis windows**: they aggregate the measurements of all
  open objects with a checked matching zone (labels prefixed with the
  object name).
- **Session**: all open objects (and the active one) are silently reopened
  at the next launch, window layout included.

### Importing an HTML report

**File → "Import an HTML report…"**: an exported report becomes a working
object again, **added to the objects already open** (and becomes the active
object). The application checks the file format and version, rebuilds the
complete object (permanent identifiers, zones, measurements, points,
comments) and extracts the embedded files — photo, measurement files,
images — into a data directory chosen at import time, each one verified by
its SHA-256. Embedded non-native reading profiles are materialised next to
the data and read the spectra exactly as at export time. Elements that were
not embedded (export without attachments or images) remain to be
relocated, explicitly reported, never silently re-attached. If a database
for the same object already exists at the chosen location, replacement is
requested (the old version is kept as `.bak`).

This is also the way to hand over a complete object: whoever receives the
HTML file (and its `pieces/` folder, if any) gets a working object with no
configuration at all.

## YAML files: reading profiles and analysis windows

Two families of declarative YAML files extend the software without touching
the code: **reading profiles** (root key `profile:`) and **analysis
families** (root key `analysis:`). They are placed in user profile
directories; every definition in use is embedded in the object's database
(and in the HTML export), so an object reopened or imported elsewhere reads
its data with no configuration at all.

### YAML for reading measurements

A reading profile describes how to interpret a measurement file:
recognition rules, encoding, separator, decimals, metadata, quantities and
units, status (raw/processed). The built-in profiles cover raw (MCA) and
processed XRF, raw and processed Raman, raw (TVIS and TNIR) and processed
OAS, PANalytical XRDML (XRD) and generic archives. A new format only needs
a YAML file:

```yaml
profile:
  id: mon_format_csv
  version: "1.0"
  recognition:
    extension: [".csv"]
    filename_contains_any: ["TVIS"]
  data:
    separator: ";"
    decimal: ","
    header_lines: 2
  quantities:
    x: {kind: wavelength, unit: nm}
    y: {kind: absorbance, unit: au}
  representation: spectrum
  status: raw
  import:
    key: oas_raw
    label: "OAS brut (mon format)"
    analysis: oas
```

The optional `import:` section attaches the profile to a block of the
by-type import (`key`, `label`) and to an analysis family (`analysis:`),
i.e. to an analysis window. The optional `fields:` section links metadata
read from the file to measurement-specific fields (Raman excitation
wavelength, XRD tube wavelength…):

```yaml
profile:
  id: raman_raw
  # …
  fields:
    excitation_nm:
      keys: [excitation, excitation_nm]   # optional: auto-read from header
      default: 532
```

**Archiving without reading: the "archive" reader.** A profile declaring
`data: {reader: archive}` attaches the file as a measurement (SHA-256,
export, re-import) without ever reading its content: no curve, no analysis
window. This is the way to archive formats the software cannot read (HDF5,
proprietary formats…): the file is referenced, exported and downloadable
from the report, but its content stays out of the software's reach.
Recognition is defined in the YAML (extension, file-name pattern…); a
profile without any recognition rule is ignored, so it can never capture
another profile's files. A built-in `archive_generic` profile is provided
for the `.arch` extension; for other formats, copy and adapt this
template:

```yaml
profile:
  id: archive_h5
  version: "1.0"
  recognition:
    extension: [.h5, .hdf5]        # or filename_contains_any: [NEUTRON], etc.
  data:
    reader: archive
  representation: file
  status: raw
  import:
    key: archive_h5
    label: "HDF5 archive"
```

**When a profile changes, measurements follow**: the display always re-reads
files with the current profile (quantities, units, raw/processed status…),
even for measurements enrolled earlier; the adaptation is recorded in the
object's journal. The Measurement window ("Profile" tab) can also reassign a
measurement to another profile: the file is read again, and type, quantities
and status follow the new profile, while the point, name and comment are
kept; the original file is never modified.

### YAML for analysis windows

Every analysis window (XRF, OAS, Raman, XRD) is driven by a declarative
analysis family (root key `analysis:`): identifier, labels, available axis
modes, defaults and options. Example of the built-in OAS family:

```yaml
analysis:
  id: oas
  label: "Analyse OAS"
  section_label: "Spectres optiques (OAS)"
  order: 3
  x_modes: [nm, cm^-1, eV]
  y_modes: [absorbance, transmittance]
  default: {x: nm, y: absorbance}
  features:
    rainbow: true
```

**How to create one**: an analysis window appears in the View menu as soon
as an object uses a reading profile attached to that family
(`analysis: <id>` in the profile's `import:` section). All it takes is to
drop an `analysis:` YAML file into a profile directory, together with a
reading profile referring to it — no line of code for a new technique with
a classic display.

**Limits**: the axis modes (`x_modes`, `y_modes`) are chosen among the
conversions the shared display engine can already compute (nm, cm⁻¹, eV,
channel, 2θ, d, absorbance, transmittance…); a physically new conversion
requires a code change. Likewise the options (`features`) — absorbed-colour
rainbow, per-measurement λ, channel axis, λ groups — form a fixed catalogue:
a YAML can only activate existing ones, not invent new ones. Non-native
families in use travel with the HTML export and are materialised at import,
like profiles.

## Self-contained HTML export

A single, self-contained `.html` file, openable in any browser with no
installation, no server and no Internet connection (plotly.js is
embedded). It contains:

- a fixed **table of contents** at the top (Visualisation, Zones,
  Measurements, Zone and measurement photos);
- the **visualisation**: the object's photo on the left, spectra on the
  right (XRF / OAS / Raman / XRD tabs) with the same controls as the
  analysis windows; **clickable zones** are drawn on their own photo only,
  circles and strokes keeping a constant apparent size whatever the photo
  resolution;
- the **zone tree**: checking and unchecking filters the displayed curves;
  clicking a zone on the photo highlights it;
- **measurements** grouped by status (processed before raw), each source
  file downloadable individually or in batches via the "Download by zone
  (zip)" and "Download by type (zip)" buttons (archives assembled in the
  browser, no server);
- zone and measurement photos and all attachments, referenced with the
  SHA-256 of the original file.

The **export dialog** lets you choose separately how images and measurement
files are handled: embedded in the page (base64), put in the `pieces/`
folder next to the HTML file, or references only. An export without base64
halves the HTML size, useful when the measurement volume grows (a
monolithic export remains readable up to a few hundred spectra). Embedded
data appears only once in the file; two JSON blocks (`ar-manifest`,
`ar-data`) describe the export and the complete object: the report remains
a structured, software-independent data source that can be re-imported as
is.

## Guarantees

- Scientific files are always opened read-only, never moved, copied or
  modified during use.
- Every file reference is confirmed by SHA-256; a modified file is
  reported and never silently re-attached.
- Renamed or moved directories are found again through the anchor files
  travelling with them.
- The JSON database is human-readable, versioned (`schema_version`),
  schema-validated and written atomically with a `.bak` backup.

## Code creation

The code in this repository was written with the assistance of the GLM
5.3 Flash large language model from Z.ai, served through the Mistral AI
platform (the Vibe coding assistant), based on the needs, sample data and
corrections described by the repository owner.

- **Model licence**: GLM 5.3 Flash is a third-party model whose weights are
  published under the **MIT** licence (Z.ai — Copyright (c) 2026 Z.ai). It
  is served unmodified by Mistral AI, whose use is governed by the
  platform's terms (https://mistral.ai/terms).
- **Cost**: development was carried out for an API-equivalent cost of about
  **€17 + €5** (all versions combined).
- **Role of the repository owner**: every feature is specified, tested and
  validated by the owner on their own data (real laboratory trials) before
  being merged; automated test suites (`tests/`) validate the code logic at
  every step.
- Scientific files remain the property and responsibility of their authors:
  neither the software nor its assistant ever touches them (read-only, and
  never moved or modified).

## Licences

ArtworkReport is distributed under the **GNU GPL v3** licence
([LICENSE](LICENSE)).

This licence only covers the software. The scientific files referenced by
the database remain the property of their authors: the software only reads
them (never modifies them), and a published HTML report can be placed by
its author under whatever licence they choose.

The application uses the following libraries, credited here in accordance
with their redistribution terms:

- **Qt / PySide6** — GUI: **LGPL-3.0** licence (used unmodified, dynamically
  linked; replaceable at will, see [qt.io/licensing](https://www.qt.io/licensing/)).
- **PyYAML** — YAML profile reading: MIT licence.
- **jsonschema** (and its dependencies) — JSON database validation: MIT and
  related licences.
- **plotly** (interactive HTML export): MIT licence.
