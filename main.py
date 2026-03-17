#!/usr/bin/env python3
"""
Парсинг email компаний по параметрам + email рассылка.

Использование:
  1. Подготовьте CSV с компаниями (companies.csv)
  2. Скопируйте config.example.yaml в config.yaml
  3. python main.py find   — найти email
  4. python main.py send   — отправить рассылку
  5. python main.py run    — найти + отправить
"""

import csv
import sys
from pathlib import Path

from company_filter import Company, FilterParams, filter_companies
from email_finder import find_company_emails, CompanyContact
from email_sender import SenderConfig, run_campaign, SendResult


def load_config():
    """Загружает config.yaml."""
    try:
        import yaml
    except ImportError:
        print("Установите PyYAML: pip install pyyaml")
        sys.exit(1)
    
    config_path = Path(__file__).parent / "config.yaml"
    if not config_path.exists():
        config_path = Path(__file__).parent / "config.example.yaml"
    
    with open(config_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_companies_from_csv(path: str = "companies.csv") -> list[Company]:
    """Загружает компании из CSV."""
    companies = []
    filepath = Path(__file__).parent / path
    
    if not filepath.exists():
        print(f"Создайте файл {path} с колонками: name, domain, industry, employees_min, employees_max, country, city")
        return []
    
    with open(filepath, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            def get(key):
                v = row.get(key, "").strip()
                return v if v else None
            
            def get_int(key):
                v = get(key)
                return int(v) if v and v.isdigit() else None
            
            companies.append(Company(
                name=get("name") or get("company") or "?",
                domain=get("domain") or "",
                industry=get("industry"),
                employees_min=get_int("employees_min"),
                employees_max=get_int("employees_max"),
                country=get("country"),
                city=get("city"),
                tags=[t.strip() for t in (get("tags") or "").split(",") if t.strip()]
            ))
    
    # Убираем без домена
    return [c for c in companies if c.domain]


def find_emails(companies: list[Company], config: dict) -> list[CompanyContact]:
    """Находит email для списка компаний."""
    hunter_key = config.get("hunter_api_key") or ""
    contacts = []
    
    for c in companies:
        found = find_company_emails(
            domain=c.domain,
            company_name=c.name,
            hunter_api_key=hunter_key,
            use_pattern_fallback=True
        )
        if found:
            # Берём лучший по confidence
            best = max(found, key=lambda x: x.confidence)
            best.company_name = c.name
            contacts.append(best)
    
    return contacts


def run_find(config: dict):
    """Команда: найти email."""
    companies = load_companies_from_csv()
    if not companies:
        return
    
    params = FilterParams(
        industries=config.get("filters", {}).get("industries"),
        employees_min=config.get("filters", {}).get("employees_min"),
        employees_max=config.get("filters", {}).get("employees_max"),
        countries=config.get("filters", {}).get("countries"),
        cities=config.get("filters", {}).get("cities"),
        exclude_domains=config.get("filters", {}).get("exclude_domains"),
    )
    filtered = filter_companies(companies, params)
    
    print(f"Компаний в CSV: {len(companies)}, после фильтра: {len(filtered)}")
    
    contacts = find_emails(filtered, config)
    
    # Сохраняем в contacts.csv
    out_path = Path(__file__).parent / "contacts.csv"
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["company", "domain", "email", "confidence", "source"])
        for c in contacts:
            w.writerow([c.company_name, c.domain, c.email, c.confidence, c.source])
    
    print(f"Найдено контактов: {len(contacts)}, сохранено в {out_path}")


def run_send(config: dict):
    """Команда: отправить рассылку."""
    contacts_path = Path(__file__).parent / "contacts.csv"
    if not contacts_path.exists():
        print("Сначала выполните: python main.py find")
        return
    
    contacts = []
    with open(contacts_path, encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            contacts.append(CompanyContact(
                domain=row.get("domain", ""),
                company_name=row.get("company", ""),
                email=row.get("email", ""),
                confidence=int(row.get("confidence", 0)),
                source=row.get("source", "")
            ))
    
    smtp = config.get("smtp", {})
    campaign = config.get("campaign", {})
    
    sender_config = SenderConfig(
        host=smtp.get("host", "smtp.gmail.com"),
        port=smtp.get("port", 587),
        username=smtp.get("username", ""),
        password=smtp.get("password", ""),
        use_tls=smtp.get("use_tls", True),
        from_name=smtp.get("from_name", "")
    )
    
    subject = config.get("subject", "Partnership with {{company_name}}")
    body = config.get("body", "Hello {{company_name}},\n\n...")
    
    template_path = Path(__file__).parent / "template.html"
    if template_path.exists():
        body = template_path.read_text(encoding="utf-8")
    
    print(f"Отправка на {len(contacts)} контактов...")
    results = run_campaign(
        config=sender_config,
        contacts=contacts,
        subject_template=subject,
        body_template=body,
        delay_seconds=campaign.get("delay_seconds", 2),
        max_per_day=campaign.get("max_per_day")
    )
    
    ok = sum(1 for r in results if r.success)
    fail = len(results) - ok
    print(f"Готово: отправлено {ok}, ошибок {fail}")
    
    if fail > 0:
        for r in results:
            if not r.success:
                print(f"  {r.email}: {r.error}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        print("\nКоманды: find | send | run")
        sys.exit(0)
    
    cmd = sys.argv[1].lower()
    config = load_config()
    
    if cmd == "find":
        run_find(config)
    elif cmd == "send":
        run_send(config)
    elif cmd == "run":
        run_find(config)
        run_send(config)
    else:
        print("Неизвестная команда:", cmd)


if __name__ == "__main__":
    main()
