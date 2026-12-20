import datetime as dt
import http.cookiejar
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import urllib.error
import urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import store
from server import Handler


class Client:
    def __init__(self, base):
        self.base = base
        self.csrf = ''
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, path, method='GET', data=None, csrf=True, origin=None):
        headers = {'Content-Type': 'application/json'}
        if csrf:
            headers['X-CSRF-Token'] = self.csrf
        if origin:
            headers['Origin'] = origin
        request = urllib.request.Request(self.base + path, data=json.dumps(data).encode() if data is not None else None, headers=headers, method=method)
        try:
            with self.opener.open(request) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def login(self, username, password):
        status, result = self.call('/api/login', 'POST', {'login': username, 'password': password})
        if status != 200:
            raise AssertionError(result)
        self.csrf = result['csrf']


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix='taskflow-tests-')
        store.RUNTIME = Path(cls.temporary.name)
        store.DATABASE = store.RUNTIME / 'test.sqlite3'
        store.initialize()
        credentials = json.loads((store.RUNTIME / 'credentials.json').read_text())
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        port = cls.server.server_address[1]
        cls.server.allowed_hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        cls.base = f'http://127.0.0.1:{port}'
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.manager = Client(cls.base)
        cls.developer = Client(cls.base)
        cls.manager.login('manager', credentials['manager'])
        cls.developer.login('developer', credentials['developer'])
        cls.people = cls.manager.call('/api/projects/1/people')[1]['people']
        cls.dev_id = next(person['id'] for person in cls.people if person['role'] == 'developer')

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.temporary.cleanup()

    def create(self):
        status, result = self.manager.call('/api/projects/1/tasks', 'POST', {'title':'Проверка сценария', 'goal':'Проверить сохранение результата.'})
        self.assertEqual(status, 200, result)
        return result['id']

    def detail(self, task_id):
        status, result = self.manager.call(f'/api/tasks/{task_id}')
        self.assertEqual(status, 200, result)
        return result

    def prepare(self):
        task_id = self.create()
        version = self.detail(task_id)['task']['row_version']
        status, result = self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version':version, 'requirements':'Один ключ запроса создаёт одну заявку.', 'acceptance':'Два одновременных запроса создают одну запись.'})
        self.assertEqual(status, 200, result)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/publish', 'POST', {})[0], 200)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/assign', 'POST', {'developer_id':self.dev_id})[0], 200)
        return task_id

    def plan(self, task_id, **extra):
        version = self.detail(task_id)['task']['scope_version']
        return self.developer.call(f'/api/tasks/{task_id}/plans', 'POST', {'scope_version':version, 'steps':'Создать обработчик и проверить одновременные запросы.', 'assumptions':'Одна база данных. Внешних вызовов нет.', 'low':2, 'likely':4, 'high':8, **extra})

    def test_authentication_and_csrf(self):
        anonymous = Client(self.base)
        self.assertEqual(anonymous.call('/api/session')[0], 401)
        self.assertEqual(self.manager.call('/api/projects/1/tasks', 'POST', {'title':'Нельзя'}, csrf=False)[0], 403)
        self.assertEqual(self.manager.call('/api/projects/1/tasks', 'POST', {'title':'Нельзя'}, origin='https://other.example')[0], 403)
        self.assertEqual(self.developer.call('/api/projects/1/tasks', 'POST', {'title':'Нельзя'})[0], 403)
        self.assertEqual(self.manager.call('/api/projects/999/tasks')[0], 404)

    def test_full_lifecycle_and_original_forecast(self):
        task_id = self.prepare()
        task = self.detail(task_id)['task']
        self.assertEqual(task['status'], 'planning')
        self.assertIsNotNone(task['handed_at'])
        self.assertEqual(json.loads(task['handoff_json'])['version'], 1)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/status', 'POST', {'status':'development'})[0], 400)
        self.assertEqual(self.plan(task_id)[0], 200)
        self.assertEqual(self.plan(task_id)[0], 409)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/status', 'POST', {'status':'development'})[0], 200)
        date = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date().isoformat()
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/time', 'POST', {'phase':'development','hours':5,'day':date,'comment':'Реализация и проверка.'})[0], 200)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/time', 'POST', {'phase':'requirements','hours':2,'day':date,'comment':'Уточнение требований.'})[0], 200)
        yesterday = (dt.date.fromisoformat(date) - dt.timedelta(days=1)).isoformat()
        version = self.detail(task_id)['task']['row_version']
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version':version,'due_date':yesterday})[0], 200)
        running = next(item for item in self.manager.call('/api/projects/1/report')[1]['tasks'] if item['id'] == task_id)
        self.assertAlmostEqual(running['forecast_used_percent'], 5 / (26 / 6) * 100)
        self.assertIsNone(running['deviation'])
        self.assertEqual(running['overdue_days'], 1)
        for target in ('review', 'done'):
            self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/status', 'POST', {'status':target})[0], 200)
        report = self.manager.call('/api/projects/1/report')[1]
        result = next(item for item in report['tasks'] if item['id'] == task_id)
        self.assertEqual(result['actual_hours'], 5)
        self.assertEqual(result['manager_hours'], 2)
        self.assertAlmostEqual(result['forecast_hours'], 26 / 6)
        self.assertAlmostEqual(result['deviation'], (5 / (26 / 6) - 1) * 100)
        current = self.detail(task_id)['task']
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version':current['row_version'],'requirements':'Нужно поддержать запросы с двух устройств.'})[0], 200)
        changed = self.detail(task_id)
        self.assertEqual(changed['task']['scope_version'], 2)
        self.assertEqual(changed['plans'][0]['scope_version'], 1)
        result = next(item for item in self.manager.call('/api/projects/1/report')[1]['tasks'] if item['id'] == task_id)
        self.assertIsNone(result['deviation'])
        self.assertIsNone(result['forecast_used_percent'])
        self.assertEqual(result['comparison_note'], 'Требования изменились')

    def test_missing_time_and_invalid_estimates(self):
        task_id = self.prepare()
        self.assertEqual(self.plan(task_id, low=8, high=2)[0], 400)
        self.assertEqual(self.plan(task_id, likely=float('inf'))[0], 400)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/plans', 'POST', {})[0], 403)
        result = next(item for item in self.manager.call('/api/projects/1/report')[1]['tasks'] if item['id'] == task_id)
        self.assertIsNone(result['actual_hours'])

    def test_development_time_requires_a_prior_current_plan(self):
        task_id = self.prepare()
        today = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
        entry = {'phase':'development','hours':1,'day':today.isoformat(),'comment':'Реализация.'}
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/time', 'POST', entry)[0], 400)
        self.assertEqual(self.plan(task_id)[0], 200)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/time', 'POST', {**entry,'day':(today-dt.timedelta(days=1)).isoformat()})[0], 400)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/time', 'POST', entry)[0], 200)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/status', 'POST', {'status':'development'})[0], 200)
        current = self.detail(task_id)['task']
        self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version':current['row_version'],'requirements':'Обновлённые требования.'})
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/time', 'POST', entry)[0], 400)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/timer', 'POST', {'phase':'development'})[0], 400)
        self.assertEqual(self.plan(task_id)[0], 200)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/time', 'POST', entry)[0], 200)

    def test_concurrent_requirements_edit_rejected(self):
        task_id = self.create()
        version = self.detail(task_id)['task']['row_version']
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version':version,'title':'Первая правка'})[0], 200)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version':version,'title':'Устаревшая правка'})[0], 409)
        self.assertEqual(self.detail(task_id)['task']['title'], 'Первая правка')

    def test_publication_is_idempotent(self):
        task_id = self.create()
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/publish', 'POST', {})[0], 400)
        version = self.detail(task_id)['task']['row_version']
        self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version':version,'requirements':'Требование','acceptance':'Проверяемое условие'})
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/publish', 'POST', {})[0], 200)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/publish', 'POST', {})[0], 200)
        self.assertIsNone(self.detail(task_id)['task']['developer_id'])

    def test_timer_and_time_ownership(self):
        task_id = self.prepare()
        self.plan(task_id)
        self.developer.call(f'/api/tasks/{task_id}/status', 'POST', {'status':'development'})
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/timer', 'POST', {'phase':'development'})[0], 200)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/timer', 'POST', {'phase':'development'})[0], 409)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/status', 'POST', {'status':'review'})[0], 400)
        self.assertEqual(self.developer.call('/api/timer/stop', 'POST', {})[0], 200)
        entry = self.detail(task_id)['time_entries'][0]
        self.assertGreater(entry['seconds'], 0)
        self.assertEqual(self.manager.call(f"/api/time/{entry['id']}", 'PATCH', {'hours':1,'comment':'Чужое время'})[0], 403)
        self.assertEqual(self.developer.call(f"/api/time/{entry['id']}", 'PATCH', {'hours':1,'comment':'Исправленная запись'})[0], 200)

    def test_knowledge_review_and_stale_proposal(self):
        page = self.manager.call('/api/projects/1/knowledge')[1]['pages'][0]
        payload = dict(page_id=page['id'],base_version=page['version'],title=page['title'],body='Подтверждённая новая редакция.',source='Проверочное решение.')
        first = self.developer.call('/api/projects/1/proposals', 'POST', payload)[1]['id']
        second = self.developer.call('/api/projects/1/proposals', 'POST', payload)[1]['id']
        self.assertEqual(self.developer.call(f'/api/proposals/{first}/approve','POST',{})[0],403)
        self.assertEqual(self.manager.call(f'/api/proposals/{first}/approve','POST',{})[0],200)
        self.assertEqual(self.manager.call(f'/api/proposals/{second}/approve','POST',{})[0],409)
        updated = next(item for item in self.manager.call('/api/projects/1/knowledge')[1]['pages'] if item['id']==page['id'])
        self.assertEqual(updated['version'],page['version']+1)
        self.assertEqual(len(updated['versions']),2)

    def test_assistant_queue_does_not_duplicate(self):
        task_id = self.create()
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/assistant','POST',{'phase':'development'})[0],400)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/assistant','POST',{'phase':'requirements'})[0],200)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/assistant','POST',{'phase':'requirements'})[0],409)

    def test_quality_counts_tasks_and_respects_observation_window(self):
        now = time.time()
        start = now - 20 * 86400
        with patch('domain.time', SimpleNamespace(time=lambda: start)):
            first = self.prepare()
            second = self.prepare()
        with patch('domain.time', SimpleNamespace(time=lambda: start + 60)):
            for category in ('requirements', 'requirements', 'implementation'):
                status, result = self.manager.call(f'/api/tasks/{first}/findings', 'POST', {'category':category, 'evidence':'Подтверждённый дефект в пределах периода наблюдения.'})
                self.assertEqual(status, 200, result)
            self.assertEqual(self.manager.call(f'/api/tasks/{second}/findings', 'POST', {'category':'scope', 'evidence':'Согласовано новое требование.'})[0], 200)
        with patch('domain.time', SimpleNamespace(time=lambda: start + 120)):
            for task_id in (first, second):
                self.assertEqual(self.plan(task_id)[0], 200)
                for target in ('development', 'review', 'done'):
                    self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/status', 'POST', {'status':target})[0], 200)
        with patch('domain.time', SimpleNamespace(time=lambda: start + 16 * 86400)):
            self.assertEqual(self.manager.call(f'/api/tasks/{second}/findings', 'POST', {'category':'implementation', 'evidence':'Дефект за пределами 14 дней после завершения.'})[0], 200)
        with patch('domain.time', SimpleNamespace(time=lambda: now - 7 * 86400)):
            recent = self.prepare()
            self.assertEqual(self.plan(recent)[0], 200)
            self.assertEqual(self.manager.call(f'/api/tasks/{recent}/findings', 'POST', {'category':'requirements','evidence':'Период наблюдения этой задачи ещё не завершён.'})[0],200)
            for target in ('development', 'review', 'done'):
                self.assertEqual(self.developer.call(f'/api/tasks/{recent}/status', 'POST', {'status':target})[0],200)
        report = self.manager.call('/api/projects/1/report')[1]
        manager = next(item for item in report['quality'] if item['role'] == 'manager')
        developer = next(item for item in report['quality'] if item['role'] == 'developer')
        for result in (manager, developer):
            self.assertEqual(result['count'], 2)
            self.assertEqual(result['affected'], 1)
            self.assertEqual(result['percent'], 50)
        self.assertEqual(report['observation_days'], 14)

    def test_handoff_and_plan_snapshots_survive_requirements_change(self):
        task_id = self.prepare()
        self.assertEqual(self.plan(task_id)[0], 200)
        before = self.detail(task_id)
        original_handoff = before['task']['handoff_json']
        original_plan = before['plans'][0]['snapshot']
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version':before['task']['row_version'],'requirements':'Новая согласованная версия требований.'})[0], 200)
        after = self.detail(task_id)
        self.assertEqual(after['task']['scope_version'], 2)
        self.assertEqual(after['task']['handoff_json'], original_handoff)
        self.assertEqual(after['plans'][0]['snapshot'], original_plan)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/status', 'POST', {'status':'development'})[0], 400)
        self.assertEqual(self.plan(task_id)[0], 200)
        self.assertEqual(self.developer.call(f'/api/tasks/{task_id}/status', 'POST', {'status':'development'})[0], 200)
        with store.connect() as db:
            history = db.execute('SELECT version,snapshot FROM requirements_history WHERE task_id=? ORDER BY version', (task_id,)).fetchall()
        self.assertEqual([item['version'] for item in history], [1,2])
        self.assertEqual(json.loads(history[0]['snapshot'])['requirements'], 'Один ключ запроса создаёт одну заявку.')

    def test_existing_foreign_project_cannot_be_read_or_changed(self):
        manager_id = next(person['id'] for person in self.people if person['role'] == 'manager')
        with store.connect(True) as db:
            project_id = store.insert(db, 'projects', dict(name='Чужой проект',code='PRIVATE',description='Тест изоляции.'))
            task_id = store.insert(db, 'tasks', dict(project_id=project_id,manager_id=manager_id,title='Закрытые требования',created_at=time.time()))
        self.assertEqual(self.manager.call(f'/api/projects/{project_id}/tasks')[0],404)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}')[0],404)
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version':1,'title':'Недоступная правка'})[0],404)
        self.assertEqual(self.manager.call(f'/api/projects/{project_id}/proposals', 'POST', {'title':'Не создавать','body':'Текст','source':'Тест'})[0],404)


if __name__ == '__main__':
    unittest.main()
