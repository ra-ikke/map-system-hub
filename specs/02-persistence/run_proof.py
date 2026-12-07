"""Run the persistence proof against a new local PostgreSQL cluster."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PIN = "a" * 64
OTHER = "b" * 64
HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def run(bin_dir, extra=None):
    with tempfile.TemporaryDirectory(prefix="phase02-", dir=ROOT) as temp:
        temp = Path(temp)
        data = temp / "data"
        log = temp / "postgres.log"
        password_file = temp / "password"
        password = secrets.token_urlsafe(32)
        password_file.write_text(password + "\n", encoding="ascii")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = str(listener.getsockname()[1])

        # Ignore inherited libpq settings, including connection services and credentials.
        env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PG")}

        def command(tool, *args, extra_env=None):
            executable = bin_dir / (tool + (".exe" if os.name == "nt" else ""))
            result = subprocess.run(
                [str(executable), *map(str, args)], env={**env, **(extra_env or {})},
                capture_output=True, encoding="utf-8", errors="replace",
                timeout=30, check=False, creationflags=HIDDEN,
            )
            if result.returncode:
                raise RuntimeError(f"{tool} failed: {result.stderr or result.stdout}")
            return result.stdout.strip()

        try:
            command("initdb", "-D", data, "-U", "phase02", "--auth=scram-sha-256",
                    "--pwfile", password_file, "--locale=C", "--encoding=UTF8", "--no-sync")
        finally:
            password_file.unlink(missing_ok=True)

        def query(sql, app_name="phase02-test"):
            return command("psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1",
                           "-h", "127.0.0.1", "-p", port, "-U", "phase02",
                           "-d", "postgres", "-c", sql, extra_env={
                               "PGPASSWORD": password, "PGCONNECT_TIMEOUT": "3",
                               "PGAPPNAME": app_name,
                           })

        server_name = "postgres.exe" if os.name == "nt" else "postgres"
        with log.open("wb") as output:
            server = subprocess.Popen(
                [str(bin_dir / server_name), "-D", str(data), "-h", "127.0.0.1", "-p", port],
                env=env, stdout=output, stderr=subprocess.STDOUT, creationflags=HIDDEN,
            )
        try:
            deadline = time.monotonic() + 15
            while True:
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(log.read_text(encoding="utf-8", errors="replace"))
                if "ready to accept connections" in log.read_text(encoding="utf-8", errors="replace"):
                    break
                time.sleep(0.1)
            print("PostgreSQL " + query("SHOW server_version"), flush=True)
            query((HERE / "proof.sql").read_text(encoding="utf-8"))
            query("INSERT INTO managed_session "
                  "(guild_id,category,session_no,channel_id,thread_id,panel_message_id,locked,archived) "
                  "VALUES (11,'P4',9,21,31,41,true,false)")

            claim = f"SELECT outcome, token FROM claim_publication(1,'direct','{PIN}')"
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(query, f"BEGIN; {claim}; SELECT pg_sleep(3); COMMIT;", "claim-first")
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    ready = query("SELECT EXISTS (SELECT FROM pg_stat_activity "
                                  "WHERE application_name='claim-first' AND wait_event='PgSleep')")
                    if ready == "t":
                        break
                    time.sleep(0.05)
                else:
                    raise AssertionError("First transaction did not reach its hold point")
                second = pool.submit(query, claim, "claim-second")
                waiting = False
                while time.monotonic() < deadline:
                    if query("SELECT EXISTS (SELECT FROM pg_stat_activity "
                             "WHERE application_name='claim-second' AND wait_event_type='Lock')") == "t":
                        waiting = True
                        break
                    time.sleep(0.05)
                assert waiting, "Second transaction did not contend on the database lock"
                claimed, token = first.result().strip().split("|")
                assert claimed == "claimed"
                assert second.result() == "reconcile|"
            print("PASS concurrent transactions authorize one write")

            assert query(f"SELECT outcome FROM claim_publication(1,'direct','{OTHER}')") == "conflict"
            assert query(f"SELECT outcome FROM claim_publication(1,'votecrew_queue','{PIN}')") == "claimed"
            print("PASS conflicting content and independent stages")

            result = {"ok": True, "threadId": 31, "sessionNo": 9}
            # Fake remote write whose acknowledgement is lost. Recovery reads the fake record.
            fake_discord = {f"session:1:direct:{PIN}": (51, result)}
            assert query(f"SELECT mark_ambiguous(1,'direct','{token}')") == "t"
            assert query(claim) == "reconcile|"
            assert query(f"SELECT complete_publication(1,'direct','{token}',NULL,NULL)") == "f"
            fake_id, receipt = fake_discord[f"session:1:direct:{PIN}"]
            encoded = json.dumps(receipt)
            assert query("SELECT complete_publication(1,'direct',"
                         f"'00000000-0000-0000-0000-000000000000',{fake_id},'{encoded}')") == "f"
            assert query(f"SELECT complete_publication(1,'direct','{token}',{fake_id},'{encoded}')") == "t"
            outcome, response = query(
                f"SELECT outcome,response FROM claim_publication(1,'direct','{PIN}')").split("|", 1)
            assert outcome == "replay" and json.loads(response) == result
            assert query("SELECT message_id FROM publication WHERE stage='direct'") == "51"
            assert query(f"SELECT outcome FROM claim_publication(1,'votecrew_queue','{PIN}')") == "reconcile"
            print("PASS ambiguous and crash-stranded claims, evidence checks and completed replay")

            assert query("SELECT guild_id,category,session_no,channel_id,thread_id,panel_message_id,"
                         "locked,archived FROM managed_session") == "11|P4|9|21|31|41|t|f"
            print("PASS session resource identities and observed state survive reconnect")
            if extra is not None:
                extra(query)
        finally:
            if server.poll() is None:
                try:
                    command("pg_ctl", "-D", data, "-w", "-t", "15", "-m", "fast", "stop")
                finally:
                    if server.poll() is None:
                        server.terminate()
                    server.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    run(parser.parse_args().pg_bin.resolve())
