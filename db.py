"""MongoDB connection and indexes."""
import os
from pathlib import Path

from dotenv import load_dotenv
from pymongo import ASCENDING, TEXT, MongoClient

# .env holds MONGODB_URI, which includes a password. Git ignores it.
load_dotenv(Path(__file__).with_name(".env"))

client = MongoClient(
    os.environ.get("MONGODB_URI", "mongodb://localhost:27017"),
    serverSelectionTimeoutMS=5000,
)
db = client[os.environ.get("MONGODB_DB", "course_selector")]


def ensure_indexes():
    db.offerings.create_index([("term", ASCENDING), ("subject", ASCENDING), ("number", ASCENDING)])
    db.catalog.create_index([("subject", ASCENDING), ("number", ASCENDING)])
    # Titles carry most of the meaning; descriptions are mostly registration notes.
    db.offerings.create_index(
        [("title", TEXT), ("subjectName", TEXT), ("description", TEXT)],
        weights={"title": 10, "subjectName": 5, "description": 1},
        name="course_text",
    )
    # Finished sign-ins, old counts of wrong passwords and unused reset links delete themselves.
    db.sessions.create_index("expires", expireAfterSeconds=0)
    db.attempts.create_index("expires", expireAfterSeconds=0)
    db.resets.create_index("expires", expireAfterSeconds=0)
    # Instructor history and ratings are cached for a week, then fetched again.
    db.instructors.create_index("fetchedAt", expireAfterSeconds=7 * 24 * 3600)
    db.professors.create_index("fetchedAt", expireAfterSeconds=7 * 24 * 3600)
    db.ratings.create_index("fetchedAt", expireAfterSeconds=7 * 24 * 3600)
