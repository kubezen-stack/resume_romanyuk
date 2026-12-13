# Сайт-резюме та каталог курсів на Flask

## Структура

```
resume_romanyuk/
├── run.py                      # точка входу
├── requirements.txt
├── .env                        # змінні середовища (не в git), шаблон — .env.example
├── instance/                   # SQLite-база data.sqlite (не в git)
├── data/
├── app/
│   ├── __init__.py             # create_app(), db, migrate, bcrypt, обробник 404
│   ├── config.py               # Config, DevelopmentConfig, TestingConfig, ProductionConfig
│   ├── views.py                # блюпринт main: резюме, контакти (WTF-форма)
│   ├── forms.py                # ContactForm
│   ├── contact_log.py          # запис контактів у logs/contacts.log
│   ├── templates/              # base, includes, macros/form_macros.html, 404.html
│   │   ├── 403.html, 500.html  # сторінки помилок доступу та сервера
│   ├── users/                  # реєстрація, вхід, профіль, ролі та role_required
│   ├── courses/                # каталог, пошук, категорії, CRUD курсів та уроків
│   ├── api/                    # Flask-Smorest REST API та OpenAPI
│   └── notifications.py        # поштові сповіщення
└── tests/                      # unittest та pytest
```

## Каталог курсів

- Каталог доступний на `/courses`; пошук працює за назвою й описом, фільтр — за категорією, результати поділяються на сторінки.
- Реєстрація призначає роль `student`. Маршрути створення та редагування курсів/уроків доступні ролям `teacher` і `admin`; викладач може змінювати лише власні курси.
- Ролі й біографія зберігаються в `users.role` та `users.bio`. Призначайте ролі викладача й адміністратора лише довіреним користувачам.
- Усі POST-маршрути перевіряють CSRF-токени через WTForms або `CSRFForm`; нові таблиці та поля додаються через Flask-Migrate.
- Студенти записуються на курс, переглядають уроки та бачать відсоток прогресу; завершення уроку оновлюється через Fetch API.
- Відгук з оцінкою 1–5 можна залишити після запису; повторне надсилання оновлює попередній відгук. HTML з редактора очищається через `nh3`.
- Зображення курсу перевіряються Pillow за фактичним форматом і розміром до 2 МБ.
- REST API та Swagger UI доступні за адресами `/api/courses`, `/api/openapi.json` та `/api/swagger-ui`.
- Панель `/admin` та всі її розділи доступні лише ролі `admin`; невідомі гості переходять до входу, інші ролі отримують 403. Зміни через адмінку також вимагають CSRF-токен.
- На вхід діє ліміт п'ять спроб за хвилину. Листи про запис і новий відгук у development виводяться в лог; для SMTP налаштуйте змінні `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_USE_TLS` та `MAIL_DEFAULT_SENDER`.
- Помилки 403/404/500 мають окремі сторінки; помилки доступу та серверу записуються в журнал застосунку.

## Маршрути користувачів

| Операція | Маршрут | Опис |
| -------- | ------- | ---- |
| Реєстрація | `GET/POST /users/register` | Створення користувача з хешованим паролем |
| Вхід | `GET/POST /users/login` | Перевірка пароля, збереження користувача в сесії |
| Профіль | `GET /users/profile` | Доступ лише після входу |
| Список | `GET /users/list` | Перегляд зареєстрованих користувачів лише після входу |
| Вихід | `POST /users/logout` | Завершення сеансу |

У меню для гостей показуються посилання на вхід і реєстрацію, а для авторизованих користувачів — на профіль і вихід.

## Запуск

### Локально

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
flask --app run.py db upgrade
flask --app run.py run
```

### Docker Compose (web + PostgreSQL + Nginx)

Потрібні Docker Engine та Docker Compose:

```bash
cp .env.example .env
```

Перед запуском заміни `SECRET_KEY` і `POSTGRES_PASSWORD` у `.env` на власні випадкові значення, після чого:

```bash
docker compose up --build -d
docker compose ps
docker compose logs -f web
```

Застосунок доступний на `http://localhost:8081` (або на порту `HTTP_PORT`). Контейнер web застосовує міграції при запуску; дані PostgreSQL і зображення курсів зберігаються у Docker volumes.

Зупинити сервіси, не видаляючи дані:

```bash
docker compose down
```

Змінні SMTP та production-налаштування описані в `.env.example`. За замовчуванням Docker Compose записує сповіщення в лог контейнера web; для відправлення листів встанови `MAIL_DELIVERY=smtp` та параметри SMTP.

GitHub Actions запускає pytest, збирає Docker image та сканує його Trivy на HIGH/CRITICAL-вразливості, для яких уже доступне виправлення. Невиправлені CVE не блокують збірку; CVE-2025-47273 виключено через застарілий запис setuptools у SBOM базового образу: у фінальному образі встановлено setuptools 84.2.1.

## Тести

```bash
python -m pytest -v
```
