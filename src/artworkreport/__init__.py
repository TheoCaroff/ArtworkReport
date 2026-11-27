"""ArtworkReport core package: data model, persistence, file integrity,
reading profiles and generic readers. The GUI and HTML export live in
later layers and are not part of this package."""

from artworkreport.errors import ProfileError, ReaderError, RepositoryError, SpecsafeError

__version__ = "1.0.0"

__all__ = [
    "SpecsafeError",
    "ProfileError",
    "ReaderError",
    "RepositoryError",
    "__version__",
]
