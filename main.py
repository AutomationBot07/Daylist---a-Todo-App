from contextlib import asynccontextmanager
from pathlib import Path
import sqlite3

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "todos.db"
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def connect_db() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database() -> None:
    with connect_db() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS todos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="Daylist Todo", description="A simple todo list.", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/")
def home(request: Request, filter: str = "all"):
    selected_filter = filter if filter in {"all", "active", "completed"} else "all"
    query = "SELECT id, title, completed, created_at FROM todos"
    if selected_filter == "active":
        query += " WHERE completed = 0"
    elif selected_filter == "completed":
        query += " WHERE completed = 1"
    query += " ORDER BY completed ASC, id DESC"

    with connect_db() as connection:
        todos = connection.execute(query).fetchall()
        remaining = connection.execute(
            "SELECT COUNT(*) FROM todos WHERE completed = 0"
        ).fetchone()[0]
        total = connection.execute("SELECT COUNT(*) FROM todos").fetchone()[0]

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "todos": todos,
            "filter": selected_filter,
            "remaining": remaining,
            "total": total,
        },
    )


@app.post("/todos")
def create_todo(title: str = Form(...)):
    clean_title = title.strip()
    if clean_title:
        with connect_db() as connection:
            connection.execute("INSERT INTO todos (title) VALUES (?)", (clean_title,))
    return RedirectResponse(url="/", status_code=303)


@app.post("/todos/{todo_id}/toggle")
def toggle_todo(todo_id: int):
    with connect_db() as connection:
        result = connection.execute(
            "UPDATE todos SET completed = CASE completed WHEN 0 THEN 1 ELSE 0 END WHERE id = ?",
            (todo_id,),
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Todo not found")
    return RedirectResponse(url="/", status_code=303)


@app.post("/todos/{todo_id}/delete")
def delete_todo(todo_id: int):
    with connect_db() as connection:
        result = connection.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Todo not found")
    return RedirectResponse(url="/", status_code=303)

