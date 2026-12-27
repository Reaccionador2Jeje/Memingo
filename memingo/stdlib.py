"""Standard library namespaces shared by interpreter and VM."""
import base64
import csv
import datetime
import hashlib
import hmac
import io
import secrets
import zlib
import sqlite3
from pathlib import Path

_LIMIT = 8 * 1024 * 1024

def csv_read(text):
    if len(text) > _LIMIT:
        raise ValueError("CSV exceeds size limit")
    return list(csv.reader(io.StringIO(text)))

def csv_write(rows):
    output = io.StringIO()
    csv.writer(output, lineterminator="\n").writerows(rows)
    return output.getvalue()

def compress(text):
    raw = text.encode("utf-8")
    if len(raw) > _LIMIT:
        raise ValueError("Input exceeds size limit")
    return base64.b64encode(zlib.compress(raw)).decode("ascii")

def decompress(text):
    if len(text) > 2 * _LIMIT:
        raise ValueError("Compressed input exceeds size limit")
    raw = base64.b64decode(text, validate=True)
    decoder = zlib.decompressobj()
    result = decoder.decompress(raw, _LIMIT + 1)
    if len(result) > _LIMIT or not decoder.eof or decoder.unused_data:
        raise ValueError("Invalid or oversized compressed stream")
    return result.decode("utf-8")

def random_hex(count=32):
    if type(count) is not int or not 1 <= count <= 4096:
        raise ValueError("Invalid random byte count")
    return secrets.token_hex(count)

def namespaces(project_directory=None):
    from .concurrency import namespaces as concurrent_namespaces
    from .host import namespaces as host_namespaces
    return {
        **host_namespaces(),
        "tasks": concurrent_namespaces(project_directory),
        "sqlite": {"open": lambda name=":memory:": open_database(name, project_directory)},
        "crypto": {
            "sha256": lambda text: hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "sha512": lambda text: hashlib.sha512(text.encode("utf-8")).hexdigest(),
            "hmac_sha256": lambda key,text: hmac.new(key.encode("utf-8"),text.encode("utf-8"),hashlib.sha256).hexdigest(),
            "random_hex": random_hex,
            "equal": lambda a,b: hmac.compare_digest(a.encode("utf-8"),b.encode("utf-8")),
        },
        "csv": {"read":csv_read,"write":csv_write},
        "compression": {"compress":compress,"decompress":decompress},
        "dates": {
            "utc": lambda: datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "from_unix": lambda seconds: datetime.datetime.fromtimestamp(seconds,datetime.timezone.utc).isoformat(),
            "to_unix": lambda text: parse_date(text).timestamp(),
            "add_days": lambda text,days: (parse_date(text)+datetime.timedelta(days=days)).isoformat(),
        },
        "encoding": {
            "base64": lambda text: base64.b64encode(text.encode("utf-8")).decode("ascii"),
            "unbase64": lambda text: base64.b64decode(text,validate=True).decode("utf-8"),
            "hex": lambda text: text.encode("utf-8").hex(),
            "unhex": lambda text: bytes.fromhex(text).decode("utf-8"),
        },
    }

def parse_date(text):
    value = datetime.datetime.fromisoformat(text.replace("Z","+00:00"))
    if value.tzinfo is None:
        raise ValueError("Date requires a timezone")
    return value

def open_database(name, project_directory):
    if name != ":memory:":
        root = Path(project_directory or ".").resolve()
        path = (root / name).resolve()
        if root not in path.parents:
            raise ValueError("Database must be inside project")
        name = str(path)
    connection = sqlite3.connect(name, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.enable_load_extension(False)
    connection.set_authorizer(lambda action, a, b, db, trigger:
        sqlite3.SQLITE_DENY if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH) else sqlite3.SQLITE_OK)
    def query(sql, params=()):
        cursor = connection.execute(sql, params)
        rows = cursor.fetchmany(10001) if cursor.description else []
        if len(rows)>10000: raise ValueError("Query exceeds row limit")
        return [dict(row) for row in rows]
    def execute(sql, params=()):
        return connection.execute(sql, params).rowcount
    return {"query":query,"execute":execute,"commit":connection.commit,
            "rollback":connection.rollback,"close":connection.close}

