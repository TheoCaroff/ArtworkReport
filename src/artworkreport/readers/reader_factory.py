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
        return read_with_profile(path, profile)
