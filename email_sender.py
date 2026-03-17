"""
Модуль email-рассылки с поддержкой шаблонов и вложений.
"""

import smtplib
import time
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from dataclasses import dataclass
from typing import Optional, Iterable
from pathlib import Path
import re

from email_finder import CompanyContact


@dataclass
class SendResult:
    """Результат отправки."""

    email: str
    company: str
    success: bool
    error: Optional[str] = None


@dataclass
class SenderConfig:
    """Настройки SMTP."""

    host: str
    port: int
    username: str
    password: str
    use_tls: bool = True
    from_name: str = ""


def render_template(template: str, vars_dict: dict) -> str:
    """Подставляет переменные в шаблон. Формат: {{variable}}.

    Плюс преобразует markdown-ссылки вида [текст](https://example.com)
    в HTML-ссылки <a href="...">текст</a>, чтобы они были кликабельными.
    """

    result = template
    for key, value in vars_dict.items():
        result = result.replace(f"{{{{{key}}}}}", str(value))

    # Преобразование markdown-ссылок в HTML
    md_link_pattern = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")

    def _md_to_html(match: re.Match) -> str:
        text = match.group(1)
        url = match.group(2)
        return f'<a href="{url}">{text}</a>'

    result = md_link_pattern.sub(_md_to_html, result)
    return result


def send_email(
    config: SenderConfig,
    to_email: str,
    subject: str,
    body: str,
    body_text: Optional[str] = None,
    is_html: bool = True,
    attachments: Optional[Iterable[Path]] = None,
) -> tuple[bool, Optional[str]]:
    """
    Отправляет одно письмо.
    Возвращает (success, error_message).
    """

    msg = MIMEMultipart()
    msg["Subject"] = subject
    msg["From"] = (
        f"{config.from_name} <{config.username}>" if config.from_name else config.username
    )
    msg["To"] = to_email

    if body_text:
        msg.attach(MIMEText(body_text, "plain", "utf-8"))
    msg.attach(MIMEText(body, "html" if is_html else "plain", "utf-8"))

    # Вложения
    if attachments:
        for p in attachments:
            try:
                path = Path(p)
                if not path.exists():
                    continue
                with open(path, "rb") as f:
                    part = MIMEApplication(f.read(), Name=path.name)
                part["Content-Disposition"] = f'attachment; filename="{path.name}"'
                msg.attach(part)
            except Exception:
                # Не падаем из-за одного неудачного вложения
                continue

    try:
        with smtplib.SMTP(config.host, config.port, timeout=30) as server:
            if config.use_tls:
                server.starttls()
            server.login(config.username, config.password)
            server.sendmail(config.username, to_email, msg.as_string())
        return True, None
    except Exception as e:
        return False, str(e)


def run_campaign(
    config: SenderConfig,
    contacts: list[CompanyContact],
    subject_template: str,
    body_template: str,
    delay_seconds: float = 2.0,
    max_per_day: Optional[int] = None,
    attachments: Optional[Iterable[Path]] = None,
) -> list[SendResult]:
    """
    Запускает рассылку по списку контактов.

    Шаблоны поддерживают переменные:
    {{company_name}}, {{domain}}, {{email}}
    """

    results: list[SendResult] = []
    sent = 0

    for c in contacts:
        if max_per_day and sent >= max_per_day:
            break

        vars_dict = {
            "company_name": c.company_name or c.domain,
            "domain": c.domain,
            "email": c.email,
        }

        subject = render_template(subject_template, vars_dict)
        body = render_template(body_template, vars_dict)

        # Если есть HTML-теги или ссылки <a>, шлём как HTML
        is_html = (
            "<html" in body.lower()
            or "<p" in body.lower()
            or "<div" in body.lower()
            or "<a " in body.lower()
        )

        success, err = send_email(
            config,
            c.email,
            subject,
            body,
            is_html=is_html,
            attachments=attachments,
        )
        results.append(
            SendResult(
                email=c.email,
                company=c.company_name,
                success=success,
                error=err,
            )
        )

        if success:
            sent += 1

        if delay_seconds > 0:
            time.sleep(delay_seconds)

    return results

