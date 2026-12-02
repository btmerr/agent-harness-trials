"""A standard-library-only interpreter for the jq filter language."""

__version__ = "0.1.0"

from .api import CompileError, JQError, Program, compile

__all__ = ['compile', 'Program', 'CompileError', 'JQError', '__version__']
