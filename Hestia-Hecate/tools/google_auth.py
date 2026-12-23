"""Google OAuth helper — runs on the HOST (Windows) to obtain a refresh token.

Opens your browser automatically, handles the redirect locally, and persists the
result to ``data/google_token.json`` (volume-mounted, survives Docker restarts).

Requirements (host only, one-time):
    pip install google-auth-oauthlib google-api-python-client

The OAuth client in Google Cloud Console must be of type **Desktop app**
(loopback redirect on a random localhost port is allowed only for that type).

Usage:
    python tools/google_auth.py            # Windows: double-click google-oauth.bat
    python tools/google_auth.py --force    # ignore existing token, re-consent

Alternative without host Python: ask Hestia "link Google Calendar" in
Telegram (Hecate runs the same flow server-side).
"""
import json
import os
import sys
from pathlib import Path

# -- project root detection ------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]  # Hestia-Hecate/
DATA_DIR = ROOT / "data"
ENV_FILE = ROOT / "app" / ".env"
TOKEN_FILE = DATA_DIR / "google_token.json"

SCOPES = ["https://www.googleapis.com/auth/calendar"]


def _load_env_vars(env_path: Path) -> dict:
    """Read KEY=VALUE pairs from a .env file (simple parser, no dotenv dep)."""
    env = {}
    if not env_path.exists():
        return env
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            env[key] = value
    return env


def main():
    force = "--force" in sys.argv

    # 1) Load client_id / client_secret from .env (process env wins)
    env = _load_env_vars(ENV_FILE)
    client_id = os.getenv("HECATE_KEY_GOOGLE_CLIENT_ID", "").strip() or env.get("HECATE_KEY_GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.getenv("HECATE_KEY_GOOGLE_CLIENT_SECRET", "").strip() or env.get("HECATE_KEY_GOOGLE_CLIENT_SECRET", "").strip()

    if not client_id or not client_secret:
        print("ERROR: HECATE_KEY_GOOGLE_CLIENT_ID and HECATE_KEY_GOOGLE_CLIENT_SECRET must be set in:")
        print(f"       {ENV_FILE}")
        sys.exit(1)

    # 2) Check for an existing valid token (skip flow if still good)
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request

    creds = None
    if TOKEN_FILE.exists() and not force:
        try:
            stored = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))      # without the client secret, which stays in .env
            creds = Credentials.from_authorized_user_info(
                {**stored, "client_id": client_id, "client_secret": client_secret}, SCOPES)
        except Exception:
            pass

    if creds and creds.valid:
        print("Existing token is still valid — no re-auth needed (use --force to redo).")
        _print_summary(creds)
        _notify_hecate()
        return

    if creds and creds.expired and creds.refresh_token:
        print("Existing token expired — refreshing...")
        try:
            creds.refresh(Request())
            _persist(creds)
            print("Token refreshed successfully.")
            _print_summary(creds)
            _notify_hecate()
            return
        except Exception as exc:
            print(f"Refresh failed ({exc}) — starting full OAuth flow...\n")

    # 3) Full OAuth flow (opens browser automatically)
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_config = {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            # Loopback only: the OOB redirect was blocked by Google in 2023.
            "redirect_uris": ["http://localhost"],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }

    flow = InstalledAppFlow.from_client_config(
        client_config, SCOPES)

    print("Opening browser for Google authorization...")
    print("If the browser doesn't open, check the console for a URL.\n")

    creds = flow.run_local_server(
        port=0,
        authorization_prompt_message="",
        success_message="Authorization complete! You may close this tab.",
        open_browser=True,
        access_type="offline",
        prompt="consent",  # without this Google omits refresh_token on re-consent
    )
    if not creds.refresh_token:
        print("ERROR: Google returned no refresh_token. Remove the app at")
        print("       https://myaccount.google.com/permissions and run again with --force.")
        sys.exit(1)

    _persist(creds)
    print("Token saved.")
    _print_summary(creds)
    _notify_hecate()


def _persist(creds):
    """Write token to the volume-mounted data/ directory."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    token_data = {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": getattr(creds, "token_uri",
                              "https://oauth2.googleapis.com/token"),
        "client_id": creds.client_id,
        "scopes": list(creds.scopes or SCOPES),
        "expiry": (creds.expiry.isoformat() + "Z") if getattr(creds, "expiry", None) else None,
    }
    TOKEN_FILE.write_text(json.dumps(token_data, indent=2), encoding="utf-8")
    print(f"\nToken persisted to: {TOKEN_FILE}")


def _notify_hecate():
    """Ask a running Hecate to reload the token (no container restart needed)."""
    import urllib.request

    url = os.getenv("HECATE_URL", "http://localhost:19003").rstrip("/") + "/api/gateway/auth/refresh/google"
    try:
        req = urllib.request.Request(url, method="POST", data=b"")
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read() or b"{}")
        state = "ACTIVE" if body.get("refreshed") else f"not active: {body}"
        print(f"\n  Hecate reloaded the token -> Google provider {state}")
    except Exception as exc:
        print(f"\n  Hecate not reachable at {url} ({exc}).")
        print("  It will pick up the token on next start.")


def _print_summary(creds):
    print(f"  access_token:  {(creds.token or '')[:30]}...")
    print(f"  expiry:        {getattr(creds, 'expiry', '?')}")
    print("\n  The token is saved in data/google_token.json: nothing to copy into .env.")


if __name__ == "__main__":
    main()
