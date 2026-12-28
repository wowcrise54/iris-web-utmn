#  IRIS Source Code
#  Copyright (C) 2026 - DFIR-IRIS
#  contact@dfir-iris.org

"""OpenAI /v1/chat/completions streaming adapter.

Two shape differences from Anthropic that this adapter smooths over:

  1. **Message shape**: OpenAI uses `role='tool'` messages with a flat
     `content: str` + a top-level `tool_call_id`, and `role='assistant'`
     messages carry `tool_calls: [{id, function:{name, arguments}}]`
     rather than inlined `tool_use` blocks. `_serialize_message` maps
     from our Anthropic-shaped content-block persistence back to this
     wire shape.

  2. **Streaming**: OpenAI streams `chunk` objects with
     `choices[0].delta` containing partial text OR partial
     `tool_calls[i].function.arguments` JSON. Tool calls are accumulated
     by `index`. The final chunk has `finish_reason` set.

The event stream we yield is identical to Anthropic's so the loop is
unchanged.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Iterator

import requests

from app.iris_engine.llm.providers.base import (
    ChatMessage,
    Error,
    LLMEvent,
    LLMProvider,
    MessageEnd,
    TextDelta,
    ToolSpec,
    ToolUseDelta,
    ToolUseEnd,
    ToolUseStart,
)


logger = logging.getLogger('iris.chatbot.openai')


def _http_error(response, api_key: str) -> Error:
    """Inspect a bounded error body; raw provider text never reaches the client."""
    raw = bytearray()
    truncated = False
    try:
        for chunk in response.iter_content(chunk_size=4096):
            raw.extend(chunk[:16_384 - len(raw)])
            if len(raw) >= 16_384:
                truncated = True
                break
    except requests.RequestException:
        truncated = True
    text = raw.decode('utf-8', errors='replace')
    try:
        payload = json.loads(text)
    except ValueError:
        payload = {}
    error = payload.get('error', {}) if isinstance(payload, dict) else {}
    detail = error if isinstance(error, dict) else {}
    code = str(detail.get('code') or '').lower()
    message = str(detail.get('message') or error or '').lower()
    category = f'http_{response.status_code}'
    user_message = f'openai: provider HTTP {response.status_code}. You can continue the analysis.'
    if response.status_code in (400, 413, 422) and (
        code in ('context_length_exceeded', 'context_window_exceeded', 'max_context_length_exceeded')
        or re.search(r'(maximum|max) context (length|window)', message)
        or re.search(r'context (length|window).{0,80}(exceed|too (long|large))', message)
    ):
        category = 'context_length_exceeded'
        user_message = ('The alert or conversation exceeds the AI provider context limit. '
                        'A complete analysis could not be produced. Start a new conversation '
                        'with a narrower question or use a model with a larger context.')
    elif response.status_code == 413:
        category = 'request_too_large'
        user_message = ('The AI provider or gateway rejected the request size. '
                        'Start a new conversation with a narrower analysis.')
    logger.warning('llm_http_error status=%d category=%s error_body_bytes_read=%d truncated=%s',
                   response.status_code, category, len(raw), truncated,
                   extra={'event': 'llm_http_error', 'stage': 'provider', 'status': response.status_code,
                          'metadata': {'category': category, 'error_body_bytes_read': len(raw),
                                       'error_body_truncated': truncated}})
    if os.environ.get('IRIS_CHATBOT_LOG_PROVIDER_ERRORS') == '1' and logger.isEnabledFor(5):
        from app.observability_logging import clean_text
        # Mask the active key before the shared scrubber bounds the diagnostic excerpt.
        excerpt = clean_text(text.replace(api_key, '[Filtered]') if api_key else text)
        logger.log(5, 'llm_error_detail excerpt=%s', excerpt,
                   extra={'event': 'llm_error_detail', 'stage': 'provider'})
    return Error(user_message, provider_code=category, http_status=response.status_code)


_OPENAI_BASE = 'https://api.openai.com'
_STREAM_TIMEOUT = (10, 300)

# OpenAI finish_reason → Anthropic-shaped stop_reason.
_FINISH_REASON_MAP = {
    'stop': 'end_turn',
    'length': 'max_tokens',
    'tool_calls': 'tool_use',
    'function_call': 'tool_use',  # legacy
    'content_filter': 'end_turn',
}


class OpenAIProvider(LLMProvider):
    name = 'openai'

    def __init__(self, *, api_key: str, base_url: str | None = None,
                 require_api_key: bool = True):
        if require_api_key and not api_key:
            raise ValueError('OpenAIProvider requires an api_key')
        self._api_key = api_key
        self._base_url = base_url.rstrip('/') if base_url else _OPENAI_BASE

    def api_url(self, path: str) -> str:
        base = self._base_url
        if not base.endswith('/v1'):
            base += '/v1'
        return f'{base}/{path}'

    def stream_completion(
        self,
        *,
        model: str,
        system: str,
        messages: list[ChatMessage],
        tools: list[ToolSpec],
        max_tokens: int | None = 4096,
        session_id: str | None = None,
    ) -> Iterator[LLMEvent]:
        body = self._build_body(model, system, messages, tools, max_tokens)
        if session_id:
            from app.iris_engine.llm.prompt_cache import prompt_cache_markers_wanted
            if prompt_cache_markers_wanted(model):
                body['messages'] = _with_cache_markers(body['messages'])
        request_bytes = len(json.dumps(body, allow_nan=False).encode('utf-8'))
        logger.info('llm_input request_bytes=%d message_count=%d tool_count=%d',
                    request_bytes, len(body['messages']), len(tools),
                    extra={'event': 'llm_input', 'stage': 'provider', 'metadata': {
                        'request_bytes': request_bytes,
                        'message_count': len(body['messages']), 'tool_count': len(tools)}})
        headers = {
            'content-type': 'application/json',
        }
        if self._api_key:
            headers['Authorization'] = f'Bearer {self._api_key}'
        if session_id:
            headers['x-session-id'] = session_id
        url = self.api_url('chat/completions')

        try:
            resp = requests.post(
                url, json=body, headers=headers,
                stream=True, timeout=_STREAM_TIMEOUT,
            )
        except requests.Timeout:
            yield Error('Provider request timed out. You can continue the analysis.', provider_code='timeout')
            return
        except requests.RequestException:
            yield Error(message='openai: provider connection failed.', provider_code='connection')
            return

        if resp.status_code != 200:
            try:
                error = _http_error(resp, self._api_key)
            finally:
                resp.close()
            yield error
            return

        try:
            # Accumulator for tool-call deltas keyed by `index` (OpenAI
            # numbers parallel tool_calls the same way Anthropic numbers
            # content blocks).
            tool_calls: dict[int, dict[str, Any]] = {}
            emitted_start: set[int] = set()
            finish_reason: str = 'end_turn'
            saw_finish = False
            prompt_tokens: int | None = None
            completion_tokens: int | None = None
            cache_read_tokens: int | None = None
            cache_creation_tokens: int | None = None

            for chunk in _iter_openai_chunks(resp):
                usage = chunk.get('usage')
                if usage:
                    prompt_tokens = usage.get('prompt_tokens')
                    completion_tokens = usage.get('completion_tokens')
                    # Cache hits (`prompt_tokens_details.cached_tokens`) —
                    # emitted on models with automatic prompt caching. OpenAI
                    # compatible providers may also report cache writes.
                    if usage.get('cache_creation_input_tokens') is not None:
                        cache_creation_tokens = usage['cache_creation_input_tokens']
                    details = usage.get('prompt_tokens_details') or {}
                    if details.get('cached_tokens') is not None:
                        cache_read_tokens = details['cached_tokens']
                    # `usage` typically appears in the final chunk with
                    # `choices: []`; safe to continue processing this frame.

                choices = chunk.get('choices') or []
                if not choices:
                    continue
                choice = choices[0]
                delta = choice.get('delta') or {}

                text = delta.get('content')
                if isinstance(text, str) and text:
                    yield TextDelta(text=text)

                for tc_delta in delta.get('tool_calls') or []:
                    idx = tc_delta.get('index', 0)
                    entry = tool_calls.setdefault(idx, {
                        'id': '', 'name': '', 'partial_json': '',
                    })
                    if tc_delta.get('id'):
                        entry['id'] = tc_delta['id']
                    fn = tc_delta.get('function') or {}
                    if fn.get('name'):
                        entry['name'] = fn['name']
                    if idx not in emitted_start and entry['id'] and entry['name']:
                        emitted_start.add(idx)
                        yield ToolUseStart(
                            tool_use_id=entry['id'], name=entry['name'])
                    arg_chunk = fn.get('arguments')
                    if isinstance(arg_chunk, str) and arg_chunk:
                        entry['partial_json'] += arg_chunk
                        if entry['id']:
                            yield ToolUseDelta(
                                tool_use_id=entry['id'],
                                partial_json=arg_chunk,
                            )

                raw_finish = choice.get('finish_reason')
                if raw_finish:
                    saw_finish = True
                    finish_reason = _FINISH_REASON_MAP.get(raw_finish, 'end_turn')

            if not saw_finish:
                resp.close()
                yield Error('Provider stream interrupted. You can continue the analysis.', provider_code='incomplete_stream')
                return
            resp.close()
            # After the stream ends, finalise every accumulated tool_call.
            for entry in tool_calls.values():
                if not entry['id']:
                    continue
                try:
                    args = json.loads(entry['partial_json'] or '{}')
                except json.JSONDecodeError:
                    args = {}
                yield ToolUseEnd(
                    tool_use_id=entry['id'],
                    name=entry['name'],
                    arguments=args,
                )

            yield MessageEnd(
                stop_reason=finish_reason,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                cache_read_tokens=cache_read_tokens,
                cache_creation_tokens=cache_creation_tokens,
            )
        finally:
            resp.close()

    # -----------------------------------------------------------------

    @staticmethod
    def _build_body(
        model: str,
        system: str,
        messages: list[ChatMessage],
        tools: list[ToolSpec],
        max_tokens: int | None,
    ) -> dict[str, Any]:
        wire_messages: list[dict[str, Any]] = [
            {'role': 'system', 'content': system}]
        for m in messages:
            wire_messages.extend(_ours_to_openai_messages(m))
        body: dict[str, Any] = {
            'model': model,
            'messages': wire_messages,
            'stream': True,
            # `stream_options.include_usage=true` makes OpenAI emit a
            # final chunk with prompt/completion token counts.
            'stream_options': {'include_usage': True},
        }
        if max_tokens is not None and max_tokens > 0:
            body['max_tokens'] = max_tokens
        if tools:
            body['tools'] = [_serialize_tool(t) for t in tools]
            body['tool_choice'] = 'auto'
        return body


def _with_cache_markers(wire: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Claude's prompt-cache breakpoints (see `prompt_cache`) in the
    OpenAI wire format gateways such as LiteLLM pass on to Anthropic: on
    the system message and the user / tool messages the breakpoints pick,
    whose text becomes a content part carrying `cache_control`."""
    marked = [_cache_marked(m) for m in wire]
    out = list(wire)
    if wire and wire[0].get('role') == 'system' and marked[0] is not None:
        out[0] = marked[0]
    from app.iris_engine.llm.prompt_cache import prompt_cache_breakpoints
    for index in prompt_cache_breakpoints(
            [(m.get('role'), marked[i] is not None) for i, m in enumerate(wire)]):
        out[index] = marked[index]
    return out


def _cache_marked(message: dict[str, Any]) -> dict[str, Any] | None:
    from app.iris_engine.llm.prompt_cache import CACHE_CONTROL
    """`message` with a breakpoint on its last non-empty text, or None
    when it has no text to carry one."""
    content = message.get('content')
    if isinstance(content, str):
        if not content:
            return None
        return {**message, 'content': [
            {'type': 'text', 'text': content, 'cache_control': dict(CACHE_CONTROL)}]}
    if isinstance(content, list):
        for i in range(len(content) - 1, -1, -1):
            part = content[i]
            if part.get('type') == 'text' and part.get('text'):
                parts = list(content)
                parts[i] = {**part, 'cache_control': dict(CACHE_CONTROL)}
                return {**message, 'content': parts}
    return None


def _serialize_tool(t: ToolSpec) -> dict[str, Any]:
    return {
        'type': 'function',
        'function': {
            'name': t.name,
            'description': t.description,
            'parameters': t.input_schema,
        },
    }


def _ours_to_openai_messages(m: ChatMessage) -> list[dict[str, Any]]:
    """Anthropic-shaped content blocks → OpenAI wire messages.

    One `ChatMessage` can produce N OpenAI messages: `role='tool'`
    messages must be split one-per-tool_result on OpenAI's wire (they
    each carry a single `tool_call_id`), and assistants that mix text
    with tool_use produce one assistant message with both `content`
    and `tool_calls` fields.
    """
    role = m.role
    blocks = m.content or []
    if role == 'user':
        return [{'role': 'user', 'content': _user_content(blocks)}]
    if role == 'assistant':
        text = _blocks_to_text(blocks)
        tool_calls: list[dict[str, Any]] = []
        for b in blocks:
            if b.get('type') == 'tool_use':
                tool_calls.append({
                    'id': b.get('id') or '',
                    'type': 'function',
                    'function': {
                        'name': b.get('name') or '',
                        'arguments': json.dumps(b.get('input') or {}),
                    },
                })
        msg: dict[str, Any] = {'role': 'assistant'}
        if text:
            msg['content'] = text
        if tool_calls:
            msg['tool_calls'] = tool_calls
        return [msg]
    if role == 'tool':
        # One OpenAI 'tool' message per tool_result block.
        out: list[dict[str, Any]] = []
        for b in blocks:
            if b.get('type') != 'tool_result':
                continue
            content = b.get('content')
            if isinstance(content, list):
                content = _blocks_to_text(content)
            elif not isinstance(content, str):
                content = json.dumps(content)
            out.append({
                'role': 'tool',
                'tool_call_id': b.get('tool_use_id') or '',
                'content': content,
            })
        return out
    return []


def _user_content(blocks: list[dict[str, Any]]) -> str | list[dict[str, Any]]:
    """A plain string, unless the analyst attached an image or a PDF:
    then content parts, the files as data URLs."""
    if not any(b.get('type') in ('image', 'document') for b in blocks):
        return _blocks_to_text(blocks)
    parts: list[dict[str, Any]] = []
    for b in blocks:
        kind = b.get('type')
        source = b.get('source') or {}
        if kind == 'text':
            parts.append({'type': 'text', 'text': b.get('text') or ''})
        elif kind == 'image':
            url = f"data:{source.get('media_type')};base64,{source.get('data')}"
            parts.append({'type': 'image_url', 'image_url': {'url': url}})
        elif kind == 'document':
            parts.append({'type': 'file', 'file': {
                'filename': b.get('title') or 'document.pdf',
                'file_data': f"data:{source.get('media_type')};base64,{source.get('data')}",
            }})
    return parts


def _blocks_to_text(blocks: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for b in blocks:
        if b.get('type') == 'text':
            parts.append(b.get('text') or '')
    return ''.join(parts)


def _iter_openai_chunks(resp: requests.Response) -> Iterator[dict[str, Any]]:
    """Iterate JSON-decoded chunk objects from an OpenAI SSE stream.

    Each frame is `data: {json}` with `[DONE]` as the terminator. We
    silently drop malformed frames — OpenAI has never actually emitted
    one in practice but the defensive parse keeps a single bad byte
    from tearing the whole stream down.
    """
    for raw in resp.iter_lines(decode_unicode=True):
        if not raw:
            continue
        line = raw.rstrip('\r')
        if not line.startswith('data:'):
            continue
        data = line.split(':', 1)[1].lstrip()
        if data == '[DONE]':
            break
        try:
            yield json.loads(data)
        except json.JSONDecodeError:
            logger.debug('Provider returned a malformed stream frame')
