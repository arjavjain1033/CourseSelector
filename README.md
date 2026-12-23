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
| `sync.py` | Loads a term into MongoDB |
| `schedule.py` | Picks sections that don't overlap |
| `recommend.py` | Scores courses; change the weights in `score()` |
| `requirements.py` | College of Science major requirements (2025-2026 guides) and how they're checked |
| `majors.py` | Interests for each major; run it to check them against the courses |
| `app.py`, `static/index.html` | Web app |

Collections: `offerings` (one document per course per term, with its sections),
`catalog` (every course code and title, for autofill), `terms`, `profiles`, and `instructors` (cached lecturer history).

## Limits

Major requirements were copied by hand from the College of Science's 2025-2026
degree guides. They leave out what the guides don't list course by course, and
the app shows those parts as "Not tracked here". MyPurduePlan has the final say.

Purdue.io has no prerequisites, seat counts or ratings. Check prerequisites,
open seats and section links in the registration system before you register.

## Tests

    python -m pytest
