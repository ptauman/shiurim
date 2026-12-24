"""A separate process that runs one step of one lesson.

The runner starts it as:  python -m app.worker.step_process <lesson id> <step key>
It prints JSON lines (progress, then one result). The runner may kill it at any moment (cancel)."""

import sys
import traceback

from app.lessons import database, plan
from app.steps import handler_for
from app.steps.common import Context, StepFailed, StepUncertain, TryLater, emit, log_error


def main(lesson_id, key):
    with database.connect() as db:
        lesson = database.get_lesson(lesson_id, db)
        row = database.get_step(db, lesson_id, key)
        steps = database.lesson_with_steps(db, lesson_id)['steps']
    step = plan.find(lesson, key)
    if step is None:
        raise StepFailed('השלב כבר לא שייך לשיעור הזה אחרי שינוי הפרטים.')
    context = Context(lesson=lesson, step=step, attempts=row['attempts'], steps=steps)
    result = handler_for(step['action'])(context)
    if isinstance(result, tuple):
        receipt, data = result
    else:
        receipt, data = result, None
    emit(result='done', receipt=receipt, data=data)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    try:
        main(int(sys.argv[1]), sys.argv[2])
    except TryLater as later:
        emit(result='waiting', reason=str(later), minutes=later.minutes, data=later.data)
    except StepUncertain as unclear:
        if unclear.__cause__:
            log_error(f'{type(unclear.__cause__).__name__}: {unclear.__cause__}')
        emit(result='uncertain', reason=str(unclear))
    except StepFailed as failure:
        if failure.__cause__:
            log_error(f'{type(failure.__cause__).__name__}: {failure.__cause__}')
        emit(result='failed', reason=str(failure))
    except Exception as error:
        log_error(traceback.format_exc())
        emit(result='failed', reason=f'שגיאה לא צפויה ({type(error).__name__}): {error}'[:500])
