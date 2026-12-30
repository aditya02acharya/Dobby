"""Scripted models. Every module here that defines `models(settings)` is loaded automatically."""

import pkgutil
from importlib import import_module

from ..model import Model
from ..settings import Settings


def scripted_models(settings: Settings) -> list[Model]:
    found: list[Model] = []
    for module in pkgutil.iter_modules(__path__):
        found += import_module(f"{__name__}.{module.name}").models(settings)
    return found
