import os
from collections.abc import Callable
from dataclasses import dataclass, field
from os import PathLike

from osc_sdk_python.profile.file import (
    PROFILE_NAME_ENV_NAME,
    ConfigFile,
    ProfileNotFoundError,
)
from osc_sdk_python.profile.merge import Layer, _merge
from osc_sdk_python.profile.profile import Fields, Profile

DEFAULT_REGION = "eu-west-2"

_ENDPOINT_ENV_VARS = {
    "api": "OSC_ENDPOINT_API",
    "oks": "OSC_ENDPOINT_OKS",
    "fcu": "OSC_ENDPOINT_FCU",
    "lbu": "OSC_ENDPOINT_LBU",
    "oos": "OSC_ENDPOINT_OOS",
    "eim": "OSC_ENDPOINT_EIM",
    "direct_link": "OSC_ENDPOINT_DIRECTLINK",
}


@dataclass(kw_only=True)
class Explanation:
    """Where each resolved field came from, and which file was read.

    Filled by :func:`load_profile` when passed as ``explanation=``.
    """

    sources: dict[str, str] = field(default_factory=dict)
    file: str | None = None


def load_profile(
    name: str | None = None,
    path: str | PathLike | None = None,
    *,
    overrides: Fields | None = None,
    default_region: Callable[[], str] | None = None,
    read_file: Callable[[PathLike], str] | None = None,
    explanation: Explanation | None = None,
) -> Profile:
    """Load a profile.

    ``name`` selects the config file entry: ``None`` means ``OSC_PROFILE``
    if set, else the file's default entry; ``""`` is explicitly empty and
    an error. ``path`` selects the config file: ``None`` means
    ``OSC_CONFIG_FILE`` if set, else ``~/.osc/config.json``; ``""`` is
    explicitly empty and an error.

    ``overrides`` wins over every other layer. ``default_region`` resolves
    the region when it is still unset after all other layers; it runs at
    most once. ``read_file`` maps a config file path to its content and
    raises ``FileNotFoundError`` when absent (defaults to the real
    filesystem). ``explanation`` receives the per-field sources and the
    file read.
    """
    try:
        cf = ConfigFile(path=path, read_file=read_file)
    except FileNotFoundError as e:
        raise FileNotFoundError(f"could not load config file: {e}") from e
    except (OSError, TypeError, ValueError) as e:
        raise ValueError(f"could not load config file: {e}") from e

    profile_name, explicit_profile = _choose(name, PROFILE_NAME_ENV_NAME)
    if explicit_profile and profile_name == "":
        raise ProfileNotFoundError(
            "profile name cannot be empty when explicitly specified"
        )
    if not explicit_profile:
        profile_name = cf.default_name()

    if overrides is None:
        overrides = Fields()
    saved = Profile(name=profile_name)
    file_layer = Layer(source=f"profile:{profile_name}", getters={})
    try:
        saved = cf.get_profile(profile_name)
        file_layer = Layer.from_fields(f"profile:{profile_name}", saved.fields)
    except (TypeError, ValueError) as e:
        if (
            cf.explicit_file
            or explicit_profile
            or not isinstance(e, ProfileNotFoundError)
        ):
            raise type(e)(f'loading profile "{profile_name}": {e}') from e

    sources: dict[str, str] | None = {} if explanation is not None else None
    r = Profile(name=profile_name, default=saved.default, fields=Fields())
    layers = [
        Layer.from_fields("tool", overrides),
        layer_from_env(),
        file_layer,
        _default_layer(default_region),
    ]
    if cf.explicit_file or explicit_profile:
        layers[1], layers[2] = layers[2], layers[1]
    _merge(r.fields, sources, *layers)
    _merge(r.fields, sources, layer_from_computed_defaults(r.fields))

    if explanation is not None:
        explanation.sources = sources or {}
        explanation.file = str(cf.path) if cf.path else None
    return r


def layer_from_env() -> Layer:
    """The OSC_* environment (Go ``layerFromEnv``)."""

    def getenv(name: str) -> Callable[[], str | None]:
        return lambda: os.environ.get(name)

    def tls_skip_verify() -> bool | None:
        if "OSC_TLS_SKIP_VERIFY" not in os.environ:
            return None
        value = os.environ["OSC_TLS_SKIP_VERIFY"]
        folded = value.casefold()
        return folded == "true" or (len(value.encode("utf-8")) == 3 and folded == "yes")

    def endpoints() -> dict[str, str]:
        out = {}
        for service, env_name in _ENDPOINT_ENV_VARS.items():
            value = os.environ.get(env_name)
            if value:
                out[service] = value
        return out

    def iam_v2_services() -> list[str] | None:
        value = os.environ.get("OSC_IAM_V2_SERVICES")
        return value.split(",") if value else None

    return Layer(
        source="environment",
        getters={
            "access_key": getenv("OSC_ACCESS_KEY"),
            "secret_key": getenv("OSC_SECRET_KEY"),
            "access_key_v2": getenv("OSC_ACCESS_KEY_V2"),
            "secret_key_v2": getenv("OSC_SECRET_KEY_V2"),
            "x509_client_cert": getenv("OSC_X509_CLIENT_CERT"),
            "x509_client_key": getenv("OSC_X509_CLIENT_KEY"),
            "x509_client_cert_b64": getenv("OSC_X509_CLIENT_CERT_B64"),
            "x509_client_key_b64": getenv("OSC_X509_CLIENT_KEY_B64"),
            "tls_skip_verify": tls_skip_verify,
            "login": getenv("OSC_LOGIN"),
            "password": getenv("OSC_PASSWORD"),
            "protocol": getenv("OSC_PROTOCOL"),
            "region": getenv("OSC_REGION"),
            "endpoints": endpoints,
            "iam_v2_services": iam_v2_services,
        },
    )


def layer_from_computed_defaults(fields: Fields) -> Layer:
    proto, region = fields.protocol, fields.region
    endpoints = {
        "api": f"{proto}://api.{region}.outscale.com/api/v1",
        "fcu": f"{proto}://fcu.{region}.outscale.com",
        "oos": f"{proto}://oos.{region}.outscale.com",
        "lbu": f"{proto}://lbu.{region}.outscale.com",
        "eim": f"{proto}://eim.{region}.outscale.com",
        "direct_link": f"{proto}://directlink.{region}.outscale.com",
        "oks": f"{proto}://api.{region}.oks.outscale.com/api/v2",
    }
    return Layer(source="default (computed)", getters={"endpoints": lambda: endpoints})


def _default_layer(default_region: Callable[[], str] | None) -> Layer:
    def region() -> str:
        if default_region is None:
            return DEFAULT_REGION
        try:
            return default_region()
        except Exception as e:
            raise ValueError(f"resolving default region: {e}") from e

    return Layer(
        source="default",
        getters={
            "protocol": lambda: "https",
            "tls_skip_verify": lambda: False,
            "region": region,
        },
    )


def _choose(explicit: str | None, env_name: str) -> tuple[str, bool]:
    if explicit is not None:
        return explicit, True
    if env_name in os.environ:
        return os.environ[env_name], True
    return "", False
