"""Usernames, emails, passwords and who is signed in.

New accounts have a username and an email, and can sign in with either. The oldest ones have their username
as their id and maybe no email, and the ones made after those have an email and no username.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

from db import db

STAY = timedelta(days=30)
MAX_TRIES = 10  # wrong passwords for one account before it has to wait
WAIT = timedelta(minutes=15)
RESET_LASTS = timedelta(minutes=30)
RESET_WAIT = timedelta(hours=1)
MAX_RESETS = 3  # emails to one account in that time
MAX_RESETS_TOGETHER = 60  # and to everyone, so the site's mailbox isn't blocked for sending too much
# Only characters that can't add a second address or line to a message.
EMAIL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)+")
NOBODY = generate_password_hash(secrets.token_hex())
# At least 3 characters, so nobody can take "me", the profile from before there were accounts.
USERNAME = re.compile(r"[a-z0-9_]{3,20}")


class Refused(Exception):
    """The message is shown to the student."""
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc)


def clean(name):
    return name.strip().lower()


def clean_email(email):
    email = clean(email)
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise Refused("Enter a full email address, like name@example.com.", 400)
    return email


def check_length(password):
    if not 8 <= len(password) <= 128:
        raise Refused("Passwords need 8 to 128 characters.", 400)


def clean_username(username):
    username = clean(username)
    if not USERNAME.fullmatch(username):
        raise Refused("Usernames are 3 to 20 letters, numbers or underscores.", 400)
    return username


def one_account_each():
    for name in ("email", "username"):
        db.users.create_index(name, unique=True, partialFilterExpression={name: {"$type": "string"}})


def sign_up(username, email, password):
    """Create an account and return its id."""
    username, email = clean_username(username), clean_email(email)
    check_length(password)
    one_account_each()
    taken = Refused("That username is taken. Try another one.", 409)
    if db.users.find_one({"_id": username}, {"_id": 1}):  # an older account's
        raise taken
    user = f"user-{secrets.token_hex(12)}"  # the hyphen keeps it apart from the usernames older accounts have as ids
    try:
        db.users.insert_one({"_id": user, "username": username, "email": email, "password": generate_password_hash(password), "createdAt": now()})
    except DuplicateKeyError as e:
        if "username" in (e.details or {}).get("keyPattern", {}):
            raise taken from None
        raise Refused("There's already an account with that email. Sign in, or reset the password.", 409) from None
    return user


def find(name):
    """The account with this email or username."""
    name = clean(name)
    if EMAIL.fullmatch(name):
        return db.users.find_one({"email": name})
    return db.users.find_one({"$or": [{"_id": name}, {"username": name}]}) if USERNAME.fullmatch(name) else None


def count(key, wait):
    """How many times this has happened since the count last ran out, including now."""
    db.attempts.delete_one({"_id": key, "expires": {"$lte": now()}})
    return db.attempts.find_one_and_update(
        {"_id": key}, {"$inc": {"count": 1}, "$setOnInsert": {"expires": now() + wait}},
        upsert=True, return_document=ReturnDocument.AFTER,
    )["count"]


def check_password(name, password):
    """Return the account's id if the password is right."""
    wrong = Refused("Wrong username, email or password.", 401)
    if len(name) > 254 or len(password) > 128:
        raise wrong
    user = find(name)
    key = user["_id"] if user else clean(name)
    # Counted before checking, so many guesses at once can't slip past the limit.
    if count(key, WAIT) > MAX_TRIES:
        raise Refused("Too many tries. Wait 15 minutes, then try again.", 429)
    # Checked even without an account, so the time it takes doesn't tell which emails have one.
    if not check_password_hash(user["password"] if user else NOBODY, password) or not user:
        raise wrong
    db.attempts.delete_one({"_id": key})
    return key


def names(user):
    """(email or None, username or None)."""
    found = db.users.find_one({"_id": user}, {"email": 1, "username": 1}) or {}
    return found.get("email"), found.get("username") or (user if USERNAME.fullmatch(user) else None)


def visitor(user):
    """A random id for usage statistics, which says nothing about whose account it is."""
    db.users.update_one({"_id": user, "visitor": {"$exists": False}}, {"$set": {"visitor": secrets.token_hex(12)}})
    return (db.users.find_one({"_id": user}, {"visitor": 1}) or {}).get("visitor")


def set_email(user, email, password):
    """Add or change the email of a signed-in account."""
    email = clean_email(email)
    try:
        check_password(names(user)[0] or user, password)
    except Refused as e:  # still signed in, so not a 401
        raise Refused("That isn't your current password.", 403) if e.status == 401 else e
    one_account_each()
    try:
        db.users.update_one({"_id": user}, {"$set": {"email": email}})
    except DuplicateKeyError:
        raise Refused("Another account already uses that email.", 409) from None
    db.resets.delete_many({"user": user})  # links sent to the old address stop working


def start_reset(email):
    """(address, secret for the link), or None if there's nobody to send it to or they've had enough."""
    user = db.users.find_one({"email": clean_email(email)})
    if not user or count(f"reset {user['_id']}", RESET_WAIT) > MAX_RESETS:
        return None
    if count("reset everyone", RESET_WAIT) > MAX_RESETS_TOGETHER:
        raise Refused("Too many reset emails right now. Try again in an hour.", 429)
    token = secrets.token_urlsafe(32)
    db.resets.insert_one({"_id": session_id(token), "user": user["_id"], "expires": now() + RESET_LASTS})
    return user["email"], token


def finish_reset(token, password):
    """Set a new password with the secret from an email, and return the account's id."""
    check_length(password)  # first, so a password that's too short doesn't use up the link
    reset = db.resets.find_one_and_delete({"_id": session_id(token), "expires": {"$gt": now()}})
    if not reset:
        raise Refused("This link has expired or was already used. Ask for a new one.", 400)
    user = reset["user"]
    db.users.update_one({"_id": user}, {"$set": {"password": generate_password_hash(password)}})
    # Whoever else was signed in, or had a link, no longer is or does.
    db.sessions.delete_many({"user": user})
    db.resets.delete_many({"user": user})
    db.attempts.delete_one({"_id": user})
    return user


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
