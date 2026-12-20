import datetime as dt
import json
import math
import time
from store import one, rows, insert, update, encode

STATUSES = {'draft': 'Проработка', 'ready': 'Готова к передаче', 'planning': 'Планирование', 'development': 'Разработка', 'review': 'Проверка', 'blocked': 'Ожидание', 'done': 'Завершена'}
FINDINGS = {'requirements': 'Дефект требований', 'implementation': 'Дефект реализации', 'scope': 'Новые требования', 'blocker': 'Внешняя блокировка', 'estimate': 'Ошибка прогноза'}
SCOPE_FIELDS = ('title', 'goal', 'requirements', 'acceptance', 'edge_cases', 'constraints_text')


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(condition, message, status=400):
    if not condition:
        raise Problem(message, status)


def text(data, key, required=False, maximum=30_000):
    value = data.get(key, '')
    require(isinstance(value, str), 'Поле должно содержать текст: ' + key)
    value = value.strip()
    require(len(value) <= maximum, 'Слишком длинный текст: ' + key)
    require(not required or bool(value), 'Заполните обязательное поле: ' + key)
    return value


def number(data, key, low=0, high=10_000):
    try:
        value = float(data[key])
    except (KeyError, ValueError, TypeError):
        raise Problem('Введите число: ' + key)
    require(math.isfinite(value) and low < value <= high, 'Число вне допустимого диапазона: ' + key)
    return value


def integer(value):
    try:
        require(not isinstance(value, bool) and str(value).isdigit(), 'Некорректный номер записи.')
        return int(value)
    except (TypeError, ValueError):
        raise Problem('Некорректный номер записи.')


def date_value(value):
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise Problem('Укажите дату в формате ГГГГ-ММ-ДД.')


def public_user(user):
    return {key: user[key] for key in ('id', 'login', 'name', 'role')}


def snapshot(task):
    return {**{key: task[key] for key in SCOPE_FIELDS}, 'version': task['scope_version']}


class Workspace:
    def __init__(self, db, user):
        self.db = db
        self.user = user

    def project(self, project_id):
        project = one(self.db, 'SELECT p.* FROM projects p JOIN memberships m ON p.id=m.project_id WHERE p.id=? AND m.user_id=?', (project_id, self.user['id']))
        require(project is not None, 'Проект не найден.', 404)
        return project

    def task(self, task_id):
        task = one(self.db, 'SELECT * FROM tasks WHERE id=?', (task_id,))
        require(task is not None, 'Задача не найдена.', 404)
        self.project(task['project_id'])
        return task

    def manager(self, task=None):
        require(self.user['role'] in ('manager', 'admin'), 'Это действие доступно менеджеру.', 403)
        require(task is None or self.user['role'] == 'admin' or task['manager_id'] == self.user['id'], 'Действие доступно менеджеру этой задачи.', 403)

    def developer(self, task):
        require(self.user['id'] == task['developer_id'] and self.user['role'] in ('developer', 'admin'), 'Действие доступно назначенному разработчику.', 403)

    def event(self, task_id, kind, detail):
        insert(self.db, 'events', dict(task_id=task_id, actor_id=self.user['id'], kind=kind, detail=encode(detail), at=time.time()))

    def people(self, project_id):
        return rows(self.db, 'SELECT u.id,u.login,u.name,u.role FROM users u JOIN memberships m ON u.id=m.user_id WHERE m.project_id=? ORDER BY u.id', (project_id,))

    def bootstrap(self):
        projects = rows(self.db, 'SELECT p.* FROM projects p JOIN memberships m ON p.id=m.project_id WHERE m.user_id=?', (self.user['id'],))
        timer = one(self.db, 'SELECT r.*,t.title FROM timers r JOIN tasks t ON r.task_id=t.id WHERE r.user_id=?', (self.user['id'],))
        return dict(user=public_user(self.user), projects=projects, timer=timer, statuses=STATUSES, categories=FINDINGS)

    def tasks(self, project_id):
        self.project(project_id)
        return rows(self.db, '''SELECT t.*,u.name manager_name,v.name developer_name,
          (SELECT SUM(seconds)/3600 FROM time_entries e WHERE e.task_id=t.id AND e.user_id=t.developer_id AND e.phase='development') actual_hours,
          (SELECT (low+4*likely+high)/6 FROM plans p WHERE p.task_id=t.id ORDER BY accepted_at LIMIT 1) forecast_hours
          FROM tasks t JOIN users u ON u.id=t.manager_id LEFT JOIN users v ON v.id=t.developer_id
          WHERE project_id=? ORDER BY t.id DESC''', (project_id,))

    def detail(self, task_id):
        task = self.task(task_id)
        return dict(task=task, people=self.people(task['project_id']),
          messages=rows(self.db, 'SELECT m.*,u.name author_name FROM messages m LEFT JOIN users u ON u.id=m.author_id WHERE task_id=? ORDER BY m.id', (task_id,)),
          plans=rows(self.db, 'SELECT p.*,u.name author_name FROM plans p JOIN users u ON u.id=p.author_id WHERE task_id=? ORDER BY p.id DESC', (task_id,)),
          events=rows(self.db, 'SELECT e.*,u.name actor_name FROM events e LEFT JOIN users u ON u.id=e.actor_id WHERE task_id=? ORDER BY e.id DESC', (task_id,)),
          time_entries=rows(self.db, 'SELECT e.*,u.name user_name FROM time_entries e JOIN users u ON u.id=e.user_id WHERE task_id=? ORDER BY e.id DESC', (task_id,)),
          findings=rows(self.db, 'SELECT f.*,u.name author_name FROM findings f JOIN users u ON u.id=f.author_id WHERE task_id=? ORDER BY f.id DESC', (task_id,)),
          jobs=rows(self.db, 'SELECT id,phase,state,created_at,finished_at,error FROM assistant_jobs WHERE task_id=? ORDER BY id DESC LIMIT 10', (task_id,)),
          knowledge=self.knowledge_context(task))

    def create(self, project_id, data):
        self.project(project_id)
        self.manager()
        description = text(data, 'description')
        title = (description.splitlines()[0][:120] if description else text(data, 'title', True, 240))
        task_id = insert(self.db, 'tasks', dict(project_id=project_id, manager_id=self.user['id'], title=title, goal=text(data, 'goal'), created_at=time.time()))
        self.event(task_id, 'created', {'title': title})
        if description:
            self.ask(task_id, {'phase': 'requirements', 'body': description})
        return task_id

    def edit(self, task_id, data):
        task = self.task(task_id)
        self.manager(task)
        require(integer(data.get('row_version')) == task['row_version'], 'Задача уже изменилась. Обновите её и повторите изменение.', 409)
        changes = {key: text(data, key, key == 'title', 240 if key == 'title' else 30_000) for key in SCOPE_FIELDS if key in data}
        if 'priority' in data:
            require(data['priority'] in ('low', 'normal', 'high', 'urgent'), 'Неизвестный приоритет.')
            changes['priority'] = data['priority']
        if 'due_date' in data:
            changes['due_date'] = date_value(data['due_date'])
        if task['published_at'] and any(key in changes and changes[key] != task[key] for key in SCOPE_FIELDS):
            changes['scope_version'] = task['scope_version'] + 1
            next_snapshot = snapshot({**task, **changes})
            insert(self.db, 'requirements_history', dict(task_id=task_id, version=changes['scope_version'], snapshot=encode(next_snapshot), actor_id=self.user['id'], at=time.time()))
        changes['row_version'] = task['row_version'] + 1
        update(self.db, 'tasks', task_id, changes)
        self.event(task_id, 'edited', {'fields': list(changes), 'scope_version': changes.get('scope_version', task['scope_version'])})

    def publish(self, task_id):
        task = self.task(task_id)
        self.manager(task)
        if task['published_at']:
            return
        require(all(task[key].strip() for key in ('goal', 'requirements', 'acceptance')), 'Заполните цель, требования и критерии приёмки.')
        update(self.db, 'tasks', task_id, dict(status='ready', published_at=time.time(), row_version=task['row_version'] + 1))
        insert(self.db, 'requirements_history', dict(task_id=task_id, version=task['scope_version'], snapshot=encode(snapshot(task)), actor_id=self.user['id'], at=time.time()))
        self.event(task_id, 'published', {'scope_version': task['scope_version']})

    def assign(self, task_id, data):
        task = self.task(task_id)
        self.manager(task)
        require(task['published_at'], 'Сначала создайте задачу из черновика.')
        person = one(self.db, "SELECT u.id FROM users u JOIN memberships m ON u.id=m.user_id WHERE m.project_id=? AND u.id=? AND u.role IN ('developer','admin')", (task['project_id'], integer(data.get('developer_id'))))
        require(person is not None, 'Выберите разработчика проекта.')
        changes = dict(developer_id=person['id'], row_version=task['row_version'] + 1)
        if not task['handed_at']:
            changes.update(handed_at=time.time(), handoff_json=encode(snapshot(task)), status='planning')
        update(self.db, 'tasks', task_id, changes)
        self.event(task_id, 'assigned', {'from': task['developer_id'], 'to': person['id']})

    def status(self, task_id, data):
        task = self.task(task_id)
        require(self.user['id'] in (task['manager_id'], task['developer_id']) or self.user['role'] == 'admin', 'Нет права изменять эту задачу.', 403)
        target = data.get('status')
        if target == task['status']:
            return
        transitions = {'planning': ('development', 'blocked'), 'development': ('review', 'blocked'), 'review': ('development', 'done', 'blocked'), 'done': ('development',), 'blocked': (task['blocked_from'],)}
        require(target in transitions.get(task['status'], ()), 'Этот переход сейчас недоступен.')
        require(not one(self.db, 'SELECT user_id FROM timers WHERE task_id=?', (task_id,)), 'Сначала остановите таймер этой задачи.')
        if target == 'development':
            require(one(self.db, 'SELECT id FROM plans WHERE task_id=? AND scope_version=? AND author_id=?', (task_id, task['scope_version'], task['developer_id'])), 'Разработчик должен принять план для текущих требований.')
        reason = text(data, 'reason', target == 'blocked', 2000)
        changes = dict(status=target, completed_at=time.time() if target == 'done' else None, row_version=task['row_version'] + 1)
        if target == 'blocked':
            changes['blocked_from'] = task['status']
        elif task['status'] == 'blocked':
            changes['blocked_from'] = None
        if target == 'development' and not task['started_at']:
            changes['started_at'] = time.time()
        update(self.db, 'tasks', task_id, changes)
        self.event(task_id, 'status', {'from': task['status'], 'to': target, 'reason': reason})

    def accept_plan(self, task_id, data):
        task = self.task(task_id)
        self.developer(task)
        require(integer(data.get('scope_version')) == task['scope_version'], 'Требования изменились. Пересмотрите план.', 409)
        require(task['handed_at'] and task['status'] not in ('draft', 'ready', 'done'), 'Планирование сейчас недоступно.')
        low, likely, high = [number(data, key) for key in ('low', 'likely', 'high')]
        require(low <= likely <= high, 'Оценки должны идти по возрастанию: минимум ≤ обычно ≤ максимум.')
        require(not one(self.db, 'SELECT id FROM plans WHERE task_id=? AND scope_version=? AND author_id=?', (task_id, task['scope_version'], self.user['id'])), 'Для этой версии требований план уже принят.', 409)
        require(not task['started_at'] or one(self.db, 'SELECT id FROM plans WHERE task_id=?', (task_id,)), 'Исходный прогноз нельзя записать после начала разработки.')
        plan_id = insert(self.db, 'plans', dict(task_id=task_id, scope_version=task['scope_version'], author_id=self.user['id'], steps=text(data, 'steps', True), assumptions=text(data, 'assumptions', True), low=low, likely=likely, high=high, snapshot=encode(snapshot(task)), accepted_at=time.time()))
        self.event(task_id, 'plan', {'plan_id': plan_id, 'expected_hours': (low + 4 * likely + high) / 6})

    def message(self, task_id, data):
        task = self.task(task_id)
        phase = data.get('phase', 'requirements')
        require(phase in ('requirements', 'development', 'knowledge'), 'Неизвестный этап обсуждения.')
        insert(self.db, 'messages', dict(task_id=task_id, author_id=self.user['id'], phase=phase, role='human', body=text(data, 'body', True), scope_version=task['scope_version'], at=time.time()))

    def time_permission(self, task, phase):
        require(phase in ('requirements', 'development'), 'Неизвестный вид работы.')
        if phase == 'requirements':
            self.manager(task)
        else:
            self.developer(task)
            require(task['handed_at'], 'Задача ещё не передана разработчику.')

    def record_time(self, task_id, data):
        task = self.task(task_id)
        phase = data.get('phase')
        self.time_permission(task, phase)
        plan = None
        if phase == 'development':
            plan = one(self.db, 'SELECT accepted_at FROM plans WHERE task_id=? AND scope_version=? AND author_id=?', (task_id, task['scope_version'], self.user['id']))
            require(plan, 'Сначала примите план и прогноз для текущих требований.')
        hours = number(data, 'hours', high=24)
        day = date_value(data.get('day'))
        require(day and day <= dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date().isoformat(), 'Выберите дату не позднее сегодняшней.')
        if plan:
            plan_day = dt.datetime.fromtimestamp(plan['accepted_at'], dt.timezone(dt.timedelta(hours=3))).date().isoformat()
            require(day >= plan_day, 'Дата разработки не может быть раньше принятия плана.')
        entry = insert(self.db, 'time_entries', dict(task_id=task_id, user_id=self.user['id'], phase=phase, seconds=hours * 3600, day=day, comment=text(data, 'comment', True, 1000), origin='manual', at=time.time()))
        self.event(task_id, 'time', {'entry_id': entry, 'hours': hours, 'phase': phase})

    def edit_time(self, entry_id, data):
        entry = one(self.db, 'SELECT * FROM time_entries WHERE id=?', (entry_id,))
        require(entry is not None, 'Запись времени не найдена.', 404)
        self.task(entry['task_id'])
        require(entry['user_id'] == self.user['id'], 'Изменять можно только своё время.', 403)
        seconds = number(data, 'hours', high=24) * 3600
        comment = text(data, 'comment', True, 1000)
        update(self.db, 'time_entries', entry_id, dict(seconds=seconds, comment=comment))
        self.event(entry['task_id'], 'time_corrected', {'entry_id': entry_id, 'from_seconds': entry['seconds'], 'to_seconds': seconds})

    def start_timer(self, task_id, data):
        task = self.task(task_id)
        phase = data.get('phase')
        self.time_permission(task, phase)
        require(task['status'] != 'done', 'Задача завершена.')
        if phase == 'development':
            require(task['status'] in ('development', 'review'), 'Начните разработку или проверку перед запуском таймера.')
            require(one(self.db, 'SELECT id FROM plans WHERE task_id=? AND scope_version=? AND author_id=?', (task_id, task['scope_version'], self.user['id'])), 'Сначала примите план и прогноз для текущих требований.')
        require(not one(self.db, 'SELECT user_id FROM timers WHERE user_id=?', (self.user['id'],)), 'У вас уже работает таймер.', 409)
        insert(self.db, 'timers', dict(user_id=self.user['id'], task_id=task_id, phase=phase, started_at=time.time()))

    def stop_timer(self):
        timer = one(self.db, 'SELECT * FROM timers WHERE user_id=?', (self.user['id'],))
        require(timer, 'Таймер не запущен.')
        now = time.time()
        cursor = timer['started_at']
        while cursor < now:
            seconds = min(now - cursor, 86400)
            insert(self.db, 'time_entries', dict(task_id=timer['task_id'], user_id=self.user['id'], phase=timer['phase'], seconds=seconds, day=dt.datetime.fromtimestamp(cursor, dt.timezone(dt.timedelta(hours=3))).date().isoformat(), comment='Запись таймера. При необходимости скорректируйте время.', origin='timer', at=now))
            cursor += seconds
        self.db.execute('DELETE FROM timers WHERE user_id=?', (self.user['id'],))
        self.event(timer['task_id'], 'timer_stopped', {'seconds': now - timer['started_at']})

    def finding(self, task_id, data):
        task = self.task(task_id)
        require(task['published_at'], 'Сначала создайте задачу.')
        category = data.get('category')
        require(category in FINDINGS, 'Неизвестная причина.')
        attributed_to = task['manager_id'] if category == 'requirements' else task['developer_id'] if category == 'implementation' else None
        finding_id = insert(self.db, 'findings', dict(task_id=task_id, category=category, evidence=text(data, 'evidence', True, 6000), author_id=self.user['id'], attributed_to=attributed_to, at=time.time()))
        self.event(task_id, 'finding', {'finding_id': finding_id, 'category': category})

    def knowledge_context(self, task):
        pages = rows(self.db, 'SELECT * FROM knowledge WHERE project_id=? ORDER BY updated_at DESC LIMIT 200', (task['project_id'],))
        words = set((task['title'] + ' ' + task['requirements']).lower().split())
        pages.sort(key=lambda page: -sum(word in (page['title'] + ' ' + page['body']).lower() for word in words if len(word) > 3))
        return [{key: page[key] for key in ('id', 'title', 'body', 'source', 'version', 'updated_at')} for page in pages[:6]]

    def knowledge(self, project_id):
        self.project(project_id)
        pages = rows(self.db, 'SELECT k.*,u.name owner_name FROM knowledge k JOIN users u ON k.owner_id=u.id WHERE project_id=? ORDER BY k.title', (project_id,))
        for page in pages:
            page['versions'] = rows(self.db, 'SELECT v.*,u.name author_name FROM knowledge_versions v JOIN users u ON u.id=v.author_id WHERE page_id=? ORDER BY version DESC', (page['id'],))
        return dict(pages=pages, proposals=rows(self.db, 'SELECT p.*,u.name author_name,v.name reviewer_name FROM proposals p JOIN users u ON u.id=p.author_id LEFT JOIN users v ON v.id=p.reviewer_id WHERE project_id=? ORDER BY p.id DESC', (project_id,)))

    def propose(self, project_id, data):
        self.project(project_id)
        task_id = integer(data['task_id']) if data.get('task_id') else None
        if task_id:
            require(self.task(task_id)['project_id'] == project_id, 'Задача относится к другому проекту.')
        page_id = integer(data['page_id']) if data.get('page_id') else None
        base_version = None
        if page_id:
            page = one(self.db, 'SELECT * FROM knowledge WHERE id=? AND project_id=?', (page_id, project_id))
            require(page, 'Страница не найдена.', 404)
            base_version = integer(data.get('base_version'))
            require(base_version == page['version'], 'Страница уже изменилась. Возьмите её новую версию.', 409)
        proposal = insert(self.db, 'proposals', dict(project_id=project_id, task_id=task_id, page_id=page_id, base_version=base_version, title=text(data, 'title', True, 240), body=text(data, 'body', True, 50_000), source=text(data, 'source', True, 3000), author_id=self.user['id'], created_at=time.time()))
        return proposal

    def review_proposal(self, proposal_id, approve):
        self.manager()
        proposal = one(self.db, 'SELECT * FROM proposals WHERE id=?', (proposal_id,))
        require(proposal, 'Предложение не найдено.', 404)
        self.project(proposal['project_id'])
        require(proposal['state'] == 'pending', 'Предложение уже рассмотрено.', 409)
        now = time.time()
        if approve:
            page_id = proposal['page_id']
            if page_id:
                page = one(self.db, 'SELECT * FROM knowledge WHERE id=?', (page_id,))
                require(page['version'] == proposal['base_version'], 'Предложение устарело. Страница уже изменилась.', 409)
                version = page['version'] + 1
                update(self.db, 'knowledge', page_id, dict(title=proposal['title'], body=proposal['body'], source=proposal['source'], version=version, updated_at=now))
            else:
                require(not one(self.db, 'SELECT id FROM knowledge WHERE project_id=? AND title=?', (proposal['project_id'], proposal['title'])), 'Такая страница уже существует.', 409)
                version = 1
                page_id = insert(self.db, 'knowledge', dict(project_id=proposal['project_id'], title=proposal['title'], body=proposal['body'], source=proposal['source'], owner_id=self.user['id'], updated_at=now))
            insert(self.db, 'knowledge_versions', dict(page_id=page_id, version=version, title=proposal['title'], body=proposal['body'], source=proposal['source'], author_id=self.user['id'], at=now))
            if proposal['task_id']:
                self.event(proposal['task_id'], 'knowledge', {'page_id': page_id, 'version': version})
        update(self.db, 'proposals', proposal_id, dict(state='approved' if approve else 'rejected', reviewer_id=self.user['id'], reviewed_at=now))

    def ask(self, task_id, data):
        task = self.task(task_id)
        phase = data.get('phase', 'requirements')
        require(phase in ('requirements', 'development', 'knowledge'), 'Неизвестный этап.')
        if phase == 'requirements':
            self.manager(task)
        if phase == 'development':
            require(task['handed_at'], 'Сначала менеджер должен назначить разработчика.')
        require(not one(self.db, "SELECT id FROM assistant_jobs WHERE task_id=? AND state IN ('queued','running')", (task_id,)), 'Codex уже готовит ответ для этой задачи.', 409)
        body = text(data, 'body')
        if body:
            self.message(task_id, {'body': body, 'phase': phase})
        messages = rows(self.db, 'SELECT id,role,body FROM messages WHERE task_id=? AND phase=? ORDER BY id DESC LIMIT 20', (task_id, phase))[::-1]
        context = dict(task=snapshot(task), phase=phase, status=task['status'], row_version=task['row_version'],
                       last_message_id=messages[-1]['id'] if messages else 0, messages=messages,
                       knowledge=[{**page, 'body': page['body'][:4000]} for page in self.knowledge_context(task)],
                       findings=rows(self.db, 'SELECT category,evidence FROM findings WHERE task_id=? ORDER BY id DESC LIMIT 10', (task_id,)))
        require(len(encode(context).encode()) < 500_000, 'Контекст слишком большой. Сократите описание.')
        return insert(self.db, 'assistant_jobs', dict(task_id=task_id, author_id=self.user['id'], phase=phase, context=encode(context), created_at=time.time()))

    def apply_card(self, task_id, data):
        task = self.task(task_id)
        self.manager(task)
        message = one(self.db, "SELECT * FROM messages WHERE id=? AND task_id=? AND role='assistant' AND phase='requirements'", (integer(data.get('message_id')), task_id))
        require(message is not None, 'Предложение карточки не найдено.', 404)
        require(message['card_state'] == 'pending', 'Это предложение уже применено или устарело.', 409)
        require(integer(data.get('row_version')) == task['row_version'] == message['card_base_version'], 'Карточка уже изменилась. Попросите бота обновить предложение.', 409)
        require(not one(self.db, "SELECT id FROM messages WHERE task_id=? AND phase='requirements' AND role='human' AND id>?", (task_id, message['id'])), 'В обсуждении есть новые уточнения. Попросите бота обновить предложение.', 409)
        changes = json.loads(message['card_patch'])
        require(changes and set(changes) <= set(SCOPE_FIELDS), 'Предложение не содержит полей карточки.')
        self.edit(task_id, {**changes, 'row_version': task['row_version']})
        update(self.db, 'messages', message['id'], {'card_state': 'applied'})
        self.event(task_id, 'card_from_chat', {'message_id': message['id'], 'fields': list(changes)})

    def report(self, project_id):
        tasks = self.tasks(project_id)
        now = time.time()
        today = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
        for task in tasks:
            end_day = dt.datetime.fromtimestamp(task['completed_at'], dt.timezone(dt.timedelta(hours=3))).date() if task['completed_at'] else today
            task['overdue_days'] = max(0, (end_day - dt.date.fromisoformat(task['due_date'])).days) if task['due_date'] else None
            task['forecast_used_percent'] = None
            task['preparation_calendar_hours'] = (task['handed_at'] - task['created_at']) / 3600 if task['handed_at'] else None
            task['manager_hours'] = one(self.db, "SELECT SUM(seconds)/3600 hours FROM time_entries WHERE task_id=? AND user_id=? AND phase='requirements'", (task['id'], task['manager_id']))['hours']
            task['blocked_hours'] = 0
            blocked_at = None
            for event in rows(self.db, "SELECT detail,at FROM events WHERE task_id=? AND kind='status' ORDER BY id", (task['id'],)):
                detail = json.loads(event['detail'])
                if detail['to'] == 'blocked':
                    blocked_at = event['at']
                elif detail['from'] == 'blocked' and blocked_at:
                    task['blocked_hours'] += (event['at'] - blocked_at) / 3600
                    blocked_at = None
            if blocked_at:
                task['blocked_hours'] += (now - blocked_at) / 3600
            plan = one(self.db, 'SELECT * FROM plans WHERE task_id=? ORDER BY accepted_at,id LIMIT 1', (task['id'],))
            task['deviation'] = None
            task['comparison_note'] = 'Нет исходного прогноза'
            if plan:
                if plan['scope_version'] != task['scope_version']:
                    task['comparison_note'] = 'Требования изменились'
                elif plan['author_id'] != task['developer_id']:
                    task['comparison_note'] = 'Исполнитель изменился'
                elif task['actual_hours'] is None:
                    task['comparison_note'] = 'Нет записей времени'
                else:
                    task['forecast_used_percent'] = task['actual_hours'] / task['forecast_hours'] * 100
                    if not task['completed_at']:
                        task['comparison_note'] = 'Задача не завершена'
                    else:
                        task['deviation'] = task['forecast_used_percent'] - 100
                        task['comparison_note'] = ''
        quality = []
        for person in self.people(project_id):
            for role, category, owner in [('manager', 'requirements', 'manager_id'), ('developer', 'implementation', 'developer_id')]:
                sample = [task for task in tasks if task[owner] == person['id'] and task['completed_at'] and task['completed_at'] <= now - 14 * 86400]
                if not sample:
                    continue
                affected = 0
                for task in sample:
                    if one(self.db, 'SELECT id FROM findings WHERE task_id=? AND category=? AND attributed_to=? AND at>=? AND at<=? LIMIT 1', (task['id'], category, person['id'], task['handed_at'] or task['created_at'], task['completed_at'] + 14 * 86400)):
                        affected += 1
                quality.append(dict(name=person['name'], role=role, count=len(sample), affected=affected, percent=affected / len(sample) * 100))
        return dict(tasks=tasks, quality=quality, observation_days=14)
