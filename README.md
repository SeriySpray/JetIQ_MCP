# JetIQ MCP

Неофіційний клієнт JetIQ (ВНТУ). Дає каталог дисциплін, матеріали дисциплін із завантаженням файлів, а також ваші журнали й оцінки. Працює як бібліотека Python, як команда `jetiq` у терміналі і як MCP-сервер для ШІ-агентів (Claude Code, Cursor, Codex).

Все виконується на вашому комп'ютері. Сесія JetIQ нікуди не передається, крім самого `iq.vntu.edu.ua`.

## Встановлення

Потрібен Python 3.10 або новіший.

```sh
pip install "jetiq-mcp[all] @ git+https://github.com/SeriySpray/JetIQ_MCP"
```

Або з локальної копії: `pip install -e ".[all]"`. Додаткова залежність `mcp` потрібна для MCP-сервера.

## Вхід

```sh
jetiq login
```

Команда запитує логін і пароль JetIQ (ті самі, що в мобільному застосунку) і входить через JSON API, яким користуються застосунки JetStudent: `POST https://iq.vntu.edu.ua/b04213/curriculum/api.php`. Пароль іде в тілі запиту, а не в адресі.

Далі команда питає, чи зберегти пароль у системному сховищі (macOS Keychain, Windows Credential Manager, Secret Service у Linux). Якщо так, то, коли сесія закінчиться, JetIQ MCP сам увійде знову, і агенту не доведеться вас турбувати. Сесія і короткий профіль зберігаються в `~/.jetiq/session.json` (права 0600), а пароля в цьому файлі немає.

Інші команди:

- `jetiq status` перевіряє, чи сесія активна і чи увімкнено автоматичний повторний вхід;
- `jetiq logout` видаляє сесію і пароль зі сховища.

Без Keychain (сервер, Docker, хмарний Jupyter) задайте змінні `JETIQ_LOGIN` і `JETIQ_PASSWORD`: JetIQ MCP входитиме сам. Ще один варіант: змінна `JETIQ_SESSION` з готовим PHPSESSID.

Не надсилайте пароль у чат агенту. Агент лише викликає інструменти, а входить сама програма.

## Що доступно

| Команда | Вхід | Повертає |
|---|---|---|
| `jetiq faculties` | ні | факультети (`f_code`) |
| `jetiq specialties 210` | ні | спеціальності факультету (`spec`, код, групи) |
| `jetiq semesters 4645 210` | ні | семестри: курс, осінь чи весна, форма навчання |
| `jetiq subjects 4645 5 3 --f-code 210` | ні | дисципліни (`card_id`, викладачі, кафедра) |
| `jetiq profile` | так | ваш профіль: група, курс, семестр |
| `jetiq journals` | так | ваші дисципліни з журналами (`card_id`, викладач, форма контролю) |
| `jetiq grades 2964` | так | ваші бали за модулями, сума, ECTS, рейтинг |
| `jetiq uploads [--subject ОС]` | так | Файл-Експрес: усі надіслані файли, статус («Прочитаний», «Надісланий», «Відхилений») і відповідь викладача |
| `jetiq report [--subject ОС]` | так | що здано по кожній поточній дисципліні: роботи за номерами, відхилені, пропущені номери, предмети без жодного файлу |
| `jetiq teachers Прізвище` | так | пошук викладачів у Файл-Експресі за прізвищем або ID |
| `jetiq send file.pdf --teacher Прізвище --subject ОС --type lab --num 8 [--confirm]` | так | перевірка (`dry-run`) і надсилання роботи викладачеві (реально надсилає лише з `--confirm`) |
| `jetiq tests [--search ЯПЗ]` | так | результати тестування: середня оцінка, середній бал, кількість спроб |
| `jetiq test-attempts z_p1019n16` | так | окремі спроби одного тесту (дата, оцінка, бали) |
| `jetiq subject-tests 115262` | так | тести дисципліни: які вже пройдено, а які ні |
| `jetiq messages` | так | ваші повідомлення (лише читання) |
| `jetiq markbook` | так | залікова книжка |
| `jetiq my-subjects` | так | ваші дисципліни з матеріалами |
| `jetiq materials 2964` | так | розділи, матеріали, тип, дата, посилання |
| `jetiq download 2964 3360773 -o ./kg` | так | завантажений файл |

`subjects` для весняного семестру: `--spring`; форма навчання: `--z 0` (бакалаври), `--z 1` (заочники), `--z 2` (магістри).

## Python

```python
from jetiq import JetIQClient

with JetIQClient() as jet:
    for subj in jet.my_subjects():
        card = jet.materials(subj.card_id)
        for m in card.materials:
            print(subj.name, m.section, m.title, m.type)
    # один файл
    pdf = next(m for m in card.materials if m.link_kind == "file")
    jet.download(pdf.url, "materials")
```

Помилки: `AuthRequired` (немає сесії або вона закінчилась), `JetIQError` (інше).

## MCP для агентів

Claude Code:

```sh
claude mcp add -s user jetiq -- jetiq-mcp
```

Antigravity: у `~/.gemini/config/mcp_config.json` додайте

```json
{ "mcpServers": { "jetiq": { "command": "jetiq-mcp" } } }
```

Якщо `jetiq-mcp` не в `PATH`, вкажіть повний шлях, наприклад `.venv/bin/jetiq-mcp`.

Для інших клієнтів запис такий: `{"command": "jetiq-mcp"}`. Інструменти: `my_profile`, `my_journals`, `my_grades`, `my_uploads`, `my_submission_report`, `search_teachers`, `send_work`, `my_test_results`, `my_test_attempts`, `my_subject_tests`, `download_my_upload`, `my_messages`, `my_markbook`, `my_subjects`, `materials`, `download_material`, а також каталог `faculties`, `specialties`, `semesters`, `subjects`.

### Скіл для агента

У `skills/jetiq/SKILL.md` лежить скіл: він пояснює агенту, коли звертатися до JetIQ, які інструменти викликати для типових питань («що я ще не здав з ОС», «як там тести з політології») і як читати статуси та бали. Формат спільний для Claude Code й Antigravity.

```sh
ln -s "$PWD/skills/jetiq" ~/.claude/skills/jetiq            # Claude Code
ln -s "$PWD/skills/jetiq" ~/.gemini/config/skills/jetiq     # Antigravity
```

Якщо відкрити цей репозиторій в Antigravity, скіл підхопиться й без цього, через `.agents/skills.json`.

### Скіл для лабораторних робіт

`skills/vntu-lab-report/` допомагає агенту робити й оформлювати звіти лабораторних і практичних робіт за правилами кафедри ПЗ ВНТУ. Правила зведено з прийнятих звітів і методичок: титулка, поля, підписи рисунків і таблиць, типові причини відхилень, чекліст перед здачею. Скіл звіряє статуси й зауваження викладачів через MCP `jetiq`.

Особисті дані скіл бере з двох файлів, яких немає в git:

```sh
cd skills/vntu-lab-report
cp profile.example.md profile.md      # ПІБ, група, кафедра, тека з роботами
cp subjects.example.md subjects.md    # профілі ваших предметів
ln -s "$PWD" ~/.claude/skills/vntu-lab-report            # Claude Code
ln -s "$PWD" ~/.gemini/config/skills/vntu-lab-report     # Antigravity
```

## Обмеження

- За замовчуванням MCP працює в режимі читання. Надсилання робіт у Файл-Експресі (`send_work`) потребує змінної середовища `JETIQ_ALLOW_UPLOAD=1` та двоетапного підтвердження (`confirm=False` -> перевірка, `confirm=True` -> відправка). JetIQ MCP не надсилає повідомлень і не видаляє записи у Файл-Експресі: посилання на видалення парсер ігнорує.
- «Пропущені номери» у звіті рахуються між 1 і найбільшим надісланим номером. Повного переліку обов'язкових робіт JetIQ не дає, тож роботи після останньої надісланої звіряйте з методичкою.
- JetIQ MCP лише читає результати тестів і не відкриває самі тести. IP-адреси спроб не зберігаються. Фінансовий кабінет не підтримується.
- Між запитами є пауза 0,5 с. Масового завантаження немає, кожен файл качається окремо.
- Сайт може змінити розмітку. Тоді парсер потрібно оновити: `src/jetiq/parsers.py`.
