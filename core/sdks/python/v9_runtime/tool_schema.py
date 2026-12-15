# Copyright (c) 2026 AtomGradient
"""Tool protocol validation and learning material; never selects a tool."""
import copy
import json
import math
import re


def schemas(tools):
    if not isinstance(tools, list):
        raise ValueError('Expected a tool registry list')
    seen = set()
    for tool in tools:
        if not isinstance(tool, dict) or not isinstance(tool.get('function'), dict):
            raise ValueError('Expected a function tool object')
        function = tool['function']
        name = function.get('name')
        if (tool.get('type') != 'function' or not isinstance(name, str)
                or not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9.\-]{0,127}', name) or name in seen):
            raise ValueError('Invalid or duplicate tool name')
        parameters = function.get('parameters')
        if not isinstance(parameters, dict) or parameters.get('type') != 'object':
            raise ValueError('Expected an object parameter schema')
        if len(json.dumps(tool, ensure_ascii=False, allow_nan=False).encode('utf-8')) > 65536:
            raise ValueError('Tool protocol exceeds per-tool budget')
        seen.add(name)
    return copy.deepcopy(tools)


def validate(value, schema, *, depth=0):
    """Validate the installed tool subset, including nested objects/arrays.

    No type coercion is performed for JSON calls. XML scalar text is decoded
    separately according to the declared type before entering this validator.
    """
    if depth > 12 or not isinstance(schema, dict):
        raise ValueError('Invalid or excessively nested parameter schema')
    kind = schema.get('type')
    kinds = {'object': lambda v: isinstance(v, dict), 'array': lambda v: isinstance(v, list),
             'string': lambda v: isinstance(v, str), 'integer': lambda v: type(v) is int,
             'number': lambda v: type(v) in (int, float) and math.isfinite(v),
             'boolean': lambda v: type(v) is bool, 'null': lambda v: v is None}
    if kind not in kinds or not kinds[kind](value):
        raise ValueError('Tool parameter type mismatch')
    if 'enum' in schema and not any(type(value) is type(v) and value == v for v in schema['enum']):
        raise ValueError('Tool parameter is outside enum')
    if kind == 'object':
        properties = schema.get('properties', {})
        if not isinstance(properties, dict) or set(schema.get('required', [])) - set(value):
            raise ValueError('Missing required tool parameter')
        extra = set(value) - set(properties)
        if extra and schema.get('additionalProperties', False) is False:
            raise ValueError('Unknown tool parameter')
        for key, item in value.items():
            child = properties.get(key, schema.get('additionalProperties'))
            if isinstance(child, dict): validate(item, child, depth=depth + 1)
    elif kind == 'array':
        if not schema.get('minItems', 0) <= len(value) <= schema.get('maxItems', 1024):
            raise ValueError('Tool array length outside bounds')
        if 'items' in schema:
            for item in value: validate(item, schema['items'], depth=depth + 1)
    elif kind == 'string':
        if not schema.get('minLength', 0) <= len(value) <= schema.get('maxLength', 8192) or '\0' in value:
            raise ValueError('Tool string length outside bounds')
    elif kind in ('integer', 'number'):
        if value < schema.get('minimum', -math.inf) or value > schema.get('maximum', math.inf):
            raise ValueError('Tool number outside bounds')
    return value


def protocol_events(tools):
    """Serialize each complete protocol as one indivisible semantic update.

    Parameters describe the same protocol; separate parameter-only updates can
    supersede its signature and erase its purpose from the active cognition.
    """
    events = []
    for tool in schemas(tools):
        function = tool['function']
        name = function['name']
        parameters = function['parameters']
        properties = parameters.get('properties', {})
        required = parameters.get('required', [])
        signature = ', '.join(
            key + ':' + value.get('type', '?') + ('(必填)' if key in required else '(可选)')
            for key, value in properties.items()
        )
        allows_extra = parameters.get('additionalProperties', False) is not False
        if not properties and not allows_extra:
            arg_clause = '参数结构：无参数（零参数闭合协议，不接受任何参数字段）'
        elif not properties:
            arg_clause = '参数结构：无固定声明参数（允许 additionalProperties 附加字段）'
        elif not allows_extra:
            arg_clause = f'参数结构：共{len(properties)}项声明参数（{signature}），不接受未声明参数'
        else:
            arg_clause = f'参数结构：共{len(properties)}项声明参数（{signature}），允许 additionalProperties 附加字段'
        description = function.get('description', '')
        params_json = json.dumps(parameters, ensure_ascii=False, sort_keys=True)
        text = (
            f'工具协议：调用 {name}({signature})。'
            f'完整函数名：{name}（点号与下划线均属完整函数标识符本体，不可拆分函数名）。'
            f'{arg_clause}。'
            f'用途：{description}。'
            f'完整参数约定：{params_json}。'
        )
        if len(text.encode('utf-8')) > 66560:
            raise ValueError('Tool protocol exceeds per-tool budget')
        events.append({'topic': name, 'text': text})
    return events
