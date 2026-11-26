"""AI providers for Ask Rukh, tried in order: Groq and Google Gemini free tiers, a local Ollama model, then
Rukh's built-in answers. Cloud providers only ever receive text with personal details removed."""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx
from sqlmodel import select

from rukh.config import get_settings
from rukh.db.engine import session_scope
from rukh.db.models import Meta

DEFAULT_ORDER = ('groq', 'gemini', 'ollama', 'builtin')
ORDER_KEY = 'ai_provider_order'
TEMPERATURE = 0.3
MAX_TOKENS = 700
GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
# A current Flash-Lite model on Gemini's free tier. Gemini 2.5 models are only served to accounts that used them
# before, so a new key is moved to this model when an older one is refused.
GEMINI_DEFAULT = 'gemini-3.5-flash-lite'
# Another free Flash-Lite model. Free-tier limits are counted per model, so when one model is busy or has used its
# share for the minute, this one usually still answers.
GEMINI_BACKUP = 'gemini-3.1-flash-lite'
# Gemini's free tier is often briefly overloaded (503). Such a request is tried again once after a short wait, then
# moved to the next model. A rate-limited request (429) moves to the next model straight away.
BUSY_CODES = frozenset({500, 502, 503, 504})
RETRY_WAIT = 1.0
# Gemini models think before they answer, and the thinking counts towards the output limit. Rukh asks for as little
# thinking as each model allows and leaves room for it, so answers are never cut off or empty.
GEMINI_MAX_TOKENS = 2048
# The Gemini model that last answered, so the admin console and the setup check can say which one is in use.
gemini_in_use: dict[str, str] = {}


class ProviderError(Exception):
    """A provider could not answer (not configured, unreachable, rate limited or returned an error)."""


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    key: str
    label: str
    model: str
    cloud: bool
    note: str


def info(key: str) -> ProviderInfo:
    s = get_settings()
    return {
        'groq': ProviderInfo('groq', 'Groq', s.groq_model, True, 'Cloud, free tier. Receives text with personal '
                             'details removed.'),
        'gemini': ProviderInfo('gemini', 'Google Gemini', s.gemini_model, True, 'Cloud, free tier. Google may use '
                               'free-tier prompts to improve its products, so only redacted text is sent.'),
        'ollama': ProviderInfo('ollama', 'Ollama', s.ollama_model, False, 'Local model on this computer. Private, '
                               'but slower.'),
        'builtin': ProviderInfo('builtin', 'Built-in answers', 'rules', False, 'Answers assembled from Rukh\'s own '
                                'data. Always available.'),
    }[key]


def configured(key: str) -> bool:
    s = get_settings()
    if key == 'groq':
        return bool(s.groq_api_key)
    if key == 'gemini':
        return bool(s.gemini_api_key)
    return True


def get_order() -> list[str]:
    with session_scope() as session:
        row = session.get(Meta, ORDER_KEY)
    if row is None or not row.value:
        return list(DEFAULT_ORDER)
    order = [k for k in row.value.split(',') if k in DEFAULT_ORDER]
    for key in DEFAULT_ORDER:
        if key not in order:
            order.append(key)
    order.remove('builtin')
    return [*order, 'builtin']


def set_order(order: list[str]) -> None:
    clean = [k for k in order if k in DEFAULT_ORDER and k != 'builtin']
    with session_scope() as session:
        row = session.get(Meta, ORDER_KEY)
        if row is None:
            row = Meta(key=ORDER_KEY)
        row.value = ','.join(clean)
        session.add(row)


Message = dict[str, str]


async def _groq(client: httpx.AsyncClient, system: str, messages: list[Message]) -> str:
    s = get_settings()
    response = await client.post(
        'https://api.groq.com/openai/v1/chat/completions',
        headers={'Authorization': f'Bearer {s.groq_api_key}'},
        json={'model': s.groq_model, 'temperature': TEMPERATURE, 'max_tokens': MAX_TOKENS,
              'messages': [{'role': 'system', 'content': system}, *messages]},
    )
    if response.status_code != 200:
        raise ProviderError(f'Groq returned {response.status_code}')
    data: dict[str, Any] = response.json()
    return str(data['choices'][0]['message']['content'] or '')


def gemini_thinking(model: str) -> dict[str, Any] | None:
    """The smallest thinking setting each Gemini family accepts: a zero budget for 2.5 Flash, the lowest level for
    Gemini 3 and later (Flash-Lite allows "minimal", Flash starts at "low")."""
    name = model.lower()
    if name.startswith('gemini-2.5-flash'):
        return {'thinkingBudget': 0}
    if name.startswith(('gemini-2', 'gemini-1')):
        return None
    if 'flash-lite' in name:
        return {'thinkingLevel': 'minimal'}
    if name.startswith('gemini-'):
        return {'thinkingLevel': 'low'}
    return None


def gemini_problem(response: httpx.Response, model: str) -> str:
    """A plain explanation of a refused Gemini request, for the admin console and the setup check."""
    body = response.text[:600].lower()
    code = response.status_code
    if code == 429:
        return 'Gemini free limit reached for now. Try again later.'
    if 'api key not valid' in body or 'api_key_invalid' in body or code == 401:
        return 'Gemini did not accept the key. Check RUKH_GEMINI_API_KEY in .env.'
    if code == 403:
        return 'Gemini refused the key (403). Check the key in Google AI Studio.'
    if code == 404:
        return f'Gemini has no model called {model}. Set RUKH_GEMINI_MODEL={GEMINI_DEFAULT} in .env.'
    return f'Gemini returned {code}'


def _key_problem(response: httpx.Response) -> bool:
    """The key itself was refused, so every model will refuse it too."""
    body = response.text[:600].lower()
    return response.status_code in (401, 403) or 'api key not valid' in body or 'api_key_invalid' in body


def gemini_models() -> list[str]:
    """The models tried in turn: the one set in .env, the current default, then the backup."""
    models: list[str] = []
    for model in (get_settings().gemini_model or GEMINI_DEFAULT, GEMINI_DEFAULT, GEMINI_BACKUP):
        if model not in models:
            models.append(model)
    return models


def _retry_after(response: httpx.Response) -> float | None:
    """How long Gemini asks us to wait, from the Retry-After header or the error's retryDelay, in seconds."""
    header = response.headers.get('retry-after', '')
    if header.replace('.', '', 1).isdigit():
        return float(header)
    found = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', response.text[:4000])
    return float(found.group(1)) if found else None


def _gemini_text(data: dict[str, Any]) -> str:
    candidates = data.get('candidates') or []
    if not candidates:
        blocked = (data.get('promptFeedback') or {}).get('blockReason')
        raise ProviderError(f'Gemini returned no answer ({blocked})' if blocked else 'Gemini returned no answer')
    parts = (candidates[0].get('content') or {}).get('parts') or []
    text = ''.join(str(p.get('text', '')) for p in parts if not p.get('thought'))
    if not text.strip():
        raise ProviderError(f'Gemini returned no text ({candidates[0].get("finishReason", "unknown")})')
    return text


async def gemini_generate(client: httpx.AsyncClient, contents: list[dict[str, Any]], *, system: str = '',
                          temperature: float = TEMPERATURE, json_reply: bool = False) -> str:
    """One generateContent request with Rukh's settings, made dependable for the free tier.

    A model that is briefly overloaded is asked again once after a short wait; a model that is rate limited, refused
    (an older model a new key cannot use) or too slow is skipped for the next one in ``gemini_models()``. A refused
    thinking setting is dropped and the request sent again. A refused key stops at once, since every model would
    refuse it. ``json_reply`` asks for a JSON object."""
    s = get_settings()
    problem = 'Gemini returned no answer'
    deadline = time.monotonic() + max(30.0, s.ai_timeout_seconds * 2)
    for model in gemini_models():
        config: dict[str, Any] = {'temperature': temperature, 'maxOutputTokens': GEMINI_MAX_TOKENS}
        if json_reply:
            config['responseMimeType'] = 'application/json'
        thinking = gemini_thinking(model)
        if thinking:
            config['thinkingConfig'] = thinking
        body: dict[str, Any] = {'contents': contents, 'generationConfig': config}
        if system:
            body['systemInstruction'] = {'parts': [{'text': system}]}
        url = GEMINI_URL.format(model=model)
        headers = {'x-goog-api-key': s.gemini_api_key}
        waited = False
        while True:
            left = deadline - time.monotonic()
            if left < 2:
                raise ProviderError(problem)
            try:
                response = await client.post(url, headers=headers, json=body,
                                             timeout=httpx.Timeout(min(left, s.ai_timeout_seconds), connect=5.0))
            except httpx.TimeoutException:
                problem = 'Gemini took too long to answer'
                break  # the next model may be quicker
            if response.status_code == 400 and 'thinkingConfig' in config and not _key_problem(response):
                config.pop('thinkingConfig')
                continue
            if response.status_code == 200:
                text = _gemini_text(response.json())
                gemini_in_use['model'] = model
                return text
            problem = gemini_problem(response, model)
            if _key_problem(response):
                raise ProviderError(problem)
            if response.status_code in BUSY_CODES and not waited:
                waited = True
                await asyncio.sleep(min(_retry_after(response) or RETRY_WAIT, 3.0))
                continue
            break  # rate limited, unknown model or still busy: try the next model
    raise ProviderError(problem)


async def _gemini(client: httpx.AsyncClient, system: str, messages: list[Message]) -> str:
    contents = [{'role': 'model' if m['role'] == 'assistant' else 'user', 'parts': [{'text': m['content']}]}
                for m in messages]
    return await gemini_generate(client, contents, system=system)


async def _ollama(client: httpx.AsyncClient, system: str, messages: list[Message]) -> str:
    s = get_settings()
    response = await client.post(
        f'{s.ollama_url.rstrip("/")}/api/chat',
        json={'model': s.ollama_model, 'stream': False, 'options': {'temperature': TEMPERATURE},
              'messages': [{'role': 'system', 'content': system}, *messages]},
    )
    if response.status_code != 200:
        raise ProviderError(f'Ollama returned {response.status_code}')
    data: dict[str, Any] = response.json()
    return str(data['message']['content'] or '')


CALLS = {'groq': _groq, 'gemini': _gemini, 'ollama': _ollama}


@dataclass(frozen=True, slots=True)
class Completion:
    text: str
    provider: str
    latency_ms: int


async def complete(system: str, messages: list[Message], *, local_only: bool = False,
                   order: list[str] | None = None, failures: list[str] | None = None) -> Completion | None:
    """Try each available provider in order. Returns None when only the built-in answers are left. Each provider
    that was tried and failed is added to ``failures``, so the caller can tell "busy right now" from "not set up"."""
    s = get_settings()
    timeout = httpx.Timeout(s.ai_timeout_seconds, connect=3.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        for key in order or get_order():
            if key == 'builtin':
                return None
            if local_only and info(key).cloud:
                continue
            if not configured(key):
                continue
            started = time.perf_counter()
            try:
                text = (await CALLS[key](client, system, messages)).strip()
            except (httpx.HTTPError, ProviderError, KeyError, IndexError, ValueError) as error:
                if failures is not None:
                    failures.append(f'{key}: {error or type(error).__name__}')
                continue
            if text:
                return Completion(text, key, round((time.perf_counter() - started) * 1000))
            if failures is not None:
                failures.append(f'{key}: empty answer')
    return None


def parse_json(text: str) -> dict[str, Any]:
    """The JSON object in a model's reply, also when it is wrapped in a code fence. Empty when there is none."""
    value = text.strip()
    if value.startswith('```'):
        value = re.sub(r'^```(?:json)?\s*|\s*```$', '', value)
    try:
        data = json.loads(value)
    except ValueError:
        found = re.search(r'\{.*\}', value, re.DOTALL)
        if not found:
            return {}
        try:
            data = json.loads(found.group(0))
        except ValueError:
            return {}
    return data if isinstance(data, dict) else {}


async def check(key: str) -> tuple[bool, str]:
    """A tiny request to see whether a provider answers. Used by the admin console."""
    if key == 'builtin':
        return True, 'Available'
    if not configured(key):
        return False, 'No API key set'
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(max(15.0, s.ai_timeout_seconds), connect=5.0)) as client:
            question = [{'role': 'user', 'content': 'Ready?'}]
            text = await CALLS[key](client, 'Reply with the single word: ready', question)
    except (httpx.ConnectError, httpx.ProxyError) as error:
        return False, f'Not reachable from this computer ({error or "no connection"}). Check the internet connection.'
    except httpx.TimeoutException:
        return False, 'No answer in time. Check the internet connection and try again.'
    except (httpx.HTTPError, ProviderError, KeyError, IndexError, ValueError) as error:
        return False, str(error) or 'Error'
    if not text:
        return False, 'Empty reply'
    if key == 'gemini' and gemini_in_use.get('model') and gemini_in_use['model'] != s.gemini_model:
        return True, f'Available with {gemini_in_use["model"]} ({s.gemini_model} was busy or refused)'
    return True, 'Available'


def usage_today() -> dict[str, int]:
    """Cloud requests made today, by provider, from stored chat messages."""
    from datetime import UTC, datetime

    from rukh.db.models import ChatMessage

    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    counts: dict[str, int] = {}
    with session_scope() as session:
        for provider in session.exec(select(ChatMessage.provider).where(ChatMessage.role == 'assistant',
                                                                         ChatMessage.created_at >= start)).all():
            counts[provider] = counts.get(provider, 0) + 1
    return counts
