"""Talk to Rukh: speech written down by Groq's Whisper model (or by Google Gemini when only a Gemini key is set),
answered by Ask Rukh in English, and read aloud by the device.

Only the recording leaves Rukh, and only to be written down: it is checked, sent to the speech service and dropped
from memory, never saved. The written text then goes through Ask Rukh like a typed question, so personal details
are removed before any AI model sees it. Replies are spoken by the browser's own voices, so no text is sent anywhere
to be read aloud. Voice is off until the person turns it on, and off whenever they chose Local only.
"""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from typing import Any

import httpx

from rukh.config import get_settings
from rukh.db.models import User
from rukh.domain import language
from rukh.services import limits, providers

GROQ_TRANSCRIBE = 'https://api.groq.com/openai/v1/audio/transcriptions'
# A recording is at most 40 seconds at about 24 kilobits a second, so 700 KB leaves plenty of room while keeping the
# message from the browser well under its 1 MB limit.
MAX_AUDIO_BYTES = 700_000
MIN_AUDIO_BYTES = 1_200
MAX_SECONDS = 40
MAX_TRANSCRIPT = 1000

SERVICE_NAMES = {'groq': 'Groq', 'gemini': 'Google Gemini'}
# Gemini is given the recording with this instruction. It also names the language spoken, so Rukh knows when a
# question was asked in a language other than English.
GEMINI_PROMPT = ('Write down exactly what the speaker says, in the language and script they speak, with no notes or '
                 'labels. Reply with a JSON object with two fields: "words", the spoken words only, and "language", '
                 'the ISO 639-1 code of the language spoken, for example "en". If no speech can be heard, reply '
                 '{"words": "NO_SPEECH", "language": ""}.')
GEMINI_TYPES = {'webm': 'audio/webm', 'ogg': 'audio/ogg', 'mp4': 'audio/m4a', 'wav': 'audio/wav', 'mp3': 'audio/mp3'}
ENGLISH_NAMES = ('english', 'en', '')


class VoiceError(Exception):
    """A recording could not be written down. The message is safe to show to the person."""


@dataclass(frozen=True, slots=True)
class Availability:
    ready: bool
    reason: str  # '' when ready; otherwise a short sentence for the panel
    needs_consent: bool = False


@dataclass(frozen=True, slots=True)
class Transcript:
    text: str
    english: bool = True  # False when the speech service heard another language


def services() -> list[str]:
    """The speech services set up, in the order they are tried: Groq's Whisper first, then Gemini."""
    s = get_settings()
    return [key for key, ready in (('groq', bool(s.groq_api_key)), ('gemini', bool(s.gemini_api_key))) if ready]


def service_name() -> str:
    """The name of the service that will write recordings down, for the consent card and Settings."""
    found = services()
    return SERVICE_NAMES[found[0]] if found else 'a speech service'


def consent_text() -> str:
    """What happens to a recording, in plain words, for the service that is set up."""
    found = services()
    first = found[0] if found else 'groq'
    sent = ('To understand your voice, Rukh sends your recording to Groq, an AI service, which writes it down.'
            if first == 'groq' else
            'To understand your voice, Rukh sends your recording to Google Gemini, which writes it down. On Gemini’s '
            'free tier, Google may use what it receives to improve its products.')
    return (f'{sent} Rukh does not save the recording. Personal details are then removed from the written text '
            'before Rukh’s AI answers, and replies are read aloud by your own device.')


def availability(user: User) -> Availability:
    """Whether this person can talk to Rukh now, and why not when they cannot."""
    if not services():
        return Availability(False, 'Voice is not set up on this copy of Rukh yet. You can still type below.')
    if user.ai_local_only:
        return Availability(False, 'Voice is off because you chose Local only in Settings: speech is written down '
                                   'by a cloud service. You can still type below.')
    if not user.ai_voice:
        return Availability(False, '', needs_consent=True)
    return Availability(True, '')


def decode_audio(data: str, mime: str) -> bytes:
    """Check a recording sent by the browser: size, base64 and the file signature of a known audio format."""
    if not isinstance(data, str) or len(data) > MAX_AUDIO_BYTES * 4 // 3 + 16:
        raise VoiceError('That recording is too long. Keep it under 40 seconds.')
    try:
        audio = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as error:
        raise VoiceError('The recording could not be read. Please try again.') from error
    if len(audio) < MIN_AUDIO_BYTES:
        raise VoiceError('That was too short to hear. Hold on a moment longer, then tap to stop.')
    if len(audio) > MAX_AUDIO_BYTES:
        raise VoiceError('That recording is too long. Keep it under 40 seconds.')
    if audio_extension(audio, mime) is None:
        raise VoiceError('The recording could not be read. Please try again.')
    return audio


def audio_extension(audio: bytes, mime: str = '') -> str | None:
    """The file extension for a recording, from its first bytes. None when it is not a known audio format."""
    if audio[:4] == b'\x1a\x45\xdf\xa3':
        return 'webm'
    if audio[:4] == b'OggS':
        return 'ogg'
    if audio[4:8] == b'ftyp':
        return 'mp4'
    if audio[:4] == b'RIFF' and audio[8:12] == b'WAVE':
        return 'wav'
    if audio[:3] == b'ID3' or audio[:2] in (b'\xff\xfb', b'\xff\xf3', b'\xff\xf2'):
        return 'mp3'
    return None


async def _post(audio: bytes, extension: str) -> dict[str, Any]:
    """One request to Groq's speech-to-text endpoint. The language is detected, not set, so a question in another
    language is written down as it was said rather than translated."""
    s = get_settings()
    data = {'model': s.groq_stt_model, 'response_format': 'verbose_json', 'temperature': '0'}
    timeout = httpx.Timeout(max(20.0, s.ai_timeout_seconds), connect=5.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(GROQ_TRANSCRIBE, headers={'Authorization': f'Bearer {s.groq_api_key}'},
                                     data=data, files={'file': (f'speech.{extension}', audio, f'audio/{extension}')})
    if response.status_code == 429:
        raise VoiceError('Voice is busy right now. Please wait a minute, or type your question.')
    if response.status_code != 200:
        raise providers.ProviderError(f'Groq speech returned {response.status_code}')
    result: dict[str, Any] = response.json()
    return result


async def _gemini_post(audio: bytes, extension: str, prompt: str) -> str:
    """One request asking Gemini to write down a recording, as a JSON object. The audio goes inline, as Gemini's audio
    guide shows."""
    s = get_settings()
    contents = [{'role': 'user', 'parts': [
        {'inlineData': {'mimeType': GEMINI_TYPES.get(extension, 'audio/webm'),
                        'data': base64.b64encode(audio).decode('ascii')}},
        {'text': prompt}]}]
    timeout = httpx.Timeout(max(25.0, s.ai_timeout_seconds), connect=5.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        return await providers.gemini_generate(client, contents, temperature=0.0, json_reply=True)


def _clean(value: str) -> str:
    value = value.strip().strip('"“”\'').strip()
    value = re.sub(r'^(transcript(ion)?|text|words)\s*:\s*', '', value, flags=re.IGNORECASE)
    return '' if value.upper().replace(' ', '_').rstrip('.') == 'NO_SPEECH' else value


def _clean_gemini(text: str) -> tuple[str, str]:
    """The spoken words and the language code from Gemini's reply. A reply that is not JSON is taken as the words
    alone."""
    data = providers.parse_json(text) if '{' in text else {}
    if 'words' not in data:
        return _clean(text), ''
    return _clean(str(data.get('words') or '')), str(data.get('language') or '').strip().lower()


async def _with_groq(audio: bytes, extension: str) -> tuple[str, str]:
    result = await _post(audio, extension)
    return str(result.get('text') or '').strip(), str(result.get('language') or '').strip().lower()


async def _with_gemini(audio: bytes, extension: str) -> tuple[str, str]:
    return _clean_gemini(await _gemini_post(audio, extension, GEMINI_PROMPT))


ENGINES = {'groq': _with_groq, 'gemini': _with_gemini}


async def transcribe(user_id: int, audio: bytes, mime: str = '') -> Transcript:
    """Write down a recording with Groq's Whisper or else Gemini, and note whether it was English. If the first service
    is busy or unreachable, the other one (when it is set up) is tried. The recording is only held in memory for the
    request."""
    if not limits.voice_per_person.hit(str(user_id)):
        raise VoiceError('You have used voice a lot in the last hour. Please type for now, or try again later.')
    if not limits.voice_everyone.hit('site'):
        raise VoiceError('Voice has reached today’s limit for this copy of Rukh. Please type your question.')
    extension = audio_extension(audio, mime)
    if extension is None:
        raise VoiceError('The recording could not be read. Please try again.')
    found = services()
    if not found:
        raise VoiceError('Voice is not set up on this copy of Rukh yet. You can still type.')
    problem: VoiceError | None = None
    for key in found:
        try:
            text, spoken_in = await ENGINES[key](audio, extension)
        except VoiceError as error:
            problem = error
            continue
        except (httpx.HTTPError, providers.ProviderError, ValueError, KeyError) as error:
            problem = VoiceError('Rukh could not reach the voice service. Please try again, or type your question.')
            problem.__cause__ = error
            continue
        text = ' '.join(text.split())[:MAX_TRANSCRIPT]
        if not text or not re.search(r'\w', text):
            raise VoiceError('Rukh did not catch any words. Please try again a little closer to the microphone.')
        return Transcript(text, spoken_in in ENGLISH_NAMES and language.is_english(text))
    assert problem is not None
    raise problem


def spoken(text: str) -> str:
    """The reply as it should be read aloud: no source numbers, links or markdown."""
    value = re.sub(r'\[\d+\]', '', text or '')
    value = re.sub(r'https?://\S+', '', value)
    value = re.sub(r'[*_#`>|]+', '', value)
    value = re.sub(r'^\s*[-•]\s*', '', value, flags=re.MULTILINE)
    return ' '.join(value.split())
