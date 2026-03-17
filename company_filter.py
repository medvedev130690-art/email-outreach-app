"""
Фильтрация компаний по параметрам.
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Company:
    """Компания с параметрами для фильтрации."""
    name: str
    domain: str
    industry: Optional[str] = None
    employees_min: Optional[int] = None
    employees_max: Optional[int] = None
    country: Optional[str] = None
    city: Optional[str] = None
    revenue: Optional[str] = None  # e.g. "1M-10M"
    tags: list[str] = field(default_factory=list)


@dataclass 
class FilterParams:
    """Параметры фильтрации."""
    industries: Optional[list[str]] = None
    employees_min: Optional[int] = None
    employees_max: Optional[int] = None
    countries: Optional[list[str]] = None
    cities: Optional[list[str]] = None
    exclude_domains: Optional[list[str]] = None
    include_tags: Optional[list[str]] = None


def _normalize(s: Optional[str]) -> str:
    if s is None:
        return ""
    return str(s).lower().strip()


def filter_companies(companies: list[Company], params: FilterParams) -> list[Company]:
    """Фильтрует список компаний по заданным параметрам."""
    result = []
    
    for c in companies:
        # Исключённые домены
        if params.exclude_domains:
            domain_lower = c.domain.lower()
            if any(ex in domain_lower for ex in params.exclude_domains):
                continue
        
        # Индустрия
        if params.industries:
            c_ind = _normalize(c.industry)
            if not any(_normalize(ind) in c_ind for ind in params.industries):
                continue
        
        # Численность
        if params.employees_min is not None and c.employees_max is not None:
            if c.employees_max < params.employees_min:
                continue
        if params.employees_max is not None and c.employees_min is not None:
            if c.employees_min > params.employees_max:
                continue
        if params.employees_min is not None and c.employees_min is None and c.employees_max is None:
            continue
        if params.employees_max is not None and c.employees_min is None and c.employees_max is None:
            continue
        
        # Страна
        if params.countries:
            c_country = _normalize(c.country)
            if c_country and not any(_normalize(cnt) in c_country for cnt in params.countries):
                continue
        
        # Город
        if params.cities:
            c_city = _normalize(c.city)
            if c_city and not any(_normalize(ct) in c_city for ct in params.cities):
                continue
        
        # Теги
        if params.include_tags:
            c_tags = {_normalize(t) for t in c.tags}
            if not any(_normalize(t) in c_tags for t in params.include_tags):
                continue
        
        result.append(c)
    
    return result
