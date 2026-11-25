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
import importlib.resources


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
