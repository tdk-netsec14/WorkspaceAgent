from datetime import date

from app.tools.sheets import TaskRow


def analyse_tasks(
    tasks: list[TaskRow],
    today: date,
) -> dict:

    completed = sum(
        task.status == "Completed"
        for task in tasks
    )

    overdue = [
        task
        for task in tasks
        if task.status != "Completed"
        and task.due_date < today
    ]

    return {
        "total": len(tasks),
        "completed": completed,
        "overdue": len(overdue),

        "completion_percent": (
            round(completed * 100 / len(tasks), 1)
            if tasks
            else 0
        ),

        "overdue_tasks": [
            {
                "task": task.task,
                "owner": task.owner,
                "due_date": task.due_date.isoformat(),
            }
            for task in overdue
        ],
    }