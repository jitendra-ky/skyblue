from functools import partial

from tomato.adapters.postgres.identity import SqlIdentityRepository
from tomato.adapters.postgres.job_queue import SqlJobQueue
from tomato.adapters.postgres.orders import SqlOrderUnitOfWork
from tomato.adapters.postgres.payments import SqlPaymentUnitOfWork
from tomato.adapters.postgres.riders import SqlRiderUnitOfWork
from tomato.adapters.postgres.unit_of_work import transact
from tomato.http.auth import JwtAuth
from tomato.identity.handlers import CreateEvalActorsHandler
from tomato.identity.rules import AccessRules
from tomato.orders.effects import OrderEffects
from tomato.orders.handlers import ChangeStatusHandler, PlaceOrderHandler
from tomato.orders.job_handlers import CheckPaymentJobHandler, CheckRestaurantJobHandler
from tomato.orders.rules import OrderRules, PricingRules
from tomato.payments.handlers import PaymentEffects, ReceivePaymentHandler
from tomato.payments.rules import PaymentRules
from tomato.riders.handlers import CheckPresenceJobHandler, ReportPositionHandler
from tomato.riders.rules import RiderRules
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
        self.access = AccessRules()
        repo = SqlIdentityRepository(tx)
        self.auth = JwtAuth(settings, repo)
        self.eval = CreateEvalActorsHandler(repo, self.auth.issue, settings.eval_enabled)
        orders = SqlOrderUnitOfWork(tx)
        rules = OrderRules()
        payments = SqlPaymentUnitOfWork(tx, settings.environment, orders)
        reviews = PaymentEffects(payments)
        effects = OrderEffects(orders, rules, None, None, reviews)
        self.pay = ReceivePaymentHandler(payments, PaymentRules(), reviews, effects, effects)
        self.place = PlaceOrderHandler(orders, PricingRules(), rules, self.access)
        self.status = ChangeStatusHandler(orders, rules, effects, self.access)
        self.jobs.update(
            CheckPayment=CheckPaymentJobHandler(orders, effects),
            CheckRestaurant=CheckRestaurantJobHandler(orders, effects),
        )
        riders = SqlRiderUnitOfWork(tx)
        availability = RiderRules()
        self.report = ReportPositionHandler(riders, availability, None, self.access)
        self.jobs["CheckPresence"] = CheckPresenceJobHandler(riders, availability, None)
