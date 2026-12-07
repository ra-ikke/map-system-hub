"""Stage a loopback-configured Reviewer copy without copying legacy credentials."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from session_identity_overlay import apply_identity


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LEGACY = ROOT.parent / "map-system-legacy" / "map-reviewer"
RUNTIME = ROOT / ".phase01-runtime"
FILES = {"index.html", "package.json", "package-lock.json", "tsconfig.json",
         "scripts/sync-app-version.mjs", "src-tauri/Cargo.toml", "src-tauri/Cargo.lock",
         "src-tauri/build.rs", "src-tauri/tauri.conf.json", "src-tauri/tauri.updater.conf.json"}
DIRECTORIES = ("src/", "public/", "src-tauri/src/", "src-tauri/icons/", "src-tauri/capabilities/")


def replace_once(text, pattern, replacement):
    result, count = re.subn(pattern, lambda _: replacement, text, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Unexpected Reviewer source layout while staging an isolation override")
    return result


def stage(port, *, session_identity=False):
    if not 1024 <= port <= 65535:
        raise ValueError("Fixture port must be between 1024 and 65535")
    origin = f"http://127.0.0.1:{port}"
    git_env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    revision = subprocess.check_output(["git", "-C", str(LEGACY), "rev-parse", "HEAD"],
                                       env=git_env, text=True).strip()
    if revision != "345a54ca71e3321532173d56f8875be68877978d":
        raise ValueError("Reviewer revision does not match the recorded discovery baseline")
    raw_files = subprocess.check_output(
        ["git", "-C", str(LEGACY), "ls-tree", "-r", "-z", "--name-only", revision], env=git_env,
    )
    RUNTIME.mkdir(exist_ok=True)
    destination = Path(tempfile.mkdtemp(prefix="tauri-proof-", dir=RUNTIME))
    for relative in raw_files.decode("utf-8").split("\0"):
        if relative not in FILES and not relative.startswith(DIRECTORIES):
            continue
        if any(part.startswith(".") for part in Path(relative).parts):
            continue
        # Read committed blobs to avoid picking up local alterations or environment files.
        blob = subprocess.check_output(["git", "-C", str(LEGACY), "show", f"{revision}:{relative}"],
                                       env=git_env)
        if relative == "src-tauri/src/lib.rs":
            source = blob.decode("utf-8")
            source = replace_once(source, r'const KEY: &str = "[^"\r\n]*";',
                                  'const KEY: &str = "fixture-only";')
            source = replace_once(source, r'const LIVE_MAP_API_BASE: &str = "[^"\r\n]*";',
                                  f'const LIVE_MAP_API_BASE: &str = "{origin}";')
            source = replace_once(source, r'normalize_base_url\("https://[^"\r\n]*"\)',
                                  f'normalize_base_url("{origin}")')
            source = replace_once(source, r'https://cypher801\.app/mapInfo/', origin + "/mapInfo/")
            # Prevent inherited system proxy settings from routing native loopback traffic externally.
            source = source.replace("reqwest::blocking::Client::builder()", "reqwest::blocking::Client::builder().no_proxy()")
            blob = source.encode("utf-8")
        elif relative in {"src-tauri/tauri.conf.json", "src-tauri/tauri.updater.conf.json"}:
            config = json.loads(blob)
            config["identifier"] = "org.mapsystemhub.reviewerproof"
            config["productName"] = "Reviewer Loopback Proof"
            config["plugins"]["updater"]["endpoints"] = [origin + "/updates/latest.json"]
            config["bundle"]["createUpdaterArtifacts"] = False
            config["app"]["security"]["csp"] = (
                "default-src 'self'; connect-src 'self' ipc: http://ipc.localhost "
                f"{origin}; img-src 'self' data: blob: {origin}; "
                "style-src 'self' 'unsafe-inline'; script-src 'self'"
            )
            blob = (json.dumps(config, indent=2) + "\n").encode()
        elif relative.startswith("src/") and relative.endswith((".ts", ".css")):
            # Remove outbound webview destinations, including updater-note fallbacks and image URLs.
            blob = re.sub(rb"https?://[A-Za-z0-9][A-Za-z0-9.:-]*", origin.encode(), blob)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob)
    if session_identity:
        apply_identity(destination)
    target = destination / "src" / "tauri-smoke.ts"
    target.write_text(
        (HERE / "tauri_smoke.ts").read_text(encoding="utf-8").replace("__FIXTURE_ORIGIN__", origin),
        encoding="utf-8",
    )
    entry = destination / "src" / "main.ts"
    with entry.open("a", encoding="utf-8") as source:
        source.write("\nvoid import('./tauri-smoke')\n")
    print(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-port", required=True, type=int)
    parser.add_argument("--session-identity", action="store_true")
    args = parser.parse_args()
    stage(args.fixture_port, session_identity=args.session_identity)
