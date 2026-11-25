"""Display layer shared by the desktop analysis windows and the HTML export.

Python prepares data (``payload``), JavaScript does every display
computation (``js/artworkreport_spectra.js``): unit conversions,
normalisation, dual axes and the visible-light band. A committed series
is therefore rendered identically in a Qt window and inside the exported
self-contained HTML file.
"""
