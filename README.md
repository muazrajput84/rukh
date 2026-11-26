# Rukh

Rukh (Urdu رخ, "direction") is an explainable career guidance system for final-year students and fresh graduates in Pakistan, aged 18 and over. A student lists their skills in English, Urdu or Roman Urdu, adds their education and takes a short interest test. Rukh ranks 115 careers (61 of them in AI and computing) with a Match Score from 0 to 100, explains every score, plans the steps to a chosen career with free resources, and helps the student get hired and study abroad: resume builder, ATS check, cover letters, a LinkedIn check, an AI interview room, a job applications board, 89 scholarships with fit checks, a documents checklist, statement feedback and a referee kit, guides, and an assistant that cites its sources.

| Team | Role |
|---|---|
| Muhammad Muaz | Founder and CEO: data, matching engine and Ask Rukh |
| Muhammad Rafay | Co-founder: platform, accounts, database and deployment |
| Muhammad Huzaifa | Co-founder: career tools, testing and documentation |

## What Rukh includes

| Area | What it does |
|---|---|
| Landing page | What visitors see at Rukh's address before signing in: the hero with the Get Started button (it opens the sign-up form), four highlights, How It Works, six features with live counts from Rukh's own data, and a call to action with Try as a guest. Signed-in students get their Home at the same address. One header (Home, Features, How It Works, About, Contact Us, Sign in, Get Started) and one footer are shared by every public page, with a menu on phones and gentle scroll animations that respect reduced motion |
| Accounts | Create an account (18 or older and accepting the Terms and Privacy Notice are required), sign in, guest sessions deleted after 24 hours, password change, lockout after repeated failed sign-ins |
| First sign-in | Four short steps, each saved as the student goes: the plan after the degree (job, study abroad, both or not sure); the degree (level from Associate Degree to PhD, the programme from a searchable list of Pakistani degree programmes, degree name, university, semester, graduation date from a calendar and an optional CGPA, typed or picked); at least three skills, picked from the course-outline skills suggested for that programme or searched; and the five best-matching careers with their Match Scores and a reason each, to choose a target career or decide later |
| Home | A profile banner with the student's photo, name, headline, degree and university, target career, semester and plan; a five-stage journey tracker, Readiness Index, top match, roadmap, ATS and interview figures, next steps, top matches, skill gaps with free courses, Get Hired progress and the applications board, saved scholarships with fit and documents, and Ask Rukh |
| Explore Careers | 115 careers including 50 new AI and computing careers (AI Engineer, Generative AI Engineer, Forward Deployed Engineer, LLM Engineer, MLOps Engineer, AI Security Specialist and more), filters, saved careers, related careers and side-by-side comparison |
| Profile, Interest Test, Matches, Roadmap | A profile photo and headline, plus as in version 1: skills in three scripts, education, CV upload, 30-statement RIASEC test, explained Match Scores, Best Next Skill, roadmap with free resources and 55 portfolio project ideas |
| Resume | Editor, Templates and LinkedIn tabs. The LinkedIn check scores pasted profile text with five rules and the keywords of the target role. Rukh never logs in to LinkedIn |
| ATS Check, Cover Letter | Six fixed ATS rules that add up to 100, and cover letters built only from facts in the resume |
| Interview Room | A practice interview with Rukh Recruiter: HR and behavioural or technical, 5, 8 or 10 questions, entry or experienced level, one follow-up per question, five-criterion scoring, a report with job readiness and a PDF. A guard checks every question and its keywords, in English and Roman Urdu, and blocks anything about religion, sect, caste, marital status or family plans |
| Applications | A board with Saved, Applied, Interview, Offer and Closed, Match Scores on cards, next steps and follow-up dates. Rukh never applies or contacts employers |
| Scholarships | 89 major programmes open to Pakistani students, in plain text with no links or logos and usual months only. Fit against the published rules (nationality, degree stage, subject, CGPA minimum where one is published, English, other tests, age, work experience), documents per programme and status tracking. Your top 5 scholarships are ranked from the student's degree, CGPA, target career and next level, with the points behind each place, and programmes at a top 50 university in the QS World University Rankings 2027 carry a tag |
| Documents | 15 documents in five sections, in the order universities ask: personal and identity (profile photo, CNIC, passport, domicile, medical certificate), education, English, application documents, and certificates, awards and research. Uploads are PDF, JPG or PNG up to 10 MB, kept in the data folder; identity documents are tracked by status and expiry date only; checks for name spelling, passport validity and English result age |
| SOP and Letters | A five-part writing studio for statements of purpose and motivation letters with checks (generic opening, wrong country, repeated words, evidence, structure, word limit), Word export, and a Referee Kit with a request message and a summary PDF. Rukh never writes statements or reference letters |
| Guides | English tests compared, the attestation order (university, HEC, IBCC, MOFA apostille, embassy) and a scam checker for pasted messages |
| Ask Rukh | A chat in the style of iOS Messages, with an animated welcome and suggested questions. Answers are grounded in Rukh's data, including scholarships, with numbered sources. Groq or Gemini free tiers when keys are set, a local Ollama model, or built-in answers. Personal details are removed before any cloud call. Rukh chats in English: a question in Urdu, Roman Urdu or any other language gets one short reply asking for English |
| Talk to Rukh | A round button on every student page opens a chat panel with Rukh's picture and name, the same welcome and suggestions, and one message box with a microphone, as in iOS Messages. Type, or tap the microphone and speak in English (written down by Groq's Whisper model, or by Google Gemini when only a Gemini key is set); Rukh sends when you pause, keeps to careers and studies, and reads the answer aloud in the voice the student chooses. Hands-free mode and reading aloud are switches in the panel's options menu. Spoken or typed questions in another language get the English-only reply. Off until the student turns it on |
| About, Terms, Privacy, Credits | Public pages with the team, vision and mission, the story so far, and a Contact section with the team's email, location and a form whose messages reach the admin panel |
| Help and About | Opened from the bottom of the sidebar: common questions, how Rukh scores, data sources and licences, version, and a message form for the team without leaving the app |
| Settings | Plan and semester, appearance (light by default, or dark, or following the computer), text size, reduced motion, AI privacy choices, data export as JSON (every feature) and account deletion with uploaded files |
| Admin Console | Overview with weekly sign-ups and what needs attention, users, messages, feedback, careers readiness, scholarship reviews, learning resources with a link checker, interview question bank, AI providers, ranking model, anonymous usage reports and an audit log. Admins cannot open a student's resume, documents, chats or test answers. 32 sample students fill it from the first start (see Sample students) |
| Loading | A loading screen with the Rukh mark instead of a blank page while a page opens, and a thin progress bar while moving between pages |

## Set up on Windows

You need Windows 10 or 11 and an internet connection the first time. You do not need to install Python yourself.

1. Unzip the project, for example to `C:\Projects\rukh`.
2. Open the `rukh` folder and double-click **Start Rukh.bat**.

The first time, it installs uv (the package manager), Python 3.12, every package and the demo student, and creates your administrator account, which takes a few minutes. After that it starts in seconds. Rukh opens in your browser at http://localhost:8080. Keep the black window open while you use Rukh and close it to stop Rukh.

If Windows shows "Windows protected your PC", choose More info, then Run anyway. This appears for batch files downloaded from the internet.

To start Rukh from PowerShell instead, which is useful when you want to see every message, run `uv run rukh run` in the `rukh` folder. The other Windows helpers are in `scripts\windows`: **Share Rukh.bat**, **Check AI.bat** and **Reset Passwords.bat**.

### Your administrator account and the demo student

Rukh has two fixed accounts. Their passwords are set in `.env`, never in the code, and every time Rukh starts it sets both accounts to those passwords, so they always stay the same. Rukh never makes up a password.

| Account | Email | Password in `.env` |
|---|---|---|
| Administrator (opens the Admin Console) | muazrajput84@gmail.com | `RUKH_ADMIN_PASSWORD` |
| Demo student (Muaz Rajput, aiming for AI Engineer) | muhammadmuaz@gmail.com | `RUKH_DEMO_PASSWORD` |

Each password needs at least 10 characters. To change one, edit `.env` and start Rukh again; Settings shows that these two passwords are kept in `.env` instead of offering Change Password. If a password stops working, double-click **scripts\windows\Reset Passwords.bat** (or run `uv run rukh setup-owner --new-password`) to set both accounts to the `.env` passwords again. To use another administrator email, set `RUKH_ADMIN_EMAIL` in `.env`. The demo student of earlier versions, muaz.rajput@example.com, moves to the new email with its profile, and the demo administrator of earlier versions (admin@example.com) is removed once your own administrator account exists.

The demo student has a profile photo, a resume, an ATS check, a cover letter, a LinkedIn check, two finished interviews, six job applications, three saved scholarships, sample documents (one-page PDFs that say they are samples), a statement of purpose draft and two referees, so every page has something to show.

To rebuild the demo student from scratch, run `uv run rukh seed --demo`; it uses `RUKH_DEMO_PASSWORD` and leaves other accounts alone. To give another account access to the Admin Console, run `uv run rukh make-admin their@email.com`.

### Share a temporary public link

Rukh runs on the laptop. To let a supervisor or evaluator open it from another device, start Rukh, then double-click **scripts\windows\Share Rukh.bat** (or run `powershell -ExecutionPolicy Bypass -File scripts\share.ps1`).

This uses a free Cloudflare quick tunnel and prints an address ending in `trycloudflare.com`. The address changes each time and stops working when the window is closed. No domain or account is needed.

Before the link opens, a safety check explains that anyone with the link can use Rukh, replaces a published demo password if one is still in use, and lists every administrator account. Type SHARE to continue. Share the link only with people you trust and close the window when you are done. If the demo student should stay private while the link is open, change `RUKH_DEMO_PASSWORD` in `.env` and start Rukh again first.

### Put Rukh online

To give a supervisor a link that works while your laptop is off, host Rukh on Render's free plan. No card is needed. The project already has what Render needs: `render.yaml` (the settings), `Dockerfile` (how to build it) and `scripts/start-server.sh` (how to start it).

1. **Put the code on GitHub.** Make a free account at github.com and install GitHub Desktop. Choose File, Add local repository, pick the `rukh` folder and choose create a repository when asked. Then choose Publish repository and keep "Keep this code private" ticked. Your `var` folder, `.env` and `.venv` are left out automatically.
2. **Connect Render.** Sign up at render.com with your GitHub account. Choose New, then Blueprint, and pick the `rukh` repository (allow Render to see it if asked).
3. **Set two passwords.** Render asks for `RUKH_DEMO_PASSWORD` (the demo student) and `RUKH_ADMIN_PASSWORD` (your administrator account, `RUKH_ADMIN_EMAIL`, muazrajput84@gmail.com). Use at least 10 characters for each. The AI keys are optional: leave them empty to use the built-in answers, or paste the same keys as in your `.env` (`RUKH_GEMINI_API_KEY` is enough for Ask Rukh and Talk to Rukh). Choose Apply.
4. **Wait for the first build.** It takes several minutes. When the log shows that Rukh is running, the address appears at the top of the service page, for example `https://rukh-xxxx.onrender.com`.
5. **Send the link.** Give your supervisor the address, the demo email muhammadmuaz@gmail.com and the demo password you chose. They can also choose Continue as Guest.

Things to know about the free plan:

- After 15 minutes with no visitors the service sleeps. The next visit wakes it in about a minute, so open the link yourself shortly before your supervisor looks at it.
- The free plan has no permanent disk. Each time the service sleeps, restarts or is updated, Rukh starts fresh: the catalogue, the demo student and your administrator account are set up again, and anything else (new accounts, uploads, chats) is removed. Use the demo student or a guest session for checking.
- While it is online, the details people enter are kept on Render's servers until the next restart, not on your laptop.
- To update the online copy, change the code, then choose Commit and Push in GitHub Desktop. Render builds the new version by itself.
- The free plan allows 750 hours a month, enough for one service all month. Render can change its free plan at any time.
- To keep the link awake, add a free monitor (for example UptimeRobot or cron-job.org) that opens `https://your-address.onrender.com/health` every 5 to 10 minutes. `/health` answers `{"status":"ok"}`, stores nothing and is never rate limited. Render also uses it to check each new version before switching to it.
- To keep accounts and uploads between restarts, move to a paid plan, add a persistent disk with the mount path `/var/data`, and change `RUKH_DATA_DIR` to `/var/data/rukh` in the service's Environment settings.

If Render is not available, use Share Rukh.bat above instead.

### Sample students

The Admin Console starts with 32 sample students, so its lists, charts, inbox and feedback show Rukh in use: common Pakistani names, Gmail addresses, degrees at Pakistani universities, skills and target careers, sign-up dates over the last twelve weeks, 16 messages to the team, rated Ask Rukh answers and match votes. Sample students have no password, so nobody can sign in as them, and Rukh never sends email to anyone. A real account that already uses one of their emails is never touched.

Before Rukh goes live, set `RUKH_SAMPLE_ACCOUNTS=false` in `.env` (or in the service's Environment settings on Render) and start Rukh again: the sample students are removed with everything they own. `uv run rukh samples --remove` removes them at once, and `uv run rukh samples` adds them back.

## Ask Rukh and AI providers

Ask Rukh and the Interview Room work with no setup at all. Without any AI service Ask Rukh answers common questions (fit, what to learn, comparing careers, scholarships, English tests, attestation, scams, statements, internships, interviews, resumes and privacy) from Rukh's own data, always with sources, and the Interview Room uses its question bank of 351 questions.

To let it write fuller answers, add free keys to `.env` (copy `.env.example` first) and restart Rukh:

| Setting | Provider | Notes |
|---|---|---|
| `RUKH_GROQ_API_KEY` | Groq free tier | Key from console.groq.com. Default model `openai/gpt-oss-20b` |
| `RUKH_GEMINI_API_KEY` | Google Gemini free tier | Key from aistudio.google.com. Default model `gemini-3.5-flash-lite` (`RUKH_GEMINI_MODEL`); Gemini 2.5 models only serve accounts that used them before, so Rukh moves to the default when an older model is refused. Google may use free-tier prompts to improve its products, so only redacted text is sent |
| `RUKH_OLLAMA_URL` | Ollama on this computer | Install Ollama, run `ollama pull llama3.2:3b`. Private, but slower |

### Talk to Rukh

Talk to Rukh needs `RUKH_GROQ_API_KEY` or `RUKH_GEMINI_API_KEY`. The student taps the microphone (in the Talk to Rukh panel on any page, or in the Ask Rukh message box) and speaks in English; the browser measures the microphone level, sends the clip when the student pauses (or when they tap again, up to 40 seconds), and gives up quietly if nothing is said. Rukh sends the clip to Groq's speech-to-text endpoint (`whisper-large-v3-turbo` by default, change it with `RUKH_GROQ_STT_MODEL`), which writes it down and names the language spoken, or to Gemini, which returns the words and the language in one JSON reply. If one service is busy or unreachable, the other is tried. The written question then goes through Ask Rukh like a typed one. With hands-free on (the default, in the panel's options menu), the panel listens again after each spoken answer.

Rukh has one persona, one subject and one language. Greetings ("hello", "how are you", "assalam o alaikum"), "who are you", thanks and goodbyes are answered by Rukh itself, with no AI request. Questions plainly about other subjects (sport, films, food, weather, politics, religion, health and so on) get one fixed reply saying that Rukh only helps with careers, skills, studies, scholarships, CVs and interviews; the model is given the same rule for anything less clear and answers `OFF_TOPIC`, which Rukh turns into the same fixed reply. A message in Urdu script, Roman Urdu or another language, typed or spoken, gets one fixed reply asking for the question in English, again with no AI request. Short and technical messages (a career, a skill or a test name on its own) always count as English. Skills on the Profile can still be typed in English, Urdu or Roman Urdu.

Replies are read aloud by the browser's own English voices, always in the voice the student chose in Settings (female by default, or male) and the same for the whole visit. Gemini calls are made dependable for the free tier: an overloaded model (503) is asked again once after a short wait, and a rate-limited, refused or slow model moves on to `gemini-3.1-flash-lite`, whose free limits are counted separately.

Recordings are never saved, and voice is off until the student agrees to send recordings to the speech service (the consent card appears the first time they tap the microphone, names the service, and says that Google may use free-tier Gemini data to improve its products), and always off with Local Only. Each student can send 30 recordings an hour and the whole site 800 a day, inside Groq's free speech-to-text quota at the time of writing. The microphone works on https addresses (Render, the tunnel) and on this computer (localhost).

Providers are tried in the order set in the Admin Console, and Rukh's built-in answers are always last. The Interview Room uses the same providers only to write questions and follow-ups; every question passes the fairness guard and every score comes from Rukh's own rules. In every case the model only writes from numbered sources that Rukh retrieves (careers, help articles and, if the student allows it, their own results); it never ranks careers or sets scores. Names, email addresses, phone, CNIC and passport numbers, and profile and chat links are removed before any text reaches a cloud model. Keys are read from the environment and never stored in the database. Free-tier limits are set by each provider and can change.

## Commands

| Command | What it does |
|---|---|
| `uv run rukh run` | Start the web app (`--port 9000`, `--no-browser`; `--host 0.0.0.0` opens it to the local network over plain http, so use it only on a network you trust) |
| `uv run rukh seed` | Load or update the catalogue (`--force` to reload, `--demo` for the demo student) |
| `uv run rukh setup-owner` | Create your administrator account with `RUKH_ADMIN_PASSWORD` from `.env` (`--ask` to type one, `--new-password` to set both fixed accounts to the `.env` passwords again) |
| `uv run rukh samples` | Add the sample students to the Admin Console (`--remove` to remove them and everything they own) |
| `uv run rukh make-admin EMAIL` | Give an account access to the Admin Console (`--remove` to take it away) |
| `uv run rukh reset-password EMAIL` | Set a new password and sign that account out everywhere. Rukh does not send email, so resets are done here |
| `uv run rukh secure-demo` | Replace a published demo password (Start Rukh.bat runs this once) |
| `uv run rukh share-check` | The safety check shown before sharing a public link |
| `uv run rukh cleanup` | Delete expired guest sessions now (the app also does this every hour, with chats older than 30 days) |
| `uv run rukh import-esco FOLDER` | Import careers and skills from the ESCO CSV download (see Data) |
| `uv run rukh use-starter` | Remove an imported catalogue and go back to the starter one |
| `uv run rukh evaluate` | Measure the ranking with Hit@3, NDCG@5 and MRR (see Evaluation) |
| `uv run rukh train-ranker` | Train the optional LightGBM ranker for comparison |
| `uv run pytest` | Run the tests |
| `uv run ruff check src tests` | Lint the code |
| `uv run mypy` | Type-check the code |

## Configuration

Every setting is optional. Copy `.env.example` to `.env` to change one. The About page shows the team with their photos (`src/rukh/ui/static/team`) and a LinkedIn or GitHub button for each `RUKH_LINKEDIN_…` and `RUKH_GITHUB_…` address that is set (Muaz's LinkedIn and GitHub are set by default). `RUKH_CONTACT_EMAIL` and the location appear only where people contact the team: the Contact section of the About page and Help and About inside Rukh. An empty value in `.env` keeps the default. The most useful are `RUKH_PORT`, `RUKH_DATA_DIR` (database, sessions, imported catalogue and models; `var` by default) and `RUKH_DATABASE_URL` (a SQLite file in the data folder by default; other databases are not supported in this version). The secret that signs browser sessions is created in the data folder on first start. Back up the `var` folder to keep accounts, profiles and uploaded documents (`var/vault`). Databases from version 1 are upgraded automatically when Rukh starts: new tables and columns are added and the catalogue is updated without touching user data. Students who already built a profile in version 1 go straight to Home rather than through the first sign-in steps.

## How matching works

Each career is scored from three parts:

| Part | How it is measured | Default weight |
|---|---|---|
| Skill fit | Weighted share of the career's skills that you list. Core skills weigh more than optional ones. A related skill counts partly (for example Tableau toward Power BI) | 55% |
| Interest fit | Correlation between your six RIASEC scores and the career's interest profile, scaled so that 50 means no relationship | 30% |
| Education fit | Your highest level against the usual entry level (25 points for each missing level, 5 while still studying). Regulated professions such as pharmacy, medicine, nursing, law and engineering need their own degree | 15% |

Match Score = 0.85 × ((1 − t) × Skill fit + t × Interest fit) + 0.15 × Education fit, where t is the balance slider (0.35 by default). A part that is missing, such as the interest test before it is taken, is left out and the other weights are scaled up. The score shows fit, not the chance of getting a job.

The reasons under each score show how many points each factor adds or keeps from the score. The Best Next Skill is found by scoring the career again with each missing skill added and keeping the one with the largest gain.

The Readiness Index on Home combines Skill fit for the target career (60%), the latest ATS score (20%) and the average interview score (20%). Parts not started yet are left out and the others scaled up.

Scholarship fit compares the student's study details with each programme's published rules: You can apply means every rule is met today, Nearly means something the student can still do (an English test, finishing the degree, another test), Not yet means a rule they cannot meet now (a master's degree first, years of work, an age limit). It says nothing about the chance of winning.

Your top 5 scholarships ranks only the programmes a student can apply to now or is one step away from, out of 100 points: 40 for You can apply (20 for Nearly), 20 when the programme offers the level they want next, 15 when it is made for their target career's field (12 when it is built for their subject, 10 when it has no subject limit), 15 when fully funded (5 when partly funded) and 10 when the round usually opens within two months (5 within five). Regions the student prefers come first, and ties go to the higher-ranked university, then to the round that opens sooner. A CGPA is compared only with minimums that programmes publish (GKS, HEC Overseas and AAUW); Rukh never invents one.

## Data

| Source | Use | Notes |
|---|---|---|
| Rukh starter catalogue | 115 careers across 25 fields (61 in AI and computing, 50 of them new in version 2), 530 skills with aliases, and 91 degree programmes offered in Pakistan with the course-outline skills suggested for each | Written by the team in `src/rukh/data/starter`, with ISCO-08 unit group codes |
| Career interest profiles | RIASEC values for each starter career | Team estimates from each career's typical Holland code; O*NET values can replace them (below) |
| Rukh interest statements | The 30 items of the Interest Test | Original statements following the Holland (RIASEC) model, not O*NET items |
| Learning resources | 152 free learning resources: courses, documentation, practice sites and videos | Links to their providers, including DigiSkills.pk, Khan Academy, Kaggle Learn, Microsoft Learn, Hugging Face, fast.ai and DataTalks.Club. Checked from the Admin Console |
| Scholarships | 89 programmes in `scholarships.json`, with the programmes checked but not listed and why, subject rules and published CGPA minimums, and the QS World University Rankings 2027 rank for programmes at a top 50 university | Written in Rukh's own words from official sources, checked on 28 September, 1 October and 7 October 2026; ranks from QS (June 2026). No links, no logos, usual months only |
| Project ideas, interview questions and help articles | Roadmap, Interview Room and Ask Rukh | Written by the team: 55 project ideas, 23 behavioural questions, 308 technical questions for 132 skills, 20 more general and career questions, and 26 help articles |
| Geist typeface | Interface font and modern resume template, bundled for offline use | SIL Open Font License 1.1 |

The catalogue files are plain JSON. After editing them, run `uv run rukh seed` and the database is updated without touching any user data. The tests in `tests/test_starter_data.py` check the files for broken references, duplicate aliases and missing fields.

### Importing ESCO

ESCO, the European Commission's classification of about 3,000 occupations and 13,000 skills, can replace or extend the starter catalogue. Download the English CSV package from https://esco.ec.europa.eu/en/use-esco/download, unzip it and run:

```powershell
uv run rukh import-esco C:\Data\ESCO --isco 2,3 --apply
```

`--isco` keeps only occupations whose ISCO-08 code starts with the given digits (2 is professionals, 3 is technicians and associate professionals). The 115 starter careers are kept, and win when ESCO has a career with the same name, because their summaries and Pakistani education details were written for Rukh; add `--replace-starter` to drop them. ESCO skills that match starter skills keep the starter entry with its Urdu and Roman Urdu names, so existing profiles and learning resources keep working.

ESCO does not say which education a job needs in Pakistan or which interests suit it. The importer fills these from the ISCO-08 group: the entry level from the ILO skill level of the major group, fields of study and Pakistani regulation (PMDC, PNC, PCP, PBC and PEC) from the group, and a default Holland code. To use O*NET interest ratings instead, add `--onet-interests Interests.txt --crosswalk crosswalk.csv`, where the crosswalk lists ISCO-08 codes next to O*NET-SOC or SOC codes. See `src/rukh/ml/esco.py` and `src/rukh/ml/onet.py` for the details.

## Evaluation

`uv run rukh evaluate` ranks every career for a set of labelled profiles and reports Hit@3, NDCG@5 and MRR for the Rukh formula and four baselines: skills only, interests only, plain skill overlap and a random order. The results are saved to `var/models/evaluation.json` and shown in the Admin Console.

Without real labels it uses synthetic profiles generated from the catalogue. They check that the ranking behaves sensibly, but they are built from the same data the formula reads, so they cannot show how well Rukh works for real students. For that, collect labelled profiles (for example from a pilot with students and a career counsellor) in the format of `examples/labelled_profiles.jsonl` and run `uv run rukh evaluate --data your-file.jsonl`.

`uv run rukh train-ranker --data your-file.jsonl` trains a LightGBM LambdaRank model on the same inputs and compares it with the formula by cross-validation. It writes `ranker.txt` and a model card to `var/models`. The app never ranks with this model: every Match Score comes from the formula so it can be explained. The ranker needs the `ml` extra, which the setup script installs (`uv sync --extra ml`).

## Project structure

```
Start Rukh.bat       Windows launcher: sets Rukh up the first time, then starts it
src/rukh/
  config.py          settings from environment variables and .env
  cli.py             the rukh command
  main.py, app.py    NiceGUI start-up, routes and background jobs
  db/                SQLModel tables, SQLite engine (WAL mode) with automatic upgrades, catalogue loader
  domain/            pure logic: text normalisation, language detection, skills, education, RIASEC, scoring
  services/          accounts, profiles, matching, careers, roadmap, resume, documents, ATS, cover letters,
                     interviews, applications, LinkedIn check, scholarships, vault (documents checklist),
                     statements, referees, guides, contact messages, knowledge retrieval, the assistant and its
                     persona, voice, AI providers, redaction, readiness, admin, demo data and sample students
  ml/                ESCO import, O*NET interests, evaluation and the optional trained ranker
  ui/                application shell, the shared chat (chat.py), Talk to Rukh (voice.py), components and one
                     module per page, including the landing page and the public About, Terms, Privacy and Credits
  ui/static/         design system (rukh.css, rukh-patterns.css, rukh-palette.css and pages/*.css), scripts,
                     fonts, icons, team photos and the landing illustration
  data/starter/      skills, careers, interest statements, resources, project ideas, interview and skill
                     questions, scholarships, help articles
tests/               unit, service, data import and simulated-browser tests
examples/            the labelled-profile format for evaluation
scripts/             start-server.sh for hosting, share.ps1 for the public link, and windows/ with the
                     Share Rukh, Check AI and Reset Passwords launchers
```

The layers only depend downwards: `ui` uses `services`, `services` use `domain` and `db`, and `domain` depends on nothing else in the project. This keeps the matching logic testable on its own.

## Security

Rukh is built to be safe both on this computer and behind the public link.

- **On this computer only by default.** Rukh listens on 127.0.0.1, so other devices cannot reach it unless you share it. It answers only to `localhost`, `127.0.0.1`, Cloudflare quick tunnel addresses, the address Render gives it when hosted there and any names you add in `RUKH_ALLOWED_HOSTS`, which stops other websites from reaching it through DNS rebinding.
- **Accounts.** Passwords are Argon2id hashes, at least 10 characters. Signing in takes the same time whether or not an email has an account, so nobody can find out who uses Rukh. An ordinary account that registered the administrator's email first never becomes the administrator: setting up the owner gives it a new password that only the person running Rukh sees. Repeated wrong passwords lock that email for that connection only (so nobody can lock out a real student from elsewhere), and one connection cannot keep guessing across many emails. New accounts, guest sessions, contact messages and Ask Rukh questions are limited per hour.
- **Sessions.** Each sign-in carries a random session key. Changing or resetting a password or deleting the account ends the session in every browser; signing out ends it in every tab of that browser. A tab left open checks the session again on every page change and every 30 seconds. Account numbers are never reused. The session cookie is HttpOnly and SameSite=Lax.
- **Administrators.** Every admin action and every list of accounts or messages checks the role again in the database, so someone whose role is removed loses access at once, even in a tab that is still open. The last administrator cannot be removed, and the link checker refuses addresses on this computer or the local network.
- **Pages.** Text people type is always shown as text, never as code, including names with quotes or hidden control characters. A Content Security Policy, X-Frame-Options and nosniff headers are sent with every page, and HSTS when Rukh is opened over https through the tunnel or on Render.
- **Uploads.** Files larger than the limit are refused before they are read. Word files are checked for "zip bombs" before they are opened. PDF files are read with firm limits enforced inside the PDF reader itself: at most 40 MB unpacked, at most 4 MB of page content and at most 30 seconds per file, whatever tricks the file uses; pictures are never unpacked to read text, so a large photo is fine. Reading runs outside the web server's main loop, two files at a time at most, and each person can have 30 CVs read per hour. Each person has a quota of 40 files and 80 MB (10 files and 20 MB for a guest session), and uploads pause while the computer has less than 1 GB free.
- **Data folder.** The data folder, the session secret, the database, uploaded documents and the demo sign-in details are readable only by you; on Windows, Start Rukh.bat makes the `var` folder private to your Windows account.

## Privacy

Passwords are stored as Argon2id hashes. Users confirm they are 18 or older. Guest sessions are deleted after 24 hours and chats after 30 days. Rukh keeps everything in its own database and data folder on the computer that runs it; uploaded documents and the profile photo stay in `var/vault` and are deleted with the account. Pages show the photo as a small copy made on this computer, so no web address can load another person's photo. CNIC, passport, domicile and medical certificates are never uploaded or stored: they are tracked by status and expiry date only. The only outside services Rukh can use are cloud models for Ask Rukh and Interview Room questions, only when a key is set and the student has not chosen Local Only, and only after names (including the name on the resume and referees' names), email addresses, phone, CNIC and passport numbers, and profile and chat links are removed. The one exception is Talk to Rukh: a voice recording cannot have personal details removed first, so voice stays off until the student agrees to send recordings to Groq or Google Gemini to be written down; Rukh never saves them, and the written text is redacted like any typed question. Scores, checks and scholarship fit run locally. Every user can export or delete their data in Settings, and the admin panel shows no resumes, documents, chats or answers.

## Licence

Proprietary. © 2026 the Rukh team. All rights reserved. The bundled Geist font keeps its own licence, and linked learning resources belong to their providers.
