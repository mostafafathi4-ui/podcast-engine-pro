"""Required offline Redis check for CI and verify.sh, isolated from user data."""

import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path


def main() -> None:
    server = shutil.which("redis-server")
    if not server:
        raise SystemExit("Required redis-server is missing from PATH")
    # Resolve the Windows package link to find its sibling CLI. On Linux the
    # shared Redis executable selects server or RDB checker by the invoked name.
    binary = Path(server).resolve() if os.name == "nt" else Path(server).absolute()
    sibling = binary.with_name("redis-cli" + binary.suffix)
    cli = str(sibling) if sibling.is_file() else shutil.which("redis-cli")
    if not cli:
        raise SystemExit("Required redis-cli is missing from PATH")

    with tempfile.TemporaryDirectory(prefix="redis-test-") as folder:
        password = secrets.token_hex(24)
        if os.name == "nt":
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            endpoint = ["-h", "127.0.0.1", "-p", str(port)]
            config = f"bind 127.0.0.1\nport {port}"
        else:
            endpoint = ["-s", "test.sock"]
            config = "port 0\nunixsocket test.sock\nunixsocketperm 700"
        Path(folder, "redis.conf").write_text(
            f'{config}\nrequirepass {password}\nmaxclients 16\nsave ""\nappendonly no\n', encoding="ascii"
        )

        def command(*args: str, data: bytes | None = None) -> bytes:
            result = subprocess.run(
                [cli, *endpoint, "--raw", *(["-x"] if data else []), *args],
                env={**os.environ, "REDISCLI_AUTH": password},
                cwd=folder,
                input=data,
                capture_output=True,
                timeout=5,
                check=True,
            )
            if result.stderr:
                raise RuntimeError(result.stderr.decode(errors="replace"))
            return result.stdout.rstrip(b"\r\n")

        def expect(actual: bytes, expected: bytes) -> None:
            if actual != expected:
                raise RuntimeError(f"Redis returned {actual!r}, expected {expected!r}")

        process = subprocess.Popen([str(binary), "redis.conf"], cwd=folder)
        try:
            deadline = time.monotonic() + 10
            while True:
                if process.poll() is not None:
                    raise RuntimeError(f"Redis exited during startup ({process.returncode})")
                try:
                    expect(command("PING"), b"PONG")
                    break
                except subprocess.CalledProcessError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            text = "پیش‌نویس پادکست فارسی".encode()
            expect(command("SET", "draft", data=text), b"OK")
            expect(command("SETNX", "draft", "duplicate"), b"0")
            expect(command("GET", "draft"), text)
            expect(command("EXPIRE", "draft", "0"), b"1")
            expect(command("EXISTS", "draft"), b"0")
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    print("PASS Redis: PING, Persian UTF-8, SETNX, expiry")


if __name__ == "__main__":
    main()
