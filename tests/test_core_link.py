"""Tests for CoreViewerLink teardown safety when the C++ QObject is deleted."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest
from qtpy.QtCore import QCoreApplication, QEvent, QObject

from napari_micromanager._core_link import CoreViewerLink
from napari_micromanager.main_window import MainWindow

if TYPE_CHECKING:
    from pymmcore_plus import CMMCorePlus
    from pytestqt.qtbot import QtBot


def test_cleanup_after_cpp_object_deleted(
    qapp: Any,
    core: CMMCorePlus,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """cleanup() must still finish teardown after the C++ CoreViewerLink is deleted."""
    mda_handler = MagicMock()
    monkeypatch.setattr(
        "napari_micromanager._core_link._NapariMDAHandler",
        MagicMock(return_value=mda_handler),
    )
    parent = QObject()
    link = CoreViewerLink(MagicMock(), core, parent=parent)

    # Start both timers so _stop_live() and _stop_mda_poll() will call killTimer().
    link._start_live()
    link._start_mda_poll()
    assert link._live_timer_id is not None
    assert link._mda_poll_timer_id is not None

    # Delete the parent QObject so Qt destroys the C++ CoreViewerLink underneath
    # the live Python wrapper (as can happen during shutdown / atexit).
    parent.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    # Confirm the underlying C++ object is genuinely gone.
    with pytest.raises(RuntimeError):
        link.objectName()

    stop_seq = MagicMock()
    cancel_mda = MagicMock()
    unload = MagicMock()
    monkeypatch.setattr(core, "stopSequenceAcquisition", stop_seq)
    monkeypatch.setattr(core.mda, "cancel", cancel_mda)
    monkeypatch.setattr(core, "unloadAllDevices", unload)

    # cleanup() must not raise and must run every subsequent teardown step.
    link.cleanup(owns=True)

    assert link._live_timer_id is None
    assert link._mda_poll_timer_id is None
    stop_seq.assert_called_once()
    cancel_mda.assert_called_once()
    unload.assert_called_once()
    mda_handler._cleanup.assert_called_once()


def test_main_window_cleanup_after_core_link_deleted(
    qtbot: QtBot,
    core: CMMCorePlus,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MainWindow._cleanup() must finish teardown if CoreViewerLink was deleted."""
    viewer = MagicMock()
    win = MainWindow(viewer, mmcore=core)
    qtbot.addWidget(win)

    link = win._core_link
    link._start_live()
    assert link._live_timer_id is not None

    handler_cleanup = MagicMock(wraps=link._mda_handler._cleanup)
    monkeypatch.setattr(link._mda_handler, "_cleanup", handler_cleanup)

    # Destroy the C++ CoreViewerLink before MainWindow._cleanup() runs.
    link.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    with pytest.raises(RuntimeError):
        link.objectName()

    win._cleanup()

    assert link._live_timer_id is None
    handler_cleanup.assert_called_once()
