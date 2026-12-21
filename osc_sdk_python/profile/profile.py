import dataclasses
from dataclasses import dataclass, field
from typing import Any


@dataclass(kw_only=True)
class Fields:
    """Credentials and endpoint settings of a profile."""

    access_key: str = field(default="", metadata={"mergegroup": "aksk"})
    secret_key: str = field(default="", metadata={"mergegroup": "aksk"}, repr=False)
    access_key_v2: str = field(default="", metadata={"mergegroup": "aksk_iamv2"})
    secret_key_v2: str = field(default="", metadata={"mergegroup": "aksk_iamv2"}, repr=False)
    iam_v2_services: list[str] = field(default_factory=list)
    x509_client_cert: str = field(default="", metadata={"mergegroup": "x509keypair"},)
    x509_client_key: str = field(default="", metadata={"mergegroup": "x509keypair"}, repr=False)
    x509_client_cert_b64: str = field(
        default="", metadata={"mergegroup": "x509keypairb64"}
    )
    x509_client_key_b64: str = field(
        default="", metadata={"mergegroup": "x509keypairb64"}, repr=False
    )
    tls_skip_verify: bool | None = None
    login: str = field(default="", metadata={"mergegroup": "basicauth"})
    password: str = field(default="", metadata={"mergegroup": "basicauth"}, repr=False)
    protocol: str = ""
    region: str = ""
    endpoints: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in dataclasses.fields(self):
            value = getattr(self, f.name)
            if f.name == "tls_skip_verify":
                if value is not None:
                    out[f.name] = value
            elif value:
                out[f.name] = value
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Fields":
        return cls(**_decode_fields(raw))


@dataclass(kw_only=True)
class Profile:
    """A named config file entry."""

    name: str = ""
    default: bool = False
    fields: Fields = field(default_factory=Fields)

    def to_dict(self) -> dict[str, Any]:
        out = self.fields.to_dict()
        if self.default:
            out["default"] = True
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any], name: str = "") -> "Profile":
        data = dict(raw)
        default = data.pop("default", False)
        if default is not None and not isinstance(default, bool):
            raise ValueError(
                f'invalid value for field "default": got {type(default).__name__}'
            )
        return cls(name=name, default=bool(default), fields=Fields.from_dict(data))


def _decode_value(name: str, value: Any) -> Any:
    if name == "tls_skip_verify":
        valid = isinstance(value, bool)
    elif name == "iam_v2_services":
        valid = isinstance(value, list) and all(isinstance(item, str) for item in value)
    elif name == "endpoints":
        valid = isinstance(value, dict) and all(
            isinstance(key, str) and isinstance(val, str) for key, val in value.items()
        )
    else:
        valid = isinstance(value, str)
    if not valid:
        raise ValueError(
            f'invalid value for field "{name}": got {type(value).__name__}'
        )
    return value


def _decode_fields(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate a JSON object against :class:`Fields`."""

    if not isinstance(raw, dict):
        raise TypeError(f"expected object, got {type(raw).__name__}")
    valid = {f.name for f in dataclasses.fields(Fields)}
    kwargs: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in valid:
            raise ValueError(f'unknown field "{key}"')
        if value is None:
            continue
        kwargs[key] = _decode_value(key, value)
    return kwargs
