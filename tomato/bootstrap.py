from functools import partial

from tomato.adapters.postgres.job_queue import SqlJobQueue
from tomato.adapters.postgres.unit_of_work import transact
from tomato.runner.runner import JobRunner


class Application:
    def __init__(self, settings, db):
        self.settings = settings
        self.db = db
        self.runner = JobRunner(
            SqlJobQueue(db), partial(transact, db), lambda tx: self.bind(tx).jobs
        )

    def bind(self, tx):
        return Handlers(tx, self.settings)

    async def call(self, operation):
        return await transact(self.db, lambda tx: operation(self.bind(tx)))


class Handlers:
    """Construct the ports over one session for this attempt only."""

    def __init__(self, tx, settings):
        self.jobs = {}
