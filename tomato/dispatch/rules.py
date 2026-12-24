from tomato.riders.contracts import RiderAvailability


class OfferRules:
    def __init__(self, availability: RiderAvailability):
        self.availability = availability

    def eligible(self, facts, now):
        return (
            facts["status"] == "READY"
            and facts["enabled"]
            and facts["in_range"]
            and facts["online_epoch"] == facts["epoch"]
            and self.availability.is_online(facts, now)
            and self.availability.has_slot(facts)
            and not facts.get("assigned")
        )

    def decide(self, facts, now):
        if facts["state"] == "ACCEPTED" and facts["assigned_at"]:
            return "REPLAY"
        if facts["state"] != "OPEN":
            return "CLOSED"
        if now >= facts["expires_at"]:
            return "EXPIRED"
        return "GRANT" if self.eligible(facts, now) else "WITHDRAWN"
