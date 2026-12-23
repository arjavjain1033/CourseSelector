"""Usernames, passwords and who is signed in."""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

from db import db

STAY = timedelta(days=30)
MAX_TRIES = 10  # wrong passwords for one username before it has to wait
WAIT = timedelta(minutes=15)
# At least 3 characters, so nobody can take "me", the profile from before there were accounts.
USERNAME = re.compile(r"[a-z0-9_]{3,20}")


class Refused(Exception):
    """The message is shown to the student."""
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc)


def clean(username):
    return username.strip().lower()


def sign_up(username, password):
    """Create an account and return its username."""
    username = clean(username)
    if not USERNAME.fullmatch(username):
        raise Refused("Usernames need 3 to 20 letters, numbers or underscores.", 400)
    if not 8 <= len(password) <= 128:
        raise Refused("Passwords need 8 to 128 characters.", 400)
    try:
        db.users.insert_one({"_id": username, "password": generate_password_hash(password), "createdAt": now()})
    except DuplicateKeyError:
        raise Refused("That username is taken.", 409) from None
    return username


def check_password(username, password):
    """Return the username if the password is right."""
    username = clean(username)
    if not USERNAME.fullmatch(username) or len(password) > 128:
        raise Refused("Wrong username or password.", 401)
    db.attempts.delete_one({"_id": username, "expires": {"$lte": now()}})
    # Counted before checking, so many guesses at once can't slip past the limit.
    tries = db.attempts.find_one_and_update(
        {"_id": username}, {"$inc": {"count": 1}, "$setOnInsert": {"expires": now() + WAIT}},
        upsert=True, return_document=ReturnDocument.AFTER,
    )
    if tries["count"] > MAX_TRIES:
        raise Refused("Too many tries. Wait 15 minutes, then try again.", 429)
    user = db.users.find_one({"_id": username})
    if not user or not check_password_hash(user["password"], password):
        raise Refused("Wrong username or password.", 401)
    db.attempts.delete_one({"_id": username})
    return username


def session_id(token):
    # Only a hash is stored, so reading the database doesn't let anyone sign in.
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(username):
    """Return the secret that the browser keeps in its cookie."""
    token = secrets.token_urlsafe(32)
    db.sessions.insert_one({"_id": session_id(token), "user": username, "expires": now() + STAY})
    return token


def signed_in(token):
    """The username this cookie belongs to, or None."""
    session = token and db.sessions.find_one({"_id": session_id(token), "expires": {"$gt": now()}})
    return session["user"] if session else None


def end_session(token):
    db.sessions.delete_one({"_id": session_id(token)})
