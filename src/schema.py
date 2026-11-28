"""金句候选输出的 JSON Schema 校验：实际执行交付的 schema 文件。

校验逻辑由 schema/quotes.schema.json 驱动（M12）：validate_output()
每次读入该文件并按其约束逐项执行——type、required、properties、
additionalProperties、minLength/maxLength、minimum、enum、const、
minItems/maxItems、items。改 schema 文件即改校验行为，无须改代码。

旧的手写校验器已删除，不再作为校验依据。本模块保留的 MIN/MAX 等
常量只供抽取器做过滤与截断，不参与校验；校验唯一依据是 schema 文件。
本实现只用 Python 标准库，零第三方依赖。
"""

from __future__ import annotations

import json
from pathlib import Path

from .prompt_loader import PROMPT_VERSION

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "quotes.schema.json"

MIN_QUOTES = 5
MAX_QUOTES = 10
MIN_TEXT_LEN = 12
MAX_TEXT_LEN = 40
MAX_REASON_LEN = 30
ALLOWED_ROLES = ("host", "guest")
ALLOWED_THEMES = ("观点", "经历", "方法", "反思")
QUOTE_KEYS = ("text", "seq", "speaker_role", "theme", "reason")


def load_schema(schema_path: str | Path | None = None) -> dict:
    """读入 schema 文件原文并解析；默认读交付的 schema/quotes.schema.json。"""
    path = Path(schema_path) if schema_path is not None else SCHEMA_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def _type_matches(value: object, expected: str) -> bool:
    """JSON Schema 类型判定（bool 不是 integer）。"""
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (isinstance(value, (int, float)) and not isinstance(value, bool))
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def _validate(value: object, schema: dict, path: str, problems: list[str]) -> None:
    """按一份 schema 节点校验一个值；问题追加进 problems。"""
    if not isinstance(schema, dict):
        return
    expected_type = schema.get("type")
    if expected_type is not None:
        types = (expected_type,) if isinstance(expected_type, str) else tuple(expected_type)
        if not any(_type_matches(value, t) for t in types):
            problems.append(
                "%s: type must be %s, got %s"
                % (path or "$", "/".join(types), type(value).__name__)
            )
            return
    if "const" in schema and value != schema["const"]:
        problems.append(
            "%s: must be %r, got %r" % (path or "$", schema["const"], value)
        )
    if "enum" in schema and value not in schema["enum"]:
        problems.append(
            "%s: must be one of %s, got %r" % (path or "$", schema["enum"], value)
        )
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            problems.append(
                "%s: length must be >= %d, got %d"
                % (path or "$", schema["minLength"], len(value))
            )
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            problems.append(
                "%s: length must be <= %d, got %d"
                % (path or "$", schema["maxLength"], len(value))
            )
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            problems.append(
                "%s: must be >= %s, got %s" % (path or "$", schema["minimum"], value)
            )
        if "maximum" in schema and value > schema["maximum"]:
            problems.append(
                "%s: must be <= %s, got %s" % (path or "$", schema["maximum"], value)
            )
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                problems.append("%s: missing required field %r" % (path or "$", key))
        properties = schema.get("properties", {})
        for key, subschema in properties.items():
            if key in value:
                _validate(value[key], subschema, "%s.%s" % (path, key) if path else key, problems)
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    problems.append(
                        "%s: additional property %r is not allowed"
                        % (path or "$", key)
                    )
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            problems.append(
                "%s: must have >= %d items, got %d"
                % (path or "$", schema["minItems"], len(value))
            )
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            problems.append(
                "%s: must have <= %d items, got %d"
                % (path or "$", schema["maxItems"], len(value))
            )
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                _validate(item, item_schema, "%s[%d]" % (path, index), problems)


def validate_output(output: dict, schema_path: str | Path | None = None) -> list[str]:
    """按 schema 文件校验抽取输出；返回问题列表（空为通过）。

    schema_path 为空时读交付的 schema/quotes.schema.json；传入其他路径
    即按那份 schema 文件校验，供测试证明校验由 schema 文件驱动。
    """
    schema = load_schema(schema_path)
    problems: list[str] = []
    _validate(output, schema, "", problems)
    return problems
