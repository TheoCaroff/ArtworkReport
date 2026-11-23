from pathlib import Path

import pytest

from artworkreport.errors import ReaderError
from artworkreport.readers.reader_factory import ReaderFactory


@pytest.fixture(scope="module")
def factory():
    return ReaderFactory()


def test_classify(sample_dir, factory):
    cases = {
        "233-Cluny-Blanc_C-20-200-300s-He.mca": "xrf_mca",
        "13e-StUrb-Bleu01-20-200-300s-He3_spectrum_SHIFTED_LINEAR.txt": "xrf_processed",
        "CDV_Bleu_A_FE_300mW.txt": "raman_raw",
        "CDV_Bleu_A_alteration_FE_300mW_baseline_rubber_normalise_area.csv": "raman_processed",
        "Cluny_233_Blanc_A_TVIS__0__06.txt": "optical_raw_tvis",
        "Cluny_233_Blanc_A_TNIR__0__06.txt": "optical_raw_tnir",
        "242_VA_Blanc_A_TVIS__0__27_jointNIR.csv": "optical_processed_joint",
    }
    for name, expected in cases.items():
        profile = factory.classify(sample_dir / name)
        assert profile is not None, name
        assert profile.id == expected, f"{name} -> {profile.id} (expected {expected})"


def test_xrf_mca_energy_axis(sample_dir, factory):
    dataset = factory.read(sample_dir / "233-Cluny-Blanc_C-20-200-300s-He.mca")
    assert len(dataset.x) == 64 == len(dataset.y)
    assert dataset.quantities["x"] == {"kind": "energy", "unit": "keV"}
    assert dataset.x[32] == pytest.approx(11.25)
    assert dataset.x[16] == pytest.approx(5.625)
    assert dataset.x[63] == pytest.approx(22.5)
    assert dataset.metadata["tube_voltage"] == 20
    assert dataset.metadata["live_time"] == 288.829
    assert dataset.metadata["tube_anode"] == "Rh"
    assert not dataset.warnings or all("calibration" not in w.lower() for w in dataset.warnings)


def test_xrf_processed_shifted(sample_dir, factory):
    dataset = factory.read(
        sample_dir / "13e-StUrb-Bleu01-20-200-300s-He3_spectrum_SHIFTED_LINEAR.txt"
    )
    assert dataset.profile_key == "xrf_processed@1.0"
    assert dataset.metadata["processing_kind"] == "integer_channel_shift"
    assert dataset.metadata["integer_source_shift_d"] == 41
    assert dataset.metadata["alignment_rms"] == 147.044
    assert dataset.metadata["alignment_rms_unit"] == "eV"
    assert dataset.metadata["original_file"] == "13e-StUrb-Bleu01-20-200-300s-He3_spectrum.mca"
    assert dataset.quantities["x"]["unit"] == "keV"
    assert dataset.x[16] == pytest.approx(5.625)


def test_raman_raw(sample_dir, factory):
    dataset = factory.read(sample_dir / "CDV_Bleu_A_FE_300mW.txt")
    assert len(dataset.x) == 20
    assert dataset.x[0] == pytest.approx(100.0)
    assert dataset.quantities["x"] == {"kind": "raman_shift", "unit": "cm^-1"}
    assert dataset.metadata["laser_power_mw"] == 300


def test_raman_processed_sample_tab_in_csv(sample_dir, factory):
    dataset = factory.read(
        sample_dir / "CDV_Bleu_A_alteration_FE_300mW_baseline_rubber_normalise_area.csv"
    )
    assert len(dataset.x) == 20
    assert dataset.quantities["x"]["unit"] == "cm^-1"
    assert dataset.quantities["y"]["unit"] == "u.a"


def test_optical_raw_tvis_sentinel_metadata(sample_dir, factory):
    dataset = factory.read(sample_dir / "Cluny_233_Blanc_A_TVIS__0__06.txt")
    assert len(dataset.x) == 20
    assert dataset.metadata["spectrometer"] == "HR+C2916"
    assert dataset.metadata["scans_to_average"] == 1000
    assert dataset.x[0] == pytest.approx(300.0)


def test_optical_raw_tnir_no_sentinel(sample_dir, factory):
    dataset = factory.read(sample_dir / "Cluny_233_Blanc_A_TNIR__0__06.txt")
    assert len(dataset.x) == 20
    assert dataset.x[0] == pytest.approx(900.0)
    assert dataset.quantities["y"]["unit"] == "%T"


def test_optical_processed_joint(sample_dir, factory):
    dataset = factory.read(sample_dir / "242_VA_Blanc_A_TVIS__0__27_jointNIR.csv")
    assert len(dataset.x) == 20
    assert dataset.x[0] > dataset.x[-1]
    assert dataset.quantities["y"] == {"kind": "transmittance", "unit": "%T"}


def test_unreadable_file_raises(tmp_path, factory):
    path = tmp_path / "nobody-knows.bin"
    path.write_bytes(b"\x00\x01\x02")
    with pytest.raises(ReaderError):
        factory.read(path)
