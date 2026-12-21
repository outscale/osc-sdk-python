import pytest

from osc_sdk_python.profile.merge import (
    GetterError,
    IncompleteGroupError,
    InvalidLayerError,
    Layer,
    MergeError,
    _merge,
)
from osc_sdk_python.profile.profile import Fields


class Recorder:
    """Builds getters that record every call, to pin laziness."""

    def __init__(self):
        self.calls = []

    def getter(self, name, value):
        def get():
            self.calls.append(name)
            return value

        return get

    def layer(self, source, **values):
        return Layer(
            source=source,
            getters={name: self.getter(name, value) for name, value in values.items()},
        )


def test_first_source_wins_atomically_and_later_layers_stay_lazy():
    rec = Recorder()
    out = Fields()
    sources = {}
    _merge(
        out,
        sources,
        rec.layer("tool", access_key="ak1", secret_key="sk1"),
        rec.layer("env", access_key="ak2", secret_key="sk2", region="env-region"),
    )

    assert out.access_key == "ak1"
    assert out.secret_key == "sk1"
    assert out.region == "env-region"
    # Later layer's aksk getters were never needed.
    assert rec.calls == ["access_key", "secret_key", "region"]
    assert sources == {
        "access_key": "tool",
        "secret_key": "tool",
        "region": "env",
    }


def test_partial_group_is_error_and_leaves_out_untouched():
    rec = Recorder()
    out = Fields(region="mine")
    with pytest.raises(IncompleteGroupError) as exc_info:
        _merge(out, {}, rec.layer("tool", access_key="ak1"))

    assert exc_info.value.group == "aksk"
    assert exc_info.value.source == "tool"
    assert out == Fields(region="mine")


def test_source_with_nothing_for_the_group_is_skipped():
    rec = Recorder()
    out = Fields()
    _merge(
        out,
        None,
        rec.layer("env", access_key="", secret_key=None),
        rec.layer("file", access_key="ak2", secret_key="sk2"),
    )

    assert out.access_key == "ak2"
    assert out.secret_key == "sk2"


def test_out_wins_and_getters_are_never_called():
    rec = Recorder()
    out = Fields(access_key="mine", secret_key="mine-sk", region="mine-region")
    _merge(out, None, rec.layer("tool", access_key="ak", secret_key="sk", region="r"))

    assert out == Fields(access_key="mine", secret_key="mine-sk", region="mine-region")
    assert rec.calls == []


def test_endpoints_merge_key_by_key():
    rec = Recorder()
    out = Fields(endpoints={"api": "out-api"})
    sources = {}
    _merge(
        out,
        sources,
        rec.layer("l1", endpoints={"api": "l1-api", "fcu": "l1-fcu"}),
        rec.layer("l2", endpoints={"api": "l2-api", "oos": "l2-oos"}),
    )

    assert out.endpoints == {"api": "out-api", "fcu": "l1-fcu", "oos": "l2-oos"}
    assert sources == {"endpoints.fcu": "l1", "endpoints.oos": "l2"}


def test_tls_skip_verify_false_is_set_and_wins():
    rec = Recorder()
    out = Fields()
    _merge(
        out,
        None,
        rec.layer("file", tls_skip_verify=False),
        rec.layer("default", tls_skip_verify=True),
    )

    assert out.tls_skip_verify is False
    assert rec.calls == ["tls_skip_verify"]


def test_tls_skip_verify_false_in_out_blocks_lower_layers():
    rec = Recorder()
    out = Fields(tls_skip_verify=False)
    _merge(out, None, rec.layer("default", tls_skip_verify=True))

    assert out.tls_skip_verify is False
    assert rec.calls == []


def test_getter_error_aborts_and_leaves_out_untouched():
    def boom():
        raise RuntimeError("boom")

    layer = Layer(
        source="tool",
        getters={
            "access_key": lambda: "ak1",
            "secret_key": lambda: "sk1",
            "region": boom,
        },
    )
    out = Fields()
    with pytest.raises(GetterError) as exc_info:
        _merge(out, {}, layer)

    assert exc_info.value.source == "tool"
    assert exc_info.value.field_name == "region"
    assert isinstance(exc_info.value.__cause__, RuntimeError)
    # aksk was resolved before the failure: out must not show it.
    assert out == Fields()


def test_wrong_typed_getter_value_aborts():
    out = Fields()
    layer = Layer(source="env", getters={"region": lambda: 123})
    with pytest.raises(GetterError) as exc_info:
        _merge(out, None, layer)

    assert exc_info.value.field_name == "region"
    assert out == Fields()


def test_invalid_layer_rejected_at_construction():
    with pytest.raises(InvalidLayerError):
        Layer(source="tool", getters={"nope": lambda: 1})
    with pytest.raises(InvalidLayerError):
        Layer(source="tool", getters={"region": "not-callable"})


def test_merge_requires_target():
    with pytest.raises(MergeError):
        _merge(None, None)


def test_from_fields_reads_values_at_call_time():
    fields = Fields(region="r1")
    layer = Layer.from_fields("file", fields)
    fields.region = "r2"

    out = Fields()
    _merge(out, None, layer)
    assert out.region == "r2"
