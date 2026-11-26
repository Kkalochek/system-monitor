from collections.abc import Iterable
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile
from os import replace

from system_monitor.metrics import Process, Snapshot, format_bytes


def table(headers: tuple[str, ...], rows: Iterable[tuple]) -> str:
    headings = "".join(f'<th scope="col">{escape(header)}</th>' for header in headers)
    items = []
    for row in rows:
        cells = "".join(
            f"<td>{escape(str(value) if value is not None else 'Недоступно')}</td>"
            for value in row
        )
        items.append(f"<tr>{cells}</tr>")
    if not items:
        items.append(f'<tr><td colspan="{len(headers)}">Нет доступных данных</td></tr>')
    return f"<table><thead><tr>{headings}</tr></thead><tbody>{''.join(items)}</tbody></table>"


def render_report(snapshot: Snapshot, processes: Iterable[Process]) -> str:
    collected_at = snapshot.collected_at.strftime("%d.%m.%Y %H:%M:%S %Z")
    resources = table(
        ("Показатель", "Значение"),
        [
            ("Имя компьютера", snapshot.computer),
            ("Операционная система", snapshot.os_name),
            ("Модель процессора", snapshot.cpu_model),
            ("Физические ядра", snapshot.physical_cores),
            ("Логические процессоры", snapshot.logical_cores),
            ("Загрузка процессора", f"{snapshot.cpu_percent:.1f} %"),
            ("Объём оперативной памяти", format_bytes(snapshot.memory_total)),
            ("Используется памяти", format_bytes(snapshot.memory_used)),
            ("Доступно памяти", format_bytes(snapshot.memory_available)),
            ("Использование памяти", f"{snapshot.memory_percent:.1f} %"),
        ],
    )
    disks = table(
        ("Устройство", "Точка подключения", "Всего", "Занято", "Доступно", "Заполнено"),
        (
            (disk.device, disk.mount, format_bytes(disk.total), format_bytes(disk.used),
             format_bytes(disk.free), f"{disk.percent:.1f} %")
            for disk in snapshot.disks
        ),
    )
    process_rows = table(
        ("PID", "Название", "Оперативная память"),
        ((process.pid, process.name, format_bytes(process.memory)) for process in processes),
    )
    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Отчёт о состоянии компьютера</title>
  <style>
    body {{ color: #172c2c; background: #f3f6f4; font: 15px system-ui, sans-serif; margin: 0; }}
    main {{ max-width: 960px; margin: auto; padding: 32px 20px 56px; }}
    h2 {{ margin-top: 32px; font-size: 20px; }}
    .table {{ overflow-x: auto; border: 1px solid #dce7e1; border-radius: 8px; }}
    table {{ width: 100%; border-collapse: collapse; background: white; }}
    th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid #e7eee9; }}
    th {{ background: #e7f1ec; }}
    @media print {{ body {{ background: white; }} tr {{ break-inside: avoid; }} }}
  </style>
</head>
<body>
  <main>
    <h1>Отчёт о состоянии компьютера</h1>
    <p>Показатели на {escape(collected_at)}</p>
    <h2>Оборудование и текущие показатели</h2>
    <div class="table">{resources}</div>
    <h2>Накопители</h2>
    <div class="table">{disks}</div>
    <h2>Запущенные процессы</h2>
    <div class="table">{process_rows}</div>
  </main>
</body>
</html>
"""


def save_report(path: Path, snapshot: Snapshot, processes: Iterable[Process]) -> None:
    if path.suffix.lower() != ".html":
        raise ValueError("Для отчёта укажите расширение .html.")
    content = render_report(snapshot, processes)
    temporary_path = None
    try:
        # Сначала полностью записываем отчёт, затем заменяем выбранный в диалоге файл.
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary_path = Path(file.name)
            file.write(content)
        replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
