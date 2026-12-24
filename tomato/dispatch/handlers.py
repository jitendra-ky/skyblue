from tomato.identity.contracts import Authorizer
from tomato.shared.exceptions import Refusal
from tomato.shared.scheduling import track_position

from .effects import OfferEffects
from .ports import OfferAcceptanceUnitOfWork, OfferReader
from .rules import OfferRules


def receipt(row):
    return dict(
        offer_id=str(row["id"]), order_id=str(row["order_id"]), assigned_at=row["assigned_at"]
    )


class ListOffersHandler:
    def __init__(self, reader: OfferReader, rules: OfferRules, access: Authorizer):
        self.reader = reader
        self.rules = rules
        self.access = access

    async def handle(self, principal, rider_id):
        self.access.require(principal, "list", dict(rider_id=rider_id))
        rows = await self.reader.current_offers(rider_id)
        return {
            "offers": [
                dict(offer_id=str(r["id"]), order_id=str(r["order_id"]))
                for r in rows
                if self.rules.decide(r, r["observed"]) == "GRANT"
            ]
        }


class AcceptOfferHandler:
    def __init__(
        self,
        work: OfferAcceptanceUnitOfWork,
        rules: OfferRules,
        effects: OfferEffects,
        access: Authorizer,
    ):
        self.work = work
        self.rules = rules
        self.effects = effects
        self.access = access

    async def handle(self, principal, rider_id, offer_id):
        self.access.require(principal, "accept", dict(rider_id=rider_id))
        facts, others = await self.work.lock_scope(rider_id, offer_id)
        self.access.require(principal, "accept", facts or {})
        decision = self.rules.decide(facts, await self.work.now())
        if decision == "REPLAY":
            return receipt(facts)
        if decision == "CLOSED":
            raise Refusal(409, "OFFER_CLOSED")
        if decision == "GRANT":
            accepted = await self.work.accept_if_live(facts)
            if accepted:
                if facts["active_load"] + 1 == facts["capacity"]:
                    for other in others:
                        await self.effects.close_offer(self.work, other, "FULL")
                await self.work.route_changed(rider_id)
                track_position(self.work, facts["order_id"], offer_id, facts)
                return receipt(facts | {"assigned_at": accepted})
            decision = "EXPIRED" if await self.work.now() >= facts["expires_at"] else "WITHDRAWN"
        await self.effects.close_offer(self.work, offer_id, decision)
        return Refusal(409, "OFFER_" + decision)
