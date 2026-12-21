# Julyve AI Studio - Enterprise AI Software Factory
# Copyright (c) 2026 Architekturbuero fuer KI / Julyve
# Unit-Tests: Natural-Erweiterungen NSN/NSC/NSS/NS7/NSG/NST/SAG (t_74dea73c,
# Konzept v010 14a) im File-Storage-Upload.
import pytest

from backend import file_storage


@pytest.mark.parametrize("ext", [".nsn", ".nsc", ".nss", ".ns7", ".nsg", ".nst", ".sag"])
def test_erlaubte_endungen_natural_erweiterung(ext):
    assert ext in file_storage.ERLAUBTE_ENDUNGEN


@pytest.mark.parametrize("filename,expected", [
    ("TESTPROG.NSN", "natural_subprogram"),
    ("COPYCODE.NSC", "natural_copycode"),
    ("STRSUB.NSS", "natural_subprogram_7"),
    ("SUB7.NS7", "natural_7"),
    ("GLOB.NSG", "natural_global"),
    ("TEXT.NST", "natural_text"),
    ("FILEDIR.SAG", "natural_filedir"),
    # Bestehende Natural-Typen unangetastet
    ("PROG.NSP", "natural_program"),
    ("MAP.NSM", "natural_map"),
])
def test_detect_type_natural(filename, expected):
    assert file_storage._detect_type(filename) == expected


@pytest.mark.parametrize("ext,mime", [
    (".nsn", "text/plain"), (".nsc", "text/plain"), (".nss", "text/plain"),
    (".ns7", "text/plain"), (".nsg", "text/plain"), (".nst", "text/plain"),
    (".nsp", "text/plain"), (".nsm", "text/plain"),
    (".sag", "application/octet-stream"),
])
def test_mime_overrides(ext, mime):
    assert file_storage.MIME_OVERRIDES.get(ext) == mime


def test_bekannte_endungen_noch_erlaubt():
    for ext in [".nsp", ".nsm", ".nsa", ".nsd", ".nsl", ".nsh", ".json", ".svg"]:
        assert ext in file_storage.ERLAUBTE_ENDUNGEN


def test_unbekannt_noch_verboten():
    for ext in [".exe", ".bat", ".cmd", ".scr"]:
        assert ext not in file_storage.ERLAUBTE_ENDUNGEN
