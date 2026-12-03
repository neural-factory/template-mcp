from types import SimpleNamespace

import pytest

from template_mcp.errors import ToolError
from template_mcp.identity import (
    Caller,
    caller_from_meta,
    current_caller,
    require_caller_email,
    reset_caller,
    set_caller,
)


class _Meta(SimpleNamespace):
    def model_dump(self):
        return dict(self.__dict__)


def test_01_no_meta_means_no_caller():
    assert caller_from_meta(None) == Caller()
    assert current_caller() == Caller()


def test_02_reads_the_platform_keys_from_the_sdk_model_or_a_mapping():
    values = {"neuralfactory.ai/user_email": " ana@example.com ", "neuralfactory.ai/user_id": "u-1", "progressToken": 3}

    assert caller_from_meta(values) == Caller(email="ana@example.com", user_id="u-1")
    assert caller_from_meta(_Meta(**values)) == Caller(email="ana@example.com", user_id="u-1")


def test_03_blank_or_non_string_values_are_ignored():
    assert caller_from_meta({"neuralfactory.ai/user_email": "  ", "neuralfactory.ai/user_id": 7}) == Caller()


def test_04_set_and_reset():
    token = set_caller(Caller(email="ana@example.com"))
    assert current_caller().email == "ana@example.com"
    reset_caller(token)
    assert current_caller() == Caller()


def test_90_a_tool_that_answers_per_person_refuses_a_call_without_one():
    with pytest.raises(ToolError) as failure:
        require_caller_email()
    token = set_caller(Caller(email="ana@example.com"))
    try:
        email = require_caller_email()
    finally:
        reset_caller(token)

    assert failure.value.category == "configuration"
    assert "Send user email to server" in failure.value.message
    assert email == "ana@example.com"
