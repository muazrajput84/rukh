"""The landing page: what a visitor sees at Rukh's address before signing in. Signed-in students get their Home
dashboard at the same address instead."""

from __future__ import annotations

from nicegui import ui

from rukh.services import auth, site
from rukh.ui import session
from rukh.ui.components import alert, box, icon, text
from rukh.ui.pages.public import PublicPage
from rukh.ui.safety import attr
from rukh.ui.theme import STATIC_URL

DESCRIPTION = ('Rukh is career guidance for students and fresh graduates in Pakistan: careers that fit your '
               'skills and interests, the skills to learn next, tools to apply, and scholarships abroad.')
HERO_ALT = ('A student with a backpack looking at paths to Technology, Business, Healthcare, Data and Analytics and '
            'Creative Arts')
TICKS = ('Every score explained', 'Your details stay private', 'Made for Pakistan')
HIGHLIGHTS = (
    ('target', 'blue', 'Personalised Matches', 'Careers that fit your skills, education and interests, each with a '
     'Match Score from 0 to 100.'),
    ('sparkle', 'indigo', 'Explained Matching', 'Rukh compares your profile with {careers} careers and shows '
     'the reasons behind every score.'),
    ('resources', 'sky', 'Skill Gap Analysis', 'See the skills you are missing and learn them with free courses, one '
     'step at a time.'),
    ('mic', 'cyan', 'Talk to Rukh', 'Type or speak your question in English. Rukh answers about careers, studies and '
     'scholarships, and shows the sources behind every answer.'),
)
STEPS = (
    ('Build your profile', 'Add your skills and education, then take the five-minute Interest Test.'),
    ('See your matches', 'Get careers ranked by Match Score, with the reasons for each one.'),
    ('Close the gaps', 'Follow a roadmap of free courses and portfolio projects for the career you choose.'),
    ('Apply with confidence', 'Build your resume, check it against a job post, practise interviews and track '
     'scholarships.'),
)
FEATURES = (
    ('explore', 'royal', 'Explore Careers', '{careers} careers with the skills each one needs, {ai_careers} of them in '
     'AI and computing, including new roles AI has created.'),
    ('roadmap', 'indigo', 'Roadmap', 'A step-by-step plan of free courses and {projects} portfolio project ideas for '
     'your target career.'),
    ('ats', 'sky', 'Resume and ATS Check', 'Build a clean resume and see how well it matches a real job post before '
     'you apply.'),
    ('interview', 'cyan', 'Interview Room', 'Practise HR and technical questions for your career and get feedback on '
     'every answer.'),
    ('education', 'navy', 'Study Abroad', '{scholarships} international scholarships open to Pakistani students, with '
     'your fit and a documents checklist.'),
    ('assistant', 'blue', 'Ask Rukh', 'Your career assistant for quick answers. Personal details are removed before '
     'any cloud AI sees a question.'),
)


def page() -> None:
    LandingPage().build()


class LandingPage:
    def __init__(self) -> None:
        self.public = PublicPage('home')
        self.numbers = site.numbers()
        self.busy = False

    def build(self) -> None:
        ui.page_title('Rukh: find your right career path')
        ui.add_head_html(f'<meta name="description" content="{attr(DESCRIPTION)}">')
        self.public.frame(self._body, wide=True)

    def _body(self) -> None:
        self._hero()
        self._highlights()
        self._how()
        self._features()
        self._cta()

    def _hero(self) -> None:
        with box('rz-lp-hero', 'section').props('aria-labelledby=hero-title'):
            with box('rz-lp-hero__text'):
                text('Your Skills · Your Interests · Your Future', 'rz-lp-kicker rz-in', 'p')
                with box('rz-lp-title rz-in rz-d1', 'h1').props('id=hero-title'):
                    text('Find Your Right Career Path with ')
                    text('Rukh', 'rz-lp-title__brand')
                text('A career guidance system for students and fresh graduates in Pakistan. Rukh matches you '
                     'with careers based on your skills, education and interests, and explains every score, so you '
                     'decide with facts, not guesswork.', 'rz-lp-lead rz-in rz-d2', 'p')
                with box('rz-lp-actions rz-in rz-d3'):
                    with ui.link(target='/signin?mode=create').classes('rz-lp-btn rz-lp-btn--primary').mark(
                            'hero-get-started'):
                        text('Get Started')
                        icon('arrow-right', 17, 2.2)
                    ui.link('Learn More', '#how').classes('rz-lp-btn rz-lp-btn--outline')
                with box('rz-lp-ticks rz-in rz-d4', 'ul'):
                    for tick in TICKS:
                        with box('', 'li'):
                            icon('check', 16, 2.4)
                            text(tick)
            n = self.numbers
            with box('rz-lp-hero__art', 'figure'), box('rz-lp-hero__frame rz-in rz-d2'):
                ui.element('img').props(
                    f'src="{STATIC_URL}/landing/rukh-hero.jpg" '
                    f'srcset="{STATIC_URL}/landing/rukh-hero.jpg 886w, {STATIC_URL}/landing/rukh-hero@1.5x.jpg 1329w" '
                    'sizes="(max-width: 760px) 100vw, 600px" '
                    f'alt="{attr(HERO_ALT)}" width=886 height=568 fetchpriority=high')
                with box('rz-lp-badge rz-lp-badge--top', 'span').props('aria-hidden=true'):
                    with box('rz-lp-badge__icon rz-box--blue', 'span'):
                        icon('target', 16, 2)
                    with box('rz-lp-badge__text', 'span'):
                        text(str(n.careers), 'rz-lp-badge__num')
                        text('careers to explore', 'rz-lp-badge__label')
                with box('rz-lp-badge rz-lp-badge--bottom', 'span').props('aria-hidden=true'):
                    with box('rz-lp-badge__icon rz-box--indigo', 'span'):
                        icon('education', 16, 2)
                    with box('rz-lp-badge__text', 'span'):
                        text(str(n.scholarships), 'rz-lp-badge__num')
                        text('scholarships abroad', 'rz-lp-badge__label')

    def _highlights(self) -> None:
        with box('rz-lp-highlights', 'section').props('aria-label="What Rukh gives you"'):
            for index, (name, tone, title, note) in enumerate(HIGHLIGHTS):
                with box('rz-lp-highlight rz-reveal').style(f'--i: {index}'):
                    with box(f'rz-lp-tile rz-box--{tone}', 'span'):
                        icon(name, 26, 1.9)
                    text(title, 'rz-lp-h3', 'h2')
                    text(note.format(careers=self.numbers.careers), 'rz-lp-note', 'p')

    def _how(self) -> None:
        with box('rz-lp-band', 'section').props('id=how aria-labelledby=how-title'), box('rz-lp-wrap'):
            self._head('How it works', 'Four steps from your first choice to your first job',
                       'Each step uses the same profile, so you only fill it in once.', 'how-title')
            with box('rz-lp-steps', 'ol'):
                for index, (title, note) in enumerate(STEPS):
                    with box('rz-lp-step rz-reveal', 'li').style(f'--i: {index}'):
                        with box('rz-lp-step__top'):
                            text(str(index + 1), 'rz-lp-step__num').props('aria-hidden=true')
                            if index < len(STEPS) - 1:
                                box('rz-lp-step__line', 'span')
                        text(title, 'rz-lp-h3', 'h3')
                        text(note, 'rz-lp-note', 'p')

    def _features(self) -> None:
        n = self.numbers
        with box('rz-lp-wrap rz-lp-features', 'section').props('id=features aria-labelledby=features-title'):
            self._head('Features', 'Everything you need, in one place',
                       'From choosing a career to applying for it, Rukh keeps every tool together.', 'features-title')
            with box('rz-lp-cards'):
                for index, (name, tone, title, note) in enumerate(FEATURES):
                    with box('rz-lp-card rz-reveal', 'article').style(f'--i: {index % 3}'):
                        with box(f'rz-lp-card__icon rz-box--{tone}', 'span'):
                            icon(name, 22, 1.9)
                        text(title, 'rz-lp-h3', 'h3')
                        text(note.format(careers=n.careers, ai_careers=n.ai_careers, projects=n.projects,
                                         scholarships=n.scholarships), 'rz-lp-note', 'p')
            with box('rz-lp-stats rz-reveal', 'dl'):
                for value, label in ((n.careers, 'careers to explore'), (n.skills, 'skills Rukh understands'),
                                     (n.resources, 'free learning resources'), (n.scholarships, 'scholarships abroad')):
                    with box('rz-lp-stat'):
                        text(label, 'rz-lp-stat__label', 'dt')
                        text(str(value), 'rz-lp-stat__value', 'dd').props(f'data-count={value}')

    def _cta(self) -> None:
        with box('rz-lp-wrap rz-lp-cta-wrap', 'section').props('id=start aria-labelledby=cta-title'), box(
                'rz-lp-cta rz-reveal'):
            with box('rz-lp-cta__text'):
                text('Start with what you already know', 'rz-lp-cta__title', 'h2').props('id=cta-title')
                text('Create an account in a minute, or try Rukh as a guest first.', 'rz-lp-cta__lead', 'p')
            with box('rz-lp-cta__side'):
                with box('rz-lp-actions'):
                    with ui.link(target='/signin?mode=create').classes('rz-lp-btn rz-lp-btn--primary').mark(
                            'cta-get-started'):
                        text('Get Started')
                        icon('arrow-right', 17, 2.2)
                    guest = text('Try as a Guest', 'rz-lp-btn rz-lp-btn--outline', 'button').props('type=button')
                    guest.mark('cta-guest')
                    guest.on('click', self._guest)
                with box('rz-lp-cta__fine', 'p'):
                    text('Guest data is deleted after 24 hours. By continuing as a guest you confirm you are 18 or '
                         'older and agree to the ')
                    ui.link('Terms of Use', '/terms')
                    text(' and the ')
                    ui.link('Privacy Notice', '/privacy')
                    text('.')
                self.messages = box('rz-col').props('aria-live=polite')

    def _head(self, kicker: str, title: str, lead: str, anchor: str) -> None:
        with box('rz-lp-head rz-reveal'):
            text(kicker, 'rz-lp-eyebrow')
            text(title, 'rz-lp-h2', 'h2').props(f'id={anchor}')
            text(lead, 'rz-lp-sub', 'p')

    def _guest(self) -> None:
        if self.busy or session.current_user() is not None:
            return  # a double click, or already signed in by the first click
        self.busy = True
        try:
            user = auth.create_guest(session.client_ip())
        except auth.AuthError as error:
            self.busy = False
            self.messages.clear()
            with self.messages:
                alert(str(error))
            return
        session.sign_in(user)
        if user.id is not None and self.public.theme in ('light', 'dark'):
            from rukh.services import profiles

            profiles.update_preferences(user.id, theme=self.public.theme)
        ui.navigate.to('/welcome')
