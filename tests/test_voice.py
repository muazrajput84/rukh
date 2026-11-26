"""Talk to Rukh: language detection, the voice gate, recordings, Whisper, English-only answers and the panel."""

from __future__ import annotations

import base64
from typing import Any

import httpx
import pytest
from nicegui.testing import User

from conftest import make_ayesha
from rukh.config import reset_settings
from rukh.domain import language
from rukh.services import auth, limits, persona, profiles, providers, voice
from rukh.services.redact import redact
from test_ui import sign_in_demo

WEBM = b'\x1a\x45\xdf\xa3' + b'\x00' * 3000


@pytest.fixture(autouse=True)
def groq_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests use Groq for speech; tests/test_ai_setup.py covers Gemini."""
    monkeypatch.setenv('RUKH_GROQ_API_KEY', 'gsk_test_key_0123456789')
    monkeypatch.delenv('RUKH_GEMINI_API_KEY', raising=False)
    reset_settings()


def student() -> int:
    user = make_ayesha()
    assert user.id is not None
    return user.id


def account(user_id: int) -> Any:
    user = auth.get_user(user_id)
    assert user is not None
    return user


# Language


@pytest.mark.parametrize(('text', 'found'), [
    ('What should I learn first to become a data analyst?', language.ENGLISH),
    ('Is AI engineering a good career for me?', language.ENGLISH),
    ('Tell me about scholarships in the UK', language.ENGLISH),
    ('Assalam o alaikum', language.ENGLISH),
    ('What is رخ?', language.ENGLISH),
    ('مجھے کون سا کیریئر سوٹ کرتا ہے؟', language.URDU),
    ('AI engineer بننے کے لیے کیا سیکھوں؟', language.URDU),
    ('mujhe scholarship ke liye kya karna chahiye', language.ROMAN_URDU),
    ('kya data science acha career hai', language.ROMAN_URDU),
    ('Main AI engineer banna chahta hoon', language.ROMAN_URDU),
    ('shukriya', language.ROMAN_URDU),
    ('Привет', language.OTHER),
    ('Hola', language.OTHER),
    ('', language.ENGLISH),
])
def test_the_language_of_a_message_is_detected(text: str, found: str) -> None:
    assert language.detect(text) == found


def test_spoken_text_drops_sources_links_and_marks() -> None:
    said = voice.spoken('**Start with SQL** [1]. See https://example.com/x for more [2].\n- Then Python')
    assert said == 'Start with SQL . See for more . Then Python'


# The gate


def test_voice_needs_a_key_consent_and_cloud_permission(monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = student()
    monkeypatch.delenv('RUKH_GROQ_API_KEY', raising=False)
    reset_settings()
    gate = voice.availability(account(user_id))
    assert not gate.ready and 'not set up' in gate.reason
    monkeypatch.setenv('RUKH_GROQ_API_KEY', 'test-key')
    reset_settings()
    gate = voice.availability(account(user_id))
    assert not gate.ready and gate.needs_consent and gate.reason == ''
    profiles.update_ai(user_id, voice=True)
    assert voice.availability(account(user_id)).ready
    profiles.update_ai(user_id, local_only=True)
    gate = voice.availability(account(user_id))
    assert not gate.ready and 'Local only' in gate.reason


# Recordings


def test_recordings_are_checked_before_anything_is_sent() -> None:
    good = base64.b64encode(WEBM).decode()
    assert voice.decode_audio(good, 'audio/webm') == WEBM
    with pytest.raises(voice.VoiceError, match='could not be read'):
        voice.decode_audio('not base64!!', 'audio/webm')
    with pytest.raises(voice.VoiceError, match='too short'):
        voice.decode_audio(base64.b64encode(WEBM[:200]).decode(), 'audio/webm')
    with pytest.raises(voice.VoiceError, match='too long'):
        voice.decode_audio(base64.b64encode(b'\x1a\x45\xdf\xa3' + b'\x00' * voice.MAX_AUDIO_BYTES).decode(), '')
    with pytest.raises(voice.VoiceError, match='could not be read'):
        voice.decode_audio(base64.b64encode(b'<html>' + b'\x00' * 3000).decode(), 'audio/webm')
    assert voice.audio_extension(b'OggS' + b'\x00' * 10) == 'ogg'
    assert voice.audio_extension(b'\x00\x00\x00\x18ftypM4A ') == 'mp4'
    assert voice.audio_extension(b'RIFF\x00\x00\x00\x00WAVE') == 'wav'


async def test_english_speech_is_written_down(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[int, str]] = []

    async def post(audio: bytes, extension: str) -> dict[str, Any]:
        calls.append((len(audio), extension))
        return {'text': '  What should I   learn first? ', 'language': 'English'}

    monkeypatch.setattr(voice, '_post', post)
    heard = await voice.transcribe(1, WEBM, 'audio/webm')
    assert heard == voice.Transcript('What should I learn first?', True)
    assert calls == [(len(WEBM), 'webm')]


@pytest.mark.parametrize(('said', 'spoken_in'), [
    ('مجھے کیا سیکھنا چاہیے؟', 'urdu'),
    ('मुझे क्या सीखना चाहिए?', 'hindi'),
    ('mujhe kya seekhna chahiye', 'urdu'),
    ('mujhe kya seekhna chahiye', 'english'),
])
async def test_speech_in_another_language_is_marked(monkeypatch: pytest.MonkeyPatch, said: str, spoken_in: str) -> None:
    async def post(audio: bytes, extension: str) -> dict[str, Any]:
        return {'text': said, 'language': spoken_in}

    monkeypatch.setattr(voice, '_post', post)
    assert await voice.transcribe(1, WEBM) == voice.Transcript(said, False)


async def test_voice_failures_give_friendly_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    async def silent(audio: bytes, extension: str) -> dict[str, Any]:
        return {'text': ' ... ', 'language': 'english'}

    monkeypatch.setattr(voice, '_post', silent)
    with pytest.raises(voice.VoiceError, match='did not catch any words'):
        await voice.transcribe(1, WEBM)

    async def offline(audio: bytes, extension: str) -> dict[str, Any]:
        raise httpx.ConnectError('down')

    monkeypatch.setattr(voice, '_post', offline)
    with pytest.raises(voice.VoiceError, match='could not reach the voice service'):
        await voice.transcribe(1, WEBM)


async def test_recordings_are_limited_per_person(monkeypatch: pytest.MonkeyPatch) -> None:
    async def post(audio: bytes, extension: str) -> dict[str, Any]:
        return {'text': 'Hello', 'language': 'english'}

    monkeypatch.setattr(voice, '_post', post)
    for _ in range(limits.voice_per_person.limit):
        await voice.transcribe(7, WEBM)
    with pytest.raises(voice.VoiceError, match='a lot in the last hour'):
        await voice.transcribe(7, WEBM)
    await voice.transcribe(8, WEBM)  # someone else is not affected


async def test_the_recording_is_sent_as_a_file_with_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen['url'] = str(request.url)
        seen['auth'] = request.headers.get('authorization')
        seen['body'] = request.content
        return httpx.Response(200, json={'text': 'Hello', 'language': 'english'})

    real = httpx.AsyncClient
    monkeypatch.setattr(voice.httpx, 'AsyncClient',
                        lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setenv('RUKH_GROQ_API_KEY', 'test-key')
    reset_settings()
    result = await voice._post(WEBM, 'webm')
    assert result['text'] == 'Hello'
    assert seen['url'] == voice.GROQ_TRANSCRIBE and seen['auth'] == 'Bearer test-key'
    # The language is detected, never set, so speech in another language is not translated into English.
    assert b'whisper-large-v3-turbo' in seen['body'] and b'name="language"' not in seen['body']
    assert b'filename="speech.webm"' in seen['body']


# Redaction


def test_urdu_and_roman_urdu_introductions_and_digits_are_redacted() -> None:
    assert redact('میرا نام علی خان ہے اور میں طالب علم ہوں').text == 'میرا نام [NAME] ہے اور میں طالب علم ہوں'
    assert redact('mera naam Sana Malik hai aur mujhe AI pasand hai').text == \
        'mera naam [NAME] hai aur mujhe AI pasand hai'
    assert redact('میرا نمبر ۰۳۰۰۱۲۳۴۵۶۷ ہے').text == 'میرا نمبر [PHONE] ہے'
    assert redact('شناختی کارڈ ۳۵۲۰۲-۱۲۳۴۵۶۷-۱').text == 'شناختی کارڈ [ID NUMBER]'


def test_the_microphone_is_allowed_only_for_rukh_itself() -> None:
    from rukh.ui import middleware

    policy = dict(middleware.HEADERS)[b'permissions-policy'].decode()
    assert 'microphone=(self)' in policy and 'camera=()' in policy


# The panel


async def test_the_voice_panel_asks_first_and_answers_typed_questions(user: User,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_GROQ_API_KEY', 'test-key')
    reset_settings()

    async def complete(system: str, messages: list[dict[str, str]], **_: Any) -> None:
        return None

    monkeypatch.setattr(providers, 'complete', complete)
    await sign_in_demo(user)
    user.find(marker='voice-open').click()
    await user.should_see(marker='voice-welcome')
    await user.should_not_see('Before you talk to Rukh')  # asked only once the microphone is used
    user.find(marker='voice-mic').click()
    await user.should_see('Before you talk to Rukh')
    user.find(marker='voice-agree').click()
    await user.should_not_see('Before you talk to Rukh')
    assert _panels(user)[0].state == 'listening'
    user.find(marker='voice-input').type('mujhe pehle kya seekhna chahiye').trigger('keydown.enter')
    await user.should_see(persona.ENGLISH_ONLY, retries=20)
    await user.should_not_see('Open this conversation in Ask Rukh')


async def test_the_voice_panel_turns_a_recording_into_an_answer(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_GROQ_API_KEY', 'test-key')
    reset_settings()

    async def post(audio: bytes, extension: str) -> dict[str, Any]:
        return {'text': 'What should I learn first?', 'language': 'english'}

    async def complete(system: str, messages: list[dict[str, str]], **_: Any) -> providers.Completion:
        return providers.Completion('Start with MLOps [1].', 'groq', 80)

    monkeypatch.setattr(voice, '_post', post)
    monkeypatch.setattr(providers, 'complete', complete)
    await sign_in_demo(user)
    panel = _panels(user)[0]
    profiles.update_ai(panel.user_id, voice=True)
    user.find(marker='voice-open').click()
    event = type('Event', (), {'args': {'mime': 'audio/webm', 'data': base64.b64encode(WEBM).decode(), 'ms': 2000}})
    await panel._on_audio(event)
    await user.should_see('What should I learn first?')
    await user.should_see('Start with MLOps', retries=20)


def _panels(user: User) -> list[Any]:
    """Every Talk to Rukh panel built for this test client."""
    import gc

    from rukh.ui.voice import VoicePanel

    return [o for o in gc.get_objects()
            if isinstance(o, VoicePanel) and o.panel._client() is user.client]  # skips panels of closed clients


async def test_the_floating_button_steps_aside_where_a_page_has_its_own_conversation(user: User) -> None:
    await sign_in_demo(user)
    await user.should_see(marker='voice-open')
    for path in ('/assistant', '/interview'):
        await user.open(path)
        await user.should_not_see(marker='voice-open')
    await user.open('/explore')
    await user.should_see(marker='voice-open')
