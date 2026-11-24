"""Measurement localization points and the shared spectrum data service."""

from __future__ import annotations

import shutil

from artworkreport.persistence import panel_repository
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import panel_service, spectrum_data

import pytest


@pytest.fixture()
def point_panel(tmp_path, sample_dir):
    project = tmp_path / "projet"
    project.mkdir()
    shutil.copy(sample_dir / "CDV_Bleu_A_FE_300mW.txt", project / "CDV_Bleu_A_FE_300mW.txt")
    panel = panel_service.create_panel("233_Cluny")
    panel_service.add_zone(
        panel, "CDV_Bleu_A", "Bleu", alternate_names=["BleuA2", "bleu clair"]
    )
    zone = panel.zones[0]
    measurement = panel_service.add_measurement(
        panel, project / "CDV_Bleu_A_FE_300mW.txt", zone.id,
        ReaderFactory(), project,
    )
    return panel, project, measurement


def test_measurement_point_saved_and_audited(point_panel):
    panel, project, measurement = point_panel
    panel_service.update_measurement(
        panel, measurement.id, name="Raman_2", x=120.5, y=77.0
    )
    assert measurement.name == "Raman_2"
    assert measurement.point == {"x": 120.5, "y": 77.0}
    assert panel.modified
    panel_service.clear_measurement_point(panel, measurement.id)
    assert measurement.point is None
    assert measurement.name == "Raman_2"


def test_measurement_point_round_trip_through_repository(point_panel):
    panel, project, measurement = point_panel
    panel_service.update_measurement(panel, measurement.id, name="OAS_1", x=3, y=4)
    target = project / "test.panel.json"
    panel_repository.save(panel, target)
    loaded = panel_repository.load(target)
    stored = loaded.measurement(measurement.id)
    assert stored.name == "OAS_1"
    assert stored.point == {"x": 3.0, "y": 4.0}
    assert panel.zones[0].name == "CDV_Bleu_A"
    assert loaded.zones[0].alternate_names == ["BleuA2", "bleu clair"]


def test_measurement_series_reads_spectrum(point_panel):
    panel, project, measurement = point_panel
    series = spectrum_data.measurement_series(panel, measurement, project, ReaderFactory())
    assert series["ok"] is True
    assert len(series["x"]["values"]) == len(series["y"]["values"]) > 0
    assert series["x"]["unit"] == "cm^-1" or series["x"]["label"].lower().startswith("raman")
    assert series["profile"] == measurement.profile
    assert series["type"] == measurement.type


def test_measurement_series_missing_file_is_reported(point_panel):
    panel, project, measurement = point_panel
    path = project / "CDV_Bleu_A_FE_300mW.txt"
    panel_service.update_measurement(panel, measurement.id, x=1.0, y=2.0)
    path.unlink()
    series = spectrum_data.measurement_series(panel, measurement, project, ReaderFactory())
    assert series["ok"] is False
    assert series["error"]
