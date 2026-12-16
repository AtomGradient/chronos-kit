# Copyright © 2026 AtomGradient
# 版权所有 © 2026 质子梯度（北京）科技有限公司
"""Qwen output framing. It parses generated calls; it never chooses a tool."""
import json
import re
import uuid
from .tool_schema import validate

OPEN = '<tool_call>'


def parse_call(block, tools):
    match = re.fullmatch(r'<tool_call>\s*(.*?)\s*</tool_call>', block.strip(), re.S)
    if not match:
        raise ValueError('Incomplete tool call')
    body = match[1]
    xml = not body.startswith('{')
    if not xml:
        call = json.loads(body)
        call = call.get('function', call)
        name, arguments = call.get('name'), call.get('arguments')
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
    else:
        function = re.fullmatch(r'<function=([A-Za-z_][A-Za-z_0-9.\-]*)>\s*(.*?)\s*</function>', body, re.S)
        if not function:
            raise ValueError('Invalid tool function framing')
        name, arguments, rest = function[1], {}, function[2]
        pattern = r'<parameter=([A-Za-z_][A-Za-z_0-9.\-]*)>\s*([^<>]*?)\s*</parameter>'
        for parameter in re.finditer(pattern, rest, re.S):
            if parameter[1] in arguments:
                raise ValueError('Duplicate tool parameter')
            arguments[parameter[1]] = parameter[2].strip()
        if re.sub(pattern, '', rest, flags=re.S).strip():
            raise ValueError('Invalid tool parameter framing')
    schema = next((t['function']['parameters'] for t in tools if t['function']['name'] == name), None)
    if schema is None or not isinstance(arguments, dict):
        raise ValueError('Unknown tool or invalid arguments')
    properties = schema.get('properties', {})
    if xml:
        for key, value in arguments.items():
            if key in properties and properties[key].get('type') != 'string':
                # Qwen XML parameters can use the template's Python boolean
                # spelling. This is wire decoding; schema validation still
                # rejects strings, integers and undeclared parameter types.
                if properties[key].get('type') == 'boolean' and value in ('True', 'False'):
                    arguments[key] = value == 'True'
                else:
                    arguments[key] = json.loads(value)
    validate(arguments, schema)
    return {'id': 'call_' + uuid.uuid4().hex, 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(arguments, ensure_ascii=False)}}


class Output:
    def __init__(self, tools, allow_tools=True):
        self.tools, self.allow_tools = tools, allow_tools
        self.sent, self.body = '', ''
        self.incomplete_thinking = False
        self.stray_think_ends = 0

    def feed(self, decoded):
        # Filter only reserved output framing, never select an answer or a tool.
        # Keep call JSON untouched: marker-like strings can be argument values.
        head, separator, tail = decoded.partition(OPEN)
        self.incomplete_thinking = False
        for count in range(min(10, len(head)), 0, -1):
            if any(
                marker.startswith(head[-count:])
                for marker in ('<think>', '</think>', '<|channel>', '<channel|>')
            ):
                head = head[:-count]
                self.incomplete_thinking = True
                break
        visible = ''
        while '<think>' in head:
            before, _, rest = head.partition('<think>')
            visible += before
            if '</think>' not in rest:
                self.incomplete_thinking = True
                head = ''
                break
            head = rest.split('</think>', 1)[1]
            if not visible:
                head = head.lstrip('\n')
        head = visible + head
        visible_g4 = ''
        while '<|channel>' in head:
            before, _, rest = head.partition('<|channel>')
            visible_g4 += before
            if '<channel|>' not in rest:
                self.incomplete_thinking = True
                head = ''
                break
            head = rest.split('<channel|>', 1)[1]
            if not visible_g4:
                head = head.lstrip('\n\r')
        head = visible_g4 + head
        self.stray_think_ends = head.count('</think>') + head.count('<channel|>')
        body = head.replace('</think>', '').replace('<channel|>', '') + (separator + tail if separator else '')
        self.body = body
        index = body.find(OPEN)
        visible = body[:index] if index >= 0 else body
        if index < 0:
            for count in range(min(len(OPEN) - 1, len(visible)), 0, -1):
                if visible.endswith(OPEN[:count]):
                    visible = visible[:-count]
                    break
        visible = visible.rstrip('\ufffd')
        if not visible.startswith(self.sent):
            raise ValueError('Detokenizer changed previously emitted text')
        new, self.sent = visible[len(self.sent):], visible
        return new

    def finish(self):
        if self.incomplete_thinking:
            raise ValueError('Incomplete thinking marker')
        index = self.body.find(OPEN)
        calls = []
        if index >= 0:
            if not self.allow_tools or len(self.body[index:]) > 8192:
                raise ValueError('Unexpected tool call')
            blocks = re.findall(r'<tool_call>.*?</tool_call>', self.body[index:], re.S)
            if not blocks or len(blocks) > 16 or re.sub(r'<tool_call>.*?</tool_call>', '', self.body[index:], flags=re.S).strip():
                raise ValueError('Invalid or incomplete tool call sequence')
            calls = [parse_call(block, self.tools) for block in blocks]
        elif self.body != self.sent:
            raise ValueError('Incomplete output framing or UTF-8 text')
        message = {'role': 'assistant', 'content': self.sent or None}
        if calls:
            message['tool_calls'] = calls
        return message
