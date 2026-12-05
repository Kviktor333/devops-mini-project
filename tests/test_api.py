import importlib
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client_factory(tmp_path, monkeypatch):
    def _make(version: str = "v1", fail_confirmation: bool = False):
        db_file = tmp_path / "test_submissions.db"
        log_file = tmp_path / "test_app.jsonl"
        monkeypatch.setenv("APP_VERSION", version)
        monkeypatch.setenv("FAIL_CONFIRMATION", "true" if fail_confirmation else "false")
        monkeypatch.setenv("DB_PATH", str(db_file))
        monkeypatch.setenv("LOG_PATH", str(log_file))

        import app.main as main_mod
        importlib.reload(main_mod)
        return TestClient(main_mod.app), main_mod

    return _make


@pytest.mark.parametrize(
    "group_code,expected_status",
    [
        ("SE-01", 400),
        ("SE-99", 201),
        ("se-01", 400),
        ("SE-1", 400),
        ("SE-123", 400),
        ("CS-01", 400),
        ("", 400),
    ],
)
def test_group_code_validation_and_lifecycle(client_factory, group_code, expected_status):
    client, main_mod = client_factory(version="v1", fail_confirmation=False)
    key = f"key-{group_code or 'empty'}-001"

    resp = client.post("/submissions", json={"group_code": group_code, "submission_key": key})
    assert resp.status_code == expected_status

    conn = main_mod.get_connection()
    count = conn.execute(
        "SELECT COUNT(*) FROM submissions WHERE submission_key = ?",
        (key,),
    ).fetchone()[0]
    conn.close()

    if expected_status == 201:
        assert count == 1
        created_id = resp.json()["id"]

        get_resp = client.get(f"/submissions/{created_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["submission_key"] == key

        dup_resp = client.post("/submissions", json={"group_code": group_code, "submission_key": key})
        assert dup_resp.status_code == 200
        assert dup_resp.json()["id"] == created_id
    else:
        assert count == 0


def test_v2_confirmation_failure_returns_503_but_persists_record(client_factory):
    client, main_mod = client_factory(version="v2", fail_confirmation=True)

    resp = client.post("/submissions", json={"group_code": "SE-02", "submission_key": "fail-demo-01"})
    assert resp.status_code == 503
    sub_id = resp.json()["id"]

    get_resp = client.get(f"/submissions/{sub_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["submission_key"] == "fail-demo-01"

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
