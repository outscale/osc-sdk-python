import dataclasses
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any, NamedTuple

from osc_sdk_python.profile.profile import Fields, _decode_value

Getter = Callable[[], Any]


class MergeError(ValueError):
    """Base class of merge failures."""


class InvalidLayerError(MergeError):
    """A layer is malformed: unknown field name or non-callable getter."""


class GetterError(MergeError):
    """A getter raised, or returned a wrongly typed value."""

    def __init__(self, source: str, field_name: str, cause: str) -> None:
        super().__init__(f'getter for "{field_name}" from source "{source}": {cause}')
        self.source = source
        self.field_name = field_name


class IncompleteGroupError(MergeError):
    """A source filled only part of an atomic group."""

    def __init__(self, group: str, source: str) -> None:
        super().__init__(
            f'group fields {group} are not fully satisfied by source "{source}"'
        )
        self.group = group
        self.source = source


@dataclass(kw_only=True)
class Layer:
    source: str
    getters: Mapping[str, Getter]

    def __post_init__(self) -> None:
        known = {f.name for f in dataclasses.fields(Fields)}
        for name, getter in self.getters.items():
            if name not in known:
                raise InvalidLayerError(
                    f'unknown field "{name}" in source "{self.source}"'
                )
            if not callable(getter):
                raise InvalidLayerError(
                    f'getter for "{name}" in source "{self.source}" is not callable'
                )

    @classmethod
    def from_fields(cls, source: str, fields: Fields) -> "Layer":
        """Immediate values, read at call time."""
        getters = {
            f.name: partial(getattr, fields, f.name) for f in dataclasses.fields(Fields)
        }
        return cls(source=source, getters=getters)


class _GroupPlan(NamedTuple):
    group: str
    names: tuple[str, ...]


def _plan_for() -> tuple[_GroupPlan, ...]:
    """Merge groups of :class:`Fields`, in declaration order."""
    groups: dict[str, list[str]] = {}
    for f in dataclasses.fields(Fields):
        groups.setdefault(f.metadata.get("mergegroup") or f.name, []).append(f.name)
    return tuple(_GroupPlan(group, tuple(names)) for group, names in groups.items())


def _is_set(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return True
    if isinstance(value, (str, list, dict)):
        return len(value) > 0
    return True


def _merge(out: Fields, sources: dict[str, str] | None, *layers: Layer) -> None:
    """Merge layers into out; fields already set in out win.

    Atomic: on any error, out and sources are left untouched. Error messages
    name fields, groups and sources, never the values themselves (a wrapped
    getter error keeps its own message).
    """
    if out is None:
        raise MergeError("target must be a non-nil Fields")

    work = _snapshot(out)
    staged: dict[str, str] = {}
    for plan in _plan_for():
        name = plan.names[0]
        if len(plan.names) == 1 and isinstance(getattr(work, name), dict):
            _pick_map(work, staged, plan, layers)
            continue
        values = _pick(work, staged, plan, layers)
        if not values:
            continue
        for field_name, value in values.items():
            setattr(work, field_name, value)

    for f in dataclasses.fields(Fields):
        setattr(out, f.name, getattr(work, f.name))
    if sources is not None:
        sources.update(staged)


def _snapshot(fields: Fields) -> Fields:
    values: dict[str, Any] = {}
    for f in dataclasses.fields(Fields):
        value = getattr(fields, f.name)
        if isinstance(value, dict):
            value = dict(value)
        elif isinstance(value, list):
            value = list(value)
        values[f.name] = value
    return Fields(**values)


def _call_getter(layer: Layer, name: str) -> Any:
    getter = layer.getters.get(name)
    if getter is None:
        return None  # source is silent on this field
    try:
        value = getter()
    except Exception as e:
        raise GetterError(layer.source, name, f"{type(e).__name__}: {e}") from e
    if value is None:
        return None
    try:
        return _decode_value(name, value)
    except ValueError as e:
        raise GetterError(layer.source, name, str(e)) from e


def _pick(
    out: Fields,
    sources: dict[str, str],
    plan: _GroupPlan,
    layers: Sequence[Layer],
) -> dict[str, Any] | None:
    missing = [name for name in plan.names if not _is_set(getattr(out, name))]
    if not missing:
        return None  # out already wins this group

    for layer in layers:
        values: dict[str, Any] = {}
        for name in missing:
            value = _call_getter(layer, name)
            if _is_set(value):
                values[name] = value
        if not values:
            continue  # source has nothing for this group
        if len(values) != len(missing):
            raise IncompleteGroupError(plan.group, layer.source)
        for name in missing:
            sources[name] = layer.source
        return values
    return None


def _pick_map(
    out: Fields,
    sources: dict[str, str],
    plan: _GroupPlan,
    layers: Sequence[Layer],
) -> None:
    name = plan.names[0]
    dst = getattr(out, name)
    for layer in layers:
        entries = _call_getter(layer, name)
        if not entries:
            continue
        for key, value in entries.items():
            if key in dst and _is_set(dst[key]):
                continue  # out wins per key
            if not _is_set(value):
                continue
            dst[key] = value
            sources[f"{name}.{key}"] = layer.source
