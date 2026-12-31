
"""BRAIN authentication with secure local session reuse."""

import os
from http.cookiejar import MozillaCookieJar
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parents[2]
COOKIE_FILE = BASE_DIR / "state" / "brain.cookies"


class BrainAuthenticationError(Exception):
    pass


def get_base_url():
    return os.getenv(
        "BRAIN_BASE_URL",
        "https://api.worldquantbrain.com"
    ).rstrip("/")


def create_session():
    session = requests.Session()
    session.headers.update({
        "Accept": "application/json",
        "User-Agent": "BRAIN-Research-Assistant/1.0",
    })
    return session


def validate_session(session, base_url):
    try:
        response = session.get(
            f"{base_url}/authentication",
            timeout=20
        )
        return response.status_code == 200
    except requests.RequestException:
        return False


def load_saved_session():
    if not COOKIE_FILE.exists():
        return None

    session = create_session()
    jar = MozillaCookieJar(str(COOKIE_FILE))

    try:
        jar.load(
            ignore_discard=True,
            ignore_expires=False
        )
        session.cookies = jar
    except Exception:
        return None

    return session



def save_session(session):
    COOKIE_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    if not session.cookies:
        print("Warning: No session cookies were returned.")
        return

    jar = MozillaCookieJar(str(COOKIE_FILE))

    # Copy cookies individually into MozillaCookieJar.
    for cookie in session.cookies:
        jar.set_cookie(cookie)

    jar.save(
        ignore_discard=True,
        ignore_expires=False
    )

    os.chmod(COOKIE_FILE, 0o600)
    print("Authenticated session saved securely.")

def authenticate():
    base_url = get_base_url()

    # 1. Try an existing session first.
    session = load_saved_session()

    if session and validate_session(session, base_url):
        print("Existing BRAIN session is valid.")
        print("Reusing saved session. No Persona login needed.")
        return session

    print("No valid saved session. Starting authentication.")

    # 2. Start a fresh authentication.
    session = create_session()

    username = os.getenv("BRAIN_USERNAME")
    password = os.getenv("BRAIN_PASSWORD")

    if not username or not password:
        raise BrainAuthenticationError(
            "BRAIN_USERNAME or BRAIN_PASSWORD is missing."
        )

    response = session.post(
        f"{base_url}/authentication",
        auth=(username, password),
        timeout=30
    )

    # 3. Handle Persona verification when required.
    if response.status_code == 401:
        challenge = response.headers.get(
            "WWW-Authenticate", ""
        )
        location = response.headers.get("Location")

        if "persona" not in challenge.lower() or not location:
            raise BrainAuthenticationError(
                "Authentication failed. Check credentials or response."
            )

        verification_url = urljoin(response.url, location)

        if (
            urlparse(verification_url).scheme != "https"
            or urlparse(verification_url).netloc
            != urlparse(base_url).netloc
        ):
            raise BrainAuthenticationError(
                "Unexpected verification URL. Stopping safely."
            )

        print("\nPersona verification is required.")
        print("Open the verification URL in your browser:\n")
        print(verification_url)

        input(
            "\nComplete Persona verification, "
            "then press Enter here..."
        )

        response = session.post(
            verification_url,
            timeout=30
        )

    if response.status_code not in (200, 201):
        raise BrainAuthenticationError(
            f"Authentication failed: HTTP {response.status_code}"
        )

    # 4. Validate and save the new session.
    if not validate_session(session, base_url):
        raise BrainAuthenticationError(
            "Authentication succeeded, but session validation failed."
        )

    print("\nBRAIN authentication successful.")
    print("Session validation successful.")

    save_session(session)

    return session

