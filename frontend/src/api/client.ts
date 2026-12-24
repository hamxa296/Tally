import type { AppNotification, AskDone, AskMessage, AskReply, HomeData, Label, NotifySettings, Period, Report, PairPreview, ReviewAction, AlertLogRow, ChatTurn, Draft, PaymentPlan, PlanPart,
  Account, Commitment, Forwarding, Limit, Loan, LimitPeriod, Rule, RuleInput, Suggestion, ForwardingFilters, ImportResult, Intent, Pot, Reconciliation, ReviewItem,
  SpendPreview, SpottedBill, Repeat, LoanKind, Summary, Transaction, SplitPartIn, Person, AccountMove, User, PotMove, TransferPending, LoanSummary, RegisteredLoan, LoanDirection, LoanAction,
} from './types';
import { track } from '../lib/net';

// In production the API is served from this same origin under /api (a Vercel rewrite in vercel.json), so
// requests skip the CORS preflight that a separate API domain needs before every authorised call.
const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '')
  || (import.meta.env.PROD ? '/api' : 'http://127.0.0.1:8000');
const TOKEN_KEY = 'tally.token';
/** A read that hasn't answered by now is given up on, so a weak connection shows "Reconnecting" instead of
 * spinning forever. Writes are left to finish: cutting one off could leave the user unsure if it happened. */
const READ_TIMEOUT = 20_000;

/** Is the server there? For the connection status's quiet retries (lib/net.ts). */
export async function ping(): Promise<boolean> {
  const ctl = new AbortController();
  const t = window.setTimeout(() => ctl.abort(), 8000);
  try { const r = await fetch(`${BASE}/health`, { cache: 'no-store', signal: ctl.signal }); return r.ok; }
  catch { return false; } finally { window.clearTimeout(t); }
}

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string, public data?: unknown) {
    super(message);
  }
}

let token: string | null = (() => {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
})();
let onUnauthorized: () => void = () => {};

export const auth = {
  get token() { return token; },
  set(t: string | null) {
    token = t;
    try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch { /* private mode */ }
  },
  onUnauthorized(fn: () => void) { onUnauthorized = fn; },
};

function messageFrom(data: unknown, status: number): { msg: string; code?: string } {
  const d = data as { detail?: unknown; error?: string } | null;
  const detail = d?.detail;
  if (typeof detail === 'string') return { msg: detail, code: d?.error };
  if (Array.isArray(detail) && detail[0]?.msg) return { msg: String(detail[0].msg).replace(/^Value error, /, '') };
  if (detail && typeof detail === 'object') {
    const o = detail as { message?: string; code?: string };
    return { msg: o.message ?? 'Something went wrong', code: o.code };
  }
  return { msg: status >= 500 ? 'Tally could not reach its server. Try again in a moment.' : 'Something went wrong' };
}

async function request<T>(method: string, path: string, body?: unknown, contentType = 'application/json', extra?: Record<string, string>): Promise<T> {
  const headers: Record<string, string> = { ...extra };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = contentType;
  let res: Response;
  const end = track();
  const ctl = method === 'GET' ? new AbortController() : null;
  const timer = ctl ? window.setTimeout(() => ctl.abort(), READ_TIMEOUT) : 0;
  try {
    res = await fetch(BASE + path, {
      method, headers, signal: ctl?.signal,
      body: body === undefined ? undefined : contentType === 'application/json' ? JSON.stringify(body) : (body as BodyInit),
    });
    end(true);
  } catch {
    end(false);
    throw new ApiError(0, 'Cannot reach Tally. Check your connection.');
  } finally {
    window.clearTimeout(timer);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && token) { auth.set(null); onUnauthorized(); }
    const { msg, code } = messageFrom(data, res.status);
    throw new ApiError(res.status, msg, code, data);
  }
  return data as T;
}

export type ExportKind = 'all' | 'transactions' | 'by_label' | 'by_pot' | 'by_month';

/** Spending as CSV (or a zip of the four), both dates included (REQ-REP-07). */
export async function downloadExport(kind: ExportKind, start: string, end: string): Promise<File> {
  const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  let res: Response;
  try {
    res = await fetch(`${BASE}/exports/${kind}?start=${start}&end=${end}`, { headers });
  } catch {
    throw new ApiError(0, 'Cannot reach Tally. Check your connection.');
  }
  if (!res.ok) {
    const { msg } = messageFrom(await res.json().catch(() => null), res.status);
    throw new ApiError(res.status, msg);
  }
  const span = start === end ? start : `${start}_to_${end}`;
  const name = `tally-${kind.replace('_', '-')}-${span}.${kind === 'all' ? 'zip' : 'csv'}`;
  return new File([await res.blob()], name, { type: kind === 'all' ? 'application/zip' : 'text/csv' });
}

const b64url = (s: string) => btoa(String.fromCharCode(...new TextEncoder().encode(s))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

const opId = () => crypto.randomUUID().replace(/-/g, '');

export const api = {
  register: (email: string, password: string, full_name?: string) =>
    request<{ access_token: string }>('POST', '/auth/register', { email, password, full_name: full_name || null }),
  googleConfig: () => request<{ client_id: string | null }>('GET', '/auth/google/config'),
  google: (credential: string) => request<{ access_token: string; created: boolean; password_reset: boolean }>('POST', '/auth/google', { credential }),
  resetRequest: (email: string) => request<{ sent: boolean }>('POST', '/auth/reset/request', { email }),
  resetConfirm: (email: string, code: string, password: string) =>
    request<{ access_token: string }>('POST', '/auth/reset/confirm', { email, code, password }),
  forwardingLog: () => request<AlertLogRow[]>('GET', '/settings/forwarding/log'),
  updateAccount: (id: number, patch: { name?: string; identifier?: string; institution?: string; archived?: boolean }) =>
    request<Account>('PATCH', `/accounts/${id}`, patch),
  login: (email: string, password: string) => request<{ access_token: string }>('POST', '/auth/login', { email, password }),
  me: () => request<User>('GET', '/auth/me'),
  updateMe: (patch: Partial<Pick<User, 'full_name' | 'llm_opt_in' | 'sort_mode' | 'income_day' | 'next_income_on' | 'digests' | 'features' | 'ask_voice' | 'ask_first'>>) => request<User>('PATCH', '/auth/me', patch),
  deleteMe: () => request<void>('DELETE', '/auth/me', { confirm: 'DELETE' }),

  summary: () => request<Summary>('GET', '/summary'),
  accounts: () => request<Account[]>('GET', '/accounts'),
  createAccount: (a: { name: string; kind: string; opening_balance: string; identifier?: string | null; institution?: string | null }) =>
    request<Account>('POST', '/accounts', a),
  pots: () => request<Pot[]>('GET', '/pots'),
  repairPots: () => request<{ reversed: number }>('POST', '/pots/repair'),
  setPotBalances: (pots: { pot_id: number; amount: string }[], confirm_protected = false) =>
    request<{ changed: boolean }>('POST', '/pots/balances', { pots, confirm_protected }),
  createPot: (name: string, isProtected: boolean, account_id: number | null = null) =>
    request<Pot>('POST', '/pots', { name, protected: isProtected, account_id }),
  updatePot: (id: number, patch: { name?: string; protected?: boolean; archived?: boolean; account_id?: number | null }) =>
    request<Pot>('PATCH', `/pots/${id}`, patch),

  reallocate: (from_pot: number, to_pot: number, amount: string, confirm_protected = false) =>
    request('POST', '/reallocations', { from_pot, to_pot, amount, confirm_protected, operation_id: opId() }),
  transfer: (from_account: number, to_account: number, amount: string) =>
    request('POST', '/transfers', { from_account, to_account, amount, operation_id: opId() }),

  transactions: (status?: 'pending' | 'assigned', limit = 200) =>
    request<Transaction[]>('GET', `/transactions?limit=${limit}${status ? `&status=${status}` : ''}`),
  addTransaction: (t: { account_id: number; amount: string; direction: 'debit' | 'credit'; occurred_at: string; counterparty?: string; label_id?: number | null }) =>
    request<{ transaction: Transaction; duplicate: boolean }>('POST', '/transactions', { ...t, operation_id: opId() }),
  assign: (id: number, intent: Intent, pot_id: number | null, account_id?: number, label_id?: number | null) =>
    request<Transaction>('POST', `/transactions/${id}/assign`, { intent, pot_id, account_id, label_id, operation_id: opId() }),
  setLabel: (id: number, label_id: number | null) => request<Transaction>('PUT', `/transactions/${id}/label`, { label_id }),
  labels: (include_archived = false) => request<Label[]>('GET', `/labels${include_archived ? '?include_archived=true' : ''}`),
  createLabel: (name: string, color?: string) => request<Label>('POST', '/labels', { name, color }),
  changeLabel: (id: number, patch: Partial<Pick<Label, 'name' | 'color' | 'archived'>>) => request<Label>('PATCH', `/labels/${id}`, patch),
  report: (period: Period, date?: string) => request<Report>('GET', `/reports?period=${period}${date ? `&date=${date}` : ''}`),
  home: () => request<HomeData>('GET', '/home'),
  reassign: (id: number, intent: Intent, pot_id: number | null) =>
    request<Transaction>('POST', `/transactions/${id}/reassign`, { intent, pot_id, operation_id: opId() }),
  splitTransaction: (id: number, parts: SplitPartIn[]) =>
    request<Transaction>('POST', `/transactions/${id}/split`, { parts, operation_id: opId() }),
  unassign: (id: number) => request<Transaction>('POST', `/transactions/${id}/unassign`),
  discard: (id: number) => request<Transaction>('POST', `/transactions/${id}/discard`),
  restore: (id: number) => request<Transaction>('POST', `/transactions/${id}/restore`),

  suggestions: () => request<Suggestion[]>('GET', '/suggestions'),
  assistantStatus: () => request<{ available: boolean; allowed: boolean; voice?: boolean | null; ask_first?: boolean }>('GET', '/assistant/status'),
  /** One turn with Ask Tally, typed or spoken. The same request_id sent again (weak signal) does nothing twice. */
  ask: (m: AskMessage) => request<AskReply>('POST', '/assistant/ask', m),
  undoAsk: (ids: number[]) => request<{ undone: number[]; text: string; problems: string[] }>('POST', '/assistant/undo', { ids }),
  /** One short piece of a reply in a natural voice. Failing is normal (it has a daily limit): use the phone's voice. */
  async speak(text: string, signal?: AbortSignal): Promise<Blob> {
    const res = await fetch(`${BASE}/assistant/speak`, {
      method: 'POST', signal, body: JSON.stringify({ text }),
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    });
    if (!res.ok) throw new ApiError(res.status, 'No voice');
    return res.blob();
  },
  // Review: describe one payment in your own words; Tally plans pot, label, split and loans for one-tap confirm.
  describePayment: (id: number, text: string, history: ChatTurn[] = [], default_pot_id: number | null = null) =>
    request<PaymentPlan>('POST', `/assistant/describe/${id}`, { text, history, default_pot_id }),
  describeVoice: (id: number, audio: Blob, history: ChatTurn[] = [], default_pot_id: number | null = null) => request<PaymentPlan>(
    'POST', `/assistant/describe/${id}/voice`, audio, audio.type || 'audio/webm', {
      ...(history.length ? { 'X-Ask-History': b64url(JSON.stringify(history)) } : {}),
      ...(default_pot_id ? { 'X-Default-Pot': String(default_pot_id) } : {}),
    }),
  applyPlan: (id: number, parts: PlanPart[], pot_id: number | null, operation_id: string) =>
    request<{ done: string }>('POST', `/assistant/describe/${id}/apply`, { parts, pot_id, operation_id }),
  applyDrafts: (drafts: Draft[], operation_id: string) => request<{ done: string[]; failed: string[]; actions: AskDone[] }>('POST', '/assistant/apply', { drafts, operation_id }),
  notifications: () => request<{ unread: number; items: AppNotification[] }>('GET', '/notifications'),
  unread: () => request<{ unread: number }>('GET', '/notifications/unread'),
  markRead: (ids?: number[]) => request<{ unread: number } | undefined>('POST', '/notifications/read', ids ? { ids } : {}),
  /** The news shown on this screen ("/loans", or "*" for the list) is read; to-dos stay until they're done. */
  markSeen: (seen: string) => request<{ unread: number } | undefined>('POST', '/notifications/read', { seen }),
  notifySettings: () => request<NotifySettings>('GET', '/notifications/settings'),
  setPushOff: (push_off: string[]) => request<NotifySettings>('PATCH', '/notifications/settings', { push_off }),
  pushSubscribe: (sub: { endpoint: string; keys: { p256dh: string; auth: string }; device: string }) => request<{ ok: boolean }>('POST', '/notifications/subscribe', sub),
  pushUnsubscribe: (endpoint: string) => request<void>('POST', '/notifications/unsubscribe', { endpoint }),
  pushTest: () => request<{ ok: boolean }>('POST', '/notifications/test'),
  review: () => request<ReviewItem[]>('GET', '/review'),
  reviewEmail: (id: number) => request<{ text: string }>('GET', `/review/${id}/email`),
  resolveReview: (id: number) => request<void>('POST', `/review/${id}/resolve`),
  importCsv: (text: string) => request<ImportResult>('POST', '/imports/csv', text, 'text/csv'),

  previewSpend: (pot_id: number, amount: string, label_id?: number | null) =>
    request<SpendPreview>('GET', `/preview/spend?pot_id=${pot_id}&amount=${encodeURIComponent(amount)}${label_id ? `&label_id=${label_id}` : ''}`),
  reconcile: (account_id: number, confirmed_balance: string, adjust: boolean) =>
    request<Reconciliation>('POST', '/reconciliations', { account_id, confirmed_balance, adjust }),

  rules: () => request<Rule[]>('GET', '/rules'),
  createRule: (r: RuleInput) => request<Rule>('POST', '/rules', r),
  updateRule: (id: number, patch: Partial<RuleInput>) => request<Rule>('PATCH', `/rules/${id}`, patch),
  deleteRule: (id: number) => request<void>('DELETE', `/rules/${id}`),
  reorderRules: (ids: number[]) => request<Rule[]>('POST', '/rules/reorder', { ids }),
  runRules: () => request<{ sorted: number }>('POST', '/rules/run'),

  limits: () => request<Limit[]>('GET', '/limits'),
  setLimit: (period: LimitPeriod, amount: string, pot_id: number | null, label_id: number | null = null) => request<Limit>('PUT', '/limits', { period, amount, pot_id, label_id }),
  spottedBills: () => request<SpottedBill[]>('GET', '/commitments/spotted'),
  dismissSpotted: (key: string) => request<void>('POST', '/commitments/spotted/dismiss', { key }),
  deleteLimit: (id: number) => request<void>('DELETE', `/limits/${id}`),
  commitments: (include_done = false) => request<Commitment[]>('GET', `/commitments${include_done ? '?include_done=true' : ''}`),
  addCommitment: (c: { name: string; amount: string; due_date: string; pot_id: number | null; repeat?: Repeat | null }) => request<Commitment>('POST', '/commitments', c),
  updateCommitment: (id: number, patch: Partial<Omit<Commitment, 'id'>>) => request<Commitment>('PATCH', `/commitments/${id}`, patch),
  deleteCommitment: (id: number) => request<void>('DELETE', `/commitments/${id}`),

  loansFromTransactions: () => request<Loan[]>('GET', '/loans/from-transactions'),
  loans: () => request<LoanSummary>('GET', '/loans'),
  createLoan: (l: { direction: LoanDirection; person: string; amount: string; started_at?: string; due_at?: string | null; pot_id?: number | null; note?: string | null; kind?: LoanKind }) =>
    request<RegisteredLoan>('POST', '/loans', l),
  updateLoan: (id: number, patch: { person?: string; amount?: string; due_at?: string | null; pot_id?: number | null; note?: string | null }) =>
    request<RegisteredLoan>('PATCH', `/loans/${id}`, patch),
  reviewLoan: (id: number, action: ReviewAction, amount?: string, payment_id?: number) =>
    request<RegisteredLoan | null>('POST', `/loans/${id}/review`, { action, amount, payment_id }),
  invitePerson: (id: number) => request<{ token: string }>('POST', `/people/${id}/invite`),
  unpairPerson: (id: number) => request<Person>('POST', `/people/${id}/unpair`),
  openPair: (token: string) => request<PairPreview>('GET', `/pair/${token}`),
  acceptPair: (token: string, person_id?: number | null) => request<Person>('POST', `/pair/${token}`, { person_id: person_id ?? null }),
  deleteLoan: (id: number) => request<void>('DELETE', `/loans/${id}`),
  sortAsLoan: (txnId: number, l: { action: LoanAction; pot_id: number; loan_id?: number | null; person_id?: number | null; person?: string | null; due_at?: string | null; note?: string | null; kind?: LoanKind; extra?: 'owe_back' | 'keep'; extra_pot_id?: number | null }) =>
    request<{ transaction: Transaction; loan: RegisteredLoan }>('POST', `/transactions/${txnId}/loan`, l),
  adoptLoans: (transaction_ids?: number[], who?: { id: number | null; name: string } | null) =>
    request<{ loans_created: number; repayments_linked: number; left_unlinked: number }>('POST', '/loans/adopt', transaction_ids || who
      ? { transaction_ids: transaction_ids ?? null, person_id: who?.id ?? null, person: who && who.id == null ? who.name : null } : undefined),
  settleOffline: (personId: number, note?: string) => request<{ cleared: number }>('POST', `/people/${personId}/settle-offline`, note ? { note } : undefined),
  notLoans: (personId: number) => request<{ sent_to_review: number }>('POST', `/people/${personId}/not-loans`),
  hideOldLoans: (transaction_ids?: number[]) =>
    request<{ hidden: number }>('POST', '/loans/hide-old', transaction_ids ? { transaction_ids } : undefined),
  people: () => request<Person[]>('GET', '/people'),
  renamePerson: (id: number, name: string) => request<Person>('PATCH', `/people/${id}`, { name }),
  mergePerson: (id: number, intoId: number) => request<Person>('POST', `/people/${id}/merge`, { into_id: intoId }),
  moves: () => request<AccountMove[]>('GET', '/moves'),
  moveDone: (id: number) => request<AccountMove>('POST', `/moves/${id}/done`),
  addLoanPayment: (id: number, p: { amount?: string; paid_at?: string; transaction_id?: number; note?: string }) =>
    request<RegisteredLoan>('POST', `/loans/${id}/payments`, p),
  deleteLoanPayment: (id: number, paymentId: number) => request<RegisteredLoan>('DELETE', `/loans/${id}/payments/${paymentId}`),

  sortAsTransfer: (txnId: number, other_account_id: number | null) => request<Transaction>('POST', `/transactions/${txnId}/transfer`, { other_account_id }),
  transfersUnpaired: () => request<Transaction[]>('GET', '/transfers/unpaired'),
  transfersSuspected: () => request<{ out: Transaction; in: Transaction }[]>('GET', '/transfers/suspected'),
  linkTransfer: (out_id: number, in_id: number) => request<Transaction>('POST', '/transfers/link', { out_id, in_id }),
  transfersNeedingPots: () => request<TransferPending[]>('GET', '/transfers/pending-pots'),
  moveTransferPots: (txnId: number, moves: PotMove[], confirm_protected = false) =>
    request<Transaction>('POST', `/transactions/${txnId}/transfer-pots`, { moves, confirm_protected, operation_id: opId() }),
  undoTransferPots: (txnId: number) => request<Transaction>('DELETE', `/transactions/${txnId}/transfer-pots`),

  forwarding: () => request<Forwarding>('GET', '/settings/forwarding'),
  regenerateForwarding: () => request<Forwarding>('POST', '/settings/forwarding/regenerate'),
  approveForwardingSource: (id: number) => request<Forwarding>('POST', `/settings/forwarding/sources/${id}/approve`),
  blockForwardingSource: (id: number) => request<Forwarding>('POST', `/settings/forwarding/sources/${id}/block`),
  removeForwardingSource: (id: number) => request<Forwarding>('DELETE', `/settings/forwarding/sources/${id}`),
  forwardingFilters: () => request<ForwardingFilters>('GET', '/settings/forwarding-filters'),
};
