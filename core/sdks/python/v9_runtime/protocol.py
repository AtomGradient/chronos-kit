# Copyright (c) 2026 AtomGradient
"""Shared request validation; no model implementation or inference dependencies."""
import copy
import json
import math

class GenerationCancelled(Exception):
    pass

def options(body):
    for template in (body, body.get('chat_template_kwargs', {})):
        if not isinstance(template, dict) or template.get('enable_thinking', False) is not False:
            raise ValueError('This native chat profile requires enable_thinking=false')
    count, temperature = body.get('max_tokens', 500), body.get('temperature', 0)
    top_p, top_k = body.get('top_p', 1.0), body.get('top_k', 0)
    if type(count) is not int or not 1 <= count <= 1000:
        raise ValueError('max_tokens must be 1..1000')
    if type(temperature) not in (int, float) or not math.isfinite(temperature) or not 0 <= temperature <= 2:
        raise ValueError('Invalid temperature')
    if type(top_p) not in (int, float) or not math.isfinite(top_p) or not 0 < top_p <= 1:
        raise ValueError('Invalid top_p')
    if type(top_k) is not int or top_k < 0:
        raise ValueError('Invalid top_k')
    presence_penalty = body.get('presence_penalty', 0.0)
    if (type(presence_penalty) not in (int, float) or not math.isfinite(presence_penalty)
            or not -2 <= presence_penalty <= 2):
        raise ValueError('Invalid presence_penalty')
    # The Qwen non-thinking profile disables these two processors. Accept
    # those explicit values; reject other values rather than silently ignore them.
    for key, neutral in (('min_p', 0), ('repetition_penalty', 1)):
        value = body.get(key, neutral)
        if type(value) not in (int, float) or value != neutral:
            raise ValueError(f'Only {key}={neutral} is supported')
    if body.get('tool_choice', 'auto') not in ('auto', 'none'):
        raise ValueError('Unsupported tool_choice')
    seed = body.get('seed')
    if seed is not None and (type(seed) is not int or not 0 <= seed < 2**63):
        raise ValueError('Invalid seed')
    return count, temperature, top_p, top_k, seed, presence_penalty

def validate_messages(body, *, allow_tools=False):
    messages = body.get('messages')
    if not isinstance(messages, list) or not 1 <= len(messages) <= 32:
        raise ValueError('Expected a bounded conversation')
    if 'tools' in body and not allow_tools:
        raise ValueError('Tool definitions are supplied by the profile artifact')
    for index, message in enumerate(messages):
        if not isinstance(message, dict) or message.get('role') not in ('system', 'user', 'assistant', 'tool'):
            raise ValueError('Invalid message role')
        if message['role'] == 'system' and index != 0:
            raise ValueError('Runtime context must be the initial system message')
        content = message.get('content')
        if content is not None and not isinstance(content, str):
            raise ValueError('Text messages only')
        if message['role'] != 'assistant' and not isinstance(content, str):
            raise ValueError('User and tool messages require text')
    conversation = messages[1:] if messages[0]['role'] == 'system' else messages
    if not conversation or conversation[0]['role'] != 'user' or messages[-1]['role'] not in ('user', 'tool'):
        raise ValueError('Expected user conversation or tool result')
    if len(json.dumps(messages, ensure_ascii=False)) > 64000:
        raise ValueError('Conversation too large')
    return copy.deepcopy(messages)
