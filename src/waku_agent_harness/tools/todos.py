"""The plan. Lives here, not in the transcript, and is re-injected every turn."""

MARKS = {"pending": "[ ]", "in_progress": "[~]", "done": "[x]"}

TODOS = [] #[{"content":..., "activeForm":..., "status":...}]



def write_todos(todos):
    """Replace the whole list. At most one task may be in_progress. Errors come back as strings."""
    for index, todo in enumerate(todos):
        if not isinstance(todo, dict):
            return f"Error: todo {index} is not an object."
        missing = [key for key in ("content", "activeForm", "status") if not isinstance(todo.get(key), str)]
        if missing:
            return f"Error: todo {index} is missing string field(s): {', '.join(missing)}."
        if todo["status"] not in MARKS:
            return f"Error: todo {index} has status {todo['status']!r}; use one of {', '.join(MARKS)}."
    active = [t for t in todos if t["status"] == "in_progress"]
    if len(active) > 1:
        return f"Error: {len(active)} tasks are in_progress. Only one may be."

    TODOS[:] = todos
    return todos_prompt() or "Todo list cleared."


def todos_prompt():
    return "\n".join(f"{MARKS[t['status']]} {t['content']}" for t in TODOS)


def active_form():
    """What the agent is doing right now, for the spinner."""
    for todo in TODOS:
        if todo["status"] == "in_progress":
            return todo["activeForm"]
    return "thinking"


TODO_SCHEMA = {
    "type": "function",
    "function": {
        "name": "write_todos",
        "description": (
            "Record the plan for a multi-step task. Send the whole list every "
            "time. Keep exactly one task in_progress and update it as you go."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "todos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "content": {
                                "type": "string",
                                "description": "The task, imperative: 'Fix the parser'",
                            },
                            "activeForm": {
                                "type": "string",
                                "description": "Present continuous: 'Fixing the parser'",
                            },
                            "status": {
                                "type": "string",
                                "enum": ["pending", "in_progress", "done"],
                            },
                        },
                        "required": ["content", "activeForm", "status"],
                    },
                }
            },
            "required": ["todos"],
        },
    },
}