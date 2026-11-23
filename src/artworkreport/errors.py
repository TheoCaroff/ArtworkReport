"""Exception hierarchy for artworkreport."""


class SpecsafeError(Exception):
    """Base class for all artworkreport errors."""


class ProfileError(SpecsafeError):
    """Invalid or unparsable reading profile."""


class ReaderError(SpecsafeError):
    """A scientific file could not be read according to its profile."""


class RepositoryError(SpecsafeError):
    """Panel JSON could not be loaded or saved."""
