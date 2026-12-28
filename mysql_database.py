"""Start the bundled local MySQL server for the one-click launchers."""
from pathlib import Path


def start_local_mysql():
    """The one-click launcher starts the project-local server when configured."""
    import json
    import socket
    import subprocess
    import time

    folder = Path(__file__).parent / "instance"
    config = folder / "mysql.json"
    if not config.exists():
        return
    settings = json.loads(config.read_text(encoding="utf-8"))
    if not settings.get("enabled") or not settings.get("server_executable"):
        return
    try:
        with socket.create_connection((settings["host"],settings["port"]),timeout=1):
            return
    except OSError:
        pass
    subprocess.Popen([settings["server_executable"],"--defaults-file="+str(folder/"mysql.ini")],
                     creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for attempt in range(30):
        try:
            with socket.create_connection((settings["host"],settings["port"]),timeout=1):
                return
        except OSError:
            time.sleep(1)
    raise RuntimeError("MySQL did not start. Check instance/mysql-data/mysql-error.log.")
