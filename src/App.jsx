import React, { useEffect, useState } from "react";
import {
  IssueOpenedIcon,
  BookIcon,
  GraphIcon,
  PeopleIcon,
  SearchIcon,
  ClockIcon,
  StopIcon,
  SignOutIcon,
  CheckIcon,
  AlertIcon,
  ThreeBarsIcon,
  XIcon,
  ProjectIcon,
} from "@primer/octicons-react";
import { api, setCsrf, roles, Button, Field, useRoute } from "./ui.jsx";
import { TaskList, Knowledge, Reports, Team } from "./Views.jsx";
import { TaskPage } from "./Task.jsx";

function Login({ onLogin }) {
  const demoPassword = import.meta.env.VITE_PUBLIC_DEMO_MANAGER_PASSWORD;
  const [login, setLogin] = useState(""),
    [password, setPassword] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <main className="login-page">
      <section className="login-card">
        <p className="wordmark">
          Taskflow<span>LAB</span>
        </p>
        <p className="eyebrow">От требований до результата</p>
        <h1>Рабочее пространство команды</h1>
        <p className="muted">
          Задачи, знания и обсуждение с Codex в одной системе.
        </p>
        {demoPassword && (
          <aside className="notice login-demo" aria-label="Демонстрационный доступ">
            <strong>Демонстрационный доступ</strong>
            <div>Логин: <code>manager</code></div>
            <div>Пароль: <code>{demoPassword}</code></div>
            <Button type="button" onClick={() => {
              setLogin("manager");
              setPassword(demoPassword);
              setError("");
            }}>
              Заполнить поля
            </Button>
          </aside>
        )}
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError("");
            try {
              await api("/api/login", "POST", { login, password });
              await onLogin();
            } catch (err) {
              setError(err.message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <Field label="Имя пользователя">
            <input
              autoFocus
              autoComplete="username"
              required
              value={login}
              onChange={(e) => setLogin(e.target.value)}
            />
          </Field>
          <Field label="Пароль">
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          {error && (
            <div className="notice warning" role="alert">
              {error}
            </div>
          )}
          <Button disabled={busy}>{busy ? "Входим…" : "Войти"}</Button>
        </form>
        <p className="login-foot">
          Самостоятельная система сопровождения разработки
        </p>
      </section>
    </main>
  );
}
function Timer({ timer, stop }) {
  const [now, setNow] = useState(Date.now() / 1000);
  useEffect(() => {
    if (!timer) return;
    const interval = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(interval);
  }, [timer]);
  if (!timer) return null;
  const s = Math.max(0, Math.floor(now - timer.started_at));
  return (
    <div className="running-timer">
      <ClockIcon />
      <a href={`#/task/${timer.task_id}`}>{timer.title}</a>
      <strong>
        {String(Math.floor(s / 3600)).padStart(2, "0")}:
        {String(Math.floor((s % 3600) / 60)).padStart(2, "0")}:
        {String(s % 60).padStart(2, "0")}
      </strong>
      <button aria-label="Остановить таймер" onClick={stop}>
        <StopIcon />
      </button>
    </div>
  );
}
export function App() {
  const route = useRoute();
  const [session, setSession] = useState(null),
    [initial, setInitial] = useState(true),
    [tasks, setTasks] = useState([]),
    [projectId, setProjectId] = useState(null),
    [search, setSearch] = useState(""),
    [toast, setToast] = useState(null),
    [mobile, setMobile] = useState(false),
    [epoch, setEpoch] = useState(0);
  const notify = (message, error = false) => setToast({ message, error });
  const loadSession = async () => {
    try {
      const value = await api("/api/session");
      setCsrf(value.csrf);
      setSession(value);
      setProjectId((current) => current || value.projects[0]?.id);
    } catch (error) {
      if (error.status === 401) setSession(null);
      else notify(error.message, true);
    } finally {
      setInitial(false);
    }
  };
  useEffect(() => {
    loadSession();
  }, []);
  const refresh = async () => {
    await loadSession();
    setEpoch((value) => value + 1);
  };
  useEffect(() => {
    if (session && projectId)
      api(`/api/projects/${projectId}/tasks`)
        .then((value) => setTasks(value.tasks))
        .catch((error) => notify(error.message, true));
  }, [projectId, session?.user.id, epoch]);
  useEffect(() => {
    setMobile(false);
    window.scrollTo(0, 0);
  }, [route.parts.join("/")]);
  useEffect(() => {
    if (toast) {
      const timer = setTimeout(() => setToast(null), 6500);
      return () => clearTimeout(timer);
    }
  }, [toast]);
  if (initial)
    return <div className="loading">Загружаем рабочее пространство…</div>;
  if (!session) return <Login onLogin={loadSession} />;
  const project = session.projects.find((item) => item.id === projectId),
    view = route.parts[0],
    recordId = Number(route.parts[1]),
    manager = ["manager", "admin"].includes(session.user.role);
  return (
    <div className="application">
      <header className="topbar">
        <button
          className="icon-button mobile-menu"
          aria-label="Открыть меню"
          onClick={() => setMobile(!mobile)}
        >
          <ThreeBarsIcon size={22} />
        </button>
        <a href="#/tasks" className="wordmark">
          Taskflow<span>LAB</span>
        </a>
        <div className="global-search">
          <SearchIcon />
          <input
            aria-label="Поиск задач"
            placeholder="Найти задачу…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              if (!["tasks", "board"].includes(view)) location.hash = "/tasks";
            }}
          />
        </div>
        <span className="topbar-role">{roles[session.user.role]}</span>
        <span className="avatar">{session.user.name.slice(0, 1)}</span>
      </header>
      <aside className={`sidebar ${mobile ? "sidebar-open" : ""}`}>
        <div className="project-heading">
          <span className="project-avatar">
            <ProjectIcon size={20} />
          </span>
          <div>
            <strong>{project?.name}</strong>
            <small>Рабочий проект</small>
          </div>
        </div>
        <nav aria-label="Основное меню">
          {[
            ["tasks", IssueOpenedIcon, "Задачи"],
            ["board", ProjectIcon, "Доска задач"],
            ["knowledge", BookIcon, "База знаний"],
            ["reports", GraphIcon, "Результаты"],
            ["team", PeopleIcon, "Команда"],
          ].map(([key, Icon, label]) => (
            <a
              key={key}
              href={`#/${key}`}
              className={
                view === key || (view === "task" && key === "tasks")
                  ? "active"
                  : ""
              }
            >
              <Icon size={19} />
              {label}
              {key === "tasks" && (
                <span className="nav-count">{tasks.length}</span>
              )}
            </a>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div>
            <strong>{session.user.name}</strong>
            <small>{roles[session.user.role]}</small>
          </div>
          <button
            className="icon-button"
            aria-label="Выйти"
            onClick={async () => {
              try {
                await api("/api/logout", "POST", {});
                setCsrf("");
                setSession(null);
              } catch (error) {
                notify(error.message, true);
              }
            }}
          >
            <SignOutIcon size={20} />
          </button>
        </div>
      </aside>
      {mobile && (
        <button
          className="sidebar-backdrop"
          aria-label="Закрыть меню"
          onClick={() => setMobile(false)}
        />
      )}
      <div className="workspace">
        <Timer
          timer={session.timer}
          stop={async () => {
            try {
              await api("/api/timer/stop", "POST", {});
              await refresh();
              notify("Время сохранено.");
            } catch (error) {
              notify(error.message, true);
            }
          }}
        />
        {toast && (
          <div
            className={`toast ${toast.error ? "toast-error" : ""}`}
            role={toast.error ? "alert" : "status"}
          >
            {toast.error ? <AlertIcon /> : <CheckIcon />}
            <span>{toast.message}</span>
            <button
              aria-label="Закрыть уведомление"
              onClick={() => setToast(null)}
            >
              <XIcon />
            </button>
          </div>
        )}
        {["tasks", "board"].includes(view) && (
          <TaskList
            tasks={tasks.filter((task) =>
              (task.title + " " + task.id)
                .toLowerCase()
                .includes(search.toLowerCase()),
            )}
            allTasks={tasks}
            projectId={projectId}
            manager={manager}
            board={view === "board"}
            notify={notify}
            refresh={refresh}
          />
        )}
        {view === "task" && (
          <TaskPage
            key={recordId}
            id={recordId}
            initialView={route.params.get("view")}
            user={session.user}
            timer={session.timer}
            refresh={refresh}
            epoch={epoch}
            notify={notify}
          />
        )}
        {view === "knowledge" && (
          <Knowledge
            projectId={projectId}
            selectedId={recordId}
            taskId={Number(route.params.get("task")) || null}
            tasks={tasks}
            manager={manager}
            notify={notify}
          />
        )}
        {view === "reports" && (
          <Reports projectId={projectId} notify={notify} />
        )}
        {view === "team" && <Team projectId={projectId} notify={notify} />}
        {!["tasks", "board", "task", "knowledge", "reports", "team"].includes(
          view,
        ) && (
          <main className="page">
            Раздел не найден. Выберите раздел в меню.
          </main>
        )}
      </div>
    </div>
  );
}
