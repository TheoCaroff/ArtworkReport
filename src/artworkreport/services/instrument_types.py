"""Catalogue of instrumental measurement types.

Keys are stable English identifiers stored in ``Measurement.type``; labels
are French UI text. The catalogue drives the per-type automatic import:
optional source directories per type, several allowed. TVIS and TNIR share
the same "OAS brut" block and directory; the reading profiles decide which
key each file gets. Any user-typed label that is not part
of the catalogue becomes a free type (\"champ libre\") on the fly.
"""

from __future__ import annotations

import dataclasses


@dataclasses.dataclass(frozen=True)
class InstrumentType:
    key: str
    label: str
    status: str = "raw"        # typical status of files of this kind
    available: bool = True     # False = future block, import skipped


INSTRUMENT_TYPES: tuple[InstrumentType, ...] = (
    InstrumentType("raman_raw", "Raman brut", "raw"),
    InstrumentType("raman_processed_glass", "Raman traité verre", "processed"),
    InstrumentType("raman_processed_alteration", "Raman traité altération", "processed"),
    InstrumentType("oas_raw_tvis", "OAS brut", "raw"),
    InstrumentType("oas_raw_tnir", "OAS brut (TNIR)", "raw"),
    InstrumentType("oas_processed_joint", "OAS traité (_joint)", "processed"),
    InstrumentType("xrf_raw_20kev", "XRF brut 20 keV", "raw"),
    InstrumentType("xrf_raw_50kev", "XRF brut 50 keV", "raw"),
    InstrumentType("xrf_processed_20kev", "XRF traité 20 keV", "processed"),
    InstrumentType("xrf_processed_50kev", "XRF traité 50 keV", "processed"),
    InstrumentType("chemical_composition", "Composition chimique", "processed", available=False),
)

_BY_KEY = {item.key: item for item in INSTRUMENT_TYPES}


def instrument_type(key: str) -> InstrumentType | None:
    return _BY_KEY.get(key)


def type_key_for_label(label: str) -> str:
    """Reuse a catalogue key when the label matches, else slug the free label."""
    for item in INSTRUMENT_TYPES:
        if label.strip().casefold() == item.label.casefold():
            return item.key
    from artworkreport.services.association import normalize

    return normalize(label)


def label_for_key(key: str) -> str:
    item = _BY_KEY.get(key)
    return item.label if item is not None else key
