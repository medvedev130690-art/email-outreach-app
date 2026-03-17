# Company Outreach — парсинг email и рассылка

Приложение для поиска email компаний по параметрам и массовой email-рассылки.

## Десктопное приложение (рекомендуется)

```bash
pip install -r requirements.txt
flet run app_desktop.py
```

Откроется окно с вкладками: **Данные** (загрузка CSV), **Рассылка** (текст письма), **Настройки** (SMTP), **Запуск** (кнопки найти/отправить).

Сборка в .app/.exe: `flet build macos` или `flet build windows` — см. BUILD.md.

---

## CLI (командная строка)

### Установка

```bash
cd company_outreach
pip install -r requirements.txt
```

## Настройка

1. Скопируйте `config.example.yaml` в `config.yaml` (или отредактируйте `config.yaml`)
2. Заполните SMTP (Gmail, Yandex и т.д.)
3. Опционально: API-ключ Hunter.io для точного поиска email

## Подготовка списка компаний

Файл `companies.csv` с колонками:

| Колонка | Описание |
|---------|----------|
| name | Название компании |
| domain | Домен (example.com) |
| industry | Индустрия |
| employees_min | Мин. численность |
| employees_max | Макс. численность |
| country | Страна |
| city | Город |

## Команды

```bash
# Найти email по списку компаний
python main.py find

# Отправить рассылку (использует contacts.csv после find)
python main.py send

# Найти + отправить
python main.py run
```

## Фильтры

В `config.yaml` в секции `filters` задайте:

- `industries` — список индустрий (оставить только их)
- `employees_min` / `employees_max` — диапазон численности
- `countries` / `cities` — география
- `exclude_domains` — домены для исключения

## Шаблон письма

Редактируйте `template.html` или задайте `subject` и `body` в config.

Переменные: `{{company_name}}`, `{{domain}}`, `{{email}}`

## Важно

- Соблюдайте GDPR/CAN-SPAM и получайте согласие где требуется
- Используйте `delay_seconds` и `max_per_day` для защиты от блокировок
- Для Gmail нужен [App Password](https://support.google.com/accounts/answer/185833)
