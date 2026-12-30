import threading
from collections import Counter
from contextlib import contextmanager

from fastapi import HTTPException

from .db import write_transaction


class LibraryGate:
    """Las altas (subidas e importaciones) conviven entre sí, pero nunca con el borrado total: si se cruzan,
    quedan fotos en el catálogo cuyo archivo se acaba de borrar."""

    def __init__(self):
        self._lock = threading.Lock()
        self._adding = 0
        self._wiping = False
        self._holds = Counter()   # hashes que una alta está publicando: sus archivos no se borran

    @contextmanager
    def hold(self, sha):
        """Protege los archivos de `sha` entre que se guardan y queda creada su fila."""
        with self._lock:
            self._holds[sha] += 1
        try:
            yield
        finally:
            with self._lock:
                self._holds[sha] -= 1
                if not self._holds[sha]:
                    del self._holds[sha]

    def discard_if_unused(self, conn, sha, remove):
        """Ejecuta `remove` solo si ninguna fila ni alta en curso usa `sha`."""
        with self._lock:
            if not self._holds[sha] and not conn.execute("SELECT 1 FROM photos WHERE sha256=?", (sha,)).fetchone():
                remove()

    def begin_add(self) -> bool:
        """False si se está borrando todo. Cada True exige un end_add()."""
        with self._lock:
            if self._wiping:
                return False
            self._adding += 1
            return True

    def end_add(self):
        with self._lock:
            self._adding -= 1

    @contextmanager
    def wipe(self):
        """Entrega False si no puede empezar: hay fotos entrando u otro borrado en curso."""
        with self._lock:
            free = not self._wiping and not self._adding
            if free:
                self._wiping = True
        try:
            yield free
        finally:
            if free:
                with self._lock:
                    self._wiping = False


def require_album(conn, album):
    if album is not None and not conn.execute("SELECT 1 FROM albums WHERE id=?", (album,)).fetchone():
        raise HTTPException(404, "Álbum no encontrado")


def album_clause(album, photo_id):
    if album is None:
        return "1", ()
    return f"{photo_id} IN (SELECT photo_id FROM album_photos WHERE album_id=?)", (album,)


ADD_TO_ALBUM = """INSERT INTO album_photos(album_id,photo_id)
    SELECT ?, id FROM photos WHERE id=? AND EXISTS(SELECT 1 FROM albums WHERE id=?)
    ON CONFLICT(album_id,photo_id) DO NOTHING"""


def attach_photo(conn, album, photo_id):
    if album is not None:
        conn.execute(ADD_TO_ALBUM, (album, photo_id, album))


def register_photo(conn, meta, name, album):
    # Inserting the catalogue row and assigning it to an album is one write.
    with write_transaction(conn):
        row = conn.execute(
            "INSERT INTO photos(sha256,original_name,ext,size,width,height,head_hash) VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(sha256) DO NOTHING RETURNING id",
            (meta["sha256"], name, meta["ext"], meta["size"], meta["width"], meta["height"], meta["head"]),
        ).fetchone()
        photo_id = row["id"] if row else conn.execute(
            "SELECT id FROM photos WHERE sha256=?", (meta["sha256"],),
        ).fetchone()["id"]
        attach_photo(conn, album, photo_id)
    return photo_id, row is not None
