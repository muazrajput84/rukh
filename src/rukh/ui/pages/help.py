"""Help and About: common questions, how Rukh scores, its data sources and a message form for the team.

It opens inside Rukh from the bottom of the sidebar, next to Settings, so a student never has to leave the app to
find an answer or reach the team. The public About page keeps the story, the team and the mission for visitors.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nicegui import ui

from rukh import __version__
from rukh.db.seed import catalog_source, load_catalog
from rukh.services.catalog import get_catalog
from rukh.ui.components import box, icon, link_button, logo, page_header, text
from rukh.ui.pages.public import ContactForm, contact_details

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

QUICK = (
    ('assistant', 'Ask Rukh', 'Ask about careers, skills, scholarships or your next step.', '/assistant'),
    ('guides', 'Guides', 'English tests, the attestation order and a scam checker.', '/guides'),
    ('shield', 'Privacy and AI', 'Choose whether Ask Rukh and the Interview Room may use an AI service.',
     '/settings?section=privacy'),
    ('download', 'Your Data', 'Download everything Rukh keeps about you, or delete your account.',
     '/settings?section=data'),
)

QUESTIONS = (
    ('How is my Match Score worked out?',
     'Rukh compares your skills, interests and education with each career and gives a score from 0 to 100. Open any '
     'career in Matches to see each part of the score and the reasons behind it. The score shows fit, not the chance '
     'of getting a job.'),
    ('What does Rukh send to an AI service?',
     'Only Ask Rukh and the Interview Room can use an outside AI service, and only when one is set up and you have not '
     'chosen Local Only in Settings. Your name, email address, phone number, CNIC number and profile links are '
     'removed first. If you turn on voice, your recordings are also sent to Groq or Google Gemini to be written down. '
     'Scores, checks '
     'and scholarship fit are worked out inside Rukh.'),
    ('Which language does Rukh chat in?',
     'English. Ask Rukh and Talk to Rukh understand and answer questions in English, typed or spoken. A message in '
     'another language, such as Urdu or Roman Urdu, gets a short reply asking for the question in English. You can '
     'still add your skills in English, Urdu or Roman Urdu on your Profile.'),
    ('How do I talk to Rukh with my voice?',
     'Open Talk to Rukh with the round button at the bottom of any page, or use the microphone in the Ask Rukh message '
     'box, and speak in English. Rukh sends your question when you pause and reads the answer aloud in the voice you '
     'choose in Settings. With Hands-free on (in the options menu at the top of the Talk to Rukh panel), Rukh listens '
     'again after each answer. Voice is off until you turn it on: your recording is written down by Groq or Google '
     'Gemini and never saved by Rukh.'),
    ('What can Rukh talk about?',
     'Careers, jobs and internships, skills and courses, studies and university choices, scholarships and study '
     'abroad, CVs and cover letters, interviews and LinkedIn. Rukh also answers a greeting. For anything else, such '
     'as sport, films, politics, religion or health, it says politely that it only helps with careers and studies.'),
    ('Can Rukh apply for a job or a scholarship for me?',
     'No. Rukh helps you prepare, but it never applies for you, contacts employers or universities, or charges for '
     'placement. It is not a recruitment agency or a visa agent, and it offers no job placement abroad.'),
    ('Why does Scholarships show months instead of dates?',
     'Rounds change every year, so Rukh shows the usual months and its own summary of each programme’s rules. Always '
     'confirm the dates and rules on the programme’s official website before you apply.'),
    ('Why does Rukh never ask for my CNIC or passport?',
     'Rukh tracks identity documents and medical certificates by status and expiry date only. It never stores copies '
     'or numbers of them.'),
    ('Will Rukh write my statement or a reference letter?',
     'Rukh gives feedback on your statements, but it does not write them for you. It never writes reference letters '
     'or official documents for anyone.'),
    ('How do I download or delete my data?',
     'Open Settings, then Your Data. You can download everything Rukh keeps about you as a file, or delete your '
     'account with all its data and files. Guest sessions are deleted after 24 hours.'),
    ('I forgot my password.',
     'Rukh cannot send reset emails. Use the contact form on the About page and the team will reset it.'),
)

SCORES = (
    ('Skill fit', 'Weighted share of a career’s skills you list'),
    ('Interest fit', 'Similarity of your RIASEC scores to the career'),
    ('Education fit', 'Your level and field against the usual entry level'),
    ('ATS Check', 'Six fixed rules that add up to 100'),
    ('Interview feedback', 'Five criteria from 1 to 5, scored by Rukh’s rules'),
    ('Scholarship fit', 'Your details against each programme’s published rules'),
)

LEGAL = (('Terms of Use', '/terms'), ('Privacy Notice', '/privacy'), ('Credits', '/credits'))


def catalog_licence() -> str:
    return str(load_catalog('occupations.json').get('licence', 'Project licence'))


def sources() -> tuple[tuple[str, str, str], ...]:
    catalog = get_catalog()
    return (
        (catalog_source(), f'{len(catalog.occupations)} careers and {len(catalog.skills)} skills', catalog_licence()),
        ('ISCO-08', 'Occupation codes, International Labour Organization', 'Public standard'),
        ('Rukh interest statements', '30 statements based on the Holland (RIASEC) model', 'Project licence'),
        ('Learning resources', 'Links to free courses and guides, owned by their providers', 'Linked, not copied'),
        ('Geist typeface', 'Vercel and basement.studio', 'SIL Open Font Licence 1.1'),
    )


class HelpPage:
    def __init__(self, shell: AppShell) -> None:
        self.shell = shell

    def build(self) -> None:
        ui.page_title('Help and About · Rukh')
        with box('rz-page'):
            page_header('Help and About', 'Answers to common questions, how Rukh works, and how to reach the team.')
            with box('rz-split rz-split--wide rz-split--top rz-in rz-d1'):
                self._questions()
                with box('rz-col rz-gap-16'):
                    self._about()
                    self._quick()
            with box('rz-split rz-split--even rz-split--top rz-in rz-d2'):
                self._scores()
                self._sources()
            with box('rz-split rz-split--top rz-help-contact rz-in rz-d3', 'section').props(
                    'aria-label="Contact the Rukh team"'):
                ContactForm(None if self.shell.user.is_guest else self.shell.user).build()
                self._reach()
            self._footer()

    def _questions(self) -> None:
        with box('rz-card rz-card--lg', 'section').props('aria-labelledby=rz-help-faq'):
            with box('rz-col rz-gap-2'):
                text('Common Questions', 'rz-h2', 'h2').props('id=rz-help-faq')
                text('Select a question to see the answer.', 'rz-note')
            with box('rz-help-faq'):
                for question, answer in QUESTIONS:
                    with ui.element('details').classes('rz-help-q'):
                        with ui.element('summary'):
                            text(question)
                            icon('chevron-down', 15, 2.2, 'rz-help-q__chev')
                        text(answer, 'rz-help-q__a', 'p')

    def _about(self) -> None:
        with box('rz-card rz-card--lg rz-help-about', 'section').props('aria-labelledby=rz-help-about'):
            with box('rz-row rz-gap-14'):
                logo('md', animate=False)
                with box('rz-col rz-gap-4'):
                    text('Rukh', 'rz-h2', 'h2').props('id=rz-help-about')
                    text(f'Version {__version__}', 'rz-pill').style('align-self: flex-start')
            text('Rukh is a career guidance system for university students and fresh graduates in Pakistan. '
                 'Rukh means direction in Urdu.', 'rz-note', 'p').style('font-size: 14px')
            link_button('Our Story and Team', '/about', variant='secondary', size='sm').style('align-self: flex-start')

    def _quick(self) -> None:
        with box('rz-card rz-card--list', 'nav').props('aria-label="Quick help"'):
            for name, title, note, target in QUICK:
                with ui.link(target=target).classes('rz-item rz-plain').style('padding: 10px 8px'):
                    with box('rz-item__box rz-box--blue', 'span'):
                        icon(name, 16, 1.9)
                    with box('rz-col rz-gap-2 rz-grow', 'span'):
                        text(title).style('font-weight: 500')
                        text(note, 'rz-caption')
                    icon('chevron', 14, 2.2, 'rz-muted')

    def _scores(self) -> None:
        with box('rz-card rz-card--lg', 'section').props('aria-labelledby=rz-help-scores'):
            with box('rz-col rz-gap-2'):
                text('How Rukh Scores', 'rz-h2', 'h2').props('id=rz-help-scores')
                text('Every score is worked out inside Rukh by fixed rules you can read here.', 'rz-note')
            with box('rz-help-rows', 'dl'):
                for label, value in SCORES:
                    with box('rz-help-row'):
                        text(label, 'rz-help-row__label', 'dt')
                        text(value, 'rz-help-row__value', 'dd')

    def _sources(self) -> None:
        with box('rz-card rz-card--lg', 'section').props('aria-labelledby=rz-help-sources'):
            with box('rz-col rz-gap-2'):
                text('Data Sources and Licences', 'rz-h2', 'h2').props('id=rz-help-sources')
                text('Where Rukh’s careers, skills and content come from.', 'rz-note')
            with box('rz-help-rows', 'dl'):
                for label, note, licence in sources():
                    with box('rz-help-row'):
                        with box('rz-col rz-gap-2', 'dt'):
                            text(label, 'rz-help-row__label')
                            text(note, 'rz-caption')
                        text(licence, 'rz-help-row__value', 'dd')

    def _reach(self) -> None:
        with box('rz-col rz-gap-12'):
            with box('rz-col rz-gap-4'):
                text('Other Ways to Reach Us', 'rz-h2', 'h2')
                text('Questions, ideas or a mistake you found: the team reads every message.', 'rz-note', 'p')
            with box('rz-card rz-card--list rz-rows'):
                contact_details()

    @staticmethod
    def _footer() -> None:
        with box('rz-row rz-row--between rz-row--wrap rz-gap-8 rz-help-foot', 'footer'):
            with box('rz-foot-links', 'nav').props('aria-label="Rules and credits"'):
                for label, target in LEGAL:
                    ui.link(label, target)
            text('Rukh gives guidance, not guarantees. It is not a recruitment or visa agent.', 'rz-caption')


def page(shell: AppShell) -> None:
    HelpPage(shell).build()
