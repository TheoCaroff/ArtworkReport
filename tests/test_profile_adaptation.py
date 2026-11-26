"""Measurements must follow profile file changes.

The display re-reads the scientific files with the current profile on
every payload build, but the stored JSON snapshots (status, quantities)
also have to be refreshed, otherwise raw/processed filtering and the
exported metadata go stale.
"""

import shutil

from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import panel_service


def test_measurements_adapt_to_profile_changes(tmp_path, sample_dir):
    data = tmp_path / "oas"
    data.mkdir()
    shutil.copy(
        sample_dir / "Cluny_233_Blanc_A_TVIS__0__06.txt", data / "Cluny_233_Blanc_A_TVIS__0__06.txt"
    )
    panel = panel_service.create_panel("Adapt")
    zone = panel_service.add_zone(panel, "Adapt_Bleu_A", "Bleu")
    factory = ReaderFactory()
    measurement = panel_service.add_measurement(
        panel, data / "Cluny_233_Blanc_A_TVIS__0__06.txt", zone.id, factory, tmp_path
    )
    assert measurement.status == "raw"
    before_quantities = dict(measurement.quantities)

    # Simulate a profile file edit (same id@version key): the profile
    # dictionary is mutated in place, as if the factory had reloaded an
    # updated YAML. (The real TVIS file already declares %T since the
    # user confirmed that convention, so we mutate to another key.)
    profile = factory.profiles[measurement.profile]
    profile.raw["quantities"]["y"] = {"kind": "intensity", "unit": "counts"}

    assert panel_service.refresh_measurement_profiles(panel, factory) == 1
    assert measurement.quantities["y"] == {"kind": "intensity", "unit": "counts"}
    assert measurement.quantities["x"] == before_quantities["x"]
    assert any(
        "adapted to the current profile" in entry["action"] for entry in panel.audit_log
    )

    # Idempotent: a second run without profile changes does nothing (and
    # does not grow the audit log with noisy entries).
    log_len = len(panel.audit_log)
    assert panel_service.refresh_measurement_profiles(panel, factory) == 0
    assert len(panel.audit_log) == log_len


def test_measurements_adapt_status_to_profile_changes(tmp_path, sample_dir):
    data = tmp_path / "oas2"
    data.mkdir()
    shutil.copy(
        sample_dir / "Cluny_233_Blanc_A_TNIR__0__06.txt", data / "Cluny_233_Blanc_A_TNIR__0__06.txt"
    )
    panel = panel_service.create_panel("AdaptStatus")
    zone = panel_service.add_zone(panel, "Adapt_Bleu_B", "Bleu")
    factory = ReaderFactory()
    measurement = panel_service.add_measurement(
        panel, data / "Cluny_233_Blanc_A_TNIR__0__06.txt", zone.id, factory, tmp_path
    )
    assert measurement.status == "raw"

    # A profile now declares this data as processed: stored status follows.
    factory.profiles[measurement.profile].raw["status"] = "processed"
    assert panel_service.refresh_measurement_profiles(panel, factory) == 1
    assert measurement.status == "processed"

    # Unknown profile key: the stored snapshot stays authoritative.
    measurement.profile = "ghost@9.9"
    assert panel_service.refresh_measurement_profiles(panel, factory) == 0
    assert measurement.status == "processed"
