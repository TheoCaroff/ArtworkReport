"""Shared fixtures: small sample files reproducing the real analysed formats."""

from __future__ import annotations

import os
import pathlib
import sys

import pytest

_qt_session_exit_status = None


@pytest.fixture(autouse=True)
def _isolate_user_settings(tmp_path, monkeypatch):
    """Chaque test voit ses propres réglages utilisateur : la langue est
    forcée au français (les libellés testés sont français) et les fichiers
    session.json / settings.json sont redirigés vers tmp_path, sans quoi
    une session réelle polluerait les dispositions et le dernier objet."""
    import artworkreport.i18n as i18n
    import artworkreport.window_session as window_session

    monkeypatch.setattr(
        i18n, "settings_path", lambda: tmp_path / "settings.json"
    )
    monkeypatch.setattr(
        window_session, "session_file", lambda: tmp_path / "session.json"
    )
    i18n.set_language("fr", persist=False)


@pytest.fixture(autouse=True)
def _answer_close_prompt(monkeypatch):
    """Aucun test ne doit bloquer sur le dialogue de fermeture (modifications
    non enregistrées) : réponse par défaut « Ignorer ». Les tests qui
    exercent le dialogue le remplacent localement par monkeypatch."""
    try:
        from PySide6.QtWidgets import QMessageBox
    except Exception:  # pas de GUI installée : rien à neutraliser
        yield
        return
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(
            lambda *args, **kwargs: QMessageBox.StandardButton.Discard
        ),
    )
    yield

# The GUI tests assert French labels: force the language for the whole
# session, whatever the locale of the machine running the tests.
from artworkreport.i18n import set_language as _set_language

_set_language("fr", persist=False)


def pytest_sessionfinish(session, exitstatus):
    # Remember the status: the early exit happens later, in
    # pytest_unconfigure, so the terminal summary ("N passed") is still
    # printed before the process is terminated.
    global _qt_session_exit_status
    if "PySide6.QtWidgets" in sys.modules:
        _qt_session_exit_status = int(exitstatus)


def pytest_unconfigure(config):
    # Qt 6.12: interpreter finalisation - cyclic-GC destruction of leftover
    # Qt/Chromium objects, RHI/Vulkan/GBM offscreen teardown - segfaults the
    # process AFTER all test reports (segfault at exit, exit code 139, or an
    # access violation on Windows). Exiting here, while everything is still
    # consistent, preserves the pytest status: a green run no longer turns
    # purple/red at teardown, and a red run keeps its failing exit code.
    if _qt_session_exit_status is not None:
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        try:
            import faulthandler

            faulthandler.disable()  # no scary dump during the final wipe
        except Exception:
            pass
        if sys.platform == "win32":
            # os._exit() ends with ExitProcess, which still runs the DLL
            # detach (DllMain) of every loaded library while Qt worker
            # threads are alive - an access violation there turns a green
            # run into a 0xC0000005 exit on Windows. TerminateProcess kills
            # the process immediately with the same exit code and WITHOUT
            # any DLL detach. Watch out: when called on the current
            # process it returns while termination is in flight, so the
            # calling thread must never touch the CRT again - it parks
            # until the kernel finishes the job.
            import ctypes

            kernel32 = ctypes.windll.kernel32
            kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            kernel32.TerminateProcess.restype = ctypes.c_int
            status = _qt_session_exit_status & 0xFFFFFFFF
            killed = kernel32.TerminateProcess(
                ctypes.c_void_p(kernel32.GetCurrentProcess() & 0xFFFFFFFFFFFFFFFF),
                status,
            )
            if killed:
                import time

                while True:  # unreachable in practice: the process is gone
                    time.sleep(60)
        os._exit(_qt_session_exit_status)


@pytest.fixture(scope="session", autouse=True)
def _dispose_qt_widgets_at_session_end():
    """Close and delete every remaining top-level Qt widget when pytest ends.

    Widgets kept alive by reference cycles (signal connections to lambdas or
    bound methods) are otherwise destroyed only by the cyclic GC during
    interpreter finalisation - after Qt has started to unload - which can
    segfault the process after \u00ab N passed \u00bb (seen in CI). Deleting them here,
    while Qt is fully alive, keeps the process exit deterministic.
    """
    yield
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except Exception:  # gui extra not installed: nothing to do
        return
    app = QApplication.instance()
    if app is None:
        return
    # Les patchs fonction-scoped sont deja annules au teardown de fin de
    # session : neutraliser le dialogue de fermeture pendant ce nettoyage
    # (fenetres sales laissees par des tests anterieurs), sinon le moindre
    # close() bloque sur un dialogue modal que personne ne repondra.
    question = QMessageBox.question
    QMessageBox.question = staticmethod(
        lambda *args, **kwargs: QMessageBox.StandardButton.Discard
    )
    try:
        for widget in list(app.topLevelWidgets()):
            widget.close()
        for widget in list(app.topLevelWidgets()):
            widget.deleteLater()
        app.processEvents()
        app.processEvents()
    except RuntimeError:
        # underlying QApplication already gone (e.g. GC'd): nothing to do
        pass
    finally:
        QMessageBox.question = question


@pytest.fixture(scope="session")
def sample_dir(tmp_path_factory) -> pathlib.Path:
    base = tmp_path_factory.mktemp("samples")

    mca_lines = [
        "# 233-Cluny-Blanc_C-20-200-300s-He",
        "# 4/3/2026 4:30:47 PM",
        "# SN3043",
        "# Fluorescence beam: 63,5",
        "# Incident beam angle: 68",
        "# Tube Anode:  Rh",
        "# Tube Voltage: 20",
        "# Tube Current: 200",
        "# Measurement time: 300000",
        "# Live time: 288,829",
        "# MCA Channels: 64",
        "# Calibration1: 0 0,0",
        "# Calibration2: 32 11,25",
        "# Calibration3: 63 22,5",
        "#",
    ] + [f"{i * 3}." if i % 5 == 0 else str(i * 3) for i in range(64)]
    (base / "233-Cluny-Blanc_C-20-200-300s-He.mca").write_text(
        "\r\n".join(mca_lines) + "\r\n", encoding="utf-8", newline=""
    )

    xrf_lines = [
        "# 13e-StUrb-Bleu01-20-200-300s-He3_spectrum_SHIFTED_LINEAR",
        "# Created: 11/07/2026 04:57:24 PM",
        "# RAW COUNTS - INTEGER CHANNEL SHIFT - NO INTERPOLATION",
        "# Integer source shift d: +41 (out[j] = source[j+d])",
        "# Alignment RMS: 147.044 eV",
        "# Original File: 13e-StUrb-Bleu01-20-200-300s-He3_spectrum.mca",
        "# MCA Channels: 64",
        "# Live Time: 289.831",
        "# Calibration1: 0 0,000000000000",
        "# Calibration2: 32 11,250000000000",
        "# Calibration3: 63 22,500000000000",
        "#",
    ] + [str(i * 7) for i in range(64)]
    (base / "13e-StUrb-Bleu01-20-200-300s-He3_spectrum_SHIFTED_LINEAR.txt").write_text(
        "\r\n".join(xrf_lines) + "\r\n", encoding="utf-8", newline=""
    )

    raman_rows = "\n".join(f"{100.0 + i * 1.5:.6f}\t{1000 - i * 7}" for i in range(20))
    (base / "CDV_Bleu_A_FE_300mW.txt").write_text(
        raman_rows + "\n", encoding="utf-8", newline=""
    )

    raman_proc_rows = "\n".join(f"{5.0 + i * 0.25:.4f}e+02\t{-i * 1e-4:.4e}" for i in range(20))
    (base / "CDV_Bleu_A_alteration_FE_300mW_baseline_rubber_normalise_area.csv").write_text(
        "CDV_Bleu_A_alteration_FE_300mW_baseline_rubber_normalise_area.csv;CDV_Bleu_A_alteration_FE\n"
        " X en cm^-1; Y intensité (u.a)\n" + raman_proc_rows + "\n",
        encoding="utf-8",
        newline="",
    )

    tvis_rows = "\r\n".join(f"{300 + i * 0.5:.3f}\t{10.98 + i}" for i in range(20))
    (base / "Cluny_233_Blanc_A_TVIS__0__06.txt").write_text(
        "Data from Cluny_233_Blanc_A_TVIS__0__06.txt Node\r\n"
        "\r\n"
        "Date: Fri Apr 03 10:15:00 CEST 2026\r\n"
        "User: Mesure\r\n"
        "Spectrometer: HR+C2916\r\n"
        "Integration Time (sec): 9.220000E-3\r\n"
        "Scans to average: 1000\r\n"
        ">>>>>Begin Spectral Data<<<<<\r\n" + tvis_rows + "\r\n",
        encoding="utf-8",
        newline="",
    )

    tnir_rows = "\r\n".join(f"{900 + i * 6:.3f}\t{45 + i * 0.1:.2f}" for i in range(20))
    (base / "Cluny_233_Blanc_A_TNIR__0__06.txt").write_text(
        "Data from Cluny_233_Blanc_A_TNIR__0__06.txt Node\r\n\r\n" + tnir_rows + "\r\n",
        encoding="utf-8",
        newline="",
    )

    joint_rows = "\r\n".join(f"{2500 - i * 10:.4f}e+00;{0.15 + i * 0.01:.4f}" for i in range(20))
    (base / "242_VA_Blanc_A_TVIS__0__27_jointNIR.csv").write_text(
        "242_VA_Blanc_A_TVIS__0__27_jointNIR.csv;242_VA_Blanc_A\n"
        " X en nm; Y en %T\n" + joint_rows + "\r\n",
        encoding="utf-8",
        newline="",
    )
    return base


@pytest.fixture()
def project(tmp_path) -> pathlib.Path:
    """A minimal panel project: panel dir with photos, an anchored XRF dir."""
    panel_dir = tmp_path / "projet"
    (panel_dir / "photos").mkdir(parents=True)
    (panel_dir / "photos" / "panneau.jpg").write_bytes(b"\xff\xd8fakejpg")
    xrf_dir = panel_dir / "science" / "XRF"
    xrf_dir.mkdir(parents=True)
    (xrf_dir / "CDV_Bleu_A-xrf.mca").write_text(
        "# CDV_Bleu_A-xrf\r\n# MCA Channels: 16\r\n# Live time: 100,5\r\n"
        "# Calibration1: 0 0,0\r\n# Calibration2: 8 5,5\r\n# Calibration3: 15 10,0\r\n#\r\n"
        + "\r\n".join(str(i) for i in range(16)) + "\r\n",
        encoding="utf-8",
        newline="",
    )
    return panel_dir
