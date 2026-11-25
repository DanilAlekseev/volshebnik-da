# DAVOLSHEBNIK — Волшебник драгоценных подарков

Django 5.2 / PostgreSQL 16. Исходники существующего сайта и изолированной новой главной.

- `main` — снимок сайта davolshebnik.ru от 25.11.2026, с отдельной конфигурацией для локальной разработки.
- `feature/home-approved-v4` — новая главная по утверждённому PDF и восьми сценам v4. Она ещё не заменяет главную рабочего сайта.

Для работы над новой главной сначала: `git switch feature/home-approved-v4`.

## Быстрый запуск

Нужны Python 3.12, Git и Docker с Compose (на Windows — Docker Desktop).

```sh
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell вместо предыдущей строки:
# .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock.txt
```

Скопировать `.env.example` в `.env`, затем:

```sh
docker compose up -d --wait db
python scripts/dev.py setup
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

Открыть http://127.0.0.1:8000/ , админка http://127.0.0.1:8000/admin/ . Пользователя админки создаёт сам разработчик; общего пароля в проекте нет.

`setup` загружает только каталог (68 записей, 60 видимых, 94 изображения) и копирует публичные фотографии. Клиентов, обращений, заказов, закрытых документов и паролей сервера в репозитории нет. Повторный setup не перезаписывает существующие модели в локальной БД.

## Локальные письма

SMTP и RetailCRM выключены конфигурацией разработки. Письма сохраняются в `.runtime/mail-capture/`; реальной доставки нет. Использовать вымышленные адреса `example.com`. На `main` для исходной очереди предусмотрены `manager+client1@example.com` и `manager+client2@example.com`; после запроса ссылки выполнить `python scripts/dev.py mail` и открыть сохранённое `.eml`. В новой главной ссылка сразу появляется в локальном перехватчике `/review/mailbox/`.

## Проверки и работа

```sh
python manage.py check
python manage.py test shop.test_catalog_editorial shop.test_club_v2 shop.test_photo_refinement --noinput
```

Не запускайте две ветки на одной и той же базе после независимых правок миграций. Для отдельной базы используйте имя с префиксом `volshebnik_dev`, меняя его в `.env`. Новая главная добавляет миграцию 0014; не откатывайте её удалением таблиц при обычном переключении веток. Лучше отдельный clone/worktree с собственной БД.

[Передача проекта и границы версий](docs/HANDOFF.md) · [Архитектура](docs/project/ARCHITECTURE.md) · [Недостающие бизнес-данные](docs/project/OWNER_INPUTS.md).

Рабочий сайт не публикуется автоматически из GitHub. Серверные настройки и ключи надо настраивать отдельно; локальные settings не предназначены для публикации.

## Проверка новой главной

В этой ветке главная новая. `/review/mailbox/` — локальный перехватчик писем; `/review/journal/` — счётчики черновиков, заявок и участия. Они доступны только в локальной среде.

```sh
python manage.py test shop.test_home_review --noinput
```

Восемь сцен и reduced motion уже реализованы. Файлы в `design/prototype-v4` — исходный демонстрационный прототип, не приложение с реальной почтой. Главная и серверные сценарии реализованы в `templates/shop/home_approved.html`, `static/home-approved.*`, `shop/review_flow.py`. `config/review_settings.py` здесь переносимый alias локальных настроек, а не настройки нашего сервера.
