"""Helpers for queueing Celery tasks from code that writes to the database."""
from django.db import transaction


def queue_after_commit(task, *args):
    """
    Queue a Celery task once the current transaction has committed (right away
    if there is none).

    Queueing inside a transaction lets a worker run before the commit and find
    no row, and leaves a job behind if the transaction rolls back. Django admin
    wraps every save in a transaction, so signal handlers need this too.

    robust=True: if the broker is down, the error is logged instead of failing
    a request whose data is already saved.
    """

    def queue():
        task.delay(*args)

    # Django names the callback in its log message when it fails.
    queue.__qualname__ = f"queue_after_commit({getattr(task, 'name', task)}, {args})"
    transaction.on_commit(queue, robust=True)
