"""Degree requirements outside the College of Science, from plans the colleges publish openly.

Copied by hand, in December 2026, from the page named as each program's `source`. The
University Catalog has every program, but it turns automated visitors away, so majors whose
only list is there aren't here: they get the university core and nothing else. To add one,
open its catalog page yourself and write it out the same way.

A row is one requirement:
    row(semester, "MA 16500|MA 16100", "Calculus I", "MA 15800", pick=1)
The semester is the plan's own, 1 being fall of year 1. "|" separates the choices, each
written as in requirements.py. `needs` lists prerequisites: "A|B, C" is A or B, and also C.
Ones that can be taken at the same time are left out. Where a plan prints none, only
courses numbered I and II, and language levels, are put in order.

Liberal arts plans often say only "Area B". Those rows accept any course in the subject, and
the note says so. Their plans are three-year ones with summers: eight terms, counted in order.
"""
from core import codes, group

ENGINEERING, AGRICULTURE, LIBERAL_ARTS = "College of Engineering", "College of Agriculture", "College of Liberal Arts"
PHARMACY, VETERINARY = "College of Pharmacy", "College of Veterinary Medicine"
PROGRAMS, GUIDES = {}, {}
# Credits the plans give, for courses that aren't 3 and aren't in the classes we have. Purdue.io's come first.
HOURS = {code.strip(): hours for hours, listed in {
    0: "AAE 20000, AAE 30000, MSE 39000",
    .5: "AGR 10100, AGR 11100, PHRM 83800, PHRM 83900, PHRM 85400, PHRM 85500, PHRM 87400, VM 22300, VM 21400, VM 21300, VM 22400",
    1: "AAE 20401, AAE 33301, AAE 33401, AAE 35201, AAE 36401, AAE 40000, ABE 29000, ABE 30200, ABE 48400, ABE 49000, ASM 22100, ASM 35000, "
       "ASM 42100, ASM 49400, CCE 34300, CE 34300, ME 30801, CHM 11520, CHM 11530, CHM 11620, CHM 11630, ECE 20007, ME 29000, ME 32301, PHSC 10000, "
       "PHSC 20100, PHSC 20401, PHSC 20501, PHSC 40000, PHRM 81000, PHRM 81100, PHRM 81200, PHRM 81300, PHRM 81400, PHRM 81500, PHRM 81800, "
       "PHRM 83400, PHRM 86700, PHRM 87000, VM 10500, VM 20200, VM 23000, VM 23500, VM 23600, VM 23901, VM 14700, VM 20601, VM 20700, VM 21201, "
       "VM 22701, VM 24000, VM 22600, VM 20800, VM 20900, VM 21701, "
       "BME 21401, BME 23101, BME 28000, BME 32001, BME 49000, ME 23900, MSE 39100",
    1.5: "VM 24500",
    2: "ABE 22600, CGT 16300, ENGR 13100, ENGR 13200, MFET 16300, PHSC 42900, PHSC 43600, PHSC 48500, PHRM 81600, PHRM 81700, PHRM 82000, "
       "PHRM 82100, PHRM 82200, PHRM 82900, PHRM 83600, PHRM 84000, PHRM 84100, PHRM 84700, PHRM 86000, PHRM 86100, PHRM 86600, PHRM 86900, "
       "PHRM 87100, VM 13700, VM 15001, VM 25001, VM 14801, VM 22501, VM 21800, VM 22900, VM 23400, VM 21000, VM 22800, AD 49900, "
       "BME 38000, BME 38900, BME 39000, BME 49101",
    2.5: "PHRM 80000, PHRM 80100, PHRM 80200, PHRM 80300, PHRM 80400, PHRM 80500, PHRM 80600, PHRM 80700, PHRM 80800, PHRM 80900, "
         "VM 23001, VM 20501, VM 23101",
    4: "ABE 20100, ABE 32500, BIOL 11000, BIOL 11100, BIOL 20300, BIOL 20400, BIOL 22100, CHM 25700, CHM 37200, MA 16500, MA 16600, MA 26100, "
       "MA 26200, ME 31500, PHYS 17200, PHYS 22000, PHYS 27200",
    5: "CHM 12901, MA 16100, MA 16200",
}.items() for code in listed.split(",")}


def row(term, options, name="", needs="", pick=1, note="", broad=False):
    """`broad` marks a place for almost any course, whose list would mean nothing to read."""
    return {"group": group(name, *options.split("|"), pick=pick, note=note) | {"term": term, "broad": broad},
            "needs": [n.strip().split("|") for n in needs.split(",") if n.strip()]}


def each(term, options, needs=""):
    """Courses that are simply required, one row each."""
    return [row(term, code.strip(), needs=needs) for code in options.split(",")]


def program(name, college, source, catalog, rows, untracked=(), credits=120, core="university"):
    PROGRAMS[name] = {"interests": name, "groups": [r["group"] for r in rows], "untracked": list(untracked), "needs_c": False,
                      "college": college, "source": source, "catalog": catalog, "credits": credits, "core": core}
    guide = GUIDES[name] = {}
    for r in rows:
        # The courses in a long list are choices, so the plan doesn't date any one of them.
        if len(r["group"]["options"]) <= 3 or r["needs"]:
            for code in (c for o in r["group"]["options"] if "-" not in o for c in codes(o)):
                guide.setdefault(code, {"term": r["group"]["term"], "needs": r["needs"], "critical": False})


def spans(subjects, first=10000, last=59999):
    return "|".join(f"{s} {first}-{last}" for s in subjects.split())


# --- Shared pieces -----------------------------------------------------------

LIBERAL = ("AAS AD AMST ANTH ARAB ASAM ASL CHNS CLCS CMPL COM DANC ECON EDCI EDPS EDST ENGL FLM FR GER GREK HDFS HEBR HIST HTM ILS "
           "ITAL JPNS KOR LALS LATN LC LING MKTG MUS OBHR PHIL POL PSY PTGS PUBH REL RUSS SCLA SLHS SOC SPAN STRT THTR WGSS")
TECHNICAL = "AAE ABE BIOL BME CCE CHE CHM CS EAPS ECE EEE IE MA ME MSE NUCL PHYS STAT"
FARM = "ABE AGEC AGR AGRY ANSC ASM BTNY ENTM FNR FS HORT NRES"
CALC_1, CALC_2, CALC_3 = "MA 16500|MA 16100", "MA 16600|MA 16200", "MA 26100|MA 27101"
CHEM_1 = "CHM 11510+CHM 11520|CHM 11510+CHM 11530|CHM 11500"
CHEM_2 = "CHM 11610+CHM 11620|CHM 11610+CHM 11630|CHM 11600"
IDEAS_1, IDEAS_2 = "ENGR 13100|ENGR 16100", "ENGR 13200|ENGR 16200"


def writing(term):
    return row(term, "ENGL 10600|ENGL 10800|SCLA 10100", "Written communication")


def speaking(term):
    return row(term, "COM 11400|SCLA 10200|COM 21700", "Oral communication")


def calculus(*terms):
    rows = [row(1, CALC_1, "Calculus I"), row(2, CALC_2, "Calculus II", CALC_1), row(3, CALC_3, "Calculus III", CALC_2)]
    return [r | {"group": r["group"] | {"term": t}} for r, t in zip(rows, terms or (1, 2, 3))]


def general(term, pick, note):
    return row(term, spans(LIBERAL), "General education", pick=pick, note=f"{note} This accepts most courses outside engineering, science and "
               "technology; your school's approved list decides.", broad=True)


def technical(term, name, pick, note):
    return row(term, spans(TECHNICAL, 20000), name, pick=pick, note=note, broad=True)


# --- Engineering -------------------------------------------------------------

E = "https://engineering.purdue.edu/"
C_MINUS = "The minimum grades your school asks for in some courses"

program("Aeronautical and Astronautical Engineering", ENGINEERING, E + "AAE/academics/undergraduate/pos/2025_2026_aae_degree_map", "2025-2026", [
    row(1, IDEAS_1, "Ideas to Innovation I"), row(1, CHEM_1, "General chemistry I"), *calculus(), writing(1),
    row(2, "CS 15900|CS 17700|CS 18000", "Programming"), row(2, IDEAS_2, "Ideas to Innovation II", IDEAS_1),
    row(2, "PHYS 17200"), speaking(2),
    row(3, "AAE 20000"), row(3, "AAE 20300", needs="PHYS 17200"), row(3, "AAE 25100", needs=IDEAS_2),
    row(3, "CGT 16300"), row(3, "MA 26500|MA 35100", "Linear algebra", CALC_2),
    *each(4, "AAE 20400, AAE 20401", "AAE 20300"), row(4, "MA 26600", needs=CALC_3), row(4, "ME 20000", needs="CHM 11510|CHM 11500"),
    row(4, "PHYS 24100|PHYS 27200", "Electricity and optics", "PHYS 17200"),
    row(5, "AAE 30000", needs="AAE 20000"), row(5, "AAE 30100", needs="AAE 20000, MA 26500|MA 35100, MA 26600"),
    *each(5, "AAE 33300, AAE 33301", "AAE 20300, AAE 20000"),
    row(5, "AAE 35200", needs="AAE 20400, AAE 20401, AAE 20000"), row(5, "MA 30300", needs="MA 26500|MA 35100, MA 26600"),
    row(6, "AAE 33400", needs="AAE 33300, AAE 33301, ME 20000"), row(6, "AAE 33401|AAE 35201", "Aerodynamics or structures lab"),
    row(6, "AAE 33800|AAE 33900", "Thermal sciences or propulsion", "AAE 20000, ME 20000"), row(6, "AAE 34000", needs="AAE 20300"),
    row(6, "AAE 36400", needs="AAE 30100"),
    row(7, "AAE 36401", needs="AAE 36400"), row(7, "AAE 40000", needs="AAE 30000"),
    row(7, "STAT 30000-59999", "Statistics selective", note="The school's approved list decides."),
    row(7, "AAE 30000-59999", "AAE specialization and selectives", pick=5, note="Nine credits in one specialization and six of AAE selectives."),
    technical(7, "Technical elective", 1, "The school's approved list decides."),
    row(8, "AAE 42100|AAE 44000", "Flight dynamics or spacecraft attitude", "AAE 34000, AAE 36400"),
    row(8, "AAE 45000|AAE 45100", "Spacecraft or aircraft design", "AAE 33400, AAE 34000, AAE 35200, AAE 36400"),
    general(3, 4, "Four courses, including the core's humanities and behavioral or social science."),
], [C_MINUS, "The AAE communications rule (3 credits)"], credits=130)
program("Mechanical Engineering", ENGINEERING, E + "ME/undergraduate/purdue_undergrad_program_map_2026.pdf", "2026-2027", [
    row(1, IDEAS_1, "Ideas to Innovation I", note="ENGR 13000, ENGR 13300, EPICS, honors and VIP versions can also count."), row(1, CHEM_1, "General chemistry I"),
    *calculus(), writing(1), row(2, IDEAS_2, "Ideas to Innovation II", IDEAS_1), row(2, "PHYS 17200"), speaking(2),
    row(2, "CS 15900|CHM 11610+CHM 11620|CHM 11610+CHM 11630|BIOL 11000|BIOL 11100|BIOL 13100", "First-year science selective"),
    *each(3, "ME 20000, ME 29000"), row(3, "ME 27000", needs="PHYS 17200"),
    row(3, "MFET 16300|ME 16400", "Graphical communication"),
    row(3, "PHYS 24100|PHYS 27200", "Electricity and optics", "PHYS 17200"),
    row(4, "MA 26600", needs=CALC_3), *each(4, "ME 23900, ECE 20001, ECE 20007, ME 26400"), row(4, "ME 27400", needs="ME 27000"),
    row(5, "MA 26500|MA 35100", "Linear algebra", CALC_2), *each(5, "ME 30800, ME 36500, ME 32300, ME 32301"),
    *each(6, "ME 30801, ME 35400, ME 36400"), row(6, "ME 37500", needs="ME 36500"),
    *each(7, "ME 31500, MSE 23000"), row(8, "ME 46300"),
    row(6, "ME 30000-59999", "ME selectives", pick=2, note="Any ME course at the 30000 level or above that isn't required."),
    technical(5, "Technical selectives", 3, "Any 20000-level or higher course from engineering, science or Purdue Polytechnic, if it doesn't repeat one of yours."),
    row(5, "ECON 25100|ECON 25200", "Economics selective"),
    general(4, 5, "Four courses and a humanities selective. Six credits must be upper level, and at most 12 from one department."),
], [C_MINUS, "Which prerequisites the map draws as arrows, beyond numbered sequences: check them before you register"], credits=128)

program("Materials Engineering", ENGINEERING, E + "MSE/academics/ugradprogrammap-2026", "2026-2027", [
    writing(1), *calculus(), row(1, CHEM_1, "General chemistry I"), row(1, IDEAS_1, "Ideas to Innovation I"),
    speaking(2), row(2, "PHYS 17200", needs=CALC_1), row(2, CHEM_2, "General chemistry II", "CHM 11510|CHM 11500"), row(2, IDEAS_2, "Ideas to Innovation II", IDEAS_1),
    row(3, "MSE 25000", needs="PHYS 17200"), row(3, "MA 26500|MA 35100", "Linear algebra", CALC_1),
    row(3, "MSE 23000", needs=f"CHM 11510|CHM 11500, {CALC_1}"),
    row(4, "PHYS 27200", needs="PHYS 17200"), row(4, "MSE 27000", needs=CALC_3), row(4, "MA 26600", needs=CALC_3),
    row(4, "MSE 26000", needs=f"{CALC_3}, CHM 11610|CHM 11600"), row(4, "MSE 23500"), row(5, "MSE 39000"),
    row(5, "MSE 37000", needs="PHYS 27200, MSE 27000"), row(5, "MSE 42000", needs="MSE 23000"),
    row(5, "MSE 34000", needs="MA 26600, MSE 26000"), row(5, "MSE 33500", needs="MSE 23500"),
    row(6, "MSE 38200", needs="MSE 25000"), row(6, "MSE 33000", needs="MSE 23000, MSE 33500"), row(6, "MSE 39100", needs="MSE 39000"),
    row(7, "MSE 44500", needs="MSE 33000"), row(7, "MSE 43000", needs="MSE 33500"), row(8, "MSE 44000", needs="MSE 43000"),
    technical(6, "Technical selectives", 4, "The school's approved list decides."),
    technical(7, "Technical or support selectives", 3, "The school's approved list decides, and may include courses outside engineering and science."),
    general(3, 6, "Humanities, behavioral or social science, science and society, and two non-introductory courses."),
], [C_MINUS, "The degree's total credits, which the program map doesn't give"])
BME_LIFE = ("AGRY 32000|BCHM 30700|BCHM 42100|BCHM 42200|BCHM 43400|BCHM 46200|BCHM 53600|BCHM 56100|BCHM 56200|BIOL 20300|BIOL 20400|BIOL 24100|"
            "BIOL 41500|BIOL 41600|BIOL 42000|BIOL 43200|BIOL 43600|BIOL 43800|BIOL 44400|BIOL 47800|BIOL 51100|BIOL 51600|BIOL 51700|BIOL 53300|"
            "BIOL 53700|BIOL 53800|BIOL 55900|BIOL 56200|BMS 51000|BMS 52500|BMS 53400|CHM 37200|CHM 37300|CHM 37400|CHM 43800|CHM 57900|"
            "HK 30200|HK 30800|HSCI 30500|HSCI 54000|PUBH 40000|PUBH 40500|SLHS 30200")
program("Biomedical Engineering", ENGINEERING,
        E + "BME/academics/undergraduate/current-students/curriculum-and-program-requirements", "2026-2027", [
    row(1, IDEAS_1, "Ideas to Innovation I"), row(1, CHEM_1, "General chemistry I"), *calculus(), writing(1),
    row(2, IDEAS_2, "Ideas to Innovation II", IDEAS_1), row(2, "PHYS 17200"), speaking(2), row(2, CHEM_2, "General chemistry II", "CHM 11510|CHM 11500"),
    row(2, "CS 15900|CS 17600", "Programming"),
    *each(3, "BME 21400, BME 21401, BME 20300, BME 28000"), row(3, "PHYS 24100|PHYS 27200", "Electricity and optics", "PHYS 17200"),
    *each(4, "BME 23100, BME 23101, BME 22000"), row(4, "MA 26200|MA 26500+MA 26600", "Linear algebra and differential equations", CALC_2),
    row(4, "BME 20200|ME 20000", "Thermodynamics"),
    *each(5, "BME 25600, BME 32000, BME 32001, BME 38000"), row(5, "STAT 35000|STAT 51100", "Statistics"),
    row(5, "BME 33000|ECE 30100|BME 31300|BME 31400|BME 36000|BME 35600|BME 35700|BME 32600", "Depth area courses", pick=3,
        note="Bioelectronics: BME 33000 and ECE 30100. Biomechanics: BME 31300 and 31400. Bioimaging: BME 36000 and ECE 30100. Computational: BME 35600 "
             "and 35700. Biomaterials: BME 31300 and 32600. Both from your primary area, and one or more from your secondary."),
    *each(6, "BME 38900, BME 39000"), row(6, BME_LIFE, "Life science selectives", pick=2, note="PUBH 40000 and PUBH 40500 can't both count."),
    row(7, "BME 48901"), row(7, "BME 49000|BME 49101+BME 49200", "Professional elements of design"),
    technical(5, "Technical engineering selectives", 5, "The school's approved list decides."),
    general(3, 5, "Five courses besides written and oral communication, including one on ethics or policy in health care."),
], [C_MINUS, "The suggested semesters: the school's page doesn't give any, so this app follows the course numbers",
    "Which two depth areas your courses belong to"], credits=130)

# --- Agricultural and biological engineering ---------------------------------

A = E + "ABE/academics/advising/abe-degree-requirements"
CAREER = "Nine credits of interpersonal development and international understanding selectives, from the college's list"
PRE_ABE = "A C- or better in every pre-ABE course"
UPPER_COMM = row(7, "COM 20000-59999|ENGL 20000-59999", "Written or oral communication, 20000 level",
                 note="The college's approved list decides.")
ECONOMICS = "ECON 25100|AGEC 20300|AGEC 20400|AGEC 21700|ECON 25200|ECON 21000"
HYDRAULICS, HYDRAULICS_LAB = "CCE 34000|CE 34000", "CCE 34300|CE 34300"


def biology(term, pick=2):
    return row(term, "BIOL 10000-59999", "Biological science selectives", pick=pick, note="Eight credits. The college's approved list decides.")


program("Agricultural Engineering", AGRICULTURE, A, "2026-2027", [
    row(1, CHEM_1, "General chemistry I"), row(1, IDEAS_1, "Ideas to Innovation I"), *calculus(), writing(1),
    row(2, "CS 17700|CS 15900|CHM 11610+CHM 11620|CHM 11610+CHM 11630", "Programming or chemistry II"),
    row(2, IDEAS_2, "Ideas to Innovation II", IDEAS_1), row(2, "PHYS 17200"), speaking(2),
    row(3, "ABE 20500", needs=IDEAS_2), row(3, "ABE 29000"), row(3, "ME 27000", needs=f"{IDEAS_2}, PHYS 17200, {CALC_2}"),
    row(3, "PHYS 24100", needs="PHYS 17200"), row(3, ECONOMICS, "Economics selective"),
    row(4, "ABE 21000", needs="CHM 11510|CHM 11500, PHYS 17200"), row(4, "MA 26200", needs=CALC_3), row(4, "ME 27400", needs="ME 27000"),
    row(4, "NUCL 27300", needs="ME 27000"), biology(4),
    row(5, "ABE 30500"), row(5, "ABE 32500", needs="MA 26200"), row(5, "AGRY 25500"),
    row(5, f"{HYDRAULICS}|ME 30800", "Fluid mechanics", "ME 27400"), row(5, f"{HYDRAULICS_LAB}|ME 30801", "Fluid mechanics lab", "ME 27400"),
    row(6, "ABE 31400", needs="MA 26200"), row(6, "ABE 32000", needs="MA 26200, NUCL 27300, ME 27400"), row(6, "ABE 33000", needs="NUCL 27300"),
    row(5, spans(FARM, 10000), "Agricultural selective", note="The college's approved list decides.", broad=True),
    row(7, "ABE 43500", needs=f"{HYDRAULICS}|ME 30800, {HYDRAULICS_LAB}|ME 30801"), row(7, "ABE 45000", needs="MA 26200, NUCL 27300"),
    row(7, "ABE 48400", needs="ABE 32500|ABE 33000"), row(7, "ABE 49000", needs="ABE 29000"), UPPER_COMM,
    technical(7, "Engineering technical selectives", 2, "The department's approved list decides."), row(8, "ABE 48600", needs="ABE 48400"),
], [PRE_ABE, CAREER], credits=128)

program("Environmental and Natural Resources Engineering", AGRICULTURE, A, "2026-2027", [
    row(1, CHEM_1, "General chemistry I"), row(1, IDEAS_1, "Ideas to Innovation I"), *calculus(), writing(1),
    row(2, "CS 17700|CS 15900", "Programming"), row(2, IDEAS_2, "Ideas to Innovation II", IDEAS_1), row(2, "PHYS 17200"), speaking(2),
    row(3, "ABE 20500", needs=IDEAS_2), row(3, "ABE 29000"), row(3, CHEM_2, "General chemistry II", "CHM 11510|CHM 11500"),
    row(3, "ME 27000", needs=f"{IDEAS_2}, PHYS 17200, {CALC_2}"), row(3, "PHYS 24100", needs="PHYS 17200"),
    row(4, "ABE 21000", needs="CHM 11510|CHM 11500, PHYS 17200"), row(4, "AGRY 25500"), row(4, "MA 26200", needs=CALC_3),
    row(4, "ME 27400", needs="ME 27000"), biology(4),
    row(5, "ABE 30500"), row(5, "ABE 32500", needs="MA 26200"), row(5, HYDRAULICS, "Hydraulics", "ME 27400"), row(5, HYDRAULICS_LAB, "Hydraulics lab"),
    row(5, ECONOMICS, "Economics selective"),
    row(6, "ABE 31400", needs="MA 26200"), row(6, "CCE 38300|CE 38300", "Geotechnical engineering"),
    row(6, "ABE 42500|ABE 42600", "Water quality or ecological restoration", "ABE 32500"),
    row(6, spans(FARM, 10000), "Agricultural selective", note="The college's approved list decides.", broad=True),
    # The plan prints ABE 33000 as a prerequisite too, but it isn't one of this major's courses.
    row(7, "ABE 48400", needs="ABE 32500"), row(7, "ABE 49000", needs="ABE 29000"), UPPER_COMM,
    technical(7, "Engineering technical selectives", 2, "The department's approved list decides."),
    technical(7, "Environmental and natural resources selectives", 2, "The department's approved list decides."), row(8, "ABE 48600", needs="ABE 48400"),
], [PRE_ABE, CAREER], credits=128)

BIO_SELECTIVE = ("ABE 31400|ABE 32500|ABE 42500|ABE 42600|ABE 44000|ABE 58000/CHE 52500|ABE 58100|ABE 59100/CHE 55100|BME 47000|CHE 52100|CHE 30600|"
                 "CHE 55300|CHE 55400|CCE 35000/EEE 35000")
program("Biological Engineering", AGRICULTURE, E + "ABE/academics/advising/BIEN_Fall%202026_Final.pdf", "2026-2027", [
    row(1, "CHM 11510"), row(1, "CHM 11520|CHM 11530", "General chemistry I lab"), row(1, IDEAS_1, "Ideas to Innovation I"), *calculus(),
    row(1, ECONOMICS, "Economics selective"), writing(1),
    *each(2, "CHM 11610, CHM 11620", "CHM 11510"), row(2, IDEAS_2, "Ideas to Innovation II", f"{IDEAS_1}, {CALC_1}"), row(2, "PHYS 17200"), speaking(2),
    row(3, "ABE 20100", needs=f"CHM 11610, {CALC_2}"), row(3, "ABE 22600", needs="CHM 11610"), row(3, "ABE 29000", needs=CALC_2),
    row(3, "ABE 20300"), row(3, "CHM 25700", needs="CHM 11610"),
    row(4, "ABE 20200", needs=f"ABE 20100, {CALC_3}"), row(4, "BIOL 22100", needs="ABE 20300, CHM 11610"), row(4, "CHE 32000", needs="ABE 20100"),
    row(4, "CS 17700|CS 15900", "Programming"), row(4, "MA 26200", needs=CALC_3),
    row(5, "ABE 30100", needs="ABE 20100, ABE 20200, MA 26200"), row(5, "ABE 30200", needs="ABE 22600"),
    row(5, "ABE 30300", needs="ABE 20100, ABE 20200, MA 26200, CHM 25700"), row(5, "ABE 30700", needs="ABE 20100, ABE 20200, MA 26200"),
    row(5, "BCHM 30700", needs="CHM 25700"),
    row(6, "ABE 30400", needs="ABE 30700, CHE 32000"), row(6, "ABE 30800", needs="ABE 30700"),
    row(6, "ABE 37000", needs="ABE 30700, BIOL 22100, CHM 25700"), row(6, "ABE 45700", needs="ABE 30700"),
    row(7, "ABE 46000", needs="MA 26200"), row(7, "ABE 49000", needs="ABE 29000"), row(7, "ABE 55700", needs="ABE 45700"),
    row(6, BIO_SELECTIVE, "Biological engineering selectives", pick=3, note="One of the three can be a science and technical selective instead."),
    UPPER_COMM, row(8, "ABE 55800", needs="ABE 55700"),
], [PRE_ABE, CAREER], credits=129)

program("Agricultural Systems Management", AGRICULTURE, A, "2026-2027", [
    *each(1, "AGR 10100, AGR 11100, ASM 10400, CHM 11100"), row(1, "MA 16010", "Applied calculus"), speaking(1),
    row(2, "AGEC 20300|ECON 25100", "Economics"), row(2, "ASM 10500"), row(2, "CHM 11200", needs="CHM 11100"), row(2, "PHYS 21400"), writing(2),
    row(3, "ASM 22100", needs="ASM 10400"), row(3, "ASM 22200", needs="ASM 10500, PHYS 21400"),
    row(3, "ASM 23600|ASM 24500", "Environmental systems or material handling", "ASM 10500"), row(3, "STAT 30100"), biology(3),
    row(4, "AGEC 31000|AGEC 33000", "Farm or agribusiness management"), row(4, "AGRY 25500"), row(4, "ASM 21100", needs="ASM 10400"),
    row(4, spans(FARM), "Agricultural selectives", pick=5, note="13 to 16 credits. The college's approved list decides.", broad=True),
    row(5, "AGEC 33100"), row(5, "AGEC 35200", needs="STAT 30100"), row(5, "ASM 33300", needs="ASM 10500, ASM 21100"),
    row(6, "ASM 34500", needs="ASM 22200"), row(6, "ASM 35000"), row(6, "ASM 42000", needs="PHYS 21400"), row(6, "ACCT 21200|ACCT 20000", "Accounting"),
    row(6, "MKTG 30000-49999|AGEC 32000-49999", "Marketing selective", note="The department's approved list decides."),
    row(7, "ASM 42100", needs="ASM 22100"), row(7, "ASM 49400", needs="ASM 22100"), row(7, "AGEC 45500|STRT 45500", "Law"),
    row(8, "ASM 49500", needs="ASM 49400"), row(8, "ASM 40000-59999", "ASM selective, 40000 level"), UPPER_COMM,
], [CAREER], credits=120)

# --- Pharmacy ----------------------------------------------------------------

P = "https://pharmacy.purdue.edu/wp-content/uploads/2026/08/"
program("Pharmaceutical Sciences", PHARMACY, P + "Bachelor-of-Science-in-Pharmaceutical-Sciences-2026.pdf", "2026-2027", [
    *each(1, "BIOL 11000, CHM 12901, PHSC 10000"), row(1, "MA 16010|MA 16100|MA 16500", "Calculus I"), speaking(1),
    row(2, "BIOL 11100", needs="BIOL 11000"), row(2, "MA 16020|MA 16200|MA 16600", "Calculus II", "MA 16010|MA 16100|MA 16500"),
    *each(2, "PHSC 20400, PHSC 20401"), writing(2),
    *each(3, "BIOL 20300, BIOL 22100, STAT 30100"), *each(3, "PHSC 20500, PHSC 20501", "PHSC 20400"),
    row(4, "BIOL 20400", needs="BIOL 20300"), *each(4, "PHYS 22000, PHSC 20800, PHSC 42200, AGEC 21700"),
    *each(5, "PHSC 42400, PHSC 42800, PHSC 20100"), row(5, "PHSC 43600", needs="PHSC 20800"),
    *each(6, "CHM 37200, PHSC 44400"), row(6, "PHSC 42900", needs="PHSC 42800"),
    *each(7, "PHSC 46000, PHSC 40000"), row(8, "PHSC 46100", needs="PHSC 46000"), row(8, "PHSC 48500"),
], ["A cumulative GPA of 2.5 to enroll in some courses",
    "Pharmacy leadership, special interest (two), experiential and professional writing selectives, which are listed in MyPurduePlan"], credits=120)

program("Pharmacy (PharmD)", PHARMACY, P + "Doctor-of-Pharmacy-2026.pdf", "2026-2027", [
    *each(1, "PHRM 81000, PHRM 82000, PHRM 82200, PHRM 82400, PHRM 81600, PHRM 81700, PHRM 82800, PHRM 83400, PHRM 83600, PHRM 83800"),
    *each(2, "PHRM 80000, PHRM 80100, PHRM 81100, PHRM 81800, PHRM 82900, PHRM 83500, PHRM 83900"), row(2, "PHRM 82100", needs="PHRM 82000"),
    row(3, "PHRM 80200", needs="PHRM 80000"), row(3, "PHRM 80300", needs="PHRM 80100"), row(3, "PHRM 81200", needs="PHRM 81100"),
    row(3, "PHRM 84000", needs="PHRM 82100"), *each(3, "PHRM 84800, PHRM 85200, PHRM 85400"),
    row(4, "PHRM 80400", needs="PHRM 80200"), row(4, "PHRM 80500", needs="PHRM 80300"), row(4, "PHRM 81300", needs="PHRM 81200"),
    row(4, "PHRM 84100", needs="PHRM 84000"), *each(4, "PHRM 84300, PHRM 84700, PHRM 85500"),
    row(5, "PHRM 80600", needs="PHRM 80400"), row(5, "PHRM 80700", needs="PHRM 80500"), row(5, "PHRM 81400", needs="PHRM 81300"),
    row(5, "PHRM 86000", needs="PHRM 84100"), *each(5, "PHRM 86600, PHRM 86800, PHRM 87000"),
    row(6, "PHRM 80800", needs="PHRM 80600"), row(6, "PHRM 80900", needs="PHRM 80700"), row(6, "PHRM 81500", needs="PHRM 81400"),
    row(6, "PHRM 86100", needs="PHRM 86000"), *each(6, "PHRM 86700, PHRM 86900, PHRM 87100"),
    row(3, "PHRM 80000-89999", "Pharmacy electives", pick=3, note="About eight credits over the second and third years."),
    row(7, "PHRM 88000", needs="PHRM 80800, PHRM 80900, PHRM 86700", note="Nine four-week rotations fill the fourth year. This app shows the course once."),
], ["Summer practice experiences and interprofessional education: PHRM 84200, PHRM 86200 and PHRM 87400",
    "The other eight fourth-year rotations (24 credits)", "The pre-pharmacy courses you need before the program",
    "131 credits in the professional program"], credits=100, core="none")

# --- Veterinary medicine -----------------------------------------------------

program("Veterinary Technology (online associate)", VETERINARY, "https://vet.purdue.edu/vettech/distance-learning/three-year-pathway.php", "2025-2026", [
    *each(1, "VM 10500, VM 11700, VM 13700, VM 20200"),
    *each(2, "VM 23000, VM 14001, VM 15001, VM 23500, VM 22300"),
    row(3, "VM 25001", needs="VM 15001"), row(3, "VM 23001", needs="VM 14001"), row(3, "VM 23600", needs="VM 23500"), *each(3, "VM 23901, VM 20501"),
    *each(4, "VM 14700, VM 14801, VM 23101"), row(4, "VM 20601", needs="VM 20501"), row(4, "VM 20700", needs="VM 20501"),
    row(5, "VM 23701", needs="VM 14801"), *each(5, "VM 22501, VM 21800, VM 21201"),
    *each(6, "VM 23200, VM 22900, VM 24500, VM 22701, VM 21400"),
    *each(7, "VM 23400, VM 24000, VM 22600, VM 21000"),
    *each(8, "VM 22800, VM 21300, VM 20800, VM 20900, VM 21701, VM 22400"), writing(8),
], ["A two-credit distance selective or general elective", "The on-campus and bachelor's programs, whose course lists are only in the catalog"],
    credits=61, core="none")

# --- Liberal arts ------------------------------------------------------------

L = "https://www.cla.purdue.edu/academic/3year/plans-of-study/"
LANGUAGES = "SPAN ASL FR GER JPNS ITAL CHNS ARAB HEBR KOR LATN PTGS RUSS GREK"
LEVELS = ("10100", "10200", "20100", "20200")
CLA_CORE = ["Liberal Arts Core I: courses in six different liberal arts disciplines. They can also count for your major and the university core",
            "Liberal Arts Core II: one course from the social diversity list"]


def language(only=LANGUAGES, terms=(1, 2, 4, 5)):
    """Four levels of one language. The guide needs one entry per course, so each level follows its own language's."""
    rows = []
    for level, (term, number) in enumerate(zip(terms, LEVELS), 1):
        rows.append(row(term, "|".join(f"{s} {number}" for s in only.split()), f"World language, level {'I II III IV'.split()[level - 1]}",
                        note="All four levels in the same language. If you placed higher, only the later ones are left." if level == 1 else ""))
    return rows


def area(subject, pick, term=2, first=10000, text="", name=""):
    return row(term, f"{subject} {first}-59999", name or f"{subject} courses", pick=pick,
               note=f"{text} The approved courses for each area are in the catalog. Any {subject} course counts here, so check.".strip())


def liberal(name, page, rows, languages=None):
    program(name, LIBERAL_ARTS, L + page, "2026-2027", [writing(1), *(language() if languages is None else languages), speaking(2), *rows], CLA_CORE)
    for r in languages or language():
        for o in r["group"]["options"]:
            level = LEVELS.index(o[-5:])
            GUIDES[name][o] = {"term": r["group"]["term"], "needs": [[f"{o[:-5]}{LEVELS[level - 1]}"]] if level else [], "critical": False}


liberal("Anthropology", "anthropology.html", [
    *each(1, "ANTH 20100, ANTH 20400, ANTH 20500"), row(4, "ANTH 30700"), row(7, "ANTH 41001"), area("ANTH", 7, 2)])
liberal("Communication", "communication.html", [
    row(4, "COM 21200|COM 31400", "Interpersonal or advanced presentational speaking"), row(5, "COM 30400"),
    area("COM", 11, 2, text="Three pre-communication courses, a writing course, an experiential learning course, five in your concentration and one more.")])
liberal("English", "english.html", [
    row(1, "ENGL 20200"), row(4, "ENGL 30100"),
    area("ENGL", 9, 2, 20000, "The literature concentration: one course from area B, two from D, five from E and one from F.")])
liberal("English (Global)", "english.html", [
    row(1, "ENGL 20200"), row(4, "ENGL 22700"), area("ENGL", 9, 2, 20000, "One course from area B, three from D, four from E and one from F.")])
liberal("Creative Writing", "english.html", [
    row(1, "ENGL 20500"), row(1, "ENGL 20200", "ENGL 20200 or area B", note="A course from area B also counts."),
    area("ENGL", 8, 2, 20000, "Four courses from area A and four from C.")])
liberal("Professional Writing", "english.html", [
    row(1, "ENGL 20200", "ENGL 20200 or area B", note="A course from area B also counts."),
    row(2, "ENGL 30900", "ENGL 30900 or area C", note="A course from area C also counts."),
    row(4, "ENGL 30600", "ENGL 30600 or area B", note="A course from area B also counts."),
    area("ENGL", 9, 2, 20000, "One course from area A, one from B and seven from C.")])
liberal("History", "history.html", [
    row(5, "HIST 39500"), row(5, "HIST 49500"),
    area("HIST", 9, 1, text="Two courses each from requirements A and B, one each from C and D, and three from E.")])
liberal("Philosophy", "philosophy.html", [
    row(1, "PHIL 15000", "PHIL 15000 or area A", note="Another course from area A also counts."),
    area("PHIL", 9, 2, text="One more course from area A, one each from B and C, and six from D.")])
liberal("Political Science", "political-science.html", [
    row(2, "POL 30000"), area("POL", 11, 1, text="One course from requirement A, three from C, six from D and one from E.")])
liberal("Sociology", "sociology.html", [
    row(1, "SOC 10000"), row(2, "SOC 22000"), row(4, "SOC 38200"), row(5, "SOC 38300"), row(5, "SOC 40200"),
    area("SOC", 7, 2, text="Two courses from requirement C and five from D.")])
liberal("Law and Society", "sociology.html", [
    row(1, "SOC 10000"), row(2, "SOC 32400"), row(2, "SOC 22000"), row(4, "SOC 38200"), row(4, "SOC 41900"), row(5, "SOC 38300"),
    row(5, "SOC 32800"), row(7, "SOC 40200"), area("SOC", 4, 6, text="One course from requirement D and three from E.")])
liberal("Digital Criminology", "sociology.html", [
    row(1, "SOC 10000"), row(1, "MA 16010|MA 16100|MA 16500", "Calculus I"), row(2, "MA 16020|MA 16200|MA 16600", "Calculus II", "MA 16010|MA 16100|MA 16500"),
    row(2, "CNIT 18000"), row(2, "SOC 32800"), *each(4, "CNIT 15500, PHIL 26000, PSY 12000, SOC 38200, SOC 38300, SOC 41900"),
    row(5, "CNIT 17600"), row(5, "PSY 35000", needs="PSY 12000"), *each(5, "SOC 32600, SOC 34000"), row(6, "SOC 31000"),
    *each(7, "CNIT 24200, CNIT 27000, CNIT 34400"), row(7, "CNIT 20000-59999", "CNIT elective"), row(7, "SOC 20000-59999", "SOC elective"),
    *each(8, "CNIT 42000, CNIT 42200, SOC 42600, SOC 42900")])
liberal("Studio Arts and Technology", "design-art-and-performance.html", [
    *each(1, "AD 10500, AD 11300"), *each(2, "AD 10600, AD 11900, AD 22700"), row(4, "AD 23300"), row(8, "AD 49900"),
    area("AD", 9, 4, text="One course from requirement B, three from C and five from E. There is also a portfolio assessment.")])
liberal("Art History", "design-art-and-performance.html", [
    *each(1, "AD 10500, AD 11300, AD 22600"), *each(2, "AD 10600, AD 22700"), row(4, "AD 39500"),
    area("AD", 12, 2, text="Seven courses from area C, three from D and two from E.")])
liberal("Theatre", "design-art-and-performance.html", [
    row(1, "THTR 20100"), area("THTR", 13, 2, text="Eight courses from requirement A, three from B and two from C.")])
liberal("Dance", "interdisciplinary-studies.html", [
    row(1, "THTR 20100"), row(1, "DANC 37800"), *each(2, "DANC 26000, DANC 30000"), row(7, "THTR 49701"), row(8, "THTR 47902"),
    row(1, "DANC 10000-59999|THTR 10000-59999", "Dance and theatre courses", pick=9,
        note="Four selectives from area A, three from B and two from C. The approved courses for each area are in the catalog.")])
liberal("Film and Video", "interdisciplinary-studies.html", [
    row(1, "FLM 24100"), row(1, "FLM 10000-59999|ENGL 28000-49999|COM 25000-49999", "Film and video courses", pick=11,
        note="Courses from areas B and C, which are listed in the catalog. Film courses in other subjects can count, so check.")])
liberal("French", "languages-and-cultures.html", [
    row(4, "FR 30100", needs="FR 20200"), row(5, "FR 30200", needs="FR 30100"), row(5, "FR 24100"), row(7, "FR 40100", needs="FR 30200"),
    area("FR", 6, 7, 30000, "Two 30000-level and two 40000-level electives, one linguistics and one civilization or culture course.")],
    language("FR", (1, 2, 3, 3)))
liberal("German", "languages-and-cultures.html", [
    row(4, "GER 30100", needs="GER 20200"), row(5, "GER 30200", needs="GER 30100"), row(5, "GER 24100"), row(7, "GER 34100"),
    row(7, "GER 40100", needs="GER 30200"), row(8, "GER 40200", needs="GER 40100"), row(8, "GER 34200"),
    area("GER", 4, 7, 30000, "Two electives, one linguistics and one civilization or culture course.")], language("GER", (1, 2, 3, 3)))
liberal("Spanish", "languages-and-cultures.html", [
    row(4, "SPAN 30100", needs="SPAN 20200"), row(5, "SPAN 30200", needs="SPAN 30100"), row(5, "SPAN 24100"),
    row(7, "SPAN 34100|SPAN 34200", "Literature survey"), row(7, "SPAN 40100", needs="SPAN 30200"), row(8, "SPAN 40200", needs="SPAN 40100"),
    area("SPAN", 5, 6, 30000, "Two courses from area C and three from D.")], language("SPAN", (1, 2, 3, 3)))
