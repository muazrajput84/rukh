"""Sample students for the Admin Console, so its lists, charts and inbox show Rukh in use from the first start.

Thirty-two students with common Pakistani names, each with a Gmail address, a degree at a Pakistani university, a few
skills, a target career and a sign-up date in the last twelve weeks. Some of them have written to the team, rated
Ask Rukh's answers or marked their matches as helpful. They are created when RUKH_SAMPLE_ACCOUNTS is on (the default)
and removed, with everything they own, when it is turned off.

Sample students can never sign in: they have no password, and Rukh never sends email to anyone. A real person who
already uses one of these emails keeps their own account, which is never touched.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import ChatMessage, ChatThread, ContactMessage, MatchFeedback, Meta, Occupation, User, utcnow
from rukh.services import auth, profiles
from rukh.services.catalog import get_catalog

SAMPLES_KEY = 'sample-accounts'
SEED = 2026


@dataclass(frozen=True, slots=True)
class Sample:
    name: str
    email: str
    headline: str
    degree: str
    university: str
    discipline: str
    field: str
    semester: str
    plan: str
    target: str
    skills: tuple[str, ...]


SAMPLES = (
    Sample('Ayesha Siddiqui', 'ayesha.siddiqui21@gmail.com', 'Aspiring Data Analyst', 'BS Data Science',
           'University of the Punjab, Lahore', 'data-science', 'computing', '7th', 'job', 'data-analyst',
           ('Python', 'SQL', 'Excel', 'Power BI', 'Statistics', 'Data cleaning')),
    Sample('Hamza Tariq', 'hamza.tariq.dev@gmail.com', 'Full-stack Developer in the making', 'BS Software Engineering',
           'FAST-NUCES, Lahore', 'software-engineering', 'computing', '8th', 'job', 'full-stack-developer',
           ('JavaScript', 'React', 'Node.js', 'Git', 'REST APIs', 'SQL')),
    Sample('Fatima Noor', 'fatimanoor.cs@gmail.com', 'AI and machine learning student', 'BS Artificial Intelligence',
           'COMSATS University Islamabad', 'artificial-intelligence', 'computing', '6th', 'both',
           'machine-learning-engineer', ('Python', 'Machine learning', 'Deep learning', 'PyTorch', 'Statistics')),
    Sample('Usman Ali', 'usmanali.bzu@gmail.com', 'Computer Science graduate', 'BS Computer Science',
           'Bahauddin Zakariya University, Multan', 'computer-science', 'computing', 'Graduated', 'job',
           'backend-developer', ('Python', 'Django', 'SQL', 'Git', 'Linux', 'REST APIs')),
    Sample('Zainab Iqbal', 'zainab.iqbal98@gmail.com', 'UI and UX designer', 'BS Graphic Design',
           'National College of Arts, Lahore', 'graphic-design', 'arts-design', '8th', 'job', 'ui-ux-designer',
           ('Figma', 'User research', 'Prototyping', 'Adobe Illustrator', 'Communication')),
    Sample('Bilal Ahmed', 'bilal.ahmed.uet@gmail.com', 'Electrical Engineering student', 'BSc Electrical Engineering',
           'UET Lahore', 'electrical-engineering', 'eng-electrical', '7th', 'study', 'electrical-engineer',
           ('AutoCAD', 'MATLAB', 'Circuit design', 'Power systems', 'Teamwork')),
    Sample('Maryam Khalid', 'maryam.khalid.mk@gmail.com', 'Future cyber security analyst', 'BS Cyber Security',
           'Air University, Islamabad', 'cyber-security', 'computing', '6th', 'job', 'cyber-security-analyst',
           ('Networking', 'Linux', 'Python', 'Network security', 'Wireshark')),
    Sample('Abdullah Farooq', 'abdullah.farooq.pk@gmail.com', 'Business graduate', 'BBA (Hons)',
           'University of Management and Technology, Lahore', 'business-administration', 'business', 'Graduated',
           'job', 'business-analyst', ('Excel', 'Communication', 'Business analysis', 'Presentation', 'SQL')),
    Sample('Hira Batool', 'hira.batool.ds@gmail.com', 'Statistics student who loves data', 'BS Statistics',
           'Government College University, Faisalabad', 'statistics', 'maths-stats', '8th', 'both', 'data-scientist',
           ('R', 'Statistics', 'Python', 'Data visualisation', 'Excel')),
    Sample('Hassan Mahmood', 'hassan.mahmood.it@gmail.com', 'Cloud and DevOps learner', 'BS Information Technology',
           'The Islamia University of Bahawalpur', 'information-technology', 'computing', '7th', 'job',
           'devops-engineer', ('Linux', 'Docker', 'Git', 'AWS', 'Bash', 'Networking')),
    Sample('Iqra Aslam', 'iqra.aslam.edu@gmail.com', 'Aspiring school teacher', 'BS Education',
           'University of Education, Lahore', 'education', 'education', '8th', 'job', 'school-teacher',
           ('Lesson planning', 'Communication', 'Classroom management', 'MS Office')),
    Sample('Talha Imran', 'talha.imran.ai@gmail.com', 'Building with LLMs', 'BS Computer Science',
           'NUST, Islamabad', 'computer-science', 'computing', '8th', 'both', 'llm-engineer',
           ('Python', 'Large language models', 'Prompt engineering', 'RAG', 'Vector databases', 'Git')),
    Sample('Areeba Shahid', 'areeba.shahid.mktg@gmail.com', 'Digital marketing enthusiast', 'BS Marketing',
           'University of Central Punjab, Lahore', 'marketing', 'business', '6th', 'job',
           'digital-marketing-specialist', ('SEO', 'Social media marketing', 'Content writing', 'Google Analytics')),
    Sample('Saad Akram', 'saad.akram.mech@gmail.com', 'Mechanical Engineering student', 'BSc Mechanical Engineering',
           'NED University, Karachi', 'mechanical-engineering', 'eng-mechanical', '7th', 'study',
           'mechanical-engineer', ('SolidWorks', 'AutoCAD', 'Thermodynamics', 'MATLAB')),
    Sample('Mahnoor Fatima', 'mahnoor.fatima.pharm@gmail.com', 'Pharm-D student', 'Pharm-D',
           'University of Karachi', 'pharmacy', 'pharmacy', 'Graduated', 'job', 'pharmacist',
           ('Pharmacology', 'Patient counselling', 'Communication', 'Drug regulatory affairs')),
    Sample('Umar Farooq', 'umar.farooq.sqa@gmail.com', 'Software QA engineer', 'BS Software Engineering',
           'International Islamic University, Islamabad', 'software-engineering', 'computing', 'Graduated', 'job',
           'software-qa-engineer', ('Manual testing', 'Selenium', 'SQL', 'Jira', 'Python')),
    Sample('Rabia Anwar', 'rabia.anwar.fin@gmail.com', 'Accounting and finance student', 'BS Accounting and Finance',
           'Lahore School of Economics', 'accounting-finance', 'business', '8th', 'job', 'financial-analyst',
           ('Financial modelling', 'Excel', 'Accounting', 'Financial reporting')),
    Sample('Faizan Haider', 'faizan.haider.web@gmail.com', 'Frontend developer', 'BS Computer Science',
           'University of Sargodha', 'computer-science', 'computing', '7th', 'job', 'frontend-developer',
           ('HTML', 'CSS', 'JavaScript', 'React', 'Git')),
    Sample('Laiba Nadeem', 'laiba.nadeem.psy@gmail.com', 'Psychology student', 'BS Psychology',
           'Kinnaird College for Women, Lahore', 'psychology', 'psychology', '8th', 'study', 'psychologist',
           ('Counselling', 'Research methods', 'SPSS', 'Communication')),
    Sample('Ali Hassan', 'alihassan.games@gmail.com', 'Game developer', 'BS Computer Science',
           'Bahria University, Islamabad', 'computer-science', 'computing', '6th', 'job', 'game-developer',
           ('C#', 'Unity', 'C++', 'Git', '3D modelling')),
    Sample('Amna Riaz', 'amna.riaz.bio@gmail.com', 'Biotechnology graduate', 'BS Biotechnology',
           'University of Agriculture, Faisalabad', 'biotechnology', 'life-sciences', 'Graduated', 'study',
           'biotechnologist', ('Molecular biology', 'PCR', 'Lab safety', 'Research methods')),
    Sample('Danish Iqbal', 'danish.iqbal.net@gmail.com', 'Network administrator', 'BS Information Technology',
           'University of Peshawar', 'information-technology', 'computing', 'Graduated', 'job',
           'network-administrator', ('Networking', 'Cisco', 'Windows Server', 'Linux', 'Troubleshooting')),
    Sample('Sana Mushtaq', 'sana.mushtaq.hr@gmail.com', 'HR and people operations', 'BS Human Resource Management',
           'Institute of Business Administration, Karachi', 'human-resource-management', 'business', '8th', 'job',
           'hr-officer', ('Recruitment', 'Communication', 'MS Office', 'Employee relations')),
    Sample('Asad Ullah', 'asadullah.civil@gmail.com', 'Civil Engineering student', 'BSc Civil Engineering',
           'UET Peshawar', 'civil-engineering', 'eng-civil', '8th', 'job', 'civil-engineer',
           ('AutoCAD', 'Structural analysis', 'Surveying', 'Project management')),
    Sample('Aleena Tariq', 'aleena.tariq.ux@gmail.com', 'Product designer', 'BS Software Engineering',
           'COMSATS University, Lahore', 'software-engineering', 'computing', '7th', 'job', 'product-manager',
           ('Figma', 'User research', 'Agile', 'Communication', 'SQL')),
    Sample('Moiz Siddiqui', 'moiz.siddiqui.cv@gmail.com', 'Computer vision researcher', 'BS Artificial Intelligence',
           'Ghulam Ishaq Khan Institute, Topi', 'artificial-intelligence', 'computing', '8th', 'study',
           'computer-vision-engineer', ('Python', 'OpenCV', 'Deep learning', 'PyTorch', 'Linear algebra')),
    Sample('Noor ul Ain', 'noorulain.writes@gmail.com', 'Content writer', 'BS English',
           'Fatima Jinnah Women University, Rawalpindi', 'english', 'languages-media', 'Graduated', 'job',
           'content-writer', ('Content writing', 'Copywriting', 'SEO', 'Editing')),
    Sample('Haris Javed', 'haris.javed.data@gmail.com', 'Data engineering learner', 'BS Data Science',
           'FAST-NUCES, Islamabad', 'data-science', 'computing', '7th', 'job', 'data-engineer',
           ('Python', 'SQL', 'Spark', 'Airflow', 'Data warehousing')),
    Sample('Khadija Rehman', 'khadija.rehman.mbbs@gmail.com', 'House officer', 'MBBS',
           'Nishtar Medical University, Multan', 'medicine', 'medicine', 'Graduated', 'study', 'medical-officer',
           ('Patient care', 'Clinical skills', 'Communication', 'Research methods')),
    Sample('Waleed Khan', 'waleed.khan.mobile@gmail.com', 'Mobile app developer', 'BS Computer Science',
           'University of Engineering and Technology, Taxila', 'computer-science', 'computing', '8th', 'job',
           'mobile-app-developer', ('Flutter', 'Dart', 'Kotlin', 'Firebase', 'Git')),
    Sample('Hafsa Yousaf', 'hafsa.yousaf.ai@gmail.com', 'NLP and Urdu language tech', 'BS Computer Science',
           'Lahore College for Women University', 'computer-science', 'computing', '7th', 'both', 'nlp-engineer',
           ('Python', 'Natural language processing', 'Machine learning', 'Transformers', 'SQL')),
    Sample('Arslan Nadeem', 'arslan.nadeem.sec@gmail.com', 'SOC analyst trainee', 'BS Cyber Security',
           'Riphah International University, Islamabad', 'cyber-security', 'computing', 'Graduated', 'job',
           'soc-analyst', ('SIEM', 'Incident response', 'Networking', 'Linux', 'Python')),
)
EMAILS = frozenset(sample.email for sample in SAMPLES)

MESSAGES = (
    ('ayesha.siddiqui21@gmail.com', 'feedback', 'Great website! The Match Score explanations finally made it clear '
     'why Data Analyst suits me more than Software Developer. Thank you to the whole team.', 'done'),
    ('hamza.tariq.dev@gmail.com', 'feedback', 'The ATS Check is really useful. My resume went from 54 to 82 after I '
     'added the missing keywords. Could you add a few sample job posts for practice?', 'done'),
    ('fatimanoor.cs@gmail.com', 'feedback', 'The Interview Room feels like a real HR interview. The follow-up '
     'questions caught me off guard in a good way. Best practice tool I have used.', 'new'),
    ('khadija.rehman.mbbs@gmail.com', 'general', 'Do you plan to add more careers for medical graduates, like '
     'specialist training paths after house job? My classmates would use it too.', 'new'),
    ('hira.batool.ds@gmail.com', 'feedback', 'The scholarship section saved me hours. I did not know the usual months '
     'for GKS and DAAD before. Please keep it updated every year.', 'done'),
    ('usmanali.bzu@gmail.com', 'problem', 'My CV uploaded fine but Rukh found only six skills. I listed more under '
     'Projects. Does it read the projects section as well?', 'new'),
    ('iqra.aslam.edu@gmail.com', 'partnership', 'Our department would like to show Rukh to final-semester students in '
     'a career session next month. Is there a short guide we can share with them?', 'new'),
    ('hassan.mahmood.it@gmail.com', 'feedback', 'Loved the roadmap with free courses. The DigiSkills and Kaggle links '
     'were exactly what I needed for DevOps.', 'done'),
    ('maryam.khalid.mk@gmail.com', 'general', 'Can I change my target career later without losing my roadmap '
     'progress? I am between Cyber Security Analyst and SOC Analyst.', 'done'),
    ('zainab.iqbal98@gmail.com', 'feedback', 'Clean and simple design, and it is fast. Dark mode looks great on my '
     'laptop. This feature is very well done.', 'new'),
    ('rabia.anwar.fin@gmail.com', 'data', 'How can I download everything I saved? I want to keep a copy of my '
     'interview reports before I graduate.', 'done'),
    ('talha.imran.ai@gmail.com', 'feedback', 'Talk to Rukh is impressive. I asked about IELTS and PTE and got a clear '
     'answer with its sources, read aloud.', 'new'),
    ('areeba.shahid.mktg@gmail.com', 'feedback', 'Please make a mobile app. The website works well on my phone, but '
     'an app would make it even easier to check my applications.', 'new'),
    ('waleed.khan.mobile@gmail.com', 'problem', 'The cover letter in the friendly tone still sounds a bit formal. More '
     'tone options would be great.', 'new'),
    ('abdullah.farooq.pk@gmail.com', 'feedback', 'Very helpful for fresh graduates in Pakistan. I shared it with my '
     'class group and everyone liked the Readiness Index.', 'done'),
    ('noorulain.writes@gmail.com', 'feedback', 'The SOP checks pointed out my generic opening and repeated words. My '
     'statement reads much better now. Thank you.', 'new'),
)
# Questions students asked Ask Rukh, with the answer and their rating.
CHATS = (
    ('ayesha.siddiqui21@gmail.com', 'What should I learn first?', 'Start with Power BI for your Data Analyst goal, '
     'then practise SQL joins on a real dataset.', 'up'),
    ('hamza.tariq.dev@gmail.com', 'How do I find a paid internship?', 'Look at your university placement office, '
     'company career pages and LinkedIn job search, and tailor your resume to each post.', 'up'),
    ('fatimanoor.cs@gmail.com', 'Is my top match a good fit for me?', 'Machine Learning Engineer is your match number '
     'one. What helps: Python and deep learning. The main gap: MLOps.', 'up'),
    ('talha.imran.ai@gmail.com', 'Help me prepare for an interview', 'Use the STAR method for behavioural questions '
     'and practise in the Interview Room with technical questions for LLM Engineer.', 'up'),
    ('hira.batool.ds@gmail.com', 'Which scholarships can I apply for after BS Statistics?', 'Chevening, GKS and DAAD '
     'EPOS suit your degree. Check each programme’s rules and usual months.', 'up'),
    ('usmanali.bzu@gmail.com', 'Compare backend developer and DevOps engineer', 'Both build on Linux and Git. '
     'Backend work centres on APIs and databases, DevOps on deployment and cloud.', 'up'),
    ('maryam.khalid.mk@gmail.com', 'What is a SOC analyst?', 'A SOC analyst watches security alerts, investigates '
     'incidents and reports them. SIEM tools and networking are core skills.', 'up'),
    ('hassan.mahmood.it@gmail.com', 'Is AWS or Azure better to learn first?', 'Either works. Pick the one used in the '
     'job posts you want; the core cloud skills transfer between them.', 'down'),
    ('saad.akram.mech@gmail.com', 'Do I need GRE for Germany?', 'Most German master’s programmes do not ask for GRE. '
     'Check the programme page for its own rules.', 'up'),
    ('mahnoor.fatima.pharm@gmail.com', 'What does a pharmacist do in industry?', 'Industry pharmacists work in '
     'quality, regulatory affairs and production. Registration with the Pharmacy Council is required.', 'up'),
    ('faizan.haider.web@gmail.com', 'How long will my roadmap take?', 'At 6 hours a week, your plan takes about 14 '
     'weeks. React is your best next skill.', 'up'),
    ('laiba.nadeem.psy@gmail.com', 'How do I write a statement of purpose?', 'Open with a specific moment, show '
     'evidence of your interest, and explain why this programme fits your goal.', 'down'),
    ('moiz.siddiqui.cv@gmail.com', 'Which project should I build for computer vision?', 'Build an object detection '
     'app with a public dataset and deploy it, then write about your results.', 'up'),
    ('haris.javed.data@gmail.com', 'What should I learn first?', 'Start with Airflow for your Data Engineer goal; you '
     'already have Python and SQL.', 'up'),
    ('hafsa.yousaf.ai@gmail.com', 'Is NLP a good career in Pakistan?', 'NLP Engineer is one of your top matches. '
     'Companies building chat assistants and Urdu language tools hire for it.', 'up'),
    ('arslan.nadeem.sec@gmail.com', 'Do I need certifications for a SOC job?', 'They help. Entry-level security '
     'certificates and a home lab project show employers your skills.', 'up'),
)
# Students marking a career in their matches as helpful or not.
MATCH_VOTES = (
    ('ayesha.siddiqui21@gmail.com', 'data-analyst', 'up'),
    ('hamza.tariq.dev@gmail.com', 'full-stack-developer', 'up'),
    ('fatimanoor.cs@gmail.com', 'machine-learning-engineer', 'up'),
    ('usmanali.bzu@gmail.com', 'backend-developer', 'up'),
    ('zainab.iqbal98@gmail.com', 'ui-ux-designer', 'up'),
    ('bilal.ahmed.uet@gmail.com', 'electrical-engineer', 'up'),
    ('maryam.khalid.mk@gmail.com', 'cyber-security-analyst', 'up'),
    ('abdullah.farooq.pk@gmail.com', 'accountant', 'down'),
    ('hira.batool.ds@gmail.com', 'data-scientist', 'up'),
    ('hassan.mahmood.it@gmail.com', 'devops-engineer', 'up'),
    ('talha.imran.ai@gmail.com', 'llm-engineer', 'up'),
    ('areeba.shahid.mktg@gmail.com', 'content-writer', 'down'),
    ('umar.farooq.sqa@gmail.com', 'software-qa-engineer', 'up'),
    ('faizan.haider.web@gmail.com', 'web-developer', 'up'),
    ('waleed.khan.mobile@gmail.com', 'mobile-app-developer', 'up'),
    ('haris.javed.data@gmail.com', 'data-engineer', 'up'),
)


def enabled() -> bool:
    from rukh.config import get_settings

    return get_settings().sample_accounts


def present() -> bool:
    with session_scope() as session:
        return session.get(Meta, SAMPLES_KEY) is not None


def apply() -> str:
    """Create the sample students when RUKH_SAMPLE_ACCOUNTS is on, or remove them when it is off. Returns a line for the
    Rukh window."""
    if enabled():
        if not present():
            created = create()
            return f'Sample students: {created} added to the Admin Console (RUKH_SAMPLE_ACCOUNTS=false removes them).'
        return 'Sample students: shown in the Admin Console (RUKH_SAMPLE_ACCOUNTS=false removes them).'
    removed = remove()
    return f'Sample students: {removed} removed.' if removed else 'Sample students: off.'


def create() -> int:
    """Add every sample student whose email is free. Returns how many were added."""
    catalog = get_catalog()
    rng = random.Random(SEED)
    now = utcnow()
    ids: dict[str, int] = {}
    for sample in SAMPLES:
        joined = now - timedelta(days=rng.randint(3, 80), hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
        seen = min(now - timedelta(hours=rng.randint(1, 30)), joined + timedelta(days=rng.randint(0, 60)))
        with session_scope() as session:
            if session.exec(select(User.id).where(User.email == sample.email)).first() is not None:
                continue  # someone really uses this email: never touch their account
            user = auth.add_user(session, User(
                name=sample.name, email=sample.email, password_hash=None, headline=sample.headline,
                adult_confirmed=True, terms_accepted_at=joined, plan=sample.plan, semester=sample.semester,
                onboarded=True, sign_ins=rng.randint(2, 24), created_at=joined, last_seen_at=max(seen, joined)))
            assert user.id is not None
            ids[sample.email] = user.id
        for label in sample.skills:
            profiles.add_skill(user.id, label)
        done = sample.semester == 'Graduated'
        end = now.year if done else now.year + (1 if sample.semester in ('7th', '8th') else 2)
        profiles.save_education(user.id, title=sample.degree, institution=sample.university, level=4,
                                field=sample.field, discipline=sample.discipline, degree='bachelor',
                                start_year=end - 4, end_year=end, in_progress=not done)
        if sample.target in catalog.occupations:
            profiles.set_target(user.id, sample.target)
    _add_activity(ids, rng)
    with session_scope() as session:
        session.add(Meta(key=SAMPLES_KEY, value='1'))
    return len(ids)


def _add_activity(ids: dict[str, int], rng: random.Random) -> None:
    """Messages to the team, rated Ask Rukh answers and match votes, dated after each student joined."""
    now = utcnow()
    with session_scope() as session:
        joined = {u.email: u.created_at for u in session.exec(select(User).where(col(User.id).in_(list(ids.values()))))}

        def when(email: str, within_days: int = 0) -> datetime:
            """A moment after the student joined, and within the last days given (chats are kept for 30)."""
            start = joined[email]
            if start.tzinfo is None:
                start = start.replace(tzinfo=now.tzinfo)
            if within_days:
                start = max(start, now - timedelta(days=within_days))
            span = max(1, int((now - start).total_seconds() // 3600) - 1)
            return start + timedelta(hours=rng.randint(1, span))

        names = {sample.email: sample.name for sample in SAMPLES}
        for email, topic, text, status in MESSAGES:
            if email in ids:
                session.add(ContactMessage(user_id=ids[email], name=names[email], email=email, topic=topic,
                                           message=text, status=status, created_at=when(email)))
        for email, question, answer, vote in CHATS:
            if email not in ids:
                continue
            at = when(email, within_days=21)
            thread = ChatThread(user_id=ids[email], title=question, created_at=at, updated_at=at)
            session.add(thread)
            session.flush()
            assert thread.id is not None
            session.add(ChatMessage(thread_id=thread.id, user_id=ids[email], role='user', content=question,
                                    created_at=at))
            session.add(ChatMessage(thread_id=thread.id, user_id=ids[email], role='assistant', content=answer,
                                    provider='builtin', vote=vote, created_at=at + timedelta(seconds=2)))
        careers = {key: occ_id for occ_id, key in session.exec(select(Occupation.id, Occupation.key))
                   if occ_id is not None}
        for email, key, vote in MATCH_VOTES:
            if email in ids and key in careers:
                session.add(MatchFeedback(user_id=ids[email], occupation_id=careers[key], vote=vote,
                                          created_at=when(email)))


def remove() -> int:
    """Remove the sample students and everything they own. Accounts with a password are real and stay."""
    with session_scope() as session:
        rows = session.exec(select(User.id).where(col(User.email).in_(list(EMAILS)),
                                                  col(User.password_hash).is_(None))).all()
        marker = session.get(Meta, SAMPLES_KEY)
        if marker is not None:
            session.delete(marker)
    for user_id in rows:
        if user_id is not None:
            auth.delete_user(user_id)
    return len(rows)
