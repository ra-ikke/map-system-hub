"""Generate a disposable Rust test crate from the unchanged Reviewer DTOs."""

import os
from pathlib import Path
import re
import subprocess
import textwrap


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LEGACY = ROOT.parent / "map-system-legacy" / "map-reviewer" / "src-tauri"
RUNTIME = ROOT / ".phase01-runtime" / "rust"
STRUCTS = (
    "SessionApiMap", "SessionApiSuccess", "SessionApiError",
    "DiscussionRequestedBy", "CreateDiscussionSuccess",
    "AuthRole", "AuthUser", "AuthRecordIn", "AuthResponseIn",
    "LiveMapContent", "LiveMapInfoResponse",
)
FUNCTIONS = ("de_string_from_number_or_string", "de_opt_string_from_number_or_string")


def extract(source, kind, name):
    prefix = r"(?:^  #\[[^\n]+\]\n)*" if kind == "struct" else ""
    pattern = rf"{prefix}^  {kind} {name}(?=[\s<])[^\n]*\n.*?^  \}}$"
    matches = re.findall(pattern, source, flags=re.MULTILINE | re.DOTALL)
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one legacy {kind} {name}")
    return textwrap.dedent(matches[0])


def main():
    source = (LEGACY / "src" / "lib.rs").read_text(encoding="utf-8")
    declarations = [extract(source, "struct", name) for name in STRUCTS]
    declarations += [extract(source, "fn", name) for name in FUNCTIONS]
    crate = RUNTIME / "decode-proof"
    (crate / "src").mkdir(parents=True, exist_ok=True)
    (crate / "Cargo.toml").write_text(
        '[package]\nname = "reviewer-decode-proof"\nversion = "0.0.0"\nedition = "2021"\n'
        '[dev-dependencies]\nserde = { version = "=1.0.228", features = ["derive"] }\n'
        'serde_json = "=1.0.149"\n', encoding="utf-8")
    tests = (HERE / "native_decode_tests.rs").read_text(encoding="utf-8")
    (crate / "src" / "lib.rs").write_text(
        "#![cfg(test)]\nuse serde::Deserialize;\n\n" + "\n\n".join(declarations) + "\n\n" + tests,
        encoding="utf-8",
    )
    cargo_home = RUNTIME / "cargo"
    rustup_home = RUNTIME / "rustup"
    env = {**os.environ, "CARGO_HOME": str(cargo_home), "RUSTUP_HOME": str(rustup_home),
           "CARGO_TARGET_DIR": str(RUNTIME / "target")}
    cargo_name = "cargo.exe" if os.name == "nt" else "cargo"
    subprocess.run([str(cargo_home / "bin" / cargo_name), "test"], cwd=crate, env=env, check=True)


if __name__ == "__main__":
    main()
