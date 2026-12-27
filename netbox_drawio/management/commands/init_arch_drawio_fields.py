"""Backward-compatible alias for `init_drawio_fields`."""

from .init_drawio_fields import Command as BaseInitDrawioFieldsCommand
from .init_drawio_fields import init_arch_drawio_fields, init_drawio_fields

__all__ = ["Command", "init_arch_drawio_fields", "init_drawio_fields"]


class Command(BaseInitDrawioFieldsCommand):
    help = "Backward-compatible alias for init_drawio_fields."
