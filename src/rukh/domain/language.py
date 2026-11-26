"""Which language a chat message is written in.

Rukh's chat (Ask Rukh and Talk to Rukh) works in English only. A message in another script (Urdu, Arabic, Hindi
and so on), in Roman Urdu (Urdu written in English letters) or in another language written in Latin letters gets one
fixed reply asking for English. Short and technical messages with no clear sign of another language count as
English, so a career name, a skill or a test name on its own is never refused.
"""

from __future__ import annotations

import re
import unicodedata

ENGLISH = 'en'
URDU = 'ur'  # Urdu, or any other language in Arabic script
ROMAN_URDU = 'roman'
OTHER = 'other'

# Roman Urdu words that are not English words. Words that are also English ("main", "to", "me") only count together
# with clear ones.
_ROMAN_CLEAR = frozenset({
    'kya', 'kia', 'kiya', 'hai', 'hain', 'hy', 'hoon', 'hun', 'mujhe', 'mjhe', 'mujhay', 'mujhko', 'kaise', 'kese',
    'kaisay', 'kaisi', 'kaun', 'konsa', 'kaunsa', 'kon', 'karun', 'karoon', 'karna', 'krna', 'karni', 'karne',
    'chahiye', 'chahye', 'chaiye', 'chahta', 'chahti', 'chahtay', 'nahi', 'nahin', 'nai', 'aap', 'mera', 'meri',
    'apna', 'apni', 'apne', 'liye', 'lye', 'kyun', 'kyon', 'kahan', 'kab', 'bohat', 'bahut', 'bht', 'zyada', 'sakta',
    'sakti', 'skta', 'sakte', 'hoga', 'hogi', 'yeh', 'woh', 'agar', 'lekin', 'magar', 'batao', 'btao', 'batain',
    'bataen', 'bataye', 'bataiye', 'parhai', 'padhai', 'naukri', 'nokri', 'kaam', 'seekhna', 'sikhna', 'seekhun',
    'banna', 'banne', 'banun', 'raha', 'rahi', 'rahe', 'gaya', 'gayi', 'tha', 'thi', 'ke', 'ki', 'ko', 'ka', 'aur',
    'abhi', 'phir', 'pehle', 'baad', 'acha', 'achi', 'achha', 'accha', 'shukriya', 'shukria', 'samajh', 'samjhao',
    'kar', 'karo', 'kren', 'karein', 'theek', 'thik', 'haal', 'hal', 'yaar', 'koi', 'kuch', 'sab', 'wala', 'wali',
    'mein', 'humein', 'hamein', 'tum', 'tumhara', 'aapka', 'apka', 'naam', 'kitna', 'kitni', 'kaisa',
})
_ROMAN_SHARED = frozenset({'main', 'me', 'he', 'se', 'to', 'na', 'ye', 'wo', 'ap', 'mere', 'hum', 'par', 'bhi',
                           'jab', 'tab'})
# English function words: their presence shows a message is English even when it borrows an Urdu word.
_ENGLISH = frozenset({
    'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'am', 'i', 'you', 'your', 'my', 'we', 'our', 'they',
    'their', 'she', 'her', 'his', 'it', 'its', 'this', 'that', 'these', 'those', 'what', 'which', 'who', 'whom', 'how',
    'why', 'when', 'where', 'should', 'can', 'could', 'would', 'will', 'shall', 'do', 'does', 'did', 'have', 'has',
    'had', 'for', 'of', 'in', 'on', 'at', 'with', 'about', 'from', 'into', 'and', 'or', 'but', 'if', 'not', 'no',
    'yes', 'please', 'want', 'need', 'tell', 'help', 'there', 'than', 'then', 'any', 'some', 'more', 'most', 'best',
    'good', 'better', 'get', 'become', 'learn', 'after', 'before', 'without', 'between', 'also', 'just', 'like',
    'know', 'thanks', 'thank', 'hello', 'hi', 'hey', 'all', 'much', 'many', 'very', 'so', 'too', 'only', 'first',
})
# Function words of other languages written in Latin letters (Spanish, French, German, Portuguese, Italian, Turkish,
# Indonesian and Malay). Words that are also English are left out.
_FOREIGN = frozenset({
    'que', 'qué', 'el', 'los', 'las', 'por', 'una', 'uno', 'cómo', 'como', 'cuál', 'cual', 'dónde', 'donde',
    'porque', 'pero', 'muy', 'también', 'gracias', 'hola', 'quiero', 'puedo', 'tengo', 'estudiar', 'trabajo',
    'carrera', 'le', 'les', 'des', 'est', 'je', 'vous', 'nous', 'avec', 'dans', 'sur', 'une', 'quel', 'quelle',
    'pourquoi', 'bonjour', 'merci', 'très', 'mais', 'oui', 'travail', 'métier', 'der', 'und', 'ist', 'ich', 'nicht',
    'wie', 'für', 'ein', 'eine', 'bitte', 'danke', 'hallo', 'arbeit', 'beruf', 'studium', 'não', 'você', 'obrigado',
    'olá', 'trabalho', 'il', 'che', 'sono', 'cosa', 'grazie', 'ciao', 'lavoro', 've', 'bir', 'bu', 'nasıl', 'için',
    'merhaba', 'teşekkürler', 'saya', 'untuk', 'bagaimana', 'terima', 'kasih', 'kerja', 'adalah', 'tidak', 'veux',
    'suis', 'mon', 'mes', 'devenir', 'ser', 'soy', 'estoy', 'necesito', 'ayuda', 'werden', 'kann', 'voglio', 'posso',
    'essere', 'quero', 'preciso', 'ajuda', 'istiyorum', 'nedir', 'mau', 'bisa', 'ingin',
})
# Accented words English borrows, which say nothing about the language.
_LOANWORDS = frozenset({'résumé', 'resumé', 'café', 'naïve', 'cliché', 'fiancé', 'fiancée', 'déjà', 'protégé'})
# Words used in English conversation in Pakistan that say nothing about the language: greetings and polite words.
_NEUTRAL = frozenset({
    'salam', 'salaam', 'assalam', 'assalamu', 'asalam', 'alaikum', 'alaykum', 'aleikum', 'walaikum', 'wa', 'o', 'aoa',
    'inshallah', 'insha', 'allah', 'mashallah', 'masha', 'jazakallah', 'jazak', 'bhai', 'ji', 'sir', 'madam', 'rukh',
})
_LINKS = re.compile(r'https?://\S+|www\.\S+|\S+@\S+\.\w+')
_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
_ARABIC_SCRIPT = re.compile(r'[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]')


def _latin(char: str) -> bool:
    return unicodedata.name(char, '').startswith('LATIN')


def detect(text: str) -> str:
    """ENGLISH, URDU (Arabic script), ROMAN_URDU or OTHER for one message."""
    value = _LINKS.sub(' ', text or '')
    letters = [c for c in value if c.isalpha()]
    if not letters:
        return ENGLISH
    foreign_letters = [c for c in letters if not _latin(c)]
    if len(foreign_letters) >= 3 and len(foreign_letters) / len(letters) >= 0.3:
        return URDU if _ARABIC_SCRIPT.search(value) else OTHER
    words = [w.lower() for w in _WORD.findall(value) if all(_latin(c) for c in w)]
    words = [w for w in words if w not in _NEUTRAL]
    if not words:
        return ENGLISH
    english = sum(1 for w in words if w in _ENGLISH)
    clear = sum(1 for w in words if w in _ROMAN_CLEAR)
    shared = sum(1 for w in words if w in _ROMAN_SHARED)
    foreign = sum(1 for w in words if w in _FOREIGN or (not w.isascii() and w not in _LOANWORDS))
    if clear >= 2 and clear >= english:
        return ROMAN_URDU
    if clear >= 1 and english == 0 and (shared >= 1 or len(words) <= 3):
        return ROMAN_URDU
    if foreign >= 2 and foreign > english:
        return OTHER
    if foreign >= 1 and english == 0 and len(words) <= 2:
        return OTHER
    return ENGLISH


def is_english(text: str) -> bool:
    return detect(text) == ENGLISH
