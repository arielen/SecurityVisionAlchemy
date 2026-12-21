class SecurityVisionAlchemyError(Exception):
    """Base exception for the package."""


class ConfigurationError(SecurityVisionAlchemyError):
    """Raised when the database wrapper is configured incorrectly."""


class QueryError(SecurityVisionAlchemyError):
    """Raised when a query or property definition is invalid."""


class CompilationError(SecurityVisionAlchemyError):
    """Raised when an expression cannot be compiled to SQL."""
