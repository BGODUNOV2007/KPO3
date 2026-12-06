"""Серверный HTML формируется Python; JavaScript не нужен."""

from html import escape
from urllib.parse import quote


def e(value) -> str:
    return escape(str(value), quote=True)


def layout(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)} · ВышBuild</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f3f5f8;color:#18273e;font:16px/1.6 system-ui,sans-serif}}
main{{max-width:1120px;margin:auto;padding:36px 24px}}header{{display:flex;align-items:center;justify-content:space-between;gap:20px}}
a{{color:#245abe}}.brand{{font-size:27px;font-weight:800;text-decoration:none;color:#18273e}}
.muted{{color:#596980}}h1{{font-size:38px;line-height:1.2;margin-bottom:12px}}h2{{margin:0 0 16px;font-size:23px}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:24px;margin:28px 0}}.card{{background:white;border:1px solid #dfe5ec;border-radius:16px;padding:26px;margin:20px 0}}
.grid .card{{margin:0}}label{{display:block;margin:12px 0 5px;font-weight:600}}input,button{{font:inherit;width:100%;padding:11px 14px;border:1px solid #bbc6d5;border-radius:8px}}
button{{background:#245abe;color:white;border:0;margin-top:18px;font-weight:700;cursor:pointer}}input[type=file]{{padding:8px;font-size:14px}}
.badge{{display:inline-block;border-radius:30px;padding:4px 12px;font-size:14px;font-weight:700}}.ok{{background:#d9f4e5;color:#165936}}.bad{{background:#ffe5e2;color:#8e2c29}}.wait{{background:#fff1cc;color:#765313}}
.stats{{display:flex;gap:18px;flex-wrap:wrap}}.stats div{{flex:1;min-width:120px;padding:16px;background:#eef3fa;border-radius:10px}}.stats strong{{display:block;font-size:30px}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:13px;border-bottom:1px solid #e3e8ef}}.scroll{{overflow:auto}}
.check{{padding:14px 0;border-bottom:1px solid #e3e8ef;overflow-wrap:anywhere}}code{{overflow-wrap:anywhere}}footer{{margin-top:30px;color:#596980;font-size:13px}}
@media(max-width:700px){{.grid{{grid-template-columns:1fr}}h1{{font-size:30px}}main{{padding:20px 14px}}.card{{padding:18px}}}}
</style></head><body><main><header><a class="brand" href="/">ВышBuild<span style="color:#245abe">.</span></a>
<a href="/docs">Swagger API ↗</a></header>{body}<footer>Учебная проверка Python-проектов · Статический анализ без выполнения кода</footer></main></body></html>"""


def home_page(assignment_id: str = "", data: dict | None = None, error: str | None = None) -> str:
    body = '<h1>Если зелёное — можно спать.</h1><p class="muted">Загрузите домашнюю работу и получите отчёт о проверке проекта.</p>'
    if error:
        body += f'<div class="card bad" role="alert">{e(error)}</div>'
    body += f'''<div class="grid"><section class="card"><h2>Отправить работу</h2>
<form action="/ui/submissions" method="post" enctype="multipart/form-data">
<label for="student">Студент</label><input id="student" name="student" placeholder="Иван Иванов" required maxlength="120">
<label for="assignment">Задание</label><input id="assignment" name="assignment_id" value="{e(assignment_id)}" placeholder="ДЗ-3" required maxlength="120">
<label for="file">Исходники</label><input id="file" name="file" type="file" accept=".py,.zip" required>
<p class="muted">Файл .py или ZIP до 10 МиБ. Проверка начнётся сразу.</p><button>Загрузить и проверить</button></form></section>
<section class="card"><h2>Сводка преподавателя</h2><p class="muted">Все попытки сдачи, результаты и подробности проверок по заданию.</p>
<form action="/" method="get"><label for="filter">Идентификатор задания</label><input id="filter" name="assignment_id" placeholder="ДЗ-3" value="{e(assignment_id)}" required>
<button>Показать отчёты</button></form></section></div>'''
    if data is not None:
        body += f'<section class="card"><h2>Результаты · {e(assignment_id)}</h2><div class="stats">'
        for key, label in (
            ("total", "Сдач"),
            ("passed", "Успешно"),
            ("failed", "Не прошли"),
            ("without_report", "Без отчёта"),
        ):
            body += f"<div><strong>{data['summary'][key]}</strong>{label}</div>"
        body += '</div><div class="scroll"><table><thead><tr><th>Студент</th><th>Файл</th><th>Результат</th><th>Отчёт</th></tr></thead><tbody>'
        reports = {item["submission_id"]: item for item in data["reports"]}
        for item in data["submissions"]:
            report = reports.get(item["id"])
            badge = (
                ("ok", "Успешно")
                if report and report["success"]
                else ("bad", "Не прошла")
                if report
                else ("wait", item["status"])
            )
            link = (
                f'<a href="/ui/reports/{e(report["id"])}">Открыть →</a>'
                if report
                else e((item.get("error") or {}).get("message", "Проверка ещё не завершена"))
            )
            body += f'<tr><td>{e(item["student"])}</td><td>{e(item["filename"])}</td><td><span class="badge {badge[0]}">{e(badge[1])}</span></td><td>{link}</td></tr>'
        body += "</tbody></table></div>"
        if not data["submissions"]:
            body += '<p class="muted">По этому заданию пока нет сдач.</p>'
        body += "</section>"
    return layout("Приём работ", body)


def report_page(report: dict) -> str:
    badge, title = ("ok", "Проверка пройдена") if report["success"] else ("bad", "Проверка не пройдена")
    body = f"""<h1>{title}</h1><p class="muted">{e(report["student"])} · {e(report["assignment_id"])}</p>
<section class="card"><span class="badge {badge}">{e(report["status"])}</span>
<p>Сдача: <code>{e(report["submission_id"])}</code><br>Дата (UTC): {e(report["created_at"])}</p>
<a href="/artifacts/{e(report["artifact_id"])}/content">Скачать исходный файл</a></section><section class="card"><h2>Журнал проверки</h2>"""
    for item in report["checks"]:
        body += f'<div class="check"><span class="badge {"ok" if item["success"] else "bad"}">{"OK" if item["success"] else "FAIL"}</span> <strong>{e(item["name"])}</strong><div>{e(item["message"])}</div></div>'
    body += f'</section><a href="/?assignment_id={quote(report["assignment_id"], safe="")}">← Все сдачи по заданию</a>'
    return layout(title, body)
