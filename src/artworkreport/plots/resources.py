"""Runtime resources of the display engine.

``plotly_js_source()`` returns the full plotly.js library (MIT licence)
embedded locally -- no Internet connection is ever needed. The same
source is used by the desktop Qt windows (QWebEngineView) and by the
future self-contained HTML export.

``engine_js_source()`` returns the shared ArtworkReport display engine
(``artworkreport_spectra.js``) shipped as package data.
"""

from __future__ import annotations

import functools
import hashlib
import importlib.resources
import pathlib
import tempfile


def engine_js_source() -> str:
    """Content of the shared ArtworkReport spectra engine (JavaScript)."""
    return (
        importlib.resources.files("artworkreport.plots")
        .joinpath("js/artworkreport_spectra.js")
        .read_text(encoding="utf-8")
    )


@functools.lru_cache(maxsize=1)
def plotly_js_source() -> str:
    """Content of plotly.js, taken from the installed plotly package."""
    from plotly.offline import get_plotlyjs  # lazy: plots helpers only

    return get_plotlyjs()


@functools.lru_cache(maxsize=1)
def _cache_dir() -> str:
    """Private, per-process cache directory (mode 0700, owned by the
    user): a shared and predictable /tmp folder would let another local
    user tamper with the cached pages that QWebEngineView reloads."""
    return tempfile.mkdtemp(prefix="artworkreport-")


def page_html_cache(html: str) -> str:
    """Write a self-contained page to a cached temp file and return its path.

    QWebEngineView.setHtml() silently truncates its content beyond ~2 MB
    (the whole page is converted to a data URL), while the embedded
    plotly.js alone is about 3.5 MB. Loading from a local file has no such
    limit; the file is content-addressed so it is written only once per
    (plotly, engine) version pair and is shared by all windows of the
    session (the cache directory is private to the user and the process).
    """
    digest = hashlib.sha256(html.encode("utf-8")).hexdigest()[:16]
    base = pathlib.Path(_cache_dir())
    path = base / f"spectra-page-{digest}.html"
    if not path.exists():
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(html, encoding="utf-8")
        tmp.replace(path)  # atomic: readers never see a partial page
    return str(path)
