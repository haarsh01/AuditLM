"""Every domain schema must serialize and round-trip via model_dump/model_validate."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from pydantic import BaseModel

from tests.unit.factories import ALL_FACTORIES

FactoryFn = Callable[[], BaseModel]


@pytest.mark.parametrize("factory", ALL_FACTORIES, ids=[f.__name__ for f in ALL_FACTORIES])
def test_roundtrip(factory: FactoryFn) -> None:
    instance = factory()
    dumped = instance.model_dump()
    rebuilt = type(instance).model_validate(dumped)
    assert rebuilt == instance


@pytest.mark.parametrize("factory", ALL_FACTORIES, ids=[f.__name__ for f in ALL_FACTORIES])
def test_roundtrip_via_json(factory: FactoryFn) -> None:
    instance = factory()
    json_bytes = instance.model_dump_json()
    rebuilt = type(instance).model_validate_json(json_bytes)
    assert rebuilt == instance
