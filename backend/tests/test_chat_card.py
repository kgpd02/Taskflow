import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_workflow as workflow
import store
from assistant import CodexWorker, validated_answer
from domain import Problem


class ChatCardTests(unittest.TestCase):
    setUpClass = classmethod(workflow.WorkflowTests.setUpClass.__func__)
    tearDownClass = classmethod(workflow.WorkflowTests.tearDownClass.__func__)
    create = workflow.WorkflowTests.create
    detail = workflow.WorkflowTests.detail
    prepare = workflow.WorkflowTests.prepare
    plan = workflow.WorkflowTests.plan

    def queued(self, task_id, body='Уточнение пользователя.'):
        status, result = self.manager.call(f'/api/tasks/{task_id}/assistant', 'POST', {'phase': 'requirements', 'body': body})
        self.assertEqual(status, 200, result)
        with store.connect() as db:
            return store.one(db, 'SELECT * FROM assistant_jobs WHERE id=?', (result['id'],))

    def complete(self, job, **fields):
        CodexWorker().save_result(job, json.loads(job['context']), {'body': 'Карточка собрана. Уточните оставшиеся условия.', 'card': fields})
        return self.detail(job['task_id'])

    def test_description_starts_chat_and_fills_draft_without_publication(self):
        description = 'Нужно исключить повторные заявки после двойного нажатия.'
        status, result = self.manager.call('/api/projects/1/tasks', 'POST', {'description': description})
        self.assertEqual(status, 200, result)
        task_id = result['id']
        before = self.detail(task_id)
        self.assertEqual(before['messages'][0]['body'], description)
        self.assertEqual(before['jobs'][0]['state'], 'queued')
        with store.connect() as db:
            job = store.one(db, 'SELECT * FROM assistant_jobs WHERE id=?', (before['jobs'][0]['id'],))
        after = self.complete(job, title='Защита от повторной заявки', goal='Исключить дубликаты.',
                              requirements='Одно двойное нажатие создаёт одну заявку.',
                              acceptance='После двойного нажатия в базе одна заявка.', edge_cases=None)
        self.assertEqual(after['task']['title'], 'Защита от повторной заявки')
        self.assertEqual(after['task']['acceptance'], 'После двойного нажатия в базе одна заявка.')
        self.assertEqual(after['task']['status'], 'draft')
        self.assertIsNone(after['task']['published_at'])
        self.assertIsNone(after['task']['developer_id'])
        self.assertEqual(after['task']['scope_version'], 1)
        self.assertEqual(after['messages'][-1]['card_state'], 'applied')
        next_job = self.queued(task_id, 'Защита должна работать и при одновременных запросах.')
        clarified = self.complete(next_job, requirements='Повторные и одновременные запросы создают одну заявку.', goal=None)
        self.assertEqual(clarified['task']['goal'], 'Исключить дубликаты.')
        self.assertIn('одновременные', clarified['task']['requirements'])
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/publish', 'POST', {})[0], 200)

    def test_late_answer_does_not_overwrite_manual_edit(self):
        task_id = self.create()
        job = self.queued(task_id)
        task = self.detail(task_id)['task']
        self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version': task['row_version'], 'goal': 'Ручное решение менеджера.'})
        after = self.complete(job, goal='Устаревшее предложение.')
        self.assertEqual(after['task']['goal'], 'Ручное решение менеджера.')
        self.assertEqual(after['messages'][-1]['card_state'], 'stale')

    def test_new_message_prevents_applying_an_older_answer(self):
        task_id = self.create()
        job = self.queued(task_id)
        self.manager.call(f'/api/tasks/{task_id}/messages', 'POST', {'phase': 'requirements', 'body': 'Условия изменились, дождись нового описания.'})
        after = self.complete(job, goal='Устаревшая цель.')
        self.assertNotEqual(after['task']['goal'], 'Устаревшая цель.')
        self.assertEqual(after['messages'][-1]['card_state'], 'stale')

    def test_published_card_requires_manager_confirmation_and_keeps_original_plan(self):
        task_id = self.prepare()
        self.assertEqual(self.plan(task_id)[0], 200)
        before = self.detail(task_id)
        job = self.queued(task_id, 'Добавьте поддержку повторов с двух устройств.')
        after = self.complete(job, requirements='Поддержать повторы с двух устройств.')
        self.assertEqual(after['task']['requirements'], before['task']['requirements'])
        message = after['messages'][-1]
        self.assertEqual(message['card_state'], 'pending')
        payload = {'message_id': message['id'], 'row_version': after['task']['row_version']}
        endpoint = f'/api/tasks/{task_id}/apply-card'
        self.assertEqual(self.developer.call(endpoint, 'POST', payload)[0], 403)
        self.assertEqual(self.manager.call(endpoint, 'POST', payload)[0], 200)
        updated = self.detail(task_id)
        self.assertEqual(updated['task']['scope_version'], before['task']['scope_version'] + 1)
        self.assertEqual(updated['task']['handoff_json'], before['task']['handoff_json'])
        self.assertEqual(updated['plans'][0]['snapshot'], before['plans'][0]['snapshot'])
        self.assertEqual(updated['messages'][-1]['card_state'], 'applied')
        self.assertEqual(self.manager.call(endpoint, 'POST', payload)[0], 409)

    def test_stale_published_proposal_cannot_replace_newer_card(self):
        task_id = self.prepare()
        job = self.queued(task_id)
        after = self.complete(job, goal='Новое предложение.')
        message = after['messages'][-1]
        self.manager.call(f'/api/tasks/{task_id}', 'PATCH', {'row_version': after['task']['row_version'], 'goal': 'Более новое решение.'})
        current = self.detail(task_id)['task']
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/apply-card', 'POST', {'message_id': message['id'], 'row_version': current['row_version']})[0], 409)
        self.assertEqual(self.detail(task_id)['task']['goal'], 'Более новое решение.')

    def test_busy_chat_does_not_duplicate_user_message(self):
        task_id = self.create()
        self.queued(task_id, 'Исходное сообщение.')
        self.assertEqual(self.manager.call(f'/api/tasks/{task_id}/assistant', 'POST', {'phase': 'requirements', 'body': 'Повторная отправка.'})[0], 409)
        self.assertEqual([x['body'] for x in self.detail(task_id)['messages']], ['Исходное сообщение.'])

    def test_card_payload_rejects_unknown_fields_and_invalid_types(self):
        with self.assertRaises(RuntimeError):
            validated_answer({'body': 'Ответ', 'card': {'developer_id': 1}})
        with self.assertRaises(Problem):
            validated_answer({'body': 'Ответ', 'card': {'goal': 123}})
        self.assertEqual(validated_answer({'body': 'Ответ', 'card': {'goal': None, 'requirements': ''}})['card'], {})


class ChatMigrationTests(unittest.TestCase):
    def test_existing_messages_survive_idempotent_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(store, 'RUNTIME', Path(folder)), patch.object(store, 'DATABASE', Path(folder) / 'old.sqlite3'):
                store.initialize()
                with store.connect(True) as db:
                    for field in ('card_patch', 'card_base_version', 'card_state'):
                        db.execute(f'ALTER TABLE messages DROP COLUMN {field}')
                    user = store.one(db, "SELECT id FROM users WHERE login='manager'")
                    store.insert(db, 'messages', {'task_id': 1, 'author_id': user['id'], 'phase': 'requirements', 'role': 'human', 'body': 'Существующее уточнение.', 'scope_version': 1, 'at': 1})
                store.initialize()
                store.initialize()
                with store.connect() as db:
                    message = store.one(db, 'SELECT * FROM messages ORDER BY id LIMIT 1')
                    self.assertEqual(message['body'], 'Существующее уточнение.')
                    self.assertEqual(message['card_patch'], '{}')
                    self.assertEqual(message['card_state'], '')

