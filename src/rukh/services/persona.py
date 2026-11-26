"""Who Rukh is, what Rukh talks about, and the language it talks in.

Rukh is a career guide that chats in English. Greetings, "how are you", "who are you", thanks and goodbyes get a short
reply straight away, without any AI service. Questions about other subjects (sport, films, food, politics, religion
and so on) get one fixed reply saying what Rukh can help with, and a message in another language (Urdu, Roman Urdu or
any other) gets one fixed reply asking for English. Anything that is not clearly one or the other goes to Ask Rukh,
whose model is told the same rules.
"""

from __future__ import annotations

import re

from rukh.services.knowledge import mentioned_careers

# Small talk

_SALAM = (r'as+al+a+m+\s*(?:o|u|-o-|o-)?\s*a?l[ae]i?k+u?m+|assalam\w*|a?salam|slam|aoa|a\.o\.a|salaam')
_PATTERNS: tuple[tuple[str, str], ...] = (
    ('identity', r"who\s+are\s+(?:you|u)|what\s+are\s+(?:you|u)|what(?:'s|\s+is)\s+your\s+name|your\s+name|"
                 r'introduce\s+yourself|what\s+can\s+(?:you|u)\s+do|how\s+can\s+(?:you|u)\s+help(?:\s+me)?|'
                 r'are\s+(?:you|u)\s+(?:a\s+)?(?:bot|robot|ai|human|real)'),
    ('wellbeing', r"how\s+are\s+(?:you|u|things)|how\s+r\s+u|how(?:'s|\s+is)\s+it\s+going|how\s+do\s+you\s+do|"
                  r"how\s+have\s+you\s+been|what'?s\s+up|wassup|sup"),
    ('thanks', r'thanks?(?:\s+(?:you|u|a\s+lot|so\s+much))?|thank\s+(?:you|u)|thx|thnx|ty|jazak\s*allah\w*'),
    ('bye', r'(?:good\s*)?bye|see\s+(?:you|u|ya)|take\s+care|good\s*night|allah\s+hafiz|khuda\s+hafiz'),
    ('greeting', _SALAM + r'|hello|hellow|helo|hi|hii+|hey|hiya|good\s+(?:morning|afternoon|evening|day)'),
    ('ack', r'ok|okay|okk+|k|great|nice|cool|got\s+it|fine|alright|sure|perfect'),
)
_ALL = re.compile(r'(?<![\w])(?:' + '|'.join(rf'(?:{pattern})' for _, pattern in _PATTERNS) + r')(?![\w])',
                  re.IGNORECASE)
_KIND = [(kind, re.compile(rf'(?<![\w]){pattern}(?![\w])', re.IGNORECASE)) for kind, pattern in _PATTERNS]
_SALAM_RE = re.compile(rf'(?<![\w])(?:{_SALAM})(?![\w])', re.IGNORECASE)
# Words that can sit around small talk without making it a question: names for Rukh, polite words and the like.
_FILLER = {
    'rukh', 'dear', 'bro', 'brother', 'sis', 'bhai', 'ji', 'sir', 'madam', 'mam', 'maam', 'there', 'please', 'plz',
    'pls', 'again', 'very', 'much', 'so', 'a', 'lot', 'and', 'o', 'oh', 'the', 'to', 'you', 'u', 'all', 'everyone',
    'friend', 'buddy', 'well', 'today', 'my', 'is', 'it', 'its',
}
_TOKEN = re.compile(r"[\w']+")
_PRIORITY = ('identity', 'wellbeing', 'thanks', 'bye', 'greeting', 'ack')


def small_talk(text: str) -> str | None:
    """'identity', 'wellbeing', 'thanks', 'bye', 'greeting' or 'ack' when the whole message is small talk; None when
    it also asks something, so a question that starts with a greeting is still answered properly."""
    value = (text or '').strip()
    if not value or len(value) > 120:
        return None
    rest = _ALL.sub(' ', value.lower())
    if any(token not in _FILLER for token in _TOKEN.findall(rest)):
        return None
    found = {kind for kind, pattern in _KIND if pattern.search(value)}
    return next((kind for kind in _PRIORITY if kind in found), None)


def has_salam(text: str) -> bool:
    return _SALAM_RE.search(text or '') is not None


SALAM_BACK = 'Wa alaikum assalam.'
INTRO = 'I’m Rukh, your career guide. How can I help you today with your career, studies or scholarships?'
REPLIES = {
    'wellbeing': 'I’m doing well, thank you for asking. I’m Rukh, your career guide. I can help with careers, skills, '
                 'studies, scholarships, CVs and interviews. What would you like help with today?',
    'identity': 'I’m Rukh, a career guide for students and graduates in Pakistan. I can help you choose a career, plan '
                'the skills to learn, find scholarships that suit you, improve your CV and prepare for interviews. '
                'What would you like to start with?',
    'thanks': 'You’re welcome. Ask me anything else about your career, studies or scholarships whenever you need.',
    'bye': 'Goodbye, and best of luck. Come back whenever you need help with your career.',
    'ack': 'Great. What would you like to ask next about your career, studies or scholarships?',
}
# The fixed reply to anything outside careers and studies.
REFUSAL = ('Sorry, that topic is outside what I can help with. I’m Rukh, and I only help with careers, skills, '
           'studies, scholarships, CVs and interviews. Ask me anything about your career or studies.')
# The fixed reply to a message in any language other than English.
ENGLISH_ONLY = ('Sorry, I can only chat in English. Please ask your question in English, and I’ll be glad to help '
                'with your career, skills, studies, scholarships, CV or interviews.')
# When no AI model is available and Rukh's own information has nothing on the question.
UNSURE = ('I could not find that in Rukh’s information. I can help with careers, skills, studies, scholarships, CVs '
          'and interviews, so try asking about one of these. For personal advice, visit your university’s career '
          'office.')


def reply(kind: str, text: str = '') -> str:
    """Rukh's answer to small talk. A salam is always returned first."""
    salam = has_salam(text)
    if kind == 'greeting':
        return f'{SALAM_BACK if salam else "Hello."} {INTRO}'
    answer = REPLIES.get(kind, REPLIES['ack'])
    return f'{SALAM_BACK} {answer}' if salam else answer


# Topic

# Words that show a question is about careers or studies. Generous on purpose: a match only means "do not refuse
# straight away"; the model still keeps to the subject.
_ON_TOPIC = re.compile(
    r'(?<![\w])(?:'
    r'careers?|jobs?|work\w*|employ\w*|hir(?:e|ing|ed)|recruit\w*|internships?|interns?|salar\w*|pay|paid|earn\w*|'
    r'income|freelanc\w*|fiverr|upwork|business\w*|startups?|entrepreneur\w*|skills?|learn\w*|courses?|certific\w*|'
    r'training|bootcamps?|stud(?:y|ies|ying|ent|ents)|educat\w*|universit\w*|uni|colleges?|schools?|degrees?|'
    r'bachelor\w*|masters?|master’s|bs|bsc|ms|msc|mba|bba|mphil|phd|diploma|admissions?|appl(?:y|ying|ication\w*)|'
    r'semesters?|gpa|cgpa|marks|grades?|matric|fsc|ics|icom|intermediate|o\s*levels?|a\s*levels?|entry\s+tests?|'
    r'mdcat|ecat|nts|gat|gre|gmat|sat|ielts|toefl|pte|duolingo|scholarships?|fellowships?|funded|funding|abroad|'
    r'visa|hec|cv|resumes?|cover\s+letters?|portfolio\w*|linkedin|interview\w*|ats|sop|statements?|references?|'
    r'recommendation\w*|referees?|attest\w*|apostille|ibcc|mofa|roadmap|match\s+scores?|my\s+match\w*|top\s+match\w*|'
    r'rukh|profession\w*|fields?|chevening|fulbright|erasmus|daad|commonwealth|eiffel|gks|mext|stipendium|burslari|'
    r'industr\w*|compan\w*|office|manager\w*|engineer\w*|develop\w*|programm\w*|coding|code|software|data|ai|'
    r'machine\s+learning|doctor\w*|mbbs|teach\w*|nurs\w*|account\w*|lawyer\w*|law|design\w*|marketing|finance|'
    r'bank\w*|government|css|ppsc|fpsc|future|goals?|exams?|tests?|promotion|boss|team|resign\w*|notice\s+period'
    r')(?![\w])', re.IGNORECASE)
# Clear signs of another subject. Only used when nothing above matched.
_OFF_TOPIC = re.compile(
    r'(?<![\w])(?:'
    r'weather|temperature|rain\w*|forecast|cricket|football|fifa|psl|world\s+cup|score|movies?|films?|dramas?|'
    r'songs?|music|singers?|actors?|actress\w*|celebrit\w*|netflix|anime|cartoons?|recipes?|cook\w*|food|biryani|'
    r'restaurants?|jokes?|funny|poems?|poetry|shayari|ghazal|love|lover|girlfriend|boyfriend|crush|dating|marriage|'
    r'marry|wedding|rishta|relig\w*|islam\w*|namaz|prayers?|quran|hadith|sect|sects|god|allah|politic\w*|elections?|'
    r'prime\s+minister|president|pti|pmln|pml-n|ppp|news|horoscope|zodiac|astrolog\w*|games?|gaming|pubg|fortnite|'
    r'free\s+fire|minecraft|sex\w*|symptoms?|fever|headache|disease|medicine\s+for|tablets?|diet|weight\s+loss|crypto\w*|'
    r'bitcoin|betting|bets?|lottery|gambl\w*|capital\s+of|who\s+won|fashion|makeup|hair\w*|cars?|bikes?'
    r')(?![\w])', re.IGNORECASE)


def on_topic(text: str) -> bool | None:
    """True when a question is plainly about careers or studies, False when it is plainly about something else, and
    None when it is not clear (the model decides then)."""
    value = text or ''
    if _ON_TOPIC.search(value) or mentioned_careers(value):
        return True
    if _OFF_TOPIC.search(value):
        return False
    return None
