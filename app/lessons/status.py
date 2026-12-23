"""Hebrew labels for lesson and step states, and bookkeeping when a lesson finishes."""

import time

from app.lessons import database

LESSON_STATUS = {
    'queued': 'ממתין בתור',
    'working': 'בעבודה',
    'scheduled': 'ממתין לניסיון חוזר מתוזמן',
    'attention': 'דרוש טיפול',
    'done': 'ההפצה הושלמה',
    'cancelling': 'מבטל…',
    'cancelled': 'בוטל',
}
STEP_STATE = {
    'pending': 'בהמשך',
    'running': 'בביצוע',
    'done': 'הושלם',
    'failed': 'נכשל',
    'uncertain': 'לא ברור אם בוצע — יש לבדוק',
    'waiting': 'ממתין לניסיון חוזר',
    'skipped': 'דולג',
}
FINISHED = ('done', 'attention', 'cancelled')


def refresh(db, lesson_id):
    """Keep finished_at in step with the derived status (the cleanup timer counts from it)."""
    lesson = database.lesson_with_steps(db, lesson_id)
    finished = lesson['status'] in FINISHED
    if finished and not lesson['finished_at']:
        database.update_lesson(db, lesson_id, finished_at=time.time())
    elif not finished and lesson['finished_at']:
        database.update_lesson(db, lesson_id, finished_at=None)
    return lesson
