import React, { useEffect, useState, useRef } from "react";
import { XIcon, LightBulbIcon } from "@primer/octicons-react";
export const statuses = {
  draft: "Проработка",
  ready: "Готова к передаче",
  planning: "Планирование",
  development: "Разработка",
  review: "Проверка",
  blocked: "Ожидание",
  done: "Завершена",
};
export const roles = {
  manager: "Менеджер",
  developer: "Разработчик",
  admin: "Администратор",
};
export const phases = {
  requirements: "Требования",
  development: "Разработка",
  knowledge: "База знаний",
};
export const priorities = {
  low: "Низкий",
  normal: "Обычный",
  high: "Высокий",
  urgent: "Срочный",
};
export const categories = {
  requirements: "Дефект требований",
  implementation: "Дефект реализации",
  scope: "Новые требования",
  blocker: "Внешняя блокировка",
  estimate: "Ошибка прогноза",
};
export let csrf = "";
export function setCsrf(value) {
  csrf = value;
}
export async function api(path, method = "GET", body) {
  const response = await fetch(`${import.meta.env.BASE_URL.replace(/\/$/, "")}${path}`, {
    method,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || "Не удалось выполнить действие.");
    error.status = response.status;
    throw error;
  }
  return result;
}
export const hours = (value) =>
  value === null || value === undefined
    ? "Нет данных"
    : `${Number(value).toLocaleString("ru-RU", { maximumFractionDigits: 2 })} ч`;
export const stamp = (value) =>
  value
    ? new Date(value * 1000).toLocaleString("ru-RU", {
        timeZone: "Europe/Moscow",
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
export const today = () =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(
    new Date(),
  );
export const taskCode = (task) =>
  task.published_at ? `LAB-${task.id}` : `Черновик ${task.id}`;
export function Badge({ status }) {
  return (
    <span className={`badge status-${status}`}>
      {statuses[status] || status}
    </span>
  );
}
export function Field({ label, children }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  );
}
export function Button({ secondary = false, children, ...props }) {
  return (
    <button className={`button ${secondary ? "secondary" : ""}`} {...props}>
      {children}
    </button>
  );
}
export function Card({ title, aside, children, className = "" }) {
  return (
    <section className={`card ${className}`}>
      <div className="card-heading">
        <h2>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}
export function Empty({ children }) {
  return (
    <div className="empty">
      <LightBulbIcon size={22} />
      <p>{children}</p>
    </div>
  );
}
export function Modal({ title, onClose, children }) {
  const dialog = useRef(null),
    close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const previous = document.activeElement;
    const controls = () =>
      Array.from(
        dialog.current.querySelectorAll(
          "button:not(:disabled),input:not(:disabled),textarea:not(:disabled),select:not(:disabled),a[href]",
        ),
      );
    if (!dialog.current.contains(document.activeElement))
      controls()[0]?.focus();
    const handler = (e) => {
      if (e.key === "Escape") close.current();
      if (e.key === "Tab") {
        const items = controls(),
          first = items[0],
          last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    addEventListener("keydown", handler);
    return () => {
      removeEventListener("keydown", handler);
      previous?.focus();
    };
  }, []);
  return (
    <div
      className="modal-scrim"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <section
        ref={dialog}
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="card-heading">
          <h2>{title}</h2>
          <button
            className="icon-button"
            aria-label="Закрыть окно"
            onClick={onClose}
          >
            <XIcon size={20} />
          </button>
        </div>
        {children}
      </section>
    </div>
  );
}
export function useRoute() {
  const read = () => {
    const [path, query = ""] = location.hash.replace(/^#\/?/, "").split("?");
    return {
      parts: (path || "tasks").split("/"),
      params: new URLSearchParams(query),
    };
  };
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const change = () => setRoute(read());
    addEventListener("hashchange", change);
    return () => removeEventListener("hashchange", change);
  }, []);
  return route;
}
