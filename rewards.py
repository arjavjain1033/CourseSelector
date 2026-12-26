"""Accessories for the mascot. A roll is earned by beating a number or meeting a challenge, never bought.
Accolades are accessories for one feat each, and never come up in a roll."""
import random

# How often each kind comes up, while there's still one of it to find.
ODDS = {"common": 55, "uncommon": 28, "rare": 13, "legendary": 4}
# id: (name, where it's worn, rarity). The drawings are in static/index.html, under the same ids.
ITEMS = {
    "beanie": ("Beanie", "head", "common"),
    "party": ("Party hat", "head", "common"),
    "glasses": ("Round glasses", "eyes", "common"),
    "moustache": ("Moustache", "mouth", "common"),
    "nose": ("Clown nose", "mouth", "common"),
    "bowtie": ("Bow tie", "neck", "common"),
    "scarf": ("Scarf", "neck", "common"),
    "headphones": ("Headphones", "head", "uncommon"),
    "propeller": ("Propeller cap", "head", "uncommon"),
    "chef": ("Chef hat", "head", "uncommon"),
    "patch": ("Eye patch", "eyes", "uncommon"),
    "medal": ("Medal", "neck", "uncommon"),
    "train": ("Train cap", "head", "rare"),
    "wizard": ("Wizard hat", "head", "rare"),
    "monocle": ("Monocle", "eyes", "rare"),
    "hearts": ("Heart glasses", "eyes", "rare"),
    "crown": ("Crown", "head", "legendary"),
    "halo": ("Halo", "head", "legendary"),
}

HIGH = 90  # the score that earns the laurel wreath
# id: (name, where it's worn, how it's earned, what it takes from the wins, how many of those).
# The first two aren't in the wins, so show_challenge() says when they're earned.
AWARDS = {
    "laurel": ("Laurel wreath", "head", f"Score {HIGH} or more in a semester", None, 1),
    "rosette": ("Blue ribbon", "neck", "Get the best score I can find, on your own", None, 1),
    "stars": ("Star glasses", "eyes", "Beat 80 in a semester", {"80"}, 1),
    "sunhat": ("Sun hat", "head", "Meet the Long weekends challenge", {"friday"}, 1),
    "nightcap": ("Nightcap", "head", "Meet the Sleep in challenge", {"late"}, 1),
    "bird": ("Early bird", "head", "Meet the Early finish challenge", {"early"}, 1),
    "cucumbers": ("Spa day", "eyes", "Meet the Easy life challenge", {"both"}, 1),
    "goggles": ("Racing goggles", "eyes", "Meet the Fast lane challenge, from the Graduate fast goal", {"fast"}, 1),
    "lei": ("Flower lei", "neck", "Meet the Earn your summer challenge, from the Summers off goal", {"summer"}, 1),
    "tie": ("Necktie", "neck", "Meet the Room for a job challenge, from the Limited funds goal", {"job"}, 1),
    "mask": ("Hero mask", "eyes", "Meet 5 challenges, in any semesters", {"friday", "late", "early", "both", "fast", "summer", "job"}, 5),
    "cap": ("Graduation cap", "head", "Beat a number in 4 semesters", {"70", "80"}, 4),
}


def progress(key, earned):
    """How far along an accolade is, counting numbers once a semester."""
    _, _, _, wins, most = AWARDS[key]
    found = [e.split(":") for e in earned if wins and e.partition(":")[2] in wins]
    return min(most, len({term for term, _ in found}) if key == "cap" else len(found))


def won(earned, score, first, best):
    """The accolades due, for an own score where the first week that fits gets `first` and the best one `best`.
    `score` is None if the optimizer arranged the semester."""
    due = [k for k, a in AWARDS.items() if progress(k, earned) >= a[4]]
    if score is not None:
        # Like the numbers to beat: what the first week already does is no achievement.
        due += [k for k, target in (("laurel", HIGH), ("rosette", best)) if first < target <= score]
    return due


def rolls(earned, owned):
    """How many rolls are left. There's nothing to roll for once everything is found."""
    return max(0, min(len(earned), len(ITEMS)) - len(owned))


def roll(owned, chance=random):
    """An item the student doesn't have yet, so a roll is never wasted. None if they have them all."""
    left = {}
    for key, (_, _, rarity) in ITEMS.items():
        if key not in owned:
            left.setdefault(rarity, []).append(key)
    if not left:
        return None
    kinds = list(left)
    return chance.choice(left[chance.choices(kinds, [ODDS[k] for k in kinds])[0]])


def wear(wearing, key, on=True):
    """What's worn after putting an item on, which replaces the one in its place, or taking it off."""
    place = (ITEMS | AWARDS)[key][1]
    rest = {p: k for p, k in wearing.items() if p != place}
    return rest | {place: key} if on else rest


def shown(on, earned, owned, wearing, awards):
    return {"on": on, "rolls": rolls(earned, owned), "wearing": sorted(wearing.values()),
            "items": [{"id": k, "name": name, "rarity": rarity, "owned": k in owned} for k, (name, _, rarity) in ITEMS.items()],
            "awards": [{"id": k, "name": a[0], "how": a[2], "owned": k in awards, "at": progress(k, earned), "of": a[4]} for k, a in AWARDS.items()]}
