"""AI set-up: current Gemini models and their thinking settings, Gemini voice, and the set-up check."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from rukh.cli import main
from rukh.config import reset_settings
from rukh.services import providers, setup_check, voice

WEBM = b'\x1a\x45\xdf\xa3' + b'\x00' * 3000


def answer(text: str = 'Ready', **extra: Any) -> dict[str, Any]:
    return {'candidates': [{'content': {'parts': [{'text': text}]}, 'finishReason': 'STOP', **extra}]}


async def generate(handler: Any, contents: list[dict[str, Any]] | None = None) -> str:
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        return await providers.gemini_generate(client, contents or [{'role': 'user', 'parts': [{'text': 'Hi'}]}],
                                               system='Be brief')


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_GEMINI_API_KEY', 'AIza-test-key-0123456789')
    monkeypatch.delenv('RUKH_GROQ_API_KEY', raising=False)
    monkeypatch.delenv('RUKH_GEMINI_MODEL', raising=False)
    reset_settings()
    providers.gemini_in_use.clear()


# Gemini models and thinking


@pytest.mark.parametrize(('model', 'setting'), [
    ('gemini-2.5-flash', {'thinkingBudget': 0}),
    ('gemini-2.5-flash-lite', {'thinkingBudget': 0}),
    ('gemini-2.5-pro', None),
    ('gemini-3.5-flash-lite', {'thinkingLevel': 'minimal'}),
    ('gemini-3.8-flash', {'thinkingLevel': 'low'}),
    ('gemma-3', None),
])
def test_each_model_gets_the_least_thinking_it_accepts(model: str, setting: dict[str, Any] | None) -> None:
    assert providers.gemini_thinking(model) == setting


async def test_answers_leave_room_for_thinking_and_skip_thought_parts(gemini: None) -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        assert request.url.path.endswith('/models/gemini-3.5-flash-lite:generateContent')
        assert request.headers['x-goog-api-key'] == 'AIza-test-key-0123456789'
        return httpx.Response(200, json={'candidates': [{'content': {'parts': [
            {'text': 'Thinking it over', 'thought': True}, {'text': 'Start with SQL [1].'}]}}]})

    assert await generate(handler) == 'Start with SQL [1].'
    config = sent[0]['generationConfig']
    assert config['maxOutputTokens'] == providers.GEMINI_MAX_TOKENS >= 2000
    assert config['thinkingConfig'] == {'thinkingLevel': 'minimal'}
    assert sent[0]['systemInstruction'] == {'parts': [{'text': 'Be brief'}]}


async def test_an_older_model_a_new_key_cannot_use_moves_to_the_default(gemini: None,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_GEMINI_MODEL', 'gemini-2.5-flash')
    reset_settings()
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path.rsplit('/', 1)[-1])
        if 'gemini-2.5-flash' in request.url.path:
            return httpx.Response(404, json={'error': {'message': 'model is not available to new users'}})
        return httpx.Response(200, json=answer('Ready'))

    assert await generate(handler) == 'Ready'
    assert asked == ['gemini-2.5-flash:generateContent', 'gemini-3.5-flash-lite:generateContent']
    assert providers.gemini_in_use['model'] == 'gemini-3.5-flash-lite'


async def test_a_refused_thinking_setting_is_dropped_and_tried_again(gemini: None) -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if 'thinkingConfig' in body['generationConfig']:
            return httpx.Response(400, json={'error': {'message': 'Request contains an invalid argument.'}})
        return httpx.Response(200, json=answer('Ready'))

    assert await generate(handler) == 'Ready'
    assert len(bodies) == 2 and 'thinkingConfig' not in bodies[1]['generationConfig']


async def test_a_bad_key_is_explained_and_not_retried(gemini: None) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(400, json={'error': {'message': 'API key not valid. Please pass a valid API key.',
                                                   'status': 'INVALID_ARGUMENT'}})

    with pytest.raises(providers.ProviderError, match='did not accept the key'):
        await generate(handler)
    assert len(calls) == 1


async def test_an_empty_or_cut_off_answer_is_an_error_not_silence(gemini: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={'candidates': [{'content': {}, 'finishReason': 'MAX_TOKENS'}]})

    with pytest.raises(providers.ProviderError, match='MAX_TOKENS'):
        await generate(handler)

    def limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={'error': {'message': 'quota'}})

    with pytest.raises(providers.ProviderError, match='free limit'):
        await generate(limited)


async def test_the_admin_check_says_which_model_answered(gemini: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_GEMINI_MODEL', 'gemini-2.5-flash')
    reset_settings()

    def handler(request: httpx.Request) -> httpx.Response:
        if 'gemini-2.5-flash:' in request.url.path:
            return httpx.Response(404, json={'error': {'message': 'not found'}})
        return httpx.Response(200, json=answer('ready'))

    real = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, 'AsyncClient',
                        lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))
    ok, note = await providers.check('gemini')
    assert ok and note == 'Available with gemini-3.5-flash-lite (gemini-2.5-flash was busy or refused)'


# Voice with a Gemini key


def test_voice_is_ready_with_only_a_gemini_key(gemini: None) -> None:
    assert voice.services() == ['gemini'] and voice.service_name() == 'Google Gemini'
    text = voice.consent_text()
    assert 'Google Gemini' in text and 'improve its products' in text and 'does not save' in text


async def test_gemini_writes_down_speech_and_marks_other_languages(gemini: None,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    prompts: list[str] = []
    replies = ['"Transcript: What should I learn first?"']

    async def post(audio: bytes, extension: str, prompt: str) -> str:
        prompts.append(prompt)
        return replies.pop(0)

    monkeypatch.setattr(voice, '_gemini_post', post)
    assert await voice.transcribe(1, WEBM) == voice.Transcript('What should I learn first?', True)
    replies[:] = ['मुझे क्या सीखना चाहिए?']
    prompts.clear()
    # Speech in another language is written down as it was said, once, and marked as not English.
    assert await voice.transcribe(1, WEBM) == voice.Transcript('मुझे क्या सीखना चाहिए?', False)
    assert prompts == [voice.GEMINI_PROMPT]
    replies[:] = ['NO_SPEECH']
    with pytest.raises(voice.VoiceError, match='did not catch any words'):
        await voice.transcribe(1, WEBM)


async def test_the_recording_goes_inline_to_gemini(gemini: None, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=answer('Hello'))

    real = httpx.AsyncClient
    monkeypatch.setattr(voice.httpx, 'AsyncClient',
                        lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))
    assert await voice._gemini_post(WEBM, 'webm', voice.GEMINI_PROMPT) == 'Hello'
    parts = seen[0]['contents'][0]['parts']
    assert parts[0]['inlineData']['mimeType'] == 'audio/webm' and parts[1]['text'] == voice.GEMINI_PROMPT
    assert seen[0]['generationConfig']['temperature'] == 0.0


async def test_when_groq_fails_gemini_takes_over(gemini: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_GROQ_API_KEY', 'gsk_test_key_0123456789')
    reset_settings()

    async def groq(audio: bytes, extension: str) -> dict[str, Any]:
        raise httpx.ConnectError('blocked')

    async def gem(audio: bytes, extension: str, prompt: str) -> str:
        return 'Hello Rukh'

    monkeypatch.setattr(voice, '_post', groq)
    monkeypatch.setattr(voice, '_gemini_post', gem)
    assert voice.services() == ['groq', 'gemini']
    assert await voice.transcribe(3, WEBM) == voice.Transcript('Hello Rukh', True)


# The set-up check


def test_the_setup_check_finds_common_mistakes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('RUKH_GEMINI_API_KEY', raising=False)
    monkeypatch.delenv('RUKH_GROQ_API_KEY', raising=False)
    reset_settings()
    example = (Path(__file__).resolve().parents[1] / '.env.example').read_text(encoding='utf-8')
    (tmp_path / '.env.example').write_text(example, encoding='utf-8')
    assert setup_check.env_findings(tmp_path) == [
        f'No ".env" file in {tmp_path.resolve()}. Copy ".env.example", name the copy ".env", and put your keys in '
        'it.']
    (tmp_path / '.env.txt').write_text('RUKH_GEMINI_API_KEY=AIza-test\n', encoding='utf-8')
    assert 'Rename ".env.txt" to exactly ".env"' in setup_check.env_findings(tmp_path)[0]
    (tmp_path / '.env.txt').rename(tmp_path / '.env')
    (tmp_path / '.env').write_text('GEMINI_API_KEY=AIza-test\n', encoding='utf-8')
    assert any('rename it to RUKH_GEMINI_API_KEY' in f for f in setup_check.env_findings(tmp_path))
    with open(tmp_path / '.env.example', 'a', encoding='utf-8') as handle:
        handle.write('\nRUKH_GEMINI_API_KEY=AIzaSyRealLookingKey0123456789\n')
    assert any('A key or password is written in ".env.example"' in f for f in setup_check.env_findings(tmp_path))


def test_a_key_with_quotes_or_a_placeholder_is_flagged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / '.env').write_text('', encoding='utf-8')
    monkeypatch.setenv('RUKH_GEMINI_API_KEY', '"your-key-here"')
    reset_settings()
    assert any('does not look like a real key' in f for f in setup_check.env_findings(tmp_path))


def test_rukh_says_which_ai_it_will_use(gemini: None, monkeypatch: pytest.MonkeyPatch) -> None:
    assert setup_check.ai_status() == [
        'AI for Ask Rukh: Google Gemini (gemini-3.5-flash-lite), in the order set in the Admin Console.',
        'Talk to Rukh voice: Google Gemini.']
    monkeypatch.delenv('RUKH_GEMINI_API_KEY')
    reset_settings()
    assert setup_check.ai_status()[0].startswith('AI for Ask Rukh: no key found')
    assert 'off until' in setup_check.ai_status()[1]


def test_the_check_ai_command_reports_each_service(gemini: None, monkeypatch: pytest.MonkeyPatch,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    async def check(key: str) -> tuple[bool, str]:
        return True, 'Available'

    monkeypatch.setattr(providers, 'check', check)
    assert main(['check-ai']) == 0
    out = capsys.readouterr().out
    assert 'Rukh reads its keys from:' in out and 'Groq: no key in .env' in out
    assert 'Google Gemini: working. Available' in out and 'Talk to Rukh voice: Google Gemini.' in out
