import json
from pathlib import Path

import pytest
from jsonschema.validators import validator_for
from openapi_core import OpenAPI


SHARED = Path(__file__).resolve().parents[2] / "shared"
OPENAPI_SPECS = sorted(
    file for file in (SHARED / "openapi").rglob("*") if file.suffix in {".yaml", ".yml", ".json"}
)
EVENT_SCHEMAS = sorted((SHARED / "events" / "schemas").rglob("*.json"))


@pytest.mark.parametrize("path", OPENAPI_SPECS, ids=lambda path: path.name)
def test_openapi_spec_is_valid(path):
    OpenAPI.from_file_path(path)


@pytest.mark.parametrize("path", EVENT_SCHEMAS, ids=lambda path: path.name)
def test_event_schema_is_valid(path):
    schema = json.loads(path.read_text())
    validator = validator_for(schema, default=None)
    assert validator is not None, f"{path.name} has an unknown or missing $schema"
    validator.check_schema(schema)


def test_contract_directories_are_not_empty():
    assert OPENAPI_SPECS, "No specifications discovered in shared/openapi"
    assert EVENT_SCHEMAS, "No schemas discovered in shared/events/schemas"
