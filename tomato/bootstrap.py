from __future__ import annotations

from collections.abc import Awaitable, Callable
from functools import partial

from tomato.adapters.ai_model import GeminiAdapter
from tomato.adapters.postgres.database import Database
from tomato.adapters.postgres.dispatch import (
    SqlDispatchRepository,
    SqlInboxReader,
    SqlOfferAcceptanceUnitOfWork,
)
from tomato.adapters.postgres.identity import SqlIdentityRepository
from tomato.adapters.postgres.inbox import InboxLookup, InboxPoll
from tomato.adapters.postgres.job_queue import SqlJobQueue
from tomato.adapters.postgres.orders import SqlOrderUnitOfWork
from tomato.adapters.postgres.payments import SqlPaymentUnitOfWork
from tomato.adapters.postgres.rate_limits import SqlRateLimits
from tomato.adapters.postgres.riders import SqlRiderUnitOfWork
from tomato.adapters.postgres.support import SqlSupportReader, SqlSupportRepository
from tomato.adapters.postgres.tracking import SqlOrderSnapshotReader, SqlTrackingUnitOfWork
from tomato.adapters.postgres.unit_of_work import Transaction, transact
from tomato.config import Settings
from tomato.dispatch.effects import OfferEffects
from tomato.dispatch.handlers import AcceptOfferHandler, ListOffersHandler
from tomato.dispatch.job_handlers import (
    CheckDispatchWaitJobHandler,
    ExpireOfferJobHandler,
    FindRiderJobHandler,
    WakeNearbyJobHandler,
)
from tomato.dispatch.rules import OfferRules
from tomato.http.auth import JwtAuth
from tomato.identity.contracts import Principal
from tomato.identity.handlers import CreateEvalActorsHandler
from tomato.identity.rules import AccessRules
from tomato.orders.effects import OrderEffects
from tomato.orders.handlers import ChangeStatusHandler, GetOrderHandler, PlaceOrderHandler
from tomato.orders.job_handlers import CheckPaymentJobHandler, CheckRestaurantJobHandler
from tomato.orders.rules import OrderRules, PricingRules
from tomato.payments.handlers import PaymentEffects, ReceivePaymentHandler
from tomato.payments.rules import PaymentRules
from tomato.riders.handlers import CheckPresenceJobHandler, ReportPositionHandler
from tomato.riders.rules import RiderRules
from tomato.runner.runner import JobHandler, JobRunner
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row
from tomato.support.handlers import AskSupportHandler, AssessDelayJobHandler, SupportTools
from tomato.support.rules import DelayRules
from tomato.tracking.handlers import SubscriptionHub, TrackOrderHandler
from tomato.tracking.job_handlers import (
    CheckFreshnessJobHandler,
    CheckPickupJobHandler,
    RefreshEtaJobHandler,
)
from tomato.tracking.rules import DistanceEstimator, TrackingRules


class Application:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.inboxes = InboxLookup(db)
        access = AccessRules()
        rules = TrackingRules()
        self.reader = SqlOrderSnapshotReader(db, rules, access)
        self.get = GetOrderHandler(self.reader, access)
        self.hub = SubscriptionHub(self.reader, rules)
        self.track = TrackOrderHandler(self.reader, self.hub, access)
        support = SqlSupportReader(db)
        self.model = None
        if settings.enable_model and settings.gemini_api_key:
            try:
                self.model = GeminiAdapter(settings)
            except Exception as exc:
                import logging

                logging.getLogger(__name__).error(
                    "support model unavailable error=%s", type(exc).__name__
                )
        self.ask = AskSupportHandler(
            SupportTools(self.reader, support, DelayRules(settings.kitchen_minutes), access),
            support,
            self.model,
        )
        self.runner = JobRunner(
            SqlJobQueue(db), partial(transact, db), lambda tx: self.bind(tx).jobs
        )

    def bind(self, tx: Transaction) -> Handlers:
        return Handlers(tx, self.settings)

    async def inbox(self, token: str, rider_id: int) -> Row:
        reader = InboxPoll(self.inboxes)
        actor = await JwtAuth(self.settings, reader).authenticate(token)
        return await ListOffersHandler(reader, OfferRules(RiderRules()), AccessRules()).handle(
            actor, rider_id
        )

    async def admit_support(self, token: str) -> Principal:
        """Commit admission with authentication, releasing the lock before support runs."""

        async def admit(h: Handlers, actor: Principal) -> Principal:
            if actor.role == "CUSTOMER" and self.settings.support_rate_limit_enabled:
                wait = await h.rate_limits.consume(
                    self.settings.environment,
                    actor.id,
                    "support.ask",
                    self.settings.support_rate_limit_burst,
                    self.settings.support_rate_limit_refill_seconds,
                )
                if wait:
                    raise Refusal(429, "RATE_LIMITED", retry_after=wait)
            return actor

        return await self.authorized(token, admit)

    async def authorized[T](
        self, token: str, operation: Callable[[Handlers, Principal], Awaitable[T]]
    ) -> T:
        """Recheck the actor in the business transaction, including on retries."""

        async def invoke(h: Handlers) -> T:
            actor = await h.auth.authenticate(token)
            return await operation(h, actor)

        return await self.call(invoke)

    async def call[T](self, operation: Callable[[Handlers], Awaitable[T]]) -> T:
        return await transact(self.db, lambda tx: operation(self.bind(tx)))


class Handlers:
    """Construct the ports over one session for this attempt only."""

    def __init__(self, tx: Transaction, settings: Settings) -> None:
        self.jobs: dict[str, JobHandler] = {
            "AssessDelay": AssessDelayJobHandler(
                SqlSupportRepository(tx, TrackingRules()), DelayRules(settings.kitchen_minutes)
            )
        }
        self.access = AccessRules()
        repo = SqlIdentityRepository(tx)
        self.auth = JwtAuth(settings, repo)
        self.rate_limits = SqlRateLimits(tx)
        self.eval = CreateEvalActorsHandler(repo, self.auth.issue, settings.eval_enabled)
        orders = SqlOrderUnitOfWork(tx)
        rules = OrderRules()
        payments = SqlPaymentUnitOfWork(tx, settings.environment, orders)
        reviews = PaymentEffects(payments)
        riders = SqlRiderUnitOfWork(tx)
        dispatch = SqlDispatchRepository(tx, riders)
        offers = OfferEffects(dispatch)
        effects = OrderEffects(orders, rules, offers, offers, reviews)
        self.pay = ReceivePaymentHandler(payments, PaymentRules(), reviews, effects, effects)
        self.place = PlaceOrderHandler(orders, PricingRules(), rules, self.access)
        self.status = ChangeStatusHandler(orders, rules, effects, self.access)
        self.jobs.update(
            CheckPayment=CheckPaymentJobHandler(orders, effects),
            CheckRestaurant=CheckRestaurantJobHandler(orders, effects),
        )

        availability = RiderRules()
        self.report = ReportPositionHandler(riders, availability, offers, self.access)
        self.jobs["CheckPresence"] = CheckPresenceJobHandler(riders, availability, offers)
        offer_rules = OfferRules(availability)
        self.offers = ListOffersHandler(SqlInboxReader(tx), offer_rules, self.access)
        self.accept = AcceptOfferHandler(
            SqlOfferAcceptanceUnitOfWork(tx, riders), offer_rules, offers, self.access
        )
        self.jobs.update(
            FindRider=FindRiderJobHandler(dispatch, offer_rules, offers),
            ExpireOffer=ExpireOfferJobHandler(dispatch, offers),
            WakeNearby=WakeNearbyJobHandler(dispatch, availability),
            CheckDispatchWait=CheckDispatchWaitJobHandler(dispatch, effects),
        )
        tracking = SqlTrackingUnitOfWork(tx)
        self.jobs.update(
            RefreshEta=RefreshEtaJobHandler(tracking, DistanceEstimator(), TrackingRules()),
            CheckFreshness=CheckFreshnessJobHandler(tracking),
            CheckPickup=CheckPickupJobHandler(tracking),
        )
