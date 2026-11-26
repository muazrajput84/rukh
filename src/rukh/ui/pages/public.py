"""Public pages anyone can open without an account: About Rukh, Terms of Use, Privacy Notice and Credits."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import cache

from nicegui import ui

from rukh.config import STATIC_DIR, get_settings
from rukh.db.models import User
from rukh.db.seed import catalog_source
from rukh.services import contact
from rukh.services.catalog import get_catalog
from rukh.ui import session, theme
from rukh.ui.components import alert, area, box, button, field, icon, icon_button, link_button, logo, select, text
from rukh.ui.safety import attr
from rukh.ui.theme import STATIC_URL

UPDATED = '16 October 2026'

FEATURES = (
    ('matches', 'Find careers that fit', 'A Match Score from 0 to 100 for {careers} careers, based on your skills, '
     'interests and degree, with the reasons shown.'),
    ('roadmap', 'Learn the right skills', 'Your skill gaps for each career, the best next skill to learn, and a '
     'roadmap of free courses.'),
    ('resume', 'Get ready to apply', 'Resume builder, ATS check, cover letters, LinkedIn tips and interview practice '
     'with feedback.'),
    ('scholarships', 'Study abroad', 'International scholarships open to Pakistani students, explained simply, with '
     'your fit and the documents you need.'),
)
PROMISES = (
    ('01', 'Honest scores', 'Every number is explained. Rukh never promises a job, a visa or an admission.'),
    ('02', 'Private by design', 'Personal details are removed before any cloud AI sees a question. ID documents are '
     'never uploaded.'),
    ('03', 'Made for Pakistan', 'Pakistani degrees, HEC rules, local courses and Urdu or Roman Urdu skill names.'),
    ('04', 'Researched information', 'Careers follow the ILO’s ISCO-08 groups, and every scholarship shows the date '
     'it was last checked.'),
)
COFOUNDERS = (
    ('MR', 'Muhammad Rafay', 'Co-founder, Platform Engineering', 'rafay', 'rafay.jpg',
     'Rafay builds the platform that keeps Rukh running: the web app, accounts, the database, the admin panel and '
     'deployment.'),
    ('MH', 'Muhammad Huzaifa', 'Co-founder, Product and Quality', 'huzaifa', '',
     'Huzaifa leads the tools students use to get hired: the resume builder, ATS check, roadmap and Interview Room, '
     'and he makes sure every release is tested.'),
)
# The journey from the first idea to launch. The last stop is where Rukh is now.
STORY = (
    ('28 March 2026', 'The idea', 'Research begins on how students in Pakistan choose a career, and what guidance '
     'they are missing.'),
    ('June 2026', 'First prototype', 'A first version ranks careers from a student’s skills and shows the skills '
     'each one still needs.'),
    ('30 September 2026', 'Rukh is built', 'Career matching, roadmaps, resume and interview tools, Study Abroad and '
     '115 careers, built and tested end to end.'),
    ('October 2026', 'Going live', 'Rukh opens to students across Pakistan.'),
)
PATH_SVG = (
    '<svg viewBox="0 0 520 300" class="rz-about-path" role="img" aria-label="Rukh’s path: find careers, learn '
    'skills, get ready, apply">'
    '<path class="rz-draw rz-draw--slow" pathLength="100" d="M 40 236 C 120 236, 150 190, 230 182 S 330 150, '
    '378 118 S 450 60, 480 50" fill="none" stroke-width="7" stroke-linecap="round" style="stroke: var(--rz-tint)">'
    '</path>'
    '<circle cx="40" cy="236" r="9" style="fill: var(--rz-tint)"></circle>'
    '<circle class="rz-pin" cx="230" cy="182" r="9" style="fill: var(--rz-tint); animation-delay: 900ms"></circle>'
    '<circle class="rz-pin" cx="378" cy="118" r="9" style="fill: var(--rz-tint); animation-delay: 1400ms"></circle>'
    '<circle class="rz-halo" cx="480" cy="50" r="10" style="fill: var(--rz-tint); animation-delay: 2300ms"></circle>'
    '<circle class="rz-pin" cx="480" cy="50" r="10" style="fill: var(--rz-surface); stroke: var(--rz-tint); '
    'stroke-width: 5; animation-delay: 1900ms"></circle>'
    '<text x="34" y="268" class="rz-about-path__label">Find careers</text>'
    '<text x="196" y="160" class="rz-about-path__label">Learn skills</text>'
    '<text x="340" y="96" class="rz-about-path__label">Get ready</text>'
    '<text x="456" y="26" class="rz-about-path__label">Apply</text></svg>'
)


SITE_NAV = (
    ('home', 'Home', '/'),
    ('features', 'Features', '/#features'),
    ('how', 'How It Works', '/#how'),
    ('about', 'About', '/about'),
    ('contact', 'Contact Us', '/about#contact'),
)
FOOTER_COLUMNS = (
    ('Product', (('Features', '/#features'), ('How It Works', '/#how'), ('Create an Account', '/signin?mode=create'),
                 ('Try as a Guest', '/#start'))),
    ('Company', (('About Rukh', '/about'), ('Our Team', '/about#team'), ('Our Story', '/about#story'),
                 ('Contact Us', '/about#contact'))),
    ('Legal', (('Terms of Use', '/terms'), ('Privacy Notice', '/privacy'), ('Credits', '/credits'))),
)
# Reveals marked sections as they scroll into view, one after another. Without the script, or with reduced motion,
# everything is simply shown: the hidden starting state only applies once the script has marked the page.
REVEAL_SCRIPT = (
    '<script>(function(){if(!("IntersectionObserver" in window))return;'
    'var root=document.documentElement;root.classList.add("rz-motion");'
    'var io=new IntersectionObserver(function(entries){entries.forEach(function(e){if(!e.isIntersecting)return;'
    'e.target.classList.add("is-in");io.unobserve(e.target);count(e.target);});},'
    '{rootMargin:"0px",threshold:0.01});'
    'var seen=new WeakSet();'
    'function quiet(){return document.body&&document.body.classList.contains("rz-reduce")||'
    'window.matchMedia("(prefers-reduced-motion: reduce)").matches;}'
    'function count(box){if(quiet())return;box.querySelectorAll("[data-count]").forEach(function(el){'
    'var end=parseInt(el.getAttribute("data-count"),10);if(!(end>0))return;var t0=null;'
    'function step(t){if(t0===null)t0=t;var k=Math.min(1,(t-t0)/900);'
    'el.textContent=String(Math.round(end*(1-Math.pow(1-k,3))));if(k<1)requestAnimationFrame(step);}'
    'requestAnimationFrame(step);});}'
    'function scan(){document.querySelectorAll(".rz-reveal").forEach(function(el){'
    'if(!seen.has(el)){seen.add(el);io.observe(el);}});}'
    'new MutationObserver(scan).observe(root,{childList:true,subtree:true});'
    'document.addEventListener("DOMContentLoaded",scan);})();</script>'
)


# Marks the menu link for the part of the page in view: Home, Features and How It Works on the home page, About and
# Contact Us on the About page. A link that is clicked is marked at once, before the page finishes scrolling.
NAV_SCRIPT = (
    '<script>(function(){'
    'var hold=0;'
    'function links(){return document.querySelectorAll(".rz-site-nav a, .rz-site-panel a");}'
    'function mark(href){links().forEach(function(a){var on=a.getAttribute("href")===href;'
    'if(on)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");});}'
    'function top(id){var el=document.getElementById(id);return el?el.getBoundingClientRect().top:Infinity;}'
    'function spy(){if(Date.now()<hold)return;var p=location.pathname;var line=window.innerHeight*0.35;'
    'if(p==="/"){if(!document.getElementById("how"))return;'
    'mark(top("features")<=line?"/#features":top("how")<=line?"/#how":"/");}'
    'else if(p==="/about"){var c=document.getElementById("contact");if(!c)return;'
    'var near=c.getBoundingClientRect().top<=window.innerHeight*0.6||'
    '(window.innerHeight+window.scrollY)>=document.documentElement.scrollHeight-4;'
    'mark(near?"/about#contact":"/about");}}'
    'var queued=false;window.addEventListener("scroll",function(){if(queued)return;queued=true;'
    'requestAnimationFrame(function(){queued=false;spy();});},{passive:true});'
    'document.addEventListener("click",function(e){var a=e.target.closest&&e.target.closest('
    '".rz-site-nav a, .rz-site-panel a");if(!a)return;var h=a.getAttribute("href")||"";'
    'var here=h.split("#")[0]||"/";if(here===location.pathname){mark(h);hold=Date.now()+900;'
    'setTimeout(spy,950);}});'
    'window.addEventListener("hashchange",function(){setTimeout(spy,60);});'
    'document.addEventListener("DOMContentLoaded",function(){setTimeout(spy,300);setTimeout(spy,1200);});'
    '})();</script>'
)


@cache
def _brand_svg(name: str) -> str:
    """A brand mark from Font Awesome Free (CC BY 4.0, see Credits), shown as a link icon."""
    return (STATIC_DIR / 'brands' / f'{name}.svg').read_text(encoding='utf-8')


def brand_icon(name: str) -> ui.html:
    return ui.html(_brand_svg(name), sanitize=False, tag='span').classes('rz-brand-ico').props('aria-hidden=true')


class SiteHeader:
    """The header on every public page: the logo, the main links, the appearance switch and the account buttons.
    On phones the links move into a menu under the header."""

    def __init__(self, active: str, user: User | None, theme_button: Callable[[], None]) -> None:
        with box('rz-site-head', 'header') as self.head:
            with box('rz-site-head__bar'):
                with ui.link(target='/').classes('rz-site-brand').props('aria-label="Rukh home"'):
                    logo('sm')
                    text('Rukh')
                with box('rz-site-nav', 'nav').props('aria-label=Main'):
                    self._links(active)
                with box('rz-site-actions'):
                    theme_button()
                    if user is not None:
                        ui.link('Open Rukh', '/').classes('rz-site-cta')
                    else:
                        ui.link('Sign In', '/signin').classes('rz-site-signin')
                        ui.link('Get Started', '/signin?mode=create').classes('rz-site-cta').mark('site-get-started')
                    self.menu = ui.element('button').classes('rz-site-menu').props(
                        'type=button aria-label="Open menu" aria-expanded=false aria-controls=rz-site-panel')
                    with self.menu:
                        icon('menu', 20, 2)
                    self.menu.on('click', self.toggle)
            with box('rz-site-panel', 'nav').props('id=rz-site-panel aria-label=Menu'):
                self._links(active, close=True)
                if user is None:
                    ui.link('Sign In', '/signin').on('click', self.close)

    def _links(self, active: str, *, close: bool = False) -> None:
        for key, label, target in SITE_NAV:
            item = ui.link(label, target)
            if key == active:
                item.props('aria-current=page')
            if close:
                item.on('click', self.close)

    def toggle(self) -> None:
        self._set_open('is-open' not in self.head.classes)

    def close(self) -> None:
        self._set_open(False)

    def _set_open(self, value: bool) -> None:
        if value:
            self.head.classes(add='is-open')
        else:
            self.head.classes(remove='is-open')
        self.menu.props(f'aria-expanded={"true" if value else "false"} '
                        f'aria-label="{"Close menu" if value else "Open menu"}"')


def site_footer() -> None:
    """The footer on every public page: who Rukh is, how to reach the team, and the links."""
    settings = get_settings()
    with box('rz-site-foot', 'footer'), box('rz-site-foot__inner'):
        with box('rz-site-foot__cols'):
            with box('rz-site-foot__brand'):
                with ui.link(target='/').classes('rz-site-brand').props('aria-label="Rukh home"'):
                    logo('sm', animate=False)
                    text('Rukh')
                text('Career guidance for students and fresh graduates in Pakistan: careers that fit, skills to learn '
                     'and the tools to apply.', 'rz-site-foot__about', 'p')
                social = [(settings.linkedin_muaz, 'linkedin', 'Rukh founder on LinkedIn'),
                          (settings.github_muaz, 'github', 'Rukh on GitHub')]
                social = [item for item in social if item[0].startswith('https://')]
                if social:
                    with box('rz-site-foot__social'):
                        for target, name, label in social:
                            with ui.link(target=target, new_tab=True).props(
                                    f'rel="noopener noreferrer" aria-label="{attr(label)}" title="{attr(label)}"'):
                                brand_icon(name)
            for heading, links in FOOTER_COLUMNS:
                with box('rz-site-foot__col', 'nav').props(f'aria-label="{attr(heading)}"'):
                    text(heading, 'rz-site-foot__head')
                    for label, target in links:
                        ui.link(label, target)
        with box('rz-site-foot__bar'):
            text('© 2026 Rukh. All rights reserved.')
            text('Guidance, not a guarantee. Rukh is not a recruitment or visa agent and never charges for placement.')


class PublicPage:
    """The frame shared by every public page: the site header, the content and the site footer."""

    def __init__(self, active: str) -> None:
        self.active = active
        self.user = session.current_user()
        self.theme = self.user.theme if self.user else session.visitor_theme()
        self.dark = theme.apply(self.theme, reduce_motion=bool(self.user and self.user.reduce_motion))
        ui.add_head_html(REVEAL_SCRIPT + NAV_SCRIPT)

    def frame(self, body: Callable[[], None], *, doc: bool = False, wide: bool = False) -> None:
        with box('rz-pub rz-site'):
            skip = text('Skip to content', 'rz-skip', 'button').props('type=button')
            skip.on('click', js_handler='() => { const m = document.getElementById("main"); '
                                        'if (m) { m.setAttribute("tabindex", "-1"); m.focus(); } }')
            SiteHeader(self.active, self.user, self._theme_button)
            cls = 'rz-site-main' if wide else 'rz-pub__main' + (' rz-pub__main--doc' if doc else '')
            with box(cls, 'main').props('id=main'):
                body()
            site_footer()

    @ui.refreshable_method
    def _theme_button(self) -> None:
        dark = self.theme == 'dark'
        icon_button('sun' if dark else 'moon', 'Switch to light appearance' if dark else 'Switch to dark appearance',
                    self._toggle_theme)

    async def _toggle_theme(self) -> None:
        current = self.theme
        if current == 'auto':
            is_dark = await ui.run_javascript('window.matchMedia("(prefers-color-scheme: dark)").matches', timeout=2)
            current = 'dark' if is_dark else 'light'
        self.theme = 'light' if current == 'dark' else 'dark'
        self.dark.value = theme.dark_value(self.theme)
        if self.user is not None and self.user.id is not None:
            from rukh.services import profiles

            profiles.update_preferences(self.user.id, theme=self.theme)
        else:
            session.set_visitor_theme(self.theme)
        self._theme_button.refresh()


def _section_head(kicker: str, title: str, anchor: str = '') -> None:
    with box('rz-col rz-gap-8'):
        text(kicker, 'rz-kicker')
        heading = text(title, 'rz-h1', 'h2')
        if anchor:
            heading.props(f'id={anchor}-title')


# About


def about_page() -> None:
    page = PublicPage('about')
    ui.page_title('About Rukh')
    page.frame(lambda: _about(page))


def _about(page: PublicPage) -> None:
    settings = get_settings()
    careers = len(get_catalog().occupations)
    with box('rz-about-hero rz-in', 'section').props('aria-labelledby=about-title'):
        with box('rz-col rz-gap-18'):
            text('About Rukh', 'rz-kicker')
            text('A clear direction for every student in Pakistan.', 'rz-display', 'h1').props('id=about-title')
            text('Rukh is a career guidance system for students and fresh graduates. It shows which careers fit '
                 'you, which skills to learn next, how ready your resume is, and which scholarships you can apply '
                 'for. Rukh means direction in Urdu.', 'rz-lead', 'p')
            with box('rz-row rz-row--wrap rz-gap-10').style('padding-top: 6px'):
                if page.user is None:
                    link_button('Get Started', '/signin?mode=create', size='lg')
                else:
                    link_button('Open Rukh', '/', size='lg')
                link_button('Meet the Team', '/about#team', variant='secondary', size='lg')
        with box('rz-card rz-about-pathcard'):
            ui.html(PATH_SVG, sanitize=False)
            text('Rukh’s path: from choosing a career to applying for it.', 'rz-caption').style('text-align: center')

    with box('rz-about-why rz-in rz-d1', 'section').props('aria-labelledby=why-title'):
        with box('rz-col rz-gap-8'):
            text('Why we built Rukh', 'rz-kicker')
            text('Talent is everywhere in Pakistan. Good guidance is not.', 'rz-h1', 'h2').props('id=why-title')
        with box('rz-col rz-gap-14 rz-about-text'):
            text('We watched friends finish their degrees without knowing which jobs suited them, which skills '
                 'employers were asking for, or how to apply for a scholarship abroad. The information existed, but '
                 'it was scattered across hundreds of websites, social media posts and paid consultants.', '', 'p')
            text('We built Rukh to put that guidance in one place. It explains every score it gives, it never '
                 'promises a job or an admission, and it keeps your personal details private.', '', 'p')

    with box('rz-split rz-split--even rz-in rz-d2', 'section').props('aria-label="Vision and mission"'):
        with box('rz-card rz-about-vision'):
            text('Our vision', 'rz-about-vision__kicker')
            text('A Pakistan where every student, in every city, can see a clear path from their degree to a good '
                 'career.', 'rz-about-big', 'p')
        with box('rz-card rz-about-mission'):
            text('Our mission', 'rz-kicker')
            text('Give every student honest and private guidance: careers that fit, skills to learn, tools to '
                 'apply and scholarships to reach for.', 'rz-about-big', 'p')

    with box('rz-col rz-gap-24', 'section').props('id=does aria-labelledby=does-title'):
        _section_head('What Rukh does', 'Everything a student needs, from first choice to first job.', 'does')
        with box('rz-grid-4'):
            for name, title, note in FEATURES:
                with box('rz-card rz-card--pad rz-lift rz-about-feature'):
                    with box('rz-item__box rz-box--blue', 'span'):
                        icon(name, 18, 1.9)
                    text(title, 'rz-h3', 'h3')
                    text(note.format(careers=careers), 'rz-note', 'p')

    with box('rz-col rz-gap-24', 'section').props('aria-labelledby=promises-title'):
        _section_head('What we stand for', 'Four promises we keep.', 'promises')
        with box('rz-card rz-about-promises', 'ol'):
            for number, title, note in PROMISES:
                with box('rz-about-promise', 'li'):
                    text(number, 'rz-kicker')
                    text(title, 'rz-h3', 'h3')
                    text(note, 'rz-note', 'p')

    with box('rz-col rz-gap-24', 'section').props('id=team aria-labelledby=team-title'):
        _section_head('The team', 'Three founders, one direction.', 'team')
        with box('rz-card rz-about-founder', 'article'):
            _photo('muaz.jpg', 'Muhammad Muaz', 'rz-about-photo rz-about-photo--lead')
            with box('rz-col rz-gap-12 rz-about-founder__text'):
                with box('rz-col rz-gap-2'):
                    text('Muhammad Muaz', 'rz-about-name', 'h3')
                    text('Founder and CEO', 'rz-about-role')
                text('Muaz leads Rukh and builds its AI and data engine: career matching, the Match Score '
                     'explanations, the skill roadmap and Ask Rukh. He holds the IBM AI Engineering Professional '
                     'Certificate.', 'rz-note rz-about-bio', 'p')
                _social_links('Muhammad Muaz', settings.linkedin_muaz, settings.github_muaz)
                with box('rz-about-quote', 'figure'):
                    text('“I built Rukh for the student I was in my first semester, full of ambition, with no one to '
                         'ask where to begin. If Rukh helps one student in a small town find the right career, it has '
                         'done its job.”', 'rz-about-quote__text', 'blockquote')
        with box('rz-split rz-split--even'):
            for initials_text, name, role, key, photo, note in COFOUNDERS:
                with box('rz-card rz-card--lg rz-about-member', 'article'):
                    with box('rz-row rz-gap-16'):
                        if photo:
                            _photo(photo, name, 'rz-about-photo')
                        else:
                            text(initials_text, 'rz-about-photo rz-about-photo--initials').props('aria-hidden=true')
                        with box('rz-col rz-gap-2').style('min-width: 0'):
                            text(name, 'rz-about-name rz-about-name--sm', 'h3')
                            text(role, 'rz-about-role')
                    text(note, 'rz-note rz-about-bio', 'p')
                    _social_links(name, str(getattr(settings, f'linkedin_{key}')),
                                  str(getattr(settings, f'github_{key}')))

    with box('rz-col rz-gap-24', 'section').props('id=story aria-labelledby=story-title'):
        _section_head('Our story so far', 'From an idea to a live product.', 'story')
        with box('rz-about-story', 'ol'):
            for index, (when, title, note) in enumerate(STORY):
                now = index == len(STORY) - 1
                with box('rz-about-story__item' + (' is-now' if now else ''), 'li').props(
                        'aria-current=step' if now else ''):
                    with box('rz-about-story__mark', 'span').props('aria-hidden=true'):
                        box('rz-about-story__dot', 'span')
                    with box('rz-row rz-gap-8'):
                        text(when, 'rz-kicker')
                        if now:
                            text('Now', 'rz-pill rz-pill--green rz-about-story__now')
                    text(title, 'rz-h3', 'h3')
                    text(note, 'rz-note', 'p')

    _contact_section(page)


def _photo(filename: str, name: str, cls: str) -> None:
    ui.element('img').classes(cls).props(f'src="{STATIC_URL}/team/{attr(filename)}" alt="{attr(name)}" loading=lazy')


def _social_links(name: str, linkedin: str, github: str) -> None:
    """LinkedIn and GitHub buttons for one person, with each site's own mark. Each appears only when it is set, and
    only for https links."""
    pairs = ((linkedin, 'LinkedIn', 'linkedin'), (github, 'GitHub', 'github'))
    links = [(url, label, mark) for url, label, mark in pairs if url.startswith('https://')]
    if not links:
        return
    with box('rz-row rz-gap-8 rz-row--wrap rz-about-chips'):
        for url, label, mark in links:
            with ui.link(target=url, new_tab=True).classes('rz-btn rz-btn--secondary rz-btn--sm rz-about-social').props(
                    f'rel="noopener noreferrer" aria-label="{attr(name)} on {label}"'):
                brand_icon(mark)
                text(label)


def _contact_section(page: PublicPage) -> None:
    with box('rz-split rz-split--top rz-about-contact', 'section').props('id=contact aria-labelledby=contact-title'):
        with box('rz-col rz-gap-18'):
            _section_head('Contact', 'Talk to us.', 'contact')
            text('Questions, ideas, a university that wants to use Rukh, or a mistake you found: we read every '
                 'message.', 'rz-lead', 'p').style('font-size: 17px')
            with box('rz-card rz-card--list rz-rows rz-about-reach'):
                contact_details()
        ContactForm(page.user).build()


def contact_details() -> None:
    """Email, LinkedIn (when set) and location, one row each. Shown only where people contact the team: the Contact
    section of the About page and Help and About inside Rukh."""
    settings = get_settings()
    rows = [('mail', 'Email', settings.contact_email, f'mailto:{settings.contact_email}')]
    if settings.linkedin_company.startswith('https://'):
        rows.append(('link', 'LinkedIn', 'Rukh company page', settings.linkedin_company))
    rows.append(('location', 'Based in', 'Multan, Pakistan', ''))
    for name, label, value, target in rows:
        with box('rz-row rz-gap-12').style('padding: 12px'):
            with box('rz-item__box rz-box--blue', 'span'):
                icon(name, 16, 1.9)
            with box('rz-col rz-gap-2'):
                text(label, 'rz-caption')
                if target:
                    ui.link(value, target, new_tab=target.startswith('https')).classes(
                        'rz-strong rz-plain rz-about-contact__link')
                else:
                    text(value, 'rz-strong')


class ContactForm:
    """The message form shared by the public About page and Help and About inside Rukh."""

    def __init__(self, user: User | None) -> None:
        self.user = user
        self.sent = False

    def build(self) -> None:
        with box('rz-card rz-card--lg', 'form').props('onsubmit="return false" aria-labelledby=msg-title'):
            self._body()

    @ui.refreshable_method
    def _body(self) -> None:
        if self.sent:
            with box('rz-col rz-gap-12 rz-about-sent').props('role=status'):
                with box('rz-item__box rz-box--green', 'span'):
                    icon('check', 18, 2.4)
                text('Message sent', 'rz-h2', 'h3').props('id=msg-title')
                text('Thank you. Your message reached the Rukh team, and we will reply to your email.', 'rz-note',
                     'p')
                button('Send Another Message', self._again, variant='secondary', size='sm')
            return
        text('Send a message', 'rz-h2', 'h3').props('id=msg-title')
        user = self.user
        with box('rz-form-grid'):
            with box('rz-col rz-gap-6'):
                text('Your name', 'rz-fg__label', 'label').props('for=rz-c-name')
                self.name = field(placeholder='Full name').props('for=rz-c-name autocomplete=name').mark(
                    'contact-name')
            with box('rz-col rz-gap-6'):
                text('Your email', 'rz-fg__label', 'label').props('for=rz-c-email')
                self.email = field(placeholder='name@example.com').props(
                    'for=rz-c-email type=email autocomplete=email').mark('contact-email')
        if user is not None and not user.is_guest:
            self.name.value = user.name
            self.email.value = user.email or ''
        with box('rz-col rz-gap-6'):
            text('Topic', 'rz-fg__label', 'label').props('for=rz-c-topic')
            self.topic = select(dict(contact.TOPICS), 'general', label='Topic').props('for=rz-c-topic')
        with box('rz-col rz-gap-6'):
            text('Message', 'rz-fg__label', 'label').props('for=rz-c-msg')
            self.message = area(placeholder='How can we help?').props(
                f'for=rz-c-msg maxlength={contact.MAX_MESSAGE}').classes('rz-area--short').mark('contact-message')
        self.errors = box('rz-col').props('aria-live=polite')
        with box('rz-row rz-row--between rz-row--wrap rz-gap-10'):
            text('We use your email only to reply. Rukh does not add you to any mailing list.', 'rz-caption')
            button('Send Message', self._send).mark('contact-send')

    def _send(self) -> None:
        user = self.user
        user_id = user.id if user is not None and not user.is_guest else None
        try:
            contact.send(self.name.value or '', self.email.value or '', self.topic.value or 'general',
                         self.message.value or '', user_id, ip=session.client_ip())
        except contact.ContactError as error:
            self.errors.clear()
            with self.errors:
                alert(str(error))
            return
        from rukh.services import admin

        admin.record('contact.sent')
        self.sent = True
        self._body.refresh()

    def _again(self) -> None:
        self.sent = False
        self._body.refresh()


# Documents


def _doc(title: str, intro: str, sections: Sequence[tuple[str, Sequence[str]]]) -> None:
    with box('rz-col rz-gap-12 rz-in'):
        text(f'Last updated {UPDATED}', 'rz-kicker')
        text(title, 'rz-h1', 'h1')
        text(intro, 'rz-lead', 'p').style('font-size: 17px')
    with box('rz-card rz-card--lg rz-prose rz-in rz-d1', 'article'):
        for heading, paragraphs in sections:
            text(heading, '', 'h2')
            items = [p for p in paragraphs if p.startswith('• ')]
            for paragraph in paragraphs:
                if not paragraph.startswith('• '):
                    text(paragraph, '', 'p')
            if items:
                with box('', 'ul'):
                    for item in items:
                        text(item[2:], '', 'li')


TERMS = (
    ('Who Rukh is for', (
        'Rukh is a career guidance service for students and fresh graduates in Pakistan who are 18 or older. '
        'By creating an account or continuing as a guest you confirm that you are 18 or older and that you accept '
        'these terms and the Privacy Notice.',)),
    ('Guidance, not a guarantee', (
        'Match Scores, the Readiness Index, ATS scores, interview feedback and scholarship fit are estimates from '
        'Rukh’s own data and rules. They show fit and progress, not the chance of getting a job, a visa or an '
        'admission, and they can be wrong.',
        'Rukh is not a recruitment agency, an employer, a visa or immigration adviser or an education consultant. '
        'It never applies for jobs or scholarships for you, contacts employers or universities, books tests or '
        'charges for placement.',
        'Scholarship information is written in Rukh’s own words from each programme’s official website, with usual '
        'months instead of exact dates. Rules change every year: always confirm them on the official website before '
        'you apply.')),
    ('Your account', (
        'Keep your password private. You are responsible for what is done with your account. Guest sessions and '
        'everything in them are deleted after 24 hours. You can download or delete your data at any time in '
        'Settings.',)),
    ('Using Rukh fairly', (
        'Use Rukh for your own career planning. Do not upload documents that are not yours, try to reach other '
        'people’s data, overload or attack the service, or use Ask Rukh or the Interview Room to produce harmful or '
        'unlawful content.',
        '• Rukh gives feedback on your statements but never writes them for you, and it never writes reference '
        'letters or official documents for anyone.',
        '• Do not upload copies of your CNIC, passport or medical certificate. Rukh tracks them by date only.')),
    ('AI features', (
        'Ask Rukh and the Interview Room may use cloud AI models when an administrator has set them up. Your '
        'name, email address, phone number, CNIC number and profile links are removed before any text is sent. AI '
        'answers can be wrong; check important facts with your university career office or the official source.',
        'Talk to Rukh is off until you turn it on. When it is on, your voice recording is sent to Groq or Google '
        'Gemini, whichever is set up, to be written down; Rukh does not keep it. Do not say ID numbers or other '
        'people’s details out loud while recording.',)),
    ('Content from others', (
        'Learning resources, test providers, scholarship programmes and data sources belong to their owners. Rukh '
        'links to free courses but does not control them. See Credits for the data Rukh uses and its licences.',)),
    ('Changes and contact', (
        'Rukh may change these terms as the service grows. The date at the top shows the latest version. Questions '
        'are welcome through the contact form on the About page.',)),
)

PRIVACY = (
    ('What Rukh stores', (
        'Your name, email address and a password hash; your skills, education, interest answers, target career and '
        'plan after your degree; roadmap progress; resume, ATS checks, cover letters and LinkedIn check text; '
        'interview answers and scores; job applications you track; study details, saved scholarships, statements and '
        'referee details you enter; files you upload to Documents; and chats with Ask Rukh if you keep chat history '
        'on.',)),
    ('What Rukh never stores', (
        '• Copies or numbers of your CNIC, passport or medical certificate. These are tracked by status and expiry '
        'date only.',
        '• Your password in readable form. It is stored only as an Argon2 hash.',
        '• Payment details. Rukh takes no payments.',
        '• Voice recordings. Talk to Rukh sends a recording to be written down and keeps only the written text, and '
        'only in your chat history if you keep chat history on.')),
    ('Where your data is kept', (
        'Everything is kept in Rukh’s own database and data folder on the computer or server that runs Rukh. '
        'Uploaded files stay in that data folder and are never sent to an AI service.',)),
    ('AI services', (
        'Only Ask Rukh and the Interview Room can use an outside AI service, and only when an administrator has set '
        'one up and you have not chosen Local Only in Settings. Personal details are removed before any text is '
        'sent. The ATS Check, scholarship fit, document checks, statement checks and interview scores run inside '
        'Rukh.',)),
    ('Talk to Rukh (voice)', (
        'Voice is off until you agree to turn it on, and always off with Local Only. When you speak, your recording '
        'goes from your browser to Rukh and on to Groq, or Google Gemini when only Gemini is set up, which writes it '
        'down and notes the language it was spoken in. Rukh answers questions in English. On Gemini’s free '
        'tier Google may use what it receives to improve its products. A recording is the one thing that cannot '
        'have personal details removed first, which is why you choose it yourself. Rukh holds the recording only '
        'while it is written down and never saves it. The written question is then handled like a typed one, with '
        'personal details removed before any AI model answers. Replies are read aloud by your own device, so no '
        'text is sent anywhere to be spoken. Turn voice off at any time in Settings, Privacy and AI.',)),
    ('How long it is kept', (
        'Account data stays until you delete it. Chats are deleted after 30 days. Guest sessions are deleted after '
        '24 hours. Messages sent from the About page are kept until the team has answered them.',)),
    ('Your choices', (
        'You can download everything Rukh stores about you as a file, delete chats, turn off chat history, keep AI '
        'local only, and delete your account with all its data and files, all from Settings.',)),
    ('Administrators', (
        'Administrators manage careers, scholarships and learning resources. They see each account’s name, email '
        'address, join date and last active date, and anonymous usage counts. The Admin Console does not show a '
        'student’s resume, documents, chats or test answers.',)),
    ('Cookies', (
        'Rukh uses one signed cookie to keep you signed in. It uses no advertising, analytics or tracking cookies.',)),
    ('Age', ('Rukh is only for people aged 18 or older.',)),
)


def terms_page() -> None:
    page = PublicPage('')
    ui.page_title('Terms of Use · Rukh')
    page.frame(lambda: _doc('Terms of Use', 'The rules for using Rukh, in plain English.', TERMS), doc=True)


def privacy_page() -> None:
    page = PublicPage('')
    ui.page_title('Privacy Notice · Rukh')
    page.frame(lambda: _doc('Privacy Notice', 'What Rukh stores about you, why, and the choices you have.',
                            PRIVACY), doc=True)


def credits_page() -> None:
    page = PublicPage('')
    ui.page_title('Credits · Rukh')
    page.frame(_credits, doc=True)


def _credits() -> None:
    catalog = get_catalog()
    source = catalog_source()
    imported = 'ESCO' in source
    sections: list[tuple[str, Sequence[str]]] = [
        ('Career catalogue', (
            f'The careers in use come from: {source}, with {len(catalog.occupations)} careers and '
            f'{len(catalog.skills)} skills. Careers are grouped by ISCO-08, the International Labour Organization’s '
            'occupation codes.',
            'Rukh’s starter catalogue was written by the Rukh team. Administrators can replace it with an import of '
            'the ESCO classification and add O*NET interest profiles with the tools included in Rukh.' if not imported
            else 'This catalogue was imported from the ESCO classification.')),
        ('ESCO', (
            'When ESCO data is imported: this service uses the ESCO classification of the European Commission. ESCO '
            'is © European Union, licensed under the Creative Commons Attribution 4.0 International licence '
            '(CC BY 4.0).',)),
        ('O*NET', (
            'When O*NET interest data is imported: this page includes information from the O*NET 31.0 Database by '
            'the U.S. Department of Labor, Employment and Training Administration (USDOL/ETA). Used under the CC BY '
            '4.0 license. O*NET® is a trademark of USDOL/ETA. Rukh has modified all or some of this information. '
            'USDOL/ETA has not approved, endorsed, or tested these modifications.',)),
        ('Interest Test', (
            'The 30 interest statements were written by the Rukh team and follow the Holland (RIASEC) model.',)),
        ('Scholarships and guides', (
            'Scholarship facts, English test comparisons and attestation steps are written in Rukh’s own words from '
            'official sources and checked on the dates shown. Rukh shows no logos and no official links for '
            'scholarships.',
            'Top 50 university tags use the QS World University Rankings 2027, published by QS Quacquarelli Symonds '
            'in June 2026. Ranks are shown as published, and an equals sign means a shared rank.',)),
        ('Learning resources', (
            'Courses and guides belong to their providers. Rukh links to them and copies no course content.',)),
        ('Software', (
            'Rukh is built with Python and these open-source projects: NiceGUI, FastAPI, Quasar and Vue (MIT); '
            'SQLModel and SQLAlchemy (MIT); Pydantic (MIT); RapidFuzz (MIT); argon2-cffi (MIT); HTTPX (BSD); '
            'pdfplumber (MIT); python-docx (MIT); ReportLab (BSD); Pillow (MIT-CMU); and optionally LightGBM (MIT) '
            'and NumPy (BSD).',)),
        ('Type and icons', (
            'The Geist typeface is by Vercel and basement.studio under the SIL Open Font Licence 1.1. The icons and '
            'the Rukh mark were drawn for Rukh. The illustration on the home page was provided by the Rukh team.',
            'The GitHub and LinkedIn marks are Font Awesome Free 6.6.0 icons by Fonticons, Inc., '
            'licensed under CC BY 4.0. GitHub and LinkedIn are trademarks of their owners.')),
    ]
    _doc('Credits', 'The data, content and software Rukh is built on, and their licences.', sections)
