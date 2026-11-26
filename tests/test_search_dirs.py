"""After a move of the panel JSON or of the data directories, files stay
reachable without asking the user again.

The relocation tool records the auxiliary search directories in the
panel (``search_dirs``): every later resolution — spectra, photos,
images, data roots — searches there too, at this session and in the
next ones.
"""

import shutil

from artworkreport.persistence import panel_repository
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import file_integrity, panel_service, spectrum_data


def _mca_lines(channels=8):
    return [
        "# T", "# MCA Channels: 8", "# Calibration1: 0 0,0", "#",
    ] + [str(i * 3) for i in range(channels)]


def _build(tmp_path):
    proj = tmp_path / "projet"
    photos = proj / "photos"
    photos.mkdir(parents=True)
    (photos / "panneau.jpg").write_bytes(b"jpeg")
    data = tmp_path / "instruments" / "OAS"
    data.mkdir(parents=True)
    (data / "CDV_Bleu_A-xrf.mca").write_text(
        "\r\n".join(_mca_lines()) + "\r\n", encoding="utf-8"
    )
    panel = panel_service.create_panel("CDV")
    photo = panel_service.add_photo(panel, photos / "panneau.jpg", proj)
    panel_service.set_main_photo(panel, photo.id)
    zone = panel_service.add_zone(panel, "CDV_Bleu_A", "Bleu", "", photo_id=photo.id)
    factory = ReaderFactory()
    measurement = panel_service.add_measurement(
        panel, data / "CDV_Bleu_A-xrf.mca", zone.id, factory, proj
    )
    panel_repository.save(panel, proj / "CDV.panel.json")
    return proj, data, panel, measurement, factory


def test_remembered_search_dirs_survive_json_move(tmp_path):
    proj, data, panel, measurement, factory = _build(tmp_path)

    # only the JSON moves away from the project folder
    dest = tmp_path / "ailleurs"
    dest.mkdir()
    shutil.move(proj / "CDV.panel.json", dest / "CDV.panel.json")
    loaded = panel_repository.load(dest / "CDV.panel.json")
    mm = loaded.measurement(measurement.id)

    # user relocates once, pointing at the old project folder: remembered
    ok = panel_service.remember_search_dir(loaded, proj)
    assert ok
    file_integrity.relocation_report(loaded, dest, [dest, str(proj)])
    panel_repository.save(loaded, dest / "CDV.panel.json")

    # restart-like reload: everything stays reachable WITHOUT passing the
    # aux directory again — the remembered one is used
    reloaded = panel_repository.load(dest / "CDV.panel.json")
    assert str(proj) in [str(x) for x in reloaded.search_dirs]
    series = spectrum_data.measurement_series(
        reloaded, reloaded.measurement(measurement.id), dest, factory
    )
    assert series["ok"] is True, series.get("error")
    assert series["x"]["values"]


def test_remembered_search_dirs_deduplicated_and_capped(tmp_path):
    proj, _data, panel, _measurement, _factory = _build(tmp_path)
    assert panel_service.remember_search_dir(panel, proj / "d1")
    assert not panel_service.remember_search_dir(panel, proj / "d1")  # duplicate
    for i in range(file_integrity.MAX_REMEMBERED_DIRS + 3):
        panel_service.remember_search_dir(panel, proj / f"d{i}")
    assert len(panel.search_dirs) == file_integrity.MAX_REMEMBERED_DIRS
