"""Port of osc-sdk-go pkg/profile/profile_test.go (loader part)."""

import json
import os
from pathlib import Path

import pytest

from osc_sdk_python.profile import (
    Explanation,
    Fields,
    Profile,
    ProfileNotFoundError,
    load_profile,
)
from osc_sdk_python.profile.loader import layer_from_computed_defaults, layer_from_env
from osc_sdk_python.profile.merge import MergeError


def clear_profile_env(monkeypatch):
    """Remove inherited profile settings for this test."""
    for key in list(os.environ):
        if key.upper().startswith("OSC_"):
            monkeypatch.delenv(key)


def write_config(tmp_path, profiles: dict) -> str:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(profiles), encoding="utf-8")
    return str(path)


def missing_file(_path):
    raise FileNotFoundError(_path)


def reader_of(cfg: str):
    return lambda _path: Path(cfg).read_text(encoding="utf-8")


def load_ok(**kwargs):
    exp = Explanation()
    p = load_profile(explanation=exp, **kwargs)
    return p, exp


def chain_has(err, target) -> bool:
    while err is not None:
        if err is target:
            return True
        err = err.__cause__ or err.__context__
    return False


class TestLoadFileSelection:
    def test_tool_path_wins_over_env_and_default(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(
            tmp_path, {"default": {"access_key": "file-ak", "secret_key": "file-sk"}}
        )
        other = tmp_path / "other.json"
        other.write_text(
            json.dumps({"default": {"access_key": "other-ak"}}), encoding="utf-8"
        )
        monkeypatch.setenv("OSC_CONFIG_FILE", str(other))

        p, exp = load_ok(path=cfg)
        assert p.fields.access_key == "file-ak"
        assert exp.file == cfg

    def test_osc_config_file_selects_path(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(
            tmp_path, {"default": {"access_key": "file-ak", "secret_key": "file-sk"}}
        )
        monkeypatch.setenv("OSC_CONFIG_FILE", cfg)

        p, exp = load_ok()
        assert p.fields.access_key == "file-ak"
        assert exp.file == cfg

    def test_missing_default_path_is_ok(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        home = tmp_path / "home"
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("USERPROFILE", str(home))
        seen = []

        def read(path):
            seen.append(path)
            raise FileNotFoundError(path)

        p, exp = load_ok(read_file=read)
        assert seen == [home / ".osc" / "config.json"]
        assert not p.fields.access_key
        assert exp.file is None
        assert p.fields.protocol == "https"
        assert p.fields.region == "eu-west-2"

    def test_explicit_missing_path_is_error(self, monkeypatch):
        clear_profile_env(monkeypatch)
        with pytest.raises(FileNotFoundError):
            load_profile(path="/does/not/exist.json", read_file=missing_file)

    def test_osc_config_file_missing_path_is_error(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        monkeypatch.setenv("OSC_CONFIG_FILE", str(tmp_path / "missing.json"))
        with pytest.raises(FileNotFoundError):
            load_profile()

    def test_explicit_empty_path_is_error(self, monkeypatch):
        clear_profile_env(monkeypatch)
        with pytest.raises(ValueError):
            load_profile(path="")

    def test_invalid_config_content_is_error(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(tmp_path, {"default": {"access_key": "file-ak"}})
        with pytest.raises(ValueError):
            load_profile(
                path=cfg,
                read_file=lambda _path: '{"default": {"nope": true}}',
            )


class TestLoadProfileSelection:
    def cfg(self, tmp_path):
        return write_config(
            tmp_path,
            {
                "default": {"access_key": "def-ak", "secret_key": "def-sk"},
                "foo": {"access_key": "foo-ak", "secret_key": "foo-sk"},
                "bar": {
                    "access_key": "bar-ak",
                    "secret_key": "bar-sk",
                    "default": True,
                },
            },
        )

    def test_tool_profile_name_wins(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        monkeypatch.setenv("OSC_PROFILE", "bar")

        p, _ = load_ok(name="foo", path=cfg)
        assert p.name == "foo"
        assert p.default is False
        assert p.fields.access_key == "foo-ak"

    def test_osc_profile_selects_name(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        monkeypatch.setenv("OSC_PROFILE", "foo")

        p, _ = load_ok(path=cfg)
        assert p.name == "foo"
        assert p.fields.access_key == "foo-ak"

    def test_marked_default_is_selected(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)

        p, _ = load_ok(path=cfg)
        assert p.name == "bar"
        assert p.default is True
        assert p.fields.access_key == "bar-ak"

    def test_named_default_is_fallback(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        only = write_config(
            tmp_path,
            {
                "default": {"access_key": "def-ak", "secret_key": "def-sk"},
                "foo": {"access_key": "foo-ak", "secret_key": "foo-sk"},
            },
        )

        p, _ = load_ok(path=only)
        assert p.name == "default"
        assert p.default is True
        assert p.fields.access_key == "def-ak"

    def test_multiple_marked_defaults_is_error(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        bad = write_config(tmp_path, {"a": {"default": True}, "b": {"default": True}})
        with pytest.raises(ValueError):
            load_profile(path=bad)

    def test_explicit_missing_profile_is_error(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        with pytest.raises(ProfileNotFoundError):
            load_profile(name="missing", path=cfg)

    def test_explicit_profile_missing_with_no_file_is_error(self, monkeypatch):
        clear_profile_env(monkeypatch)
        with pytest.raises(ProfileNotFoundError):
            load_profile(name="foo", read_file=missing_file)

    def test_empty_profile_name_is_invalid(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        with pytest.raises(ProfileNotFoundError):
            load_profile(name="", path=cfg)

    def test_empty_osc_profile_is_invalid(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        monkeypatch.setenv("OSC_PROFILE", "")
        with pytest.raises(ProfileNotFoundError):
            load_profile(path=cfg)


class TestLoadPrecedence:
    def cfg(self, tmp_path):
        return write_config(
            tmp_path,
            {
                "default": {
                    "access_key": "file-ak",
                    "secret_key": "file-sk",
                    "region": "file-region",
                    "protocol": "http",
                }
            },
        )

    def test_tool_env_profile_default(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        monkeypatch.setenv("OSC_ACCESS_KEY", "env-ak")
        monkeypatch.setenv("OSC_SECRET_KEY", "env-sk")
        monkeypatch.setenv("OSC_PROTOCOL", "https")

        p, exp = load_ok(
            overrides=Fields(region="tool-region"), read_file=reader_of(cfg)
        )
        assert p.fields.region == "tool-region"
        assert exp.sources["region"] == "tool"
        assert p.fields.access_key == "env-ak"
        assert exp.sources["access_key"] == "environment"
        assert p.fields.protocol == "https"
        assert exp.sources["protocol"] == "environment"

    def test_without_explicit_env_beats_profile(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        monkeypatch.setenv("OSC_ACCESS_KEY", "env-ak")
        monkeypatch.setenv("OSC_SECRET_KEY", "env-sk")

        p, exp = load_ok(read_file=reader_of(cfg))
        assert p.fields.access_key == "env-ak"
        assert p.fields.region == "file-region"
        assert exp.sources["region"] == "profile:default"

    def test_with_explicit_profile_profile_beats_env(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        monkeypatch.setenv("OSC_ACCESS_KEY", "env-ak")
        monkeypatch.setenv("OSC_SECRET_KEY", "env-sk")
        monkeypatch.setenv("OSC_REGION", "env-region")

        p, exp = load_ok(name="default", path=cfg)
        assert p.fields.access_key == "file-ak"
        assert exp.sources["access_key"] == "profile:default"
        assert p.fields.region == "file-region"

    def test_with_explicit_file_path_profile_beats_env(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        monkeypatch.setenv("OSC_ACCESS_KEY", "env-ak")
        monkeypatch.setenv("OSC_SECRET_KEY", "env-sk")

        p, exp = load_ok(path=cfg)
        assert p.fields.access_key == "file-ak"
        assert exp.sources["access_key"] == "profile:default"

    def test_with_osc_config_file_profile_beats_env(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        monkeypatch.setenv("OSC_CONFIG_FILE", cfg)
        monkeypatch.setenv("OSC_ACCESS_KEY", "env-ak")
        monkeypatch.setenv("OSC_SECRET_KEY", "env-sk")

        p, _ = load_ok()
        assert p.fields.access_key == "file-ak"

    def test_tool_overrides_always_win(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = self.cfg(tmp_path)
        monkeypatch.setenv("OSC_ACCESS_KEY", "env-ak")
        monkeypatch.setenv("OSC_SECRET_KEY", "env-sk")

        p, exp = load_ok(
            path=cfg,
            overrides=Fields(access_key="tool-ak", secret_key="tool-sk"),
        )
        assert p.fields.access_key == "tool-ak"
        assert exp.sources["access_key"] == "tool"

    def test_built_in_defaults_apply_last(self, monkeypatch):
        clear_profile_env(monkeypatch)
        p, exp = load_ok(read_file=missing_file)
        assert p.fields.region == "eu-west-2"
        assert p.fields.protocol == "https"
        assert exp.sources["region"] == "default"
        assert exp.sources["protocol"] == "default"


class TestLoadAtomicPairs:
    def test_incomplete_aksk_from_env_is_error(self, monkeypatch):
        clear_profile_env(monkeypatch)
        monkeypatch.setenv("OSC_ACCESS_KEY", "only-ak")
        with pytest.raises(MergeError) as exc_info:
            load_profile(read_file=missing_file)
        assert "aksk" in str(exc_info.value)

    def test_incomplete_aksk_from_tool_is_error(self, monkeypatch):
        clear_profile_env(monkeypatch)
        with pytest.raises(MergeError) as exc_info:
            load_profile(
                overrides=Fields(access_key="only-ak"),
                read_file=missing_file,
            )
        assert "aksk" in str(exc_info.value)

    def test_incomplete_pair_from_profile_is_error(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(tmp_path, {"default": {"access_key": "only-ak"}})
        with pytest.raises(MergeError):
            load_profile(path=cfg)

    def test_complete_pair_from_one_source_is_ok(self, monkeypatch):
        clear_profile_env(monkeypatch)
        monkeypatch.setenv("OSC_ACCESS_KEY", "ak")
        monkeypatch.setenv("OSC_SECRET_KEY", "sk")
        p, _ = load_ok(read_file=missing_file)
        assert p.fields.access_key == "ak"
        assert p.fields.secret_key == "sk"

    def test_login_password_pair_is_atomic(self, monkeypatch):
        clear_profile_env(monkeypatch)
        monkeypatch.setenv("OSC_LOGIN", "user")
        with pytest.raises(MergeError) as exc_info:
            load_profile(read_file=missing_file)
        assert "basicauth" in str(exc_info.value)

    def test_x509_path_pair_is_atomic(self, monkeypatch):
        clear_profile_env(monkeypatch)
        monkeypatch.setenv("OSC_X509_CLIENT_CERT", "/tmp/cert")
        with pytest.raises(MergeError) as exc_info:
            load_profile(read_file=missing_file)
        assert "x509keypair" in str(exc_info.value)


class TestLoadEnvAndEndpoints:
    def test_env_loads_standard_fields(self, monkeypatch):
        clear_profile_env(monkeypatch)
        monkeypatch.setenv("OSC_ACCESS_KEY", "ak")
        monkeypatch.setenv("OSC_SECRET_KEY", "sk")
        monkeypatch.setenv("OSC_REGION", "us-east-2")
        monkeypatch.setenv("OSC_PROTOCOL", "http")
        monkeypatch.setenv("OSC_ENDPOINT_API", "https://api.example")
        monkeypatch.setenv("OSC_ENDPOINT_FCU", "https://fcu.example")
        monkeypatch.setenv("OSC_TLS_SKIP_VERIFY", "true")
        monkeypatch.setenv("OSC_IAM_V2_SERVICES", "oos,oks")
        monkeypatch.setenv("OSC_ENDPOINT_DIRECTLINK", "https://dl.example")

        p, _ = load_ok(read_file=missing_file)
        assert p.fields.access_key == "ak"
        assert p.fields.region == "us-east-2"
        assert p.fields.protocol == "http"
        assert p.fields.endpoints["api"] == "https://api.example"
        assert p.fields.endpoints["fcu"] == "https://fcu.example"
        assert p.fields.endpoints["direct_link"] == "https://dl.example"
        assert p.fields.tls_skip_verify is True
        assert p.fields.iam_v2_services == ["oos", "oks"]

    def test_endpoints_merge_field_by_field(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(
            tmp_path,
            {
                "default": {
                    "endpoints": {
                        "api": "https://file-api",
                        "fcu": "https://file-fcu",
                    }
                }
            },
        )
        monkeypatch.setenv("OSC_CONFIG_FILE", cfg)
        monkeypatch.setenv("OSC_ENDPOINT_API", "https://env-api")

        p, _ = load_ok()
        assert p.fields.endpoints["api"] == "https://file-api"
        assert p.fields.endpoints["fcu"] == "https://file-fcu"

    def test_endpoints_env_beats_profile_without_explicit(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(
            tmp_path,
            {
                "default": {
                    "endpoints": {
                        "api": "https://file-api",
                        "fcu": "https://file-fcu",
                    }
                }
            },
        )
        monkeypatch.setenv("OSC_ENDPOINT_API", "https://env-api")
        monkeypatch.setenv("OSC_ENDPOINT_FCU", "")

        p, exp = load_ok(read_file=reader_of(cfg))
        assert p.fields.endpoints["api"] == "https://env-api"
        assert p.fields.endpoints["fcu"] == "https://file-fcu"
        assert exp.sources["endpoints.api"] == "environment"
        assert exp.sources["endpoints.fcu"] == "profile:default"

    def test_empty_iam_v2_services_is_unset(self, monkeypatch):
        clear_profile_env(monkeypatch)
        monkeypatch.setenv("OSC_IAM_V2_SERVICES", "")
        p, _ = load_ok(read_file=missing_file)
        assert not p.fields.iam_v2_services


class TestLoadTLSSkipVerify:
    @pytest.mark.parametrize(
        "value,want,want_source",
        [
            (None, True, "profile:default"),
            ("YeS", True, "environment"),
            ("", False, "environment"),
            ("false", False, "environment"),
            ("maybe", False, "environment"),
            ("1", False, "environment"),
            ("yeſ", False, "environment"),
        ],
        ids=[
            "unset-uses-profile",
            "yes-enables-case-insensitively",
            "empty-disables",
            "false-disables",
            "unknown-disables",
            "numeric-disables",
            "non-ascii-lookalike-disables",
        ],
    )
    def test_tls_skip_verify(self, value, want, want_source, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(tmp_path, {"default": {"tls_skip_verify": True}})
        if value is not None:
            monkeypatch.setenv("OSC_TLS_SKIP_VERIFY", value)

        p, exp = load_ok(read_file=reader_of(cfg))
        assert p.fields.tls_skip_verify is want
        assert exp.sources["tls_skip_verify"] == want_source


class TestLoadNoCredentialsOk:
    def test_no_credentials_ok(self, monkeypatch):
        clear_profile_env(monkeypatch)
        p, _ = load_ok(read_file=missing_file)
        assert not p.fields.access_key
        assert not p.fields.secret_key


class TestDefaultRegionResolver:
    @pytest.mark.parametrize(
        "env,make_kwargs,want",
        [
            (
                "",
                lambda _cfg: {
                    "read_file": missing_file,
                    "overrides": Fields(region="tool-region"),
                },
                "tool-region",
            ),
            ("env-region", lambda _cfg: {"read_file": missing_file}, "env-region"),
            ("", lambda cfg: {"path": cfg}, "file-region"),
        ],
        ids=["override", "environment", "file"],
    )
    def test_skips_resolver(self, env, make_kwargs, want, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(tmp_path, {"default": {"region": "file-region"}})
        monkeypatch.setenv("OSC_REGION", env)

        def resolve():
            raise AssertionError("should not query metadata")

        p, _ = load_ok(default_region=resolve, **make_kwargs(cfg))
        assert p.fields.region == want

    def test_resolver_supplies_endpoint_region(self, monkeypatch):
        clear_profile_env(monkeypatch)
        calls = []

        def resolve():
            calls.append(1)
            return "vm-region"

        p, exp = load_ok(default_region=resolve, read_file=missing_file)
        assert calls == [1]
        assert p.fields.region == "vm-region"
        assert (
            p.fields.endpoints["api"] == "https://api.vm-region.outscale.com/api/v1"
        )
        assert exp.sources["region"] == "default"

    def test_resolver_error_reaches_caller(self, monkeypatch):
        clear_profile_env(monkeypatch)
        sentinel = RuntimeError("metadata unavailable")

        def resolve():
            raise sentinel

        with pytest.raises(MergeError) as exc_info:
            load_profile(default_region=resolve, read_file=missing_file)
        assert chain_has(exc_info.value, sentinel)


class TestLoadProfileCompat:
    def test_loads_named_profile(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(
            tmp_path,
            {
                "default": {"access_key": "def-ak", "secret_key": "def-sk"},
                "foo": {"access_key": "foo-ak", "secret_key": "foo-sk"},
            },
        )
        p = load_profile("foo", cfg)
        assert p.name == "foo"
        assert p.fields.access_key == "foo-ak"

    def test_omitted_name_uses_default_selection(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        cfg = write_config(
            tmp_path,
            {
                "default": {"access_key": "def-ak", "secret_key": "def-sk"},
                "foo": {"access_key": "foo-ak", "secret_key": "foo-sk"},
            },
        )
        p = load_profile(path=cfg)
        assert p.fields.access_key == "def-ak"


class TestLoadProfileErrors:
    def test_explicit_config_file_is_missing(self, tmp_path, monkeypatch):
        clear_profile_env(monkeypatch)
        with pytest.raises(FileNotFoundError):
            load_profile(path=str(tmp_path / "missing.json"))


class TestLayerSources:
    def test_env_layer_source_name(self):
        assert layer_from_env().source == "environment"

    def test_computed_defaults_source_name(self):
        layer = layer_from_computed_defaults(
            Fields(protocol="https", region="eu-west-2")
        )
        assert layer.source == "default (computed)"
        endpoints = layer.getters["endpoints"]()
        assert endpoints["oks"] == "https://api.eu-west-2.oks.outscale.com/api/v2"
        assert endpoints["lbu"] == "https://lbu.eu-west-2.outscale.com"


class TestFieldsRepr:
    def test_repr_masks_secrets(self):
        f = Fields(access_key="ak", secret_key="sk", password="pw", region="r")
        text = repr(f)
        assert "'sk'" not in text and "'pw'" not in text
        assert "'ak'" in text and "'r'" in text

    def test_profile_repr_masks_secrets(self):
        p = Profile(name="p", fields=Fields(secret_key="sk"))
        assert "'sk'" not in repr(p)
