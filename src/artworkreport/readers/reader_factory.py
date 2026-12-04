"""Reader facade: load profiles, classify a file, read it."""

from __future__ import annotations

import pathlib
from typing import Iterable

from artworkreport.errors import ReaderError
from artworkreport.profile_service import (
    AnalysisFamily,
    Profile,
    classify,
    load_builtin_families,
    load_builtin_profiles,
    load_user_families,
    load_user_profiles,
)
from artworkreport.readers.generic import Dataset, read_with_profile
from artworkreport.readers import archive, xrdml

# Profiles may delegate the actual reading to a dedicated reader (complex
# formats such as XRDML XML); everything else stays with the generic
# profile-driven reader. "archive" never parses the content: the file is
# enrolled for safekeeping only (no axis, no curve).
_SPECIALIZED_READERS = {"xrdml": xrdml.read, "archive": archive.read}


class ReaderFactory:
    def __init__(self, user_profile_dirs: Iterable | None = None):
        self.profiles: dict[str, Profile] = load_builtin_profiles()
        self.profiles.update(load_user_profiles(user_profile_dirs or ()))
        self.families: dict[str, AnalysisFamily] = load_builtin_families()
        self.families.update(load_user_families(user_profile_dirs or ()))

    def classify(self, path: str | pathlib.Path) -> Profile | None:
        return classify(pathlib.Path(path), self.profiles)

    def read(self, path: str | pathlib.Path, profile: Profile | str | None = None) -> Dataset:
        if profile is None:
            profile = self.classify(path)
            if profile is None:
                raise ReaderError(f"No profile recognises {path}")
        elif isinstance(profile, str):
            if profile not in self.profiles:
                raise ReaderError(f"Unknown profile {profile!r}")
            profile = self.profiles[profile]
        reader_name = (profile.raw.get("data") or {}).get("reader")
        if reader_name and reader_name != "generic":
            reader = _SPECIALIZED_READERS.get(str(reader_name))
            if reader is None:
                raise ReaderError(
                    f"Unknown reader {reader_name!r} for profile {profile.key}"
                )
            return reader(path, profile)
        return read_with_profile(path, profile)
