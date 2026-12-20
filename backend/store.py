import contextlib
import hashlib
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.environ.get('TASKFLOW_RUNTIME', str(ROOT / '.runtime')))
DATABASE = RUNTIME / 'taskflow.sqlite3'


def encode(value):
    return json.dumps(value, ensure_ascii=False)


@contextlib.contextmanager
def connect(write=False):
    db = sqlite3.connect(str(DATABASE), timeout=20)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA busy_timeout=20000')
    try:
        if write:
            db.execute('BEGIN IMMEDIATE')
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def one(db, sql, args=()):
    row = db.execute(sql, args).fetchone()
    return dict(row) if row else None


def rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args).fetchall()]


def insert(db, table, values):
    columns = ','.join(values)
    marks = ','.join('?' for _ in values)
    return db.execute(f'INSERT INTO {table} ({columns}) VALUES ({marks})', tuple(values.values())).lastrowid


def update(db, table, record_id, values):
    columns = ','.join(key + '=?' for key in values)
    db.execute(f'UPDATE {table} SET {columns} WHERE id=?', (*values.values(), record_id))


def password_digest(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 320_000).hex()


def initialize():
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with connect() as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript((ROOT / 'backend/schema.sql').read_text())
    with connect(True) as db:
        # Existing local workspaces keep their tasks, messages and sessions.
        message_columns = {column['name'] for column in db.execute('PRAGMA table_info(messages)')}
        for name, declaration in [('card_patch', "TEXT NOT NULL DEFAULT '{}'"),
                                  ('card_base_version', 'INTEGER'),
                                  ('card_state', "TEXT NOT NULL DEFAULT ''")]:
            if name not in message_columns:
                db.execute(f'ALTER TABLE messages ADD COLUMN {name} {declaration}')
        if one(db, 'SELECT id FROM users LIMIT 1'):
            return
        credentials = {}
        for login, name, role in [('manager', 'Менеджер', 'manager'), ('developer', 'Разработчик', 'developer'), ('admin', 'Администратор', 'admin')]:
            password = secrets.token_urlsafe(18)
            salt = secrets.token_hex(24)
            uid = insert(db, 'users', dict(login=login, name=name, role=role, salt=salt, password_hash=password_digest(password, salt)))
            credentials[login] = password
        project = insert(db, 'projects', dict(name='Лаборатория разработки', code='LAB', description='Сопровождение задач от требований до результата.'))
        for user in rows(db, 'SELECT id FROM users'):
            insert(db, 'memberships', dict(project_id=project, user_id=user['id']))
        manager = one(db, "SELECT id FROM users WHERE login='manager'")['id']
        now = time.time()
        for title, body, source in [
            ('Обзор продукта', 'Это самостоятельная учебная система Taskflow. Менеджер уточняет требования в черновике. После уточнения он создаёт задачу и вручную назначает разработчика. Разработчик обсуждает реализацию с Codex, принимает план и регистрирует затраченное время.', 'Согласованный рабочий процесс лабораторной.'),
            ('Архитектура системы', 'Интерфейс Taskflow работает в браузере. Собственный сервер Python хранит задачи, обсуждения и знания в SQLite. Локальный обработчик вызывает установленный Codex CLI. Помощник возвращает текст. Изменения задач и принятие решений выполняют пользователи.', 'Реализация самостоятельной системы Taskflow.'),
            ('Правила измерения', 'Прогноз трудозатрат задаётся минимумом, наиболее вероятным временем и максимумом. Ожидаемое время = (минимум + 4 × обычно + максимум) / 6. Факт считается по записям времени. Календарное время и ожидания показываются отдельно. Причины дефектов подтверждает человек. Период наблюдения качества — 14 дней после завершения.', 'Правила учебной системы. Нормативы производительности не заданы.')]:
            page = insert(db, 'knowledge', dict(project_id=project, title=title, body=body, source=source, owner_id=manager, updated_at=now))
            insert(db, 'knowledge_versions', dict(page_id=page, version=1, title=title, body=body, source=source, author_id=manager, at=now))
        insert(db, 'tasks', dict(project_id=project, manager_id=manager, title='Учебный пример: повторная отправка заявки', goal='Проверить уточнение неполных требований с Codex.', requirements='Пользователь отправляет заявку через форму. Повторное нажатие кнопки не должно создавать дубликаты.', acceptance='При двойном нажатии создаётся одна заявка.', constraints_text='Учебный пример. Архитектура сервиса заявок пока не описана.', created_at=now))
        path = RUNTIME / 'credentials.json'
        path.write_text(encode(credentials))
        path.chmod(0o600)
    DATABASE.chmod(0o600)
