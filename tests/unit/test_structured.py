import pytest

from pydantic import BaseModel

from mybot.planning.structured import StructuredOutputError, create_structured, extract_json_object
from tests.helpers import FakeLLMClient, text_response


class DemoSchema(BaseModel):
    name: str
    count: int


def test_extract_json_object_from_wrapped_text():
    assert extract_json_object("prefix {\"name\": \"a\", \"count\": 2} suffix") == {"name": "a", "count": 2}


def test_create_structured_validates_schema():
    client = FakeLLMClient([text_response('{"name": "demo", "count": 3}')])
    result = create_structured(
        client,
        model="m",
        system="system",
        messages=[{"role": "user", "content": "x"}],
        schema=DemoSchema,
    )
    assert result.name == "demo"
    assert result.count == 3


def test_create_structured_raises_after_invalid_response():
    client = FakeLLMClient([text_response("not json")])
    with pytest.raises(StructuredOutputError):
        create_structured(
            client,
            model="m",
            system="system",
            messages=[{"role": "user", "content": "x"}],
            schema=DemoSchema,
            retries=0,
        )
