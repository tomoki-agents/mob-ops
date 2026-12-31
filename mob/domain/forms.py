"""The fixed forms that agents fill in. Anything that does not fit its form is refused."""
SHORT = {"type": "string", "maxLength": 200}


def form(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


class OutOfScope(Exception):
    """An agent's answer did not fit its form. It is blocked, not retried."""


def fit(value, shape, where="answer"):
    """Check an answer against its form. The model server enforces it too; this does not rely on that."""
    kind = shape["type"]
    right = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict}[kind]
    if type(value) is not right:
        raise OutOfScope(f"{where} is not {kind}")
    if "enum" in shape and value not in shape["enum"]:
        raise OutOfScope(f"{where} is not an allowed choice")
    if kind == "string" and len(value) > shape.get("maxLength", len(value)):
        raise OutOfScope(f"{where} is too long")
    if kind == "array":
        if len(value) > shape.get("maxItems", len(value)):
            raise OutOfScope(f"{where} has too many items")
        for item in value:
            fit(item, shape["items"], where)
    if kind == "object":
        if set(value) != set(shape["properties"]):
            raise OutOfScope(f"{where} has missing or extra fields")
        for name, item in value.items():
            fit(item, shape["properties"][name], name)
