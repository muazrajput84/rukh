"""Home: where the person stands on their path, and what to do next.

Mostly career guidance (journey, readiness, next steps, matches and skill gaps), then getting hired and study abroad,
then Ask Rukh. Every number comes from the person's own data; nothing here is sample data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING
from urllib.parse import quote

from nicegui import ui

from rukh.db.seed import catalog_label
from rukh.services import (
    applications,
    ats,
    cover,
    interests,
    interview,
    linkedin,
    matching,
    onboarding,
    photos,
    profiles,
    readiness,
    roadmap,
    scholarships,
    vault,
)
from rukh.services import resume as resume_service
from rukh.services.catalog import get_catalog
from rukh.ui import session
from rukh.ui.components import (
    PKT,
    alert,
    box,
    count,
    field,
    fit_label,
    fit_legend,
    icon,
    link,
    link_button,
    ring,
    score_fill,
    score_text,
    text,
    track,
)
from rukh.ui.safety import attr
from rukh.ui.shell import initials

if TYPE_CHECKING:
    from rukh.domain.scoring import MatchResult
    from rukh.ui.shell import AppShell

MIN_SKILLS = onboarding.MIN_SKILLS
# Icon colours for lists, one after another from the Rukh blue palette.
TONES = ('blue', 'indigo', 'sky', 'royal', 'cyan')
ASKS = ('What should I learn first?', 'What does a Forward Deployed Engineer do?',
        'Can I apply to Erasmus Mundus this year?', 'How do I find a paid AI internship?')


@dataclass(frozen=True, slots=True)
class Step:
    title: str
    note: str
    target: str
    icon: str
    dest: str


@dataclass(frozen=True, slots=True)
class Stage:
    title: str
    note: str
    done: bool
    target: str


@dataclass
class State:
    """Everything Home needs, gathered once per visit."""

    user_id: int
    name: str
    guest: bool
    plan: str
    ranking: matching.Ranking
    target_key: str | None
    skills: int
    degrees: int
    interest: interests.InterestState
    plan_view: roadmap.Roadmap | None
    ready: readiness.Readiness | None
    last_ats: tuple | None
    interviews: tuple[int, float | None]
    linkedin: linkedin.Check | None
    stage_counts: dict[str, int]
    app_stats: applications.Stats
    has_resume: bool
    letter_gaps: int | None
    headline: str = ''
    semester: str = ''
    education: profiles.EducationView | None = None
    photo: str | None = None
    returning: bool = False  # signed in before, so Home says "Welcome back" rather than "Welcome"

    @property
    def target_result(self) -> MatchResult | None:
        if not self.ranking.ready or not self.ranking.results:
            return None
        found = self.ranking.find(self.target_key) if self.target_key else None
        return found[1] if found else self.ranking.results[0]


def _programmes(count: int) -> str:
    return f'{count} programme' if count == 1 else f'{count} programmes'


def first_name(name: str) -> str:
    return name.split()[0] if name.split() else name


def _state(shell: AppShell) -> State:
    user = shell.user
    assert user.id is not None
    uid = user.id
    ranking = matching.rank_for_user(uid)
    target = profiles.target_key(user)
    return State(
        user_id=uid, name=user.name, guest=user.is_guest, plan=user.plan, ranking=ranking, target_key=target,
        skills=len([s for s in profiles.list_skills(uid) if s.matched]), degrees=len(profiles.list_education(uid)),
        interest=interests.get_state(uid), plan_view=roadmap.build(uid) if ranking.ready else None,
        ready=readiness.readiness(uid) if ranking.ready else None, last_ats=ats.latest(uid),
        interviews=interview.summary(uid), linkedin=linkedin.latest(uid),
        stage_counts=applications.stage_counts(uid), app_stats=applications.stats(uid),
        has_resume=resume_service.get(uid)[2], letter_gaps=_letter_gaps(uid),
        headline=user.headline, semester=user.semester or '', education=next(iter(profiles.list_education(uid)), None),
        photo=photos.photo_url(uid, 256), returning=user.sign_ins > 1,
    )


def _letter_gaps(user_id: int) -> int | None:
    """Bracketed gaps left in the latest cover letter, or None when there is no letter yet."""
    letter = cover.latest(user_id)
    return cover.measure(letter.text).gaps if letter else None


# Journey


def journey(s: State) -> list[Stage]:
    profile_done = s.skills >= MIN_SKILLS and s.degrees > 0
    if profile_done:
        profile_note = f'{s.skills} skills and {s.degrees} degree{"s" if s.degrees != 1 else ""} added'
    else:
        missing = []
        if s.skills < MIN_SKILLS:
            more = MIN_SKILLS - s.skills
            missing.append(f'{more} more skill{"s" if more != 1 else ""}')
        if s.degrees == 0:
            missing.append('your education')
        profile_note = 'Add ' + ' and '.join(missing)
    state = s.interest
    if state.has_result and state.code:
        interest_note = f'Your interest code is {state.code}'
    elif state.answered:
        interest_note = f'{state.answered} of {len(state.answers)} answered'
    else:
        interest_note = '30 short statements, about five minutes'

    plan = s.plan_view
    result = s.target_result
    if plan is not None and result is not None:
        have = sum(1 for c in result.coverage if c.complete)
        total = len(result.coverage)
        skills_done = plan.essential_total > 0 and plan.essential_have >= plan.essential_total
        role = plan.occupation.title
        skills_note = f'{have} of {total} skills for {role}'
    else:
        skills_done, skills_note = False, 'Choose a career to see the skills to learn'

    ats_score = s.last_ats[0].score if s.last_ats else 0
    finished, average = s.interviews
    ready_done = s.has_resume and ats_score >= 80 and finished > 0 and (average or 0) >= 3.5
    ready_note = 'Resume, LinkedIn and interview practice'
    sent = sum(s.stage_counts.get(k, 0) for k in ('applied', 'interview', 'offer'))
    applied_scholarships = sum(1 for v in scholarships.saved(s.user_id).values() if v.status in ('applied', 'result'))
    apply_done = sent + applied_scholarships > 0
    if apply_done:
        parts = []
        if sent:
            parts.append(f'{sent} job application{"s" if sent != 1 else ""} sent')
        if applied_scholarships:
            parts.append(f'{applied_scholarships} scholarship{"s" if applied_scholarships != 1 else ""} applied')
        apply_note = ', '.join(parts)
    else:
        apply_note = 'Jobs, internships and scholarships'
    return [
        Stage('Profile', profile_note, profile_done, '/profile'),
        Stage('Interest Test', interest_note, state.has_result, '/interests'),
        Stage('Build skills', skills_note, skills_done, '/roadmap'),
        Stage('Get job-ready', ready_note, ready_done, '/ats' if not ready_done else '/interview'),
        Stage('Apply', apply_note, apply_done, '/applications'),
    ]


def current_stage(stages: list[Stage]) -> int:
    """The first stage not done, from 1 to 5; 5 when everything is done."""
    for index, stage in enumerate(stages, start=1):
        if not stage.done:
            return index
    return len(stages)


# Next steps


def next_steps(s: State) -> list[Step]:
    catalog = get_catalog()
    steps: list[Step] = []
    if s.skills < MIN_SKILLS:
        more = MIN_SKILLS - s.skills
        steps.append(Step(f'Add {more} more skill{"s" if more != 1 else ""}',
                          f'Matches use the skills you list. You have {s.skills} so far.', '/profile', 'profile',
                          'Profile'))
    if not s.interest.has_result:
        note = (f'Continue where you stopped: {s.interest.answered} of {len(s.interest.answers)} answered.'
                if s.interest.answered else '30 short statements, about five minutes.')
        steps.append(Step('Take the Interest Test', note, '/interests', 'interests', 'Interest Test'))
    if s.degrees == 0:
        steps.append(Step('Add your education', 'Used for Education fit in every Match Score.', '/profile',
                          'education', 'Profile'))
    result = s.target_result
    if result is not None:
        detail = matching.detail(result, s.ranking.profile)
        if detail.next_skill:
            ns = detail.next_skill
            label = catalog.skills[ns.key].inline if ns.key in catalog.skills else ns.label
            steps.append(Step(f'Learn {label}', f'Your best next skill. Raises {result.occupation.title} from '
                              f'{round(ns.score_before)} to {round(ns.score_after)}.', '/roadmap', 'roadmap',
                              'Roadmap'))
        if not s.target_key:
            steps.append(Step('Choose a target career', 'Pick one of your matches to focus on.', '/matches',
                              'target', 'Matches'))
    if s.ranking.ready:
        role = result.occupation.title if result else 'your target'
        if not s.has_resume:
            steps.append(Step('Build your resume', 'Pre-filled from your profile. Export it as PDF or Word.',
                              '/resume', 'resume', 'Resume'))
        elif s.last_ats is None:
            steps.append(Step('Check your resume against a job post', 'See the keywords a tracking system looks '
                              'for.', '/ats', 'ats', 'ATS Check'))
        elif s.last_ats[0].fixes and s.last_ats[0].score < 85:
            fixes = len(s.last_ats[0].fixes)
            where = f' for {_article(s.last_ats[2])} {s.last_ats[2]} post' if s.last_ats[2] else ''
            steps.append(Step(f'Fix {fixes} issue{"s" if fixes != 1 else ""} in your resume',
                              f'ATS score {s.last_ats[0].score}{where}. {s.last_ats[0].fixes[0].title}.', '/ats',
                              'ats', 'ATS Check'))
        finished, average = s.interviews
        if finished == 0:
            steps.append(Step('Practise an interview', f'Eight questions for {role}, about 20 minutes.', '/interview',
                              'interview', 'Interview Room'))
        elif (average or 0) < 4.2:
            steps.append(Step('Practise a technical interview', f'Eight questions for {role}, about 20 minutes. Your '
                              f'average so far is {average:.1f} of 5.' if average else
                              f'Eight questions for {role}, about 20 minutes.', '/interview', 'interview',
                              'Interview Room'))
        if s.linkedin is None:
            steps.append(Step('Check your LinkedIn profile', 'Paste your headline and About to see what to fix.',
                              '/resume?tab=linkedin', 'profile', 'Resume'))
        elif s.linkedin.issues:
            steps.append(Step(_linkedin_title(s.linkedin.issues[0]), f'{s.linkedin.passed} of {s.linkedin.total} '
                              'checks pass in your last LinkedIn check.', '/resume?tab=linkedin', 'profile',
                              'Resume'))
        stats = s.app_stats
        if stats.follow_up_due:
            due = stats.follow_up_due
            steps.append(Step(f'Follow up on {due} application{"s" if due != 1 else ""}',
                              'The next step date has come. A short, polite message helps.', '/applications',
                              'applications', 'Applications'))
        else:
            sent = sum(s.stage_counts.get(k, 0) for k in ('applied', 'interview', 'offer'))
            if sent < 5 and s.plan != 'study':
                steps.append(Step('Apply to three internships or graduate roles', f'{sent} sent so far. Track each '
                                  'one on the Applications board.', '/applications', 'applications',
                                  'Applications'))
    if s.plan in ('study', 'both', 'unsure'):
        saved = scholarships.saved(s.user_id)
        if not saved:
            steps.insert(min(2, len(steps)), Step('Save scholarships you can apply for',
                                                  'See your fit for each programme and track your documents.',
                                                  '/scholarships', 'scholarships', 'Scholarships'))
    if len(steps) < 2:
        steps.append(Step('Review your matches', 'See why each career fits and what to learn next.', '/matches',
                          'matches', 'Matches'))
    return steps[:5]


def _article(word: str) -> str:
    return 'an' if word[:1].lower() in 'aeiou' else 'a'


def _linkedin_title(issue: str) -> str:
    lowered = issue.lower()
    if 'headline' in lowered:
        return 'Update your LinkedIn headline'
    if 'about' in lowered:
        return 'Improve your LinkedIn About section'
    if 'date' in lowered:
        return 'Match your LinkedIn dates to your resume'
    if 'phone' in lowered or 'contact' in lowered or 'email' in lowered:
        return 'Remove contact details from LinkedIn About'
    return 'Improve your LinkedIn experience'


# Page


def page(shell: AppShell) -> None:
    ui.page_title('Home · Rukh')
    if shell.user.is_admin:
        # Administrators have no student journey; their home is the Admin Console.
        ui.navigate.to('/admin')
        return
    s = _state(shell)
    catalog = get_catalog()
    result = s.target_result
    target_title = result.occupation.title if result else ''

    with box('rz-page'):
        _profile_banner(s, target_title if result else '')

        if s.guest:
            with box('rz-in'), alert('You’re using a guest session. It is deleted after 24 hours. '
                                     'Create an account in Settings to keep your profile.', 'info'):
                link('Create Account', '/settings?section=account').classes('rz-push').style(
                    'font-size: 13px; font-weight: 600; white-space: nowrap')

        _journey(s)
        _kpis(s)
        with box('rz-split rz-in rz-d3'):
            _steps(s)
            _matches(s)
        with box('rz-split rz-split--even rz-in rz-d4'):
            _skill_gaps(s)
            _get_hired(s)
        _study_abroad(s)
        _ask()
        _footer(len(catalog.occupations))


PLAN_CHIPS = {'job': 'A job', 'study': 'Study abroad', 'both': 'A job and study abroad', 'unsure': 'Not sure yet'}


def _year_chips(s: State) -> list[tuple[str, str]]:
    """Where the person is in their degree: the semester, or graduated, and the year they finish."""
    chips = []
    if s.semester == 'Graduated':
        chips.append(('Status', 'Graduated'))
    elif s.semester:
        chips.append(('Semester', s.semester))
    edu = s.education
    if edu and edu.in_progress and edu.end_year and s.semester != 'Graduated':
        chips.append(('Graduating', str(edu.end_year)))
    return chips


def _profile_banner(s: State, target_title: str) -> None:
    """Whose profile is open: photo, name, headline and university, with the plan at a glance."""
    with box('rz-hero rz-in', 'header').mark('home-profile'):
        with box('rz-hero__band'):
            text(_today(), 'rz-hero__date')
        with box('rz-hero__body'):
            if s.photo:
                ui.image(s.photo).classes('rz-hero__photo').props('alt=""').mark('home-photo')
            else:
                text(initials(s.name if not s.guest else 'Guest'), 'rz-hero__photo rz-hero__initials').props(
                    'aria-hidden=true')
            with box('rz-hero__text'):
                text('Guest session' if s.guest else ('Welcome back' if s.returning else 'Welcome'),
                     'rz-hero__hello').mark('home-hello')
                text('Welcome' if s.guest else s.name, 'rz-hero__name', 'h1')
                if s.headline and not s.guest:
                    text(s.headline, 'rz-hero__headline')
                edu = s.education
                if edu:
                    with box('rz-hero__line'):
                        icon('education', 16, 1.8)
                        text(' · '.join(v for v in (edu.title, edu.institution) if v))
                elif not s.guest:
                    with box('rz-hero__line'):
                        text('Add a photo, a headline and your education in Profile.')
            with box('rz-hero__actions'):
                link_button('Edit Profile', '/profile', variant='secondary').mark('home-edit-profile')
                if target_title:
                    link_button('Continue Roadmap', '/roadmap')
                else:
                    link_button('Add Skills', '/profile')
        chips = []
        if target_title:
            chips.append(('Target career', target_title, '/matches'))
        chips += [(label, value, '/settings?section=account') for label, value in _year_chips(s)]
        if s.plan in PLAN_CHIPS:
            chips.append(('Plan', PLAN_CHIPS[s.plan], '/settings?section=account'))
        chips.append(('Skills', str(s.skills), '/profile'))
        with box('rz-hero__chips', 'ul').props('aria-label="Your profile at a glance"'):
            for label, value, target in chips:
                with box('', 'li'), ui.link(target=target).classes('rz-hero__chip'):
                    text(label, 'rz-hero__chip-label')
                    text(value, 'rz-hero__chip-value')


def _today() -> str:
    now = datetime.now(PKT)
    return f'{now.strftime("%A")}, {now.day} {now.strftime("%B %Y")}'


def _journey(s: State) -> None:
    stages = journey(s)
    current = current_stage(stages)
    all_done = all(st.done for st in stages)
    with box('rz-card rz-card--lg rz-in rz-d1', 'section').props('aria-labelledby=h-journey').style('gap: 22px'):
        with box('rz-sec-head'):
            with box('rz-col rz-gap-2'):
                text('Your Journey', 'rz-h2', 'h2').props('id=h-journey')
                text('Five stages from choosing a career to applying. ' +
                     ('You have reached every stage.' if all_done else f'You are on stage {current}.'), 'rz-note')
            text(f'Stage {current} of 5', 'rz-pill rz-pill--blue')
        with box('rz-steps', 'ol'):
            done_to = 100 if all_done else (current - 1) * 25
            ui.html(f'<svg viewBox="0 0 100 4" preserveAspectRatio="none" aria-hidden="true">'
                    f'<line x1="0" y1="2" x2="100" y2="2" stroke-width="4" style="stroke: var(--rz-track)"></line>'
                    f'<line class="rz-draw" x1="0" y1="2" x2="{done_to}" y2="2" stroke-width="4" pathLength="100" '
                    f'style="stroke: var(--rz-tint)"></line></svg>', sanitize=False, tag='li').props(
                'aria-hidden=true role=presentation').classes('rz-steps__lineitem')
            for index, stage in enumerate(stages, start=1):
                # Stages are in order: a stage counts as done only when every stage before it is done too.
                # A later stage that is already under way shows as Started.
                if index < current or all_done:
                    status, label = 'done', 'Done'
                elif index == current:
                    status, label = 'now', 'In progress'
                else:
                    status, label = 'next', 'Started' if stage.done else 'Next'
                tone = {'Done': 'rz-pill--green', 'In progress': 'rz-pill--blue', 'Started': 'rz-pill--blue',
                        'Next': ''}[label]
                with box('rz-steps__item', 'li'), ui.link(target=stage.target).classes(
                        f'rz-step rz-step--{status} rz-plain').props(
                        f'aria-label="Stage {attr(index)}, {attr(stage.title)}: {attr(label)}. {attr(stage.note)}"'):
                    with box('rz-step__dot', 'span'):
                        if status == 'done':
                            icon('check', 16, 2.6)
                        else:
                            text(str(index))
                    with box('rz-step__text', 'span'):
                        text(stage.title, 'rz-step__label')
                        text(label, f'rz-pill {tone}'.strip())
                        text(stage.note, 'rz-caption').style('max-width: 180px')


def _kpi_label(label: str) -> None:
    with box('rz-kpiband__label', 'span'):
        text(label)
        icon('chevron', 12, 2.4)


def _kpis(s: State) -> None:
    with box('rz-card rz-kpiband rz-in rz-d2', 'section').props('aria-label="Your career readiness"'):
        with box('rz-kpiband__lead'):
            value = s.ready.value if s.ready else profiles.profile_strength(s.user_id).value
            title = 'Readiness Index' if s.ready else 'Profile strength'
            with box().style('position: relative; width: 88px; height: 88px; flex-shrink: 0').props(
                    f'role=img aria-label="{attr(title)} {attr(value)} out of 100"'):
                ring(value, 88, 9)
                count(value).style('position: absolute; inset: 0; display: flex; align-items: center; '
                                   'justify-content: center; font-size: 26px; font-weight: 700')
            with box('rz-col rz-gap-4'):
                text(title, 'rz-strong').style('font-size: 16px')
                if s.ready:
                    role = s.ready.career
                    note = f'How ready you are for {role} jobs, from your skills, resume and interview practice.'
                    if any(v is None for v in s.ready.parts.values()):
                        note += ' Parts you have not started yet are left out.'
                else:
                    note = 'Skills, interests, education and a target career make your matches more accurate.'
                text(note, 'rz-note')

        top = s.ranking.results[0] if s.ranking.ready and s.ranking.results else None
        target = f'/matches?career={quote(top.occupation.key)}' if top else '/profile'
        with ui.link(target=target).classes('rz-kpiband__item rz-plain').mark('kpi-top'):
            _kpi_label('Top Match')
            _kpi_value(top.rounded if top else None)
            text(top.occupation.title if top else 'Add skills to see matches', 'rz-note')

        plan = s.plan_view
        with ui.link(target='/roadmap').classes('rz-kpiband__item rz-plain'):
            _kpi_label('Roadmap')
            _kpi_value(plan.percent if plan else None, '%')
            text(f'{plan.done} of {plan.total} steps done' if plan else 'Choose a career to plan steps', 'rz-note')

        with ui.link(target='/ats').classes('rz-kpiband__item rz-plain'):
            _kpi_label('Resume ATS Score')
            last = s.last_ats
            _kpi_value(last[0].score if last else None)
            if last:
                fixes = len(last[0].fixes)
                text(f'{fixes} issue{"s" if fixes != 1 else ""} to fix' if fixes else 'Nothing important to fix',
                     'rz-note')
            else:
                text('Check your resume against a job post', 'rz-note')

        finished, average = s.interviews
        with ui.link(target='/interview').classes('rz-kpiband__item rz-plain'):
            _kpi_label('Interview')
            with box('rz-big' + ('' if average is not None else ' rz-big--empty'), 'span'):
                if average is not None:
                    text(f'{average:.1f}')
                    text('/5', 'rz-unit')
                else:
                    text('Not yet').style('font-size: 22px')
            text(f'Average of {finished} session{"s" if finished != 1 else ""}' if finished else
                 'Practise with Rukh Recruiter', 'rz-note')


def _kpi_value(value: int | None, unit: str = '') -> None:
    with box('rz-big' + (' rz-big--empty' if value is None else ''), 'span'):
        if value is None:
            text('Not yet').style('font-size: 22px')
            return
        count(value)
        if unit:
            text(unit, 'rz-unit')
        text(f'{value}{unit}', 'rz-sr')


def _steps(s: State) -> None:
    with box('rz-card rz-card--list rz-lift', 'section').props('aria-labelledby=h-next'):
        with box('rz-sec-head').style('padding: 12px 12px 6px 12px'), box('rz-col rz-gap-2'):
            text('Next Steps', 'rz-h2', 'h2').props('id=h-next')
            text('Start at the top. Each step opens the page you need.', 'rz-note')
        with box('rz-col', 'ol'):
            for index, step in enumerate(next_steps(s)):
                with box('', 'li'), ui.link(target=step.target).classes('rz-item rz-plain'):
                    with box(f'rz-item__box rz-box--{TONES[index % len(TONES)]}', 'span'):
                        icon(step.icon, 17, 1.9)
                    with box('rz-col rz-gap-2 rz-grow', 'span'):
                        text(step.title).style('font-size: 15px; font-weight: 500')
                        text(step.note, 'rz-note')
                    text(step.dest, 'rz-pill rz-home-dest')
                    icon('chevron', 14, 2.2, 'rz-muted')
        plan = s.plan_view
        if plan:
            with box('rz-row rz-row--between rz-row--wrap rz-home-foot'):
                text(f'{plan.total} steps in your {plan.occupation.title} roadmap, {plan.done} done', 'rz-caption')
                link('Open Roadmap', '/roadmap').style('font-size: 13px')


def _matches(s: State) -> None:
    catalog = get_catalog()
    with box('rz-card rz-card--lg rz-lift', 'section').props('aria-labelledby=h-top').style('gap: 18px'):
        with box('rz-sec-head'):
            with box('rz-col rz-gap-2'):
                text('Top Matches', 'rz-h2', 'h2').props('id=h-top')
                text('Careers that fit your skills, interests and degree.', 'rz-note')
            if s.ranking.ready:
                link('See All', '/matches').style('font-size: 13px')
        if not s.ranking.ready:
            with box('rz-empty'):
                with box('rz-empty__icon'):
                    icon('matches', 24, 1.8)
                text('Add a few skills or take the Interest Test to see your matches.', 'rz-note')
                link_button('Add Skills', '/profile', size='sm')
            return
        with box('rz-col rz-gap-16', 'ol'):
            for position, result in enumerate(s.ranking.results[:4], start=1):
                with box('', 'li'), ui.link(target=f'/matches?career={quote(result.occupation.key)}').classes(
                        'rz-home-match rz-plain'):
                    text(str(position), 'rz-num rz-note').style('width: 12px')
                    with box('rz-col rz-gap-8 rz-grow', 'span'):
                        with box('rz-row rz-gap-8', 'span'):
                            text(result.occupation.title).style('font-size: 15px; font-weight: 500')
                        track(result.score, score_fill(result.score), label=fit_label(result.score))
                    text(str(result.rounded), f'rz-num rz-strong {score_text(result.score)}').style(
                        'font-size: 18px; width: 28px; text-align: right')
        fit_legend()
        box('rz-sep')
        ready = [r for r in s.ranking.results[:30]
                 if all(c.complete for c in r.coverage if c.requirement.essential)][:4]
        close = [(r, next(c for c in r.coverage if c.requirement.essential and not c.complete))
                 for r in s.ranking.results[:30]
                 if sum(1 for c in r.coverage if c.requirement.essential and not c.complete) == 1][:3]
        with box('rz-col rz-gap-10'):
            with box('rz-row rz-row--between rz-row--wrap rz-gap-6'):
                text('Jobs you can apply for now' if ready or not close else 'Almost ready to apply', 'rz-h3', 'h3')
                text('You have every core skill' if ready else
                     ('One core skill to go' if close else 'None yet'), 'rz-caption')
            if ready:
                with box('rz-row rz-row--wrap rz-gap-8'):
                    for result in ready:
                        link(result.occupation.title, f'/explore?career={quote(result.occupation.key)}',
                             'rz-chip rz-home-chip rz-plain')
            elif close:
                with box('rz-row rz-row--wrap rz-gap-8'):
                    for result, gap in close:
                        skill = catalog.skills[gap.requirement.key].inline if gap.requirement.key in catalog.skills \
                            else gap.requirement.label
                        link(f'{result.occupation.title} · learn {skill}',
                             f'/explore?career={quote(result.occupation.key)}', 'rz-chip rz-home-chip rz-plain')
            else:
                text('When you have every core skill of a career, it appears here.', 'rz-note')
        text('Match Scores run from 0 to 100. They show fit, not the chance of getting a job.', 'rz-caption', 'p')


def _skill_gaps(s: State) -> None:
    catalog = get_catalog()
    result = s.target_result
    with box('rz-card rz-card--lg rz-lift', 'section').props('aria-labelledby=h-skills'):
        with box('rz-sec-head'), box('rz-col rz-gap-2'):
            text('Skill Gaps', 'rz-h2', 'h2').props('id=h-skills')
            role = result.occupation.title if result else 'your target career'
            text(f'Skills {role} asks for, and free courses to learn the rest.' if result else
                 'Skills your target career asks for, and free courses to learn the rest.', 'rz-note')
        if result is None:
            text('Add skills or choose a target career to see your skill gaps.', 'rz-note')
            link_button('Add Skills', '/profile', size='sm', variant='secondary')
            return
        have = [c for c in result.coverage if c.complete]
        total = len(result.coverage)
        pct = round(100 * len(have) / total) if total else 0
        essential = [c for c in result.coverage if c.requirement.essential]
        essential_have = sum(1 for c in essential if c.complete)
        with box('rz-col rz-gap-8'):
            with box('rz-row rz-row--between'):
                text(f'You have {len(have)} of {total} skills, {essential_have} of {len(essential)} core').style(
                    'font-weight: 500')
                text(f'{pct}%', 'rz-num rz-strong')
            track(pct, 'rz-fill--green', 'rz-track--thick', label=f'{pct} percent of skills')
        with box('rz-row rz-row--wrap rz-gap-6'):
            for c in have:
                with box('rz-pill rz-pill--green', 'span'):
                    icon('check', 11, 3)
                    text(catalog.skills[c.requirement.key].label if c.requirement.key in catalog.skills
                         else c.requirement.label)
        missing = sorted([c for c in result.coverage if not c.complete],
                         key=lambda c: (not c.requirement.essential, -c.requirement.weight))[:4]
        if missing:
            with box('rz-col rz-gap-2'):
                text('Learn next', 'rz-overline').style('padding-bottom: 6px')
                for c in missing:
                    req = c.requirement
                    resources = roadmap.resources_for(req.key, req.label)
                    res = resources[0] if resources else None
                    with box('rz-row rz-home-learn'):
                        with box('rz-col rz-gap-2 rz-grow'):
                            with box('rz-row rz-gap-8'):
                                text(req.label).style('font-weight: 500')
                                if req.essential:
                                    text('Core', 'rz-pill rz-pill--indigo rz-pill--sm')
                            if res and res.reviewed:
                                by = f', {res.provider}' if res.provider != res.title else ''
                                text(f'{res.title}{by}, free', 'rz-note')
                            else:
                                text('Free courses in the Roadmap', 'rz-note')
                        text(f'About {res.hours:g} hours' if res and res.reviewed else 'Self-paced',
                             'rz-caption').style('text-align: right; white-space: nowrap')
        else:
            text('You have every skill on the list. Keep them up to date with projects.', 'rz-note')


def _get_hired(s: State) -> None:
    result = s.target_result
    role = result.occupation.title if result else 'your target'
    with box('rz-card rz-card--lg rz-lift', 'section').props('aria-labelledby=h-hired'):
        with box('rz-sec-head'), box('rz-col rz-gap-2'):
            text('Get Hired', 'rz-h2', 'h2').props('id=h-hired')
            text('How ready your resume, profile and interview answers are.', 'rz-note')
        rows: list[tuple[str, str, float, str, str, str]] = []
        if s.last_ats:
            post = s.last_ats[2]
            score = s.last_ats[0].score
            rows.append(('Resume', f'{score} of 100', score, score_fill(score),
                         f'ATS score for {_article(post)} {post} post' if post else 'ATS score', '/ats'))
        else:
            rows.append(('Resume', 'Not checked', 0, 'rz-fill--neutral',
                         'Built, not checked yet' if s.has_resume else 'Build it from your profile', '/resume'))
        li = s.linkedin
        if li:
            rows.append(('LinkedIn profile', f'{li.passed} of {li.total} checks', 100 * li.passed / li.total,
                         score_fill(100 * li.passed / li.total),
                         li.issues[0] if li.issues else 'Every check passes', '/resume?tab=linkedin'))
        else:
            rows.append(('LinkedIn profile', 'Not checked', 0, 'rz-fill--neutral', 'Paste your profile to check it',
                         '/resume?tab=linkedin'))
        gaps = s.letter_gaps
        if gaps is None:
            rows.append(('Cover letter', 'Not started', 0, 'rz-fill--neutral', 'Draft one from your resume',
                         '/cover-letter'))
        elif gaps:
            rows.append(('Cover letter', f'{gaps} gap{"s" if gaps != 1 else ""} to fill', 60, score_fill(60),
                         f'Fill the bracketed gaps in your {role} letter', '/cover-letter'))
        else:
            rows.append(('Cover letter', 'Ready', 100, score_fill(100), f'A finished letter for {role}',
                         '/cover-letter'))
        finished, average = s.interviews
        rows.append(('Interview practice', f'{average:.1f} of 5' if average is not None else 'Not yet',
                     (average or 0) * 20, 'rz-fill--neutral' if average is None else score_fill(average * 20),
                     f'Average of {finished} session{"s" if finished != 1 else ""} in the '
                     'Interview Room' if finished else 'Practise with Rukh Recruiter', '/interview'))
        with box('rz-col rz-gap-14'):
            for name, value, pct, fill, note, target in rows:
                with ui.link(target=target).classes('rz-col rz-gap-6 rz-plain rz-home-hired'):
                    with box('rz-row rz-row--between'):
                        text(name).style('font-weight: 500')
                        text(value, 'rz-num rz-strong').style('font-size: 13px')
                    track(pct, fill)
                    text(note, 'rz-caption')
        box('rz-sep')
        with box('rz-col rz-gap-10'):
            with box('rz-row rz-row--between rz-row--wrap rz-gap-6'):
                text('Applications', 'rz-h3', 'h3')
                link('Open board', '/applications').style('font-size: 13px')
            with box('rz-grid-4 rz-home-stages').style('gap: 8px'):
                for key, label in (('saved', 'Saved'), ('applied', 'Applied'), ('interview', 'Interview'),
                                   ('offer', 'Offer')):
                    with box('rz-mini'):
                        text(str(s.stage_counts.get(key, 0)), 'rz-num').style(
                            'font-size: 22px; font-weight: 700; letter-spacing: -0.02em')
                        text(label, 'rz-caption')


def _study_abroad(s: State) -> None:
    saved = scholarships.saved(s.user_id)
    details = scholarships.details(s.user_id)
    view = vault.overview(s.user_id)
    with box('rz-card rz-card--lg rz-lift rz-in rz-d5', 'section').props('aria-labelledby=h-abroad').style(
            'gap: 18px'):
        with box('rz-sec-head rz-sec-head--center'):
            with box('rz-row rz-gap-12'):
                with box('rz-item__box rz-box--navy', 'span'):
                    icon('scholarships', 18, 1.9)
                with box('rz-col rz-gap-2'):
                    text('Study Abroad', 'rz-h2', 'h2').props('id=h-abroad')
                    plan = {'study': 'Your plan: further study abroad after your degree.',
                            'both': 'Your plan: a job, study abroad, or both.',
                            'unsure': 'You are still deciding. Here is where you stand for study abroad.',
                            'job': 'Your plan is a job first. Scholarships stay here if you change your mind.'}.get(
                        s.plan, 'Scholarships you may qualify for.')
                    text(f'{plan} Track your saved scholarships and the documents you still need.', 'rz-note')
            with box('rz-row rz-gap-16'):
                link('Scholarships', '/scholarships').style('font-size: 13px')
                link('Documents', '/documents').style('font-size: 13px')
        if not saved:
            fits = scholarships.counts(scholarships.fits(s.user_id))
            with box('rz-row rz-row--wrap rz-gap-16').style('align-items: center'):
                with box('rz-col rz-gap-4 rz-grow'):
                    text(f'You meet the published rules of {_programmes(fits["yes"])}, and {fits["nearly"]} more '
                         f'{"is" if fits["nearly"] == 1 else "are"} nearly in reach.', 'rz-strong')
                    text('Save the ones you like to see your fit, the usual months and your documents here.',
                         'rz-note')
                link_button('Browse Scholarships', '/scholarships', variant='secondary')
            _abroad_caption()
            return
        by_programme = {p.key: (done, total) for p, done, total, _ in vault.by_scholarship(s.user_id, view)}
        with box('rz-split').style('gap: 24px'):
            with box('rz-col rz-gap-2'):
                with box('rz-row rz-row--between').style('padding-bottom: 8px'):
                    text('Saved scholarships', 'rz-h3', 'h3')
                    text(f'{len(saved)} saved, with your fit', 'rz-caption')
                for key in list(saved)[:3]:
                    programme = scholarships.get(key)
                    if programme is None:
                        continue
                    fit = scholarships.evaluate(programme, details)
                    done, total = by_programme.get(key, (0, 0))
                    pct = round(100 * done / total) if total else 0
                    with ui.link(target=f'/scholarships?key={quote(key)}').classes('rz-col rz-gap-6 rz-plain '
                                                                                     'rz-home-sch'):
                        with box('rz-row rz-row--between rz-row--wrap rz-gap-6'):
                            with box('rz-row rz-gap-8 rz-row--wrap'):
                                text(programme.name, 'rz-strong')
                                tone = {'yes': 'rz-pill--green', 'nearly': 'rz-pill--orange'}.get(fit.status, '')
                                text(fit.label, f'rz-pill {tone}'.strip())
                            text(scholarships.opens_label(programme), 'rz-caption')
                        text(f'{programme.country}, {_level(programme, details)}. {fit.reason}', 'rz-note')
                        with box('rz-row rz-gap-12'):
                            track(pct, 'rz-fill--green').classes('rz-grow')
                            text(f'Documents {done} of {total}', 'rz-caption rz-num').style(
                                'white-space: nowrap; text-align: right')
                passport = view.row('passport')
                if passport and passport.status in ('renew', 'expired') and passport.expires_on:
                    month = scholarships.MONTHS[passport.expires_on.month - 1]
                    verb = 'expired' if passport.status == 'expired' else 'expires'
                    with box('rz-warnbox').style('margin-top: 6px'):
                        icon('alert', 16, 2)
                        with box('rz-note', 'p').style('color: var(--rz-text)'):
                            text(f'Passport {verb} in {month} {passport.expires_on.year}. ', 'rz-strong')
                            text('Renew it before you apply: it should stay valid for your whole course.')
            with box('rz-col rz-vline rz-gap-12'):
                with box('rz-row rz-row--between rz-row--wrap rz-gap-6'):
                    text('Documents', 'rz-h3', 'h3')
                    text(f'For your {len(saved)} saved scholarship{"s" if len(saved) != 1 else ""}', 'rz-caption')
                with box('rz-big', 'span'):
                    text(str(view.ready))
                    text(f' of {view.total} ready', 'rz-unit')
                track(view.percent, 'rz-fill--green', 'rz-track--thick', label=f'{view.percent} percent ready')
                needed = vault.needed_by(s.user_id)
                with box('rz-col'):
                    for row in view.left[:5]:
                        tag, tone, dot = _doc_tag(row.status)
                        who = needed.get(row.key, [])
                        if row.status in ('draft', 'requested'):
                            note = row.detail
                        elif who:
                            note = 'For ' + ('all of them' if len(who) >= len(saved) and len(saved) > 1 else
                                             _names(who))
                        else:
                            note = row.hint
                        with box('rz-row rz-home-doc'):
                            box(f'rz-dot rz-dot--lg {dot}'.strip(), 'span')
                            with box('rz-col rz-gap-2 rz-grow'):
                                text(row.name).style('font-weight: 500')
                                text(note, 'rz-caption')
                            text(tag, f'rz-pill {tone}'.strip())
        _abroad_caption()


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]


def _level(programme: scholarships.Programme, details: scholarships.Details) -> str:
    """The level that matters to this person, in running text: 'master’s', 'PhD' or 'short course'."""
    key = details.target_level if details.target_level in programme.levels else programme.levels[0]
    label = scholarships.LEVELS.get(key, key)
    return label if label == 'PhD' else label[:1].lower() + label[1:]


def _doc_tag(status: str) -> tuple[str, str, str]:
    """The same labels as the Documents page, so a document reads the same everywhere."""
    label = vault.STATUS_LABELS.get(status, status.title())
    tone = vault.STATUS_TONES.get(status, '')
    return label, f'rz-pill--{tone}' if tone else '', f'rz-dot--{tone}' if tone else ''


def _abroad_caption() -> None:
    text('Passport, CNIC and medical certificate are tracked by date only and never uploaded. Months are usual '
         'opening months, not exact dates: confirm each one on the programme’s official website.', 'rz-caption', 'p')


def _ask() -> None:
    with box('rz-card rz-card--lg rz-home-ask rz-in rz-d6', 'section').props('aria-labelledby=h-ask').style(
            'gap: 14px'):
        with box('rz-sec-head'):
            with box('rz-col rz-gap-2'):
                text('Ask Rukh', 'rz-h2', 'h2').props('id=h-ask')
                text('Ask anything about careers, skills, your resume or scholarships.', 'rz-note')
            text('Personal details are removed before any cloud model sees your question', 'rz-caption')
        with box('rz-composer rz-composer--home'):
            question = field(placeholder='Message Rukh').classes('rz-grow rz-composer__field').props(
                'maxlength=1000 autocomplete=off aria-label="Ask Rukh a question"').mark('home-ask')

            def go(value: str | None = None) -> None:
                asked = (value if value is not None else question.value or '').strip()
                if asked:
                    session.ask_rukh(asked)

            question.on('keydown.enter', lambda: go())
            with ui.element('button').classes('rz-send').props('type=button aria-label="Send question"').on(
                    'click', lambda: go()):
                icon('send', 16, 2.4)
        with box('rz-prompts rz-prompts--row').style('justify-content: flex-start'):
            for prompt in ASKS:
                chip = text(prompt, 'rz-prompt', 'button').props('type=button')
                chip.on('click', lambda _, q=prompt: go(q))


def _footer(careers: int) -> None:
    with box('rz-foot rz-in rz-d7', 'footer'):
        box('rz-sep')
        with box('rz-row rz-row--between rz-row--wrap rz-gap-8').style('padding-top: 6px'):
            with box('rz-foot-links', 'nav').props('aria-label="About Rukh"'):
                for label, target in (('About Rukh', '/about'), ('Contact', '/about#contact'),
                                      ('Terms of Use', '/terms'), ('Privacy Notice', '/privacy'),
                                      ('Credits', '/credits')):
                    ui.link(label, target)
            text('© 2026 Rukh', 'rz-caption')
        text(f'Guidance, not a guarantee. Careers come from {catalog_label()} of {careers} careers, grouped by ISCO-08 '
             'occupation codes. Scholarship facts are written in Rukh’s own words from each programme’s official '
             'website.', 'rz-caption', 'p')
