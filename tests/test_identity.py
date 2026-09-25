from types import SimpleNamespace

from template_mcp.identity import Caller, caller_from_meta, current_caller, reset_caller, set_caller


class _Meta(SimpleNamespace):
    def model_dump(self):
        return dict(self.__dict__)


def test_01_no_meta_means_no_caller():
    assert caller_from_meta(None) == Caller()
    assert current_caller() == Caller()


def test_02_reads_the_platform_keys_from_the_sdk_model_or_a_mapping():
    values = {"neuralfactory.ai/user_email": " ana@bank.test ", "neuralfactory.ai/user_id": "u-1", "progressToken": 3}

    assert caller_from_meta(values) == Caller(email="ana@bank.test", user_id="u-1")
    assert caller_from_meta(_Meta(**values)) == Caller(email="ana@bank.test", user_id="u-1")


def test_03_blank_or_non_string_values_are_ignored():
    assert caller_from_meta({"neuralfactory.ai/user_email": "  ", "neuralfactory.ai/user_id": 7}) == Caller()


def test_04_set_and_reset():
    token = set_caller(Caller(email="ana@bank.test"))
    assert current_caller().email == "ana@bank.test"
    reset_caller(token)
    assert current_caller() == Caller()
