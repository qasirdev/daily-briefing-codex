"use client";

import { useRef, useState, type FormEvent } from "react";
import { ApiError, send, type Failure } from "@/lib/api";
import { taskList, type Task } from "@/lib/schema";
import { useSession } from "@/lib/session";
import { shortDay } from "@/lib/time";
import { useLoad } from "@/lib/use-load";
import { failureText, PRIORITIES } from "@/lib/words";
import { Failed, Loading, Notice } from "./notice";

type Fields = { title: string; notes: string | null; due_date: string | null; priority: number };

function fieldsOf(form: HTMLFormElement): Fields {
  const data = new FormData(form);
  const text = (name: string) => String(data.get(name) ?? "").trim();
  return {
    title: text("title"),
    notes: text("notes") || null,
    due_date: text("due_date") || null,
    priority: Number(text("priority")),
  };
}

function TaskForm({
  task,
  busy,
  onSave,
  onCancel,
}: {
  task?: Task;
  busy: boolean;
  onSave: (fields: Fields) => Promise<boolean>;
  onCancel?: () => void;
}) {
  const id = task?.id ?? "new";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if ((await onSave(fieldsOf(form))) && !task) form.reset();
  }

  return (
    <form onSubmit={submit} className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_12rem_9rem]">
      <label className="grid gap-1">
        <span className="font-bold">Task</span>
        <input
          name="title"
          required
          maxLength={200}
          defaultValue={task?.title}
          autoFocus={task !== undefined}
          className="field"
        />
      </label>
      <label className="grid gap-1">
        <span className="font-bold">Due</span>
        <input name="due_date" type="date" defaultValue={task?.due_date ?? ""} className="field" />
      </label>
      <label className="grid gap-1">
        <span className="font-bold">Priority</span>
        <select name="priority" defaultValue={task?.priority ?? 2} className="field">
          {Object.entries(PRIORITIES).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <label className="grid gap-1 sm:col-span-3" htmlFor={`notes-${id}`}>
        <span className="font-bold">Notes</span>
        <textarea
          id={`notes-${id}`}
          name="notes"
          rows={2}
          maxLength={2000}
          defaultValue={task?.notes ?? ""}
          className="field py-2"
        />
      </label>
      <div className="flex gap-3 sm:col-span-3">
        <button type="submit" className="button" disabled={busy}>
          {task ? "Save changes" : "Add task"}
        </button>
        {onCancel && (
          <button type="button" className="button-quiet" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}

type RowProps = {
  task: Task;
  busy: boolean;
  onSave: (fields: Fields & { status?: Task["status"] }) => Promise<boolean>;
  onDelete: () => void;
};

function TaskRow({ task, busy, onSave, onDelete }: RowProps) {
  const [mode, setMode] = useState<"show" | "edit" | "delete">("show");
  const [left, setLeft] = useState<"edit" | "delete" | null>(null); // focus returns to its button
  const done = task.status === "done";
  const close = (from: "edit" | "delete") => {
    setLeft(from);
    setMode("show");
  };

  if (mode === "edit") {
    return (
      <li className="py-5">
        <TaskForm
          task={task}
          busy={busy}
          onCancel={() => close("edit")}
          onSave={async (fields) => {
            const saved = await onSave(fields);
            if (saved) close("edit");
            return saved;
          }}
        />
      </li>
    );
  }
  return (
    <li className="flex flex-wrap items-start gap-x-4 gap-y-2 py-4">
      <label className="flex min-w-0 flex-1 basis-72 items-start gap-3">
        <input
          type="checkbox"
          checked={done}
          disabled={busy}
          onChange={() => {
            const { title, notes, due_date, priority } = task;
            void onSave({ title, notes, due_date, priority, status: done ? "open" : "done" });
          }}
          className="accent-harbour mt-1 size-5 shrink-0"
        />
        <span className="min-w-0 break-words">
          <span className={done ? "text-slate line-through" : "font-bold"}>{task.title}</span>
          <span className="text-slate block text-base">
            {PRIORITIES[task.priority]} priority
            {task.due_date && `, due ${shortDay(task.due_date)}`}
          </span>
          {task.notes && <span className="block whitespace-pre-wrap">{task.notes}</span>}
        </span>
      </label>
      {mode === "delete" ? (
        <div key="ask" className="flex flex-wrap items-center gap-2">
          <span>Delete this task for good?</span>
          <button type="button" className="button" disabled={busy} onClick={onDelete}>
            Delete
          </button>
          <button
            type="button"
            className="button-quiet"
            autoFocus // a second Enter must not delete
            onClick={() => close("delete")}
          >
            Keep
          </button>
        </div>
      ) : (
        <div key="show" className="flex gap-2">
          <button
            type="button"
            className="button-quiet"
            autoFocus={left === "edit"}
            aria-label={`Edit ${task.title}`}
            onClick={() => setMode("edit")}
          >
            Edit
          </button>
          <button
            type="button"
            className="button-quiet"
            autoFocus={left === "delete"}
            aria-label={`Delete ${task.title}`}
            onClick={() => setMode("delete")}
          >
            Delete
          </button>
        </div>
      )}
    </li>
  );
}

function problemText(failure: Failure, fields: string[]): string {
  const names: Record<string, string> = { due_date: "due date" };
  const list = fields.map((field) => names[field] ?? field).join(", ");
  return failure === "bad_input" && list ? `Check the ${list}.` : failureText(failure);
}

export function Tasks() {
  const { signedOut } = useSession();
  const { data: tasks, failure, reload } = useLoad("/api/tasks", taskList);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const running = useRef(false);

  async function change(...request: Parameters<typeof send>): Promise<boolean> {
    if (running.current) return false; // a double click must not add a task twice
    running.current = true;
    setBusy(true);
    setProblem("");
    try {
      await send(...request);
      return true;
    } catch (error) {
      const known = error instanceof ApiError ? error : new ApiError("unexpected");
      if (known.failure === "signed_out") signedOut();
      else setProblem(problemText(known.failure, known.fields));
      return false;
    } finally {
      reload();
      running.current = false;
      setBusy(false);
    }
  }

  const rows = (status: Task["status"]) =>
    (tasks ?? [])
      .filter((task) => task.status === status)
      .map((task) => (
        <TaskRow
          key={task.id}
          task={task}
          busy={busy}
          onSave={(fields) => change("PATCH", `/api/tasks/${task.id}`, fields)}
          onDelete={() => void change("DELETE", `/api/tasks/${task.id}`)}
        />
      ));
  const open = rows("open");
  const done = rows("done");

  return (
    <>
      <h1>Tasks</h1>
      <p className="text-slate mt-3">The next briefing plans from the open tasks here.</p>
      <section aria-label="Add a task" className="mt-8 max-w-4xl">
        <TaskForm busy={busy} onSave={(fields) => change("POST", "/api/tasks", fields)} />
      </section>
      <div className="mt-6 max-w-4xl empty:hidden">
        {problem && <Notice urgent>{problem}</Notice>}
      </div>
      <section aria-labelledby="open-heading" className="mt-10 max-w-4xl">
        <h2 id="open-heading">Open</h2>
        {failure && <Failed failure={failure} onRetry={reload} />}
        {!tasks && !failure && <Loading />}
        {tasks && open.length === 0 && <p className="mt-2">No open tasks. Add one above.</p>}
        <ul className="divide-line divide-y">{open}</ul>
      </section>
      {done.length > 0 && (
        <details className="mt-10 max-w-4xl">
          <summary className="cursor-pointer text-xl font-bold">Done ({done.length})</summary>
          <ul className="divide-line divide-y">{done}</ul>
        </details>
      )}
    </>
  );
}
