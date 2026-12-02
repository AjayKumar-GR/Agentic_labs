"""Usage: python run_with_env.py <env_file> <server.py>

Loads the data source's env file, then runs the generated server in this process.
"""
import os
import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    env_file, server = sys.argv[1], sys.argv[2]
    for line in Path(env_file).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            os.environ[key] = value
    sys.argv = [server]
    runpy.run_path(server, run_name="__main__")
