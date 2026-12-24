import { expect, test, type Locator, type Page } from '@playwright/test';

/** Synthetic data only. Each test registers a fresh user. */
async function register(page: Page, tour = false, everything = true) {
  // The guided tour opens for every new user; the other flows switch it off.
  if (!tour) await page.addInitScript(() => localStorage.setItem('tally.tour.off', '1'));
  const email = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`;
  await page.goto('/register');
  await page.getByPlaceholder('you@giki.edu.pk').fill(email);
  await page.getByPlaceholder('At least 8 characters').fill('password123');
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByText('Please accept the privacy notice')).toBeVisible();
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: 'Create account' }).click();
  // A few questions first. Most flows want the whole app.
  await expect(page.getByRole('heading', { name: 'What do you want Tally for?' })).toBeVisible();
  if (everything) {
    await page.getByRole('button', { name: 'Start with everything' }).click();
    await expect(page.getByRole('heading', { name: 'Home' })).toBeVisible();
  }
  return email;
}

/** Leave the questions with what is picked. The last one only comes when this API has Ask Tally. */
async function openMyTally(page: Page) {
  if ((await apiAs(page, 'GET', '/assistant/status')).available) {
    await page.getByRole('button', { name: 'Continue' }).click();
    await page.getByRole('radio', { name: /No thanks/ }).click();
  }
  await page.getByRole('button', { name: 'Open my Tally' }).click();
}

/** The menu this screen size shows: the tab bar on a phone, the sidebar on a desktop. */
const menu = (page: Page) => page.getByRole('navigation').filter({ visible: true }).first();

/** Choose an option in a dropdown, or a tile in a group of tiles (Move money uses tiles). */
async function pick(target: Locator, pattern: string | { label: string }) {
  // Tally's own dropdown (components/Select.tsx): open it, then choose the option.
  if (await target.getAttribute('aria-haspopup') === 'listbox') {
    await target.click();
    const name = typeof pattern === 'string' ? new RegExp(pattern) : pattern.label;
    await target.page().getByRole('listbox').getByRole('option', { name, exact: typeof pattern !== 'string' }).first().click();
    return;
  }
  if (typeof pattern !== 'string') throw new Error('label match needs a dropdown');
  if (!(await target.evaluate((el) => el.tagName === 'SELECT'))) {
    await target.getByRole('radio', { name: new RegExp(pattern) }).click();
    return;
  }
  const value = await target.evaluate((el: HTMLSelectElement, src) => [...el.options].find((o) => new RegExp(src).test(o.text))?.value, pattern);
  await target.selectOption(value!);
}

async function setUp(page: Page) {
  await page.getByRole('button', { name: 'Add an account' }).click();
  await page.getByRole('radio', { name: 'Meezan Bank' }).click();
  await page.getByPlaceholder('1234').fill('4321');
  await page.getByLabel('Balance right now (PKR)').fill('20,000');
  await page.getByRole('button', { name: 'Add account' }).click();
  await expect(page.getByText('Account added')).toBeVisible();

  await page.getByRole('button', { name: 'Create a pot' }).click();
  await page.getByPlaceholder('Mess, Transport, Eid…').fill('Mess');
  await page.getByRole('dialog').getByRole('button', { name: 'Create pot' }).click();
  await expect(page.getByText('Pot "Mess" created')).toBeVisible();

  await page.goto('/pots');
  await page.getByRole('button', { name: 'Move money' }).first().click();
  await page.getByRole('dialog').getByPlaceholder('PKR 0').fill('5000');
  await page.getByRole('dialog').getByRole('button', { name: 'Move money' }).click();
  await expect(page.getByText('Money moved')).toBeVisible();
}

test('sign-up, accounts, pots and moving money', async ({ page }) => {
  await register(page);
  await setUp(page);
  await expect(page.getByText('PKR 5,000').first()).toBeVisible();
  await page.goto('/');
  await expect(page.getByText('Free to spend')).toBeVisible();
  await expect(page.getByText('PKR 20,000').first()).toBeVisible();
});

test('a transaction goes through review into a pot, and can be undone', async ({ page }) => {
  await register(page);
  await setUp(page);
  await page.goto('/transactions');
  await page.getByRole('button', { name: 'Add' }).click();
  await page.getByPlaceholder('PKR 0').fill('450');
  await page.getByPlaceholder('Chai and samosa').fill('Ali Store');
  await page.getByRole('dialog').getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByText('Added. Give it a pot in Review.')).toBeVisible();

  await page.goto('/review');
  await page.getByRole('button', { name: 'Mess', exact: true }).click();
  await page.getByRole('button', { name: /^Sort (into|as) / }).click();
  await expect(page.getByText('Sorted into Mess')).toBeVisible();
  await expect(page.getByText('All caught up')).toBeVisible();

  await page.goto('/pots');
  await expect(page.getByText('PKR 4,550').first()).toBeVisible();

  await page.goto('/transactions');
  await page.getByText('Ali Store').filter({ visible: true }).first().click();
  await page.getByRole('button', { name: 'Send back to Review' }).click();
  await expect(page.getByText('Moved back to Review')).toBeVisible();
  await page.goto('/review');
  await expect(page.getByText('Ali Store')).toBeVisible();
});

test('affordability check and balance reconciliation', async ({ page }) => {
  await register(page);
  await setUp(page);
  await page.goto('/afford');
  await page.getByPlaceholder('PKR 0').fill('6000');
  await page.getByRole('button', { name: /^Mess/ }).click();
  await page.getByRole('button', { name: 'Check' }).click();
  await expect(page.getByText('Not from this pot')).toBeVisible();
  await page.getByPlaceholder('PKR 0').fill('3000');
  await page.getByRole('button', { name: 'Check' }).click();
  await expect(page.getByText('Yes, it fits')).toBeVisible();

  await page.goto('/check-balance');
  await page.getByPlaceholder('PKR 0').fill('19850');
  await page.getByRole('button', { name: 'Compare' }).click();
  await expect(page.getByText('PKR 150 less in bank')).toBeVisible();
  await page.getByRole('button', { name: /Record PKR 150 adjustment/ }).click();
  await expect(page.getByText('Recorded PKR 150 adjustment')).toBeVisible();
});

test('protected pots ask before money leaves', async ({ page }) => {
  await register(page);
  await setUp(page);
  await page.goto('/pots');
  await page.getByRole('button', { name: 'New pot' }).first().click();
  await page.getByPlaceholder('Mess, Transport, Eid…').fill('Savings');
  await page.getByRole('checkbox').check();
  await page.getByRole('dialog').getByRole('button', { name: 'Create pot' }).click();
  await expect(page.getByText('Pot "Savings" created')).toBeVisible();

  const d = page.getByRole('dialog');
  await page.getByRole('button', { name: 'Move money' }).first().click();
  await d.getByPlaceholder('PKR 0').fill('1000');
  await pick(d.getByLabel('To'), 'Savings');
  await d.getByRole('button', { name: 'Move money' }).click();
  await expect(page.getByText('Money moved')).toBeVisible();

  await page.getByRole('button', { name: 'Move money' }).first().click();
  await d.getByPlaceholder('PKR 0').fill('500');
  await pick(d.getByLabel('From'), 'Savings');
  await pick(d.getByLabel('To'), 'Not in a pot yet');
  await d.getByRole('button', { name: 'Move money' }).click();
  await expect(d.getByText('Savings is protected')).toBeVisible();
  await d.getByRole('button', { name: 'Yes, move it' }).click();
  await expect(page.getByText('Money moved')).toBeVisible();
});

test('forwarding address, login errors and account deletion', async ({ page }) => {
  const email = await register(page);
  await page.goto('/settings/forwarding');
  await expect(page.getByText(/tallyapp\.inbox\+/)).toBeVisible();
  await expect(page.getByText('OTP and password emails are never kept')).toBeVisible();
  // guided setup: step 1 is current with a link to Gmail's inbox (a cold #settings/fwdandpop link hides the Add button); later steps stay closed until it's their turn
  await expect(page.getByRole('region', { name: /Step 1/ })).toHaveAttribute('aria-current', 'step');
  await expect(page.getByRole('link', { name: 'Open Gmail', exact: true })).toHaveAttribute('href', /#inbox$/);
  await expect(page.getByRole('button', { name: 'Download filter file' })).toHaveCount(0);

  await page.goto('/more');
  await page.getByRole('button', { name: 'Log out' }).click();
  await page.getByPlaceholder('you@giki.edu.pk').fill(email);
  await page.locator('input[type=password]').fill('wrongpassword');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await page.locator('input[type=password]').fill('password123');
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('heading', { name: 'Home' })).toBeVisible();

  await page.goto('/settings');
  await page.getByRole('button', { name: 'Delete my data' }).click();
  await page.getByLabel('Type DELETE to confirm').fill('DELETE');
  await page.getByRole('button', { name: 'Delete everything' }).click();
  await expect(page.getByRole('button', { name: 'Log in' })).toBeVisible();
});

test('save as rule sorts the next transaction automatically', async ({ page }) => {
  await register(page);
  await setUp(page);
  const add = async (amount: string) => {
    await page.goto('/transactions');
    await page.getByRole('button', { name: 'Add' }).click();
    await page.getByPlaceholder('PKR 0').fill(amount);
    await page.getByPlaceholder('Chai and samosa').fill('Daewoo Express');
    await page.getByRole('dialog').getByRole('button', { name: 'Add', exact: true }).click();
    await expect(page.getByRole('status')).toBeVisible();
  };
  await add('1000');
  await page.goto('/review');
  await page.getByRole('button', { name: 'Mess', exact: true }).click();
  await page.getByRole('button', { name: 'Save as rule' }).click();
  await expect(page.getByText(/Rule saved/)).toBeVisible();
  await expect(page.getByText('All caught up')).toBeVisible();

  await add('1200');
  await page.goto('/review');
  await expect(page.getByText('All caught up')).toBeVisible();

  await page.goto('/rules');
  await expect(page.getByText('Money out with “Daewoo Express”')).toBeVisible();
  await expect(page.getByText(/used 2 times/)).toBeVisible();
  await page.getByText('Money out with “Daewoo Express”').click();
  await page.getByRole('button', { name: 'Delete rule' }).click();
  await expect(page.getByText('No rules yet')).toBeVisible();
});

test('review suggests the pot used last time for the same payee', async ({ page }) => {
  await register(page);
  await setUp(page);
  const add = async (amount: string) => {
    await page.goto('/transactions');
    await page.getByRole('button', { name: 'Add' }).click();
    await page.getByPlaceholder('PKR 0').fill(amount);
    await page.getByPlaceholder('Chai and samosa').fill('GIKI Cafe');
    await page.getByRole('dialog').getByRole('button', { name: 'Add', exact: true }).click();
    await expect(page.getByRole('status')).toBeVisible();
  };
  await add('320');
  await page.goto('/review');
  await page.getByRole('button', { name: 'Mess', exact: true }).click();
  await page.getByRole('button', { name: /^Sort (into|as) / }).click();
  await expect(page.getByText('All caught up')).toBeVisible();

  await add('280');
  await page.goto('/review');
  await expect(page.getByText('You put GIKI Cafe in Mess once before.')).toBeVisible();
  await page.getByRole('button', { name: /^Sort (into|as) / }).click();   // pot already chosen by the suggestion
  await expect(page.getByText('Sorted into Mess')).toBeVisible();
});

test('review shows one payment at a time, oldest first, and Skip sends it to the back', async ({ page }) => {
  await register(page);
  await setUp(page); // Mess 5,000
  const [acct] = await apiAs(page, 'GET', '/accounts');
  const at = (h: number) => new Date(Date.now() - h * 3600e3).toISOString();
  for (const [amount, h] of [['200', 3], ['250', 2], ['300', 1]] as const) {
    await apiAs(page, 'POST', '/transactions', { account_id: acct.id, amount, direction: 'debit', occurred_at: at(h), counterparty: 'Chai Dhaba' });
  }
  await page.goto('/review');
  await expect(page.getByRole('article')).toHaveCount(1);
  const first = page.getByRole('article', { name: 'Chai Dhaba PKR 200' });
  await expect(page.getByText('1 of 3')).toBeVisible();
  await first.getByRole('button', { name: 'Mess', exact: true }).click();
  await first.getByRole('button', { name: 'Sort into Mess' }).click();
  await expect(first).toHaveCount(0);

  // the next one comes up with Tally's pick; Skip moves it behind the last one
  const second = page.getByRole('article', { name: 'Chai Dhaba PKR 250' });
  await expect(page.getByText('2 of 3')).toBeVisible();
  await second.getByRole('button', { name: 'Skip' }).click();
  const third = page.getByRole('article', { name: 'Chai Dhaba PKR 300' });
  await expect(third).toBeVisible();
  await expect(third.getByRole('button', { name: 'Skip' })).toBeVisible();
  await third.getByRole('button', { name: 'Sort into Mess' }).click();
  await expect(page.getByText('Sorted into Mess')).toBeVisible();
  // the skipped one is last, and with nothing behind it there is no Skip
  await expect(second).toBeVisible();
  await expect(second.getByRole('button', { name: 'Skip' })).toHaveCount(0);
});

test('bills and limits show up in the afford check and on Home', async ({ page }) => {
  await register(page);
  await setUp(page);
  await page.goto('/plan');
  await page.getByRole('button', { name: 'Upcoming bill' }).click();
  await page.getByPlaceholder('Mess bill, semester fee, phone package…').fill('Mess bill');
  await page.getByLabel('Amount (PKR)').fill('4000');
  await pick(page.getByLabel('Paid from'), 'Mess');
  await page.getByRole('button', { name: 'Add bill' }).click();
  await expect(page.getByText('Bill added')).toBeVisible();
  await expect(page.getByText('Due today')).toBeVisible();

  await page.getByRole('button', { name: /^Mess/ }).filter({ hasText: 'Set limit' }).click();
  await page.getByLabel('Monthly limit (PKR)').fill('1000');
  await page.getByRole('button', { name: 'Save limits' }).click();
  await expect(page.getByText('Limits saved')).toBeVisible();

  await page.goto('/afford');
  await page.getByPlaceholder('PKR 0').fill('900');
  await page.getByRole('button', { name: /^Mess/ }).click();
  await page.getByRole('button', { name: 'Check' }).click();
  await expect(page.getByText('Yes, it fits')).toBeVisible();
  await expect(page.getByText('90% used')).toBeVisible();
  await expect(page.getByText('After those bills: PKR 100 left.')).toBeVisible();

  await page.goto('/transactions');
  await page.getByRole('button', { name: 'Add' }).click();
  await page.getByPlaceholder('PKR 0').fill('1200');
  await page.getByPlaceholder('Chai and samosa').fill('Tuck shop');
  await page.getByRole('dialog').getByRole('button', { name: 'Add', exact: true }).click();
  await page.goto('/review');
  await page.getByRole('button', { name: 'Mess', exact: true }).click();
  await page.getByRole('button', { name: /^Sort (into|as) / }).click();
  await page.goto('/');
  await expect(page.getByText('Over your monthly Mess limit')).toBeVisible();
  await expect(page.getByText('Bills due this week')).toBeVisible();
});

/** Calls the API as the signed-in user (setup only; the behaviour under test is driven through the UI). */
async function apiAs(page: Page, method: string, path: string, body?: unknown) {
  return page.evaluate(async ([m, p, b]) => {
    const base = 'http://127.0.0.1:8000';
    const r = await fetch(base + p, { method: m as string, headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${localStorage.getItem('tally.token')}` }, body: b ? JSON.stringify(b) : undefined });
    return r.json();
  }, [method, path, body] as const);
}

test('a transfer between own accounts asks which pots moved (REQ-CPY-06)', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000
  const accounts = await apiAs(page, 'GET', '/accounts');
  const meezan = accounts[0].id;
  const naya = (await apiAs(page, 'POST', '/accounts', { name: 'NayaPay', kind: 'wallet' })).id;
  const pots = await apiAs(page, 'GET', '/pots');
  const mess = pots.find((p: { name: string }) => p.name === 'Mess').id;
  await apiAs(page, 'PATCH', `/pots/${mess}`, { account_id: meezan });
  await apiAs(page, 'POST', '/pots', { name: 'Food', account_id: naya });
  const when = new Date().toISOString();
  await apiAs(page, 'POST', '/transactions', { account_id: meezan, amount: '2000', direction: 'debit', occurred_at: when, counterparty: 'Me' });
  await apiAs(page, 'POST', '/transactions', { account_id: naya, amount: '2000', direction: 'credit', occurred_at: when, counterparty: 'Me' });

  // Pots page groups pots by the account they are kept in
  await page.goto('/pots');
  await expect(page.getByRole('heading', { name: /Meezan/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /NayaPay/ })).toBeVisible();

  // a transfer needs both sides (REQ-CPY-09): choosing the other account links the money-in already there
  await page.goto('/review');
  const sides = page.getByRole('article', { name: 'Me PKR 2,000' });
  const card = sides.first();
  await card.getByRole('button', { name: 'Own transfer' }).click();
  await expect(card.getByRole('button', { name: 'Choose the other account' })).toBeDisabled();
  await pick(card.getByLabel(/Which account did it (go to|come from)\?/), 'NayaPay|Meezan');
  await card.getByRole('button', { name: 'Record transfer' }).click();
  await expect(sides).toHaveCount(0);
  const transfer = page.getByRole('article', { name: /Transfer PKR 2,000 from Meezan.* to NayaPay/ });
  await expect(transfer).toBeVisible();
  await expect(transfer.getByLabel(/From Meezan/)).toHaveAttribute('data-value', String(mess));
  await transfer.getByRole('button', { name: 'Move pots' }).click();
  await expect(page.getByText(/Moved PKR 2,000: Mess → Food/)).toBeVisible();

  await page.goto('/pots');
  const food = page.locator('.pot-row', { hasText: 'Food' });
  await expect(food.getByText('PKR 2,000')).toBeVisible();
});

test('loans: register what you borrowed and see it owed out of the pot (REQ-LON-04..07)', async ({ page }) => {
  await register(page);
  await setUp(page); // Mess has 5,000
  await page.goto('/loans');
  await page.getByRole('button', { name: 'New loan' }).click();
  const d = page.getByRole('dialog');
  await d.getByLabel('Borrowed from').fill('Ali');
  await d.getByRole('button', { name: 'Add “Ali” as a new person' }).click();
  await d.getByLabel('Amount (PKR)').fill('3000');
  await pick(d.getByLabel(/Money kept in pot/), 'Mess');
  await d.getByRole('button', { name: 'Add loan' }).click();
  await expect(page.getByText('Recorded: you owe Ali PKR 3,000')).toBeVisible();
  await expect(page.getByText('PKR 3,000').first()).toBeVisible();

  await page.goto('/pots');
  const mess = page.locator('.pot-row', { hasText: 'Mess' });
  await expect(mess.getByText('PKR 3,000 owed')).toBeVisible();
  await expect(mess.getByText('PKR 5,000')).toBeVisible();

  await page.goto('/loans');
  await page.getByRole('button', { name: /^Ali/ }).click();                 // the person opens to show their loans
  await page.getByRole('button', { name: /You borrowed PKR 3,000/ }).click();
  await d.getByLabel('Amount', { exact: true }).fill('1000');
  await d.getByRole('button', { name: 'Record repayment' }).click();
  await expect(page.getByText('Repayment recorded')).toBeVisible();
  await expect(page.getByText('PKR 1,000 of PKR 3,000 back')).toBeVisible();
});

test('sorting as a loan asks for details, and the repayment is guessed (REQ-LON-09, REQ-LON-10)', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000
  const [acct] = await apiAs(page, 'GET', '/accounts');
  await apiAs(page, 'POST', '/transactions', { account_id: acct.id, amount: '3300', direction: 'debit', occurred_at: new Date(Date.now() - 3600e3).toISOString(), counterparty: 'Hassan Raza' });

  await page.goto('/review');
  const card = page.getByRole('article', { name: 'Hassan Raza PKR 3,300' });
  await card.getByRole('button', { name: 'Loan', exact: true }).click();
  await expect(card.getByRole('button', { name: 'Add the loan details' })).toBeDisabled();
  await card.getByRole('radio', { name: 'I lent it' }).click();
  await expect(card.getByLabel('Lent to')).toHaveValue('');      // never filled in from the payee
  await card.getByLabel('Lent to').fill('Hassan Raza');
  await card.getByRole('button', { name: 'Add “Hassan Raza” as a new person' }).click();
  await card.getByRole('button', { name: 'Mess', exact: true }).click();
  await card.getByRole('button', { name: 'Record loan' }).click();
  await expect(page.getByText('Loan recorded: Hassan Raza owes you PKR 3,300')).toBeVisible();

  // the same amount coming back from him is guessed as the repayment; the user still confirms
  await apiAs(page, 'POST', '/transactions', { account_id: acct.id, amount: '3300', direction: 'credit', occurred_at: new Date().toISOString(), counterparty: 'HASSAN RAZA' });
  await page.reload();
  const back = page.getByRole('article', { name: 'HASSAN RAZA PKR 3,300' });
  await expect(back.getByText(/owes you Rs 3,300; this pays it off in full/)).toBeVisible();
  await expect(back.getByRole('radio', { name: 'I was paid back' })).toHaveAttribute('aria-checked', 'true');
  await expect(back.getByLabel('Which loan?')).toHaveAttribute('data-value', /\d+/);
  await back.getByRole('button', { name: 'Record loan' }).click();
  await expect(page.getByText(/Repayment recorded/)).toBeVisible();

  await page.goto('/loans');
  await page.getByRole('button', { name: /Settled up/ }).click();   // settled people are folded away
  await expect(page.getByText('All settled')).toBeVisible();
});

test('paying back more than is owed keeps the loan and shows the extra as owed back', async ({ page }) => {
  await register(page);
  await setUp(page);
  const [acct] = await apiAs(page, 'GET', '/accounts');
  await apiAs(page, 'POST', '/loans', { direction: 'lent', person: 'Hassan Raza', amount: '685' });
  await apiAs(page, 'POST', '/transactions', { account_id: acct.id, amount: '700', direction: 'credit', occurred_at: new Date().toISOString(), counterparty: 'HASSAN RAZA SHAIKH' });
  await page.goto('/review');
  const back = page.getByRole('article', { name: 'HASSAN RAZA SHAIKH PKR 700' });
  await expect(back.getByText(/Rs 15 extra/)).toBeVisible();
  await expect(back.getByText(/PKR 15 more than they owe/)).toBeVisible();
  await back.getByRole('button', { name: 'Mess', exact: true }).click();
  await back.getByRole('button', { name: 'Record loan' }).click();
  await expect(page.getByText(/paid it all back/)).toBeVisible();

  await page.goto('/loans');
  const card = page.getByTestId('person-card');
  await expect(card).toHaveCount(1);                                 // one Hassan Raza, the bank's longer name never added
  await expect(card.getByText('−15')).toBeVisible();
  await expect(card.getByText('You owe PKR 15')).toBeAttached();
});

test('the extra on an overpaid repayment can be kept in a pot instead of owed back', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000
  const [acct] = await apiAs(page, 'GET', '/accounts');
  await apiAs(page, 'POST', '/loans', { direction: 'lent', person: 'Hassan Raza', amount: '685' });
  await apiAs(page, 'POST', '/transactions', { account_id: acct.id, amount: '700', direction: 'credit', occurred_at: new Date().toISOString(), counterparty: 'HASSAN RAZA SHAIKH' });
  await page.goto('/review');
  const back = page.getByRole('article', { name: 'HASSAN RAZA SHAIKH PKR 700' });
  await back.getByRole('radio', { name: 'Keep it in a pot' }).click();
  await pick(back.getByLabel(/Put the PKR 15 in/), { label: 'Not in a pot yet' });
  await back.getByRole('button', { name: 'Mess', exact: true }).click();
  await back.getByRole('button', { name: 'Record loan' }).click();
  await expect(page.getByText(/paid it all back/)).toBeVisible();

  await page.goto('/loans');
  await page.getByRole('button', { name: /Settled up/ }).click();   // settled people are folded away
  await expect(page.getByText('All settled')).toBeVisible();          // nothing owed back
  const pots = await apiAs(page, 'GET', '/pots');
  expect(pots.find((p: { name: string }) => p.name === 'Mess').balance).toBe('5685.00');
});

test('a loan paid back in cash can be marked settled without a transaction', async ({ page }) => {
  await register(page);
  await setUp(page);
  await apiAs(page, 'POST', '/loans', { direction: 'lent', person: 'Ali Khan', amount: '2000' });
  await apiAs(page, 'POST', '/loans', { direction: 'borrowed', person: 'Ali Khan', amount: '500' });
  await apiAs(page, 'POST', '/loans', { direction: 'lent', person: 'Sara', amount: '900' });
  const potsBefore = await apiAs(page, 'GET', '/pots');
  await page.goto('/loans');

  // one loan: from its sheet
  const sara = page.getByTestId('person-card').filter({ hasText: 'Sara' });
  await sara.getByRole('button', { name: /Sara/ }).first().click();
  await sara.getByRole('button', { name: 'Record a payment' }).click();
  await page.getByRole('button', { name: 'Settled outside Tally? Mark it settled' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Mark settled' }).click();
  await expect(page.getByText('Marked as settled')).toBeVisible();

  // everything with a person, both ways
  const ali = page.getByTestId('person-card').filter({ hasText: 'Ali Khan' });
  await ali.getByRole('button', { name: /Ali Khan/ }).first().click();
  await ali.getByRole('button', { name: 'Mark all settled' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Mark all settled' }).click();
  await expect(page.getByText('Settled with Ali Khan · 2 loans cleared')).toBeVisible();

  const summary = await apiAs(page, 'GET', '/loans');
  expect(summary.loans.every((l: { settled: boolean }) => l.settled)).toBe(true);
  expect(await apiAs(page, 'GET', '/pots')).toEqual(potsBefore);   // nothing moved in pots
});

test('a transfer with no alert from the other account adds that side (REQ-CPY-09)', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000
  const [meezan] = await apiAs(page, 'GET', '/accounts');
  await apiAs(page, 'POST', '/accounts', { name: 'NayaPay', kind: 'wallet' });
  await apiAs(page, 'POST', '/transactions', { account_id: meezan.id, amount: '3000', direction: 'debit', occurred_at: new Date().toISOString(), counterparty: 'H.ARIF' });
  await page.goto('/review');
  const card = page.getByRole('article', { name: 'H.ARIF PKR 3,000' });
  await card.getByRole('button', { name: 'Own transfer' }).click();
  await pick(card.getByLabel('Which account did it go to?'), 'NayaPay');
  await card.getByRole('button', { name: 'Record transfer' }).click();
  await expect(page.getByText('Transfer recorded with NayaPay')).toBeVisible();
  await page.goto('/accounts');
  await expect(page.getByText('PKR 3,000').first()).toBeVisible();   // NayaPay now holds the money
  await expect(page.getByText('PKR 17,000').first()).toBeVisible();  // and Meezan is down by it
});

test('a new user is shown around every part of the app and can replay the tour (NFR-QUA-08)', async ({ page }) => {
  await register(page, true);
  const tour = page.getByRole('dialog', { name: /^Tour, step/ });
  await expect(tour.getByRole('heading', { name: 'Welcome to Tally' })).toBeVisible();
  await tour.getByRole('button', { name: 'Show me around' }).click();
  const seen = ['Welcome to Tally'];
  for (let n = 0; n < 40; n++) {
    seen.push(await tour.getByRole('heading').textContent() ?? '');
    await expect(tour.locator('.tour-card')).toBeInViewport({ ratio: 1 });
    const next = tour.getByRole('button', { name: 'Next' });
    if (!(await next.count())) break;
    await next.click();
  }
  for (const t of ['Free to spend', 'Review', 'Sorting a transaction', 'Pots', 'Accounts', 'Transactions', 'Loans', 'Bills and limits', 'Rules', 'Spending', 'Email forwarding', 'Settings and privacy', 'That’s everything']) expect(seen).toContain(t);
  await tour.getByRole('button', { name: 'Start using Tally' }).click();
  await expect(tour).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Home' })).toBeVisible();
  await expect(tour).toHaveCount(0);   // shown once
  await page.goto('/settings');
  await page.getByRole('button', { name: 'Replay the tour' }).click();
  await expect(tour.getByRole('heading', { name: 'Welcome to Tally' })).toBeVisible();
  await tour.getByRole('button', { name: 'Skip tour' }).click();
  await expect(tour).toHaveCount(0);
});

test('cash spending takes an amount and one tap on a pot (REQ-LED-13)', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000
  const [bank] = await apiAs(page, 'GET', '/accounts');
  await apiAs(page, 'POST', '/accounts', { name: 'Cash', kind: 'cash', opening_balance: '2000' });
  const fun = await apiAs(page, 'POST', '/pots', { name: 'Fun', account_id: bank.id });
  const fees = await apiAs(page, 'POST', '/pots', { name: 'Fees', protected: true, account_id: bank.id });
  const un = (await apiAs(page, 'GET', '/pots')).find((p: { kind: string }) => p.kind === 'unallocated');
  for (const p of [fun, fees]) await apiAs(page, 'POST', '/reallocations', { from_pot: un.id, to_pot: p.id, amount: '1000' });
  await page.goto('/');
  await page.getByRole('button', { name: /Add cash spending/ }).click();
  const sheet = page.getByRole('dialog', { name: 'Cash spending' });
  await sheet.getByPlaceholder('PKR 0').fill('150');
  await sheet.getByRole('button', { name: /^Fun PKR/ }).click();
  await expect(page.getByText('PKR 150 cash from Fun')).toBeVisible();
  // the sheet stays open for the next one; a protected pot needs a second tap
  await sheet.getByPlaceholder('PKR 0').fill('200');
  await sheet.getByRole('button', { name: /^Fees/ }).click();
  await expect(sheet.getByRole('button', { name: /Tap again to confirm/ })).toBeVisible();
  await sheet.getByRole('button', { name: /Tap again to confirm/ }).click();
  await expect(page.getByText('PKR 200 cash from Fees')).toBeVisible();
  await sheet.getByRole('button', { name: 'Done (2 added)' }).click();
  const txns = await apiAs(page, 'GET', '/transactions?status=assigned');
  expect(txns.map((t: { amount: string; intent: string }) => `${t.amount} ${t.intent}`).sort()).toEqual(['150.00 purchase', '200.00 purchase']);
  const accounts = await apiAs(page, 'GET', '/accounts');
  expect(accounts.find((a: { name: string }) => a.name === 'Cash').balance).toBe('1650.00');
});

test('Home shows what is safe to spend per day until money arrives (REQ-AFF-05); sorting mode is a setting (REQ-SUG-09)', async ({ page }) => {
  await register(page);
  await setUp(page);
  await page.goto('/');
  await page.getByRole('button', { name: /Set when your money arrives/ }).click();
  await pick(page.getByRole('dialog').getByLabel('Day of the month'), { label: '1' });
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
  const daily = page.getByRole('button', { name: 'Daily amount' });
  await expect(daily).toContainText(/PKR [\d,]+ a day/);
  await expect(daily).toContainText(/money comes 1 /);
  // money that isn't monthly: a date wins over payday (REQ-AFF-06)
  await daily.click();
  await page.getByRole('dialog').getByRole('tab', { name: 'On a date' }).click();
  const later = new Date(Date.now() + 40 * 86_400_000).toLocaleDateString('en-CA', { timeZone: 'Asia/Karachi' });
  await page.getByRole('dialog').getByLabel('Next money comes on').fill(later);
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
  await expect(daily).toContainText(/a day for (39|40) days/);

  await page.goto('/settings');
  await expect(page.getByRole('button', { name: 'When your money arrives' })).not.toHaveText('Not set');
  const modes = page.getByRole('region', { name: 'How much Tally decides' });
  await expect(modes.getByRole('radio', { name: /Always ask me/ })).toBeChecked();
  await modes.getByRole('radio', { name: /Sort it for me after a day/ }).click();
  await expect(page.getByText('Saved', { exact: true })).toBeVisible();
  await page.reload();
  await expect(modes.getByRole('radio', { name: /Sort it for me after a day/ })).toBeChecked();
  expect((await apiAs(page, 'GET', '/auth/me')).sort_mode).toBe('auto');
});

test('one payment can be split between pots in Review (REQ-REV-06)', async ({ page }) => {
  await register(page);
  await setUp(page);
  await page.goto('/transactions');
  await page.getByRole('button', { name: 'Add' }).click();
  await page.getByPlaceholder('PKR 0').fill('450');
  await page.getByPlaceholder('Chai and samosa').fill('Ali Store');
  await page.getByRole('dialog').getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByText('Added. Give it a pot in Review.')).toBeVisible();

  await page.goto('/review');
  await page.getByRole('button', { name: /Split it/ }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('tab', { name: 'Into parts' }).click();
  const rows = dialog.getByTestId('split-row');
  await rows.nth(0).getByLabel('Part 1 amount').fill('200');
  await rows.nth(0).getByRole('button', { name: 'Mess', exact: true }).click();
  await expect(dialog.getByText('PKR 250 still to place')).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Save split' })).toBeDisabled();
  await rows.nth(1).getByRole('button', { name: 'Rest' }).click();
  await rows.nth(1).getByRole('button', { name: 'Not in a pot yet', exact: true }).click();
  await expect(dialog.getByText('All of it is placed.')).toBeVisible();
  await dialog.getByRole('button', { name: 'Save split' }).click();
  await expect(page.getByText('Split saved')).toBeVisible();
  await expect(page.getByText('All caught up')).toBeVisible();

  await page.goto('/pots');
  await expect(page.getByText('PKR 4,800').first()).toBeVisible();
  await expect(page.getByText('PKR 14,750').first()).toBeVisible();

  await page.goto('/transactions');
  await expect(page.getByText('Split in 2').filter({ visible: true }).first()).toBeVisible();
  await page.getByText('Ali Store').filter({ visible: true }).first().click();
  await page.getByRole('button', { name: 'Send back to Review' }).click();
  await expect(page.getByText('Moved back to Review')).toBeVisible();
  await page.goto('/pots');
  await expect(page.getByText('PKR 5,000').first()).toBeVisible();
});


test('loans stack under one person with a net figure, and the same name is the same person (REQ-LON-11..13)', async ({ page }) => {
  await register(page);
  await setUp(page);
  const add = async (direction: string, who: string, amount: string, note: string) => {
    await page.goto('/loans');
    await page.getByRole('button', { name: 'New loan' }).click();
    const d = page.getByRole('dialog');
    await d.getByRole('radio', { name: direction }).click();
    await d.getByLabel(/Borrowed from|Lent to/).fill(who);
    await d.getByRole('button', { name: `Add “${who}” as a new person` }).click();
    await d.getByLabel('Amount (PKR)').fill(amount);
    await d.getByLabel(/Note/).fill(note);
    await d.getByRole('button', { name: 'Add loan' }).click();
    await expect(page.getByText(/Recorded:/)).toBeVisible();
  };
  await add('I lent', 'Hassan', '5000', 'burger at Tuck');
  await page.goto('/loans');
  await page.getByRole('button', { name: 'New loan' }).click();
  await page.getByRole('dialog').getByLabel(/Borrowed from|Lent to/).fill('hass');
  await page.getByRole('dialog').getByRole('option', { name: /Hassan/ }).click();   // picked, not retyped
  await page.getByRole('dialog').getByRole('radio', { name: 'I borrowed' }).click();
  await expect(page.getByRole('dialog').getByText('Already on your loans')).toBeVisible();
  await page.getByRole('dialog').getByLabel('Amount (PKR)').fill('1000');
  await page.getByRole('dialog').getByRole('button', { name: 'Add loan' }).click();
  await expect(page.getByText(/Recorded:/)).toBeVisible();

  await page.goto('/loans');
  const cards = page.getByTestId('person-card');
  await expect(cards).toHaveCount(1);                                         // one Hassan, not two
  await expect(cards.first().getByText('Owes you PKR 4,000')).toBeVisible();  // 5,000 lent less 1,000 borrowed
  await cards.first().getByRole('button', { name: /Hassan/ }).first().click();
  await expect(cards.first().getByText(/burger at Tuck/)).toBeVisible();
});

test('money sorted into a pot in another account becomes a move to do (REQ-LED-14, -15, REQ-REV-10)', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000 kept in Meezan (the only account)
  const [meezan] = await apiAs(page, 'GET', '/accounts');
  const naya = await apiAs(page, 'POST', '/accounts', { name: 'NayaPay', kind: 'wallet' });

  // with two accounts a new pot must say where it is kept
  await page.goto('/pots');
  await page.getByRole('button', { name: 'New pot' }).first().click();
  const d = page.getByRole('dialog');
  await d.getByPlaceholder('Mess, Transport, Eid…').fill('Wallet');
  await expect(d.getByRole('button', { name: 'Create pot' })).toBeDisabled();
  await pick(d.getByLabel(/Kept in/), 'NayaPay');
  await d.getByRole('button', { name: 'Create pot' }).click();
  await expect(page.getByText('Pot "Wallet" created')).toBeVisible();

  await apiAs(page, 'POST', '/transactions', { account_id: meezan.id, amount: '1000', direction: 'credit', occurred_at: new Date().toISOString(), counterparty: 'Ali' });
  await page.goto('/review');
  const card = page.getByRole('article', { name: 'Ali PKR 1,000' });
  await expect(card.getByRole('button', { name: 'Reversal' })).toHaveCount(0);   // no original to cancel
  await card.getByRole('button', { name: 'Wallet', exact: true }).click();
  await card.getByRole('button', { name: /^Sort (into|as) / }).click();

  await page.goto('/');
  const moves = page.getByLabel('Money to move');
  await expect(moves.getByText(/PKR 1,000 is still in Meezan Bank but belongs in NayaPay/)).toBeVisible();
  await moves.getByRole('button', { name: /I’ve moved it/ }).click();
  await expect(page.getByText(/Noted: PKR 1,000 moved to NayaPay/)).toBeVisible();
  await expect(page.getByLabel('Money to move')).toHaveCount(0);
  await page.goto('/accounts');
  await expect(page.getByText('PKR 1,000').first()).toBeVisible();            // NayaPay now holds it

  // "Keep in <account> for now" parks money in an account and in no pot
  await apiAs(page, 'POST', '/transactions', { account_id: meezan.id, amount: '700', direction: 'credit', occurred_at: new Date().toISOString(), counterparty: 'Bilal' });
  await page.goto('/review');
  await page.getByRole('article', { name: 'Bilal PKR 700' }).getByRole('button', { name: 'Keep in NayaPay for now' }).click();
  await page.goto('/');
  await expect(page.getByLabel('Money to move').getByText(/PKR 700 is still in Meezan Bank/)).toBeVisible();
  void naya;
});

test('moving pot money cannot go beyond what the pot holds (REQ-LED-16)', async ({ page }) => {
  await register(page);
  await setUp(page); // Mess 5,000
  await page.goto('/pots');
  await page.getByRole('button', { name: 'Move money' }).first().click();
  const d = page.getByRole('dialog');
  await pick(d.getByLabel('From'), 'Mess');
  await pick(d.getByLabel('To'), 'Not in a pot yet');
  await d.getByPlaceholder('PKR 0').fill('9000');
  await expect(d.getByText(/Mess has PKR 5,000/)).toBeVisible();
  await expect(d.getByRole('button', { name: 'Move money' })).toBeDisabled();
});

test('pair once with a friend, then loans and repayments reach them to confirm (REQ-P2P-01..04)', async ({ page, browser }) => {
  await register(page);
  await page.goto('/loans');
  await page.getByRole('button', { name: 'New loan' }).click();
  const d = page.getByRole('dialog');
  await d.getByRole('radio', { name: 'I lent' }).click();
  await d.getByLabel(/Borrowed from|Lent to/).fill('Hassan');
  await d.getByRole('button', { name: 'Add “Hassan” as a new person' }).click();
  await d.getByLabel('Amount (PKR)').fill('5000');
  await d.getByRole('button', { name: 'Add loan' }).click();
  await expect(page.getByText(/Recorded:/)).toBeVisible();
  await page.getByRole('button', { name: /^Hassan/ }).click();
  await page.getByRole('button', { name: 'Manage Hassan' }).click();
  await d.getByRole('button', { name: 'Get link and QR code' }).click();
  const url = await d.getByLabel('Link for them').inputValue();
  expect(url).toContain('/pair/');

  // Hassan opens the link once and links
  const ctx = await browser.newContext();
  const other = await ctx.newPage();
  await register(other);
  await other.goto(new URL(url).pathname);
  await expect(other.getByTestId('pair-title')).toContainText('wants to keep your loans in step');
  await other.getByRole('button', { name: 'Link', exact: true }).click();
  // Hamza's loan is already on his Loans page, to confirm; he says the amount is wrong
  const review = other.getByLabel('To review');
  await expect(review.getByText(/added this loan · you owe them PKR 5,000/)).toBeVisible();
  await review.getByRole('button', { name: 'Wrong amount' }).click();
  await review.getByLabel('Right amount').fill('4000');
  await review.getByRole('button', { name: /Send to/ }).click();
  await expect(other.getByText(/You said PKR 4,000. Waiting for/)).toBeVisible();

  await page.goto('/loans');
  const mine = page.getByLabel('To review');
  await expect(mine.getByText(/says it was PKR 4,000, not PKR 5,000/)).toBeVisible();
  await mine.getByRole('button', { name: 'Accept PKR 4,000' }).click();
  await expect(page.getByLabel('To review')).toHaveCount(0);
  await other.reload();
  await expect(other.getByLabel('To review')).toHaveCount(0);   // agreed on both sides
  await expect(page.getByText('Owes you PKR 4,000')).toBeVisible();
  await expect(page.getByTestId('person-card').getByText('Synced')).toBeVisible();

  // no pairing again: Hassan just records paying 1,000 back, and Hamza is asked to confirm it
  await other.goto('/loans');
  await other.getByTestId('person-card').getByRole('button').first().click();
  await other.getByRole('button', { name: /You borrowed PKR 4,000/ }).click();
  await other.getByRole('dialog').getByLabel('Amount', { exact: true }).fill('1000');
  await other.getByRole('dialog').getByRole('button', { name: 'Record repayment' }).click();
  await expect(other.getByText('Repayment recorded')).toBeVisible();

  await page.reload();
  await expect(page.getByLabel('To review').getByText(/says they paid you back PKR 1,000/)).toBeVisible();
  await page.getByLabel('To review').getByRole('button', { name: 'That’s right' }).click();
  await expect(page.getByLabel('To review')).toHaveCount(0);
  await expect(page.getByText('Owes you PKR 3,000')).toBeVisible();
  await ctx.close();
});

test('paying the overall difference settles up with the person (REQ-LON-14)', async ({ page }) => {
  await register(page);
  await setUp(page);
  const [acct] = await apiAs(page, 'GET', '/accounts');
  await apiAs(page, 'POST', '/loans', { direction: 'borrowed', person: 'Hassan Raza', amount: '170' });
  await apiAs(page, 'POST', '/loans', { direction: 'lent', person: 'Hassan Raza', amount: '70' });
  await apiAs(page, 'POST', '/transactions', { account_id: acct.id, amount: '100', direction: 'debit', occurred_at: new Date().toISOString(), counterparty: 'Hassan Raza Shaikh' });
  await page.goto('/review');
  const card = page.getByRole('article', { name: 'Hassan Raza Shaikh PKR 100' });
  await expect(card.getByText(/You owe Hassan Raza Rs 100 overall. Settles everything/)).toBeVisible();
  await expect(card.getByLabel('Which loan?')).toHaveAttribute('data-value', /^p/);
  await expect(card.getByText(/Clears PKR 170 you owe and the PKR 70 they owe you/)).toBeVisible();
  await card.getByRole('button', { name: 'Mess', exact: true }).click();
  await card.getByRole('button', { name: 'Record loan' }).click();
  await expect(page.getByText('Settled up with Hassan Raza')).toBeVisible();
  await page.goto('/loans');
  await page.getByRole('button', { name: /Settled up/ }).click();   // settled people are folded away
  await expect(page.getByTestId('person-card').getByText('All settled')).toBeVisible();
});

test('a linked friend sees a settle-up as one item with the money that moved (REQ-LON-14, REQ-P2P-03)', async ({ page, browser }) => {
  await register(page);
  await setUp(page);
  const [acct] = await apiAs(page, 'GET', '/accounts');
  const owe = await apiAs(page, 'POST', '/loans', { direction: 'borrowed', person: 'Hassan Raza', amount: '170', note: 'biryani' });
  await apiAs(page, 'POST', '/loans', { direction: 'lent', person: 'Hassan Raza', amount: '70' });
  const { token } = await apiAs(page, 'POST', `/people/${owe.person_id}/invite`);
  const ctx = await browser.newContext();
  const other = await ctx.newPage();
  await register(other);
  await apiAs(other, 'POST', `/pair/${token}`, {});
  for (const l of (await apiAs(other, 'GET', '/loans')).loans) await apiAs(other, 'POST', `/loans/${l.id}/review`, { action: 'confirm' });
  const t = await apiAs(page, 'POST', '/transactions', { account_id: acct.id, amount: '100', direction: 'debit', occurred_at: new Date().toISOString(), counterparty: 'Hassan Raza' });
  const [mess] = (await apiAs(page, 'GET', '/pots')).filter((p: { name: string }) => p.name === 'Mess');
  await apiAs(page, 'POST', `/transactions/${t.transaction.id}/loan`, { action: 'settle', pot_id: mess.id, person_id: owe.person_id });

  await other.goto('/loans');
  const review = other.getByLabel('To review');
  await expect(review.getByTestId('review-item')).toHaveCount(1);
  await expect(review.getByText(/settled up · 2 loans cleared/)).toBeVisible();
  await expect(review.getByText(/paid you PKR 100; the rest was balanced/)).toBeVisible();
  await review.getByRole('button', { name: 'Show loans' }).click();
  await expect(review.getByText(/owed you PKR 170 · biryani · cleared/)).toBeVisible();
  await expect(review.getByText(/You owed .* PKR 70 · cleared/)).toBeVisible();
  await review.getByRole('button', { name: 'That’s right' }).click();
  await expect(other.getByLabel('To review')).toHaveCount(0);
  await ctx.close();
});

test('an empty pot can’t pay for anything (REQ-LED-17)', async ({ page }) => {
  await register(page);
  await setUp(page); // Mess 5,000
  const [acct] = await apiAs(page, 'GET', '/accounts');
  await apiAs(page, 'POST', '/pots', { name: 'Empty', account_id: acct.id });
  await apiAs(page, 'POST', '/transactions', { account_id: acct.id, amount: '140', direction: 'debit', occurred_at: new Date().toISOString(), counterparty: 'Tuck Shop' });
  await page.goto('/review');
  const card = page.getByRole('article', { name: 'Tuck Shop PKR 140' });
  await expect(card.getByRole('button', { name: /^Empty/ })).toBeDisabled();
  await expect(card.getByText(/pots don’t have enough in them/)).toBeVisible();
  await card.getByRole('button', { name: 'Mess', exact: true }).click();
  await card.getByRole('button', { name: /^Sort (into|as) / }).click();
  await expect(page.getByRole('article', { name: 'Tuck Shop PKR 140' })).toHaveCount(0);
});

test('an account can be renamed and its digits fixed; a full one cannot be archived (REQ-LED-18)', async ({ page }) => {
  await register(page);
  await setUp(page);
  await page.goto('/accounts');
  await page.getByRole('button', { name: /options$/ }).first().click();
  const sheet = page.getByRole('dialog');
  await sheet.getByLabel('Name').fill('Meezan current');
  await sheet.getByLabel(/Last digits/).fill('9876');
  await sheet.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('Saved.')).toBeVisible();
  const row = page.getByRole('button', { name: 'Meezan current options' });
  await expect(row).toContainText('..9876');
  await row.click();
  await page.getByRole('dialog').getByRole('button', { name: 'Archive account' }).click();
  await expect(page.getByRole('dialog').getByText(/still holds PKR 20,000/)).toBeVisible();
});

test('forgot password opens from log in and asks for a code (REQ-AUTH-08)', async ({ page }) => {
  await page.goto('/login');
  await page.getByRole('link', { name: 'Forgot password?' }).click();
  await expect(page.getByRole('heading', { name: 'Reset password' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Send code' })).toBeVisible();
});

test('an alert Tally could not read can be read in Review (REQ-ING-15)', async ({ page }) => {
  await register(page);
  await setUp(page);
  const r = await apiAs(page, 'POST', '/imports/email', {
    sender: 'no-reply@meezanbank.com', subject: 'Debit Transaction Alert',
    body: 'Dear Customer, a debit of PKR 1,250.00 was made at a new kind of terminal. Branch: X',
  });
  expect(r.outcome).toBe('review');
  await page.goto('/review');
  await page.getByRole('button', { name: 'Show email' }).click();
  await expect(page.getByLabel('Email text')).toContainText('new kind of terminal');
  await page.getByRole('button', { name: 'Hide email' }).click();
  await expect(page.getByLabel('Email text')).toHaveCount(0);
});

test('Ask Tally shows for a new account and asks to turn AI help on first', async ({ page }) => {
  await register(page);
  await setUp(page);
  test.skip(!(await apiAs(page, 'GET', '/assistant/status')).available, 'Ask Tally is not configured on this API');
  await page.goto('/');
  await page.getByRole('button', { name: 'Ask Tally' }).click();
  await expect(page.getByText('Turn on AI help?')).toBeVisible();
  await page.getByRole('button', { name: 'Not now' }).click();
  expect((await apiAs(page, 'GET', '/assistant/status')).allowed).toBe(false);
  await page.getByRole('button', { name: 'Ask Tally' }).click();
  await page.getByRole('button', { name: 'Turn on AI help' }).click();
  await expect(page.getByLabel('Tell Tally what happened')).toBeVisible();
  expect((await apiAs(page, 'GET', '/assistant/status')).allowed).toBe(true);
});

test('Ask Tally asks for what is missing, then saves it (REQ-AI-01..04)', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000
  await apiAs(page, 'PATCH', '/auth/me', { llm_opt_in: true });
  // Needs the API started with TALLY_GROQ_API_KEY and TALLY_GROQ_BASE_URL pointing at e2e/fake-groq.mjs.
  test.skip(!(await apiAs(page, 'GET', '/assistant/status')).available, 'Ask Tally is not configured on this API');
  await page.goto('/');
  await page.getByRole('button', { name: 'Ask Tally' }).click();
  await page.getByLabel('Tell Tally what happened').fill('lent hassan 500 from meezan');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  const row = page.getByRole('listitem', { name: /Lent PKR 500 to Hassan/ });
  await expect(row).toBeVisible();
  await expect(page.getByText(/Which pot should PKR 500 to Hassan come from/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Answer the questions above' })).toBeDisabled();
  await pick(row.getByLabel('Which pot?'), 'Mess');
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText('Lent PKR 500 to Hassan.')).toBeVisible();
  await page.goto('/loans');
  await expect(page.getByText('Hassan').first()).toBeVisible();
});

test('Ask Tally does what you clearly ask for, and undoes it (REQ-AI-14, -15)', async ({ page }) => {
  await register(page);
  await setUp(page);
  await apiAs(page, 'PATCH', '/auth/me', { llm_opt_in: true });
  test.skip(!(await apiAs(page, 'GET', '/assistant/status')).available, 'Ask Tally is not configured on this API');
  const chai = async () => (await apiAs(page, 'GET', '/transactions')).find((t: { counterparty: string }) => t.counterparty === 'Chai');
  await page.goto('/');
  await page.getByRole('button', { name: 'Ask Tally' }).click();
  const box = page.getByLabel('Tell Tally what happened');
  await box.fill('spent 350 on chai from meezan, mess');
  await box.press('Enter');
  await expect(page.getByText('Spent PKR 350 on Chai from Mess. Mess has PKR 4,650 left.')).toBeVisible();
  await expect(box).toBeFocused();   // the screens behind reload, and the keyboard stays up
  await box.fill('put my last payment back in review');
  await box.press('Enter');
  await expect(page.getByText('Sent PKR 350 to Chai back to Review.')).toBeVisible();
  expect((await chai()).status).toBe('pending');
  await page.getByRole('button', { name: 'Undo' }).last().click();
  await expect(page.getByText('Undone', { exact: true })).toBeVisible();
  expect((await chai()).status).toBe('assigned');
  // Two things in one breath, then "undo that" in words takes back both.
  await box.fill('make a trip pot and move 1000 from mess into it');
  await box.press('Enter');
  await expect(page.getByText('Made a Trip pot. Moved PKR 1,000 from Mess to Trip.')).toBeVisible();
  await box.fill('undo that');
  await box.press('Enter');
  await expect(page.getByText('Undone: 2 changes.')).toBeVisible();
  const mess = (await apiAs(page, 'GET', '/pots')).find((p: { name: string }) => p.name === 'Mess');
  expect(mess.balance).toBe('4650.00');
  // Closing the chat to look at something keeps it.
  await page.getByRole('button', { name: 'Close' }).click();
  await page.getByRole('button', { name: 'Ask Tally' }).click();
  await expect(page.getByText('Undone: 2 changes.')).toBeVisible();
  await page.getByRole('button', { name: 'New chat' }).click();
  await expect(page.getByText('Undone: 2 changes.')).toHaveCount(0);
  await box.fill('open my pots');
  await box.press('Enter');
  await expect(page).toHaveURL(/\/pots$/);
});

test('Ask Tally asks which one, and checks before something it cannot undo (REQ-AI-16)', async ({ page }) => {
  await register(page);
  await setUp(page);
  await apiAs(page, 'PATCH', '/auth/me', { llm_opt_in: true });
  test.skip(!(await apiAs(page, 'GET', '/assistant/status')).available, 'Ask Tally is not configured on this API');
  const acct = (await apiAs(page, 'GET', '/accounts'))[0].id;
  const mess = (await apiAs(page, 'GET', '/pots')).find((p: { name: string }) => p.name === 'Mess').id;
  for (const amount of ['200', '300']) {
    const t = await apiAs(page, 'POST', '/transactions', { account_id: acct, amount, direction: 'debit', occurred_at: new Date().toISOString(), counterparty: 'Careem' });
    await apiAs(page, 'POST', `/transactions/${t.id ?? t.transaction.id}/assign`, { intent: 'purchase', pot_id: mess });
  }
  await apiAs(page, 'POST', '/loans', { direction: 'lent', person: 'Hassan', amount: '500', started_at: new Date().toISOString() });
  await page.goto('/');
  await page.getByRole('button', { name: 'Ask Tally' }).click();
  const box = page.getByLabel('Tell Tally what happened');
  await box.fill('put the careem one back');
  await box.press('Enter');
  await expect(page.getByText('Which one do you mean?')).toBeVisible();
  await page.getByRole('list', { name: 'Which one?' }).getByRole('button', { name: /PKR 200 to Careem/ }).click();
  await expect(page.getByText('Sent PKR 200 to Careem back to Review.')).toBeVisible();
  await box.fill('delete the loan with hassan');
  await box.press('Enter');
  await expect(page.getByText(/I can't put a deleted loan back/)).toBeVisible();
  await page.getByRole('button', { name: 'Leave it' }).click();
  await box.fill('delete the loan with hassan');
  await box.press('Enter');
  await page.getByRole('button', { name: 'Yes, do it' }).click();
  await expect(page.getByText('Deleted the loan with Hassan.')).toBeVisible();
});

test.describe('voice', () => {
  test.use({ permissions: ['microphone'] });
  test('talking to Tally: it hears, answers, and talks back once allowed (REQ-AI-07, -17, -18)', async ({ page, browserName }) => {
    test.skip(browserName !== 'chromium', 'fake microphone is a Chromium flag');
    await register(page);
    await setUp(page);
    await apiAs(page, 'PATCH', '/auth/me', { llm_opt_in: true });
    test.skip(!(await apiAs(page, 'GET', '/assistant/status')).available, 'Ask Tally is not configured on this API');
    await page.goto('/');
    await page.getByRole('button', { name: 'Ask Tally' }).click();
    await page.getByRole('button', { name: 'Talk' }).click();
    await expect(page.getByText('Listening', { exact: true })).toBeVisible();
    await page.waitForTimeout(1200);
    await page.getByRole('button', { name: 'Stop recording' }).click();
    await expect(page.getByText('lent hassan 500 from meezan')).toBeVisible();   // what Tally heard
    await expect(page.getByRole('listitem', { name: /Lent PKR 500 to Hassan/ })).toBeVisible();
    // Nothing is said out loud until they agree to it.
    const spoken = page.waitForRequest((r) => r.url().endsWith('/assistant/speak'));
    await page.getByRole('group', { name: 'Spoken replies' }).getByRole('button', { name: 'Yes' }).click();
    await spoken;
    expect((await apiAs(page, 'GET', '/auth/me')).ask_voice).toBe(true);
    await expect(page.getByText('Listening', { exact: true })).toBeVisible({ timeout: 15_000 });   // and it listens again by itself
    await page.getByRole('button', { name: 'Type instead' }).click();
    await expect(page.getByLabel('Tell Tally what happened')).toBeVisible();
  });
});

test('the bell shows what happened and takes you there (REQ-NOT-01..02)', async ({ page }) => {
  await register(page);
  await setUp(page);
  // An alert Tally can't read becomes a review item and a notification.
  await apiAs(page, 'POST', '/imports/email', {
    sender: 'no-reply@meezanbank.com', subject: 'Debit Transaction Alert',
    body: 'Dear Customer, a debit of PKR 1,250.00 was made at a new kind of terminal. Branch: X',
  });
  await page.goto('/');
  const bell = page.getByRole('link', { name: /Notifications,? 1 unread/ }).first();
  await expect(bell).toBeVisible();
  await bell.click();
  await expect(page.getByRole('heading', { name: 'Notifications' })).toBeVisible();
  await page.getByRole('button', { name: /A bank alert needs a look/ }).click();
  await expect(page).toHaveURL(/\/review$/);
  await expect(page.getByRole('link', { name: 'Notifications', exact: true }).first()).toBeVisible(); // nothing unread
  // News is read once the list has been seen: there is nothing to mark by hand.
  await apiAs(page, 'POST', '/notifications/test');
  await page.goto('/');
  await expect(page.getByRole('link', { name: /Notifications,? 1 unread/ }).first()).toBeVisible();
  await page.goto('/notifications');
  await expect(page.getByRole('button', { name: /Notifications are on/ })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Mark all read' })).toHaveCount(0);
  await page.goto('/');
  await expect(page.getByRole('link', { name: 'Notifications', exact: true }).first()).toBeVisible();
});

test('a to-do notification clears itself once it is done', async ({ page }) => {
  await register(page);
  await setUp(page);
  await apiAs(page, 'POST', '/imports/email', {
    sender: 'no-reply@meezanbank.com', subject: 'Debit Transaction Alert',
    body: 'Dear Customer, a debit of PKR 1,250.00 was made at a new kind of terminal. Branch: X',
  });
  await page.goto('/');
  await expect(page.getByRole('link', { name: /Notifications,? 1 unread/ }).first()).toBeVisible();
  // Dealt with (as the Review screen does): resolving the item is all it takes.
  const items: { id: number }[] = await apiAs(page, 'GET', '/review');
  expect(items.length).toBeGreaterThan(0);
  await page.evaluate(async (ids) => {
    for (const id of ids) await fetch(`http://127.0.0.1:8000/review/${id}/resolve`, { method: 'POST', headers: { Authorization: `Bearer ${localStorage.getItem('tally.token')}` } });
  }, items.map((i) => i.id));
  await page.goto('/pots');
  await expect(page.getByRole('link', { name: 'Notifications', exact: true }).first()).toBeVisible();
});

test('Tally can be installed: manifest, icons and service worker are served (REQ-PWA-01..02)', async ({ page, request }) => {
  await page.goto('/login');
  const href = await page.locator('link[rel="manifest"]').getAttribute('href');
  const m = await (await request.get(href!)).json();
  expect(m).toMatchObject({ name: 'Tally', display: 'standalone', start_url: '/?source=app' });
  for (const icon of m.icons) expect((await request.get(icon.src)).status()).toBe(200);
  expect(m.icons.some((i: { purpose: string }) => i.purpose === 'maskable')).toBe(true);
  expect(await (await request.get('/sw.js')).text()).toContain("addEventListener('push'");
  expect(await page.locator('link[rel="apple-touch-icon"]').getAttribute('href')).toBe('/icons/apple-touch-icon.png');
});

test('labels and the spending review: what money went on, by week (REQ-LBL-01..04, REQ-REP-01..04)', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000
  const acct = (await apiAs(page, 'GET', '/accounts'))[0].id;
  const mess = (await apiAs(page, 'GET', '/pots')).find((p: { name: string }) => p.name === 'Mess').id;
  const t = (await apiAs(page, 'POST', '/transactions', { account_id: acct, amount: '450', direction: 'debit', occurred_at: new Date().toISOString(), counterparty: 'Foodpanda' })).transaction;
  await apiAs(page, 'POST', `/transactions/${t.id}/assign`, { intent: 'purchase', pot_id: mess });
  // Home: this week at a glance; the afford and balance shortcuts are gone from Home
  await page.goto('/');
  const week = page.getByRole('link', { name: 'Spending this week' });
  await expect(week).toContainText('PKR 450');
  await expect(week).toContainText('Food');
  await expect(page.getByRole('link', { name: 'Can I afford it?' })).toHaveCount(0);
  await week.click();
  await expect(page.getByRole('heading', { name: 'Spending' })).toBeVisible();
  const byLabel = page.getByLabel('By label');
  await expect(byLabel).toContainText('Food');
  await expect(byLabel).toContainText('PKR 450');
  // relabel it in Transactions; the review follows
  await page.goto('/transactions');
  await page.locator('text=Foodpanda >> visible=true').first().click();
  await page.getByRole('dialog').getByRole('group', { name: 'What was it for?' }).getByRole('button', { name: 'Laundry' }).click();
  await expect(page.getByText(/Label saved/)).toBeVisible();
  await page.goto('/summaries?period=month');
  await expect(page.getByLabel('By label')).toContainText('Laundry');
  // reviews as notifications: weekly and monthly are on by default
  await expect(page.getByRole('button', { name: 'Sunday evening' })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: 'Every evening' }).click();
  await expect(page.getByRole('button', { name: 'Every evening' })).toHaveAttribute('aria-pressed', 'true');
  expect((await apiAs(page, 'GET', '/auth/me')).digests).toEqual(['day', 'week', 'month']);
  // check balance now lives with accounts
  await page.goto('/accounts');
  await page.getByRole('link', { name: 'Check balance' }).click();
  await expect(page.getByRole('heading', { name: 'Check balance' })).toBeVisible();
});

test('a new label is made once and offered everywhere (REQ-LBL-02, -04)', async ({ page }) => {
  await register(page);
  await page.goto('/settings');
  const labels = page.getByLabel('Labels', { exact: true });
  await labels.getByLabel('New label').fill('Gym');
  await labels.getByRole('button', { name: 'Add' }).click();
  await expect(labels.getByRole('button', { name: 'Rename Gym' })).toBeVisible();
  await labels.getByRole('button', { name: 'Rename Fun' }).click();
  await labels.getByLabel('New name for Fun').fill('Going out');
  await labels.getByRole('button', { name: 'Save' }).click();
  await expect(labels.getByRole('button', { name: 'Rename Going out' })).toBeVisible();
  const names = (await apiAs(page, 'GET', '/labels')).map((l: { name: string }) => l.name);
  expect(names).toContain('Gym');
  expect(names).toContain('Going out');
});

test('Ask Tally answers how money was spent and lists the last transactions (REQ-AI-11, -12)', async ({ page }) => {
  await register(page);
  await setUp(page);
  await apiAs(page, 'PATCH', '/auth/me', { llm_opt_in: true });
  test.skip(!(await apiAs(page, 'GET', '/assistant/status')).available, 'Ask Tally is not configured on this API');
  const acct = (await apiAs(page, 'GET', '/accounts'))[0].id;
  for (const who of ['Foodpanda', 'Careem']) {
    await apiAs(page, 'POST', '/transactions', { account_id: acct, amount: '200', direction: 'debit', occurred_at: new Date().toISOString(), counterparty: who });
  }
  await page.goto('/');
  await page.getByRole('button', { name: 'Ask Tally' }).click();
  const box = page.getByLabel('Tell Tally what happened');
  await box.fill('how did i spend this week');
  await box.press('Enter');
  await expect(page.getByText(/You spent PKR 400 this week/)).toBeVisible();
  await expect(page.getByText(/Food: PKR 200 \(50%\)/)).toBeVisible();
  await box.fill('last 2 transactions');
  await box.press('Enter');
  await expect(page.getByText(/Your last 2:/)).toBeVisible();
});

test('spending exports as CSV for the period on screen or any dates (REQ-REP-07)', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000
  const acct = (await apiAs(page, 'GET', '/accounts'))[0].id;
  const mess = (await apiAs(page, 'GET', '/pots')).find((p: { name: string }) => p.name === 'Mess').id;
  const t = (await apiAs(page, 'POST', '/transactions', { account_id: acct, amount: '450', direction: 'debit', occurred_at: new Date().toISOString(), counterparty: 'Foodpanda' })).transaction;
  await apiAs(page, 'POST', `/transactions/${t.id}/assign`, { intent: 'purchase', pot_id: mess });
  await page.goto('/summaries?period=month');
  await page.getByRole('button', { name: 'Export' }).click();
  const sheet = page.getByRole('dialog', { name: 'Export spending' });
  await sheet.getByRole('radio', { name: 'Payments' }).click();
  const got = page.waitForEvent('download');
  await sheet.getByRole('button', { name: 'Download' }).click();
  const share = sheet.getByRole('button', { name: /Save or share/ });
  if (await share.isVisible({ timeout: 1500 }).catch(() => false)) await share.click();   // phones go through the share sheet
  const file = await got;
  expect(file.suggestedFilename()).toMatch(/^tally-transactions-\d{4}-\d\d-01_to_\d{4}-\d\d-\d\d\.csv$/);
  const text = (await import('fs')).readFileSync(await file.path() as string, 'utf8');
  expect(text).toContain('date,time,direction,amount_pkr');
  expect(text).toMatch(/out,450\.00,-450\.00,0\.00,Meezan Bank,Foodpanda,Food,Mess,spending,spent/);
  // picking dates with nothing in them gives just the header
  await page.getByRole('button', { name: 'Export' }).click();
  await sheet.getByRole('radio', { name: 'By month' }).click();
  await sheet.getByRole('radio', { name: 'Pick dates' }).click();
  await sheet.getByLabel('From').fill('2024-01-01');
  await sheet.getByLabel('To').fill('2024-01-31');
  const got2 = page.waitForEvent('download');
  await sheet.getByRole('button', { name: 'Download' }).click();
  if (await share.isVisible({ timeout: 1500 }).catch(() => false)) await share.click();
  const text2 = (await import('fs')).readFileSync(await (await got2).path() as string, 'utf8');
  expect(text2.trim()).toBe('month,spent_pkr,came_in_pkr,saved_pkr,fees_pkr,payments,not_sorted_pkr');
});

test('from the second interviews: split with friends, claims, label limits, repeating bills, only ask when unsure (REQ-REV-12, REQ-LON-15, -16, REQ-PRT-06, -07, REQ-RCP-01, REQ-SUG-10)', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000
  const acct = (await apiAs(page, 'GET', '/accounts'))[0].id;
  const add = async (amount: string, who: string) => (await apiAs(page, 'POST', '/transactions', { account_id: acct, amount, direction: 'debit', occurred_at: new Date().toISOString(), counterparty: who })).transaction;
  // a dinner bill split three ways
  await add('3000', 'Savour Foods');
  await page.goto('/review');
  await page.getByRole('button', { name: /Split it/ }).click();
  const dialog = page.getByRole('dialog');
  for (const f of ['Ali', 'Sara']) {
    await dialog.getByLabel("Friend's name").fill(f);
    await dialog.getByRole('button', { name: 'Add', exact: true }).click();
  }
  await expect(dialog.getByLabel('Who pays what')).toContainText('PKR 1,000');
  await dialog.getByRole('button', { name: /^Mess/ }).click();
  await dialog.getByRole('button', { name: 'Split equally' }).click();
  await expect(page.getByText('2 friends each owe you PKR 1,000')).toBeVisible();
  await page.goto('/loans');
  await page.getByTestId('person-card').filter({ hasText: 'Ali' }).getByRole('button').first().click();
  await page.getByRole('button', { name: 'Ask Ali to pay' }).click();
  await expect(page.getByText(/Message copied|you owe me PKR 1,000/).first()).toBeVisible();
  // paid for the society: a claim, not spending
  await add('800', 'Print Shop');
  await page.goto('/review');
  await page.getByRole('button', { name: 'Loan', exact: true }).click();
  await page.getByRole('radio', { name: 'Paid for a society or group' }).click();
  await page.getByLabel('Who pays you back').fill('Tech Society');
  await page.getByRole('button', { name: 'Add “Tech Society” as a new person' }).click();
  await page.getByRole('button', { name: 'Mess', exact: true }).first().click();
  await page.getByRole('button', { name: 'Record loan' }).click();
  await expect(page.getByText('To claim back from Tech Society: PKR 800')).toBeVisible();
  // a weekly limit on Food, and a bill that repeats
  await page.goto('/plan');
  await pick(page.getByLabel('Limit a label'), { label: 'Food' });
  await page.getByRole('dialog').getByLabel('Weekly limit (PKR)').fill('2000');
  await page.getByRole('dialog').getByRole('button', { name: 'Save limits' }).click();
  await expect(page.getByLabel('Label limits')).toContainText('Food');
  await page.getByRole('button', { name: 'Upcoming bill' }).click();
  await page.getByRole('dialog').getByLabel('What is it?').fill('Netflix');
  await page.getByRole('dialog').getByLabel('Amount (PKR)').fill('1100');
  await pick(page.getByRole('dialog').getByLabel('Repeats'), 'month|Month');
  await page.getByRole('dialog').getByRole('button', { name: 'Add bill' }).click();
  await page.getByRole('button', { name: 'Mark Netflix paid' }).click();
  await expect(page.getByText('Netflix paid. Next one added.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Mark Netflix paid' })).toHaveCount(1);
  // sorting: only ask when unsure
  await page.goto('/settings');
  await page.getByRole('region', { name: 'How much Tally decides' }).getByRole('radio', { name: /Only ask when unsure/ }).click();
  await expect(page.getByText('Saved', { exact: true })).toBeVisible();
  expect((await apiAs(page, 'GET', '/auth/me')).sort_mode).toBe('unsure');
});

test('in Review, saying what a payment was sorts it, split and loan included, in one tap', async ({ page }) => {
  await register(page);
  await setUp(page); // Meezan 20,000; Mess 5,000
  await apiAs(page, 'PATCH', '/auth/me', { llm_opt_in: true });
  test.skip(!(await apiAs(page, 'GET', '/assistant/status')).available, 'Ask Tally is not configured on this API');
  const accounts = await apiAs(page, 'GET', '/accounts');
  await apiAs(page, 'POST', '/transactions', { account_id: accounts[0].id, amount: '2000', direction: 'debit',
    occurred_at: new Date().toISOString(), counterparty: 'Cheezious' });
  await page.goto('/review');
  await page.getByLabel('Tell Tally what this payment was').fill('lunch with ali, split 50/50, he owes me, food');
  await page.getByRole('button', { name: 'Send' }).click();
  const plan = page.getByRole('region', { name: "Tally's plan for this payment" });
  await expect(plan.getByText(/PKR 1,000 spending from Mess · Food/)).toBeVisible();
  await expect(plan.getByText(/PKR 1,000 lent to Ali/)).toBeVisible();
  await plan.getByRole('button', { name: 'Confirm' }).click();
  await expect(page.getByText(/Split into/)).toBeVisible();
  await page.goto('/loans');
  await expect(page.getByText('Ali').first()).toBeVisible();
});

test('someone who only wants loans gets only loans, and can add the rest later', async ({ page }) => {
  await register(page, false, false);
  await expect(page.getByRole('button', { name: /^(Continue|Open my Tally)$/ })).toBeDisabled();   // at least one thing
  await page.getByRole('checkbox', { name: /Loans with friends/ }).click();
  await openMyTally(page);

  // Loans is the front page, and nothing about accounts, pots or the bank is on the menu
  await expect(page).toHaveURL(/\/loans$/);
  await expect(menu(page).getByRole('link', { name: 'Loans' })).toBeVisible();
  for (const gone of ['Home', 'Review', 'Pots', 'Payments', 'Accounts']) await expect(menu(page).getByRole('link', { name: gone })).toHaveCount(0);

  // a loan needs no account and no pot
  await page.getByRole('button', { name: 'New loan' }).click();
  const d = page.getByRole('dialog');
  await d.getByRole('radio', { name: 'I lent' }).click();
  await expect(d.getByText(/pot/i)).toHaveCount(0);
  await d.getByLabel('Lent to').fill('Ali');
  await d.getByRole('button', { name: 'Add “Ali” as a new person' }).click();
  await d.getByLabel('Amount (PKR)').fill('1500');
  await d.getByRole('button', { name: 'Add loan' }).click();
  await expect(page.getByText('Recorded: Ali owes you PKR 1,500')).toBeVisible();
  await page.getByRole('button', { name: /^Ali/ }).click();
  await page.getByRole('button', { name: /You lent PKR 1,500/ }).click();
  await d.getByLabel('Amount', { exact: true }).fill('500');
  await d.getByRole('button', { name: 'Record repayment' }).click();
  await expect(page.getByText('Repayment recorded')).toBeVisible();

  // the questions don't come back, and an old link to a hidden screen says so
  await page.goto('/welcome');
  await expect(page).toHaveURL(/\/loans$/);
  await page.goto('/pots');
  await expect(page.getByRole('heading', { name: 'Pots are off' })).toBeVisible();

  // turning things on in Your Tally brings them back
  await page.goto('/settings/yours');
  await page.getByRole('switch', { name: 'My own money' }).click();
  await expect(menu(page).getByRole('link', { name: 'Home' })).toBeVisible();
  await expect(menu(page).getByRole('link', { name: 'Pots' })).toHaveCount(0);
  await page.getByRole('switch', { name: 'Pots' }).click();
  await expect(menu(page).getByRole('link', { name: 'Pots' })).toBeVisible();
});

test('hiding a part keeps what was in it, and Undo brings it straight back', async ({ page }) => {
  await register(page);
  await setUp(page);
  await page.goto('/settings/yours');
  await page.getByRole('switch', { name: 'Pots' }).click();
  await expect(menu(page).getByRole('link', { name: 'Pots' })).toHaveCount(0);
  await expect(menu(page).getByRole('link', { name: 'Payments' })).toBeVisible();
  await page.getByRole('button', { name: 'Undo' }).click();
  await expect(menu(page).getByRole('link', { name: 'Pots' })).toBeVisible();

  // without pots, a payment is recorded in one go and needs no pot
  await page.getByRole('switch', { name: 'Pots' }).click();
  await page.goto('/');
  await page.getByRole('button', { name: 'Add a payment' }).click();
  const d = page.getByRole('dialog');
  await expect(d.getByText(/pot/i)).toHaveCount(0);
  await d.getByLabel(/^Amount/).fill('300');
  await d.getByLabel('Paid to').fill('Tuck Shop');
  await d.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(d).toHaveCount(0);
  await expect(page.getByText('19,700').first()).toBeVisible();
  await expect(page.getByRole('link', { name: /Tuck Shop/ })).toBeVisible();

  // the pot and its money are still there
  await page.goto('/settings/yours');
  await page.getByRole('switch', { name: 'Pots' }).click();
  await menu(page).getByRole('link', { name: 'Pots' }).click();
  await expect(page.getByRole('button', { name: 'Mess options' })).toContainText('5,000');
});

test('a friend who joins from a loan link starts with loans picked and lands on the link', async ({ page, browser }) => {
  await register(page);
  await apiAs(page, 'POST', '/loans', { direction: 'lent', person: 'Sara', amount: '900' });
  await page.goto('/loans');
  await page.getByRole('button', { name: /^Sara/ }).click();
  await page.getByRole('button', { name: 'Manage Sara' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Get link and QR code' }).click();
  const link = new URL(await page.getByRole('dialog').getByLabel('Link for them').inputValue()).pathname;

  const ctx = await browser.newContext();
  const sara = await ctx.newPage();
  await sara.goto(link);
  await expect(sara).toHaveURL(/\/(login|register)/);
  await register(sara, false, false);
  await expect(sara.getByRole('checkbox', { name: /Loans with friends/ })).toBeChecked();
  await openMyTally(sara);
  await expect(sara.getByTestId('pair-title')).toContainText('wants to keep your loans in step');
  await sara.getByRole('button', { name: 'Link', exact: true }).click();
  await expect(sara.getByLabel('To review').getByText(/you owe them PKR 900/)).toBeVisible();
  await ctx.close();
});
