"""Sample records for the demo student, so every page shows realistic data in a demonstration.

The sample files are one-page PDFs and the founder's team photo. They contain no real documents and no identity
numbers. Identity documents are recorded by expiry date only, as for every student.
"""

from __future__ import annotations

import io
import struct
import zlib
from datetime import date

from rukh.services import (
    applications,
    ats,
    cover,
    interview,
    linkedin,
    referees,
    resume,
    scholarships,
    statements,
    vault,
)

SAVED = (('erasmus-mundus', 'preparing'), ('stipendium-hungaricum', 'saved'), ('turkiye-burslari', 'preparing'))
FILES = (
    ('cv', 'Muaz-Rajput-CV.pdf', 'Curriculum vitae'),
    ('transcripts', 'Transcripts-BS-CS.pdf', 'Transcripts, semesters 1 to 6'),
    ('degree', 'Final-year-letter.pdf', 'Final-year letter'),
    ('matric', 'Matric-certificate.pdf', 'Matric certificate'),
    ('inter', 'Intermediate-certificate.pdf', 'Intermediate certificate'),
    ('moi', 'MOI-letter.pdf', 'Medium of instruction letter'),
    ('certificates', 'Course-certificates.pdf', 'Course certificates'),
)


def sample_pdf(title: str) -> bytes:
    """A one-page PDF that says it is a sample, used in place of real documents."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle(title)
    pdf.setFont('Helvetica-Bold', 18)
    pdf.drawString(72, 760, title)
    pdf.setFont('Helvetica', 11)
    pdf.drawString(72, 736, 'Sample file for the Rukh demonstration account. Not a real document.')
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def demo_photo() -> bytes:
    """The demo student's profile photo: Muaz, whose profile the demo shows."""
    from rukh.config import PACKAGE_DIR

    return (PACKAGE_DIR / 'ui' / 'static' / 'team' / 'muaz.jpg').read_bytes()


def sample_png(width: int = 60, height: int = 80) -> bytes:
    """A plain light-grey PNG, standing in for a passport-size photo."""
    row = b'\x00' + bytes((0xE5, 0xE5, 0xEA)) * width
    raw = row * height

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')


JOB_POST = (
    'AI Engineer (Graduate)\n'
    'We are a product company in Lahore building AI features for retail clients.\n'
    'What you will do: build and deploy LLM features with retrieval-augmented generation (RAG), write Python '
    'services and REST APIs, containerise them with Docker, track experiments and monitor models in production '
    '(MLOps), and work with vector databases. You will test prompts, evaluate answers and explain results to the '
    'team.\n'
    'What we look for: a degree in computer science or a related field; strong Python; machine learning and deep '
    'learning basics with PyTorch; experience with large language models and prompt engineering; Git; SQL; clear '
    'communication.\n'
    'Nice to have: cloud experience (AWS or Azure), Kubernetes and CI/CD pipelines.'
)


def demo_resume(user_id: int) -> None:
    """A resume for the demo student, built from the profile and two realistic sample entries."""
    data, _, _ = resume.get(user_id)
    data['headline'] = 'Final-year BS Computer Science student aiming for AI engineering'
    data['contact']['city'] = 'Multan'
    data['experience'] = [
        {'role': 'AI Intern', 'org': 'A software house in Multan', 'start': 'Jun 2026', 'end': 'Aug 2026',
         'bullets': ['Built a retrieval-augmented chatbot over 1,200 pages of internal documents with LangChain, '
                     'FastAPI and Chroma.',
                     'Wrote evaluation scripts for 150 test questions and raised correct answers from 62% to 84%.']},
        {'role': 'Teaching Assistant, Programming Fundamentals', 'org': 'University of Southern Punjab',
         'start': 'Feb 2026', 'end': 'May 2026',
         'bullets': ['Supported 45 first-year students in weekly Python labs.',
                     'Wrote 10 practice exercises with model answers.']},
    ]
    data['projects'] = [
        {'name': 'Rukh, an AI career guidance platform (founder)', 'tech': 'Python, NiceGUI, SQLite',
         'bullets': ['Built skill matching across 115 careers with explainable scores.',
                     'Added a chatbot that answers from a checked knowledge base and cites its sources.']},
        {'name': 'Support ticket classifier', 'tech': 'PyTorch, pandas',
         'bullets': ['Trained a text classifier on 8,000 labelled tickets that reached 91% accuracy.']},
    ]
    data['summary'] = ('Final-year BS Computer Science student with hands-on experience in Python, machine learning '
                       'and large language models. Built a RAG chatbot during an internship and founded Rukh, an AI '
                       'career guidance platform for students in Pakistan. Looking for an AI Engineer role.')
    resume.save(user_id, data, 'modern')
    ats.run_check(user_id, resume.plain_text(user_id), JOB_POST, 'AI Engineer (Graduate)')
    cover.draft_for_user(user_id, job_title='AI Engineer', company='', tone='formal', length='short')


def seed(user_id: int) -> None:
    scholarships.save_details(user_id, degree='BS Computer Science', stage='studying', graduation_year=2027,
                              cgpa=3.42, cgpa_scale=4.0, discipline='computer-science', target_level='master',
                              english_test='none', birth_year=2004, experience_years=0, has_gre=False,
                              name_passport='Muaz Rajput', name_documents='Muaz Rajpoot')
    for key, status in SAVED:
        scholarships.set_status(user_id, key, status)
    for key, name, title in FILES:
        vault.add_file(user_id, key, name, sample_pdf(title))
    vault.add_file(user_id, 'photo', 'Photo.jpg', demo_photo())
    vault.set_identity(user_id, 'cnic', True, date(2031, 8, 14))
    vault.set_identity(user_id, 'passport', True, date(2028, 3, 10))
    vault.set_identity(user_id, 'domicile', True, None)
    demo_resume(user_id)
    statements.seed_demo(user_id)
    referees.seed_demo(user_id)
    applications.seed_demo(user_id)
    linkedin.seed_demo(user_id)
    interview.seed_demo(user_id)
