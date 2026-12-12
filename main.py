import os
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, field_validator

app = FastAPI()

ROOT = Path(__file__).resolve().parent


def read_text(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8").strip()


def message() -> str:
    override = os.environ.get("SERVER_MESSAGE")
    if override:
        return override
    return read_text("message.txt")


def version() -> str:
    return read_text("VERSION")


def database_configured() -> bool:
    return bool(os.environ.get("PGHOST"))


def connect():
    return psycopg.connect(
        host=os.environ["PGHOST"],
        port=os.environ.get("PGPORT", "5432"),
        user=os.environ["PGUSER"],
        password=os.environ.get("PGPASSWORD", ""),
        dbname=os.environ["PGDATABASE"],
        connect_timeout=3,
        row_factory=dict_row,
    )


def ensure_schema(connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            text text NOT NULL
        )
        """
    )
    connection.commit()


class NoteIn(BaseModel):
    text: str

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("text is empty")
        return value


class NoteOut(BaseModel):
    id: int
    text: str


@app.get("/")
def root():
    return {"message": message(), "version": version()}


@app.get("/ready")
def ready():
    if not database_configured():
        raise HTTPException(status_code=503, detail="database is not configured")
    try:
        with connect() as connection:
            ensure_schema(connection)
            connection.execute("SELECT 1 FROM notes LIMIT 1")
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail="database is not ready") from exc
    return {"status": "ok"}


@app.get("/notes", response_model=list[NoteOut])
def list_notes():
    if not database_configured():
        raise HTTPException(status_code=503, detail="database is not configured")
    with connect() as connection:
        ensure_schema(connection)
        rows = connection.execute("SELECT id, text FROM notes ORDER BY id").fetchall()
    return rows


@app.post("/notes", status_code=201, response_model=NoteOut)
def create_note(note: NoteIn):
    if not database_configured():
        raise HTTPException(status_code=503, detail="database is not configured")
    with connect() as connection:
        ensure_schema(connection)
        row = connection.execute(
            "INSERT INTO notes (text) VALUES (%s) RETURNING id, text",
            (note.text,),
        ).fetchone()
        connection.commit()
    return row


@app.get("/ui", response_class=HTMLResponse)
def ui():
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <title>Заметки</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <style>
    :root {{
      --ink: #1f2328;
      --muted: #656d76;
      --line: #d0d7de;
      --paper: #f6f8fa;
      --card: #ffffff;
      --accent: #6d4fb3;
      --soft: #ececff;
      --warn: #9a6700;
      --warn-bg: #fff8c5;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      font-family: system-ui, sans-serif;
      color: var(--ink);
      background: var(--paper);
      line-height: 1.45;
    }}
    main {{
      max-width: 36rem;
      margin: 0 auto;
      padding: 2.5rem 1.25rem 4rem;
    }}
    .panel {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 1.25rem;
    }}
    .panel + .panel {{ margin-top: 1rem; }}
    dl {{ margin: 0; }}
    .field + .field {{
      margin-top: 0.9rem;
      padding-top: 0.9rem;
      border-top: 1px solid var(--line);
    }}
    dt {{
      margin: 0;
      font-size: 0.75rem;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--muted);
    }}
    dd {{
      margin: 0.2rem 0 0;
      font-size: 1.15rem;
      overflow-wrap: anywhere;
    }}
    h1 {{
      margin: 0 0 0.85rem;
      font-size: 1.15rem;
      font-weight: 600;
    }}
    ul {{
      list-style: none;
      margin: 0;
      padding: 0;
    }}
    li {{
      margin: 0;
      padding: 0.65rem 0.75rem;
      background: var(--soft);
      border-radius: 8px;
      overflow-wrap: anywhere;
    }}
    li + li {{ margin-top: 0.45rem; }}
    li.empty {{
      background: var(--warn-bg);
      color: var(--warn);
    }}
    form {{
      display: flex;
      gap: 0.5rem;
      margin-top: 1rem;
    }}
    input {{
      flex: 1;
      min-width: 0;
      padding: 0.55rem 0.7rem;
      border: 1px solid var(--line);
      border-radius: 8px;
      font: inherit;
      color: inherit;
      background: #fff;
    }}
    input:focus {{
      outline: 2px solid #9370db;
      border-color: transparent;
    }}
    button {{
      padding: 0.55rem 0.9rem;
      border: 0;
      border-radius: 8px;
      background: var(--accent);
      color: #fff;
      font: inherit;
      cursor: pointer;
    }}
    button:hover {{ background: #5c3f9e; }}
    @media (max-width: 32rem) {{
      form {{ flex-direction: column; }}
    }}
  </style>
</head>
<body>
  <main>
    <section class="panel">
      <dl>
        <div class="field">
          <dt>Сообщение</dt>
          <dd id="message"></dd>
        </div>
        <div class="field">
          <dt>Версия</dt>
          <dd id="version"></dd>
        </div>
      </dl>
    </section>
    <section class="panel">
      <h1>Заметки</h1>
      <ul id="notes"></ul>
      <form id="note-form">
        <input name="text" required>
        <button type="submit">Сохранить</button>
      </form>
    </section>
  </main>
  <script>
    const notes = document.querySelector("#notes");
    async function load() {{
      const info = await fetch("/").then((response) => response.json());
      document.querySelector("#message").textContent = info.message;
      document.querySelector("#version").textContent = info.version;
      const response = await fetch("/notes");
      notes.replaceChildren();
      if (!response.ok) {{
        const item = document.createElement("li");
        item.className = "empty";
        item.textContent = "База не подключена";
        notes.append(item);
        return;
      }}
      for (const note of await response.json()) {{
        const item = document.createElement("li");
        item.textContent = note.text;
        notes.append(item);
      }}
    }}
    document.querySelector("#note-form").addEventListener("submit", async (event) => {{
      event.preventDefault();
      const text = new FormData(event.target).get("text");
      const response = await fetch("/notes", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ text }}),
      }});
      if (response.ok) {{
        event.target.reset();
        load();
      }}
    }});
    load();
  </script>
</body>
</html>
"""
