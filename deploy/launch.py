"""Read only the bot's Heroku variables from a private JSON file."""
import json
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
keys = """TOKEN FB_TYPE FB_PROJECT_ID FB_PRIVATE_KEY_ID FB_PRIVATE_KEY
FB_CLIENT_EMAIL FB_CLIENT_ID FB_AUTH_URI FB_TOKEN_URI FB_AUTH_URL
FB_CLIENT_URL FB_UNIVERSE_DOMAIN""".split()


def filtered(data):
    result = {key: data[key] for key in keys if data.get(key)}
    if not result.get("TOKEN") or not result.get("FB_PRIVATE_KEY"):
        raise SystemExit("Missing TOKEN or FB_PRIVATE_KEY")
    return result


if __name__ == "__main__":
    if sys.argv[1:] == ["filter"]:
        json.dump(filtered(json.load(sys.stdin)), sys.stdout)
    else:
        os.environ.update(filtered(json.loads((root / ".env").read_text())))
        if sys.argv[1:] == ["check"]:
            import main
            if not main.reminders_ref.document("day_before").get().exists:
                raise SystemExit("Missing reminders/day_before")
            print("Firestore read succeeded")
        else:
            os.execv(sys.executable, [sys.executable, "-u", str(root / "main.py")])
