"""Write every API shape to one OpenAPI file, the input for the Zod generator."""

import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Literal

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from twiggy_schemas import (
    agent,
    cart,
    catalog,
    errors,
    events,
    group,
    order,
    system,
    user,
    voice,
)
from twiggy_schemas.common import Query, Request

# Stored entities are left out on purpose: they hold hashes and must not reach the browser.
API_MODULES = (agent, cart, catalog, errors, events, group, order, system, user, voice)


def _models(module: ModuleType) -> list[type[BaseModel]]:
    # Skipped: queries, because a query string sends lists as `a,b` and not as an array, and
    # the `Page[...]` classes that Pydantic adds to a module, because each has a named subclass.
    return [
        m
        for m in vars(module).values()
        if isinstance(m, type)
        and issubclass(m, BaseModel)
        and not issubclass(m, Query)
        and m.__module__ == module.__name__
        and m.__pydantic_generic_metadata__["origin"] is None
    ]


def _mode(model: type[BaseModel]) -> Literal["validation", "serialization"]:
    return "validation" if issubclass(model, Request) else "serialization"


def openapi() -> dict[str, Any]:
    models = [(m, _mode(m)) for module in API_MODULES for m in _models(module)]
    _, schema = models_json_schema(models, ref_template="#/components/schemas/{model}")
    return {
        "openapi": "3.1.1",
        "info": {"title": "Twiggy", "version": "1"},
        "paths": {},
        "components": {"schemas": dict(sorted(schema["$defs"].items()))},
    }


if __name__ == "__main__":
    target = Path(sys.argv[1])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(openapi(), indent=2) + "\n", encoding="utf-8", newline="\n")
