import keyword
import logging
import re
from typing import Any

from .ir import Field, Model, Operation

logger = logging.getLogger("osc_sdk_python.codegen")


def snake_case(value: str) -> str:
    value = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", value)
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value)
    name = re.sub(r"\W+", "_", value).strip("_").lower()
    if not name:
        name = "value"
    if name[0].isdigit():
        name = "_" + name
    if keyword.iskeyword(name):
        name += "_"
    return name


def class_name(value: str) -> str:
    name = re.sub(r"\W+", "_", value).strip("_")
    if not name:
        return "Generated"
    if name[0].isdigit():
        name = "_" + name
    return name


def schema_type(
    schema: dict[str, Any],
    ref_resolver=class_name,
    context: str | None = None,
) -> str:
    if schema.get("type") == "null":
        return "None"

    if schema.get("nullable"):
        return (
            schema_type(
                {k: v for k, v in schema.items() if k != "nullable"},
                ref_resolver,
                context,
            )
            + " | None"
        )

    if "$ref" in schema:
        return ref_resolver(ref_name(schema["$ref"]))

    enum_values = schema.get("enum")
    if enum_values:
        return "Literal[" + ", ".join(repr(value) for value in enum_values) + "]"

    for composed in ("allOf", "oneOf", "anyOf"):
        options = schema.get(composed)
        if not options:
            continue
        if len(options) == 1:
            return schema_type(options[0], ref_resolver, context)
        if composed in {"oneOf", "anyOf"}:
            option_types = [
                schema_type(option, ref_resolver, context) for option in options
            ]
            if "Any" not in option_types:
                option_types = [
                    option_type for option_type in option_types if option_type != "None"
                ] + [
                    option_type for option_type in option_types if option_type == "None"
                ]
                if composed == "oneOf":
                    logger.warning(
                        "OpenAPI oneOf with %d schemas at %s represented as a union; "
                        "exclusivity is not enforced",
                        len(options),
                        context or "<unknown>",
                    )
                return " | ".join(dict.fromkeys(option_types))
        if composed == "allOf":
            refs = [option for option in options if "$ref" in option]
            inline_options = [option for option in options if "$ref" not in option]
            if len(refs) == 1 and all(
                not option or set(option).issubset({"description", "title"})
                for option in inline_options
            ):
                return schema_type(refs[0], ref_resolver, context)
        logger.warning(
            "OpenAPI %s with %d schemas at %s cannot be represented precisely; using Any",
            composed,
            len(options),
            context or "<unknown>",
        )
        return "Any"

    typ = schema.get("type")
    fmt = schema.get("format")
    if typ == "boolean":
        return "bool"
    if typ == "integer":
        return "int"
    if typ == "number":
        return "float"
    if typ == "string":
        if fmt in {"date-time", "datetime"}:
            return "datetime.datetime"
        return "str"
    if typ == "array":
        item_context = f"{context}[]" if context else None
        item_type = schema_type(schema.get("items", {}), ref_resolver, item_context)
        return f"list[{item_type}]"
    if typ == "object":
        additional = schema.get("additionalProperties")
        if isinstance(additional, dict):
            additional_context = f"{context}.additionalProperties" if context else None
            return f"dict[str, {schema_type(additional, ref_resolver, additional_context)}]"
        return "dict[str, Any]"
    logger.warning(
        "OpenAPI schema without a supported type at %s; using Any",
        context or "<unknown>",
    )
    return "Any"


def ref_name(ref: str) -> str:
    return ref.rsplit("/", 1)[-1]


class PathOperationAdapter:
    def __init__(self, spec: dict[str, Any], service: str):
        self.spec = spec
        self.service = service

    def operations(self, selected: set[str] | None = None) -> list[Operation]:
        operations = []
        for path, path_item in self.spec.get("paths", {}).items():
            for method in ["get", "post", "put", "patch", "delete"]:
                operation = path_item.get(method)
                if operation is None:
                    continue

                operation_id = operation.get("operationId")
                if operation_id is None:
                    continue
                if selected is not None and operation_id not in selected:
                    continue

                path_fields = []
                query_fields = []
                for parameter in path_item.get("parameters", []) + operation.get(
                    "parameters", []
                ):
                    location = parameter.get("in")
                    if location not in {"path", "query"}:
                        continue
                    name = parameter["name"]
                    field = Field(
                        name=snake_case(name),
                        alias=name,
                        annotation=schema_type(
                            parameter.get("schema", {}),
                            context=f"{operation_id}.{name}",
                        ),
                        required=parameter.get("required", False),
                    )
                    if location == "path":
                        path_fields.append(field)
                    else:
                        query_fields.append(field)

                body_schema, body_required = self._body_schema(operation)
                uses_request_as_body = False
                body_field = None
                request_fields = path_fields + query_fields
                request_model = None

                if (
                    body_schema is not None
                    and not request_fields
                    and "$ref" in body_schema
                    and self._is_action_body_operation(path, operation_id)
                ):
                    request_model = Model(class_name(ref_name(body_schema["$ref"])))
                    uses_request_as_body = True
                elif body_schema is not None:
                    body_field = Field(
                        name="body",
                        alias="body",
                        annotation=schema_type(
                            body_schema,
                            context=f"{operation_id}.requestBody",
                        ),
                        required=body_required,
                    )
                    request_fields.append(body_field)

                if request_model is None:
                    request_model = Model(f"{operation_id}Request", request_fields)
                response_model = self._response_model(operation)
                operations.append(
                    Operation(
                        operation_id=operation_id,
                        method_name=snake_case(operation_id),
                        request_model=request_model,
                        response_model=response_model,
                        http_method=method.upper(),
                        path=path,
                        path_fields=path_fields,
                        query_fields=query_fields,
                        body_field=body_field,
                        uses_request_as_body=uses_request_as_body,
                    )
                )
        return operations

    def schema_models(self) -> list[Model]:
        models = []
        schemas = self.spec.get("components", {}).get("schemas", {})
        for schema_name, schema in schemas.items():
            required_fields = set(schema.get("required", []))
            fields = []
            if "properties" not in schema and (
                schema.get("enum") or schema.get("type") not in {None, "object"}
            ):
                models.append(
                    Model(
                        class_name(schema_name),
                        alias=schema_type(schema, context=schema_name),
                    )
                )
                continue

            for property_name, property_schema in schema.get("properties", {}).items():
                fields.append(
                    Field(
                        name=snake_case(property_name),
                        alias=property_name,
                        annotation=schema_type(
                            property_schema,
                            context=f"{schema_name}.{property_name}",
                        ),
                        required=property_name in required_fields,
                    )
                )
            models.append(Model(class_name(schema_name), fields))
        return models

    def collect_models(self, operations: list[Operation]) -> dict[str, Model]:
        models: dict[str, Model] = {}
        for model in self.schema_models():
            models[model.name] = model
        for operation in operations:
            models.setdefault(operation.request_model.name, operation.request_model)
        return models

    def _body_schema(
        self, operation: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, bool]:
        request_body = operation.get("requestBody")
        if request_body is None:
            return None, False

        content = request_body.get("content", {})
        schema = content.get("application/json", {}).get("schema", {})
        return schema, request_body.get("required", False)

    def _is_action_body_operation(self, path: str, operation_id: str) -> bool:
        return path.strip("/").lower() == operation_id.lower()

    def _response_model(self, operation: dict[str, Any]) -> str:
        responses = operation.get("responses", {})
        for status in sorted(responses):
            if not str(status).startswith("2"):
                continue
            content = responses[status].get("content", {})
            schema = content.get("application/json", {}).get("schema", {})
            if "$ref" in schema:
                return class_name(ref_name(schema["$ref"]))
            if schema:
                operation_id = operation.get("operationId", "<unknown>")
                return schema_type(schema, context=f"{operation_id}.response")
        return "dict[str, Any]"
