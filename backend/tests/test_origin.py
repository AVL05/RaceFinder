import pytest

from tests.conftest import make_image


def upload(client, headers=None):
    files = [("files", ("a.jpg", make_image(seed=1), "image/jpeg"))]
    return client.post("/api/photos", files=files, headers=headers)


@pytest.mark.parametrize("origin", ["https://example.com", "http://testserver:9999", "null"])
def test_writes_from_another_origin_are_rejected(client, origin):
    # Un formulario o una subida llegan a localhost desde cualquier web sin que el navegador pida permiso.
    headers = {"Origin": origin}
    assert upload(client, headers).status_code == 403
    assert client.post("/api/process/cancel", headers=headers).status_code == 403
    stats = client.get("/api/stats").json()
    assert stats["photos"] == 0 and stats["processing_paused"] is False


@pytest.mark.parametrize("headers", [
    None,                                       # scripts locales: no envían Origin
    {"Origin": "http://testserver"},            # la interfaz servida por la propia API
    {"Origin": "http://127.0.0.1:5173"},        # origen permitido en la configuración
])
def test_writes_from_the_app_and_local_scripts_are_accepted(client, headers):
    assert upload(client, headers).status_code == 200
    assert client.get("/api/stats").json()["photos"] == 1


def test_reads_do_not_depend_on_the_origin(client):
    assert client.get("/api/stats", headers={"Origin": "https://example.com"}).status_code == 200
