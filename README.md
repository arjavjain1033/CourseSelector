# Course Selector

Search Purdue courses, build a timetable without conflicts, and get recommendations.
Course data comes from [Purdue.io](https://api.purdue.io) and is stored in MongoDB.

## Run it (Windows)

    docker compose up -d
    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    python sync.py
    python app.py

Then open http://127.0.0.1:5000. Run `python sync.py` again to refresh the courses,
or `python sync.py --term 202710` for another term.

To use MongoDB Atlas instead of Docker, create a file named `.env` containing
`MONGODB_URI=<your connection string>` and skip `docker compose up -d`.
Git ignores `.env`; never commit it, because it contains your password.

## How it works

| File | Purpose |
| --- | --- |
| `purdue.py` | Reads Purdue.io and converts it to our documents |
| `purdue_live.py` | Checks one course with Purdue's own class search when you press "Check with Purdue" |
| `sync.py` | Loads a term into MongoDB |
| `schedule.py` | Picks sections that don't overlap, keeps the ones you choose, and says which others still fit |
| `recommend.py` | Scores courses; change the weights in `score()` |
| `requirements.py` | College of Science major requirements (2025-2026 guides) and how they're checked |
| `core.py` | Core requirements shared by all science majors, such as language and culture |
| `core_lists.py` | Downloads Purdue's approved course lists into `core_lists.json`; run it before a new term |
| `accounts.py` | Usernames, passwords and sign-ins |
| `majors.py` | Interests for each major; run it to check them against the courses |
| `app.py`, `static/index.html` | Web app |

Collections: `offerings` (one document per course per term, with its sections),
`catalog` (every course code and title, for autofill), `terms`, `instructors` (cached lecturer history),
`profiles` (one per account), `users`, `sessions` and `attempts` (recent wrong passwords).

## Accounts

Anyone who can open the site can create an account, and each account has its own
profile and plan. Passwords are stored only as salted hashes. A sign-in lasts 30
days. After 10 wrong passwords, a username has to wait 15 minutes.

There is no email, so a forgotten password can't be reset from the site.

## Limits

Major requirements were copied by hand from the College of Science's 2025-2026
degree guides. They leave out what the guides don't list course by course, and
the app shows those parts as "Not tracked here". MyPurduePlan has the final say.

Computer science, data science and AI need a C or better in every major course.
Select a completed course to mark it as below C: it then counts for the core but
not the major. Other majors' grade rules aren't checked.

The core lists come from Purdue's own pages. Numbers used for changing topics, such
as AMST 30100, are left out because only some of their topics are approved. If you
have taken one, the app says it may count.

Purdue.io files Indianapolis classes under "Indianapolis and W Lafayette". With the
campus set to West Lafayette, a course that only has those is labelled "Dual
campus". The label gives the city of the listed room, which can be wrong, so it
never affects the timetable.

Purdue.io has no prerequisites, seat counts or ratings. "Check with Purdue" gets
seats, prerequisites and current times for one course from Purdue's public class
search, and updates our copy. It never runs by itself. That search isn't a
documented API and may change. The next `sync.py` replaces what it saved.
Check everything in the registration system before you register.

## Tests

    python -m pytest

The account tests use the Docker MongoDB, in a temporary database, and are skipped if it isn't running.
