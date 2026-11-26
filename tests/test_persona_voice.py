"""Rukh's persona and topic, dependable Gemini answers, one voice for Rukh, and the microphone in Ask Rukh."""

from __future__ import annotations

import base64
import json
from typing import Any

import httpx
import pytest
from nicegui.testing import User

from conftest import make_ayesha
from rukh.config import reset_settings
from rukh.services import assistant, auth, persona, profiles, providers, voice
from rukh.ui import voice as talk
from test_ui import sign_in_demo

WEBM = b'\x1a\x45\xdf\xa3' + b'\x00' * 3000


@pytest.fixture(autouse=True)
def gemini_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_GEMINI_API_KEY', 'AIza-test-key-0123456789')
    monkeypatch.delenv('RUKH_GROQ_API_KEY', raising=False)
    monkeypatch.delenv('RUKH_GEMINI_MODEL', raising=False)
    monkeypatch.setattr(providers, 'RETRY_WAIT', 0.0)
    reset_settings()
    providers.gemini_in_use.clear()


def student() -> int:
    user = make_ayesha()
    assert user.id is not None  # type: ignore[attr-defined]
    return int(user.id)  # type: ignore[attr-defined]


class Calls:
    """A stand-in for providers.complete that records what was asked."""

    def __init__(self, *answers: str | None, fail: bool = False) -> None:
        self.answers = list(answers)
        self.systems: list[str] = []
        self.messages: list[list[dict[str, str]]] = []
        self.fail = fail

    async def __call__(self, system: str, messages: list[dict[str, str]], **kwargs: Any) -> providers.Completion | None:
        self.systems.append(system)
        self.messages.append(messages)
        if self.fail and kwargs.get('failures') is not None:
            kwargs['failures'].append('gemini: Gemini free limit reached for now. Try again later.')
        text = self.answers.pop(0) if self.answers else None
        return providers.Completion(text, 'gemini', 90) if text else None


# Small talk


@pytest.mark.parametrize(('text', 'kind'), [
    ('How are you?', 'wellbeing'),
    ('Rukh, how are you?', 'wellbeing'),
    ('Hi', 'greeting'),
    ('Assalam o alaikum', 'greeting'),
    ('Who are you?', 'identity'),
    ('Thank you so much', 'thanks'),
    ('JazakAllah', 'thanks'),
    ('Allah Hafiz', 'bye'),
    ('ok', 'ack'),
    ('Hi, what should I learn first?', None),
    ('this', None),
])
def test_small_talk_is_recognised_only_when_nothing_else_is_asked(text: str, kind: str | None) -> None:
    assert persona.small_talk(text) == kind


@pytest.mark.parametrize(('text', 'topic'), [
    ('Tell me a joke', False),
    ('What is the weather today?', False),
    ('Who won the cricket match?', False),
    ('What is the capital of France?', False),
    ('How do I become a data analyst?', True),
    ('Is a career in film making good?', True),
    ('How to make money?', None),
])
def test_questions_outside_careers_are_recognised(db: None, text: str, topic: bool | None) -> None:
    assert persona.on_topic(text) is topic


async def test_rukh_greets_and_introduces_itself_without_any_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls()
    monkeypatch.setattr(providers, 'complete', calls)
    user_id = student()
    salam = await assistant.answer(user_id, 'Assalam o alaikum')
    assert salam.text.startswith('Wa alaikum assalam. I’m Rukh') and not salam.sources
    wellbeing = await assistant.answer(user_id, 'How are you?')
    assert wellbeing.text.startswith('I’m doing well')
    english = await assistant.answer(user_id, 'Who are you?')
    assert english.text.startswith('I’m Rukh, a career guide')
    assert calls.systems == []  # no AI service was asked


async def test_other_subjects_get_the_fixed_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls()
    monkeypatch.setattr(providers, 'complete', calls)
    assert (await assistant.answer(student(), 'Tell me a joke')).text == persona.REFUSAL
    assert calls.systems == []


async def test_the_model_can_also_say_a_question_is_off_topic(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls('OFF_TOPIC')
    monkeypatch.setattr(providers, 'complete', calls)
    reply = await assistant.answer(student(), 'Tell me about Imran Khan')
    assert reply.text == persona.REFUSAL and not reply.sources
    system = calls.systems[0]
    assert 'You are Rukh' in system and 'OFF_TOPIC' in system and 'religion' in system
    assert 'reference letters' in system and 'job placement abroad' in system and 'plain English' in system


async def test_an_unclear_question_without_ai_gets_no_guessed_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(providers, 'complete', Calls())
    reply = await assistant.answer(student(), 'How to make money?')
    assert reply.text == persona.UNSURE


# English only


@pytest.mark.parametrize('question', [
    'kya haal hai',
    'mujhe scholarship ke liye kya karna chahiye',
    'Main AI engineer banna chahta hoon',
    'مجھے کون سا کیریئر سوٹ کرتا ہے؟',
    'AI engineer بننے کے لیے کیا سیکھوں؟',
    'मुझे क्या सीखना चाहिए',
    'Quiero ser ingeniero',
    'Je veux devenir ingénieur',
])
async def test_other_languages_get_the_english_only_reply(monkeypatch: pytest.MonkeyPatch, question: str) -> None:
    calls = Calls('Never used')
    monkeypatch.setattr(providers, 'complete', calls)
    reply = await assistant.answer(student(), question)
    assert reply.text == persona.ENGLISH_ONLY and not reply.sources and reply.provider == 'builtin'
    assert calls.systems == []  # no AI service is asked to answer, translate or guess


async def test_a_spoken_question_in_another_language_gets_the_english_only_reply(
        monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls('Never used')
    monkeypatch.setattr(providers, 'complete', calls)
    reply = await assistant.answer(student(), 'What should I learn first?', english=False)
    assert reply.text == persona.ENGLISH_ONLY and calls.systems == []


@pytest.mark.parametrize('question', [
    'What should I learn first to become a data analyst?',
    'Should I take AP Calculus to prepare?',
    'How do I write a résumé?',
    'IELTS',
    'MERN stack developer roadmap',
    'Thanks bhai',
    'Assalam o alaikum',
])
def test_english_questions_are_never_refused_for_language(question: str) -> None:
    from rukh.domain import language

    assert language.is_english(question)


async def test_english_answers_come_from_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls('Start with SQL [1].')
    monkeypatch.setattr(providers, 'complete', calls)
    reply = await assistant.answer(student(), 'What should I learn first?')
    assert reply.text.startswith('Start with SQL') and len(calls.systems) == 1
    assert 'Always answer in plain English' in calls.systems[0]


async def test_gemini_tries_again_when_busy_and_moves_to_the_backup_model() -> None:
    asked: list[str] = []
    responses = [httpx.Response(503, json={'error': {'message': 'The model is overloaded.'}}),
                 httpx.Response(429, json={'error': {'message': 'quota', 'details': [
                     {'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '41s'}]}}),
                 httpx.Response(200, json={'candidates': [{'content': {'parts': [{'text': 'Ready'}]}}]})]

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path.rsplit('/', 1)[-1].split(':')[0])
        return responses.pop(0)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        text = await providers.gemini_generate(client, [{'role': 'user', 'parts': [{'text': 'Hi'}]}])
    assert text == 'Ready'
    assert asked == [providers.GEMINI_DEFAULT, providers.GEMINI_DEFAULT, providers.GEMINI_BACKUP]
    assert providers.gemini_in_use['model'] == providers.GEMINI_BACKUP


async def test_a_slow_model_is_skipped_and_failures_are_reported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if providers.GEMINI_DEFAULT in request.url.path:
            raise httpx.ReadTimeout('slow', request=request)
        return httpx.Response(200, json={'candidates': [{'content': {'parts': [{'text': 'Ready'}]}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert await providers.gemini_generate(client, [{'role': 'user', 'parts': [{'text': 'Hi'}]}]) == 'Ready'

    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={'error': {'message': 'quota'}})

    real = httpx.AsyncClient
    providers_httpx = providers.httpx
    failures: list[str] = []
    try:
        providers_httpx.AsyncClient = lambda **kw: real(transport=httpx.MockTransport(refused), **kw)  # type: ignore[assignment]
        result = await providers.complete('System', [{'role': 'user', 'content': 'Hi'}], order=['gemini', 'builtin'],
                                          failures=failures)
    finally:
        providers_httpx.AsyncClient = real  # type: ignore[assignment]
    assert result is None and failures and 'free limit' in failures[0]


# Speech


async def test_gemini_writes_down_speech_and_names_the_language(monkeypatch: pytest.MonkeyPatch) -> None:
    replies = [json.dumps({'words': 'What should I learn first?', 'language': 'en'}),
               json.dumps({'words': 'مجھے پہلے کیا سیکھنا چاہیے؟', 'language': 'ur'}),
               '```json\n{"words": "kya haal hai", "language": "en"}\n```',
               '{"words": "NO_SPEECH", "language": ""}']

    async def post(audio: bytes, extension: str, prompt: str) -> str:
        return replies.pop(0)

    monkeypatch.setattr(voice, '_gemini_post', post)
    assert await voice.transcribe(1, WEBM) == voice.Transcript('What should I learn first?', True)
    assert await voice.transcribe(1, WEBM) == voice.Transcript('مجھے پہلے کیا سیکھنا چاہیے؟', False)
    # Roman Urdu labelled as English by the service is still caught by Rukh's own check.
    assert await voice.transcribe(1, WEBM) == voice.Transcript('kya haal hai', False)
    with pytest.raises(voice.VoiceError, match='did not catch any words'):
        await voice.transcribe(1, WEBM)


async def test_the_speech_request_asks_for_json() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={'candidates': [{'content': {'parts': [{'text': '{"words": "Hi"}'}]}}]})

    real = httpx.AsyncClient
    voice.httpx.AsyncClient = lambda **kw: real(transport=httpx.MockTransport(handler), **kw)  # type: ignore[assignment]
    try:
        await voice._gemini_post(WEBM, 'webm', voice.GEMINI_PROMPT)
    finally:
        voice.httpx.AsyncClient = real  # type: ignore[assignment]
    assert sent[0]['generationConfig']['responseMimeType'] == 'application/json'
    assert '"language"' in voice.GEMINI_PROMPT and '"words"' in voice.GEMINI_PROMPT


def test_rukhs_voice_is_saved_and_checked() -> None:
    user_id = student()
    user = auth.get_user(user_id)
    assert user is not None and user.voice_gender == 'female'
    profiles.update_ai(user_id, voice_gender='male')
    profiles.update_ai(user_id, voice_gender='robot')
    user = auth.get_user(user_id)
    assert user is not None and user.voice_gender == 'male'


def test_the_voice_script_keeps_one_english_voice() -> None:
    from rukh.config import STATIC_DIR

    script = (STATIC_DIR / 'rukh-voice.js').read_text(encoding='utf-8')
    assert 'locked[gender]' in script and 'genderOf' in script and '/^en[-_]PK/i' in script
    assert 'target: id' in script and 'SILENCE_MS' in script
    assert 'ur-PK' not in script and 'no-urdu' not in script


def test_static_files_change_address_when_they_change() -> None:
    from rukh.ui import theme

    stamp = theme.stamp('rukh-voice.js')
    assert stamp.startswith('2.') and len(stamp.split('-')[-1]) == 10


# Pages


async def test_the_voice_panel_welcomes_and_answers_in_english(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(providers, 'complete', Calls())
    await sign_in_demo(user)
    panel = _panels(user)[0]
    profiles.update_ai(panel.user_id, voice=True)
    user.find(marker='voice-open').click()
    await user.should_see(marker='voice-welcome')
    await user.should_see('Hi Muaz, I’m Rukh')
    user.find(marker='voice-input').type('kya haal hai').trigger('keydown.enter')
    await user.should_see(persona.ENGLISH_ONLY, retries=20)
    user.find(marker='voice-input').type('How are you?').trigger('keydown.enter')
    await user.should_see('I’m doing well', retries=20)
    await user.should_not_see('Open this conversation in Ask Rukh')


async def test_the_voice_panel_answers_a_spoken_question_from_one_speech_request(
        user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls('Start with SQL [1].')
    monkeypatch.setattr(providers, 'complete', calls)

    async def post(audio: bytes, extension: str, prompt: str) -> str:
        return json.dumps({'words': 'What should I learn first?', 'language': 'en'})

    monkeypatch.setattr(voice, '_gemini_post', post)
    await sign_in_demo(user)
    panel = _panels(user)[0]
    profiles.update_ai(panel.user_id, voice=True)
    user.find(marker='voice-open').click()
    event = type('Event', (), {'args': {'mime': 'audio/webm', 'data': base64.b64encode(WEBM).decode(), 'ms': 2000}})
    await panel._on_audio(event)
    await user.should_see('What should I learn first?')
    await user.should_see('Start with SQL', retries=20)
    assert len(calls.systems) == 1
    assert panel.state == 'speaking' and panel.by_voice


async def test_spoken_urdu_gets_the_english_only_reply_read_aloud(user: User,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls('Never used')
    monkeypatch.setattr(providers, 'complete', calls)

    async def post(audio: bytes, extension: str, prompt: str) -> str:
        return json.dumps({'words': 'مجھے پہلے کیا سیکھنا چاہیے؟', 'language': 'ur'})

    monkeypatch.setattr(voice, '_gemini_post', post)
    await sign_in_demo(user)
    panel = _panels(user)[0]
    profiles.update_ai(panel.user_id, voice=True)
    user.find(marker='voice-open').click()
    event = type('Event', (), {'args': {'mime': 'audio/webm', 'data': base64.b64encode(WEBM).decode(), 'ms': 2000}})
    await panel._on_audio(event)
    await user.should_see(persona.ENGLISH_ONLY, retries=20)
    assert calls.systems == [] and panel.state == 'speaking'


async def test_ask_rukh_has_a_microphone_that_asks_first(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls('Start with SQL [1].')
    monkeypatch.setattr(providers, 'complete', calls)

    async def post(audio: bytes, extension: str, prompt: str) -> str:
        return json.dumps({'words': 'What should I learn first?', 'english': 'What should I learn first?'})

    monkeypatch.setattr(voice, '_gemini_post', post)
    await sign_in_demo(user)
    await user.open('/assistant')
    user.find(marker='ask-mic').click()
    await user.should_see(marker='ask-voice-consent')
    user.find(marker='ask-voice-agree').click()
    page = _ask_pages(user)[0]
    assert auth.get_user(page.user_id).ai_voice  # type: ignore[union-attr]
    assert page.mic_state == 'listening'
    await page.voice_audio({'target': page.log.id, 'mime': 'audio/webm',
                            'data': base64.b64encode(WEBM).decode(), 'ms': 1800})
    await user.should_see('Start with SQL', retries=20)
    assert page.mic_state == 'speaking'
    await user.should_see(marker='ask-read')


async def test_ask_rukh_has_no_microphone_without_a_speech_service(user: User,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('RUKH_GEMINI_API_KEY', raising=False)
    reset_settings()
    await sign_in_demo(user)
    await user.open('/assistant')
    await user.should_see(marker='ask-input')
    await user.should_not_see(marker='ask-mic')


async def test_settings_chooses_rukhs_voice(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/settings?section=privacy')
    await user.should_see('Rukh’s voice')
    user.find('Male').click()
    await user.should_see('Rukh will speak with a male voice')


def _panels(user: User) -> list[Any]:
    import gc

    return [o for o in gc.get_objects() if isinstance(o, talk.VoicePanel) and o.panel._client() is user.client]


def _ask_pages(user: User) -> list[Any]:
    import gc

    from rukh.ui.pages.assistant import AssistantPage

    return [o for o in gc.get_objects() if isinstance(o, AssistantPage) and not o.log.is_deleted
            and o.log._client() is user.client]


@pytest.mark.parametrize(('text', 'off'), [
    ('OFF_TOPIC', True), ('**OFF_TOPIC**', True), ('OFF\\_TOPIC.', True), ('off topic', True),
    ('Start with SQL [1].', False),
    ('That is a little off topic, but here is how to prepare for an interview step by step.', False),
])
def test_the_off_topic_signal_is_read_however_it_is_written(text: str, off: bool) -> None:
    assert assistant.is_off_topic(text) is off


async def test_a_follow_up_in_a_conversation_is_left_to_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = Calls('Film directors usually start as assistants [1].')
    monkeypatch.setattr(providers, 'complete', calls)
    history = [assistant.Turn('user', 'Is a career in film making good?'), assistant.Turn('assistant', 'It can be.')]
    reply = await assistant.answer(student(), 'Is it like being a movie director?', history)
    assert reply.text.startswith('Film directors') and len(calls.systems) == 1


async def test_a_failure_while_answering_becomes_a_short_apology(monkeypatch: pytest.MonkeyPatch,
                                                                 caplog: pytest.LogCaptureFixture) -> None:
    from rukh.ui import chat

    async def broken(*args: Any, **kwargs: Any) -> assistant.Reply:
        raise RuntimeError('database is locked')

    monkeypatch.setattr(assistant, 'answer', broken)
    reply = await chat.ask(1, 'What should I learn first?', [])
    assert reply.text == chat.SORRY and reply.provider == 'builtin'
    assert 'could not answer' in caplog.text
