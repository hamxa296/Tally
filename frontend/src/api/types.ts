export type AccountKind = 'bank' | 'wallet' | 'cash';
export type PotKind = 'user' | 'pending' | 'unallocated';
export type Direction = 'debit' | 'credit';
export type Intent = 'purchase' | 'own_transfer' | 'reversal' | 'income' | 'loan_given' | 'loan_repayment' | 'other';
export type Institution = 'meezan' | 'nayapay' | 'askari' | 'hbl' | 'easypaisa' | 'other';

/** The parts of Tally a person can have on or off (lib/features.ts). */
export type Part = 'loans' | 'money' | 'pots' | 'plan' | 'bank';
/** `features` and `setup_done` can be missing on a user saved on the phone by an older version: see partsOf. */
export interface User { ask_voice?: boolean | null; ask_first?: boolean; features?: Part[]; setup_done?: boolean; id: number; email: string; full_name: string | null; llm_opt_in: boolean; security_discards: number; sort_mode: 'ask' | 'unsure' | 'auto' | 'off'; income_day: number | null; next_income_on?: string | null; digests: Period[] }
export interface Account { id: number; name: string; kind: AccountKind; identifier: string | null; institution: string | null; archived: boolean; balance: string; unsorted?: string }
export interface Pot { id: number; name: string; kind: PotKind; protected: boolean; archived: boolean; balance: string; account_id: number | null; owed: string; free: string; spent_month?: string }
export interface Summary { combined_balance: string; reserved: string; available: string; pending: string; unsorted_out?: string; review_items: number }
export interface Transaction {
  id: number; account_id: number; amount: string; direction: Direction; occurred_at: string;
  counterparty: string | null; source: string; status: 'pending' | 'assigned' | 'discarded'; intent: Intent | null;
  pot_id: number | null; fee: string; category: string | null; counterparty_id: number | null; related_txn_id: number | null;
  rule_id?: number | null; pot_move_pending?: boolean; auto_sorted?: boolean; parts?: SplitPart[]; label_id?: number | null;
}
export interface SplitPart { id: number; amount: string; intent: Intent | null; pot_id: number | null; loan_id: number | null; loan_person: string | null; account_id?: number | null }
export interface SplitPartIn { amount: string; intent: Intent; pot_id: number; loan_id?: number | null; account_id?: number | null; person?: string | null }
export interface ReviewItem { id: number; reason: string; detail: string | null; created_at: string; has_email?: boolean }
export type LimitPeriod = 'day' | 'week' | 'month';
export interface Limit { id: number; pot_id: number | null; label_id?: number | null; period: LimitPeriod; limit: string; spent: string; ratio: number; level: 'ok' | 'warn' | 'over' }
export type Repeat = 'month' | 'year';
export interface Commitment { id: number; name: string; amount: string; due_date: string; pot_id: number | null; done: boolean; repeat?: Repeat | null }
export interface SpottedBill { key: string; name: string; amount: string; months: number; last_paid: string; next_due: string; pot_id: number | null }
export type LoanKind = 'loan' | 'claim';
export interface SpendPreview {
  pot_id: number; pot_balance: string; pot_balance_after: string; available_total: string; protected: boolean; fits_in_pot: boolean;
  limits_after: Limit[]; commitments_due: Commitment[]; pot_after_commitments: string | null;
}
export interface Reconciliation { id: number; account_id: number; as_of: string; confirmed_balance: string; recorded_balance: string; difference: string; adjusted: boolean }
export interface ImportResult { posted: number; duplicates: number; sent_to_review: number; transaction_ids: number[] }
export interface ForwardingSource { id: number; address: string; provider: 'gmail' | 'outlook' | 'icloud' | 'other'; status: 'confirming' | 'approval' | 'active' | 'blocked'; confirmation_code: string | null; confirmation_url: string | null; last_alert_at: string | null }
export interface Forwarding { address: string; status: 'not_set' | 'awaiting_confirmation' | 'active'; source: string | null; confirmation_code: string | null; confirmation_url: string | null; last_alert_at: string | null; sources: ForwardingSource[] }
export interface ForwardingFilters { filters: Record<string, { from: string; query: string }>; steps: string[]; import_xml: string }
export interface Rule {
  id: number; priority: number; enabled: boolean; counterparty_text: string | null; counterparty_id: number | null;
  account_id: number | null; source: string | null; direction: Direction | null; min_amount: string | null; max_amount: string | null;
  intent: Intent; pot_id: number | null; times_applied: number; sorted_now: number;
}
export type RuleInput = Partial<Omit<Rule, 'id' | 'priority' | 'times_applied' | 'sorted_now'>> & { intent: Intent; apply_now?: boolean };
export interface Suggestion { transaction_id: number; intent: Intent; pot_id: number | null; explanation: string; evidence_ids: number[]; confidence: number; provider: string; flags: string[]; loan_id?: number | null; loan_action?: LoanAction | null; person_id?: number | null }
export interface Loan { name: string; counterparty_id: number | null; lent: string; repaid: string; outstanding: string; last_at: string | null; transaction_ids: number[] }
export interface PotMove { from_pot: number; to_pot: number; amount: string }
export interface TransferPending { transaction_id: number; amount: string; occurred_at: string; from_account_id: number; to_account_id: number; suggestion: PotMove | null }
export type LoanDirection = 'borrowed' | 'lent';
export interface LoanPayment { id: number; amount: string; paid_at: string; transaction_id: number | null; note?: string | null; review?: LoanReview | null; proposed_amount?: string | null; settlement_group?: string | null; settlement_cash?: string | null }
export interface Person { id: number; name: string; loans: number; i_owe: string; owed_to_me: string; net: string; linked?: boolean }
export interface AccountMove { id: number; from_account_id: number; from_account: string; to_account_id: number; to_account: string; amount: string; created_at: string }
export interface RegisteredLoan {
  id: number; direction: LoanDirection; person: string; person_id?: number | null; counterparty_id: number | null; amount: string; paid: string;
  outstanding: string; settled: boolean; started_at: string; due_at: string | null; pot_id: number | null; pot_name: string | null;
  note: string | null; kind?: LoanKind; transaction_id: number | null; payments: LoanPayment[];
  linked?: boolean; review?: LoanReview | null; review_note?: string | null; proposed_amount?: string | null;
}
export interface LoanSummary { i_owe: string; owed_to_me: string; loans: RegisteredLoan[] }
export type LoanAction = 'lend' | 'borrow' | 'repay' | 'settle';

/** REQ-P2P: loans kept in step with a paired person. */
export type LoanReview = 'confirm' | 'waiting' | 'proposal' | 'notice';
export type ReviewAction = 'confirm' | 'propose' | 'remove' | 'accept' | 'keep' | 'ok';
export interface PairPreview { owner_name: string; own: boolean; suggested_person_id: number | null; people: { id: number; name: string }[] }
export interface AlertLogRow { received_at: string; sender: string; outcome: string; transaction_id: number | null }
export interface ChatTurn { role: 'user' | 'assistant'; content: string }

/** A stat card under an Ask Tally reply, drawn from the records (not the model's numbers). */
export interface AskCard {
  kind: 'stat' | 'bars' | 'list'; title: string; value: string | null; note: string | null; link: string | null;
  rows: { label: string; amount: string; value: number; tag: string | null }[];
}

export interface Draft {
  kind: 'spend' | 'income' | 'loan' | 'repayment' | 'move' | 'transfer' | 'sort' | 'change';
  amount: string | null; account_id: number | null; to_account_id: number | null; pot_id: number | null; to_pot_id: number | null;
  person: string | null; direction: string | null; payee: string | null; note: string | null; date: string | null;
  transaction_id: number | null; label_id?: number | null; missing: string[]; warnings: string[];
  /** Why Tally checks before doing this ("Savings is protected."). */
  ask?: string | null;
  /** kind "change": something already in Tally. The app shows the words and sends `change` back untouched. */
  title?: string | null; detail?: string | null; change?: Record<string, unknown> | null;
}

/** Something Ask Tally did. `ids` go to /assistant/undo. */
export interface AskDone { ids: number[]; text: string; undoable: boolean }

/** One turn of the conversation. */
export interface AskReply {
  reply: string | null; say: string | null; lang: 'en' | 'ur'; drafts: Draft[]; choices: Draft[]; done: AskDone[]; cards: AskCard[];
  open: string | null; memo: string | null; heard: string | null; voice: boolean | null; end: boolean;
}
export interface AskMessage {
  text?: string; audio?: string; audio_type?: string; history: ChatTurn[]; waiting: Draft[]; choices: Draft[]; request_id: string; spoken: boolean;
}

export interface AppNotification {
  id: number; kind: 'money' | 'review' | 'limit' | 'friend' | 'due' | string; title: string; body: string | null;
  link: string | null; created_at: string; read_at: string | null;
}
export interface NotifySettings { push_key: string | null; devices: number; kinds: { kind: string; label: string; push: boolean }[] }

export type Period = 'day' | 'week' | 'month';
export interface Label { id: number; name: string; color: string; archived: boolean }
export interface ReportLabel { label_id: number | null; name: string; color: string; amount: string; count: number; previous: string }
export interface Report {
  period: Period; start: string; end: string; title: string; spent: string; money_in: string; net: string; unsorted: string;
  fees: string; count: number; by_label: ReportLabel[]; by_pot: { pot_id: number | null; name: string; amount: string }[];
  top_payees: { name: string; amount: string; count: number }[]; days: { date: string; spent: string }[];
  biggest: { amount: string; payee: string | null; on: string; transaction_id: number } | null;
  loans: Partial<Record<'lent' | 'borrowed' | 'paid_back_to_you' | 'you_paid_back', string>>;
  previous: { title: string; start: string; spent: string; money_in: string }; free_now: string | null;
}
export interface HomeData {
  user: User; summary: Summary; accounts: Account[]; pots: Pot[]; labels: Label[]; to_review: number; unread: number;
  forwarding_status: string; limits: Limit[]; bills: Commitment[]; loans: { owed_to_me: string; i_owe: string };
  assistant: { available: boolean; allowed: boolean };
  week: { title: string; start: string; spent: string; previous: string; by_label: { name: string; color: string; amount: string }[] };
}

/** Review: one payment described in the user's own words, planned by Tally (see backend services/describe.py). */
export interface PlanPart {
  kind: 'spend' | 'income' | 'lent' | 'borrowed' | 'repayment' | 'transfer' | 'other';
  amount: string; pot_id: number | null; label_id: number | null; person: string | null; loan_id: number | null;
  claim: boolean; to_account_id: number | null; text: string;
}
export interface PaymentPlan { transaction_id: number; parts: PlanPart[]; reply: string | null; missing: string[]; heard?: string | null }
