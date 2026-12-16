import json
import os
import shutil
from collections.abc import Callable
from os import PathLike
from pathlib import Path
from typing import Any

from osc_sdk_python.profile.profile import Profile

DEFAULT_PROFILE = "default"
CONFIG_FILE_ENV_NAME = "OSC_CONFIG_FILE"
PROFILE_NAME_ENV_NAME = "OSC_PROFILE"


class ProfileNotFoundError(ValueError):
    """The requested profile is absent from the config file."""


def _choose(explicit: str | PathLike | None, name: str) -> str | PathLike | None:
    if explicit is not None:
        return explicit
    return os.environ.get(name)


def _default_config_path() -> Path:
    return Path.home() / ".osc" / "config.json"


def _read_text(path: str | PathLike) -> str:
    return Path(path).read_text(encoding="utf-8")


class ConfigFile:
    def __init__(
        self,
        path: str | PathLike | None = None,
        read_file: Callable[[PathLike], str] | None = None,
    ):
        self.path: Path | None = None
        self.raw_profiles: dict[str, Any] = {}
        self.marked_default: str = ""
        self.has_marked_default: bool = False

        path = os.fspath(path) if path is not None else None
        file_path = _choose(path, CONFIG_FILE_ENV_NAME)
        self.explicit_file = file_path is not None
        if file_path == "":
            raise ValueError("config path is explicitly empty")
        if file_path is None:
            file_path = _default_config_path()
        else:
            file_path = Path(file_path)

        read = read_file if read_file is not None else _read_text
        try:
            data = read(file_path)
        except FileNotFoundError:
            if self.explicit_file:
                raise FileNotFoundError(f"Config file not found: {file_path}")
            data = None

        if data is not None:
            self.path = file_path
            try:
                self.raw_profiles = json.loads(data)
            except json.JSONDecodeError as e:
                raise ValueError(f"Invalid JSON in config file {file_path}: {e}")
            if not isinstance(self.raw_profiles, dict):
                raise ValueError(f"Config file {file_path} must contain a JSON object")

        for key, value in self.raw_profiles.items():
            if value is None:
                continue
            if not isinstance(value, dict):
                raise TypeError(
                    f"Invalid default marker for profile '{key}' in {file_path}"
                )
            if not value.get("default", False):
                continue
            if self.has_marked_default:
                raise ValueError(f"Multiple profiles marked as default in {file_path}")
            self.marked_default, self.has_marked_default = key, True

    def default_name(self) -> str:
        return self.marked_default if self.has_marked_default else DEFAULT_PROFILE

    def get_profile(self, profile_name: str) -> Profile:
        if profile_name not in self.raw_profiles:
            raise ProfileNotFoundError(
                f"Profile '{profile_name}' not found in {self.path}"
            )
        raw = self.raw_profiles[profile_name]
        try:
            p = Profile.from_dict(raw or {}, name=profile_name)
        except (TypeError, ValueError) as e:
            raise type(e)(f'decode profile "{profile_name}": {e}') from e
        p.default = profile_name == self.default_name()
        return p

    @property
    def default_profile(self) -> Profile:
        return self.get_profile(self.default_name())

    def list_profiles(self) -> list[Profile]:
        keys = sorted(self.raw_profiles.keys())
        return [self.get_profile(key) for key in keys]

    def add_profile(self, profile: Profile):
        fields = profile.to_dict()

        if (
            profile.default
            and self.has_marked_default
            and self.marked_default != profile.name
        ):
            previous = self.get_profile(self.marked_default)
            previous.default = False
            self.raw_profiles[self.marked_default] = previous.to_dict()

        self.raw_profiles[profile.name] = fields
        if profile.default:
            self.has_marked_default, self.marked_default = True, profile.name
        elif profile.name == self.marked_default:
            self.marked_default, self.has_marked_default = "", False

    def remove_profile(self, name: str) -> None:
        if name not in self.raw_profiles:
            raise ProfileNotFoundError(f"Profile '{name}' not found in {self.path}")
        del self.raw_profiles[name]
        if name == self.marked_default:
            self.marked_default, self.has_marked_default = "", False

    def save(self):
        if self.path is None:
            self.path = _default_config_path()
        os.makedirs(self.path.parent, exist_ok=True)

        tmp_file = self.path.with_suffix(".tmp")
        with open(tmp_file, "w") as f:
            json.dump(self.raw_profiles, f, indent=4)

        bkp_file = self.path.with_suffix(".bak")
        if self.path.exists():
            shutil.copyfile(self.path, bkp_file)

        tmp_file.rename(self.path)

    def set_default(self, name: str):
        p = self.get_profile(name)
        p.default = True
        self.add_profile(p)
