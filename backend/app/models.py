"""Database models.

Ledger design (see SRS Appendix B):
- Every balance change is a JournalEntry with Postings.
- A Posting hits exactly one Account or one Pot.
- In every entry, account postings and pot postings sum to the same amount,
  so total of all accounts == total of all pots at all times (REQ-LED-04).
- Balances are never stored; they are the sum of postings.
- Entries are append-only; mistakes are fixed with reversing entries (REQ-REV-04).
"""
import enum
from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, Enum, ForeignKey, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AccountKind(str, enum.Enum):
    bank = "bank"
    wallet = "wallet"
    cash = "cash"


class PotKind(str, enum.Enum):
    user = "user"
    pending = "pending"          # valid transactions whose purpose is not yet confirmed
    unallocated = "unallocated"  # money not yet assigned to any purpose


class EntryKind(str, enum.Enum):
    opening = "opening"
    transaction = "transaction"      # a bank/wallet movement posted to account + Pending
    assignment = "assignment"        # Pending -> pot
    transfer = "transfer"            # own account -> own account
    reallocation = "reallocation"    # pot -> pot
    adjustment = "adjustment"        # reconciliation difference
    reversal = "reversal"


class Actor(str, enum.Enum):
    user = "user"
    rule = "rule"
    suggestion = "suggestion"
    system = "system"


class Direction(str, enum.Enum):
    debit = "debit"    # money out
    credit = "credit"  # money in


class TxnStatus(str, enum.Enum):
    pending = "pending"
    assigned = "assigned"
    discarded = "discarded"   # removed from Review by the user: its money is reversed, it stays as a record


class Intent(str, enum.Enum):
    purchase = "purchase"
    own_transfer = "own_transfer"
    reversal = "reversal"            # a failed/reversed payment and its refund cancel out
    income = "income"
    loan_given = "loan_given"
    loan_repayment = "loan_repayment"
    other = "other"


class ReviewReason(str, enum.Enum):
    unknown_format = "unknown_format"
    possible_duplicate = "possible_duplicate"
    missing_fields = "missing_fields"
    unmatched_account = "unmatched_account"
    failed_authentication = "failed_authentication"


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    full_name: Mapped[str | None] = mapped_column(String(120))  # used to recognise transfers to yourself
    llm_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    # How much Tally decides by itself (REQ-SUG-09): "ask" every time, "auto" = apply an unanswered
    # suggestion after a day, "off" = no suggestions at all.
    sort_mode: Mapped[str] = mapped_column(String(8), default="ask", server_default="ask")
    # Day of the month the allowance or pay arrives (REQ-AFF-05); None = not set.
    income_day: Mapped[int | None] = mapped_column(Integer)
    # Money that doesn't come monthly (a quarterly scholarship, REQ-AFF-06): the date it next arrives.
    # Used instead of income_day while it is today or later.
    next_income_on: Mapped[date | None] = mapped_column(Date)
    # Count only (never content) of emails discarded because they looked like OTP/password mails,
    # shown to the user so they can see the protection working.
    security_discards: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Bumped to sign out every device (password reset, first Google sign-in on an unverified account).
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # True once the user proved they own the email (Google sign-in or a reset code).
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Kinds of notification NOT pushed to the phone, comma-separated (REQ-NOT-04). They still appear in the app.
    push_off: Mapped[str] = mapped_column(String(120), default="", server_default="")
    # Spending reviews the user wants as notifications (REQ-REP-05): any of day, week, month, comma-separated.
    digests: Mapped[str] = mapped_column(String(30), default="week,month", server_default="week,month")
    # The parts of Tally this person uses, comma-separated. NULL = not asked yet, which counts
    # as everything. Read it through services/features.py only.
    features: Mapped[str | None] = mapped_column(String(60))
    # Ask Tally replies out loud when spoken to (REQ-AI-17). None = never asked: the app offers it once.
    ask_voice: Mapped[bool | None] = mapped_column(Boolean)
    # Ask Tally checks with the user before every change, not only the ones it can't undo (REQ-AI-16).
    ask_first: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[AccountKind] = mapped_column(Enum(AccountKind))
    identifier: Mapped[str | None] = mapped_column(String(20))  # e.g. last 4 digits, used to match alerts
    institution: Mapped[str | None] = mapped_column(String(30))  # meezan, nayapay, askari, ... (matches alert source)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Pot(Base):
    __tablename__ = "pots"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[PotKind] = mapped_column(Enum(PotKind), default=PotKind.user)
    protected: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    # Home account (REQ-LED-12): the bank account this pot's money is kept in, e.g. Mess -> Meezan.
    # Optional; system pots (Pending, Unallocated) never have one.
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Transaction(Base):
    """A real money movement on one account, as reported by a bank alert or entered manually."""
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("user_id", "fingerprint"),
        CheckConstraint("amount > 0", name="txn_amount_positive"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    amount: Mapped[int] = mapped_column(BigInteger)  # paisa, always positive; direction gives the sign
    direction: Mapped[Direction] = mapped_column(Enum(Direction))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    counterparty: Mapped[str | None] = mapped_column(String(200))  # name exactly as the alert showed it
    counterparty_id: Mapped[int | None] = mapped_column(ForeignKey("counterparties.id"), index=True)
    fee: Mapped[int] = mapped_column(BigInteger, default=0)  # paisa included in amount (service/FX/ATM fees)
    category: Mapped[str | None] = mapped_column(String(120))  # e.g. merchant category from NayaPay
    related_txn_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id"))  # transfer pair or reversal
    source: Mapped[str] = mapped_column(String(30))  # manual, csv, email:meezan, email:nayapay
    external_ref: Mapped[str | None] = mapped_column(String(100))
    fingerprint: Mapped[str] = mapped_column(String(64))  # duplicate detection, REQ-IMP-04
    status: Mapped[TxnStatus] = mapped_column(Enum(TxnStatus), default=TxnStatus.pending)
    intent: Mapped[Intent | None] = mapped_column(Enum(Intent))
    pot_id: Mapped[int | None] = mapped_column(ForeignKey("pots.id"))
    assignment_entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id", use_alter=True))
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("rules.id", ondelete="SET NULL"))  # which rule sorted it
    # Set on the outgoing leg of an own transfer whose accounts hold pots: the user still has to say
    # which pot the money left and which pot it went to (REQ-CPY-06).
    pot_move_pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Sorted by Tally from an unanswered suggestion, not by the user or a rule (REQ-SUG-09).
    auto_sorted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # An old loan sort the user cleared from the Loans page without changing it: it stays sorted as it
    # is, and just stops showing under "Sorted as loans before".
    old_loan_hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # A part of a split payment (REQ-REV-06): set on the child rows, which point at the real transaction.
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id"), index=True)
    # What the money was for (REQ-LBL-01): Food, Laundry... Independent of the pot it came from.
    label_id: Mapped[int | None] = mapped_column(ForeignKey("labels.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CounterpartyKind(str, enum.Enum):
    person = "person"
    merchant = "merchant"
    service = "service"   # ATM, mobile top-up, bank fees


class Counterparty(Base):
    """Someone you pay or get paid by. Persists across transactions so labels stick.

    Identified by institution + last digits of their account when the alert shows them
    (NayaPay, Askari), otherwise by name.
    """
    __tablename__ = "counterparties"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    display_name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[CounterpartyKind] = mapped_column(Enum(CounterpartyKind), default=CounterpartyKind.person)
    institution: Mapped[str | None] = mapped_column(String(80))
    account_last_digits: Mapped[str | None] = mapped_column(String(10))
    is_self: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(String(300))
    # The label last given to a payment to/from them; new payments get it automatically (REQ-LBL-03).
    label_id: Mapped[int | None] = mapped_column(ForeignKey("labels.id", ondelete="SET NULL"))
    # The user said payments to them are not a bill, so Tally stops offering one (REQ-RCP-03).
    not_bill: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    aliases: Mapped[list["CounterpartyAlias"]] = relationship(back_populates="counterparty",
                                                              cascade="all, delete-orphan")


class CounterpartyAlias(Base):
    __tablename__ = "counterparty_aliases"
    __table_args__ = (UniqueConstraint("counterparty_id", "normalized"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    counterparty_id: Mapped[int] = mapped_column(ForeignKey("counterparties.id", ondelete="CASCADE"), index=True)
    normalized: Mapped[str] = mapped_column(String(200), index=True)
    counterparty: Mapped[Counterparty] = relationship(back_populates="aliases")


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (UniqueConstraint("user_id", "operation_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    operation_id: Mapped[str] = mapped_column(String(100))  # idempotency key, REQ-IMP-07
    kind: Mapped[EntryKind] = mapped_column(Enum(EntryKind))
    actor: Mapped[Actor] = mapped_column(Enum(Actor), default=Actor.user)
    memo: Mapped[str | None] = mapped_column(String(300))
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id"))
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"), unique=True)
    postings: Mapped[list["Posting"]] = relationship(back_populates="entry", cascade="all, delete-orphan")


class Posting(Base):
    __tablename__ = "postings"
    __table_args__ = (
        CheckConstraint(
            "(account_id IS NULL) <> (pot_id IS NULL)", name="posting_exactly_one_target"
        ),
        CheckConstraint("amount <> 0", name="posting_nonzero"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), index=True)
    pot_id: Mapped[int | None] = mapped_column(ForeignKey("pots.id"), index=True)
    amount: Mapped[int] = mapped_column(BigInteger)  # signed paisa
    entry: Mapped[JournalEntry] = relationship(back_populates="postings")


class ReviewItem(Base):
    """Something that needs a human decision and could not be posted (REQ-REV-01)."""
    __tablename__ = "review_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reason: Mapped[ReviewReason] = mapped_column(Enum(ReviewReason))
    detail: Mapped[str | None] = mapped_column(String(500))
    raw_text: Mapped[str | None] = mapped_column(String(10000))  # deleted on resolve, REQ-ING-06
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Reconciliation(Base):
    __tablename__ = "reconciliations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_balance: Mapped[int] = mapped_column(BigInteger)
    recorded_balance: Mapped[int] = mapped_column(BigInteger)
    adjustment_entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ForwardingStatus(str, enum.Enum):
    not_set = "not_set"                    # address shown, nothing received yet
    awaiting_confirmation = "awaiting_confirmation"  # Gmail sent its confirmation code
    active = "active"                      # at least one alert has arrived


class Forwarding(Base):
    """The user's private forwarding address (SC-05): <inbox>+<token>@gmail.com.

    Which inboxes may forward to it now lives in ForwardingSource (one row per inbox); the
    `source` and `confirm_*` columns here are no longer written and are kept only so a deploy
    can roll back.
    `source` is the Gmail address that forwards to us, learned from Gmail's confirmation email.
    Once known, mail forwarded from any other address is rejected even if it has the right token.
    The confirmation code is Gmail's forwarding-verification code (not a bank OTP); it is kept only
    until it expires or the first alert arrives, so the user can paste it into Gmail. Gmail now often
    sends only a one-click link (`confirm_url`, always on mail.google.com), kept under the same rules.
    """
    __tablename__ = "forwarding"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    token: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    status: Mapped[ForwardingStatus] = mapped_column(Enum(ForwardingStatus), default=ForwardingStatus.not_set)
    source: Mapped[str | None] = mapped_column(String(320))
    confirm_code: Mapped[str | None] = mapped_column(String(16))
    confirm_url: Mapped[str | None] = mapped_column(String(1000))
    confirm_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_alert_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Rule(Base):
    """An approved categorisation rule (SRS 4.7): when a new transaction matches, sort it automatically.

    Every condition that is set must match; unset conditions match anything. Rules run in ascending
    `priority` before any model suggestion, and the first match wins (REQ-RUL-03).
    """
    __tablename__ = "rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # conditions
    counterparty_text: Mapped[str | None] = mapped_column(String(200))  # case-insensitive "contains"
    counterparty_id: Mapped[int | None] = mapped_column(ForeignKey("counterparties.id", ondelete="CASCADE"))
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    source: Mapped[str | None] = mapped_column(String(30))  # "email" matches email:*, or exact e.g. "csv"
    direction: Mapped[Direction | None] = mapped_column(Enum(Direction))
    min_amount: Mapped[int | None] = mapped_column(BigInteger)  # paisa, inclusive
    max_amount: Mapped[int | None] = mapped_column(BigInteger)
    # action
    intent: Mapped[Intent] = mapped_column(Enum(Intent))
    pot_id: Mapped[int | None] = mapped_column(ForeignKey("pots.id"))
    times_applied: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LimitPeriod(str, enum.Enum):
    day = "day"
    week = "week"     # Monday to Sunday (REQ-PRT-06)
    month = "month"


class Commitment(Base):
    """A known upcoming expense, e.g. mess bill on the 1st (REQ-PRT-03)."""
    __tablename__ = "commitments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    amount: Mapped[int] = mapped_column(BigInteger)  # paisa
    due_date: Mapped[date] = mapped_column(Date)
    pot_id: Mapped[int | None] = mapped_column(ForeignKey("pots.id"))
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    # "month" or "year": marking it paid adds the next one (REQ-PRT-07). None = once.
    repeat: Mapped[str | None] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount > 0", name="commitment_amount_positive"),)


class SpendingLimit(Base):
    """Daily, weekly or monthly spending limit: overall, for one pot (REQ-PRT-04) or for one label
    (REQ-PRT-06). Warns, never blocks."""
    __tablename__ = "spending_limits"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    pot_id: Mapped[int | None] = mapped_column(ForeignKey("pots.id", ondelete="CASCADE"))
    label_id: Mapped[int | None] = mapped_column(ForeignKey("labels.id", ondelete="CASCADE"))
    period: Mapped[LimitPeriod] = mapped_column(Enum(LimitPeriod))
    amount: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        UniqueConstraint("user_id", "pot_id", "label_id", "period"),
        CheckConstraint("pot_id IS NULL OR label_id IS NULL", name="limit_pot_or_label"),
        CheckConstraint("amount > 0", name="limit_amount_positive"),
    )


class GmailLink(Base):
    """The Tally inbox's Gmail push connection (one row). The OAuth refresh token is encrypted with a
    key derived from the server secret, and only has the gmail.metadata scope: it can start Gmail's
    watch and read the address, never message content."""
    __tablename__ = "gmail_link"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320))
    refresh_token_enc: Mapped[str] = mapped_column(String(2000))
    watch_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_push_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ProcessedMail(Base):
    """SHA-256 of each inbox email a poll has taken, so two overlapping polls never process one twice.
    Holds no content. Rows older than a few days are pruned."""
    __tablename__ = "processed_mail"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class LoanDirection(str, enum.Enum):
    borrowed = "borrowed"   # I owe them
    lent = "lent"           # they owe me


class AccountMove(Base):
    """Money that sits in one account but belongs, by the pot it was sorted into, in another (REQ-LED-15).

    A reminder, not a ledger entry: nothing changes in the books until the user says they moved it, and
    then Tally trusts them and records the transfer on both accounts."""
    __tablename__ = "account_moves"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    from_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    to_account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    amount: Mapped[int] = mapped_column(BigInteger)  # paisa
    txn_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Person(Base):
    """Someone the user has loans with (REQ-LON-11). One row per friend, so the same name is never entered
    twice: the key is the name lower-cased with spaces collapsed."""
    __tablename__ = "people"
    __table_args__ = (UniqueConstraint("user_id", "name_key", name="uq_person_name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    name_key: Mapped[str] = mapped_column(String(120))
    # Paired with the other person's own Tally (REQ-P2P-01): their Person row for this user.
    peer_person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"))
    pair_token: Mapped[str | None] = mapped_column(String(64), unique=True)
    pair_token_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # links expire (REQ-P2P-01)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Loan(Base):
    """A loan the user registers directly (REQ-LON-04): who, how much, which way, and optionally the pot
    the money sits in (borrowed) or came out of (lent). Outstanding = principal - payments; never stored."""
    __tablename__ = "loans"
    __table_args__ = (CheckConstraint("principal > 0", name="loan_principal_positive"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    direction: Mapped[LoanDirection] = mapped_column(Enum(LoanDirection))
    person: Mapped[str] = mapped_column(String(120))
    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id", ondelete="SET NULL"), index=True)
    counterparty_id: Mapped[int | None] = mapped_column(ForeignKey("counterparties.id", ondelete="SET NULL"))
    principal: Mapped[int] = mapped_column(BigInteger)  # paisa
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pot_id: Mapped[int | None] = mapped_column(ForeignKey("pots.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(String(300))
    # "loan", or "claim": money paid on someone's behalf (a society, work, a group) that they will pay
    # back (REQ-LON-15). Both stay out of spending; claims are shown apart.
    kind: Mapped[str] = mapped_column(String(8), default="loan", server_default="loan")
    # The transaction that moved the loaned money, when the loan was recorded by sorting it in Review
    # (REQ-LON-09). Loans from before Tally have none.
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"),
                                                       unique=True)
    # Shared with a paired person (REQ-P2P-02..05): their copy, and what this side still has to look at.
    peer_loan_id: Mapped[int | None] = mapped_column(ForeignKey("loans.id", ondelete="SET NULL"))
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    review: Mapped[str | None] = mapped_column(String(12))        # confirm | waiting | proposal | notice
    review_note: Mapped[str | None] = mapped_column(String(300))
    proposed_amount: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    payments: Mapped[list["LoanPayment"]] = relationship(back_populates="loan", cascade="all, delete-orphan",
                                                         order_by="LoanPayment.paid_at")


class LoanPayment(Base):
    """A repayment on a registered loan, typed in or linked to a real transaction."""
    __tablename__ = "loan_payments"
    __table_args__ = (CheckConstraint("amount > 0", name="loan_payment_positive"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    loan_id: Mapped[int] = mapped_column(ForeignKey("loans.id", ondelete="CASCADE"), index=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"),
                                                       unique=True)
    note: Mapped[str | None] = mapped_column(String(300))   # a label for this repayment (REQ-LON-13)
    # One payment that settled everything with a person pays off several loans at once (REQ-LON-14).
    settlement_txn_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"), index=True)
    # Shared by every payment of one settle-up, on both linked sides, with the money that actually moved
    # (paisa; negative = paid out by this side), so the other side sees one settlement, not several repayments.
    settlement_group: Mapped[str | None] = mapped_column(String(40), index=True)
    settlement_cash: Mapped[int | None] = mapped_column(BigInteger)
    peer_payment_id: Mapped[int | None] = mapped_column(ForeignKey("loan_payments.id", ondelete="SET NULL"))
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    review: Mapped[str | None] = mapped_column(String(12))        # confirm | waiting | proposal
    proposed_amount: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    loan: Mapped["Loan"] = relationship(back_populates="payments")


class PasswordReset(Base):
    """A 6-digit code emailed to the user. Only its hash is kept; few tries; short life."""
    __tablename__ = "password_resets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ForwardingSource(Base):
    """One inbox allowed to forward to the user's Tally address (Gmail, Outlook, iCloud, ...).

    A Gmail inbox is added by Gmail's own confirmation email (signed by Google, and only someone who
    knows the address can ask for it), so it is trusted at once. Any other inbox is added the first
    time it forwards something, as `approval`: nothing from it is used until the user says it is
    theirs. `blocked` inboxes are refused without asking again.
    """
    __tablename__ = "forwarding_source"
    __table_args__ = (UniqueConstraint("user_id", "address"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    address: Mapped[str] = mapped_column(String(320))
    provider: Mapped[str] = mapped_column(String(16))        # gmail, outlook, icloud, other
    status: Mapped[str] = mapped_column(String(16))          # confirming, approval, active, blocked
    confirm_code: Mapped[str | None] = mapped_column(String(16))
    confirm_url: Mapped[str | None] = mapped_column(String(1000))
    confirm_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_alert_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AlertLog(Base):
    """What happened to each email that reached a user's forwarding address: when, which bank and
    the outcome. Never content, so the user can see an alert arrived even when nothing was added."""
    __tablename__ = "alert_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    sender: Mapped[str] = mapped_column(String(120))
    outcome: Mapped[str] = mapped_column(String(32))
    transaction_id: Mapped[int | None] = mapped_column(Integer)


class Notification(Base):
    """Something the user should know about (REQ-NOT-01): a bank alert came in, an alert couldn't be
    read, a limit is close, a friend added a loan, a bill or loan is due. Shown in the app and, if the
    user turned it on, pushed to their phone. `key` stops the same event being announced twice."""
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str | None] = mapped_column(String(300))
    link: Mapped[str | None] = mapped_column(String(200))
    key: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PushSubscription(Base):
    """One browser or installed app that agreed to receive push notifications (Web Push, RFC 8030)."""
    __tablename__ = "push_subscriptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(600), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(60))
    device: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Label(Base):
    """What money was spent on (REQ-LBL-01). Every user starts with a ready-made set and can rename,
    add or archive; a label is defined once and reused, so reviews can total by it."""
    __tablename__ = "labels"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    color: Mapped[str] = mapped_column(String(7))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AssistantAction(Base):
    """One thing Ask Tally changed for the user, and the steps that put it back (REQ-AI-16). `undo` is JSON
    made by services/actions.py; None means it can't be undone (those are only done after the user says yes)."""
    __tablename__ = "assistant_actions"
    __table_args__ = (UniqueConstraint("user_id", "operation_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    operation_id: Mapped[str] = mapped_column(String(100))   # "<message id>:<n>": a retry never does it twice
    text: Mapped[str] = mapped_column(String(300))
    undo: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
