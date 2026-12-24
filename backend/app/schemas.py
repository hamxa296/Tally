"""API request/response models. Money crosses the API as PKR strings ("249.50"), never floats."""
from datetime import date, datetime, timezone
from typing import Annotated

from pydantic import PlainSerializer

from pydantic import BaseModel, EmailStr, Field, StringConstraints, field_validator, model_validator

from typing import Literal

from app.models import LimitPeriod, AccountKind, CounterpartyKind, Direction, Intent, LoanDirection, PotKind, ReviewReason, TxnStatus

Institution = Literal["meezan", "nayapay", "askari", "hbl", "easypaisa", "other"]
from app.money import MoneyError, to_paisa


def _utc(d: datetime) -> str:
    """Always send UTC with an explicit offset (SQLite returns naive datetimes)."""
    return (d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)).isoformat()


UTCDateTime = Annotated[datetime, PlainSerializer(_utc, return_type=str)]


EARLIEST = datetime(2000, 1, 1, tzinfo=timezone.utc)


def _sane_when(v: datetime | None) -> datetime | None:
    """A typo like 2062 or 1926 would silently skew balances and summaries: keep dates to
    2000-01-01 .. tomorrow (a day of slack covers time zones)."""
    if v is None:
        return v
    aware = v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    from datetime import timedelta
    if aware < EARLIEST or aware > datetime.now(timezone.utc) + timedelta(days=1):
        raise ValueError("Pick a date between 2000 and today")
    return v


def _paisa(v) -> int:
    try:
        p = to_paisa(v)
    except MoneyError as exc:
        raise ValueError(str(exc)) from exc
    return p


class _Positive(BaseModel):
    amount: str = Field(examples=["249.50"])

    @field_validator("amount")
    @classmethod
    def _check(cls, v):
        if _paisa(v) <= 0:
            raise ValueError("Amount must be greater than zero")
        return v

    @property
    def paisa(self) -> int:
        return to_paisa(self.amount)


# ---- auth
class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class ResetRequestIn(BaseModel):
    email: EmailStr


class ResetConfirmIn(Credentials):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class RegisterIn(Credentials):
    full_name: str | None = Field(default=None, max_length=120,
                                  description="Your name as banks show it; used to spot transfers to yourself")


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, max_length=120)
    llm_opt_in: bool | None = None
    sort_mode: Literal["ask", "unsure", "auto", "off"] | None = None
    income_day: int | None = Field(default=None, ge=0, le=31, description="Day of the month money arrives; 0 clears it")
    next_income_on: date | None = Field(default=None, description="When money that isn't monthly next arrives; null clears it")
    digests: list[Literal["day", "week", "month"]] | None = Field(default=None, max_length=3,
                                                                description="Spending reviews to get as notifications")
    ask_voice: bool | None = Field(default=None, description="Ask Tally replies out loud when spoken to")
    ask_first: bool | None = Field(default=None, description="Ask Tally checks before every change")
    features: list[Literal["loans", "money", "pots", "plan", "bank"]] | None = Field(
        default=None, max_length=5, description="The parts of Tally to show. Nothing is deleted when one is left out")


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    created: bool = False  # true when Google sign-in made a new account
    password_reset: bool = False  # true when Google sign-in retired an unverified password


class GoogleIn(BaseModel):
    credential: str = Field(min_length=20, max_length=4096)


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str | None
    llm_opt_in: bool
    security_discards: int
    sort_mode: str = "ask"
    income_day: int | None = None
    next_income_on: date | None = None
    digests: list[str] = []
    ask_voice: bool | None = None   # None = never asked: the app offers it the first time they speak
    ask_first: bool = False
    features: list[str] = []   # the parts of Tally this person has on
    setup_done: bool = True    # False until the questionnaire is answered


class DeleteAccountIn(BaseModel):
    confirm: str = Field(description='Must be exactly "DELETE"')


# ---- accounts & pots
class AccountIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    kind: AccountKind
    opening_balance: str = "0"
    identifier: str | None = Field(default=None, max_length=20, description="e.g. last 4 digits, used to match alerts")
    institution: Institution | None = Field(default=None, description="Set this to receive that bank's email alerts")
    as_of: datetime | None = None

    @field_validator("opening_balance")
    @classmethod
    def _ob(cls, v):
        if _paisa(v) < 0:
            raise ValueError("Opening balance cannot be negative")
        return v


class AccountPatch(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = None
    identifier: str | None = Field(default=None, max_length=20, description="Send \"\" to clear")
    institution: Institution | None = None
    archived: bool | None = None


class AccountOut(BaseModel):
    id: int
    name: str
    kind: AccountKind
    identifier: str | None
    institution: str | None
    archived: bool
    balance: str
    unsorted: str = "0.00"   # signed: money in (+) / out (-) on this account still in Review


class PotIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    protected: bool = False
    account_id: int | None = Field(default=None, description="Home account: the bank account this pot's money is kept in")


class PotPatch(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = None
    protected: bool | None = None
    archived: bool | None = None
    account_id: int | None = Field(default=None, description="Send null to clear the home account; omit to keep it")


class PotOut(BaseModel):
    id: int
    name: str
    kind: PotKind
    protected: bool
    archived: bool
    balance: str
    account_id: int | None = None
    owed: str = "0.00"   # still owed on borrowed loans kept in this pot (REQ-LON-07)
    free: str = "0.00"   # balance - owed: what is really yours to spend
    spent_month: str = "0.00"   # spent from this pot this calendar month (Pakistan time), as Summaries counts it


class SummaryOut(BaseModel):
    combined_balance: str
    reserved: str      # in protected pots
    available: str     # in unprotected user pots + Unallocated, minus unsorted spending
    pending: str       # waiting for review
    unsorted_out: str = "0.00"  # paid out but not sorted into a pot yet (already taken off `available`)
    review_items: int


# ---- money movements
class TransferIn(_Positive):
    from_account: int
    to_account: int
    operation_id: str | None = Field(default=None, max_length=64)
    memo: str | None = Field(default=None, max_length=300)


class PotTarget(BaseModel):
    pot_id: int
    amount: str = Field(examples=["12000"])


class PotBalancesIn(BaseModel):
    """Start fresh: what each pot really holds now (REQ-LED-04 stays: the difference goes to Not in a pot)."""
    pots: list[PotTarget] = Field(min_length=1, max_length=100)
    confirm_protected: bool = False


class ReallocationIn(_Positive):
    from_pot: int
    to_pot: int
    confirm_protected: bool = False
    operation_id: str | None = Field(default=None, max_length=64)


class EntryOut(BaseModel):
    id: int
    kind: str
    memo: str | None
    effective_at: UTCDateTime


class TransactionIn(_Positive):
    account_id: int
    direction: Direction
    occurred_at: UTCDateTime
    counterparty: str | None = Field(default=None, max_length=200)
    external_ref: str | None = Field(default=None, max_length=100)
    operation_id: str | None = Field(default=None, max_length=64)
    label_id: int | None = None   # what it was for (REQ-LBL-02); omitted = Tally guesses from the payee

    _when = field_validator("occurred_at")(classmethod(lambda cls, v: _sane_when(v)))


class SplitPartIn(BaseModel):
    amount: str
    intent: Intent
    pot_id: int
    loan_id: int | None = None
    person: str | None = Field(default=None, max_length=120, description="Money out lent in this part: who owes it (REQ-REV-12)")
    account_id: int | None = None   # the account this part belongs in; required when it can't be worked out


class SplitIn(BaseModel):
    parts: list[SplitPartIn] = Field(min_length=2, max_length=12)
    operation_id: str | None = Field(default=None, max_length=64)


class SplitPartOut(BaseModel):
    id: int
    amount: str
    intent: Intent | None
    pot_id: int | None
    loan_id: int | None = None
    loan_person: str | None = None
    account_id: int | None = None


class TransactionOut(BaseModel):
    id: int
    account_id: int
    amount: str
    direction: Direction
    occurred_at: UTCDateTime
    counterparty: str | None
    source: str
    status: TxnStatus
    intent: Intent | None
    pot_id: int | None
    fee: str
    category: str | None
    counterparty_id: int | None
    related_txn_id: int | None
    rule_id: int | None = None
    pot_move_pending: bool = False
    auto_sorted: bool = False
    label_id: int | None = None
    parts: list[SplitPartOut] = []   # filled when the payment was split into parts (REQ-REV-06)


class TransactionCreated(BaseModel):
    transaction: TransactionOut
    duplicate: bool


class AssignIn(BaseModel):
    intent: Intent
    pot_id: int | None = None
    label_id: int | None = None     # what it was for (REQ-LBL-02); omitted = keep Tally's guess
    account_id: int | None = None   # "Keep in <account> for now": where the money belongs (REQ-REV-10)
    operation_id: str | None = Field(default=None, max_length=64)


class ImportRecord(BaseModel):
    """One normalised record (from JSON import or a parsed CSV row/alert)."""
    amount: str | None = None
    direction: Direction | None = None
    account: str | None = Field(default=None, description="Account identifier (e.g. last 4 digits) or exact name")
    occurred_at: datetime | None = None
    counterparty: str | None = None
    reference: str | None = None


class ImportIn(BaseModel):
    records: list[ImportRecord] = Field(max_length=1000)


class ImportResult(BaseModel):
    posted: int
    duplicates: int
    sent_to_review: int
    transaction_ids: list[int]


class ReviewOut(BaseModel):
    id: int
    reason: ReviewReason
    detail: str | None
    created_at: UTCDateTime
    has_email: bool = False  # a readable copy of the email is kept (GET /review/{id}/email)


# ---- previews & reconciliation
class LimitOut(BaseModel):
    id: int
    pot_id: int | None
    label_id: int | None = None
    period: LimitPeriod
    limit: str
    spent: str
    ratio: float
    level: Literal["ok", "warn", "over"]


class LimitIn(BaseModel):
    pot_id: int | None = None
    label_id: int | None = None
    period: LimitPeriod
    amount: str

    @field_validator("amount")
    @classmethod
    def _a(cls, v):
        if _paisa(v) <= 0:
            raise ValueError("Limit must be more than zero")
        return v


class CommitmentIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    amount: str
    due_date: date
    pot_id: int | None = None
    repeat: Literal["month", "year"] | None = None

    @field_validator("amount")
    @classmethod
    def _a(cls, v):
        if _paisa(v) <= 0:
            raise ValueError("Amount must be more than zero")
        return v


class CommitmentPatch(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = None
    amount: str | None = None
    due_date: date | None = None
    pot_id: int | None = None
    done: bool | None = None
    repeat: Literal["month", "year"] | None = None


class CommitmentOut(BaseModel):
    id: int
    name: str
    amount: str
    due_date: date
    pot_id: int | None
    done: bool
    repeat: str | None = None


class SpottedDismissIn(BaseModel):
    key: str = Field(min_length=2, max_length=220)


class SpottedBillOut(BaseModel):
    """A payee that looks like a monthly bill the user hasn't added (REQ-RCP-01)."""
    key: str
    name: str
    amount: str
    months: int
    last_paid: date
    next_due: date
    pot_id: int | None


class SpendPreviewOut(BaseModel):
    pot_id: int
    pot_balance: str
    pot_balance_after: str
    available_total: str
    protected: bool
    fits_in_pot: bool
    limits_after: list[LimitOut] = []           # REQ-AFF-01: limit status if you spend this
    commitments_due: list[CommitmentOut] = []   # due in the next 30 days from this pot
    pot_after_commitments: str | None = None    # pot balance after this spend and those commitments


class ReconcileIn(BaseModel):
    account_id: int
    confirmed_balance: str
    as_of: datetime | None = None
    adjust: bool = False

    @field_validator("confirmed_balance")
    @classmethod
    def _cb(cls, v):
        _paisa(v)
        return v


class ReconcileOut(BaseModel):
    id: int
    account_id: int
    as_of: UTCDateTime
    confirmed_balance: str
    recorded_balance: str
    difference: str
    adjusted: bool


# ---- email alerts & counterparties
class EmailIn(BaseModel):
    sender: str = Field(max_length=320, examples=["service@nayapay.com"])
    subject: str = Field(default="", max_length=500)
    body: str = Field(max_length=200_000, description="Plain text or HTML of the alert email")


class EmailResult(BaseModel):
    outcome: str
    detail: str | None
    transaction_id: int | None
    paired_with: int | None


class CounterpartyOut(BaseModel):
    id: int
    display_name: str
    kind: CounterpartyKind
    institution: str | None
    account_last_digits: str | None
    is_self: bool
    notes: str | None
    transactions: int


class CounterpartyPatch(BaseModel):
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    kind: CounterpartyKind | None = None
    is_self: bool | None = None
    notes: str | None = Field(default=None, max_length=300)


class MergeIn(BaseModel):
    merge_id: int = Field(description="This counterparty is merged into the one in the URL and removed")


# ---- rules (SRS 4.7)
class RuleIn(BaseModel):
    counterparty_text: str | None = Field(default=None, max_length=200, description="Matches if the name contains this")
    counterparty_id: int | None = None
    account_id: int | None = None
    source: str | None = Field(default=None, max_length=30, description='"email", "email:meezan", "csv" or "manual"')
    direction: Direction | None = None
    min_amount: str | None = None
    max_amount: str | None = None
    intent: Intent
    pot_id: int | None = None
    enabled: bool = True
    apply_now: bool = Field(default=True, description="Also sort matching transactions already waiting in Review")

    @field_validator("min_amount", "max_amount")
    @classmethod
    def _amt(cls, v):
        if v is not None and _paisa(v) < 0:
            raise ValueError("Amount cannot be negative")
        return v


class RulePatch(BaseModel):
    counterparty_text: str | None = Field(default=None, max_length=200)
    account_id: int | None = None
    source: str | None = Field(default=None, max_length=30)
    direction: Direction | None = None
    min_amount: str | None = None
    max_amount: str | None = None
    intent: Intent | None = None
    pot_id: int | None = None
    enabled: bool | None = None


class RuleOut(BaseModel):
    id: int
    priority: int
    enabled: bool
    counterparty_text: str | None
    counterparty_id: int | None
    account_id: int | None
    source: str | None
    direction: Direction | None
    min_amount: str | None
    max_amount: str | None
    intent: Intent
    pot_id: int | None
    times_applied: int
    sorted_now: int = 0


class ReorderIn(BaseModel):
    ids: list[int] = Field(max_length=500)


# ---- suggestions (SRS 4.5)
class SuggestionOut(BaseModel):
    transaction_id: int
    intent: Intent
    pot_id: int | None
    explanation: str
    evidence_ids: list[int]
    confidence: float
    provider: str
    flags: list[str]
    loan_id: int | None = None
    loan_action: str | None = None
    person_id: int | None = None   # loan_action == "settle": who everything is settled with



class LoanOut(BaseModel):
    name: str
    counterparty_id: int | None
    lent: str
    repaid: str
    outstanding: str  # negative means they paid back more than you recorded lending
    last_at: UTCDateTime | None
    transaction_ids: list[int]


# ---------------------------------------------------------------- transfer pot moves (REQ-CPY-06/07)
class PotMoveIn(BaseModel):
    from_pot: int
    to_pot: int
    amount: str

    @field_validator("amount")
    @classmethod
    def _amt(cls, v):
        if to_paisa(v) <= 0:
            raise ValueError("amount must be positive")
        return v


class TransferPotsIn(BaseModel):
    moves: list[PotMoveIn] = Field(default_factory=list, max_length=10,
                                   description="Empty list: no pot changed, just clear the question")
    confirm_protected: bool = False
    operation_id: str | None = Field(default=None, max_length=64)


class TransferPendingOut(BaseModel):
    """An own transfer waiting for the user to say which pots moved."""
    transaction_id: int
    amount: str
    occurred_at: UTCDateTime
    from_account_id: int
    to_account_id: int
    suggestion: PotMoveIn | None


# ---------------------------------------------------------------- registered loans (REQ-LON-04..08)
class LoanIn(BaseModel):
    direction: LoanDirection
    person: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    amount: str
    started_at: datetime | None = None
    due_at: datetime | None = None
    pot_id: int | None = None
    note: str | None = Field(default=None, max_length=300)
    counterparty_id: int | None = None
    kind: Literal["loan", "claim"] = "loan"

    @field_validator("amount")
    @classmethod
    def _amt(cls, v):
        if to_paisa(v) <= 0:
            raise ValueError("amount must be positive")
        return v

    _when = field_validator("started_at")(classmethod(lambda cls, v: _sane_when(v)))

    @model_validator(mode="after")
    def _due_after_start(self):
        if self.due_at and self.started_at:
            a = self.due_at if self.due_at.tzinfo else self.due_at.replace(tzinfo=timezone.utc)
            b = self.started_at if self.started_at.tzinfo else self.started_at.replace(tzinfo=timezone.utc)
            if a < b:
                raise ValueError("The due date can't be before the loan started")
        return self


class LoanPatchIn(BaseModel):
    person: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    amount: str | None = None
    due_at: datetime | None = None
    pot_id: int | None = None
    note: str | None = Field(default=None, max_length=300)


class LoanPaymentIn(BaseModel):
    amount: str | None = None
    paid_at: datetime | None = None
    transaction_id: int | None = None
    note: str | None = Field(default=None, max_length=300)

    _when = field_validator("paid_at")(classmethod(lambda cls, v: _sane_when(v)))


class LoanPaymentOut(BaseModel):
    id: int
    amount: str
    paid_at: UTCDateTime
    transaction_id: int | None
    note: str | None = None
    review: str | None = None             # confirm | waiting | proposal (REQ-P2P-04)
    proposed_amount: str | None = None
    settlement_group: str | None = None   # payments of one settle-up share this (REQ-LON-14)
    settlement_cash: str | None = None    # money that actually moved; negative = paid out by this user


class RegisteredLoanOut(BaseModel):
    id: int
    direction: LoanDirection
    person: str
    person_id: int | None = None
    counterparty_id: int | None
    amount: str
    paid: str
    outstanding: str
    settled: bool
    started_at: UTCDateTime
    due_at: UTCDateTime | None
    pot_id: int | None
    pot_name: str | None
    note: str | None
    kind: str = "loan"                    # loan | claim (REQ-LON-15)
    transaction_id: int | None = None
    linked: bool = False                  # kept in step with the other person's Tally (REQ-P2P-02)
    review: str | None = None             # confirm | waiting | proposal | notice
    review_note: str | None = None
    proposed_amount: str | None = None
    payments: list[LoanPaymentOut]


class MoveOut(BaseModel):
    id: int
    from_account_id: int
    from_account: str
    to_account_id: int
    to_account: str
    amount: str
    created_at: UTCDateTime


class PersonOut(BaseModel):
    id: int
    name: str
    loans: int
    i_owe: str       # open loans in this person's favour
    owed_to_me: str  # open loans in the user's favour
    net: str         # owed_to_me - i_owe: positive means they owe the user
    linked: bool = False  # paired with this person's own Tally (REQ-P2P-01)


class NotLoansOut(BaseModel):
    sent_to_review: int


class SettleOfflineIn(BaseModel):
    note: str | None = Field(default=None, max_length=300, description="Defaults to \"Settled outside Tally\"")


class SettleOfflineOut(BaseModel):
    cleared: int


class PersonPatch(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class PersonMerge(BaseModel):
    into_id: int


class LoanSummaryOut(BaseModel):
    i_owe: str
    owed_to_me: str
    loans: list[RegisteredLoanOut]


class LoanSortIn(BaseModel):
    """Sorting a transaction as a loan in Review (REQ-LON-09)."""
    action: str = Field(pattern="^(lend|borrow|repay|settle)$",
                        description="lend (money out), borrow (money in), repay, or settle (clear everything with a person)")
    pot_id: int
    loan_id: int | None = Field(default=None, description="The loan being repaid (action=repay)")
    person_id: int | None = Field(default=None, description="Who everything is settled with (action=settle), or who a new loan is with (lend/borrow)")
    person: str | None = Field(default=None, max_length=120, description="New loans: who; defaults to the payee")
    due_at: datetime | None = None
    note: str | None = Field(default=None, max_length=300)
    kind: Literal["loan", "claim"] = Field(default="loan", description="claim: paid on behalf of a society, work or a group, who will pay it back (REQ-LON-15)")
    extra: Literal["owe_back", "keep"] = Field(default="owe_back", description="A repayment of more than is owed: owe_back records the extra as a small loan the other way; keep puts it in extra_pot_id")
    extra_pot_id: int | None = Field(default=None, description="With extra=keep: the pot the extra goes into (default: pot_id)")


class LoanSortOut(BaseModel):
    transaction: TransactionOut
    loan: RegisteredLoanOut


class AdoptLoansIn(BaseModel):
    transaction_ids: list[int] | None = None  # None: every loan-sorted transaction not on the list yet
    person_id: int | None = None  # who they are with: someone already on the Loans page
    person: str | None = Field(default=None, max_length=120)  # or a new person, added explicitly


class AdoptLoansOut(BaseModel):
    loans_created: int
    repayments_linked: int
    left_unlinked: int


class TransferSortIn(BaseModel):
    other_account_id: int | None = Field(default=None, description="The account the money went to or came from")


# ---------------------------------------------------------------- loans kept in step between users (REQ-P2P-01..06)
class LoanReviewIn(BaseModel):
    action: str                      # confirm | propose | remove | accept | keep | ok
    amount: str | None = None
    payment_id: int | None = None

    @field_validator("amount")
    @classmethod
    def _amt(cls, v):
        if v is not None and to_paisa(v) <= 0:
            raise ValueError("amount must be positive")
        return v


class InviteOut(BaseModel):
    token: str


class PairPerson(BaseModel):
    id: int
    name: str


class PairPreview(BaseModel):
    owner_name: str
    own: bool
    suggested_person_id: int | None
    people: list[PairPerson]


class PairIn(BaseModel):
    person_id: int | None = None


class ChatTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=1000)


class AssistantIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]
    # Earlier turns of the same chat, so "actually from Meezan" can fix the last drafts. Kept by the
    # client only; the server stores nothing.
    history: list[ChatTurn] = Field(default_factory=list, max_length=8)


class ChangeIO(BaseModel):
    """A change to something already in Tally, with every name already matched to an id (services/actions.py).
    The app only shows it and sends it back; ownership and every ledger rule are checked again when it is done."""
    do: str = Field(max_length=20)
    ids: list[int] = Field(default_factory=list, max_length=40)
    items: list[dict] = Field(default_factory=list, max_length=40)
    pot_id: int | None = None
    account_id: int | None = None
    label_id: int | None = None
    person_id: int | None = None
    loan_id: int | None = None
    bill_id: int | None = None
    limit_id: int | None = None
    rule_id: int | None = None
    move_id: int | None = None
    name: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=300)
    amount: str | None = Field(default=None, max_length=20)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    day: int | None = Field(default=None, ge=1, le=31)
    period: str | None = Field(default=None, pattern="^(day|week|month)$")
    repeat: str | None = Field(default=None, pattern="^(month|year)$")
    on: bool | None = None


class DraftIO(BaseModel):
    """One proposed change. The client may edit any field before confirming; the server checks again."""
    kind: str = Field(pattern="^(spend|income|loan|repayment|move|transfer|sort|change)$")
    amount: str | None = Field(default=None, max_length=20)
    account_id: int | None = None
    to_account_id: int | None = None
    pot_id: int | None = None
    to_pot_id: int | None = None
    person: str | None = Field(default=None, max_length=120)
    direction: str | None = Field(default=None, pattern="^(lent|borrowed|they_paid_me|i_paid_them|in|out)$")
    payee: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=300)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    transaction_id: int | None = None
    label_id: int | None = None
    missing: list[str] = []
    warnings: list[str] = []
    ask: str | None = Field(default=None, max_length=300)      # why Tally checks before doing this
    title: str | None = Field(default=None, max_length=200)    # kind "change": what it does, in words
    detail: str | None = Field(default=None, max_length=600)
    change: ChangeIO | None = None


class CardRow(BaseModel):
    label: str
    amount: str
    value: float = 0
    tag: str | None = None


class Card(BaseModel):
    """A stat card under an Ask Tally reply, built from the records (not the model's numbers)."""
    kind: str            # stat | bars | list
    title: str
    value: str | None = None
    note: str | None = None
    rows: list[CardRow] = []
    link: str | None = None


class AssistantOut(BaseModel):
    drafts: list[DraftIO]
    reply: str | None = None
    cards: list[Card] = []
    heard: str | None = None  # voice notes: what Tally heard, shown in the box so it can be corrected


class AskIn(BaseModel):
    """One message to Ask Tally, typed (`text`) or spoken (`audio`), with what the chat left open."""
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    audio: str | None = Field(default=None, max_length=1_300_000, description="A voice note, base64")
    audio_type: str = Field(default="", max_length=60)
    history: list[ChatTurn] = Field(default_factory=list, max_length=8)
    waiting: list[DraftIO] = Field(default_factory=list, max_length=8)
    choices: list[DraftIO] = Field(default_factory=list, max_length=8)
    request_id: str = Field(min_length=8, max_length=60, description="Sending the same message again does nothing twice")
    spoken: bool = Field(default=False, description="The reply will be read out loud: keep it short")


class DoneIO(BaseModel):
    ids: list[int]          # what to send to /assistant/undo
    text: str
    undoable: bool


class AskOut(BaseModel):
    reply: str | None = None
    say: str | None = None                 # the reply as it should be read out loud
    lang: str = "en"                       # "ur" for Roman Urdu: the natural voice only speaks English
    drafts: list[DraftIO] = []             # waiting for a yes or a missing detail
    choices: list[DraftIO] = []            # "which one?": send the tapped one to /assistant/apply
    done: list[DoneIO] = []
    cards: list[Card] = []
    open: str | None = None
    memo: str | None = None                # a note the app keeps with this turn and sends back as history
    heard: str | None = None
    voice: bool | None = None
    end: bool = False


class UndoIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=60)


class UndoOut(BaseModel):
    undone: list[int]
    text: str
    problems: list[str] = []


class SpeakIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ApplyIn(BaseModel):
    drafts: list[DraftIO] = Field(min_length=1, max_length=8)
    operation_id: str = Field(min_length=8, max_length=64)


class ApplyResult(BaseModel):
    done: list[str]
    failed: list[str]
    actions: list[DoneIO] = []


# ---- notifications (SRS 4.17)
class NotificationOut(BaseModel):
    id: int
    kind: str
    title: str
    body: str | None
    link: str | None
    created_at: datetime
    read_at: datetime | None


class NotificationsOut(BaseModel):
    unread: int
    items: list[NotificationOut]


class ReadIn(BaseModel):
    ids: list[int] | None = Field(default=None, description="Omit to mark everything read")
    seen: str | None = Field(default=None, max_length=200,
                             description='A screen the user opened ("/loans"), or "*" for the list: its news is read')


class KindSetting(BaseModel):
    kind: str
    label: str
    push: bool


class NotifySettingsOut(BaseModel):
    push_key: str | None  # VAPID public key; None = this server can't send push
    devices: int
    kinds: list[KindSetting]


class NotifySettingsIn(BaseModel):
    push_off: list[str] = Field(max_length=10)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=60)


class PushSubIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=600, pattern=r"^https://")
    keys: PushKeys
    device: str | None = Field(default=None, max_length=80)


class PushUnsubIn(BaseModel):
    endpoint: str = Field(max_length=600)


# ---- labels and spending reviews (SRS 4.19, 4.20)
class LabelOut(BaseModel):
    id: int
    name: str
    color: str
    archived: bool


class LabelIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")


class LabelPatch(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None = None
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    archived: bool | None = None


class SetLabelIn(BaseModel):
    label_id: int | None


class ReportLabel(BaseModel):
    label_id: int | None
    name: str
    color: str
    amount: str
    count: int
    previous: str


class ReportOut(BaseModel):
    period: str
    start: date
    end: date
    title: str
    spent: str
    money_in: str
    net: str
    unsorted: str
    fees: str
    count: int
    by_label: list[ReportLabel]
    by_pot: list[dict]
    top_payees: list[dict]
    days: list[dict]
    biggest: dict | None
    loans: dict
    previous: dict
    free_now: str | None = None


class HomeOut(BaseModel):
    """Everything Home and the menu need, in one request (REQ-PRF: one round trip on open)."""
    user: "UserOut"
    summary: "SummaryOut"
    accounts: list["AccountOut"]
    pots: list["PotOut"]
    labels: list[LabelOut]
    to_review: int
    unread: int
    forwarding_status: str
    limits: list["LimitOut"]
    bills: list["CommitmentOut"]
    loans: dict
    assistant: dict
    week: dict


class DescribeIn(BaseModel):
    """Review: the user describes one payment in their own words (REQ-AI-07 for Review)."""
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]
    history: list[ChatTurn] = Field(default_factory=list, max_length=8)
    default_pot_id: int | None = None   # the pot picked on the card, used when the words name none


class PlanPartIO(BaseModel):
    kind: str = Field(pattern="^(spend|income|lent|borrowed|repayment|transfer|other)$")
    amount: str = Field(max_length=20)
    pot_id: int | None = None
    label_id: int | None = None
    person: str | None = Field(default=None, max_length=120)
    loan_id: int | None = None
    claim: bool = False
    to_account_id: int | None = None
    text: str = Field(default="", max_length=300)


class PlanOut(BaseModel):
    transaction_id: int
    parts: list[PlanPartIO]
    reply: str | None = None
    missing: list[str] = Field(default_factory=list)
    heard: str | None = None


class PlanApplyIn(BaseModel):
    parts: list[PlanPartIO] = Field(min_length=1, max_length=12)
    pot_id: int | None = None   # fills any part the plan left without a pot
    operation_id: str | None = Field(default=None, max_length=64)


class PlanApplied(BaseModel):
    done: str
