# Daylist Todo App

Daylist is a small task tracker built with FastAPI. It renders HTML on the server, saves tasks in a local SQLite database, and uses Tailwind CSS plus a small custom stylesheet for responsive layout and styling.

## Run it

1. Create and activate a virtual environment (recommended): `python -m venv .venv`
2. Install dependencies: `pip install -r requirements.txt`
3. Start the development server: `uvicorn main:app --reload`
4. Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

The SQLite database file `todos.db` is created beside `main.py` the first time the app starts. Keep that file to preserve tasks between restarts.

## What each file does

- `main.py` creates the FastAPI app, initializes the SQLite table, reads tasks for the page, and handles form submissions to add, complete/uncomplete, and delete tasks. The home page accepts `?filter=all`, `?filter=active`, or `?filter=completed`.
- `templates/index.html` is the Jinja2 page. It shows the task summary, add form, filters, task list, and empty states. User supplied text is rendered through Jinja's escaping.
- `static/styles.css` contains the app's base font setup and completed-task styling. Tailwind CSS and Google Fonts are loaded from their public CDNs by the template; most layout and component styling lives in Tailwind utility classes in `templates/index.html`.
- `requirements.txt` lists the Python packages needed to run the app.
- `todos.db` is generated at runtime and stores task titles, completion state, and creation time.

## Routes

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Show tasks. Optional `filter` query parameter selects all, active, or completed tasks. |
| `POST` | `/todos` | Add a task from the `title` form field. |
| `POST` | `/todos/{todo_id}/toggle` | Toggle a task's completion state. |
| `POST` | `/todos/{todo_id}/delete` | Delete a task. |

Successful form submissions redirect back to `/` so refreshing the page does not resubmit the action.
