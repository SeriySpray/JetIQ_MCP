# JetAPI

Неофіційний клієнт JetIQ (ВНТУ). Дає каталог дисциплін, матеріали дисциплін із завантаженням файлів, а також ваші журнали й оцінки. Працює як бібліотека Python, як команда `jetapi` у терміналі і як MCP-сервер для ШІ-агентів (Claude Code, Cursor, Codex).

Все виконується на вашому комп'ютері. Сесія JetIQ нікуди не передається, крім самого `iq.vntu.edu.ua`.

## Встановлення

Потрібен Python 3.10 або новіший.

```sh
pip install "jetapi[all] @ git+https://github.com/SeriySpray/JetIQ_MCP"
```

Або з локальної копії: `pip install -e ".[all]"`. Додаткова залежність `mcp` потрібна для MCP-сервера.

## Вхід

```sh
jetapi login
```

Команда запитує логін і пароль JetIQ (ті самі, що в мобільному застосунку) і входить через JSON API, яким користуються застосунки JetStudent: `POST https://iq.vntu.edu.ua/b04213/curriculum/api.php`. Пароль іде в тілі запиту, а не в адресі.

Далі команда питає, чи зберегти пароль у системному сховищі (macOS Keychain, Windows Credential Manager, Secret Service у Linux). Якщо так, то, коли сесія закінчиться, JetAPI сам увійде знову, і агенту не доведеться вас турбувати. Сесія і короткий профіль зберігаються в `~/.jetapi/session.json` (права 0600), а пароля в цьому файлі немає.

Інші команди:

- `jetapi status` перевіряє, чи сесія активна і чи увімкнено автоматичний повторний вхід;
- `jetapi logout` видаляє сесію і пароль зі сховища.

Без Keychain (сервер, Docker, хмарний Jupyter) задайте змінні `JETIQ_LOGIN` і `JETIQ_PASSWORD`: JetAPI входитиме сам. Ще один варіант: змінна `JETIQ_SESSION` з готовим PHPSESSID.

Не надсилайте пароль у чат агенту. Агент лише викликає інструменти, а входить сама програма.

## Що доступно

| Команда | Вхід | Повертає |
|---|---|---|
| `jetapi faculties` | ні | факультети (`f_code`) |
| `jetapi specialties 210` | ні | спеціальності факультету (`spec`, код, групи) |
| `jetapi semesters 4645 210` | ні | семестри: курс, осінь чи весна, форма навчання |
| `jetapi subjects 4645 5 3 --f-code 210` | ні | дисципліни (`card_id`, викладачі, кафедра) |
| `jetapi profile` | так | ваш профіль: група, курс, семестр |
| `jetapi journals` | так | ваші дисципліни з журналами (`card_id`, викладач, форма контролю) |
| `jetapi grades 2964` | так | ваші бали за модулями, сума, ECTS, рейтинг |
| `jetapi uploads [--subject ОС]` | так | Файл-Експрес: усі надіслані файли, статус («Прочитаний», «Надісланий», «Відхилений») і відповідь викладача |
| `jetapi report [--subject ОС]` | так | що здано по кожній поточній дисципліні: роботи за номерами, відхилені, пропущені номери, предмети без жодного файлу |
| `jetapi tests [--search ЯПЗ]` | так | результати тестування: середня оцінка, середній бал, кількість спроб |
| `jetapi test-attempts z_p1019n16` | так | окремі спроби одного тесту (дата, оцінка, бали) |
| `jetapi subject-tests 115262` | так | тести дисципліни: які вже пройдено, а які ні |
| `jetapi messages` | так | ваші повідомлення (лише читання) |
| `jetapi markbook` | так | залікова книжка |
| `jetapi my-subjects` | так | ваші дисципліни з матеріалами |
| `jetapi materials 2964` | так | розділи, матеріали, тип, дата, посилання |
| `jetapi download 2964 3360773 -o ./kg` | так | завантажений файл |

`subjects` для весняного семестру: `--spring`; форма навчання: `--z 0` (бакалаври), `--z 1` (заочники), `--z 2` (магістри).

## Python

```python
from jetapi import JetIQClient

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
claude mcp add -s user jetapi -- jetapi-mcp
```

Antigravity: у `~/.gemini/config/mcp_config.json` додайте

```json
{ "mcpServers": { "jetapi": { "command": "jetapi-mcp" } } }
```

Якщо `jetapi-mcp` не в `PATH`, вкажіть повний шлях, наприклад `.venv/bin/jetapi-mcp`.

Для інших клієнтів запис такий: `{"command": "jetapi-mcp"}`. Інструменти: `my_profile`, `my_journals`, `my_grades`, `my_uploads`, `my_submission_report`, `my_test_results`, `my_test_attempts`, `my_subject_tests`, `download_my_upload`, `my_messages`, `my_markbook`, `my_subjects`, `materials`, `download_material`, а також каталог `faculties`, `specialties`, `semesters`, `subjects`.

### Скіл для агента

У `skills/jetiq/SKILL.md` лежить скіл: він пояснює агенту, коли звертатися до JetIQ, які інструменти викликати для типових питань («що я ще не здав з ОС», «як там тести з політології») і як читати статуси та бали. Формат спільний для Claude Code й Antigravity.

```sh
ln -s "$PWD/skills/jetiq" ~/.claude/skills/jetiq            # Claude Code
ln -s "$PWD/skills/jetiq" ~/.gemini/config/skills/jetiq     # Antigravity
```

Якщо відкрити цей репозиторій в Antigravity, скіл підхопиться й без цього, через `.agents/skills.json`.

## Обмеження

- Доступ лише на читання. JetAPI не надсилає файлів і повідомлень і не видаляє записи у Файл-Експресі: посилання на видалення парсер ігнорує.
- «Пропущені номери» у звіті рахуються між 1 і найбільшим надісланим номером. Повного переліку обов'язкових робіт JetIQ не дає, тож роботи після останньої надісланої звіряйте з методичкою.
- JetAPI лише читає результати тестів і не відкриває самі тести. IP-адреси спроб не зберігаються. Фінансовий кабінет не підтримується.
- Між запитами є пауза 0,5 с. Масового завантаження немає, кожен файл качається окремо.
- Сайт може змінити розмітку. Тоді парсер потрібно оновити: `src/jetapi/parsers.py`.
