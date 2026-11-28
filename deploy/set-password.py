#!/usr/bin/env python3
"""Set Oscar's dashboard password on the server:  sudo oscar-set-password

Asks twice without showing what you type, and stores only a salted PBKDF2 hash
(DASHBOARD_PASSWORD_HASH) in /opt/oscar/.env, never the password itself.
"""
import getpass
import hashlib
import os
import secrets
import subprocess
import sys

ENV = os.environ.get("OSCAR_ENV_FILE", "/opt/oscar/.env")
ITERATIONS = 600_000


def main() -> None:
    if os.geteuid() != 0:
        sys.exit("Run with sudo:  sudo oscar-set-password")
    p1 = getpass.getpass("New dashboard password (at least 12 characters): ")
    if len(p1) < 12:
        sys.exit("Too short. Use at least 12 characters (a phrase of 3-4 words works well).")
    if getpass.getpass("Repeat it: ") != p1:
        sys.exit("The two passwords don't match. Nothing changed.")

    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", p1.encode(), salt, ITERATIONS)
    line = f"DASHBOARD_PASSWORD_HASH=pbkdf2:{ITERATIONS}:{salt.hex()}:{digest.hex()}"

    lines = open(ENV, encoding="utf-8").read().splitlines()
    lines = [l for l in lines if not l.startswith(("DASHBOARD_PASSWORD=", "DASHBOARD_PASSWORD_HASH="))]
    lines += ["DASHBOARD_PASSWORD=", line]
    with open(ENV, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(ENV, 0o600)
    print("Saved (only a secure hash of the password is stored).")

    if subprocess.call(["systemctl", "is-active", "--quiet", "oscar"]) == 0:
        subprocess.call(["systemctl", "restart", "oscar"])
        print("Oscar restarted with the new password.")


if __name__ == "__main__":
    main()
