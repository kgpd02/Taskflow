import React, { useEffect, useState } from "react";
import {
  PlusIcon,
  ListUnorderedIcon,
  ProjectIcon,
  BookIcon,
  SearchIcon,
  CheckIcon,
} from "@primer/octicons-react";
import {
  api,
  statuses,
  roles,
  hours,
  stamp,
  taskCode,
  Badge,
  Card,
  Button,
  Field,
  Empty,
  Modal,
} from "./ui.jsx";

export function TaskList({
  tasks,
  allTasks,
  projectId,
  manager,
  board,
  notify,
  refresh,
}) {
  const [status, setStatus] = useState("all"),
    [create, setCreate] = useState(false),
    [description, setDescription] = useState(""),
    [busy, setBusy] = useState(false);
  const displayed = tasks.filter(
    (task) => status === "all" || task.status === status,
  );
  return (
    <main className="page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">От требований до результата</p>
          <h1>{board ? "Доска задач" : "Лаборатория задач"}</h1>
          <p className="muted">
            Уточняйте требования. Согласуйте план. Сравнивайте прогноз с фактом.
          </p>
        </div>
        {manager && (
          <Button onClick={() => setCreate(true)}>
            <PlusIcon />
            Новая задача
          </Button>
        )}
      </header>
      <div className="flow-strip">
        {[
          "Проработка",
          "Передача",
          "Планирование",
          "Разработка",
          "Результат",
        ].map((item, index) => (
          <span key={item}>
            <b>{String(index + 1).padStart(2, "0")}</b>
            {item}
          </span>
        ))}
      </div>
      <div className="list-tools">
        <div className="segmented">
          <a href="#/tasks" className={!board ? "selected" : ""}>
            <ListUnorderedIcon />
            Список
          </a>
          <a href="#/board" className={board ? "selected" : ""}>
            <ProjectIcon />
            Доска
          </a>
        </div>
        <label className="filter-select">
          <span>Статус</span>
          <select
            aria-label="Фильтр по статусу"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            <option value="all">Все статусы</option>
            {Object.entries(statuses).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <span className="muted small">Задач: {displayed.length}</span>
      </div>
      {board ? (
        <div className="board">
          {Object.entries(statuses).map(([key, label]) => (
            <section key={key} className="board-column">
              <h2>
                {label}
                <small>
                  {displayed.filter((task) => task.status === key).length}
                </small>
              </h2>
              {displayed
                .filter((task) => task.status === key)
                .map((task) => (
                  <a
                    className="board-card"
                    href={`#/task/${task.id}`}
                    key={task.id}
                  >
                    <small>{taskCode(task)}</small>
                    <h3>{task.title}</h3>
                    <div className="task-card-footer">
                      <span>{task.developer_name || "Не назначен"}</span>
                    </div>
                  </a>
                ))}
            </section>
          ))}
        </div>
      ) : (
        <div className="list-layout">
          <Card
            title="Задачи проекта"
            aside={<span className="subtle-tag">{displayed.length}</span>}
          >
            {displayed.length ? (
              displayed.map((task) => (
                <article className="task-row" key={task.id}>
                  <div className="task-row-top">
                    <Badge status={task.status} />
                    <span className="muted small">{taskCode(task)}</span>
                  </div>
                  <h3>
                    <a href={`#/task/${task.id}`}>{task.title}</a>
                  </h3>
                  <p className="muted">{task.goal || "Цель ещё не описана."}</p>
                  <div className="task-card-footer">
                    <span>Менеджер: {task.manager_name}</span>
                    <span>
                      Разработчик: {task.developer_name || "Не назначен"}
                    </span>
                  </div>
                  {task.due_date && (
                    <p className="small muted">
                      Срок: {task.due_date.split("-").reverse().join(".")}
                    </p>
                  )}
                </article>
              ))
            ) : (
              <Empty>
                Задач с такими условиями нет. Измените фильтр или создайте
                черновик.
              </Empty>
            )}
          </Card>
          <aside className="stack">
            <Card title="Начните с результата" className="accent-card">
              <p className="eyebrow">Новая задача</p>
              <p className="muted">
                Опишите задачу. Бот задаст вопросы и заполнит карточку по вашим ответам.
              </p>
              {manager && (
                <Button onClick={() => setCreate(true)}>
                  <PlusIcon />
                  Обсудить с ботом
                </Button>
              )}
            </Card>
            <Card title="Состояние проекта">
              <dl className="summary-list">
                {[
                  [
                    "В проработке",
                    allTasks.filter((task) => task.status === "draft").length,
                  ],
                  [
                    "В разработке и проверке",
                    allTasks.filter((task) =>
                      ["development", "review"].includes(task.status),
                    ).length,
                  ],
                  [
                    "Завершено",
                    allTasks.filter((task) => task.status === "done").length,
                  ],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          </aside>
        </div>
      )}
      {create && (
        <Modal title="Обсудить новую задачу" onClose={() => setCreate(false)}>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              try {
                const result = await api(
                  `/api/projects/${projectId}/tasks`,
                  "POST",
                  { description },
                );
                setCreate(false);
                setDescription("");
                await refresh();
                location.hash = `/task/${result.id}?view=discussion`;
              } catch (error) {
                notify(error.message, true);
              } finally {
                setBusy(false);
              }
            }}
          >
            <Field label="Какую задачу нужно решить?">
              <textarea
                autoFocus
                required
                rows={6}
                maxLength={30000}
                value={description}
                placeholder="Опишите проблему и нужный результат своими словами…"
                onChange={(e) => setDescription(e.target.value)}
              />
            </Field>
            <div className="form-actions">
              <Button disabled={busy || !description.trim()}>Начать обсуждение</Button>
              <Button type="button" secondary onClick={() => setCreate(false)}>
                Отмена
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </main>
  );
}

export function Knowledge({
  projectId,
  selectedId,
  taskId,
  tasks,
  manager,
  notify,
}) {
  const [data, setData] = useState({ pages: [], proposals: [] }),
    [query, setQuery] = useState(""),
    [editor, setEditor] = useState(null),
    [busy, setBusy] = useState(false),
    [oldVersion, setOldVersion] = useState(null);
  const load = async () => {
    try {
      setData(await api(`/api/projects/${projectId}/knowledge`));
    } catch (error) {
      notify(error.message, true);
    }
  };
  useEffect(() => {
    load();
  }, [projectId]);
  useEffect(() => setOldVersion(null), [selectedId]);
  const selected = data.pages.find((page) => page.id === selectedId),
    current = oldVersion || selected;
  const openEditor = (page) =>
    setEditor({
      page_id: page?.id || null,
      base_version: page?.version || null,
      title: page?.title || "",
      body: page?.body || "",
      source: "",
      task_id: taskId || "",
    });
  const review = async (id, approve) => {
    setBusy(true);
    try {
      await api(
        `/api/proposals/${id}/${approve ? "approve" : "reject"}`,
        "POST",
        {},
      );
      await load();
      notify(approve ? "База знаний обновлена." : "Предложение отклонено.");
    } catch (error) {
      notify(error.message, true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Контекст для требований и планирования</p>
          <h1>База знаний продукта</h1>
          <p className="muted">
            Архитектура, правила и решения с источниками и историей изменений.
          </p>
        </div>
        <Button onClick={() => openEditor(null)}>
          <PlusIcon />
          Новая страница
        </Button>
      </header>
      <div className="knowledge-layout">
        <Card title="Подтверждённые страницы">
          <div className="inline-search">
            <SearchIcon />
            <input
              aria-label="Поиск в базе знаний"
              placeholder="Найти страницу…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          {data.pages
            .filter((page) =>
              (page.title + " " + page.body)
                .toLowerCase()
                .includes(query.toLowerCase()),
            )
            .map((page) => (
              <a
                className={`knowledge-item ${page.id === selectedId ? "selected" : ""}`}
                key={page.id}
                href={`#/knowledge/${page.id}`}
              >
                <BookIcon size={19} />
                <span>
                  <strong>{page.title}</strong>
                  <small>
                    Версия {page.version} · {stamp(page.updated_at)}
                  </small>
                </span>
              </a>
            ))}
          {!data.pages.length && (
            <Empty>
              Добавьте первую страницу с описанием продукта и источником
              сведений.
            </Empty>
          )}
        </Card>
        <div className="stack">
          {selected ? (
            <Card
              title={selected.title}
              aside={
                <Button secondary onClick={() => openEditor(selected)}>
                  Предложить изменение
                </Button>
              }
            >
              <div className="page-meta">
                <span>Версия {current.version}</span>
                <span>Ответственный: {selected.owner_name}</span>
                <span>{stamp(current.at || current.updated_at)}</span>
              </div>
              {oldVersion && (
                <div className="notice warning">
                  Открыта предыдущая версия.{" "}
                  <button
                    className="text-button"
                    onClick={() => setOldVersion(null)}
                  >
                    Вернуться к текущей
                  </button>
                </div>
              )}
              <div className="prose knowledge-body">{current.body}</div>
              <div className="source-note">
                <strong>Источник</strong>
                <p>{current.source}</p>
              </div>
              <details>
                <summary>История версий</summary>
                {selected.versions.map((version) => (
                  <button
                    className="version-button"
                    key={version.id}
                    onClick={() => setOldVersion(version)}
                  >
                    Версия {version.version} · {version.author_name} ·{" "}
                    {stamp(version.at)}
                  </button>
                ))}
              </details>
            </Card>
          ) : (
            <Card title="Знания для всей команды">
              <p className="muted">
                Выберите страницу. Изменения применяются после подтверждения
                менеджером.
              </p>
              {data.pages.map((page) => (
                <article className="knowledge-preview" key={page.id}>
                  <h3>
                    <a href={`#/knowledge/${page.id}`}>{page.title}</a>
                  </h3>
                  <p className="muted">{page.body.slice(0, 240)}…</p>
                </article>
              ))}
            </Card>
          )}
          <Card title="Предложения по обновлению">
            <p className="muted small">
              Подтверждение сохраняет новую версию. Устаревшее предложение не
              перезапишет свежие сведения.
            </p>
            {data.proposals.length ? (
              data.proposals.map((proposal) => (
                <article className="proposal" key={proposal.id}>
                  <span className={`badge proposal-${proposal.state}`}>
                    {
                      {
                        pending: "Ожидает проверки",
                        approved: "Подтверждено",
                        rejected: "Отклонено",
                      }[proposal.state]
                    }
                  </span>
                  <h3>{proposal.title}</h3>
                  <details>
                    <summary>Посмотреть предложенный текст</summary>
                    <div className="prose">{proposal.body}</div>
                  </details>
                  <p>
                    <strong>Источник:</strong> {proposal.source}
                  </p>
                  <p className="muted small">
                    Предложил: {proposal.author_name} ·{" "}
                    {stamp(proposal.created_at)}
                    {proposal.base_version
                      ? ` · Базовая версия ${proposal.base_version}`
                      : ""}
                  </p>
                  {proposal.task_id && (
                    <a className="small" href={`#/task/${proposal.task_id}`}>
                      Связанная задача
                    </a>
                  )}
                  {proposal.state === "pending" && manager && (
                    <div className="form-actions">
                      <Button
                        disabled={busy}
                        onClick={() => review(proposal.id, true)}
                      >
                        <CheckIcon />
                        Подтвердить изменение
                      </Button>
                      <Button
                        secondary
                        disabled={busy}
                        onClick={() => review(proposal.id, false)}
                      >
                        Отклонить
                      </Button>
                    </div>
                  )}
                  {proposal.reviewer_name && (
                    <p className="muted small">
                      Рассмотрел: {proposal.reviewer_name} ·{" "}
                      {stamp(proposal.reviewed_at)}
                    </p>
                  )}
                </article>
              ))
            ) : (
              <Empty>
                Предложений пока нет. Проверяйте знания после подтверждённых
                изменений продукта.
              </Empty>
            )}
          </Card>
        </div>
      </div>
      {editor && (
        <Modal
          title={
            editor.page_id ? "Предложить изменение" : "Новая страница знаний"
          }
          onClose={() => setEditor(null)}
        >
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              try {
                await api(
                  `/api/projects/${projectId}/proposals`,
                  "POST",
                  editor,
                );
                setEditor(null);
                await load();
                notify("Предложение сохранено. Ожидается подтверждение.");
              } catch (error) {
                notify(error.message, true);
              } finally {
                setBusy(false);
              }
            }}
          >
            {editor.page_id && (
              <p className="notice">
                Изменение страницы по версии {editor.base_version}.
              </p>
            )}
            <Field label="Заголовок">
              <input
                autoFocus
                required
                maxLength={240}
                value={editor.title}
                onChange={(e) =>
                  setEditor({ ...editor, title: e.target.value })
                }
              />
            </Field>
            <Field label="Текст страницы">
              <textarea
                required
                rows={9}
                maxLength={50000}
                value={editor.body}
                onChange={(e) => setEditor({ ...editor, body: e.target.value })}
              />
            </Field>
            <Field label="Источник: изменение кода, решение или документ">
              <textarea
                required
                rows={3}
                maxLength={3000}
                value={editor.source}
                onChange={(e) =>
                  setEditor({ ...editor, source: e.target.value })
                }
              />
            </Field>
            <Field label="Связанная задача">
              <select
                value={editor.task_id || ""}
                onChange={(e) =>
                  setEditor({ ...editor, task_id: e.target.value })
                }
              >
                <option value="">Без задачи</option>
                {tasks.map((task) => (
                  <option key={task.id} value={task.id}>
                    {taskCode(task)} · {task.title}
                  </option>
                ))}
              </select>
            </Field>
            <div className="form-actions">
              <Button disabled={busy}>Отправить на подтверждение</Button>
              <Button type="button" secondary onClick={() => setEditor(null)}>
                Отмена
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </main>
  );
}

export function Reports({ projectId, notify }) {
  const [data, setData] = useState(null),
    [filter, setFilter] = useState("all");
  const load = () =>
    api(`/api/projects/${projectId}/report`)
      .then(setData)
      .catch((error) => notify(error.message, true));
  useEffect(() => {
    load();
  }, [projectId]);
  if (!data)
    return <main className="page loading">Рассчитываем показатели…</main>;
  const tasks = data.tasks.filter(
      (task) => filter === "all" || task.status === filter,
    ),
    logged = data.tasks.reduce(
      (sum, task) => sum + (task.actual_hours || 0) + (task.manager_hours || 0),
      0,
    );
  return (
    <main className="page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Прогноз, факт и подтверждённые причины</p>
          <h1>Результаты работы</h1>
          <p className="muted">
            Разбирайте отклонения с учётом требований, ожиданий и записей
            времени.
          </p>
        </div>
        <Button secondary onClick={load}>
          Обновить
        </Button>
      </header>
      <div className="metric-grid">
        {[
          ["Всего задач", data.tasks.length],
          [
            "Завершено",
            data.tasks.filter((task) => task.status === "done").length,
          ],
          [
            "В ожидании",
            data.tasks.filter((task) => task.status === "blocked").length,
          ],
          ["Учтено времени", hours(logged)],
        ].map(([label, value]) => (
          <div className="metric" key={label}>
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
        ))}
      </div>
      <Card
        title="Трудозатраты и сроки по задачам"
        aside={
          <select
            aria-label="Фильтр отчёта по статусу"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="all">Все статусы</option>
            {Object.entries(statuses).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        }
      >
        <p className="muted small">
          Время проработки в календарных часах включает ожидания. Активная
          работа учитывается отдельно. Отсутствие записей не считается нулём.
          Расход прогноза показывает уже учтённую работу. Он не предсказывает
          остаток работы. Просрочка даты считается отдельно.
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Задача</th>
                <th>Менеджер / разработчик</th>
                <th>Проработка</th>
                <th>Работа менеджера</th>
                <th>Ожидание</th>
                <th>Прогноз</th>
                <th>Факт разработчика</th>
                <th>Расход прогноза</th>
                <th>Срок</th>
                <th>Отклонение</th>
              </tr>
            </thead>
            <tbody>
              {tasks.map((task) => (
                <tr key={task.id}>
                  <td>
                    <a href={`#/task/${task.id}`}>{task.title}</a>
                    <br />
                    <Badge status={task.status} />
                  </td>
                  <td>
                    {task.manager_name}
                    <br />
                    <span className="muted">
                      {task.developer_name || "Не назначен"}
                    </span>
                  </td>
                  <td>
                    {hours(task.preparation_calendar_hours)}
                    <small>календарные часы</small>
                  </td>
                  <td>{hours(task.manager_hours)}</td>
                  <td>{hours(task.blocked_hours)}</td>
                  <td>{hours(task.forecast_hours)}</td>
                  <td>{hours(task.actual_hours)}</td>
                  <td>
                    {task.forecast_used_percent === null ? (
                      "Нет данных"
                    ) : (
                      <strong
                        className={
                          task.forecast_used_percent > 100 ? "overrun" : ""
                        }
                      >
                        {task.forecast_used_percent.toFixed(1)}%
                        {task.forecast_used_percent > 100 && (
                          <small>Прогноз превышен</small>
                        )}
                      </strong>
                    )}
                  </td>
                  <td>
                    {task.due_date ? (
                      <>
                        <span>
                          {task.due_date.split("-").reverse().join(".")}
                        </span>
                        <small className={task.overdue_days ? "overrun" : ""}>
                          {task.overdue_days
                            ? `${task.completed_at ? "Завершена с опозданием" : "Просрочена"}: ${task.overdue_days} дн.`
                            : task.completed_at
                              ? "Завершена в срок"
                              : "Не просрочена"}
                        </small>
                      </>
                    ) : (
                      "Не задан"
                    )}
                  </td>
                  <td>
                    {task.deviation === null ? (
                      <span className="muted">{task.comparison_note}</span>
                    ) : (
                      <strong
                        className={task.deviation > 0 ? "overrun" : "on-track"}
                      >
                        {task.deviation > 0 ? "+" : ""}
                        {task.deviation.toFixed(1)}%
                      </strong>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="Качество по завершённым задачам">
        <p className="muted small">
          Период наблюдения: {data.observation_days} дней после завершения. В
          расчёт входят задачи с завершённым периодом. Учитываются
          подтверждённые дефекты после передачи.
        </p>
        {!data.quality.length ? (
          <Empty>
            Пока нет задач с завершённым периодом наблюдения. Показатели
            качества ещё не рассчитаны.
          </Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Сотрудник</th>
                  <th>Роль</th>
                  <th>Задач в выборке</th>
                  <th>Задач с дефектом</th>
                  <th>Доля</th>
                </tr>
              </thead>
              <tbody>
                {data.quality.map((item, index) => (
                  <tr key={index}>
                    <td>{item.name}</td>
                    <td>{roles[item.role]}</td>
                    <td>{item.count}</td>
                    <td>{item.affected}</td>
                    <td>{item.percent.toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="muted small">
          Новые требования, блокировки и ошибки прогноза учитываются отдельно.
          Для сравнения сотрудников нужны задачи сопоставимой сложности. Общий
          рейтинг не рассчитывается.
        </p>
      </Card>
    </main>
  );
}

export function Team({ projectId, notify }) {
  const [people, setPeople] = useState([]);
  useEffect(() => {
    api(`/api/projects/${projectId}/people`)
      .then((value) => setPeople(value.people))
      .catch((error) => notify(error.message, true));
  }, [projectId]);
  return (
    <main className="page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Ответственность на каждом этапе</p>
          <h1>Команда проекта</h1>
          <p className="muted">
            Менеджер готовит и передаёт задачу. Разработчик принимает план и
            фиксирует трудозатраты.
          </p>
        </div>
      </header>
      <div className="team-grid">
        {people.map((person) => (
          <Card
            key={person.id}
            title={person.name}
            aside={<span className="avatar">{person.name.slice(0, 1)}</span>}
          >
            <span className="badge">{roles[person.role]}</span>
            <p className="muted">
              {
                {
                  manager:
                    "Уточняет требования, назначает разработчика и подтверждает изменения знаний.",
                  developer:
                    "Планирует реализацию, выполняет задачу и фиксирует затраченное время.",
                  admin:
                    "Обслуживает локальную систему и имеет доступ к проекту.",
                }[person.role]
              }
            </p>
          </Card>
        ))}
      </div>
    </main>
  );
}
