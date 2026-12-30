# Plan My Course

Search Purdue courses, build a timetable without conflicts, and get recommendations.
Course data comes from [Purdue.io](https://api.purdue.io) and is stored in MongoDB.

## Run it (Windows)

    docker compose up -d
    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    python sync.py
    python sync.py --term 202710
    python app.py

Then open http://127.0.0.1:5000. `python sync.py` loads the next fall or spring term.
The second one loads an earlier term by its code (202710 is fall 2026), because the
degree plan needs one fall and one spring. To plan summer classes too, load the newest
summer, such as `python sync.py --term 202730` for summer 2027. Run `python sync.py` again to refresh,
and each time Purdue publishes a new term.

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
| `challenge.py` | Scores a semester's week, and works out which challenges its courses can meet; the numbers to beat are in `TARGETS` |
| `rewards.py` | Accessories, their odds and rolls, and accolades; the drawings are in `index.html` (`GEAR`) |
| `recommend.py` | Scores courses; change the weights in `score()` |
| `requirements.py` | College of Science major requirements (2025-2026 guides) and how they're checked |
| `colleges.py` | Requirements, semesters and prerequisites for majors in the other colleges |
| `progression.py`, `progression.json` | Which courses to mark "Important": the semester, prerequisites and critical courses in the degree guides |
| `roadmap.py` | The suggested degree plan: the student's semesters, how much each one holds, and which one each remaining course goes in |
| `autoplot.py` | Auto plot: the best real course for each open requirement and elective |
| `core.py` | Core requirements shared by all science majors, such as language and culture |
| `core_lists.py` | Downloads Purdue's approved course lists into `core_lists.json`; run it before a new term |
| `transcript.py` | Finds courses in Purdue's transcript page, pasted or saved as a PDF |
| `accounts.py`, `mailer.py` | Emails, passwords, sign-ins and reset emails |
| `majors.py` | Interests for each major; run it to check them against the courses |
| `spreadsheet.py` | The Excel export |
| `app.py`, `static/index.html` | Web app |

Collections: `offerings` (one document per course per term, with its sections),
`catalog` (every course code and title, for autofill), `terms`, `instructors` and `professors` (teaching history) and `ratings`, all kept once looked up and refreshed when 30 days old,
`profiles` (one per account), `users`, `sessions`, `resets` (unused reset links) and `attempts` (recent wrong passwords and reset emails).

## Accounts

Anyone who can open the site can create an account, and each account has its own
profile and plan. Passwords are stored only as salted hashes. A sign-in lasts 30
days. After 10 wrong passwords, an account has to wait 15 minutes.

New accounts need a username and an email, and can sign in with either. Older accounts may have only one:
an email still works, and one with only a username can add an email by clicking their name at the top of the page. "Forgot password?" emails a link that works
once, for 30 minutes, and signs the account out everywhere else. Emails aren't confirmed when
someone signs up, so whoever owns a mistyped address could reset that account.

Sending email needs a mailbox. Put these in `.env`, and in Vercel's environment variables:

| Setting | Value |
| --- | --- |
| `MAIL_USER` | The address to send from |
| `MAIL_PASSWORD` | For Gmail, an app password (needs 2-Step Verification), not the normal password |
| `MAIL_HOST`, `MAIL_PORT` | Only if it isn't Gmail. Port 465 or 587 |
| `MAIL_FROM` | Only if the sender's address isn't `MAIL_USER` |
| `SITE_URL` | The hosted site's address, such as `https://example.vercel.app`, for links in emails |

`.env.example` has these ready to copy. Restart the app after changing `.env`, then send
yourself a test with `python mailer.py you@example.com`, which says what's wrong if it fails.

## The four pages

Someone with no major and no interests is asked for them after signing in. They can skip it, and are
asked again the next time they sign in or open the app in a new tab.

The major list can be searched by name, initials (CS, AAE) or a few nicknames (`NICKNAMES` in
`static/index.html`), or browsed by college.

"Profile" holds the major, first semester, graduation date, goals, completed courses and
interests. New accounts start there. Students can start in a fall or spring, from six years
ago to two years ahead. The goals can be combined:

| Goal | What it does |
| --- | --- |
| Graduate as fast as possible | Fills semesters up to 18 credits, and takes long chains of prerequisites first |
| Have summers off | On unless changed. When off, summers join the plan with about 6 credits, or up to 9 in a hurry |
| Limited funds | Never suggests more than the student's own limit, from 6 to 18 credits a semester |

"Add from your transcript" adds completed courses in bulk, from class tables and from transfer
or AP credit. Students can print the whole page to a PDF and drop it in, or paste copied rows. The student checks the list before it's added. Failed, withdrawn and unfinished
courses are left out, and the last grade counts for a retake. Credit without a course number,
such as HIST 1XXXX, only counts toward the 120 credits. The file, pasted text and grades aren't saved,
only the courses, their credits, when they were taken and whether a grade was below C.

The app says when the plan finishes. If it doesn't finish by the graduation date, it says what
is left over and finds the first date that works. The degree guides' eight semesters are
stretched or squeezed to fit the student's. The credit sizes are set at the top of
`roadmap.py`; they are this app's own choices, not Purdue rules.

"Degree plan" shows every semester until graduation. Solid courses are ones you added, dashed ones are
suggestions, and plain dashed boxes are places for a course you choose. Suggestions follow
the degree guide's semesters, keep prerequisites in order, skip seasons a course isn't
offered in, and move when you add or finish something. "Required" marks courses your major names, alone or
as one of a few choices. Electives, core courses and general education don't have it. "Prereq" marks ones a later course needs. Click a semester to open it in the
scheduler, on the "Semester" page. Each semester has its own courses and timetable.

Terms Purdue hasn't published yet show the newest classes we have from the same season.
Sections chosen there hold their time in the plan. Once `sync.py` loads the real term,
the same courses show its times, and sections have to be chosen again.

To change a section on the "Semester" page, click the class in the week, or "Change" next to it in the
list. Other courses keep their sections unless one has to move, and the page says which did.

The week gets a score out of 100: 40 for short gaps, 30 for good hours and 30 for weekdays without class. The
number to beat is 70, then 80. A semester needs 12 credits (or the student's own limit) and three classes with
set times to be scored, so dropping courses doesn't help. Challenges, such as "Nothing before 10", are only listed when the
semester's courses can meet them and the first week that fits doesn't already. Each goal adds one of its own.
Professors aren't part of the score, because upcoming sections don't name them. A semester that beat a number shows
it in the degree plan until its schedule changes.

Each beaten number and met challenge earns one roll (a spin of the slot machine in the profile), once a semester. A roll gives a random accessory for the mascot (`rewards.py` has the
odds), never one the student already has, and it can't be bought. A number that the first week that fits already beats isn't offered.
"Optimize" puts the best week found into a version of its own. After that the semester's score, and any challenge that week meets, can't earn a roll there;
earlier rolls stay. Accolades are twelve more accessories, each for one feat, such as scoring 90, meeting a certain challenge or beating a number
in four semesters (`AWARDS`). They're kept for good, don't use a roll, and follow the same rules about the first week and "Optimize". "Challenges and rewards" in the profile hides scores, challenges and accessories. "Optimize" and versions work without them, and
using "Optimize" while they're off counts the same.

A semester can have up to six versions, each with its own courses and sections. "Make a copy" and starting a
challenge both open a copy and leave the original alone. Changes stay in the version that's open, and that one is
what the degree plan and "Professors" use.

"Export", in the degree plan and on the "Semester" page, saves the whole plan or any semesters as a PDF or an Excel file. The PDF has courses with
their status, the week as a picture, and the same times as a table. It lays the pages out and opens the browser's print window, where "Save as PDF" is
a destination. Browsers add the headings and tables that screen readers use, which PDF libraries mostly don't. The Excel file has an overview whose
credits add up from the list of courses, that list and the class times as tables to sort and filter, and a sheet for each semester's week.

"Professors" shows one semester at a time. Click a semester at the top to see its courses, each with
the professor's rating, difficulty and how often they've taught it. "Change professor" lists who has taught it before, or takes a typed name. "Change
course" swaps in one that meets the same requirement, or any other from a search. The professors to choose
from can be sorted by rating, difficulty or "would take again", comparing the 15 newest. With auto plot on,
its suggestions have cards too, and "Add to schedule" moves one into its semester. "Build schedule around
this class" holds the professor's section and moves the other courses only if they have to, even ones whose
section was chosen; if nothing works, it says why and changes nothing. Neither Purdue.io nor
Purdue's class search has names for terms after Summer 2026, so students set their own. If a name is listed for
a section, it's used, and choosing that professor also chooses their section. Finished courses appear
once the profile says when they were taken. Someone nobody has looked up before is
looked up then, two at a time. After that every student gets the saved answer with the page. One older than
30 days is still shown, and refreshed in the background.

"Auto plot degree" names a real course for every open place. Each pick is on the approved
list for its requirement and offered on your campus. It prefers your interests, then the
major's, then courses that cover more than one requirement or have many sections, and
checks the whole degree after each pick. Picks are blue, important courses are gold. Turn
it off to choose those places yourself. "Semester" outlines its suggestions in the week, in sections that
fit around the classes already there, and a click adds one in that section. "Remove from schedule" next to "Add"
takes one out of the week and fits the rest again; the degree plan still suggests it. It knows the prerequisites in the degree guides
and any checked with Purdue, but not the rest, or which classes are reserved.

## Limits

Every student gets one catalog year's requirements, whatever year they start: 2025-2026 for science majors, and the year in `colleges.py` for the rest. The app says so when
their first year usually falls under a different catalog. Goals change the plan, not the
"Important" marks. Summer suggestions come from the newest summer loaded, and
the next one may differ.

Completed courses without a semester are placed in the degree guide's order. Courses without known credit hours count as 3.


Major requirements were copied by hand from the College of Science's 2025-2026
degree guides and from plans the other colleges publish openly. They leave out what the guides don't list course by course, and
the app shows those parts as "Not tracked here". MyPurduePlan has the final say.

Majors without a course list are under "Other majors" in the menu and get only the
university core. That includes all of Business, Education, Health and Human Sciences and
Polytechnic, and most of Agriculture and Engineering, whose lists are in Purdue's catalog,
which blocks automated reading, or behind a sign-in. To add one, copy its plan into
`colleges.py` with `program()` and `row()`, following the ones there, add its interests to
`majors.py`, and run the tests. Biomedical Engineering's page lists courses but no
semesters, so its order is this app's own.

Computer science, data science and AI need a C or better in every major course.
Select a completed course to mark it as below C: it then counts for the core but
not the major. Other majors' grade rules aren't checked.

"Important" marks up to four requirements to take next: ones your degree guide places
now or earlier, whose prerequisites you have completed, and that are offered this term.
It needs your completed courses to be right, and only works for majors with a course list.

The core lists come from Purdue's own pages. Numbers used for changing topics, such
as AMST 30100, are left out because only some of their topics are approved. If you
have taken one, the app says it may count.

Purdue.io files Indianapolis classes under "Indianapolis and W Lafayette". With the
campus set to West Lafayette, a course that only has those is labelled "Dual
campus". The label gives the city of the listed room, which can be wrong, so it
never affects the timetable.

Purdue.io has no prerequisites, seat counts or ratings. Opening a professor's card, or the
"Professors" page, looks up those people by name on RateMyProfessors, and shows a rating only when the name
clearly matches one person at Purdue West Lafayette. Its terms allow automated
access only with its permission.

"Check with Purdue" gets
seats, prerequisites and current times for one course from Purdue's public class
search, and updates our copy. It never runs by itself. That search isn't a
documented API and may change. The next `sync.py` replaces what it saved.
Check everything in the registration system before you register.

## Usage statistics

The page sends a short list of events to PostHog (search `index.html` for `track(`), tied to a random
id for each account. It never sends names, emails, courses, grades or typed text, and automatic
capture and recordings are off. Nothing is sent from a local run. To try it locally, run
`localStorage.setItem("usage-test", 1)` in the browser's console; those events have `test: true`.
What's shared is explained at `/privacy`, so update `static/privacy.html` when the events change.

## Tests

    python -m pytest

The account tests use the Docker MongoDB, in a temporary database, and are skipped if it isn't running.
