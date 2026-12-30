"""The plan as an Excel workbook: an overview, every course, every class time, and a sheet for each week."""
import io
from datetime import date, time

import xlsxwriter

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
FILLS = ("#76C3FF", "#E5B64A", "#6ED797", "#FF9A91", "#D8A4FF", "#0CD7E0", "#B3CA60", "#FE98CA")  # the site's course colors
CREDIT = "AP or transfer credit"
STEP = 5  # minutes in one row of a week
EARLIER = "Earlier credit"


def clock(minutes):
    return f"{minutes // 60 % 12 or 12}:{minutes % 60:02} {'AM' if minutes < 720 else 'PM'}"


def course_rows(semester, ideas):
    """(name, title, credits, status, required) for each course in a semester."""
    kept = "Taken" if semester["past"] else "In your plan"
    listed = [(c, "Taken") for c in semester["done"]] + [(c, kept) for c in semester["chosen"]]
    listed += [(c, "Suggested" if c["code"] else "You choose") for c in semester["suggested"]] if ideas else []
    for c, status in listed:
        name = " or ".join([c["code"], *(c.get("or") or [])]) if c["code"] else "Open place"
        title = c["title"] + (f" (for {c['pick']})" if c.get("pick") else "")
        if not c["code"] and c.get("idea"):
            title += f" (such as {' '.join(filter(None, [c['idea'], c.get('ideaTitle')]))})"
        yield name, title, c["credits"], status, bool(c.get("required"))


def meetings_of(found, ideas):
    """(course, section, meeting, suggested, course's place in the list), in the week's order."""
    courses = [(c, False) for c in found["courses"]] + ([(c, True) for c in found["suggested"]] if ideas else [])
    rows = [(c, s, m, idea, n) for n, (c, idea) in enumerate(courses) for s in c["sections"] for m in s["meetings"]]
    return sorted(rows, key=lambda r: (not timed(r[2]), min(r[2]["days"], default=9), r[2]["start"] or 0, r[0]["code"]))


def timed(meeting):
    return meeting["start"] is not None and bool(meeting["days"])


def note_for(semester, found, ideas):
    """What the student should know about a semester's times."""
    if not found:
        return ""
    if found["problem"]:
        return f"No schedule yet. {found['problem']}"
    if not found["source"]:
        return "" if semester["past"] else f"No schedule yet, because there are no classes to show for {semester['name']}."
    notes = []
    if found["estimate"] and any(c["sections"] for c in found["courses"] + (found["suggested"] if ideas else [])):
        notes.append(f"Purdue hasn't published {semester['name']} yet. Times are from {found['source']} and will change.")
    for offered, text in ((True, "Suggested, but doesn't fit around the other classes"), (False, "Suggested, but no class is listed to schedule")):
        codes = [c["code"] for c in found["left"] if c["offered"] == offered] if ideas else []
        if codes:
            notes.append(f"{text}: {', '.join(codes)}.")
    return " ".join(notes)


def build(plan, found, major, ideas=True, earlier=True):
    """The .xlsx file's bytes. `plan` is /api/years with only the semesters asked for, `found` is /api/export."""
    out = io.BytesIO()
    # Titles come from students and transcripts, so nothing in them may turn into a formula or a link.
    book = xlsxwriter.Workbook(out, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False, "strings_to_numbers": False})
    book.set_properties({"title": "Degree plan", "comments": "Made with Plan My Course"})
    book.formats[0].set_font_name("Arial")
    book.formats[0].set_font_size(10)
    style = lambda **more: book.add_format({"font_name": "Arial", "font_size": 10, "valign": "top"} | more)
    plain, wrap, bold = style(), style(text_wrap=True), style(bold=True)
    spaced, spaced_wrap = style(indent=1), style(indent=1, text_wrap=True)  # text that follows a number
    title, small = style(bold=True, font_size=16), style(font_color="#454E5A")
    head = style(bold=True, bg_color="#F4C534", font_color="#141A22", bottom=1, valign="vcenter")
    head_right = style(bold=True, bg_color="#F4C534", font_color="#141A22", bottom=1, valign="vcenter", align="right")
    head_spaced = style(bold=True, bg_color="#F4C534", font_color="#141A22", bottom=1, valign="vcenter", indent=1)
    number, total, total_text = style(align="right"), style(bold=True, top=1, align="right"), style(bold=True, top=1)
    hour, day_of = style(num_format="h:mm AM/PM", align="left"), style(num_format="mmm d, yyyy", align="left")
    link = style(font_color="#0A5FAE", underline=1)

    def sheet(name, heading, widths, wide=True):
        s = book.add_worksheet(name)
        s.hide_gridlines(2)
        if wide:
            s.set_landscape()
        s.fit_to_pages(1, 0)
        s.set_margins(.5, .5, .6, .6)
        s.set_footer("&L&A&RPage &P of &N")
        for i, w in enumerate(widths):
            s.set_column(i, i, w)
        s.set_row(0, 24)
        s.write_string(0, 0, heading, title)
        return s

    def tall(s, r, *texts):
        """Room for the longest (text, letters to a line)."""
        s.set_row(r, 15 * max(-(-len(text) // letters) for text, letters in (("x", 1), *texts)))

    def table(s, name, top, heads, rows, wrapped):
        looks = {"Course": bold, "Status": spaced if "Credits" in heads else plain} | dict.fromkeys(wrapped, wrap)
        header = {"Credits": head_right, "Status": head_spaced if "Credits" in heads else head}
        s.add_table(top, 0, top + max(len(rows), 1), len(heads) - 1, {
            "name": name, "style": "Table Style Light 1", "columns": [{"header": h, "header_format": header.get(h, head)} for h in heads]})
        s.set_row(top, 20)
        s.freeze_panes(top + 1, 0)
        s.repeat_rows(top)
        for r, row in enumerate(rows, top + 1):
            tall(s, r, *((str(row[heads.index(h)] or ""), letters) for h, letters in wrapped.items() if h in heads))
            for c, value in enumerate(row):
                if value is None or value == "":
                    continue
                if isinstance(value, time):
                    s.write_datetime(r, c, value, hour)
                elif isinstance(value, date):
                    s.write_datetime(r, c, value, day_of)
                elif isinstance(value, (int, float)):
                    s.write_number(r, c, value, number)
                else:
                    s.write_string(r, c, value, looks.get(heads[c], plain))

    semesters = plan["semesters"]
    courses = [(s["name"], *row) for s in semesters for row in course_rows(s, ideas)]
    before = []
    if earlier:
        before = [(EARLIER, c["code"], c["title"], c["credits"], CREDIT if c["code"] in plan["credit"] else "Taken", False) for c in plan["earlier"]]
        before += [(EARLIER, c["code"], c["title"], c["credits"], CREDIT, False) for c in plan["otherCredits"]]
    courses = before + courses
    weeks = {s["term"]: meetings_of(found[s["term"]], ideas) for s in semesters if s["term"] in found}
    drawn = {s["name"] for s in semesters if any(on_grid(m) for _, _, m, _, _ in weeks.get(s["term"], []))}

    # Overview: the credits are formulas, so they follow changes on the Courses sheet.
    kinds = [("Taken", ("Taken", CREDIT)), ("In your plan", ("In your plan",))] + ([("Suggested", ("Suggested", "You choose"))] if ideas else [])
    heads = ["Semester", "Year", "Courses", *(k for k, _ in kinds), "Total credits", "Notes"]
    first = sheet("Overview", "Degree plan", [18, 7, 10, *(13 for _ in kinds), 14, 84])
    first.write_string(1, 0, f"{major or 'Major not chosen'}. Made with Plan My Course on {date.today():%B} {date.today().day}, {date.today().year}.", small)
    first.write_string(2, 0, "This isn't an official Purdue record. Check your plan with your advisor. Credits add up from the Courses sheet.", small)
    top = 4
    for c, h in enumerate(heads):
        first.write_string(top, c, h, head if h == "Semester" else head_spaced if h == "Notes" else head_right)
    first.set_row(top, 20)
    first.freeze_panes(top + 1, 1)
    lines = ([(EARLIER, None, "")] if before else []) + [(s["name"], s["year"], note_for(s, found.get(s["term"]), ideas)) for s in semesters]
    sums, end = [0] * (len(kinds) + 2), top + len(lines)
    for r, (name, year, note) in enumerate(lines, top + 1):
        mine = [c for c in courses if c[0] == name]
        if name in drawn:
            first.write_url(r, 0, f"internal:'{name}'!A1", link, name, f"See the week of {name}")
        else:
            first.write_string(r, 0, name, bold)
        if year:
            first.write_number(r, 1, year, number)
        values = [len(mine), *(sum(c[3] or 0 for c in mine if c[4] in statuses) for _, statuses in kinds), sum(c[3] or 0 for c in mine)]
        first.write_formula(r, 2, f"=COUNTIF(Courses!$A:$A,$A{r + 1})", number, values[0])
        for c, (_, statuses) in enumerate(kinds, 3):
            first.write_formula(r, c, "=" + "+".join(f'SUMIFS(Courses!$D:$D,Courses!$A:$A,$A{r + 1},Courses!$E:$E,"{s}")' for s in statuses), number, values[c - 2])
        letters = [xlsxwriter.utility.xl_col_to_name(c) for c in (3, 2 + len(kinds))]
        first.write_formula(r, 3 + len(kinds), f"=SUM({letters[0]}{r + 1}:{letters[1]}{r + 1})", number, values[-1])
        first.write_string(r, len(heads) - 1, note, spaced_wrap)
        tall(first, r, (note, 86))
        sums = [a + b for a, b in zip(sums, values)]
    first.write_string(end + 1, 0, "Total", total_text)
    first.write_blank(end + 1, 1, None, total_text)
    for c, value in enumerate(sums, 2):
        letter = xlsxwriter.utility.xl_col_to_name(c)
        first.write_formula(end + 1, c, f"=SUM({letter}{top + 2}:{letter}{end + 1})", total, value)
    first.write_blank(end + 1, len(heads) - 1, None, total_text)

    s = sheet("Courses", "Courses", [16, 24, 78, 10, 24, 12])
    table(s, "CourseList", 2, ["Semester", "Course", "Title", "Credits", "Status", "Required"],
          [(a, b, c, d or "Varies", e, "Yes" if f else "") for a, b, c, d, e, f in courses], {"Title": 80})

    times = []
    for sem in semesters:
        there = found.get(sem["term"])
        for c, x, m, idea, _ in weeks.get(sem["term"], []):
            guess, on = there["estimate"], timed(m)
            dates = [date.fromisoformat(m[k]) if m.get(k) and not guess else None for k in ("from", "to")]
            times.append((sem["name"], c["code"], x["type"], ", ".join(DAYS[d][:3] for d in m["days"]) if on else "Not set",
                          time(*divmod(m["start"], 60)) if on else None, time(*divmod(m["end"], 60)) if on else None, m["room"] or "Not listed",
                          "" if guess else ", ".join(m["instructors"]), "" if guess else str(x["crn"]), *dates,
                          "Suggested" if idea else "In your plan", f"Estimated from {there['source']}" if guess else "Published"))
    if times:
        columns = [("Semester", 14), ("Course", 13), ("Class", 27), ("Days", 20), ("Start", 11), ("End", 11), ("Room", 24), ("Professor", 26),
                   ("CRN", 9), ("First day", 14), ("Last day", 14), ("Status", 14), ("Times", 28)]
        # Purdue doesn't always list professors, and next year's classes have no CRNs yet.
        kept = [i for i, (h, _) in enumerate(columns) if h not in ("Professor", "CRN", "First day", "Last day") or any(row[i] for row in times)]
        s = sheet("Class times", "Class times", [columns[i][1] for i in kept])
        table(s, "ClassTimes", 2, [columns[i][0] for i in kept], [[row[i] for i in kept] for row in times], {"Room": 24, "Professor": 26})

    for sem in semesters:
        if sem["name"] in drawn:
            week_sheet(book, sheet, style, sem, found[sem["term"]], weeks[sem["term"]], head, small)
    book.close()
    return out.getvalue()


def on_grid(meeting):
    """One-day meetings, such as an evening exam, aren't part of a usual week."""
    return timed(meeting) and meeting["end"] > meeting["start"] and not (meeting.get("from") and meeting["from"] == meeting["to"])


def week_sheet(book, sheet, style, semester, found, meetings, head, small):
    """The week as merged cells, five minutes to a row."""
    blocks = [{"day": d, "from": m["start"] // STEP, "to": -(-m["end"] // STEP), "course": c, "section": x, "meeting": m, "idea": idea, "n": n}
              for c, x, m, idea, n in meetings if on_grid(m) for d in m["days"]]
    start, stop = min(540, *(b["from"] * STEP for b in blocks)) // 60, -(-max(1020, *(b["to"] * STEP for b in blocks)) // 60)
    days = max(5, *(b["day"] + 1 for b in blocks))
    lanes = [[] for _ in range(days)]  # when each side-by-side column of a day is free again
    for b in sorted(blocks, key=lambda b: (b["from"], b["to"])):
        ends = lanes[b["day"]]
        b["lane"] = next((i for i, end in enumerate(ends) if end <= b["from"]), len(ends))
        ends[b["lane"]:b["lane"] + 1] = [b["to"]]
    left, widths = [], [9]
    for ends in lanes:
        left.append(len(widths))
        widths += [max(22 / max(len(ends), 1), 12)] * max(len(ends), 1)
    s = sheet(semester["name"], semester["name"], widths)
    s.fit_to_pages(1, 1)
    says = f"Purdue hasn't published {semester['name']} yet. These times are from {found['source']} and will change. " if found["estimate"] else ""
    says += "Dashed classes are suggestions. " if any(b["idea"] for b in blocks) else ""
    s.write_string(1, 0, says + "The Class times sheet lists the same times in a table.", small)
    top, last = 4, len(widths) - 1
    s.write_blank(3, 0, None, head)
    for d in range(days):
        right = left[d + 1] - 1 if d + 1 < days else last
        s.write_string(3, left[d], DAYS[d], head) if right == left[d] else s.merge_range(3, left[d], 3, right, DAYS[d], head)
    s.set_row(3, 20)
    s.freeze_panes(4, 1)
    line = {(a, b): style(**({"top": 1, "top_color": "#C3CAD3"} if a else {}), **({"left": 1, "left_color": "#C3CAD3"} if b else {})) for a in (0, 1) for b in (0, 1)}
    label = style(font_size=9, font_color="#454E5A", top=1, top_color="#C3CAD3")
    for b in blocks:
        alone = not any(o is not b and o["day"] == b["day"] and o["from"] < b["to"] and b["from"] < o["to"] for o in blocks)
        b["left"] = left[b["day"]] + (0 if alone else b["lane"])
        b["right"] = left[b["day"]] + len(lanes[b["day"]]) - 1 if alone else b["left"]
        b["top"] = top + b["from"] - start * 60 // STEP
        b["bottom"] = max(b["top"] + b["to"] - b["from"] - 1, b["top"] + 1)
    # A line on a cell's left would hide the dashes of the suggestion beside it.
    beside = {(r, b["right"] + 1) for b in blocks if b["idea"] for r in range(b["top"], b["bottom"] + 1)}
    for r in range(top, top + (stop - start) * 60 // STEP):
        s.set_row(r, 4.8)
        for c in range(1, last + 1):
            s.write_blank(r, c, None, line[(r - top) % (60 // STEP) == 0, c in left and (r, c) not in beside])
    for h in range(start, stop):
        r = top + (h - start) * 60 // STEP
        s.merge_range(r, 0, r + 60 // STEP - 1, 0, f"{h % 12 or 12} {'AM' if h < 12 else 'PM'}", label)
    looks = {}
    for b in blocks:
        key = (b["n"], b["idea"])
        if key not in looks:
            fill = FILLS[b["n"] % len(FILLS)]
            looks[key] = style(font_size=9, text_wrap=True, font_color="#141A22", border=3 if b["idea"] else 1, border_color="#454E5A" if b["idea"] else fill,
                               bg_color="#FFFFFF" if b["idea"] else fill)
        m = b["meeting"]
        text = "\n".join(filter(None, [b["course"]["code"], f"{clock(m['start'])} {b['section']['type']}", m["room"]]))
        s.merge_range(b["top"], b["left"], b["bottom"], b["right"], text, looks[key])
