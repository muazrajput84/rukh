"""Round 3 (October 2026): AI skills and careers, the Talk to Rukh button and Hands-free switch, the Roadmap journey
animation, and going live (health check, Render settings, data folder)."""

import json
import re
from pathlib import Path
from typing import Any

from nicegui.testing import User

from rukh.db.seed import load_starter
from rukh.domain.skills import SkillEntry, SkillIndex
from rukh.services import admin, auth, documents
from rukh.services import roadmap as road
from rukh.ui.pages.roadmap import journey
from test_ui import sign_in_demo

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'src' / 'rukh' / 'ui' / 'static'
NEW_CAREERS = ('generative-ai-engineer', 'applied-scientist', 'ai-solutions-architect', 'ml-platform-engineer',
               'conversational-ai-engineer', 'speech-ml-engineer', 'recommender-systems-engineer',
               'ai-governance-specialist', 'ai-security-specialist', 'data-product-manager', 'analytics-engineer')


def _index() -> SkillIndex:
    return SkillIndex(SkillEntry(s['key'], s['label'], s.get('kind', 'technical'), tuple(s.get('aliases', [])))
                      for s in load_starter('skills.json')['skills'])


# Skills


def test_ai_tools_resolve_to_their_own_skills() -> None:
    index = _index()
    expected = {
        'LangChain': 'langchain', 'llama index': 'llamaindex', 'sklearn': 'scikit-learn', 'PySpark': 'spark',
        'MLflow': 'experiment-tracking', 'vLLM': 'llm-serving', 'QLoRA': 'fine-tuning', 'function calling':
        'tool-calling', 'model context protocol': 'tool-calling', 'RLHF': 'rlhf', 'embeddings': 'embeddings',
        'artificial intelligence': 'artificial-intelligence', 'airflow': 'workflow-orchestration',
        'kafka': 'data-streaming', 'xgboost': 'gradient-boosting', 'hugging face': 'hugging-face',
        'red teaming': 'ai-security', 'quantization': 'model-optimisation', 'streamlit': 'ai-app-prototyping',
        'pandas': 'pandas', 'chatbot': 'conversational-ai', 'EU AI Act': 'ai-governance', 'tflite': 'edge-ai',
        'CUDA': 'gpu-cuda', 'genai': 'generative-ai', 'stable diffusion': 'diffusion-models', 'dbt': 'dbt',
        'langgraph': 'ai-agents', 'sagemaker': 'cloud-ai-services', 'kubeflow': 'ml-pipelines',
        'mcp': 'tool-calling', 'مصنوعی ذہانت': 'artificial-intelligence',
    }
    for typed, key in expected.items():
        found = index.resolve(typed)
        assert found is not None and found.key == key, typed


def test_every_skill_is_used_and_every_link_is_valid() -> None:
    skills = load_starter('skills.json')['skills']
    keys = {s['key'] for s in skills}
    used = {s['key'] for o in load_starter('occupations.json')['occupations'] for s in o['skills']}
    used |= {k for d in load_starter('disciplines.json')['disciplines'] for k in d['skills']}
    new = [s['key'] for s in skills if s.get('source') == 'starter-2026-10' and s['key'] in {
        'generative-ai', 'fine-tuning', 'tool-calling', 'guardrails', 'ai-security', 'ai-governance', 'dbt'}]
    assert len(new) == 7 and all(k in used for k in new)
    for skill in skills:
        assert skill['label'] == skill['label'].strip() and skill['aliases'] == [a.strip() for a in skill['aliases']]
        assert all(target in keys and target != skill['key'] for target in skill.get('related', {}))
    for res in load_starter('resources.json')['resources']:
        assert res['skill'] in keys and res['url'].startswith('https://'), res['key']
    keys_seen = [r['key'] for r in load_starter('resources.json')['resources']]
    assert len(keys_seen) == len(set(keys_seen))
    for project in load_starter('projects.json')['projects']:
        assert all(k in keys for k in project['skills']), project['key']


def test_words_that_are_not_ai_skills_in_a_cv_are_not_taken_for_them() -> None:
    index = _index()
    names = index.names()
    text = ('School prefect and head of the gymnasium team. Organised an Eid feast. Virtual assistant for a local shop '
            'and content moderation. Made a video clip of the event. Studied the Prophet’s life. Pruning trees.')
    assert documents.find_skills(text, names) == []
    cv = 'Built a RAG chatbot with LangChain, FAISS and FastAPI; fine-tuned with LoRA; tracked runs in MLflow.'
    found = documents.find_skills(cv, names)
    for key in ('langchain', 'vector-databases', 'rest-api', 'fine-tuning', 'experiment-tracking', 'conversational-ai'):
        assert key in found, key


def test_ai_programme_students_are_offered_the_modern_ai_skills() -> None:
    programmes = {d['key']: d for d in load_starter('disciplines.json')['disciplines']}
    ai = programmes['artificial-intelligence']['skills']
    for key in ('artificial-intelligence', 'transformers', 'fine-tuning', 'embeddings', 'tool-calling', 'pandas'):
        assert key in ai
    assert 'artificial-intelligence' in programmes['computer-science']['skills']
    assert len(ai) == len(set(ai))


# Careers


def test_new_careers_are_complete_and_ready(db: None) -> None:
    occupations = {o['key']: o for o in load_starter('occupations.json')['occupations']}
    projects = load_starter('projects.json')['projects']
    bank = load_starter('skill_questions.json')['skills']
    for key in NEW_CAREERS:
        occ = occupations[key]
        assert occ.get('new') is True and 9 <= len(occ['skills']) <= 11, key
        assert all(s['key'] in bank for s in occ['skills'] if s['essential']), key
        assert any(key in p['careers'] for p in projects), key
        assert not re.search(r'\d+ ?%|\bmillion\b|\bbillion\b|salary|PKR|Rs\.?\s?\d', occ['summary']), key
    rows = {r.key: r for r in admin.careers_table()}
    assert all(rows[key].ready for key in NEW_CAREERS), [k for k in NEW_CAREERS if not rows[k].ready]


def test_new_careers_have_a_roadmap(db: None) -> None:
    user_id = auth.create_guest().id or 0
    for key in ('generative-ai-engineer', 'analytics-engineer', 'ai-security-specialist'):
        plan = road.build(user_id, key)
        assert plan is not None and plan.occupation.key == key and plan.total >= 4


# Roadmap journey


class _Stage:
    def __init__(self, title: str, size: int, done: int) -> None:
        self.title, self.tasks, self.done = title, [object()] * size, done


class _Occ:
    title = 'AI Engineer'


class _Plan:
    def __init__(self, stages: list[_Stage]) -> None:
        self.stages = stages
        self.occupation = _Occ()
        self.total = sum(len(s.tasks) for s in stages)
        self.done = sum(s.done for s in stages)


async def test_journey_marks_a_stage_done_only_when_it_is_finished(user: User) -> None:
    from nicegui import ui

    plan = _Plan([_Stage('Core Skills', 2, 0), _Stage('Extra Skills', 2, 0), _Stage('Job Ready', 4, 3)])
    boxes: list[ui.element] = []

    @ui.page('/journey-test')
    def _page() -> None:
        with ui.element() as first:
            assert journey(plan) == 3 / 8  # type: ignore[arg-type]
        with ui.element() as second:
            journey(plan, previous=0.25)  # type: ignore[arg-type]
        boxes.extend([first, second])

    await user.open('/journey-test')
    for name in ('Core Skills', 'Extra Skills', 'Job Ready', 'Start', 'AI Engineer', 'You are here'):
        await user.should_see(name)
    first, second = (box.default_slot.children[0] for box in boxes)
    assert 'is-moving' not in first.classes and 'is-moving' in second.classes
    assert first.style['--rz-p0'] == '0.0000' and second.style['--rz-p0'] == '0.2500'
    assert first.style['--rz-p'] == '0.3750'
    stops = [e for e in first.default_slot.children if 'rz-journey__stop' in e.classes]
    # Start is always reached; Core Skills and Extra Skills are not finished, so their stops stay open.
    assert ['is-done' in e.classes for e in stops] == [True, False, False, False]


def test_journey_animation_keeps_the_marker_centred() -> None:
    css = (STATIC / 'rukh.css').read_text(encoding='utf-8')
    here = re.search(r'\.rz-journey__here \{([^}]*)\}', css)
    assert here and 'translate: -50% -50%' in here.group(1) and 'transform:' not in here.group(1)
    pin = re.search(r'@keyframes rzPin \{([^\n]*)\n', css)
    assert pin and 'scale: 0' in pin.group(1) and 'transform' not in pin.group(1)
    assert '@keyframes rzJourney' in css and 'stroke-dasharray: var(--rz-p) 2' in css
    assert 'clipPath' not in (ROOT / 'src' / 'rukh' / 'ui' / 'pages' / 'roadmap.py').read_text(encoding='utf-8')


# Talk to Rukh


def test_voice_button_is_small_and_names_itself_only_on_hover() -> None:
    css = (STATIC / 'pages' / 'chat.css').read_text(encoding='utf-8')
    fab = re.search(r'\.rz-voice-fab \{([^}]*)\}', css)
    assert fab and 'width: 48px' in fab.group(1) and 'height: 48px' in fab.group(1)
    label = re.search(r'\.rz-voice-fab__label \{([^}]*)\}', css)
    assert label and 'opacity: 0' in label.group(1)
    assert '.rz-voice-fab:hover .rz-voice-fab__label, .rz-voice-fab:focus-visible .rz-voice-fab__label' in css
    assert 'rzFabHalo 1800ms ease-out 1600ms 2' in css  # two gentle pulses, then still


async def test_hands_free_and_read_aloud_sit_in_the_options_menu(user: User) -> None:
    await sign_in_demo(user)
    user.find(marker='voice-open').click()
    await user.should_not_see(marker='voice-hands')  # tucked away until the options button is pressed
    user.find(marker='voice-options').click()
    await user.should_see(marker='voice-hands')
    await user.should_see(marker='voice-speak')
    switch = next(iter(user.find(marker='voice-hands').elements))
    chain = []
    node = switch
    while node is not None:
        chain.append(node.classes)
        node = node.parent_slot.parent if node.parent_slot else None
    assert any('rz-voice__menu' in c for c in chain) and not any('rz-composer' in c for c in chain)
    assert 'rz-switch--sm' in switch.classes and switch.props['aria-checked'] == 'true'
    row = switch.parent_slot.parent  # type: ignore[union-attr]
    assert 'rz-voice__option' in row.classes and row.props['title'] == 'Rukh listens again after each answer'
    user.find(marker='voice-hands').click()
    assert next(iter(user.find(marker='voice-hands').elements)).props['aria-checked'] == 'false'


# Going live


async def test_health_check_is_light_and_open() -> None:
    from rukh.ui import middleware

    reached: list[str] = []

    async def app(scope: Any, receive: Any, send: Any) -> None:
        reached.append(scope['path'])  # pages, sessions and limits all live behind this

    async def call(method: str, host: str) -> tuple[int, dict[str, str], bytes]:
        sent: list[dict[str, Any]] = []

        async def receive() -> dict[str, Any]:
            return {'type': 'http.request', 'body': b'', 'more_body': False}

        async def send(message: dict[str, Any]) -> None:
            sent.append(message)

        scope = {'type': 'http', 'scheme': 'https', 'method': method, 'path': '/health',
                 'headers': [(b'host', host.encode())]}
        await middleware.SecurityMiddleware(app)(scope, receive, send)
        return sent[0]['status'], {k.decode(): v.decode() for k, v in sent[0]['headers']}, sent[1]['body']

    for _ in range(80):  # never rate limited, and answered for Render's internal address too
        status, headers, body = await call('GET', '10.0.0.7:10000')
        assert status == 200 and json.loads(body) == {'status': 'ok'}
    assert headers['cache-control'] == 'no-store' and headers['x-frame-options'] == 'DENY'
    status, _, body = await call('HEAD', 'rukh.onrender.com')
    assert status == 200 and body == b''
    assert reached == []


def test_render_blueprint_uses_the_current_setting_names() -> None:
    blueprint = (ROOT / 'render.yaml').read_text(encoding='utf-8')
    assert 'RUKH_ADMIN_PASSWORD' in blueprint and 'RUKH_OWNER_PASSWORD' not in blueprint
    assert 'RUKH_ADMIN_EMAIL' in blueprint and 'RUKH_GEMINI_API_KEY' in blueprint
    assert 'healthCheckPath: /health' in blueprint
    assert 'RUKH_DATA_DIR' in blueprint  # a persistent disk can be pointed at with this setting
    script = (ROOT / 'scripts' / 'start-server.sh').read_text(encoding='utf-8')
    assert 'RUKH_OWNER_PASSWORD' not in script and 'RUKH_ADMIN_PASSWORD' in script
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert 'RUKH_OWNER_PASSWORD' not in readme and '/health' in readme
