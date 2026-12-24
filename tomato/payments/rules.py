class PaymentRules:
    def decide_receipt(self, event, order):
        if not order:
            return "UNKNOWN_ORDER"
        if event.amount != order["total_minor"]:
            return "AMOUNT_MISMATCH"
        if order["status"] == "CANCELLED":
            return "LATE"
        if order["paid_at"] or order["status"] != "PLACED":
            return "EXTRA"
        return "APPLIED"
