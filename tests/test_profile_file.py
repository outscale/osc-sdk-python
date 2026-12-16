"""Port of osc-sdk-go pkg/profile/file_test.go."""

import json

import pytest

from osc_sdk_python.profile.file import (
    PROFILE_NAME_ENV_NAME,
    ConfigFile,
    ProfileNotFoundError,
)
from osc_sdk_python.profile.profile import Fields, Profile


def write_config(tmp_path, profiles: dict):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(profiles), encoding="utf-8")
    return path


def test_config_file_save_creates_file_in_existing_directory(tmp_path):
    src = write_config(
        tmp_path,
        {"foo": {"default": True, "access_key": "ak", "secret_key": "sk"}},
    )

    cf = ConfigFile(path=str(src))
    dst = tmp_path / "existing.json"
    cf.path = dst
    cf.save()

    scf = ConfigFile(path=str(dst))
    got = scf.default_profile
    assert got.name == "foo"
    assert got.fields.access_key == "ak"
    assert got.fields.secret_key == "sk"


def test_config_file_save_creates_file_in_missing_directory(tmp_path):
    src = write_config(
        tmp_path,
        {"foo": {"default": True, "access_key": "ak", "secret_key": "sk"}},
    )

    cf = ConfigFile(path=str(src))
    dst = tmp_path / "foo" / "bar" / "missing.json"
    cf.path = dst
    cf.save()

    scf = ConfigFile(path=str(dst))
    got = scf.default_profile
    assert got.name == "foo"
    assert got.fields.access_key == "ak"
    assert got.fields.secret_key == "sk"


def test_config_file_profile_management(tmp_path, monkeypatch):
    path = write_config(
        tmp_path,
        {
            "z": {"default": True, "region": "z-region"},
            "default": {"region": "fallback-region"},
        },
    )
    monkeypatch.setenv(PROFILE_NAME_ENV_NAME, "z")
    cf = ConfigFile(path=str(path))

    with pytest.raises(ProfileNotFoundError):
        cf.set_default("missing")
    cf.save()
    cf = ConfigFile(path=str(path))
    profiles = cf.list_profiles()
    assert profiles == [
        Profile(name="default", fields=Fields(region="fallback-region")),
        Profile(name="z", default=True, fields=Fields(region="z-region")),
    ]

    cf.add_profile(Profile(name="a", default=True, fields=Fields(region="a-region")))
    cf.save()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {
        "a": {"default": True, "region": "a-region"},
        "default": {"region": "fallback-region"},
        "z": {"region": "z-region"},
    }

    cf = ConfigFile(path=str(path))
    cf.set_default("z")
    p = cf.default_profile
    assert p.name == "z"
    cf.remove_profile("z")  # OSC_PROFILE does not constrain the registry.
    p = cf.default_profile
    assert p.name == "default"
    assert p.default is True


def test_config_file_list_profiles_decode_error(tmp_path):
    path = write_config(
        tmp_path,
        {
            "a": {"region": "valid"},
            "z": {"region": 123},
        },
    )
    cf = ConfigFile(path=str(path))
    with pytest.raises(ValueError, match='decode profile "z"'):
        cf.list_profiles()