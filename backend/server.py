import argparse
import hashlib
import hmac
import http.cookies
import json
import mimetypes
import os
import re
import secrets
import signal
import sqlite3
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from assistant import CodexWorker
from domain import Problem, Workspace, integer, public_user, require
from store import ROOT, RUNTIME, connect, initialize, one, password_digest, insert, encode

COOKIE = 'taskflow_session'
FAILURES = {}
FAILURE_LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    server_version = 'Taskflow'

    def send(self, status, payload, headers=None):
        body = encode(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def data(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            require(0 < length <= 1_000_000, 'Недопустимый размер запроса.', 413)
            value = json.loads(self.rfile.read(length))
            require(isinstance(value, dict), 'Ожидается объект JSON.')
            return value
        except (json.JSONDecodeError, UnicodeError, ValueError):
            raise Problem('Некорректный JSON.')

    def authenticate(self, db):
        cookie = http.cookies.SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
        except http.cookies.CookieError:
            raise Problem('Войдите в систему.', 401)
        token = cookie.get(COOKIE)
        require(token is not None, 'Войдите в систему.', 401)
        digest = hashlib.sha256(token.value.encode()).hexdigest()
        session = one(db, 'SELECT * FROM sessions WHERE digest=? AND expires>?', (digest, time.time()))
        require(session, 'Сеанс завершён. Войдите снова.', 401)
        user = one(db, 'SELECT * FROM users WHERE id=?', (session['user_id'],))
        require(user, 'Пользователь не найден.', 401)
        return user, session

    def check_origin(self):
        host = self.headers.get('Host', '')
        require(host in self.server.allowed_hosts, 'Недопустимый адрес сервера.', 403)
        origin = self.headers.get('Origin')
        require(origin is None or origin == 'http://' + host, 'Запрос с другого сайта отклонён.', 403)

    def login(self, db, data):
        self.check_origin()
        key = self.client_address[0]
        now = time.time()
        with FAILURE_LOCK:
            FAILURES[key] = [at for at in FAILURES.get(key, []) if at > now - 60]
            require(len(FAILURES[key]) < 8, 'Слишком много попыток. Подождите минуту.', 429)
        login, password = data.get('login'), data.get('password')
        require(isinstance(login, str) and isinstance(password, str) and len(password) <= 1000, 'Введите логин и пароль.')
        user = one(db, 'SELECT * FROM users WHERE login=?', (login.strip(),))
        salt = user['salt'] if user else '00' * 24
        digest = password_digest(password, salt)
        if not user or not hmac.compare_digest(user['password_hash'], digest):
            with FAILURE_LOCK:
                FAILURES[key].append(now)
            raise Problem('Неверный логин или пароль.', 401)
        with FAILURE_LOCK:
            FAILURES.pop(key, None)
        token = secrets.token_urlsafe(40)
        csrf = secrets.token_urlsafe(30)
        insert(db, 'sessions', dict(digest=hashlib.sha256(token.encode()).hexdigest(), user_id=user['id'], csrf=csrf, expires=now + 12 * 3600))
        db.execute('DELETE FROM sessions WHERE expires<?', (now,))
        return dict(user=public_user(user), csrf=csrf), {'Set-Cookie': f'{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200'}

    def do_GET(self):
        self.route(False)

    def do_POST(self):
        self.route(True)

    def do_PATCH(self):
        self.route(True)

    def route(self, write):
        try:
            self.check_origin()
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path.rstrip('/') or '/'
            if path == '/api/health':
                self.send(200, {'status': 'ok', 'application': 'Taskflow', 'storage': 'SQLite', 'pid': os.getpid()})
                return
            if not path.startswith('/api/'):
                require(not write, 'Метод недоступен.', 405)
                self.static(path)
                return
            data = self.data() if write else {}
            headers = {}
            with connect(write) as db:
                if path == '/api/login' and self.command == 'POST':
                    result, headers = self.login(db, data)
                else:
                    user, session = self.authenticate(db)
                    if write:
                        require(hmac.compare_digest(self.headers.get('X-CSRF-Token', ''), session['csrf']), 'Обновите страницу перед отправкой.', 403)
                    workspace = Workspace(db, user)
                    if path == '/api/session' and not write:
                        result = {**workspace.bootstrap(), 'csrf': session['csrf']}
                    elif path == '/api/logout' and self.command == 'POST':
                        db.execute('DELETE FROM sessions WHERE digest=?', (session['digest'],))
                        result = {'ok': True}
                        headers['Set-Cookie'] = f'{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0'
                    elif path == '/api/timer/stop' and self.command == 'POST':
                        workspace.stop_timer()
                        result = {'ok': True}
                    else:
                        result = self.operation(workspace, path, data, write)
            self.send(200, result, headers)
        except Problem as error:
            self.send(error.status, {'error': str(error)})
        except sqlite3.IntegrityError:
            self.send(409, {'error': 'Запись уже существует или данные изменились. Обновите страницу.'})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as error:
            print(type(error).__name__ + ': ' + str(error), file=sys.stderr, flush=True)
            self.send(500, {'error': 'Не удалось выполнить действие. Данные не изменены.'})

    def operation(self, workspace, path, data, write):
        project_match = re.fullmatch(r'/api/projects/(\d+)/(tasks|knowledge|report|people|proposals)', path)
        if project_match:
            project_id, action = int(project_match[1]), project_match[2]
            if not write:
                workspace.project(project_id)
                if action == 'tasks':
                    return {'tasks': workspace.tasks(project_id)}
                if action == 'knowledge':
                    return workspace.knowledge(project_id)
                if action == 'report':
                    return workspace.report(project_id)
                if action == 'people':
                    return {'people': workspace.people(project_id)}
            elif self.command == 'POST':
                if action == 'tasks':
                    return {'id': workspace.create(project_id, data)}
                if action == 'proposals':
                    return {'id': workspace.propose(project_id, data)}
        task_match = re.fullmatch(r'/api/tasks/(\d+)(?:/(publish|assign|status|plans|messages|time|timer|findings|assistant|apply-card))?', path)
        if task_match:
            task_id, action = int(task_match[1]), task_match[2]
            if not write and not action:
                return workspace.detail(task_id)
            if self.command == 'PATCH' and not action:
                workspace.edit(task_id, data)
                return {'ok': True}
            if self.command == 'POST' and action:
                operations = {'publish': lambda: workspace.publish(task_id), 'assign': lambda: workspace.assign(task_id, data),
                  'status': lambda: workspace.status(task_id, data), 'plans': lambda: workspace.accept_plan(task_id, data),
                  'messages': lambda: workspace.message(task_id, data), 'time': lambda: workspace.record_time(task_id, data),
                  'timer': lambda: workspace.start_timer(task_id, data), 'findings': lambda: workspace.finding(task_id, data),
                  'assistant': lambda: workspace.ask(task_id, data),
                  'apply-card': lambda: workspace.apply_card(task_id, data)}
                result = operations[action]()
                return {'ok': True, 'id': result}
        proposal_match = re.fullmatch(r'/api/proposals/(\d+)/(approve|reject)', path)
        if proposal_match and self.command == 'POST':
            workspace.review_proposal(int(proposal_match[1]), proposal_match[2] == 'approve')
            return {'ok': True}
        entry_match = re.fullmatch(r'/api/time/(\d+)', path)
        if entry_match and self.command == 'PATCH':
            workspace.edit_time(int(entry_match[1]), data)
            return {'ok': True}
        raise Problem('Действие не найдено.', 404)

    def static(self, path):
        base = (ROOT / 'dist/client').resolve()
        decoded = urllib.parse.unquote(path)
        require(not any(part.startswith('.') for part in decoded.split('/') if part), 'Файл недоступен.', 404)
        file = (base / decoded.lstrip('/')).resolve()
        require(file.is_relative_to(base), 'Файл недоступен.', 404)
        if not file.is_file():
            require('.' not in Path(path).name, 'Файл не найден.', 404)
            file = base / 'index.html'
        require(file.is_file(), 'Интерфейс ещё не собран.', 503)
        body = file.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(str(file))[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        if '/api/health' not in str(args):
            print('%s %s' % (self.log_date_time_string(), fmt % args), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8108)
    args = parser.parse_args()
    initialize()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    server.allowed_hosts = {f'localhost:{args.port}', f'127.0.0.1:{args.port}'}
    worker = CodexWorker()
    worker.start()
    def shutdown(_signal, _frame):
        worker.stop()
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    print(f'Taskflow: http://localhost:{args.port}', flush=True)
    try:
        server.serve_forever()
    finally:
        worker.stop()
        server.server_close()


if __name__ == '__main__':
    main()
