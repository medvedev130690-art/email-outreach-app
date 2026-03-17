#!/usr/bin/env python3
"""
Десктопное приложение на Tkinter — без Flet.
Запуск: python3 app_tk.py
"""

import csv
import io
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from pathlib import Path
import threading
from datetime import datetime, timedelta

# Импорты бэкенда
from company_filter import Company, FilterParams, filter_companies
from email_finder import find_company_emails, CompanyContact
from email_sender import SenderConfig, run_campaign

try:
    import yaml
except ImportError:
    yaml = None


def parse_csv(content: str) -> list[Company]:
    out = []
    reader = csv.DictReader(io.StringIO(content))
    for row in reader:
        def g(k):
            v = row.get(k, "").strip()
            return v if v else None

        def gi(k):
            v = g(k)
            return int(v) if v and str(v).isdigit() else None

        domain = g("domain") or g("domain_name")
        if not domain:
            continue
        out.append(
            Company(
                name=g("name") or g("company") or "?",
                domain=domain,
                industry=g("industry"),
                employees_min=gi("employees_min"),
                employees_max=gi("employees_max"),
                country=g("country"),
                city=g("city"),
                tags=[t.strip() for t in (g("tags") or "").split(",") if t.strip()],
            )
        )
    return out


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Company Outreach — рассылка")
        self.root.geometry("800x600")
        self.root.minsize(600, 400)

        self.companies: list[Company] = []
        self.contacts: list[CompanyContact] = []

        self.history_file = Path(__file__).parent / "sent_history.csv"

        # Конфиг
        self.config = {
            "smtp": {
                "host": "smtp.gmail.com",
                "port": "587",
                "username": "",
                "password": "",
                "from_name": "",
                "use_tls": True,
                "delay_seconds": 2,
                "max_per_day": None,
                "max_per_run": None,
            },
            "hunter_key": "",
            "subject": "Partnership — {{company_name}}",
            "body": "Здравствуйте!\n\nПишу в {{company_name}} по поводу сотрудничества.\n\nС уважением",
            "recent_files": [],
            "history": {
                "avoid_duplicates": False,
                "days": 30,
            },
            "senders": [],  # список email-отправителей (без паролей)
        }
        self.load_config()

        self.build_ui()

    def load_config(self):
        cfg_path = Path(__file__).parent / "config.yaml"
        if yaml and cfg_path.exists():
            try:
                with open(cfg_path, encoding="utf-8") as f:
                    cfg = yaml.safe_load(f)
                if cfg:
                    self.config["smtp"] = {**self.config["smtp"], **cfg.get("smtp", {})}
                    self.config["hunter_key"] = cfg.get("hunter_api_key", "")
                    self.config["subject"] = cfg.get("subject", self.config["subject"])
                    self.config["body"] = cfg.get("body", self.config["body"])
                    self.config["recent_files"] = cfg.get("recent_files", []) or []
                    self.config["history"].update(cfg.get("history", {}) or {})
            except Exception:
                pass

    def save_config(self):
        if not yaml:
            return
        cfg_path = Path(__file__).parent / "config.yaml"
        data = {
            # пароль не сохраняем
            "smtp": {
                **self.config["smtp"],
                "password": "",
            },
            "hunter_api_key": self.config["hunter_key"],
            "subject": self.config["subject"],
            "body": self.config["body"],
            "recent_files": self.config.get("recent_files", []),
            "history": self.config.get("history", {}),
            "senders": self.config.get("senders", []),
        }
        try:
            with open(cfg_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(data, f, allow_unicode=True)
        except Exception:
            # Не критично, если не смогли сохранить конфиг
            pass

    def build_ui(self):
        notebook = ttk.Notebook(self.root, padding=5)
        notebook.pack(fill=tk.BOTH, expand=True)

        # Вкладка 1: Данные
        tab_data = ttk.Frame(notebook, padding=10)
        notebook.add(tab_data, text="Данные")

        top_data_frame = ttk.Frame(tab_data)
        top_data_frame.pack(fill=tk.X)
        ttk.Button(top_data_frame, text="Загрузить CSV", command=self.load_csv).pack(side=tk.LEFT)

        # Список недавних файлов
        self.recent_var = tk.StringVar(value="")
        self.recent_combo = ttk.Combobox(top_data_frame, textvariable=self.recent_var, width=50, state="readonly")
        self.recent_combo.pack(side=tk.LEFT, padx=(10, 5))
        ttk.Button(top_data_frame, text="Открыть выбранный", command=self.load_recent_csv).pack(side=tk.LEFT)

        self.status_var = tk.StringVar(value="")
        ttk.Label(tab_data, textvariable=self.status_var).pack(anchor=tk.W, pady=(5, 0))
        self.tree_frame = ttk.Frame(tab_data)
        self.tree_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        columns = ("name", "domain", "industry", "country")
        self.tree = ttk.Treeview(self.tree_frame, columns=columns, show="headings", height=10)
        for c in columns:
            self.tree.heading(c, text=c.capitalize())
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar = ttk.Scrollbar(self.tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        ttk.Label(tab_data, text="Формат: name, domain, industry, country...", foreground="gray").pack(anchor=tk.W)

        # Вкладка 2: Рассылка
        tab_campaign = ttk.Frame(notebook, padding=10)
        notebook.add(tab_campaign, text="Рассылка")
        ttk.Label(tab_campaign, text="Тема:").pack(anchor=tk.W)
        self.subject_entry = ttk.Entry(tab_campaign, width=60)
        self.subject_entry.pack(fill=tk.X, pady=(0, 5))
        self.subject_entry.insert(0, self.config["subject"])
        ttk.Label(tab_campaign, text="Текст ({{company_name}}, {{domain}}, {{email}}):").pack(anchor=tk.W)

        # Кнопка явной вставки из буфера (чтобы раскладка не мешала)
        paste_frame = ttk.Frame(tab_campaign)
        paste_frame.pack(fill=tk.X, pady=(0, 2))
        ttk.Button(
            paste_frame,
            text="Вставить из буфера",
            command=self.paste_body_from_clipboard,
        ).pack(side=tk.LEFT)

        self.body_text = scrolledtext.ScrolledText(tab_campaign, width=70, height=12)
        self.body_text.pack(fill=tk.BOTH, expand=True, pady=5)
        self.body_text.insert(tk.END, self.config["body"])
        # Горячие клавиши вставки для Mac и Windows/Linux
        self.body_text.bind("<Command-v>", lambda e: self.paste_body_from_clipboard())
        self.body_text.bind("<Command-V>", lambda e: self.paste_body_from_clipboard())
        self.body_text.bind("<Control-v>", lambda e: None)  # стандартная вставка и так работает
        self.body_text.bind("<Control-V>", lambda e: None)

        # Вложения
        self.attachments: list[Path] = []
        attach_frame = ttk.Frame(tab_campaign)
        attach_frame.pack(fill=tk.X, pady=(5, 0))
        ttk.Button(attach_frame, text="Прикрепить файл(ы)", command=self.add_attachments).pack(side=tk.LEFT)
        ttk.Button(attach_frame, text="Очистить вложения", command=self.clear_attachments).pack(side=tk.LEFT, padx=(5, 0))
        self.attach_label_var = tk.StringVar(value="Вложений: 0")
        ttk.Label(attach_frame, textvariable=self.attach_label_var).pack(side=tk.LEFT, padx=(10, 0))

        # Вкладка 3: Настройки
        tab_settings = ttk.Frame(notebook, padding=10)
        notebook.add(tab_settings, text="Настройки")
        smtp = self.config["smtp"]
        ttk.Label(tab_settings, text="SMTP — с какого ящика отправлять письма:", font=("", 10, "bold")).pack(anchor=tk.W)

        # Список отправителей
        senders_frame = ttk.Frame(tab_settings)
        senders_frame.pack(fill=tk.X, pady=(0, 5))
        ttk.Label(senders_frame, text="Мои email-отправители:").pack(anchor=tk.W)
        self.sender_var = tk.StringVar(value=smtp.get("username", ""))
        self.senders_combo = ttk.Combobox(
            senders_frame,
            textvariable=self.sender_var,
            width=40,
            state="readonly",
            values=self.config.get("senders", []),
        )
        self.senders_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ttk.Button(
            senders_frame,
            text="Удалить из списка",
            command=self.remove_current_sender,
        ).pack(side=tk.LEFT, padx=(5, 0))

        ttk.Label(tab_settings, text="Email отправителя (можно ввести новый):").pack(anchor=tk.W)
        self.smtp_user = ttk.Entry(tab_settings, width=45)
        self.smtp_user.insert(0, smtp.get("username", ""))
        self.smtp_user.pack(fill=tk.X, pady=(0, 5))
        fr = ttk.Frame(tab_settings)
        fr.pack(fill=tk.X)
        ttk.Label(fr, text="Хост:").pack(side=tk.LEFT, padx=(0, 5))
        self.smtp_host = ttk.Entry(fr, width=25)
        self.smtp_host.insert(0, smtp.get("host", "smtp.gmail.com"))
        self.smtp_host.pack(side=tk.LEFT, padx=(0, 15))
        ttk.Label(fr, text="Порт:").pack(side=tk.LEFT, padx=(0, 5))
        self.smtp_port = ttk.Entry(fr, width=8)
        self.smtp_port.insert(0, str(smtp.get("port", 587)))
        self.smtp_port.pack(side=tk.LEFT)
        ttk.Label(tab_settings, text="Пароль (App Password):").pack(anchor=tk.W)
        self.smtp_pass = ttk.Entry(tab_settings, width=40, show="*")
        self.smtp_pass.insert(0, smtp.get("password", ""))
        self.smtp_pass.pack(fill=tk.X)
        ttk.Label(tab_settings, text="Hunter.io API ключ (опц.):").pack(anchor=tk.W)
        self.hunter_key = ttk.Entry(tab_settings, width=40, show="*")
        self.hunter_key.insert(0, self.config["hunter_key"])
        self.hunter_key.pack(fill=tk.X, pady=(0, 10))

        # Лимиты отправки
        ttk.Label(tab_settings, text="Лимиты отправки:", font=("", 10, "bold")).pack(anchor=tk.W, pady=(10, 0))
        limits_frame = ttk.Frame(tab_settings)
        limits_frame.pack(fill=tk.X)

        ttk.Label(limits_frame, text="Пауза между письмами (сек):").pack(side=tk.LEFT)
        self.delay_entry = ttk.Entry(limits_frame, width=6)
        self.delay_entry.insert(0, str(self.config["smtp"].get("delay_seconds", 2)))
        self.delay_entry.pack(side=tk.LEFT, padx=(5, 20))

        ttk.Label(limits_frame, text="Макс. писем за запуск:").pack(side=tk.LEFT)
        self.max_run_entry = ttk.Entry(limits_frame, width=6)
        max_run_default = self.config["smtp"].get("max_per_run")
        self.max_run_entry.insert(0, "" if max_run_default is None else str(max_run_default))
        self.max_run_entry.pack(side=tk.LEFT, padx=(5, 0))

        # История / повторы
        history = self.config.get("history", {})
        self.avoid_dup_var = tk.BooleanVar(value=history.get("avoid_duplicates", False))
        self.history_days_var = tk.StringVar(value=str(history.get("days", 30)))

        hist_frame = ttk.Frame(tab_settings)
        hist_frame.pack(fill=tk.X, pady=(10, 0))
        self.avoid_dup_check = ttk.Checkbutton(
            hist_frame,
            text="Не слать повторно по этой теме за последние N дней",
            variable=self.avoid_dup_var,
        )
        self.avoid_dup_check.pack(side=tk.LEFT)
        self.history_days_entry = ttk.Entry(hist_frame, width=4, textvariable=self.history_days_var)
        self.history_days_entry.pack(side=tk.LEFT, padx=(5, 0))

        # Вкладка 4: Запуск
        tab_run = ttk.Frame(notebook, padding=10)
        notebook.add(tab_run, text="Запуск")
        btn_frame = ttk.Frame(tab_run)
        btn_frame.pack(fill=tk.X)
        ttk.Button(btn_frame, text="Найти email", command=self.do_find).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_frame, text="Отправить рассылку", command=self.do_send).pack(side=tk.LEFT)

        # Прогресс отправки
        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_label_var = tk.StringVar(value="Прогресс: 0 / 0")
        prog_frame = ttk.Frame(tab_run)
        prog_frame.pack(fill=tk.X, pady=(10, 5))
        self.progress_bar = ttk.Progressbar(prog_frame, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))
        ttk.Label(prog_frame, textvariable=self.progress_label_var).pack(side=tk.LEFT)

        ttk.Label(tab_run, text="Лог:").pack(anchor=tk.W)
        self.log_text = scrolledtext.ScrolledText(tab_run, width=80, height=15)
        self.log_text.pack(fill=tk.BOTH, expand=True, pady=5)

    def log(self, msg: str):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)
        self.root.update_idletasks()

    def update_progress(self, sent: int, total: int):
        # Безопасно обновляем из фонового потока через after
        def _update():
            if total <= 0:
                self.progress_var.set(0)
                self.progress_label_var.set("Прогресс: 0 / 0")
            else:
                pct = sent / total * 100
                self.progress_var.set(pct)
                self.progress_label_var.set(f"Прогресс: {sent} / {total}")
        self.root.after(0, _update)

    def paste_body_from_clipboard(self):
        """Вставить текст из буфера обмена в поле письма, независимо от раскладки и хоткеев."""
        try:
            data = self.root.clipboard_get()
        except Exception:
            return
        # Заменяем текущий текст на содержимое буфера
        self.body_text.delete("1.0", tk.END)
        self.body_text.insert(tk.END, data)

    def add_attachments(self):
        paths = filedialog.askopenfilenames(
            title="Выберите файлы для вложения",
            filetypes=[("Все файлы", "*.*"), ("PDF", "*.pdf"), ("Изображения", "*.png;*.jpg;*.jpeg")],
        )
        if not paths:
            return
        for p in paths:
            path = Path(p)
            if path not in self.attachments:
                self.attachments.append(path)
        self.attach_label_var.set(f"Вложений: {len(self.attachments)}")

    def clear_attachments(self):
        self.attachments.clear()
        self.attach_label_var.set("Вложений: 0")

    def remove_current_sender(self):
        current = self.sender_var.get().strip()
        if not current:
            return
        senders = self.config.get("senders", [])
        if current in senders:
            senders.remove(current)
            self.config["senders"] = senders
            self.save_config()
            self.senders_combo["values"] = senders
            if senders:
                self.sender_var.set(senders[0])
                self.smtp_user.delete(0, tk.END)
                self.smtp_user.insert(0, senders[0])
            else:
                self.sender_var.set("")
                self.smtp_user.delete(0, tk.END)

    def _update_recent_files(self, path: str):
        path_str = str(Path(path).resolve())
        recent = self.config.get("recent_files", [])
        if path_str in recent:
            recent.remove(path_str)
        recent.insert(0, path_str)
        # ограничиваем список, например, 10 файлами
        self.config["recent_files"] = recent[:10]
        self.save_config()
        # Обновляем комбобокс
        if hasattr(self, "recent_combo"):
            self.recent_combo["values"] = self.config["recent_files"]
            if self.config["recent_files"]:
                self.recent_var.set(self.config["recent_files"][0])

    def load_recent_csv(self):
        path = self.recent_var.get().strip()
        if not path:
            return
        if not Path(path).exists():
            messagebox.showerror("Ошибка", f"Файл не найден: {path}")
            return
        self._load_csv_from_path(path)

    def _load_csv_from_path(self, path: str):
        try:
            text = Path(path).read_text(encoding="utf-8", errors="ignore")

            # Разбираем компании (name, domain и т.п.)
            self.companies = parse_csv(text)

            # Если в CSV есть столбец email — сразу готовим контакты для рассылки
            self.contacts.clear()
            reader = csv.DictReader(io.StringIO(text))
            manual_emails = 0
            emails_only: list[str] = []
            for row in reader:
                email = (row.get("email") or row.get("Email") or row.get("e-mail") or "").strip()
                if not email:
                    continue
                name = (row.get("name") or row.get("company") or "").strip() or email
                domain = (row.get("domain") or row.get("domain_name") or "").strip()
                self.contacts.append(
                    CompanyContact(
                        domain=domain,
                        company_name=name,
                        email=email,
                        confidence=100,
                        source="manual",
                    )
                )
                emails_only.append(email)
                manual_emails += 1

            # Если файл был только с email (без доменов) — создаём компании из email,
            # чтобы они отображались в таблице.
            if not self.companies and emails_only:
                self.companies = [
                    Company(name=e, domain="") for e in emails_only
                ]

            # Обновляем таблицу компаний
            for item in self.tree.get_children():
                self.tree.delete(item)
            for c in self.companies[:100]:
                self.tree.insert("", tk.END, values=(c.name[:25], c.domain[:30], c.industry or "-", c.country or "-"))
            if len(self.companies) > 100:
                self.tree.insert("", tk.END, values=(f"... и ещё {len(self.companies) - 100}", "", "", ""))

            if manual_emails:
                self.status_var.set(f"Загружено {len(self.companies)} компаний, email в файле: {manual_emails}")
                self.log(f"Из CSV загружено готовых email: {manual_emails}")
            else:
                self.status_var.set(f"Загружено {len(self.companies)} компаний (email нет, можно нажать 'Найти email')")

            self._update_recent_files(path)
        except Exception as e:
            messagebox.showerror("Ошибка", str(e))

    def load_csv(self):
        path = filedialog.askopenfilename(
            title="Выберите CSV",
            filetypes=[("CSV", "*.csv"), ("Все", "*.*")]
        )
        if not path:
            return
        self._load_csv_from_path(path)

    def do_find(self):
        if not self.companies:
            messagebox.showwarning("Внимание", "Сначала загрузите CSV")
            return

        def run():
            try:
                self.log("Поиск email...")
                hunter = self.hunter_key.get().strip()
                self.contacts.clear()
                for c in self.companies:
                    found = find_company_emails(c.domain, c.name, hunter, use_pattern_fallback=True)
                    if found:
                        best = max(found, key=lambda x: x.confidence)
                        best.company_name = c.name
                        self.contacts.append(best)
                self.log(f"Найдено контактов: {len(self.contacts)}")
                self.status_var.set(f"Найдено {len(self.contacts)} email")
                messagebox.showinfo("Готово", f"Найдено {len(self.contacts)} email")
            except Exception as e:
                self.log(f"Ошибка: {e}")
                messagebox.showerror("Ошибка", str(e))

        threading.Thread(target=run, daemon=True).start()

    def do_send(self):
        if not self.contacts:
            messagebox.showwarning("Внимание", "Сначала найдите email")
            return
        # Берём email отправителя: если в поле ввели новый — он имеет приоритет
        user = self.smtp_user.get().strip() or self.sender_var.get().strip()
        pas = self.smtp_pass.get().strip()
        if not user or not pas:
            messagebox.showwarning("Внимание", "Заполните SMTP (email и пароль)")
            return

        subject = self.subject_entry.get() or "Partnership — {{company_name}}"
        body = self.body_text.get("1.0", tk.END) or "Hello {{company_name}}"

        def run():
            try:
                cfg = self.config["smtp"]
                # Обновляем лимиты из полей UI
                try:
                    cfg["delay_seconds"] = float(self.delay_entry.get() or cfg.get("delay_seconds", 2))
                except ValueError:
                    cfg["delay_seconds"] = 2
                max_run_txt = self.max_run_entry.get().strip()
                cfg["max_per_run"] = int(max_run_txt) if max_run_txt.isdigit() else None

                # Сохраняем отправителя в список (без пароля)
                senders = self.config.get("senders", [])
                if user not in senders:
                    senders.insert(0, user)
                    self.config["senders"] = senders[:10]
                self.config["smtp"]["username"] = user
                self.config["smtp"]["host"] = self.smtp_host.get() or "smtp.gmail.com"
                self.config["smtp"]["port"] = self.smtp_port.get() or "587"
                self.save_config()

                # Обновляем комбобокс отправителей
                def _update_senders_ui():
                    self.senders_combo["values"] = self.config.get("senders", [])
                    self.sender_var.set(user)
                self.root.after(0, _update_senders_ui)

                sc = SenderConfig(
                    host=self.smtp_host.get() or "smtp.gmail.com",
                    port=int(self.smtp_port.get() or 587),
                    username=user,
                    password=pas,
                    use_tls=True,
                    from_name=cfg.get("from_name", ""),
                )
                self.log("Отправка...")
                # Ограничиваем количество писем за запуск, если указано
                contacts = self.contacts

                # Фильтрация по истории (не слать повторно)
                avoid = self.avoid_dup_var.get()
                days_txt = self.history_days_var.get().strip()
                try:
                    days_val = int(days_txt) if days_txt else self.config["history"].get("days", 30)
                except ValueError:
                    days_val = self.config["history"].get("days", 30)
                self.config["history"]["avoid_duplicates"] = avoid
                self.config["history"]["days"] = days_val
                self.save_config()

                if avoid and self.history_file.exists():
                    cutoff = datetime.now() - timedelta(days=days_val)
                    to_skip = set()
                    try:
                        with open(self.history_file, encoding="utf-8") as f:
                            r = csv.DictReader(f)
                            for row in r:
                                try:
                                    sent_time = datetime.fromisoformat(row.get("sent_at", ""))
                                except Exception:
                                    continue
                                if sent_time >= cutoff and row.get("subject", "") == subject:
                                    to_skip.add((row.get("email", "") or "").strip().lower())
                    except Exception:
                        to_skip = set()

                    if to_skip:
                        contacts = [c for c in contacts if c.email.strip().lower() not in to_skip]

                if cfg.get("max_per_run"):
                    contacts = contacts[: cfg["max_per_run"]]

                # Ручной прогон с обновлением прогресса
                total = len(contacts)
                sent_ok = 0
                self.update_progress(0, total)

                for idx, c in enumerate(contacts, start=1):
                    # Один контакт в отдельный список для повторного использования run_campaign
                    results = run_campaign(
                        config=sc,
                        contacts=[c],
                        subject_template=subject,
                        body_template=body,
                        delay_seconds=float(cfg.get("delay_seconds", 2)),
                        max_per_day=None,
                        attachments=self.attachments,
                    )
                    if results and results[0].success:
                        sent_ok += 1
                        # Записываем в историю
                        try:
                            file_exists = self.history_file.exists()
                            with open(self.history_file, "a", encoding="utf-8", newline="") as f:
                                w = csv.writer(f)
                                if not file_exists:
                                    w.writerow(["email", "subject", "sent_at"])
                                w.writerow([c.email, subject, datetime.now().isoformat()])
                        except Exception:
                            pass
                    # Обновляем прогресс
                    self.update_progress(idx, total)

                self.log(f"Готово: отправлено {sent_ok}, ошибок {total - sent_ok}")
                messagebox.showinfo("Готово", f"Отправлено {sent_ok} из {total}")
            except Exception as e:
                self.log(f"Ошибка: {e}")
                messagebox.showerror("Ошибка", str(e))

        threading.Thread(target=run, daemon=True).start()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()
