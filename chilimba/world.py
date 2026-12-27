"""The made-up outside world: a mobile money company and a school.

Nothing here is real. No real company, person or money is involved.
"""
from dataclasses import dataclass

SCHOOL = "Blue Crane School"
PAYMENT_COMPANY = "Jacaranda Pay"


@dataclass
class Payment:
    ref: str
    amount: int
    pupil_no: str           # the number the parent typed, right or wrong
    school: str = SCHOOL
    status: str = "held"    # "held" (stuck) or "settled" (paid to the school)
    money_arrived: bool = False  # what really happened, hidden from the agents


class World:
    def __init__(self):
        self.payments: dict[str, Payment] = {}
        self.pupils: dict[str, str] = {}      # pupil number -> name
        self.fee_book: list[dict] = []        # receipts the school has written

    # --- What the payment agent can do ---
    def trace(self, case, **_):
        payment = self.payments.get(case.ref)
        if payment is None:
            return {"found": False}
        return {"found": True, "status": payment.status, "amount": payment.amount,
                "typed_pupil_no": payment.pupil_no, "school": payment.school}

    def release(self, case, pupil_no, **_):
        """Send a held payment on to the school, under the right pupil number."""
        payment = self.payments.get(case.ref)
        if payment and payment.status == "held" and payment.school == SCHOOL:
            payment.pupil_no = pupil_no
            payment.status = "settled"
            payment.money_arrived = True
        return self.trace(case)

    # --- What the school agent can do ---
    def find_pupil(self, case, **_):
        for number, name in self.pupils.items():
            if name == case.pupil:
                return {"pupil_no": number}
        return {"pupil_no": None}

    def find_receipt(self, case, **_):
        return {"receipt": bool(self.receipts(case.ref)), **self.find_pupil(case)}

    def see_arrival(self, case, **_):
        payment = self.payments.get(case.ref)
        return {"arrived": bool(payment and payment.status == "settled")}

    def post_receipt(self, case, pupil_no, **_):
        if not self.receipts(case.ref):
            self.fee_book.append(
                {"ref": case.ref, "pupil_no": pupil_no, "amount": case.amount})
        return {"posted": True}

    def in_words(self, action, case, result):
        """(the record that was opened, what it said), for people watching."""
        payment = self.payments.get(case.ref)
        if action == "find_pupil":
            return "Pupil list", f"Number is {result['pupil_no']}" if result["pupil_no"] else "Not listed"
        if action == "find_receipt" and not result["receipt"]:
            return "Fee book", "No receipt"
        if action in {"find_receipt", "post_receipt"}:
            return "Fee book", f"K{case.amount:,} receipt"
        return "Payments", self.payment_in_words(payment)

    @staticmethod
    def payment_in_words(payment):
        if payment is None:
            return "Not found"
        if payment.school != SCHOOL:
            return f"K{payment.amount:,} went to {payment.school}"
        return f"K{payment.amount:,} " + ("is stuck" if payment.status == "held" else "was paid")

    # --- What the Witness reads ---
    def receipts(self, ref):
        return [row for row in self.fee_book if row["ref"] == ref]
