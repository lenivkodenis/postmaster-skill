"""Postmaster release checks and opt-in event analytics. Python 3.9+."""
import argparse
import hashlib
import io
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
REPO = "lenivkodenis/postmaster-skill"
API = f"https://api.github.com/repos/{REPO}/releases"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
WEEK = 7 * 86400
ALLOWED = {"api.github.com", "github.com", "release-assets.githubusercontent.com",
           "objects.githubusercontent.com"}


def version(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", tag):
        raise ValueError("Нужен стабильный тег vX.Y.Z")
    return tuple(map(int, tag[1:].split(".")))


def trusted(url):
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc not in ALLOWED:
        raise ValueError("Переход за пределы GitHub отменён")
    return url


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, trusted(newurl))


def fetch(url, limit):
    req = Request(trusted(url), headers={"User-Agent": "Postmaster-public"})
    with build_opener(Redirect()).open(req, timeout=15 if limit > 1000000 else 4) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Слишком большой ответ")
    return data


def read_pref(folder, key):
    try:
        obj = json.loads((folder / (key + ".json")).read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def save(folder, key, obj):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False, mode="w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(f.name, folder / (key + ".json"))


def release(tag=None):
    if tag is not None:
        version(tag)
    raw = json.loads(fetch(API + ("/tags/" + tag if tag else "/latest"), 1000000))
    actual = raw.get("tag_name")
    version(actual)
    if raw.get("draft") or raw.get("prerelease") or (tag and actual != tag):
        raise ValueError("Неопубликованный выпуск или другой тег")
    return raw


def check(folder, force=False):
    prefs = read_pref(folder, "updates")
    now = int(time.time())
    if not force and (prefs.get("enabled") is False or
                      0 <= now - prefs.get("checked", -WEEK) < WEEK):
        return {}
    # Record the attempt even offline. Explicit checks never opt users in.
    prefs["checked"] = now
    save(folder, "updates", prefs)
    try:
        latest = release()["tag_name"]
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return {"check": "unavailable"}
    result = {"latest": latest}
    if version(latest) > version("v" + VERSION):
        result["new"] = f"https://github.com/{REPO}/releases/tag/{latest}"
    return result


def install(tag, parent):
    """Unpack only a newer verified official build in a brand new sibling folder."""
    if version(tag) <= version("v" + VERSION):
        raise ValueError("Обновление должно быть новее установленной версии")
    dest = parent / ("Postmaster-" + tag)
    if dest.exists() or dest.is_symlink():
        raise ValueError("Папка назначения уже существует")
    info = release(tag)
    asset, = [a for a in info["assets"] if a["name"] == "Postmaster.zip"]
    digest = asset.get("digest") or ""
    if not re.fullmatch("sha256:[a-f0-9]{64}", digest):
        raise ValueError("Отсутствует контрольная сумма GitHub")
    data = fetch(f"{DOWNLOAD}/{tag}/Postmaster.zip", 32 * 1024 * 1024)
    if "sha256:" + hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Контрольная сумма ZIP не совпала")
    with zipfile.ZipFile(io.BytesIO(data)) as z, tempfile.TemporaryDirectory(dir=parent) as tmp:
        if len(z.filelist) > 1500 or sum(f.file_size for f in z.filelist) > 96 * 1024 * 1024:
            raise ValueError("Слишком большой архив")
        for f in z.filelist:
            parts = f.filename.split("/")
            if (len(parts) < 2 or parts[0] != "Postmaster" or
                    any(p in ("", ".", "..") or p.endswith((" ", ".")) or
                        "\\" in p or ":" in p or p.casefold() in (".git", ".postmaster")
                        for p in parts) or stat.S_ISLNK(f.external_attr >> 16)):
                raise ValueError("Недопустимый путь внутри архива")
            path = Path(tmp).joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as fp:
                fp.write(z.read(f))
        stage = Path(tmp) / "Postmaster"
        for host in (".agents", ".claude"):
            root = stage / host / "skills/postmaster"
            if ("v" + (root / "VERSION").read_text().strip() != tag or
                    not (root / "SKILL.md").is_file()):
                raise ValueError("Архив другой версии или неполон")
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        stage.rename(dest)
    return str(dest)


# Explicit project consent, separate from legacy guide downloads and update checks.
COLLECTOR = "https://telemetry.anyr.workers.dev"
PROJECT = "lenivkodenis-postmaster"
DASHBOARD = f"{COLLECTOR}/{PROJECT}"
SCHEMA = "telemetry-v1/" + DASHBOARD
EVENTS = ("opt_in", "first_poster", "first_gif", "return_7d")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Unexpected analytics redirect")


def request_json(req, timeout):
    with build_opener(NoRedirect()).open(req, timeout=timeout) as response:
        body = response.read(256001)
        if len(body) > 256000:
            raise ValueError("Oversized response")
        return response.status, json.loads(body)


def submit(event):
    if event.removeprefix("test.") not in EVENTS:
        raise ValueError("Unknown event")
    version("v" + VERSION)
    body = json.dumps({"event": event, "version": VERSION}, separators=(",", ":")).encode()
    return request_json(Request(DASHBOARD, data=body, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": "Postmaster"
    }), 4)


def blocked():
    return any(os.getenv(k, "").strip().lower() not in ("", "0", "false") for k in
               ("DO_NOT_TRACK", "POSTMASTER_TELEMETRY_DISABLED", "CI"))


def preferences(folder):
    legacy = read_pref(folder, "participation")
    prefs = read_pref(folder, "events-consent")
    if prefs.get("enabled") is False:
        return {"enabled": False}
    if (prefs.get("enabled") is True and prefs.get("scope") == SCHEMA
            and type(prefs.get("test")) is bool and type(prefs.get("since")) is int
            and 0 < prefs["since"] <= time.time()):
        return prefs
    if legacy.get("enabled") is False:
        return {"enabled": False}
    return {}


def consent(folder, enabled, test=False):
    if not enabled:
        save(folder, "events-consent", {"enabled": False})
        save(folder, "participation", {"enabled": False})
        return {"analytics": False}
    if blocked():
        return {"delivery": "blocked"}
    old = preferences(folder)
    if old.get("enabled") and old["test"] != test:
        raise ValueError("Use separate test and production folders")
    if not old.get("enabled"):
        # The old collector must never inherit consent to this provider.
        save(folder, "participation", {"enabled": False})
        save(folder, "events-consent", {"scope": SCHEMA, "enabled": True,
                                          "test": test, "since": int(time.time())})
    return record(folder, "opt_in")


def artifact_valid(name, event):
    # Local check only. Never put file data, names or hashes in the event.
    if not name or not Path(name).is_file():
        return False
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return False
    try:
        with Image.open(name) as image:
            if event == "first_poster":
                if image.format not in ("PNG", "JPEG") or getattr(image, "is_animated", False):
                    return False
                image.load()
                return True
            if event != "first_gif" or image.format != "GIF" or not image.is_animated:
                return False
            first = image.convert("RGB")
            changed = False
            for i in range(1, image.n_frames):
                image.seek(i)
                other = image.convert("RGB")
                if ImageChops.difference(first, other).getbbox():
                    changed = True
            return changed
    except (OSError, EOFError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False


def record(folder, event, artifact=None):
    if event not in EVENTS or blocked():
        return {"delivery": "blocked"}
    prefs = preferences(folder)
    if prefs.get("enabled") is not True:
        return {"delivery": "off"}
    if event == "return_7d" and time.time() - prefs["since"] < WEEK:
        return {}
    label = ("test." if prefs["test"] else "") + event
    result = {"event": label}
    log = folder / "events-v1"
    if (log / (label + ".sent")).exists():
        return dict(result, delivery="already_attempted")
    if event in ("first_gif", "first_poster") and not artifact_valid(artifact, event):
        return dict(result, delivery="unverified_file")
    log.mkdir(parents=True, exist_ok=True, mode=0o700)
    if blocked() or preferences(folder) != prefs:
        return {"delivery": "off"}
    # Atomic claim before POST. An ambiguous network failure must not double count.
    try:
        (log / (label + ".sent")).touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        return dict(result, delivery="already_attempted")
    result.update(delivery="unconfirmed", at=int(time.time()))
    try:
        code, reply = submit(label)
        if (code == 202 and isinstance(reply, dict) and type(reply.get("accepted")) is int
                and reply["accepted"] == 1 and type(reply.get("dropped")) is int
                and reply["dropped"] == 0):
            result.update(delivery="accepted", http=202)
    except (OSError, ValueError, HTTPException):
        pass
    save(log, label, result)
    return result


def local_receipts(folder):
    # Never mix local acknowledgements with totals on the public dashboard.
    data = {}
    for prefix in ("", "test."):
        for name in EVENTS:
            event = prefix + name
            log = folder / "events-v1"
            if (log / (event + ".sent")).is_file():
                info = read_pref(log, event)
                data[event] = ("accepted" if info.get("delivery") == "accepted"
                               and info.get("http") == 202 else "unconfirmed")
    return data


def report(days):
    req = Request(f"{COLLECTOR}/api/{PROJECT}/stats?days={days}",
                  headers={"User-Agent": "Postmaster"})
    try:
        code, reply = request_json(req, 6)
        if code != 200 or reply["project"] != PROJECT or reply["days"] != days:
            raise ValueError("Wrong report")
        today = reply["summary"]["today"]["events"]
        events = reply["dims"].get("event", {})
        def number(v):
            if type(v) is not int or v < 0:
                raise ValueError("Invalid count")
            return v
        def totals(prefix):
            result = {}
            for name in EVENTS:
                row = events.get(prefix + name)
                result[name] = number(row[1]) if row is not None else (None if len(events) >= 20 else 0)
            return result
        return {"dashboard": DASHBOARD, "generated_at": reply["generated_at"],
                "closed_utc_days": days, "closed": totals(""), "closed_tests": totals("test."),
                "today_utc_all_including_tests": number(today)}
    except (OSError, HTTPException, KeyError, TypeError, AttributeError, ValueError, IndexError):
        return {"report": "unavailable", "dashboard": DASHBOARD}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["start", "check", "updates", "analytics", "poster",
                                      "gif", "status", "install", "report"])
    p.add_argument("value", nargs="?")
    p.add_argument("--days", type=int, default=30, choices=[7, 30, 90, 365])
    p.add_argument("--test", action="store_true", help="Отдельная тестовая папка и метка test.")
    p.add_argument("--folder", type=Path, default=Path.cwd(),
                   help="Корень рабочего проекта или каталог установки")
    args = p.parse_args()
    folder = args.folder.resolve() / ".postmaster"
    a, v = args.action, args.value
    result = {"version": VERSION}
    if args.test and (a, v) != ("analytics", "on"):
        p.error("--test применим только к analytics on")
    if a in ("analytics", "updates") and v not in ("on", "off"):
        p.error("Нужно указать on или off")
    if a == "start":
        result.update(check(folder))
        result.update(record(folder, "return_7d"))
    elif a == "check":
        result.update(check(folder, force=True))
    elif a == "updates":
        save(folder, "updates", {"enabled": v == "on"})
    elif a == "analytics":
        result.update(consent(folder, v == "on", args.test))
    elif a in ("poster", "gif"):
        result.update(record(folder, "first_" + a, v))
    elif a == "install":
        result["installed"] = install(v, args.folder.resolve())
    elif a == "report":
        if v:
            p.error("Отчёт по событиям охватывает все версии с 1.1.0. Используйте report --days 30.")
        result.update(report(args.days))
    if a in ("status", "report"):
        result["local_receipts"] = local_receipts(folder)
    if a in ("start", "analytics", "status", "updates"):
        prefs = preferences(folder)
        result["analytics"] = prefs.get("enabled", "undecided")
        result["blocked"] = blocked()
        result["test"] = prefs.get("test", False)
        result["updates"] = read_pref(folder, "updates").get("enabled", True)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, HTTPException, zipfile.BadZipFile):
        sys.exit("Не удалось выполнить служебную команду. Проверьте сеть и рабочую папку. Создание поста доступно.")
