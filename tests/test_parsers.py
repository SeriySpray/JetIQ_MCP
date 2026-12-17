from pathlib import Path

from jetiq import parsers
from jetiq.client import _filename

FX = Path(__file__).parent / "fixtures"


def read(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


def test_faculties():
    items = parsers.parse_faculties(read("index2.html"))
    codes = {f.f_code: f.name for f in items}
    assert 210 in codes and "інформаційних технологій" in codes[210]
    assert all(f.f_code > 0 for f in items)


def test_specialties():
    items = parsers.parse_specialties(read("specialties_210.html"))
    first = items[0]
    assert first.spec == 4705 and first.f_code == 210
    assert first.code == "015" and first.abbr == "ПО"
    assert first.groups == ["1ПО-23б", "1ПО-24б"]
    assert first.resources_full_time == 41
    assert any(s.code == "121" for s in items)


def test_semesters():
    items = parsers.parse_semesters(read("sem2_4705.html"))
    s5 = next(s for s in items if s.sem == 5 and s.z == 0)
    assert s5.course == 3 and s5.spring is False
    assert s5.subjects_count == 9
    assert s5.study_form == "бакалаври"
    assert {s.z for s in items} == {0, 1, 2}


def test_subjects():
    items = parsers.parse_subjects(read("subj2_4705_sem5.html"))
    names = {s.card_id: s for s in items}
    pol = names[117228]
    assert pol.name == "Політологія"
    assert len(pol.teachers) == 3 and pol.teachers[0].teacher_id == 823
    assert "Суспільно-політичних" in pol.department
    assert names[95962].group == "інші"
    assert pol.group == "основні"


def test_needs_login():
    assert parsers.needs_login(read("need_login.html"))
    assert not parsers.needs_login(read("index2.html"))


CARD_HTML = """
<html><head><title>ННР: Комп`ютерна графіка</title></head><body>
<header class='h'><figcaption class='hit'><p><span class='hb'>Викладач : </span><b>13</b>
<div onclick='on_off_a(1);' >Романюк Олександр Никифорович</div></figcaption></header>
<h2>Комп`ютерна графіка</h2>
<div>ID : 2964 · Спеціальність : 121 Інженерія програмного забезпечення. · Семестр : 5</div>
<table>
<tr><th>Код</th><th>Назва</th><th></th><th>Автор(и)</th><th>Тип</th><th>Вид</th><th>Дата</th><th>Рейт.</th></tr>
<tr class='tl'><td>6234433</td><td><b> 1 КОМУНІКАЦІЇ</b></td><td title='Пункт активний тільки для студентів'><div class='menu-wrap'><ul class='menu'><li><a href='#'>Файл-Експрес</a><ul class='submenu'><li><a href='/b04213/file2teacher/?card_id=2964&res_id=1&tid=1'>Викладач А.Б.</a></li></ul></li></ul></div></td><td></td><td title=''></td><td title=''></td><td></td><td></td></tr>
<tr ><td>6145614</td><td><a href='https://iq.vntu.edu.ua/method/read_url.php?id=6145614&tbl_num=2&card_id=2964&sem=5'> Графік</a></td><td title='Пункт активний тільки для студентів'><div class='menu-wrap'><ul class='menu'><li><a href='#'>Файл-Експрес</a><ul class='submenu'><li><a href='/b04213/file2teacher/?card_id=2964&res_id=1&tid=1'>Викладач А.Б.</a></li></ul></li></ul></div></td><td></td><td>url</td><td></td><td></td><td>17</td></tr>
<tr class='tl'><td>6234432</td><td><b> 2 НОРМАТИВНІ ДОКУМЕНТИ</b></td><td title='Пункт активний тільки для студентів'><div class='menu-wrap'><ul class='menu'><li><a href='#'>Файл-Експрес</a><ul class='submenu'><li><a href='/b04213/file2teacher/?card_id=2964&res_id=1&tid=1'>Викладач А.Б.</a></li></ul></li></ul></div></td><td></td><td></td><td></td><td></td><td></td></tr>
<tr ><td>7000001</td><td><a href='/web_thesaurus/go2test.php?test_code=z_p1019n16&card_id=2964'> Тест по ТЕМІ 1</a></td><td></td><td></td><td>test</td><td></td><td></td><td></td></tr>
<tr ><td>3360773</td><td><a href='https://iq.vntu.edu.ua/method/getfile.php?fname=121929.docx&x=1&card_id=2964&id=121929'> Силабус</a></td><td title='Пункт активний тільки для студентів'><div class='menu-wrap'><ul class='menu'><li><a href='#'>Файл-Експрес</a><ul class='submenu'><li><a href='/b04213/file2teacher/?card_id=2964&res_id=1&tid=1'>Викладач А.Б.</a></li></ul></li></ul></div></td><td>Романюк О.Н.</td><td>docx</td><td>Сил</td><td>2023</td><td>29</td></tr>
</table></body></html>
"""


def test_subject_card():
    card = parsers.parse_subject_card(CARD_HTML, 2964, "https://iq.vntu.edu.ua/method/by2.php")
    assert card.title == "Комп`ютерна графіка"
    assert card.info.startswith("ID : 2964")
    assert card.teachers == ["Романюк Олександр Никифорович"]
    assert [m.code for m in card.materials] == ["6145614", "7000001", "3360773"]
    url_m, test_m, file_m = card.materials
    assert test_m.link_kind == "test" and test_m.test_code == "z_p1019n16"
    assert url_m.section == "1 КОМУНІКАЦІЇ" and url_m.link_kind == "url"
    assert file_m.section == "2 НОРМАТИВНІ ДОКУМЕНТИ"
    assert file_m.link_kind == "file" and file_m.type == "docx" and file_m.rating == 29
    assert file_m.url.startswith("https://iq.vntu.edu.ua/method/getfile.php?")
    assert file_m.authors == "Романюк О.Н."


def test_filename():
    assert _filename('attachment; filename="lab 1.pdf"', "https://x/getfile.php?fname=a.pdf") == "lab 1.pdf"
    assert _filename(None, "https://x/getfile.php?fname=abc.docx&id=1") == "abc.docx"
    assert _filename('attachment; filename="../../etc/passwd"', "https://x/") == "passwd"


def _f2t_row(date, desc, teacher, fid, status_title, status_cls, response=None, deletable=True):
    resp = f'<br /><small><strong class="text-warning">Відповідь викладача:</strong> {response} </small>' if response else ""
    delete = (
        f"<a href='index.php?delete={fid}&amp;tk=x' onclick=\"return confirm('?')\"><i class='fa-solid fa-xmark'></i></a>"
        if deletable else "-"
    )
    return f"""<tr>
    <td class='mob-cell-hide'>{date}</td>
    <td>{desc}{resp}</td>
    <td title='{teacher} Повне'>{teacher}</td>
    <td class='mob-cell-resize'><a href='getfile.php?id={fid}' target='_blank'>{fid}_file.pdf</a></td>
    <td><a href='getfile.php?id={fid}&amp;d=1'><i class='fa-solid fa-download'></i></a></td>
    <td class='mob-cell-hide'>100.00KB</td>
    <td align='center'>{delete}</td>
    <td align='center'><i class='file-status fa-solid {status_cls}' alt='{status_title}' title='{status_title}'></i></td>
    </tr>"""


F2T_HTML = f"""<html><body>
<select name='work_type'><option value='other'>(тип роботи)</option><option value='lab'>Лабораторна робота</option><option value='pract'>Практична робота</option></select>
<select name='work_subj'><option value='-1'>(дисципліна)</option><option value='1605'>Операційні системи</option><option value='1629'>Політологія</option><option value='1680'>Екологія</option><option value='-1'>Інша</option></select>
<table class='table-bordered'>
<tr><th>Дата</th><th>Опис файлу</th><th>Викладач</th><th>Файл</th><th></th><th>Розмір</th><th>Вид.</th><th>Статус</th></tr>
{_f2t_row("01.12.2026 10:00", "Лабораторна робота 2 - Операційні системи", "Викл А.Б.", 11, "Надісланий", "fa-file-circle-question")}
{_f2t_row("02.12.2026 10:00", "Лабораторна робота 4 - Операційні системи", "Викл А.Б.", 12, "Відхилений", "fa-file-circle-xmark", "виправіть зауваження")}
{_f2t_row("20.11.2026 10:00", "Лабораторна робота 2 - Операційні системи", "Викл А.Б.", 10, "Прочитаний", "fa-file-circle-check", "Зараховано", False)}
{_f2t_row("18.11.2026 18:45", "Презентація з предмету: Політологія (Політико-правова система: модель Істона)", "Викл В.Г.", 20, "Прочитаний", "fa-file-circle-check")}
</table></body></html>"""


def test_file_express():
    fe = parsers.parse_file_express(F2T_HTML)
    assert fe.subjects == ["Операційні системи", "Політологія", "Екологія"]
    assert fe.work_types == ["Лабораторна робота", "Практична робота"]
    assert len(fe.uploads) == 4
    first = fe.uploads[0]
    assert (first.work_type, first.work_num, first.subject, first.status) == ("Лабораторна робота", 2, "Операційні системи", "Надісланий")
    assert first.file_id == 11 and first.teacher_full == "Викл А.Б. Повне"
    assert fe.uploads[1].teacher_response == "виправіть зауваження"
    pres = fe.uploads[3]
    assert pres.subject == "Політологія" and pres.work_type == "Презентація з предмету"
    assert pres.note == "Політико-правова система: модель Істона"


def test_submission_report():
    from jetiq.client import _subject_report

    fe = parsers.parse_file_express(F2T_HTML)
    os_rep = _subject_report("Операційні системи", [u for u in fe.uploads if u.subject == "Операційні системи"])
    lab2 = next(w for w in os_rep["works"] if w["num"] == 2)
    assert lab2["status"] == "Надісланий" and lab2["attempts"] == 2  # береться остання спроба
    assert [w["num"] for w in os_rep["rejected"]] == [4]
    assert os_rep["missing_numbers"] == {"Лабораторна робота": [1, 3]}
    empty = _subject_report("Екологія", [])
    assert empty["nothing_sent"] is True


RESULTS_HTML = """<html><body><table>
<tr><th>№</th><th>Назва тесту</th><th>Сер. оцінка</th><th>Сер. бал</th><th>Разів</th><th title="Перервано">Перерв.</th></tr>
<tr><td data-label='№'>1</td><td data-label='Назва тесту'>Тест по ТЕМІ 1</td>
<td data-label='Сер. оцінка'><a href='view_sr_st.php?login=1&amp;ndoc=11524469%7Ez_p1019n16&amp;subject=x'>4</a></td>
<td data-label='Сер. бал'><a href='view_sr_st.php?login=1&amp;ndoc=11524469%7Ez_p1019n16&amp;subject=x'>80</a></td>
<td data-label='Разів'>2</td><td data-label='Перервано'></td></tr>
<tr><td data-label='№'>2</td><td data-label='Назва тесту'>Перерваний тест</td>
<td data-label='Сер. оцінка'><a href='view_sr_st.php?login=1&amp;ndoc=%2Az_p823n9&amp;subject=y'>0</a></td>
<td data-label='Сер. бал'><a href='view_sr_st.php?login=1&amp;ndoc=%2Az_p823n9&amp;subject=y'></a></td>
<td data-label='Разів'>1</td><td data-label='Перервано'>1</td></tr>
</table></body></html>"""

ATTEMPTS_HTML = """<table><thead><tr><th>№</th><th>Дата/час</th><th>Оцінка</th><th>Балів (100)</th><th>IP</th></tr></thead>
<tbody><tr><td data-label='№'>1</td><td data-label='Дата/час'>2026-10-15 12:59:07</td><td data-label='Оцінка'>4</td>
<td data-label='Балів (100)'>80</td><td data-label='IP'>* 10.0.0.1</td></tr></tbody></table>"""


def test_test_results():
    results = parsers.parse_test_results(RESULTS_HTML)
    assert [r.test_code for r in results] == ["z_p1019n16", "z_p823n9"]
    first, second = results
    assert (first.avg_grade, first.avg_score, first.attempts, first.interrupted) == (4.0, 80.0, 2, 0)
    assert second.avg_score is None and second.interrupted == 1
    assert parsers.find_test_attempts_link(RESULTS_HTML, "z_p823n9").startswith("view_sr_st.php")


def test_test_attempts_without_ip():
    (attempt,) = parsers.parse_test_attempts(ATTEMPTS_HTML)
    assert attempt.to_dict() == {"date": "2026-10-15 12:59:07", "grade": 4.0, "score": 80.0}


def test_file_express_form_ids_and_dry_run_send(tmp_path, monkeypatch):
    import pytest
    from jetiq.client import JetIQClient, JetIQError, _format_upload_title

    fe = parsers.parse_file_express(F2T_HTML)
    assert fe.subject_ids == {"Операційні системи": "1605", "Політологія": "1629", "Екологія": "1680"}
    assert fe.work_type_codes == {"lab": "Лабораторна робота", "pract": "Практична робота"}
    assert _format_upload_title("lab", "Лабораторна робота", 5, "Операційні системи") == "Лабораторна робота 5 - Операційні системи"
    assert _format_upload_title("kurs-r", "Курсова робота", 2, "Політологія") == "Курсова робота - Політологія"
    assert _format_upload_title("other", "Інше", None, "Екологія") == "Файл з предмету: Екологія"

    report = tmp_path / "lab5.pdf"
    report.write_bytes(b"%PDF-1.4 test")

    client = JetIQClient(cookies={"PHPSESSID": "dummy"})
    monkeypatch.setattr(client, "file_express", lambda: fe)
    monkeypatch.setattr(client, "find_teachers", lambda q: [{"id": "777", "name": "Викл А.Б."}])

    # Робота №2 уже надіслана -> блокується без allow_duplicate
    with pytest.raises(JetIQError, match="вже надсилалась"):
        client.send_file_express(report, "Викл", subject="Операційні", work_type="lab", work_num=2, dry_run=True)

    # Робота №4 була «Відхилений» -> допускається без allow_duplicate; №5 нова -> теж допускається
    res = client.send_file_express(report, "Викл", subject="Операційні", work_type="lab", work_num=5, dry_run=True)
    assert res["dry_run"] is True and res["sent"] is False
    assert res["teacher"] == {"id": "777", "name": "Викл А.Б."}
    assert res["subject"] == {"id": "1605", "name": "Операційні системи"}
    assert res["title"] == "Лабораторна робота 5 - Операційні системи"

    client.close()


def test_mcp_send_work_requires_env_flag(tmp_path, monkeypatch):
    from jetiq import mcp_server

    report = tmp_path / "lab5.pdf"
    report.write_bytes(b"%PDF-1.4 test")
    monkeypatch.delenv("JETIQ_ALLOW_UPLOAD", raising=False)
    out = mcp_server.send_work(str(report), "Викл", subject="Операційні", work_type="lab", work_num=5, confirm=True)
    assert out["ok"] is False and "JETIQ_ALLOW_UPLOAD=1" in out["reason"]


def test_send_handles_post_403_when_upload_succeeded(tmp_path, monkeypatch):
    from jetiq.client import JetIQClient, JetIQError
    from jetiq.models import FileExpress, Upload

    report = tmp_path / "lab8.pdf"
    report.write_bytes(b"%PDF-1.4 test")
    before = parsers.parse_file_express(F2T_HTML)
    after = FileExpress(
        subjects=before.subjects,
        work_types=before.work_types,
        uploads=[
            Upload(
                date="16.12.2026 15:03",
                description="Лабораторна робота 8 - Операційні системи",
                subject="Операційні системи",
                work_type="Лабораторна робота",
                work_num=8,
                teacher="Викл А.Б.",
                teacher_full="Викл А.Б.",
                file_name="999_lab8.pdf",
                file_id=999,
                size="1.00KB",
                status="Надісланий",
            ),
            *before.uploads,
        ],
    )
    calls = iter([before, after])
    client = JetIQClient(cookies={"PHPSESSID": "dummy"})
    monkeypatch.setattr(client, "file_express", lambda: next(calls))
    monkeypatch.setattr(client, "find_teachers", lambda q: [{"id": "777", "name": "Викл А.Б."}])

    def fake_request(method, url, **kwargs):
        raise JetIQError("JetIQ відповів HTTP 403 на " + url)

    monkeypatch.setattr(client, "_request", fake_request)
    res = client.send_file_express(report, "Викл", subject="Операційні", work_type="lab", work_num=8, dry_run=False)
    assert res["sent"] is True and res["upload"]["file_id"] == 999
    client.close()


def test_resolve_material_url_and_download_my_upload_exists(tmp_path, monkeypatch):
    import httpx
    from jetiq import mcp_server
    from jetiq.client import JetIQClient

    client = JetIQClient(cookies={"PHPSESSID": "dummy"})
    monkeypatch.setattr(
        client,
        "_request",
        lambda method, url, **kw: httpx.Response(302, headers={"location": "https://meet.google.com/abc-defg-hij"}),
    )
    info = client.resolve_material_url("https://iq.vntu.edu.ua/method/read_url.php?id=1")
    assert info["kind"] == "redirect" and info["resolved_url"] == "https://meet.google.com/abc-defg-hij"
    client.close()

    def raise_exists(*args, **kwargs):
        raise FileExistsError(f"Файл уже існує: {tmp_path / '11_file.pdf'}")

    monkeypatch.setattr(mcp_server, "_c", lambda: type("Dummy", (), {"download": raise_exists})())
    out = mcp_server.download_my_upload(11, str(tmp_path))
    assert out["ok"] is True and out["data"]["note"] == "файл уже був"


def test_request_ignores_cookies_set_by_server():
    """Після закінчення сесії JetIQ ставить анонімний PHPSESSID; він не має перекривати нашу сесію."""
    import httpx
    from jetiq.client import JetIQClient

    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("cookie", ""))
        return httpx.Response(200, text="ok", headers={"set-cookie": "PHPSESSID=anon; Path=/"})

    c = JetIQClient(cookies={"PHPSESSID": "first"}, min_interval=0)
    c._http = httpx.Client(transport=httpx.MockTransport(handler))
    c._request("GET", "https://iq.vntu.edu.ua/b04213/file2teacher/", auth=True)
    c._cookies = {"PHPSESSID": "fresh"}
    c._request("GET", "https://iq.vntu.edu.ua/b04213/file2teacher/", auth=True)
    assert seen[1] == "PHPSESSID=fresh"
