"""Which courses matter most next, from the semester-by-semester tables in the degree guides.

`progression.json` was read from the same 2025-2026 PDFs as requirements.py. For each
major and course it holds the semester the guide suggests (1 is fall of year 1), the
prerequisites (one of each list is needed; ones that can be taken at the same time are
left out), and whether the guide marks it as a critical course. Other colleges' are in colleges.py.
"""
import json
from pathlib import Path

import colleges
from requirements import codes

GUIDES = json.loads(Path(__file__).with_name("progression.json").read_text(encoding="utf-8")) | colleges.GUIDES
CALCULUS = [{"MA 16100", "MA 16500", "MA 16010"}, {"MA 16200", "MA 16600", "MA 16020"}, {"MA 26100", "MA 27101"}]
LIMIT = 4  # more than this and "important" stops meaning anything


def required(result):
    """The major's firm requirements with a place in the guide: (group, codes, semester)."""
    guide = GUIDES.get(result["major"], {})
    for g in result["groups"]:
        # A long list is an elective, so no single course on it is important.
        if len(g["options"]) > 3 or any("-" in o for o in g["options"]):
            continue
        listed = [c for o in g["options"] for c in codes(o) if c in guide]
        if listed:
            yield g, listed, min(guide[c]["term"] for c in listed)


def important(result, completed, offered, spring=False):
    """{course code: why} for the requirements to take next, out of the courses offered."""
    if not result:
        return {}
    guide = GUIDES.get(result["major"], {})
    have = set(completed) - set(result["retake"])
    for level in (2, 1):  # finishing a calculus course covers the ones before it
        if have & CALCULUS[level]:
            have |= CALCULUS[level - 1]
    groups = list(required(result))
    left = [(g, listed) for g, listed, _ in groups if g["status"] in ("open", "planned")]

    def ready(code):
        return all(have & set(need) for need in guide[code]["needs"])

    def unlocks(listed):
        """How many unfinished requirements can't be taken until this one is."""
        found, look = [], [listed]
        while look:
            before = set(look.pop())
            for i, (_, later) in enumerate(left):
                if i not in found and not before & set(later) and any(before & set(n) for c in later for n in guide[c]["needs"]):
                    found.append(i)
                    look.append(later)
        return len(found)

    choices = []
    for g, listed, term in groups:
        can = [c for c in listed if c in offered and c not in have and c not in g["courses"] and ready(c)]
        if g["status"] == "open" and can:
            choices.append((term, -unlocks(listed), g, can))
    if not choices:
        return {}
    # Where the student is: the earliest semester with something to take, or later if
    # three quarters of the requirements up to a later semester are already done.
    now = min([c[0] for c in choices] + [term for g, _, term in groups if g["status"] == "planned"])
    for semester in range(now + 1, 9):
        upto = [g["status"] in ("done", "likely") for g, _, term in groups if term <= semester]
        if sum(upto) * 4 >= 3 * len(upto):
            now = semester
    if spring and now % 2:
        now += 1  # behind on a fall course, but the guide's spring ones are due too
    chosen = [c for c in choices if c[0] <= now or (c[0] == now + 1 and c[1])]
    chosen.sort(key=lambda c: c[:2])

    why = {}
    for term, waiting, g, can in chosen[:LIMIT]:
        text = f"Your degree guide has it in {'spring' if term % 2 == 0 else 'fall'} of year {(term + 1) // 2}"
        if waiting:
            text += f", and {-waiting} later requirement{'s' if waiting < -1 else ''} build{'s' if waiting == -1 else ''} on it"
        for code in can:
            others = [o for o in g["options"] if code not in codes(o)]
            why[code] = ("A critical course. " if guide[code]["critical"] else "") + text + "." + (
                f" Take this or {' or '.join(o.replace('+', ' with ') for o in others)}." if others else "")
    return why
