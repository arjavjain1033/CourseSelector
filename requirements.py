"""Major requirements: the College of Science's, from its 2025-2026 degree guides, and how all of them are checked.

Source: https://www.purdue.edu/science/Current_Students/majors/index.html
Copied by hand from the "DPG 2025 (PDF)" links. The guides are a planning aid;
the Purdue catalog and MyPurduePlan decide what counts.

Each program is a list of groups, roughly in the order the guide suggests
taking them. A group needs `pick` of its `options`. An option is written as:
    "CS 25100"              that course
    "CHM 11510+CHM 11520"   both courses
    "CS 30700/CS 40800"     either, but they only count once
    "PHYS 30000-69999"      any course in the range
One course fills one group, except groups marked shared, which may reuse one.
Anything a guide doesn't list course by course goes in `untracked`.
The core that all of these majors share is in core.py. Other colleges are in colleges.py.

Run `python requirements.py` after editing to find codes Purdue.io doesn't know.
"""
import re

import colleges
from core import SOURCE as CORE_SOURCE, audit_core, codes, fits, group

CATALOG = "2025-2026"
SOURCE = "https://www.purdue.edu/science/Current_Students/majors/index.html"
SCIENCE = "College of Science"
DEGREE = 120  # credits, unless a program says otherwise


def need(*codes):
    """Courses that are simply required, one group each."""
    return [group("", code) for code in codes]


# --- Shared pieces -----------------------------------------------------------

CORE = [
    "Civic literacy",
    "Core requirements met through approved experience instead of a course",
    "120 credits in total, with 32 at the 30000 level or above taken at Purdue",
]
CALC_1 = group("Calculus I", "MA 16100", "MA 16500")
CALC_2 = group("Calculus II", "MA 16200", "MA 16600")
CALC_3 = group("Calculus III", "MA 26100", "MA 27101")
CALC = [CALC_1, CALC_2, CALC_3]
LINEAR = group("Linear algebra", "MA 26500", "MA 35100")
PROBABILITY = group("Probability", "MA 41600", "STAT 41600")
PROBABILITY_516 = group("Probability", "MA 41600", "STAT 41600", "STAT 51600")
THEORY_517 = group("Statistical theory", "STAT 41700", "STAT 51700")
STATS = group("Statistics", "STAT 35000", "STAT 35500")
ANALYSIS = group("Analysis", "MA 34100", "MA 44000")
ALGEBRA = group("Algebra", "MA 45300", "MA 45000")
PHYSICS_2 = group("Electricity and magnetism", "PHYS 27200", "PHYS 24100+PHYS 25200")

# --- Computer Science --------------------------------------------------------

CS_CORE = [
    *need("CS 18000"), CALC_1, *need("CS 18200", "CS 24000"), CALC_2,
    *need("CS 25000", "CS 25100"), CALC_3, *need("CS 25200"),
]
CS_TRACK = [
    "CS 30700", "CS 31400", "CS 33400", "CS 34800", "CS 35100", "CS 35200", "CS 35300", "CS 35400",
    "CS 35500", "CS 37300", "CS 38100", "CS 40700", "CS 40800", "CS 42200", "CS 42600", "CS 43400",
    "CS 43900", "CS 44000", "CS 44800", "CS 45600", "CS 45800", "CS 47100", "CS 47300", "CS 47500",
    "CS 47800", "CS 48300", "CS 48900", "CS 49700", "CS 51000", "CS 51400", "CS 51500", "CS 52000",
    "CS 52500", "CS 56000", "CS 57700", "CS 57800",
]
TRACK_NOTE = ("MyPurduePlan calls this your concentration, which you declare with your advisor. Each track has its own required courses, which the guide doesn't list. "
              "Approved topics sections of CS 49000 and CS 59000 also count but aren't tracked.")
STATS_CS = group("Statistics", "STAT 35000", "STAT 51100")
CS_NOTE = "At least one declared track, and a C or better in every major course and its prerequisites"

DS_SELECTIVES = [
    "CS 30700/CS 40800", "CS 31400", "CS 34800/CS 44800", "CS 38100/CS 48300", "CS 35500",
    "CS 43900", "CS 47100", "CS 47300", "CS 47500",
]
DS_STAT = ["STAT 42000", "MA 43200", "STAT 50600", "STAT 51200", "STAT 51300", "STAT 51400", "STAT 52200", "STAT 52500"]
DS_CORE = [
    *need("CS 18000"), CALC_1, *need("CS 18200", "CS 38003"), CALC_2,
    group("Introduction to data science", "CS 24200", "STAT 24200"), *need("STAT 35500"), CALC_3,
    *need("CS 25300", "MA 35100"), PROBABILITY,
    group("Ethics selective", "ILS 23000", "PHIL 20700", "PHIL 20800"),
]
CAPSTONE = group("Data science capstone", "CS 44100", note="Recommended option; an approved capstone experience also counts.")
DS_NOTE = "A C or better in every major course and its prerequisites"

# --- Biology -----------------------------------------------------------------

# The college accepts MA 16010 and 16020 for biology majors only.
BIOL_CALC_1 = group("Calculus I", *CALC_1["options"], "MA 16010")
BIOL_CALC_2 = group("Calculus II", *CALC_2["options"], "MA 16020")

BIOL_CORE = [
    *need("BIOL 12100", "CHM 12901"),
    group("First-year biology lab", "BIOL 13500", "BIOL 14503", "BIOL 14504", "BIOL 14505"),
    BIOL_CALC_1, *need("BIOL 13100", "CHM 25500", "CHM 25501"), BIOL_CALC_2,
    *need("BIOL 23100", "BIOL 23200", "CHM 25600", "CHM 25601", "BIOL 24100", "BIOL 24200", "BIOL 28600"),
]
BIOL_CHEM = need("CHM 33900", "CHM 33901")
BIOL_PHYSICS = [
    group("Physics", "PHYS 23300+PHYS 23400", "PHYS 17200+PHYS 27200", "PHYS 17200+PHYS 24100+PHYS 25200",
          note="PHYS 23300 and 23400 are recommended."),
]
BIOL_STAT = need("STAT 50300")
BIOL_BASE = [*BIOL_CORE, *BIOL_CHEM, *BIOL_PHYSICS, *BIOL_STAT]
BIOL_NOTE = ["A 2.0 average in the major's biology courses",
             "One language and culture course that is also a JEDI course (the guides don't list them)"]
TOPICS = "Some topics sections of BIOL 49500 and 59500 also count but aren't tracked."
INTERMEDIATE = ["BIOL 32800", "BIOL 36700", "BIOL 38700", "BIOL 41500", "BIOL 41600", "BIOL 42000", "BIOL 43600", "BIOL 43800"]
BASE_LAB = group("Base lab course", "BIOL 32800", "BIOL 41919", "BIOL 43900", "BIOL 44212", "BIOL 54200",
                 "BIOL 58215", "BIOL 58602", shared=True, note="May overlap with other biology requirements.")
BASE_LAB_NOTE = "Base lab objectives A and B, met by courses or research"
GROUP_A = [
    "BIOL 38700", "BIOL 41500", "BIOL 41600", "BIOL 42000", "BIOL 43600", "BIOL 43800", "BIOL 44400", "BIOL 44600",
    "BIOL 47800", "BIOL 48100", "BIOL 51099", "BIOL 51101", "BIOL 51202", "BIOL 51600", "BIOL 51606", "BIOL 51700",
    "BIOL 52900", "BIOL 53300", "BIOL 53601", "BIOL 53800", "BIOL 54100", "BIOL 54900", "BIOL 55101", "BIOL 56200",
    "BIOL 56310", "BIOL 57340", "BCHM 43400",
]
GROUP_B = [
    "BIOL 20400", "BIOL 32101", "BIOL 32800", "BIOL 36700", "BIOL 41919", "BIOL 48300", "BIOL 52905", "BIOL 53700",
    "BIOL 58000", "BIOL 58210", "BIOL 58215", "BIOL 58601", "BIOL 58705", "BIOL 59100", "BIOL 59200", "HORT 30100",
]
LEVEL_500 = group("500-level biology lecture", *(c for c in GROUP_A + GROUP_B if c.startswith("BIOL 5")),
                  shared=True, note="May overlap with other biology requirements. " + TOPICS)
CMDB_SELECTIVE = [
    "BIOL 32101", "BIOL 38700", "BIOL 41600", "BIOL 41919", "BIOL 43600", "BIOL 43800", "BIOL 44400", "BIOL 47800",
    "BIOL 48100", "BIOL 48300", "BIOL 51101", "BIOL 51202", "BIOL 51600", "BIOL 51606", "BIOL 51700", "BIOL 52905",
    "BIOL 53300", "BIOL 53601", "BIOL 53700", "BIOL 53800", "BIOL 55101", "BIOL 56200", "BIOL 56310", "BIOL 57340",
    "BIOL 58000", "BIOL 58210", "BIOL 58215", "BIOL 58601", "BIOL 58705", "BIOL 59200", "BCHM 43400", "BCHM 52100",
]
ECOLOGY_1 = ["BIOL 41919", "BIOL 52905", "BIOL 58210", "BIOL 58215", "BIOL 58705", "BIOL 59100", "BIOL 59200"]
ECOLOGY_2 = [
    "BIOL 32101", "BIOL 43800", "BIOL 43900", "BIOL 48300", *ECOLOGY_1, "ANTH 53500", "ANTH 53600", "BTNY 30200",
    "BTNY 30500", "CE 35000", "FNR 44700", "FNR 30500",
]
GENETICS_1 = ["BIOL 51600", "BIOL 51606", "BIOL 54100", "BIOL 55101", "BIOL 58000", "BIOL 58215", "BCHM 52100"]
GENETICS_2 = ["BIOL 41919", "BIOL 43800", "BIOL 44400", "BIOL 47800", "AGRY 53000"]
HEALTH_SELECTIVE = [
    "BIOL 32101", "BIOL 32800", "BIOL 36700", *(c for c in GROUP_A if c != "BIOL 43800"), "BIOL 41919", "BIOL 48300",
    "BIOL 52905", "BIOL 53700", "BIOL 58000", "BIOL 58210", "BIOL 58215", "BIOL 58601", "BIOL 58705", "BIOL 59100",
    "BIOL 59200", "BCHM 52100", "HORT 30100",
]
NEURO = ["BIOL 43600", "BIOL 53800", "BIOL 56200", "BIOL 51099", "BIOL 57340"]
NEURO_SELECTIVE = ["BIOL 20400", "BIOL 36700", *(c for c in CMDB_SELECTIVE), "BIOL 41500", "BIOL 42000", "BIOL 51099"]

# --- Chemistry ---------------------------------------------------------------

GEN_CHEM = [
    group("General chemistry I", "CHM 12500", "CHM 11510+CHM 11520"),
    group("General chemistry II", "CHM 12600", "CHM 11610+CHM 11620"),
]
CHEM_BASE = [GEN_CHEM[0], CALC_1, *need("CHM 19400"), GEN_CHEM[1], CALC_2]
CHEM_STAT = group("Statistics", "STAT 30100", "STAT 35000")

# --- Physics -----------------------------------------------------------------

PHYS_BASE = [
    *need("PHYS 17200"), CALC_1,
    group("General chemistry I", "CHM 11510+CHM 11520", "CHM 11510+CHM 11530"),
    *need("PHYS 27200"),
    group("General chemistry II", "CHM 11610+CHM 11620", "CHM 11610+CHM 11630"),
    CALC_2, CALC_3,
    *need("PHYS 30600", "PHYS 34400", "PHYS 30700", "PHYS 36000"), CHEM_STAT,
    *need("PHYS 31000", "PHYS 33000", "PHYS 42200"),
]
PHYS_LABS = need("PHYS 34000", "PHYS 45000")
ADVANCED_LAB = group("Advanced lab", "PHYS 53600", "PHYS 58000")

# --- Interdisciplinary Science -----------------------------------------------

IDSC_NOTE = ["Supporting area courses", "EAPS, chemistry, physics and biology selectives, where the guide doesn't name the course"]
PROGRAMMING = group("Programming", "CS 17700", "CS 15900", "CS 18000")

# --- Science education -------------------------------------------------------

STUDENT_TEACHING = group("Student teaching", "EDCI 49800")
MIDDLE_SCHOOL = group("Teaching science", "EDCI 42800", "EDCI 55800")
SPECIAL_POPULATIONS = group("Special populations seminar", "EDCI 20001", "EDPS 20001")
PATHWAY = "Learner pathway or specialty course"


def program(interests, groups, untracked=()):
    return {"interests": interests, "groups": groups, "untracked": [*untracked, *CORE],
            "needs_c": CS_NOTE in untracked or DS_NOTE in untracked,
            "college": SCIENCE, "source": SOURCE, "catalog": CATALOG, "credits": DEGREE, "core": "science"}


PROGRAMS = {
    # Computer Science
    "Artificial Intelligence": program("Artificial Intelligence", [
        *need("CS 17600", "PSY 12000"), CALC_1, *need("CS 18000", "CS 18200"), CALC_2,
        group("Psychology", "PSY 20000", "PSY 22200"),
        *need("CS 24300"), CALC_3, STATS_CS, *need("CS 25300"), LINEAR, PROBABILITY,
        group("Ethics", "PHIL 20700", "PHIL 20800"),
        group("Philosophy of science or technology", "PHIL 22100", "PHIL 32200"),
        *need("CS 37300", "CS 38100", "CS 47100"),
        group("CS selective I", "CS 43900", "CS 44000", "CS 47300", "CS 47500", "CS 57700", pick=2),
        group("CS selective II", "CS 34800", "CS 44800", "CS 48300", "CS 52300", "CS 52900"),
        group("Philosophy selective", "PHIL 25501", "PHIL 25601", "PHIL 30300", "PHIL 43200", "PHIL 43500"),
    ], [DS_NOTE]),
    "Computer Science": program("Computer Science", [
        *CS_CORE, LINEAR, STATS_CS, group("CS track courses", *CS_TRACK, pick=6, note=TRACK_NOTE),
    ], [CS_NOTE]),
    "Computer Science Honors": program("Computer Science", [
        *CS_CORE, *need("MA 35100"), STATS_CS,
        group("Honors core", "CS 35200", "CS 35400", "CS 38100", "ECE 27000", pick=3, shared=True,
              note="These can also count toward your track."),
        group("Math or statistics selective", "MA 34100", "MA 35301", "MA 38500", "MA 36200", "MA 36600", "MA 41600/STAT 41600",
              "MA 42100", "MA 44000", "MA 45000", "MA 45300", "MA 51800", "MA 51900/STAT 51900", "STAT 41700", "STAT 51200",
              "STAT 51600", "STAT 51700"),
        *need("CS 39700", "CS 49700"),
        group("CS track courses", *(c for c in CS_TRACK if c != "CS 49700"), pick=5, note=TRACK_NOTE),
        group("Graduate-level CS course", "CS 50000-59999"),
    ], [CS_NOTE]),
    "Data Science (Computer Science)": program("Data Science", [
        *DS_CORE, *need("CS 37300", "STAT 41700", "CS 44000"),
        group("CS selective", *DS_SELECTIVES, pick=2), group("Statistics selective", *DS_STAT), CAPSTONE,
    ], [DS_NOTE]),
    "Data Science (Mathematics)": program("Data Science", [
        *DS_CORE, group("Machine learning", "CS 37300", "MA 37400"), *need("STAT 41700", "MA 37500"), ANALYSIS,
        group("Information systems or signals", "CS 34800", "MA 34900"), *need("MA 42100", "MA 43200"),
        group("CS selective", "CS 31400", "CS 38100", "CS 44000", "CS 47100", "CS 47500"),
        group("Math selective", "MA 42800", "MA 44200"), CAPSTONE,
    ], [DS_NOTE]),
    "Data Science (Statistics)": program("Data Science", [
        *DS_CORE, *need("CS 37300", "STAT 41700", "CS 44000"),
        group("CS selective", *DS_SELECTIVES, pick=2), group("Statistics selective", "STAT 41800", *DS_STAT), CAPSTONE,
    ], [DS_NOTE]),

    # Biological Sciences
    "Biology": program("Biology", [
        *BIOL_BASE,
        group("Intermediate biology selective", *INTERMEDIATE, shared=True, note="May overlap with other biology requirements."),
        group("Group A selective", *GROUP_A, shared=True, note="May overlap with other biology requirements. " + TOPICS),
        group("Group B selective", *GROUP_B, shared=True, note="May overlap with other biology requirements. " + TOPICS),
        LEVEL_500, BASE_LAB,
    ], ["At least 14 credits of upper-level biology in total", BASE_LAB_NOTE, *BIOL_NOTE]),
    "Cell, Molecular and Developmental Biology": program("Biology", [
        *BIOL_BASE, group("Intermediate biology selective", "BIOL 41500", "BIOL 42000"),
        group("CMDB selective I", "BIOL 36700", "BIOL 41500", "BIOL 42000", "BIOL 48100", pick=2),
        group("CMDB selective II", "BIOL 51600", "BIOL 51606", "BIOL 55101", note=TOPICS),
        group("Biology selective", *CMDB_SELECTIVE, note=TOPICS), BASE_LAB,
    ], [BASE_LAB_NOTE, *BIOL_NOTE]),
    "Chemical Biology and Biochemistry": program("Biochemistry", [
        *BIOL_CORE, *BIOL_CHEM, *BIOL_PHYSICS, *need("BIOL 42000"),
        group("Bioanalytical chemistry", "BIOL 32701", "CHM 32700"), *need("BIOL 41500"),
        group("CBB selective I", "BIOL 51202", "CHM 56000"), *need("CHM 34800", "CHM 37200"),
        group("CBB selective II", "BIOL 51101", "BIOL 53601", "CHM 43800"), *BIOL_STAT,
        group("Research capstone", "BIOL 49500", "CHM 49900", note="Must be the CBB capstone section."),
    ], ["Two semesters of approved CBB research", "At least one 500-level biology lecture course", *BIOL_NOTE]),
    "Ecology, Evolution and Environmental Biology": program("Ecology", [
        *BIOL_BASE, *need("BIOL 58601", "BIOL 58602", "BIOL 58000"),
        group("Intermediate biology selective", *INTERMEDIATE),
        group("Ecology selective I", *ECOLOGY_1, note=TOPICS), group("Ecology selective II", *ECOLOGY_2, note=TOPICS),
    ], BIOL_NOTE),
    "Genetics": program("Biology", [
        *BIOL_BASE, group("Intermediate biology selective", *INTERMEDIATE[:-1]), *need("BIOL 48100", "BIOL 44100"),
        group("Genetics selective I", *GENETICS_1, note=TOPICS),
        group("Second genetics selective", *GENETICS_1, *GENETICS_2, note=TOPICS), BASE_LAB,
    ], ["At least one 500-level biology lecture course", BASE_LAB_NOTE, *BIOL_NOTE]),
    "Health and Disease": program("Health", [
        *BIOL_BASE, *need("BIOL 20300", "BIOL 20400", "BIOL 43800", "BIOL 43900"),
        group("Health and disease selective", "BIOL 41600", "BIOL 53700"),
        group("Biology selectives", *HEALTH_SELECTIVE, pick=2, note=TOPICS), LEVEL_500,
        group("Pre-professional selective", "ANTH 21200", "ANTH 34000", "HIST 36305", "HIST 47005", "PHIL 27000", "PHIL 28000",
              "PUBH 40000", "PUBH 40500", "SOC 27500", "SOC 35200", "SOC 37400", "SOC 46100",
              note="Can't also count toward general education or culture requirements."),
    ], BIOL_NOTE),
    "Microbiology": program("Microbiology", [
        *BIOL_BASE, *need("BIOL 43800", "BIOL 43900", "BIOL 52900"),
        group("Microbiology selectives", "BIOL 41600", "BIOL 41919", "BIOL 44600", "BIOL 47800", "BIOL 53300", "BIOL 53700",
              "BIOL 54100", "BIOL 54900", "FS 37200", "FS 58100", pick=3, note=TOPICS),
    ], BIOL_NOTE),
    "Neurobiology and Physiology": program("Neurobiology", [
        *BIOL_BASE, *need("BIOL 32800"), group("Neurobiology and physiology selectives", *NEURO, pick=2),
        group("Biology selective", *NEURO_SELECTIVE, note=TOPICS),
    ], [BASE_LAB_NOTE, *BIOL_NOTE]),

    # Chemistry
    "Biochemistry (Chemistry, ACS)": program("Biochemistry", [
        *CHEM_BASE, *need("CHM 26505", "CHM 26500", "PHYS 17200", "CHM 29400", "CHM 26605", "PHYS 27200"),
        *need("BIOL 23100", "BIOL 23200", "CHM 43300", "CHM 24100"), CHEM_STAT,
        group("Genetics", "BIOL 24100", "AGRY 32000"), group("Genetics lab", "BIOL 24200", "AGRY 32100"),
        *need("CHM 43800", "CHM 33901", "CHM 49400"),
    ], ["Lab selectives (organic, analytical, physical) and an upper-level selective"]),
    "Chemistry": program("Chemistry", [
        *CHEM_BASE, *need("CHM 26505", "CHM 29400", "CHM 26605"), CHEM_STAT,
        *need("CHM 22404", "CHM 24100", "CHM 37300", "CHM 37301", "CHM 37400", "CHM 49400"),
    ], ["Physics I and II selectives", "Lab selectives, including one analytical", "An upper-level lecture course"]),
    "Chemistry (ACS)": program("Chemistry", [
        *CHEM_BASE, *need("PHYS 17200", "CHM 26505", "CHM 26500", "PHYS 27200", "CHM 29400", "CHM 26605", "CHM 22400"),
        CHEM_STAT, *need("CHM 24100", "CHM 37300", "CHM 37301", "CHM 37400", "CHM 43300", "CHM 49400"),
    ], ["Lab selectives, including one analytical", "Two upper-level selectives"]),

    # Earth, Atmospheric, and Planetary Sciences
    "Atmospheric Science": program("Earth Science", [
        *need("EAPS 11700", "EAPS 13700"), CALC_1, GEN_CHEM[0], CALC_2,
        *need("EAPS 22500", "EAPS 22700", "PHYS 17200"), CALC_3, *need("EAPS 23001", "MA 26500"), PHYSICS_2,
        *need("EAPS 42100", "EAPS 50700", "MA 26600", "EAPS 42200", "EAPS 53200", "EAPS 42300", "EAPS 42501"),
        group("EAPS 10000-level course", "EAPS 10000-19999"),
    ], ["Two EAPS 40000/50000-level selectives from the catalog's list", "Statistics"]),
    "Environmental Geoscience": program("Earth Science", [
        *need("EAPS 11800", "EAPS 13700"), CALC_1, GEN_CHEM[0],
        group("Introductory EAPS course", "EAPS 10900", "EAPS 12500"), CALC_2, GEN_CHEM[1],
        *need("AGRY 25500"), group("Physics", "PHYS 22000", "PHYS 17200"), *need("EAPS 22500", "EAPS 20000", "CHM 22404"),
        *need("EAPS 24300", "EAPS 31500", "EEE 36000"), group("EAPS or EEE course", "EAPS 38500", "EEE 35500"),
        group("Environmental policy", "AGEC 20400", "POL 22300"),
        group("GIS or natural resources", "ASM 54000", "FNR 21000"), group("Capstone", "EAPS 49700", "EAPS 41900"),
    ], ["Three environmental selectives from the catalog's list", "Statistics"]),
    "Geology and Geophysics": program("Earth Science", [
        *need("EAPS 11800", "EAPS 13700"), GEN_CHEM[0], CALC_1, group("Earth history", "EAPS 11200", "EAPS 31900"),
        GEN_CHEM[1], CALC_2, *need("EAPS 24300"), group("Physics I", "PHYS 17200", "PHYS 22000"), *need("EAPS 35400"),
        group("Physics II", "PHYS 27200", "PHYS 22100", "PHYS 24100+PHYS 25200"),
        *need("EAPS 35300", "EAPS 47400", "EAPS 34400", "EAPS 30900", "EAPS 35200", "EAPS 47500"),
    ], ["Two science or engineering electives and two EAPS professional electives from the catalog's lists", "Statistics"]),
    "Planetary Sciences": program("Earth Science", [
        *need("EAPS 11800", "EAPS 13700"), GEN_CHEM[0], CALC_1, *need("EAPS 10500"), CALC_2, GEN_CHEM[1],
        *need("EAPS 24300", "MA 26100", "PHYS 17200", "EAPS 20500", "MA 26200"), PHYSICS_2,
        *need("EAPS 35300", "EAPS 35400", "EAPS 40000"),
    ], ["Planetary science, skills and EAPS selectives from the catalog's lists", "Statistics"]),

    # Interdisciplinary Science
    "Interdisciplinary Science (Biology)": program("Biology", [
        CALC_1, CALC_2, PROGRAMMING, *need("BIOL 23100", "BIOL 23200", "BIOL 24100", "BIOL 24200", "BIOL 28600"),
        group("Statistics", "STAT 35000", "STAT 35500", "STAT 50300", "STAT 51100"),
        group("Fall biology course", "BIOL 41500", "BIOL 42000", "BIOL 43600", "BIOL 43800",
              note="The guide shows this or a free elective. BIOL 39500 is also listed."),
    ], IDSC_NOTE),
    "Interdisciplinary Science (Chemistry)": program("Chemistry", [
        CALC_1, CALC_2, *need("CHM 24100", "CHM 37200"), PROGRAMMING,
        group("Statistics", "STAT 30100", "STAT 35000", "STAT 35500", "STAT 50300", "STAT 51100"),
    ], ["Organic chemistry I and II with labs", *IDSC_NOTE]),
    "Interdisciplinary Science (Computer Science)": program("Computer Science", [
        CALC_1, CALC_2, *need("CS 18000", "CS 18200", "CS 24000", "CS 25000", "CS 25100"), STATS_CS | {
            "options": ["STAT 35000", "STAT 35500", "STAT 51100"]},
        group("CS elective, 30000 level", "CS 30000-39999"),
    ], IDSC_NOTE),
    "Interdisciplinary Science (EAPS)": program("Earth Science", [
        CALC_1, CALC_2, *need("EAPS 11100", "EAPS 23000"), group("Atmospheric or environmental course", "EAPS 22100", "EAPS 22500"),
        group("EAPS 11200 or a 20000-level course", "EAPS 11200", "EAPS 20000-29999"), PROGRAMMING,
        group("Statistics", "STAT 35000", "STAT 35500", "STAT 50300", "STAT 51100"),
        group("EAPS courses, 30000 level", "EAPS 30000-39999", pick=3),
    ], IDSC_NOTE),
    "Interdisciplinary Science (Mathematics)": program("Mathematics", [
        *CALC, *need("MA 35100"), group("Statistics", "STAT 35000", "STAT 35500", "STAT 50300"), PROGRAMMING,
        group("Differential equations", "MA 36600", "MA 26200"),
        group("Algebra or analysis", "MA 45300", "MA 45000", "MA 34100", "MA 44000"),
        group("Math elective, 30000 level or above", "MA 30000-69999"),
    ], IDSC_NOTE),
    "Interdisciplinary Science (Physics)": program("Physics", [
        CALC_1, *need("PHYS 17200"), CALC_2, PHYSICS_2, *need("MA 26100"), group("Modern physics", "PHYS 34200", "PHYS 34400"),
        PROGRAMMING, group("Physics electives, 30000 level or above", "PHYS 30000-69999", pick=2),
        group("Statistics", "STAT 30100", "STAT 35000", "STAT 35500", "STAT 50300", "STAT 51100"),
    ], IDSC_NOTE),
    "Interdisciplinary Science (Statistics)": program("Statistics", [
        CALC_1, CALC_2, STATS, PROGRAMMING,
        group("Calculus III or statistics option", "MA 26100", "STAT 41700", "STAT 51300", "STAT 51400"),
        group("Probability", "STAT 22500", "STAT 31100", "STAT 41600", "STAT 51600"), *need("STAT 51200"),
        group("Quality control or experiments", "STAT 51300", "STAT 51400"),
    ], IDSC_NOTE),

    # Mathematics and actuarial science
    "Actuarial Science": program("Actuarial Science", [
        CALC_1, *need("ECON 25100"), CALC_2, *need("MA 37300"), CALC_3, *need("MGMT 20000", "ECON 25200"), STATS,
        *need("MA 35100"), PROBABILITY, *need("MGMT 20100", "COM 21700", "STAT 47201", "STAT 41700", "MGMT 31000"),
        *need("STAT 47902", "STAT 42000", "STAT 47401", "STAT 47301", "MA 36600"),
        group("Statistics for risk modeling II", "STAT 49000", note="Must be the risk modeling section."),
    ], ["Programming option"]),
    "Actuarial Science Honors": program("Actuarial Science", [
        CALC_1, *need("ECON 25100"), CALC_2, *need("MA 37300"), CALC_3, *need("MGMT 20000", "ECON 25200"), STATS,
        *need("MA 35100"), PROBABILITY, *need("MGMT 20100", "COM 21700", "STAT 47201", "STAT 41700", "MGMT 31000"),
        *need("STAT 47902", "STAT 42000", "MGMT 41100", "STAT 47401", "STAT 47301", "MA 36600"),
        group("Risk modeling II and honors capstone", "STAT 49000", note="Two sections are needed: risk modeling II and the capstone."),
    ], ["Programming option", "Honors versions of courses where offered"]),
    "Applied Mathematics": program("Mathematics", [
        *CALC, *need("MA 35100"), STATS, *need("CS 31400"), ANALYSIS, *need("MA 36600", "MA 35301"), ALGEBRA,
        *need("MA 42500", "MA 30300"), group("Fourier analysis or signals", "MA 42800", "MA 34900"),
    ], ["Two math or statistics electives", "Programming option"]),
    "Core Mathematics": program("Mathematics", [
        *CALC, *need("MA 35100"), STATS, *need("MA 36600"), ANALYSIS, *need("MA 35301"), ALGEBRA, *need("MA 42500"),
    ], ["Three math selectives", "Programming option"]),
    "Core Mathematics Honors": program("Mathematics", [
        *CALC, *need("MA 35301", "MA 36600", "MA 42500", "MA 44000"),
        STATS | {"note": "The guide says “STAT or STAT 35500”; confirm which courses count."},
        *need("MA 42800", "MA 45000", "MA 44200"),
    ], ["MA 35100, if you need it before MA 35301", "Two or three math selectives", "Programming option",
        "A 3.5 average in MA 44000, 44200 and 45000"]),
    "Mathematics Education": program("Mathematics Education", [
        CALC_1, *need("EDCI 20500", "EDST 20010"), CALC_2, *need("EDCI 22500", "EDCI 28550"), CALC_3,
        *need("MA 46000", "EDPS 36201", "EDCI 37001", "EDPS 26501", "MA 37500", "STAT 31100"), SPECIAL_POPULATIONS,
        *need("EDPS 23500", "EDPS 24001"), group("Analysis", "MA 30100", "MA 34100"),
        *need("MA 35100", "EDCI 27000", "EDCI 30900", "STAT 35000", "MA 36600", "EDCI 42500"), ALGEBRA,
        *need("MA 48400", "EDCI 42600", "EDPS 32700", "EDPS 43010"), STUDENT_TEACHING,
    ], [PATHWAY, "Programming option"]),
    "Mathematics/Business": program("Mathematics", [
        *CALC, *need("MA 37300", "MA 35100"), STATS, PROBABILITY_516, ANALYSIS, *need("MA 35301"),
        group("Stochastic processes or statistical theory", "MA 43200", "STAT 41700", "STAT 51700"),
        *need("MA 36600", "STAT 51200"),
    ], ["A minor in economics, business economics or management", "Programming option"]),
    "Mathematics/Statistics": program("Statistics", [
        *CALC, *need("MA 35100"), STATS, ANALYSIS, PROBABILITY_516, THEORY_517, *need("MA 43200", "STAT 51200", "MA 35301"),
    ], ["An advanced math selective and a statistics selective", "Programming option"]),

    # Physics
    "Applied Physics": program("Physics", [*PHYS_BASE, *PHYS_LABS, *need("PHYS 51500")],
                               ["Major selectives for your applied area"]),
    "Applied Physics Honors": program("Physics", [*PHYS_BASE, *PHYS_LABS, *need("PHYS 41600", "PHYS 59300")],
                                      ["Major selectives for your applied area"]),
    "Astrophysics": program("Astrophysics", [
        *PHYS_BASE, *need("ASTR 36300", "ASTR 36400", "ASTR 37000"),
        group("Astronomy research", "PHYS 59000", note="Must be the astronomy research section."), *need("PHYS 51500"),
    ], ["Three astronomy selectives and an astronomy lab selective"]),
    "Physics": program("Physics", [
        *PHYS_BASE, *PHYS_LABS, *need("PHYS 51500"), ADVANCED_LAB,
        group("Physics or astronomy selective", "PHYS 30000-69999", "ASTR 30000-69999"),
    ], ["Two science or engineering selectives at the 30000 level or above"]),
    "Physics Honors": program("Physics", [
        *PHYS_BASE, *PHYS_LABS, *need("PHYS 46100", "PHYS 41600", "PHYS 41100", "PHYS 59300", "PHYS 43100"), ADVANCED_LAB,
        group("Physics or astronomy selectives, 50000 level", "PHYS 50000-69999", "ASTR 50000-69999", pick=2),
    ], ["Two science or engineering selectives at the 30000 level or above"]),

    # Science education
    "Biology Education": program("Biology Education", [
        *BIOL_CORE, *need("EDCI 20500", "EDST 20010", "EDCI 28550", "EDCI 37001", "EDPS 24800", "EDPS 36201"),
        SPECIAL_POPULATIONS, *need("EDPS 23500", "EDPS 24001", "EDPS 26501", "EDCI 27000", "EDCI 30900"), MIDDLE_SCHOOL,
        *BIOL_PHYSICS, *BIOL_STAT, *need("EDCI 42100", "EDPS 32700", "EDPS 43010"), STUDENT_TEACHING,
    ], ["Intermediate, group A, group B and 500-level biology selectives, and the base lab requirement", PATHWAY]),
    "Chemistry Education": program("Chemistry Education", [
        *CHEM_BASE, *need("EDCI 20500", "EDST 20010", "EDCI 28500", "EDCI 35000", "CHM 26505"), CHEM_STAT,
        *need("EDCI 20002", "EDCI 37001", "EDPS 24800", "EDPS 36201", "CHM 26605", "CHM 22404"), SPECIAL_POPULATIONS,
        *need("EDPS 23500", "EDPS 24000", "EDPS 26501", "CHM 24100", "EDCI 27000", "EDCI 30900", "CS 17700"), MIDDLE_SCHOOL,
        *need("EDCI 42400", "EDPS 32700", "EDPS 43010"), STUDENT_TEACHING,
    ], ["Physics I and II options", "Lab, physical, analytical, biochemistry and upper-level selectives"]),
    "Physics Education": program("Physics Education", [
        *need("EDCI 20500", "PHYS 17200"), GEN_CHEM[0], CALC_1, *need("EDCI 28550", "EDST 20010", "PHYS 27200"),
        group("General chemistry II", "CHM 12600", "CHM 13600", "CHM 11610+CHM 11620"), CALC_2,
        *need("EDCI 37001", "EDPS 36201", "PHYS 30600", "PHYS 34000", "PHYS 34400"), CALC_3, SPECIAL_POPULATIONS,
        *need("EDPS 23500", "EDPS 26501", "PHYS 36000", "PHYS 30700", "EDPS 24001", "STAT 30100"),
        *need("EDCI 27000", "EDCI 30900", "PHYS 31000", "PHYS 33000"), PROGRAMMING, MIDDLE_SCHOOL,
        *need("PHYS 42200"), ADVANCED_LAB, *need("EDCI 42400", "EDPS 32700", "EDPS 43010", "PHYS 45000"), STUDENT_TEACHING,
        group("Physics or astronomy course, 30000 level", "PHYS 30000-39999", "ASTR 30000-39999"),
    ], [PATHWAY]),

    # Statistics
    "Applied Statistics": program("Statistics", [
        *CALC, *need("MA 35100"), STATS, PROBABILITY_516, THEORY_517,
        group("Regression", "STAT 51200", note="STAT 47401 also counts if you double major in actuarial science."),
        group("Vector calculus or time series", "MA 36200", "STAT 42000"),
    ], ["Two applied statistics selectives", "Programming option"]),
    "Statistics Honors": program("Statistics", [
        *CALC, *need("MA 35100"), STATS | {"note": "The guide only says “Statistics Option”; confirm which courses count."},
        ANALYSIS, group("Advanced calculus selective", "MA 36200", "MA 44200"), PROBABILITY_516, THEORY_517,
        *need("MA 43200", "STAT 51200", "MA 35301"),
    ], ["Three of the five honors courses the guide marks in bold (they include MA 44000, MA 44200, STAT 51600 and STAT 51700)",
        "A statistics selective", "Programming option"]),
    "Statistics (Math Emphasis)": program("Statistics", [
        *CALC, *need("MA 35100"), STATS, ANALYSIS, PROBABILITY_516, THEORY_517, *need("MA 43200", "STAT 51200", "MA 35301"),
    ], ["An advanced math selective and a statistics selective", "Programming option"]),
} | colleges.PROGRAMS

# A major we have no list for still has the university core.
UNLISTED = {"groups": [], "needs_c": False, "college": "", "source": "https://catalog.purdue.edu/", "catalog": CATALOG, "credits": DEGREE,
            "core": "university", "untracked": ["Your major's own courses. This app doesn't have a list for it"]}


# --- Checking a student's courses --------------------------------------------

def option_query(part):
    """A code as it is, or a MongoDB query for a range."""
    span = re.match(r"^(\w+) (\d{5})-(\d{5})$", part)
    return {"subject": span[1], "number": {"$gte": span[2], "$lte": span[3]}} if span else part


def assign(groups, courses):
    """Give each course to at most one group, filling as many places as possible.

    Returns {group index: [courses]}. Courses are tried in order, and one that
    has a place keeps one, moving to another group if that makes room.
    """
    # Named courses claim their places first, or a finished one could sit in "any ME course" and look unfinished.
    exact = sorted(groups, key=lambda x: (x[1].get("broad", False), any("-" in o for o in x[1]["options"])))
    places = [(i, n) for i, g in exact for n in range(g["pick"])]
    lookup = dict(groups)
    taken = {}

    def usable(course, g):
        for option in g["options"]:
            if fits(course, option):
                # "A/B" counts once, so only the first one taken is usable.
                return "/" not in option or next(c for c in courses if c in codes(option)) == course
        return False

    def seat(course, seen):
        for place in places:
            if place in seen or not usable(course, lookup[place[0]]):
                continue
            seen.add(place)
            if place not in taken or seat(taken[place], seen):
                taken[place] = course
                return True
        return False

    for course in courses:
        seat(course, set())
    result = {i: [] for i, _ in groups}
    for (i, _), course in sorted(taken.items()):
        result[i].append(course)
    return result


def audit(major, completed, planned, low=()):
    """Check courses against a major, or only the university core if we have no list for it. None without a major.

    `low` are completed courses with a grade below C. They count for the core,
    but not in majors that need a C or better.
    """
    if not major:
        return None
    chosen = PROGRAMS.get(major, UNLISTED)
    core = [] if chosen["core"] == "none" else audit_core(chosen["groups"], completed, planned, chosen["core"] == "university")
    passed = completed
    low = set(low) if chosen["needs_c"] else set()
    completed = [c for c in completed if c not in low]
    groups = list(enumerate(chosen["groups"]))
    courses = list(dict.fromkeys([*completed, *planned]))
    filled = {}

    # Sequences such as a lecture plus its lab, settled first: keep the option closest to done.
    sequences = [(i, g) for i, g in groups if any("+" in o for o in g["options"])]
    for i, g in sequences:
        best = max(g["options"], key=lambda o: sum(c in courses for c in codes(o)) / len(codes(o)))
        filled[i] = [c for c in codes(best) if c in courses]
        if filled[i]:
            g = g | {"options": [best]}
        groups[i] = (i, g)
    used = {c for found in filled.values() for c in found}
    single = [(i, g) for i, g in groups if i not in filled]
    filled |= assign([(i, g) for i, g in single if not g["shared"]], [c for c in courses if c not in used])
    for i, g in single:
        if g["shared"]:
            filled |= assign([(i, g)], courses)

    results = []
    for i, g in groups:
        found = filled[i]
        wanted = len(codes(g["options"][0])) if i in dict(sequences) and found else g["pick"]
        missing = max(wanted - len(found), 0)
        status = "open" if missing else "done" if all(c in completed for c in found) else "planned"
        # Finishing Calculus III usually means credit for I and II, so don't push those.
        if status == "open" and g["name"] in ("Calculus I", "Calculus II"):
            names = ("Calculus II", "Calculus III")[g["name"] == "Calculus II":]
            later = [c for calc in (*chosen["groups"], CALC_2, CALC_3) if calc["name"] in names for c in calc["options"]]
            if any(c in passed for c in later):
                status = "likely"
                g = g | {"note": "You've finished a later calculus course. If you have credit for this one, add it to your completed courses."}
        # The same goes for a language someone started at a higher level.
        if status == "open" and g["name"].startswith("World language") and any(
                fits(c, o) for c in passed for later in chosen["groups"][i + 1:] if later["name"].startswith("World language") for o in later["options"]):
            status = "likely"
            g = g | {"note": "You've finished a later level. If you have credit for this one, add it to your completed courses."}
        retake = [c for c in passed if c in low and any(fits(c, part) for o in g["options"] for part in codes(o))]
        if retake and status == "open":
            g = g | {"note": f"{', '.join(retake)} doesn't count here because your major needs a C or better. {g['note']}".strip()}
        results.append(g | {"courses": found, "missing": missing, "status": status})
    return {"major": major, "groups": results, "core": core, "retake": sorted(low), "coreSource": CORE_SOURCE, "checked": major in PROGRAMS,
            **{k: chosen[k] for k in ("catalog", "source", "college", "credits", "untracked")}}


def why_needed(result, code):
    """How a course would help: (points, reason), or None."""
    if not result:
        return None
    for position, g in enumerate(result["groups"]):
        if g["status"] == "open" and code not in g["courses"] and any(fits(code, o) for o in g["options"]):
            later = position * 0.1  # groups are listed in the order the guide suggests
            if len(g["options"]) == 1 and "-" not in g["options"][0]:
                return 6 - later, "Required for your major"
            # "MA 26500 or MA 35100" is nearly as firm as a required course; a long list is an elective.
            narrow = len(g["options"]) <= 3 and "-" not in g["options"][0]
            if g.get("broad"):  # nearly anything counts, so this says little about the course
                return max(1.5 - later, .3), f"Counts toward {g['name']}"
            return max((5.5 if narrow else 3) - later, .5), f"Counts toward {g['name']}"
    return None


def main():
    from db import db

    known = {c["_id"] for c in db.catalog.find({}, {"_id": 1})}
    listed = {}
    for name, p in PROGRAMS.items():
        for g in p["groups"]:
            for option in g["options"]:
                if "-" not in option:
                    for code in codes(option):
                        listed.setdefault(code, []).append(name)
    unknown = sorted(set(listed) - known)
    print(f"{len(PROGRAMS)} programs, {len(listed)} courses, {len(unknown)} unknown to Purdue.io")
    for code in unknown:
        print(f"  {code}: {', '.join(listed[code][:3])}")


if __name__ == "__main__":
    main()
