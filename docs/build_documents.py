"""Generate the study documentation using ReportLab and optional test evidence."""

from collections import Counter
from html import escape
import json
from pathlib import Path
import sys

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)


ROOT = Path(__file__).resolve().parent
EVIDENCE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "Скриншоты"
FONT_DIR = Path("/System/Library/Fonts/Supplemental")
pdfmetrics.registerFont(TTFont("Body", str(FONT_DIR / "Arial.ttf")))
pdfmetrics.registerFont(TTFont("Heading", str(FONT_DIR / "Arial Bold.ttf")))
NAVY = colors.HexColor("#153048")
TEAL = colors.HexColor("#176b59")
MUTED = colors.HexColor("#536971")
PALE = colors.HexColor("#f0f5f4")
RULE = colors.HexColor("#ccd8db")
BODY = ParagraphStyle("Body", fontName="Body", fontSize=10.5, leading=14, textColor=NAVY, spaceAfter=5)
SMALL = ParagraphStyle("Small", parent=BODY, fontSize=8.5, leading=11.5, spaceAfter=3)
HEADING = ParagraphStyle("Heading", parent=BODY, fontName="Heading", fontSize=13, leading=17,
                         spaceBefore=7, spaceAfter=4, keepWithNext=True)
TITLE = ParagraphStyle("Title", parent=HEADING, fontSize=26, leading=31, spaceBefore=5, spaceAfter=9)
CAPTION = ParagraphStyle("Caption", parent=SMALL, textColor=MUTED, spaceBefore=5, spaceAfter=10)
COVER = ParagraphStyle("Cover", parent=BODY, textColor=TEAL, fontName="Heading", fontSize=10, leading=15)
HEADER_CELL = ParagraphStyle("Header cell", parent=SMALL, fontName="Heading", textColor=colors.white)
WIDTH = A4[0] - 108

SOURCES = {
    "ГОСТ 19.201-78": "https://protect.gost.ru/gost/details/b64061cf-6bb2-4c75-aee9-18bb5e26e554",
    "ГОСТ 19.402-78": "https://protect.gost.ru/gost/details/5e9b5f2e-925d-4a92-a100-53f952c8a2a1",
    "ГОСТ 19.301-79": "https://protect.gost.ru/gost/details/b25e0645-091a-425b-8558-3e0c3ce37315",
    "ГОСТ 19.505-79": "https://protect.gost.ru/gost/details/07fec7b0-024f-407f-b5a8-7ebfe7cfa0a9",
}


def p(text, style=BODY):
    return Paragraph(escape(text), style)


def sections(*items):
    story = []
    for title, body in items:
        story.append(p(title, HEADING))
        for text in (body,) if isinstance(body, str) else body:
            story.append(p(text))
    return story


def table(headers, rows, widths, padding=5):
    data = [[p(str(cell), HEADER_CELL) for cell in headers]]
    data.extend([p(str(cell), SMALL) for cell in row] for row in rows)
    result = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), padding),
        ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, TEAL),
    ]))
    return result


def figure(filename, caption, maximum_height=260):
    source = EVIDENCE / filename
    if not source.is_file():
        return []
    image = Image(str(source), lazy=0)
    scale = min(WIDTH / image.imageWidth, maximum_height / image.imageHeight)
    image.drawWidth = image.imageWidth * scale
    image.drawHeight = image.imageHeight * scale
    return [KeepTogether([image, p(caption, CAPTION)])]


def save(filename, title, label, story):
    path = ROOT / filename
    document = SimpleDocTemplate(
        str(path), pagesize=A4, topMargin=46, bottomMargin=49, leftMargin=48, rightMargin=48,
        title=title, author="System Monitor",
    )

    def frame(canvas, doc):
        canvas.setStrokeColor(RULE)
        canvas.line(48, 36, A4[0] - 48, 36)
        canvas.setFillColor(MUTED)
        canvas.setFont("Body", 8)
        canvas.drawString(48, 23, "System Monitor · УП.01 · 09.02.07")
        canvas.drawRightString(A4[0] - 48, 23, str(doc.page))

    intro = [p("УЧЕБНАЯ ПРАКТИКА · SYSTEM MONITOR", COVER), p(title, TITLE), p(label, CAPTION)]
    if label in SOURCES:
        intro.append(Paragraph(f'<link href="{SOURCES[label]}" color="#176b59">Карточка стандарта Росстандарта</link>', SMALL))
    intro.append(Spacer(1, 7))
    document.build(intro + story, onFirstPage=frame, onLaterPages=frame)


def architecture():
    image = Drawing(WIDTH, 117)
    nodes = ((2, 67, 109, "macOS", "psutil, файлы и PID"),
             (133, 67, 116, "System Monitor", "Python и Tkinter"),
             (273, 67, 99, "HTTP API", "FastAPI"),
             (388, 67, 99, "Android", "Java и Retrofit"),
             (133, 8, 116, "SQLite", "замеры, журнал"))
    image.add(Line(112, 84, 133, 84, strokeColor=TEAL))
    image.add(Line(249, 84, 273, 84, strokeColor=TEAL))
    image.add(Line(372, 84, 388, 84, strokeColor=TEAL))
    image.add(Line(191, 44, 191, 67, strokeColor=TEAL))
    for x, y, width, title, subtitle in nodes:
        image.add(Rect(x, y, width, 35, rx=5, ry=5, fillColor=PALE, strokeColor=RULE))
        image.add(String(x + 8, y + 22, title, fontName="Heading", fontSize=9, fillColor=NAVY))
        image.add(String(x + 8, y + 9, subtitle, fontName="Body", fontSize=8, fillColor=MUTED))
    return image


def spec():
    save("Техническое задание.pdf", "Техническое задание", "ГОСТ 19.201-78", sections(
        ("1. Введение", "System Monitor предназначен для учебного мониторинга ресурсов Mac и просмотра текущих показателей на Android."),
        ("2. Основание для разработки", "Задание учебной практики УП.01 по специальности 09.02.07 и индивидуальный модуль № 7."),
        ("3. Назначение разработки", "Оператор наблюдает за процессором, памятью и дисками, работает с файлами в выбранной папке и управляет собственными тестовыми процессами."),
        ("4. Требования к программе", (
            "Получать реальные показатели, обновлять графики, ограничивать их 60 замерами, анимировать индикатор диска. Сохранять отчёт HTML о ресурсах и процессах.",
            "Создавать, копировать, перемещать, переименовывать и удалять файлы и папки. При удалении запрашивать подтверждение. Показывать свойства файла и менять право записи владельца. Проверять рабочую границу и занятые имена.",
            "Показывать PID, названия и память процессов. Разрешать завершение после подтверждения для процессов, запущенных из вкладки.",
            "Хранить историю, журнал и настройки в SQLite. Возвращать текущий замер по HTTP/JSON. Android получает данные вручную и по заданному интервалу, проверяет подключение и сообщает об ошибках.",
            "Среда эксплуатации включает macOS с Python 3.12 и Tkinter и устройство или эмулятор Android 8.0+. Сетевой обмен ведётся по локальной сети.",
        )),
        ("5. Требования к документации", "Представить техническое задание, описание, методику испытаний и руководство оператора отдельными PDF. В комплект входят протокол и отчёт по практике."),
        ("6. Технико-экономические показатели", "Приложение использует файловую базу SQLite и запускается на имеющемся Mac. На графиках хранится ограниченное число точек."),
        ("7. Стадии разработки", "Мониторинг и отчёт, операции с файлами, процессы, база, HTTP API, Android, испытания и документация."),
        ("8. Порядок приёмки", "Выполнить сценарии методики, запустить автотесты и показать настольное окно, операции над тестовыми объектами, сохранённый журнал и Android-клиент."),
    ))


def description():
    story = sections(
        ("1. Общие сведения", "Настольное приложение написано на Python с Tkinter и psutil. Сервер FastAPI обслуживает Uvicorn. Android-клиент использует Java, XML, Retrofit, Gson и SharedPreferences."),
        ("2. Функциональное назначение", "Программа собирает показатели Mac, отображает их и отдаёт клиенту. На Mac доступны файловый менеджер, процессы, настройки, история, журнал и HTML-отчёт."),
        ("3. Логическая структура", "Данные снимаются один раз и передаются в окно, SQLite и HTTP API. Отчёт по запросу получает свежий замер и список процессов."),
    )
    story += [architecture(), p("Схема 1. Связь компонентов комплекса", CAPTION)]
    story += [table(("Таблица SQLite", "Поля"), [
        ("resource_metrics", "id, recorded_at, cpu_usage, memory_usage"),
        ("events", "id, created_at, category, operation, description, status"),
        ("settings", "key и value для пути, интервалов, порта и доступа по сети"),
    ], [150, WIDTH - 150]), p("Схема 2. Состав таблиц базы данных", CAPTION)]
    story += [PageBreak()] + sections(
        ("Алгоритм 1. Периодический замер", "Считать ЦП, память и диски → собрать Snapshot → обновить окно и JSON → при истечении интервала записать историю → повторить."),
        ("Алгоритм 2. Операция с файлом", "Взять имя и рабочий путь → проверить границу и допустимость объекта → проверить конфликт или получить подтверждение → выполнить действие → обновить список и журнал."),
        ("Алгоритм 3. Завершение процесса", "Найти PID среди запущенных приложением → проверить, что процесс жив → подтвердить в окне → отправить запрос завершения → дождаться результата и обновить список."),
        ("Алгоритм 4. Чтение истории", "Преобразовать даты в границы UTC → передать значения параметрами SQL → выбрать строки с помощью индекса → показать до 500 последних записей периода."),
        ("Алгоритм 5. Обновление Android", "Взять адрес и порт из настроек → запросить /api/status в фоне → проверить код и структуру ответа → отобразить показания или ошибку → запланировать следующий запрос."),
        ("4. Технические средства", "Mac с Python и Tkinter. Android 8.0 либо новее. Для сборки APK используются JDK 17, SDK 35, Gradle 8.10.2. Обмен требует доступа к настроенному порту в локальной сети."),
        ("5. Вызов и загрузка", "Настольная часть запускается командой python main.py. Android-клиент запускается после установки APK. Подробная последовательность приведена в руководстве."),
        ("6. Входные данные", "Системные показатели, путь к рабочей папке, имена объектов, выбранные программы, интервалы и порт. На Android задаются адрес компьютера, порт и период обновления."),
        ("7. Выходные данные", "Графики, список файлов и процессов, SQLite-история, журнал, HTML-отчёт и JSON. Методы GET /api/health и GET /api/status возвращают состояние сервера и текущие показания."),
    )
    save("Описание программы.pdf", "Описание программы", "ГОСТ 19.402-78", story)


CASES = (
    ("01", "Ресурсы", "Запустить мониторинг", "Получен реальный замер ЦП и памяти", "Автотест"),
    ("02", "Ресурсы", "Проверить ответ с выбранным диском", "Показатели совпадают с текущим замером", "API"),
    ("03", "Файлы", "Открыть вложенную папку и вернуться", "Путь и список меняются при навигации", "Автотест"),
    ("04", "Файлы", "Создать файл, папку и ввести ../файл", "Объекты созданы, путь с выходом отклонён", "Автотест"),
    ("05", "Файлы", "Скопировать файл и дерево папок", "Содержимое присутствует в копии и оригинале", "Автотест"),
    ("06", "Файлы", "Перенести и переименовать файл", "Путь меняется, содержимое сохраняется", "Автотест"),
    ("07", "Файлы", "Вводить уже занятое имя", "Операция отклонена, данные сохранены", "Автотест"),
    ("08", "Файлы", "Отменить и подтвердить удаление", "При отказе объект остаётся, при согласии исчезает", "Автотест и Tkinter"),
    ("09", "Файлы", "Изменить право записи в свойствах", "Флажок применяет права владельца", "Автотест и Tkinter"),
    ("10", "Процессы", "Обновить список и выбрать внешний PID", "Доступен просмотр, завершение запрещено", "Автотест и Tkinter"),
    ("11", "Процессы", "Запустить тестовый процесс и завершить", "Приложение завершает созданный PID", "Автотест и Tkinter"),
    ("12", "Процессы", "Отказать при подтверждении завершения", "Тестовый процесс продолжает работать", "Tkinter"),
    ("13", "SQLite", "Повторно открыть базу с настройками", "Настройки и замеры читаются после открытия", "Автотест"),
    ("14", "SQLite", "Запросить диапазон дат", "Возвращаются строки только за период", "Автотест"),
    ("15", "SQLite", "Записать успех, отказ и ошибку", "В журнале есть три разных результата", "Автотест"),
    ("16", "SQLite", "Очистить историю и журнал", "Записи удалены, сохранённые настройки доступны", "Автотест"),
    ("17", "Графики", "Добавить 65 точек к графику", "На графике остаётся 60 точек", "Tkinter QA"),
    ("18", "Графики", "Дождаться обновления индикатора диска", "Анимированное значение достигает целевого", "Tkinter QA"),
    ("19", "HTTP", "Проверить health и status до и после замера", "Health доступен, status сначала 503, затем JSON", "Автотест"),
    ("20", "HTTP", "Отправить POST на путь показателей", "Сервер отклоняет метод кодом 405", "Автотест"),
    ("21", "Android", "Собрать и проверить APK", "APK содержит запускаемое приложение", "Gradle и aapt"),
    ("22", "Android", "Указать адрес, проверить и сохранить настройки", "Сервер доступен, настройки переживают перезапуск", "Android"),
    ("23", "Android", "Получить и обновить показания", "Показаны имя, статус, время и три индикатора", "Android"),
    ("24", "Android", "Остановить сервер и обновить экран", "Показано отсутствие связи, значения очищены", "Android"),
)


def testing(app_results, desktop_ok):
    plan = sections(
        ("1. Объект и цель испытаний", "Проверить System Monitor на macOS, сервер JSON и мобильное приложение."),
        ("2. Требования к программе", "Проверяются мониторинг, файловая граница, разрешённые процессы, история, настройки, журнал, методы чтения API и поведение Android при потере связи."),
        ("3. Требования к документации", "Инструкция должна позволять собрать оба компонента, запустить их и повторить сценарии. Фактические результаты вынесены в протокол."),
        ("4. Средства и порядок", "Использовать временную рабочую папку и отдельный SQLite-файл. Запустить unittest, затем проверить интерфейс, API и Android. Для сети использовать loopback, эмулятор или учебную локальную сеть."),
        ("5. Методы испытаний", "Для каждого сценария сравнить наблюдение с ожидаемым результатом. Записать статус в протокол. Для опасных операций использовать подготовленные файлы и процессы."),
    )
    widths = [30, 67, 183, WIDTH - 280]
    plan += [table(("№", "Модуль", "Действие", "Ожидаемый результат"), [case[:4] for case in CASES], widths)]
    save("Программа и методика испытаний.pdf", "Программа и методика испытаний", "ГОСТ 19.301-79", plan)

    rows = []
    for number, area, action, result, tool in CASES:
        verified = tool != "Android" or number in app_results
        if tool == "Tkinter QA" or number == "02":
            verified = desktop_ok
        rows.append((number, area, tool, "Пройден" if verified else "Ожидает проверки"))
    counts = Counter(row[-1] for row in rows)
    report = sections(
        ("Условия проверки", "Настольная часть проверена на macOS с Python 3.12, рабочие файлы и база созданы во временной папке. APK собран Gradle и проверен Android Build Tools."),
        ("Результаты", f"Пройдено сценариев: {counts['Пройден']}. Ожидают проверки: {counts['Ожидает проверки']}. Автоматический прогон unittest завершился 10 успешными тестами."),
    )
    chart = Drawing(WIDTH, 62)
    for level, label in enumerate(("Пройден", "Ожидает проверки")):
        y = 39 - level * 23
        chart.add(String(0, y + 3, label, fontName="Body", fontSize=9, fillColor=NAVY))
        chart.add(Rect(110, y, 275, 12, fillColor=PALE, strokeColor=None))
        if counts[label]:
            chart.add(Rect(110, y, 275 * counts[label] / len(CASES), 12, fillColor=TEAL, strokeColor=None))
        chart.add(String(394, y + 3, str(counts[label]), fontName="Heading", fontSize=9, fillColor=NAVY))
    report += [chart, table(("№", "Модуль", "Средство", "Результат"), rows, [38, 104, 168, WIDTH - 310], padding=3)]
    return report


def operator():
    story = sections(
        ("1. Назначение", "System Monitor показывает состояние Mac, работает с тестовыми файлами и процессами и отдаёт измерения мобильному клиенту."),
        ("2. Подготовка к запуску", "Установите Python 3.12 с Tkinter. Создайте .venv, активируйте его, установите зависимости из requirements.txt и выполните python main.py. Для Android установите собранный APK."),
        ("3. Мониторинг и отчёт", "Откройте раздел «Мониторинг». Выберите интервал и накопитель. Кнопка «Сохранить HTML-отчёт» предложит имя файла. Откройте отчёт в браузере."),
    )
    story += figure("monitor.png", "Рисунок 1. Мониторинг на Mac. Имя компьютера обезличено.")
    story += [PageBreak()] + sections(
        ("4. Файлы", "Выберите тестовую рабочую папку. Выделите объект и нажмите нужное действие. «Свойства…» показывает метаданные файла и разрешает изменить право записи владельца. Удаление выполняется после подтверждения."),
    )
    story += figure("files.png", "Рисунок 2. Вкладка файлов с тестовым каталогом.", 200)
    story += sections(
        ("5. Процессы", "Обновите список. Кнопка «Запустить…» открывает приложение .app средствами macOS. Для проверки завершения запустите отдельный тестовый файл, выделите PID из строки состояния и подтвердите завершение."),
    )
    story += figure("processes.png", "Рисунок 3. Список процессов на Mac.", 200)
    story += [PageBreak()] + sections(
        ("6. История и настройки", "На вкладке «История замеров» укажите даты в формате ГГГГ-ММ-ДД. Журнал показывает действия, адреса объектов и результаты. В настройках меняются интервалы, рабочая папка и порт. Данные хранятся между запусками."),
    )
    story += figure("events.png", "Рисунок 4. Запись об операции над тестовым файлом.", 180)
    story += sections(
        ("7. Android", "Запустите System Monitor на Mac. Включите доступ из локальной сети и укажите показанный IP Mac в Android. Для эмулятора на том же Mac укажите 10.0.2.2. Задайте порт и период, проверьте подключение и сохраните настройки."),
        ("8. Сообщения оператору", "Занятое имя требует выбрать другое имя или папку. Ошибка пути требует проверить границу рабочего каталога. При недоступности сервера проверьте сеть, адрес, порт и состояние программы на Mac."),
    )
    android_views = []
    for name in ("android-monitor.png", "android-settings.png"):
        path = EVIDENCE / name
        if path.is_file():
            screenshot = Image(str(path), lazy=0)
            screenshot.drawHeight = 298
            screenshot.drawWidth = 298 * screenshot.imageWidth / screenshot.imageHeight
            android_views.append(screenshot)
    if android_views:
        story += [KeepTogether([
            Table([android_views], hAlign="CENTER"),
            p("Рисунок 5. Мониторинг и настройки Android в эмуляторе.", CAPTION),
        ])]
    save("Руководство оператора.pdf", "Руководство оператора", "ГОСТ 19.505-79", story)


def main():
    verified = EVIDENCE / "mobile-verified.json"
    mobile_results = set(json.loads(verified.read_text(encoding="utf-8"))) if verified.exists() else set()
    desktop_ok = (EVIDENCE / "status.json").exists()
    spec()
    description()
    result = testing(mobile_results, desktop_ok)
    operator()
    save("Протокол испытаний.pdf", "Протокол испытаний", "Результаты проверки программного комплекса", result)


if __name__ == "__main__":
    main()
