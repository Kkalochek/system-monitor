from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

from system_monitor.metrics import Snapshot


@dataclass(frozen=True)
class Settings:
    workspace: Path | None = None
    refresh_seconds: int = 2
    save_seconds: int = 5
    api_port: int = 8080
    share_on_lan: bool = False

    @classmethod
    def from_form(cls, workspace: str, refresh: str, save: str, port: str, share: bool = False):
        values = []
        for label, field, upper in (
            ("Интервал обновления", refresh, 60), ("Интервал записи", save, 3600), ("Порт", port, 65535),
        ):
            try:
                value = int(field)
            except ValueError as error:
                raise ValueError(f"{label} должен быть целым числом от 1 до {upper}.") from error
            if not 1 <= value <= upper:
                raise ValueError(f"{label} должен быть от 1 до {upper}.")
            values.append(value)
        folder = Path(workspace).expanduser().resolve(strict=True) if workspace else None
        if folder is not None and not folder.is_dir():
            raise ValueError("Рабочий каталог должен быть папкой.")
        return cls(folder, *values, share)


def utc_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def history_bounds(start: str, end: str) -> tuple[str | None, str | None]:
    first = datetime.strptime(start, "%Y-%m-%d") if start else None
    last = datetime.strptime(end, "%Y-%m-%d") if end else None
    if first and last and first > last:
        raise ValueError("Начальная дата должна быть раньше конечной или совпадать с ней.")
    return utc_timestamp(first) if first else None, utc_timestamp(last + timedelta(days=1)) if last else None


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS resource_metrics (
                    id INTEGER PRIMARY KEY,
                    recorded_at TEXT NOT NULL,
                    cpu_usage REAL NOT NULL,
                    memory_usage REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_metrics_recorded_at
                    ON resource_metrics (recorded_at DESC, id DESC);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    category TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    description TEXT NOT NULL,
                    status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=0.5)) as conn:
            with conn:
                yield conn

    def load_settings(self) -> Settings:
        with self.connect() as conn:
            values = dict(conn.execute("SELECT key, value FROM settings"))
        workspace = values.get("workspace")
        try:
            settings = Settings.from_form(
                "", values.get("refresh_seconds", "2"), values.get("save_seconds", "5"),
                values.get("api_port", "8080"), values.get("share_on_lan") == "1",
            )
        except ValueError:
            settings = Settings()
        return Settings(Path(workspace) if workspace else None, settings.refresh_seconds,
                        settings.save_seconds, settings.api_port, settings.share_on_lan)

    def save_settings(self, settings: Settings) -> None:
        values = {
            "workspace": str(settings.workspace) if settings.workspace else "",
            "refresh_seconds": str(settings.refresh_seconds),
            "save_seconds": str(settings.save_seconds),
            "api_port": str(settings.api_port),
            "share_on_lan": str(int(settings.share_on_lan)),
        }
        with self.connect() as conn:
            conn.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                values.items(),
            )

    def add_sample(self, snapshot: Snapshot) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO resource_metrics (recorded_at, cpu_usage, memory_usage) VALUES (?, ?, ?)",
                (utc_timestamp(snapshot.collected_at), snapshot.cpu_percent, snapshot.memory_percent),
            )

    def history(self, start: str | None = None, end: str | None = None) -> list[tuple]:
        conditions, args = [], []
        if start is not None:
            conditions.append("recorded_at >= ?")
            args.append(start)
        if end is not None:
            conditions.append("recorded_at < ?")
            args.append(end)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        with self.connect() as conn:
            return conn.execute(
                "SELECT recorded_at, cpu_usage, memory_usage FROM resource_metrics"
                + where + " ORDER BY recorded_at DESC, id DESC LIMIT 500", args,
            ).fetchall()

    def add_event(self, category: str, operation: str, description: str, status: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO events (created_at, category, operation, description, status) VALUES (?, ?, ?, ?, ?)",
                (utc_timestamp(datetime.now(timezone.utc)), category, operation, description, status),
            )

    def events(self) -> list[tuple]:
        with self.connect() as conn:
            return conn.execute(
                "SELECT created_at, category, operation, description, status FROM events ORDER BY id DESC LIMIT 500"
            ).fetchall()

    def clear_history(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM resource_metrics")

    def clear_events(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM events")


def record_operation(record, category, operation, description, action):
    try:
        result = action()
    except Exception as error:
        record(category, operation, f"{description}. {error}", "Ошибка")
        raise
    record(category, operation, description, "Отменено" if result is False else "Успешно")
    return result
