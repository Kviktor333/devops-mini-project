import os
import subprocess

CONTAINER_NAME = os.getenv("TARGET_CONTAINER", "submissions-staging")


def test_data_directory_in_container():
    res = subprocess.run(
        ["docker", "exec", CONTAINER_NAME, "test", "-d", "/data"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
