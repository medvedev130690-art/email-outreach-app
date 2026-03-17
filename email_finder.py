"""
Модуль поиска email компаний по домену.
Поддерживает Hunter.io API и fallback на паттерны.
"""

import re
import requests
from typing import Optional
from dataclasses import dataclass


@dataclass
class CompanyContact:
    """Контакт компании."""
    domain: str
    company_name: str
    email: str
    confidence: int  # 0-100
    source: str  # 'hunter' | 'pattern'


def find_email_hunter(domain: str, api_key: str, company_name: str = "") -> list[CompanyContact]:
    """
    Поиск email через Hunter.io API.
    Бесплатный план: 25 запросов/месяц.
    """
    if not api_key or api_key == "your-hunter-api-key":
        return []
    
    url = "https://api.hunter.io/v2/domain-search"
    params = {
        "domain": domain,
        "api_key": api_key,
        "limit": 10
    }
    if company_name:
        params["company"] = company_name
    
    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json().get("data", {})
        emails = data.get("emails", [])
        
        return [
            CompanyContact(
                domain=domain,
                company_name=company_name or data.get("organization", ""),
                email=e["value"],
                confidence=e.get("confidence", 0),
                source="hunter"
            )
            for e in emails
        ]
    except Exception:
        return []


def _generate_common_emails(domain: str) -> list[str]:
    """Генерирует типичные email по домену (info@, contact@ и т.д.)."""
    domain = domain.lower().strip()
    if not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", domain):
        return []
    
    prefixes = [
        "info", "contact", "hello", "support", "sales",
        "office", "admin", "mail", "inbox", "team"
    ]
    return [f"{p}@{domain}" for p in prefixes]


def find_email_pattern(domain: str, company_name: str = "") -> list[CompanyContact]:
    """
    Fallback: возвращает типичные email-адреса по домену.
    Без проверки существования — нужна валидация при отправке.
    """
    emails = _generate_common_emails(domain)
    return [
        CompanyContact(
            domain=domain,
            company_name=company_name,
            email=email,
            confidence=50,
            source="pattern"
        )
        for email in emails[:5]  # топ-5 наиболее вероятных
    ]


def find_company_emails(
    domain: str,
    company_name: str = "",
    hunter_api_key: Optional[str] = None,
    use_pattern_fallback: bool = True
) -> list[CompanyContact]:
    """
    Основная функция: ищет email компании.
    Сначала Hunter.io, при отсутствии ключа/результатов — паттерны.
    """
    contacts = []
    
    if hunter_api_key:
        contacts = find_email_hunter(domain, hunter_api_key, company_name)
    
    if not contacts and use_pattern_fallback:
        contacts = find_email_pattern(domain, company_name)
    
    return contacts
