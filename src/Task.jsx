import React, { useEffect, useRef, useState } from "react";
import {
  ArrowLeftIcon,
  CommentDiscussionIcon,
  ClockIcon,
  PlayIcon,
  CheckIcon,
  BookIcon,
  HistoryIcon,
} from "@primer/octicons-react";
import {
  api,
  statuses,
  phases,
  priorities,
  categories,
  hours,
  stamp,
  today,
  taskCode,
  Card,
  Button,
  Field,
  Empty,
  Badge,
  Modal,
} from "./ui.jsx";

const scopeFields = [
  ["title", "Название", 1],
  ["goal", "Цель", 3],
  ["requirements", "Требования", 5],
  ["acceptance", "Критерии приёмки", 4],
  ["edge_cases", "Граничные случаи", 3],
  ["constraints_text", "Ограничения и зависимости", 3],
];
function Requirements({ task, manager, action, reload, notify, busy, onDirtyChange }) {
  const [values, setValues] = useState({}),
    [dirty, setDirty] = useState(false),
    [version, setVersion] = useState(task.row_version);
  useEffect(() => {
    if (!dirty) {
      setValues(
        Object.fromEntries(
          [...scopeFields.map((item) => item[0]), "priority", "due_date"].map(
            (key) => [key, task[key] || ""],
          ),
        ),
      );
      setVersion(task.row_version);
    }
  }, [task.row_version, dirty]);
  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);
  const change = (key, value) => {
    setValues((previous) => ({ ...previous, [key]: value }));
    setDirty(true);
  };
  const form = (
        <form className="requirements-form"
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api(`/api/tasks/${task.id}`, "PATCH", {
                ...values,
                row_version: version,
              });
              setDirty(false);
              await reload();
              notify("Требования сохранены.");
            } catch (error) {
              notify(error.message, true);
            }
          }}
        >
          <fieldset disabled={busy}>
          {scopeFields.map(([key, label, size]) => (
            <Field label={label} key={key}>
              {size === 1 ? (
                <input
                  required
                  maxLength={240}
                  value={values[key] || ""}
                  onChange={(e) => change(key, e.target.value)}
                />
              ) : (
                <textarea
                  rows={size}
                  maxLength={30000}
                  value={values[key] || ""}
                  onChange={(e) => change(key, e.target.value)}
                />
              )}
            </Field>
          ))}
          <div className="form-row">
            <Field label="Приоритет">
              <select
                value={values.priority || "normal"}
                onChange={(e) => change("priority", e.target.value)}
              >
                {Object.entries(priorities).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Плановая дата завершения">
              <input
                type="date"
                value={values.due_date || ""}
                onChange={(e) => change("due_date", e.target.value)}
              />
            </Field>
          </div>
          <div className="form-actions">
            <Button secondary disabled={busy}>
              Сохранить требования
            </Button>
            {dirty && <Button type="button" secondary onClick={() => setDirty(false)}>Отменить правки</Button>}
          </div>
          </fieldset>
        </form>
  );
  const summary = scopeFields.map(([key, label]) => (
            <section className="text-section" key={key}>
              <h3>{label}</h3>
              <div className={`prose ${task[key] ? "" : "muted"}`}>{task[key] || "Пока не уточнено"}</div>
            </section>
  ));
  return (
    <Card title={!task.published_at ? "Карточка из обсуждения" : "Карточка задачи"}
      aside={dirty && <span className="unsaved">Есть несохранённые изменения</span>}>
      {!task.published_at && <p className="muted small">Бот заполняет карточку по вашим ответам. Проверьте её перед созданием задачи.</p>}
      <div className="requirements-summary">{summary}</div>
      {manager &&
        <details className="manual-requirements">
          <summary>Изменить вручную</summary>
          {form}
        </details>
      }
      {manager && !task.published_at && <>
        <Button disabled={busy || dirty || !task.goal || !task.requirements || !task.acceptance}
          onClick={() => action("publish", {}, "Задача создана. Назначьте разработчика.")}>
          Подтвердить и создать задачу
        </Button>
      </>}
    </Card>
  );
}
function Discussion({ data, action, busy, manager, requirementsDirty }) {
  const messagesRef = useRef(null);
  const [phase, setPhase] = useState(
      data.task.handed_at ? "development" : "requirements",
    ),
    [body, setBody] = useState("");
  const pending = data.jobs.some((job) =>
    ["queued", "running"].includes(job.state),
  );
  useEffect(() => {
    if (messagesRef.current)
      messagesRef.current.scrollTop = messagesRef.current.scrollHeight;
  }, [data.messages.length]);
  return (
    <Card
      className="discussion-card"
      title={!data.task.published_at ? "Обсудите задачу с ботом" : "Обсуждение с Codex"}
      aside={<CommentDiscussionIcon size={21} />}
    >
      <p className="muted small">
        {!data.task.published_at
          ? "Опишите результат и ответьте на вопросы. Бот заполнит карточку на вкладке «Карточка задачи»."
          : "Уточняйте требования и обсуждайте план. Изменения согласованной карточки подтверждает менеджер."}
      </p>
      <div className="messages" ref={messagesRef}>
        {data.messages.map((item) => (
          <article key={item.id} className={`message message-${item.role}`}>
            <header>
              <strong>
                {item.role === "assistant" ? "Codex" : item.author_name}
              </strong>
              <span>
                {phases[item.phase]} · {stamp(item.at)}
              </span>
            </header>
            <div className="prose">{item.body}</div>
            {item.role === "assistant" && (
              <footer>
                <span>Версия требований {item.scope_version}</span>
                {item.card_state === "applied" && <span className="card-sync">Карточка обновлена по обсуждению.</span>}
                {item.card_state === "stale" && <span>Карточка или обсуждение уже изменились. Запросите новый ответ.</span>}
                {JSON.parse(item.sources).map((source) => (
                  <a href={`#/knowledge/${source.id}`} key={source.id}>
                    {source.title} · в{source.version}
                  </a>
                ))}
              </footer>
            )}
            {item.card_state === "pending" && manager && (
              <div className="card-proposal">
                <strong>Изменения карточки из обсуждения</strong>
                {Object.entries(JSON.parse(item.card_patch || "{}")).map(([key, value]) => (
                  <section className="text-section" key={key}>
                    <h3>{scopeFields.find(([field]) => field === key)?.[1] || key}</h3>
                    <div className="prose">{value}</div>
                  </section>
                ))}
                {item.card_base_version === data.task.row_version && !data.messages.some((message) => message.phase === "requirements" && message.role === "human" && message.id > item.id)
                  ? <Button type="button" disabled={busy || pending || requirementsDirty}
                      onClick={() => action("apply-card", {message_id: item.id, row_version: data.task.row_version}, "Изменения из обсуждения применены.")}>Применить к карточке</Button>
                  : <p className="muted small">Появились новые изменения. Попросите бота обновить предложение.</p>}
              </div>
            )}
          </article>
        ))}
      </div>
      {!data.messages.length && (
        <Empty>
          Расскажите, какую задачу нужно решить. Бот уточнит детали и соберёт карточку.
        </Empty>
      )}
      {pending && (
        <div className="notice" role="status">
          <span className="pulse" />
          Codex готовит ответ. Новые сообщения появятся автоматически.
        </div>
      )}
      {data.jobs[0]?.state === "error" && (
        <div className="notice warning">{data.jobs[0].error}</div>
      )}
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (busy || pending || requirementsDirty) return;
          if (await action("assistant", { body, phase }, "Сообщение отправлено боту."))
            setBody((current) => current === body ? "" : current);
        }}
      >
        {data.task.published_at && <Field label="Этап обсуждения">
          <select value={phase} onChange={(e) => setPhase(e.target.value)}>
            {Object.entries(phases).map(([key, label]) => (
              <option
                key={key}
                value={key}
                disabled={(key === "development" && !data.task.handed_at) || (key === "requirements" && !manager)}
              >
                {label}
              </option>
            ))}
          </select>
        </Field>}
        <Field label="Сообщение">
          <textarea
            rows={3}
            maxLength={30000}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Уточнение, вопрос или принятое решение…"
          />
        </Field>
        <div className="form-actions">
          <Button disabled={busy || pending || requirementsDirty}>
            <CommentDiscussionIcon />
            {body.trim() ? "Отправить" : phase === "development"
              ? "Предложить план"
              : phase === "knowledge"
                ? "Проверить знания"
                : "Уточнить требования"}
          </Button>
        </div>
        {requirementsDirty && <p className="muted small">Сохраните или отмените ручные правки перед отправкой сообщения.</p>}
      </form>
    </Card>
  );
}
function Planning({ data, developer, action, busy }) {
  const [plan, setPlan] = useState({
    steps: "",
    assumptions: "",
    low: "",
    likely: "",
    high: "",
  });
  const task = data.task,
    current = data.plans.find(
      (item) =>
        item.scope_version === task.scope_version &&
        item.author_id === task.developer_id,
    );
  const expected =
    plan.low && plan.likely && plan.high
      ? (Number(plan.low) + 4 * Number(plan.likely) + Number(plan.high)) / 6
      : null;
  return (
    <Card title="План и прогноз трудозатрат">
      <p className="muted small">
        Прогноз выражен в часах работы. Дата завершения зависит также от
        загрузки и ожиданий.
      </p>
      {data.plans.map((item) => (
        <article className="plan" key={item.id}>
          <div className="task-card-footer">
            <strong>Версия требований {item.scope_version}</strong>
            <span>
              {item.author_name} · {stamp(item.accepted_at)}
            </span>
          </div>
          <div className="plan-values">
            <div>
              <small>Диапазон</small>
              <strong>
                {hours(item.low)} — {hours(item.high)}
              </strong>
            </div>
            <div>
              <small>Ожидаемые трудозатраты</small>
              <strong>
                {hours((item.low + 4 * item.likely + item.high) / 6)}
              </strong>
            </div>
          </div>
          <h3>Шаги реализации и проверки</h3>
          <div className="prose">{item.steps}</div>
          <h3>Допущения и риски</h3>
          <div className="prose">{item.assumptions}</div>
        </article>
      ))}
      {developer && !current && task.status !== "done" ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            action(
              "plans",
              { ...plan, scope_version: task.scope_version },
              "План и прогноз приняты.",
            );
          }}
        >
          <Field label="Шаги реализации и проверки">
            <textarea
              required
              rows={5}
              maxLength={30000}
              value={plan.steps}
              onChange={(e) => setPlan({ ...plan, steps: e.target.value })}
            />
          </Field>
          <Field label="Допущения, риски и зависимости">
            <textarea
              required
              rows={3}
              maxLength={30000}
              value={plan.assumptions}
              onChange={(e) =>
                setPlan({ ...plan, assumptions: e.target.value })
              }
            />
          </Field>
          <div className="form-row three">
            {[
              ["low", "Минимум, ч"],
              ["likely", "Обычно, ч"],
              ["high", "Максимум, ч"],
            ].map(([key, label]) => (
              <Field label={label} key={key}>
                <input
                  required
                  type="number"
                  min="0.1"
                  max="10000"
                  step="0.1"
                  value={plan[key]}
                  onChange={(e) => setPlan({ ...plan, [key]: e.target.value })}
                />
              </Field>
            ))}
          </div>
          <p className="muted small">
            Ожидаемое время = (минимум + 4 × обычно + максимум) / 6
            {expected ? ` = ${hours(expected)}` : ""}.
          </p>
          <Button disabled={busy}>
            <CheckIcon />
            Принять план и прогноз
          </Button>
        </form>
      ) : (
        !data.plans.length && (
          <Empty>
            План принимает назначенный разработчик до начала разработки.
          </Empty>
        )
      )}
    </Card>
  );
}
function TimeTracking({
  data,
  user,
  manager,
  developer,
  timer,
  action,
  reload,
  busy,
  notify,
}) {
  const [form, setForm] = useState({ hours: "", day: today(), comment: "" }),
    [correcting, setCorrecting] = useState(null);
  const phase = manager ? "requirements" : "development";
  const plan = data.plans.find(
    (item) =>
      item.scope_version === data.task.scope_version &&
      item.author_id === user.id,
  );
  const needsPlan = phase === "development" && !plan;
  const firstDay = plan
    ? new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(
        new Date(plan.accepted_at * 1000),
      )
    : undefined;
  return (
    <Card title="Учёт времени" aside={<ClockIcon size={21} />}>
      <p className="muted small">
        Сохраняйте реальные трудозатраты. Время ожидания в них не входит.
      </p>
      {(manager || developer) && (
        <>
          {needsPlan && (
            <p className="notice">
              Перед учётом разработки примите план и прогноз для текущих
              требований.
            </p>
          )}
          <div className="timer-controls">
            <span>
              {timer?.task_id === data.task.id
                ? "Таймер работает"
                : `Вид работы: ${phases[phase]}`}
            </span>
            <Button
              type="button"
              secondary
              disabled={
                busy ||
                !!timer ||
                data.task.status === "done" ||
                needsPlan ||
                (phase === "development" &&
                  !["development", "review"].includes(data.task.status))
              }
              onClick={() => action("timer", { phase }, "Таймер запущен.")}
            >
              <PlayIcon />
              Запустить таймер
            </Button>
          </div>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (await action("time", { ...form, phase }, "Время сохранено."))
                setForm({ ...form, hours: "", comment: "" });
            }}
          >
            <div className="form-row">
              <Field label="Затрачено, ч">
                <input
                  required
                  type="number"
                  min="0.01"
                  max="24"
                  step="0.01"
                  value={form.hours}
                  onChange={(e) => setForm({ ...form, hours: e.target.value })}
                />
              </Field>
              <Field label="Дата работы">
                <input
                  required
                  type="date"
                  min={phase === "development" ? firstDay : undefined}
                  max={today()}
                  value={form.day}
                  onChange={(e) => setForm({ ...form, day: e.target.value })}
                />
              </Field>
            </div>
            <Field label="Что было сделано">
              <input
                required
                maxLength={1000}
                value={form.comment}
                onChange={(e) => setForm({ ...form, comment: e.target.value })}
              />
            </Field>
            <Button secondary disabled={busy || needsPlan}>
              Добавить запись времени
            </Button>
          </form>
        </>
      )}
      <div className="time-list">
        {data.time_entries.map((entry) => (
          <div className="time-row" key={entry.id}>
            <div>
              <strong>{hours(entry.seconds / 3600)}</strong>
              <span>
                {entry.user_name} · {phases[entry.phase]} · {entry.day}
              </span>
              <p>{entry.comment}</p>
            </div>
            {entry.user_id === user.id && (
              <button
                className="text-button"
                onClick={() =>
                  setCorrecting({ ...entry, hours: entry.seconds / 3600 })
                }
              >
                Исправить
              </button>
            )}
          </div>
        ))}
      </div>
      {correcting && (
        <Modal
          title="Исправить запись времени"
          onClose={() => setCorrecting(null)}
        >
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await api(`/api/time/${correcting.id}`, "PATCH", {
                  hours: correcting.hours,
                  comment: correcting.comment,
                });
                setCorrecting(null);
                await reload();
                notify("Запись исправлена. История сохранена.");
              } catch (error) {
                notify(error.message, true);
              }
            }}
          >
            <Field label="Затрачено, ч">
              <input
                required
                type="number"
                min="0.01"
                max="24"
                step="0.01"
                value={correcting.hours}
                onChange={(e) =>
                  setCorrecting({ ...correcting, hours: e.target.value })
                }
              />
            </Field>
            <Field label="Что было сделано">
              <textarea
                required
                rows={3}
                value={correcting.comment}
                onChange={(e) =>
                  setCorrecting({ ...correcting, comment: e.target.value })
                }
              />
            </Field>
            <Button>Сохранить исправление</Button>
          </form>
        </Modal>
      )}
    </Card>
  );
}
function Quality({ data, action, busy }) {
  const [form, setForm] = useState({ category: "requirements", evidence: "" });
  return (
    <Card title="Качество и причины отклонений">
      <p className="muted small">
        Причину подтверждает человек. Новые требования, блокировки и дефекты
        учитываются отдельно.
      </p>
      {data.findings.map((item) => (
        <article className="finding" key={item.id}>
          <strong>{categories[item.category]}</strong>
          <div className="prose">{item.evidence}</div>
          <p className="small muted">
            Подтвердил: {item.author_name} · {stamp(item.at)}
          </p>
        </article>
      ))}
      {data.task.published_at ? (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (await action("findings", form, "Причина зарегистрирована."))
              setForm({ ...form, evidence: "" });
          }}
        >
          <Field label="Причина">
            <select
              value={form.category}
              onChange={(e) => setForm({ ...form, category: e.target.value })}
            >
              {Object.entries(categories).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Основание и подтверждение">
            <textarea
              required
              rows={3}
              maxLength={6000}
              value={form.evidence}
              onChange={(e) => setForm({ ...form, evidence: e.target.value })}
            />
          </Field>
          <Button secondary disabled={busy}>
            Зафиксировать причину
          </Button>
        </form>
      ) : (
        <Empty>
          Причины отклонений можно зарегистрировать после создания задачи.
        </Empty>
      )}
    </Card>
  );
}
function Controls({ data, manager, developer, action, busy }) {
  const task = data.task;
  const [assignee, setAssignee] = useState(task.developer_id || ""),
    [target, setTarget] = useState(""),
    [reason, setReason] = useState("");
  const transitions = {
    planning: ["development", "blocked"],
    development: ["review", "blocked"],
    review: ["development", "done", "blocked"],
    done: ["development"],
    blocked: [task.blocked_from],
  };
  const options = (transitions[task.status] || []).filter(Boolean);
  return (
    <Card title="Управление задачей">
      <dl className="summary-list">
        <div>
          <dt>Статус</dt>
          <dd>
            <Badge status={task.status} />
          </dd>
        </div>
        <div>
          <dt>Приоритет</dt>
          <dd>{priorities[task.priority]}</dd>
        </div>
        <div>
          <dt>Срок</dt>
          <dd>
            {task.due_date
              ? task.due_date.split("-").reverse().join(".")
              : "Не задан"}
          </dd>
        </div>
      </dl>
      {manager && task.published_at && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            action(
              "assign",
              { developer_id: assignee },
              "Разработчик назначен.",
            );
          }}
        >
          <Field label="Разработчик">
            <select
              required
              value={assignee}
              onChange={(e) => setAssignee(e.target.value)}
            >
              <option value="">Выберите исполнителя</option>
              {data.people
                .filter((person) =>
                  ["developer", "admin"].includes(person.role),
                )
                .map((person) => (
                  <option key={person.id} value={person.id}>
                    {person.name}
                  </option>
                ))}
            </select>
          </Field>
          <Button secondary disabled={busy || !assignee}>
            Передать разработчику
          </Button>
        </form>
      )}
      {(manager || developer) && options.length > 0 && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (
              await action(
                "status",
                { status: target, reason },
                "Статус изменён.",
              )
            ) {
              setTarget("");
              setReason("");
            }
          }}
        >
          <Field label="Новый статус">
            <select
              required
              value={target}
              onChange={(e) => setTarget(e.target.value)}
            >
              <option value="">Выберите статус</option>
              {options.map((key) => (
                <option key={key} value={key}>
                  {statuses[key]}
                </option>
              ))}
            </select>
          </Field>
          {target === "blocked" && (
            <Field label="Причина ожидания">
              <textarea
                required
                rows={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </Field>
          )}
          <Button disabled={busy || !target}>Изменить статус</Button>
        </form>
      )}
    </Card>
  );
}
export function TaskPage({ id, user, timer, refresh, epoch, notify, initialView = "card" }) {
  const [data, setData] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [requirementsDirty, setRequirementsDirty] = useState(false),
    [view, setView] = useState(initialView === "discussion" ? "discussion" : "card");
  useEffect(() => setView(initialView === "discussion" ? "discussion" : "card"), [initialView]);
  const load = async () => {
    try {
      const result = await api(`/api/tasks/${id}`);
      setData(result);
      setError("");
    } catch (err) {
      setError(err.message);
    }
  };
  useEffect(() => {
    setRequirementsDirty(false);
  }, [id]);
  useEffect(() => {
    load();
  }, [id, epoch]);
  useEffect(() => {
    if (!data?.jobs.some((job) => ["queued", "running"].includes(job.state)))
      return;
    const interval = setInterval(load, 3000);
    return () => clearInterval(interval);
  }, [data?.jobs.map((job) => job.state).join(",")]);
  const reload = async () => {
    await load();
    await refresh();
  };
  const action = async (path, body = {}, success = "Изменения сохранены.") => {
    setBusy(true);
    try {
      await api(`/api/tasks/${id}/${path}`, "POST", body);
      await reload();
      notify(success);
      return true;
    } catch (err) {
      notify(err.message, true);
      return false;
    } finally {
      setBusy(false);
    }
  };
  if (error && !data)
    return (
      <main className="page">
        <div className="notice warning">{error}</div>
      </main>
    );
  if (!data) return <main className="page loading">Загружаем задачу…</main>;
  const task = data.task,
    manager =
      user.role === "admin" ||
      (user.role === "manager" && user.id === task.manager_id),
    developer = user.id === task.developer_id,
    pending = data.jobs.some((job) => ["queued", "running"].includes(job.state)),
    current = data.plans.find(
      (plan) =>
        plan.scope_version === task.scope_version &&
        plan.author_id === task.developer_id,
    );
  return (
    <main className="page">
      <a className="back-link" href="#/tasks">
        <ArrowLeftIcon />
        Все задачи
      </a>
      <header className="page-heading">
        <div>
          <p className="eyebrow">
            {taskCode(task)} · Версия требований {task.scope_version}
          </p>
          <h1>{task.title}</h1>
          <p className="muted">
            Менеджер:{" "}
            {data.people.find((person) => person.id === task.manager_id)?.name}{" "}
            · Разработчик:{" "}
            {data.people.find((person) => person.id === task.developer_id)
              ?.name || "Не назначен"}
          </p>
        </div>
        <Badge status={task.status} />
      </header>
      {task.status === "ready" && (
        <div className="notice">
          Задача создана. Менеджер назначает разработчика в блоке «Управление
          задачей».
        </div>
      )}
      {task.handed_at && !current && (
        <div className="notice warning">
          Для текущей версии требований нужен принятый план. Исходные прогнозы
          сохранены.
        </div>
      )}
      {task.status === "done" && (
        <div className="notice">
          Задача завершена. Проверьте, какие сведения о продукте нужно обновить
          в базе знаний.
        </div>
      )}
      <nav className="task-section-nav" aria-label="Разделы задачи">
        <a href={`#/task/${id}?view=card`} aria-current={view === "card" ? "page" : undefined}>Карточка задачи</a>
        <a href={`#/task/${id}?view=discussion`} aria-current={view === "discussion" ? "page" : undefined}>Обсуждение с ботом</a>
      </nav>
      <div className="detail-layout task-workspace">
        <div className="stack">
          <div hidden={view !== "card"}>
            <Requirements key={task.id} task={task} manager={manager} action={action}
              reload={reload} notify={notify} busy={busy || pending}
              onDirtyChange={setRequirementsDirty} />
          </div>
          <div hidden={view !== "discussion"}>
            <Discussion key={task.id} data={data} action={action} busy={busy} manager={manager} requirementsDirty={requirementsDirty} />
          </div>
          {task.published_at && <><Planning
            data={data}
            developer={developer}
            action={action}
            busy={busy}
          />
          <TimeTracking
            data={data}
            user={user}
            manager={manager}
            developer={developer}
            timer={timer}
            action={action}
            reload={reload}
            busy={busy}
            notify={notify}
          />
          <Quality data={data} action={action} busy={busy} /></>}
        </div>
        <aside className="stack task-supporting-info">
          {task.published_at && <Controls
            data={data}
            manager={manager}
            developer={developer}
            action={action}
            busy={busy}
          />}
          <Card title="Связанные знания" aside={<BookIcon size={20} />}>
            <p className="muted small">
              Контекст продукта для обсуждения и планирования.
            </p>
            {data.knowledge.map((page) => (
              <article className="source-card" key={page.id}>
                <a href={`#/knowledge/${page.id}`}>{page.title}</a>
                <small>
                  Версия {page.version} · {stamp(page.updated_at)}
                </small>
                <p>
                  {page.body.slice(0, 150)}
                  {page.body.length > 150 ? "…" : ""}
                </p>
              </article>
            ))}
            <a className="button secondary" href={`#/knowledge?task=${id}`}>
              Предложить обновление знаний
            </a>
          </Card>
          <Card title="История задачи" aside={<HistoryIcon size={20} />}>
            <dl className="dates">
              {[
                ["created_at", "Начало проработки"],
                ["published_at", "Задача создана"],
                ["handed_at", "Передана разработчику"],
                ["started_at", "Начало разработки"],
                ["completed_at", "Завершение"],
              ].map(([key, label]) => (
                <div key={key}>
                  <dt>{label}</dt>
                  <dd>{stamp(task[key])}</dd>
                </div>
              ))}
            </dl>
            <details>
              <summary>События задачи</summary>
              {data.events.map((event) => (
                <div className="event" key={event.id}>
                  <strong>
                    {{
                      created: "Черновик создан",
                      published: "Задача создана",
                      assigned: "Разработчик назначен",
                      edited: "Требования изменены",
                      card_from_chat: "Карточка заполнена из обсуждения",
                      status: "Статус изменён",
                      plan: "План принят",
                      time: "Время зарегистрировано",
                      finding: "Причина зарегистрирована",
                      knowledge: "База знаний обновлена",
                      timer_stopped: "Таймер остановлен",
                      time_corrected: "Время скорректировано",
                    }[event.kind] || event.kind}
                  </strong>
                  <small>
                    {event.actor_name} · {stamp(event.at)}
                  </small>
                  {event.kind === "status" && (
                    <p>
                      {statuses[JSON.parse(event.detail).from]} →{" "}
                      {statuses[JSON.parse(event.detail).to]}
                      {JSON.parse(event.detail).reason &&
                        ` · ${JSON.parse(event.detail).reason}`}
                    </p>
                  )}
                </div>
              ))}
            </details>
          </Card>
        </aside>
      </div>
    </main>
  );
}
