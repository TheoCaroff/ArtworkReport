"""Exception hierarchy for specsafe."""


class SpecsafeError(Exception):
    """Base class for all specsafe errors."""


class ProfileError(SpecsafeError):
    """Invalid or unparsable reading profile."""


class ReaderError(SpecsafeError):
    """A scientific file could not be read according to its profile."""


class RepositoryError(SpecsafeError):
    """Panel JSON could not be loaded or saved."""
