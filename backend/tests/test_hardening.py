"""Integridad de la biblioteca y límites de acceso añadidos para la 1.0."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app import imaging
from app.catalog import LibraryGate
from app.device import Serialized
from app.main import create_app
from tests.conftest import make_image


def upload(client, data=None, name="a.jpg"):
    r = client.post("/api/photos", files=[("files", (name, data or make_image(seed=1), "image/jpeg"))])
    return r.json()["results"][0]["id"]


@pytest.mark.parametrize("url,body", [
    ("/api/system/pick-folder", {}),
    ("/api/import/folder", {"path": "C:\\"}),
    ("/api/export/save", {"ids": [1], "dest": "C:\\x"}),
])
def test_host_folders_are_refused_to_other_devices(settings, url, body):
    settings.local_clients = {"127.0.0.1"}   # TestClient se presenta como "testclient": equipo ajeno
    with TestClient(create_app(settings, start_worker=False)) as remote:
        assert remote.post(url, json=body).status_code == 403


def test_security_headers(client):
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert h["cross-origin-resource-policy"] == "same-origin"


def test_delete_removes_files(client, settings):
    pid = upload(client)
    assert client.delete(f"/api/photos/{pid}").json() == {"deleted": pid, "files_left": 0}
    assert not [p for p in settings.originals.rglob("*") if p.is_file()]


def test_files_in_use_are_reported_not_fatal(client, settings, monkeypatch):
    pid = upload(client)
    original = next(p for p in settings.originals.rglob("*") if p.is_file())
    real_unlink = type(original).unlink

    def locked(self, missing_ok=False):
        if self == original:
            raise PermissionError("en uso")
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(type(original), "unlink", locked)
    r = client.delete(f"/api/photos/{pid}")
    assert r.status_code == 200 and r.json()["files_left"] == 1
    assert client.get("/api/photos").json()["total"] == 0


def test_held_hash_keeps_files_until_registered(client):
    gate, removed = LibraryGate(), []
    conn = client.app_.state.db.conn()
    with gate.hold("f" * 64):
        gate.discard_if_unused(conn, "f" * 64, lambda: removed.append(1))
        assert not removed            # otra alta está publicando ese contenido
    gate.discard_if_unused(conn, "f" * 64, lambda: removed.append(1))
    assert removed == [1]


def test_delete_during_reimport_keeps_the_original(client, settings, monkeypatch, tmp_path):
    """Se borra una foto mientras el mismo contenido vuelve a importarse: la fila resultante tiene su archivo."""
    data = make_image(seed=5)
    pid = upload(client, data)
    real_commit = imaging.commit_original

    def delete_right_after_commit(s, meta):
        created = real_commit(s, meta)
        assert client.delete(f"/api/photos/{pid}").status_code == 200
        return created

    # la fila antigua aún no se ha visto como duplicada: se borra entre la consulta y el alta
    conn = client.app_.state.db.conn()
    conn.execute("UPDATE photos SET sha256=? WHERE id=?", ("0" * 64, pid))
    real_original = imaging.original_path(settings, "0" * 64, ".jpg")
    real_original.parent.mkdir(parents=True, exist_ok=True)
    real_original.write_bytes(b"x")
    monkeypatch.setattr(imaging, "commit_original", delete_right_after_commit)
    new_id = upload(client, data, "b.jpg")
    assert client.get(f"/api/photos/{new_id}/original").content == data


def test_zip_refuses_when_an_original_is_missing(client, settings):
    pid = upload(client)
    next(p for p in settings.originals.rglob("*") if p.is_file()).unlink()
    assert client.post("/api/export", json={"ids": [pid]}).status_code == 409


@pytest.mark.parametrize("raw,safe", [
    ("a:b.jpg", "a_b.jpg"), ("CON.jpg", "_CON.jpg"), ("lpt1.png", "_lpt1.png"),
    ("x?.webp", "x_.webp"), ("normal ñ.jpg", "normal ñ.jpg"), ("..", "foto"),
])
def test_portable_name(raw, safe):
    assert imaging.portable_name(raw) == safe


def test_export_save_sanitises_reserved_names(client, tmp_path):
    pid = upload(client, name="CON.jpg")
    r = client.post("/api/export/save", json={"ids": [pid], "dest": str(tmp_path / "out"), "open_after": False})
    assert r.json()["saved"] == 1
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["_CON.jpg"]


def test_face_wipe_removes_every_crop_and_compacts(client, settings):
    stale = settings.crops / "ab" / ("ab" * 32 + "_1_2_3_4.jpg")
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old face")
    r = client.delete("/api/faces").json()
    assert r["files_left"] == 0 and r["compacted"] and not stale.exists()
    assert client.app_.state.db.conn().execute("PRAGMA secure_delete").fetchone()[0] == 1


def test_serialized_allows_one_call_at_a_time():
    active, peak = [], []

    def call(_):
        active.append(1)
        peak.append(len(active))
        time.sleep(0.01)
        active.pop()

    safe = Serialized(call)
    threads = [threading.Thread(target=safe, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert max(peak) == 1
