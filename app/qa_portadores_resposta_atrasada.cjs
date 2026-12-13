const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const path = require('node:path');
const readline = require('node:readline');
const { chromium } = require('playwright');

async function main() {
  const fixture = spawn(process.env.TERAKRON_QA_PYTHON, [
    '-B', path.join(__dirname, 'qa_beta_browser_10045.py'), '--emitir-convite-ficticio','--local-layout-qa',
  ], { stdio: ['pipe', 'pipe', 'inherit'] });
  const output = readline.createInterface({ input: fixture.stdout });
  let browser;
  try {
    const [line] = await Promise.race([
      once(output, 'line'), once(fixture, 'exit').then(code => { throw Error('Fixture encerrada ' + code); }),
    ]);
    const { qa_url: url, user, password } = JSON.parse(line);
    browser = await chromium.launch({ channel: 'msedge' });
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.setDefaultTimeout(12000);
    await page.goto(new URL('/entrar',url).href);
    await page.locator('#alias').fill(user);
    await page.locator('#password').fill(password);
    await page.locator('#access-submit').click();
    await page.locator('#workspace').waitFor();
    const newsClose=page.getByRole('button',{name:'Fechar novidades'});
    if(await newsClose.isVisible())await newsClose.click();
    const [first, second, bankId] = await page.evaluate(async () => {
      const post = (route, data) => api('/api/workspaces/' + workspace + '/' + route,
        { request_key: crypto.randomUUID(), ...data });
      const bank = await post('accounts', { name: 'Conta de teste', initial_day: '2026-01-01',
        amount: '500', account_type: 'checking' });
      const cards = [];
      for (const name of ['Alfa', 'Beta']) {
        const draft = { name, limit: '500', initial_day: '2026-01-01', initial_balance: '0', opening_due: '',
          payment_account_id: bank.id, closing_day: 10, due_day: 20, closing_policy: 'next' };
        const quote = await post('card-preview', draft);
        const { card_id } = await post('cards', { ...draft, expected_signature: quote.signature });
        await post('card-member-save', { card_id, member_id: null, expected_revision: 0,
          name: 'Pessoa ' + name, kind: 'dependent', active: true, holder_id: null });
        cards.push(card_id);
      }
      return [...cards, bank.id];
    });
    const field = page.locator('#card-member-form input[name=name]');
    const roster = page.locator('#card-member-list');
    const dialog = page.locator('#card-members-dialog');
    const close = dialog.getByRole('button', { name: 'Fechar portadores' });
    // Capture each promise so the assertions run after the late response has actually arrived.
    const declareOpen = id => page.evaluate(id => { window.qaMembers = openCardMembers(id); }, id);
    const delayFirst = async () => {
      let arrived;
      let release;
      const received = new Promise(resolve => { arrived = resolve; });
      const hold = new Promise(resolve => { release = resolve; });
      await page.route('**/card-members/' + first, async route => {
        arrived();
        await hold;
        await route.continue();
      }, { times: 1 });
      await declareOpen(first);
      await received;
      return release;
    };
    let release = await delayFirst();
    await field.fill('Dependente digitado antes da rede');
    release();
    await page.evaluate(() => window.qaMembers);
    assert.equal(await field.inputValue(), 'Dependente digitado antes da rede');
    assert.match(await roster.innerText(), /Pessoa Alfa/);
    await close.click();

    release = await delayFirst();
    await page.evaluate(() => { window.qaPreviousMembers = window.qaMembers; });
    await close.click();
    await declareOpen(second);
    await page.evaluate(() => window.qaMembers);
    await field.fill('Dependente do cartão Beta');
    release();
    await page.evaluate(() => window.qaPreviousMembers);
    assert.equal(await field.inputValue(), 'Dependente do cartão Beta');
    assert.match(await roster.innerText(), /Pessoa Beta/);
    assert.doesNotMatch(await roster.innerText(), /Pessoa Alfa/);
    await dialog.getByRole('button', { name: 'Salvar portador' }).click();
    await roster.getByText('Dependente do cartão Beta', { exact: false }).waitFor();
    assert.doesNotMatch(await roster.innerText(), /Pessoa Alfa/);
    assert.deepEqual(errors, []);
    console.log('APROVADO: resposta atrasada no Edge preserva a digitação, o cartão atual e o cadastro do portador.');
    await close.click();

    const paymentId = await page.evaluate(async ({ first, bankId }) => {
      const post = (route, data) => api('/api/workspaces/' + workspace + '/' + route,
        { request_key: crypto.randomUUID(), ...data });
      const purchase = { card_id: first, description: 'Mercado de teste', purchased: '2026-10-05',
        amount: '25', installments: 1, realize: true };
      const preview = await post('card-purchase-preview', purchase);
      await post('card-purchases', { ...purchase, expected_signature: preview.signature });
      const payment = { card_id: first, source_id: bankId, invoice_due: '2026-10-20',
        day: '2026-10-20', amount: '25' };
      const quote = await post('card-payment-preview', payment);
      return (await post('card-payments', { ...payment, expected_signature: quote.signature })).payment_id;
    }, { first, bankId });
    await page.locator('#movement-search-open').click();
    await page.locator('#movement-search-form input[name=q]').fill('Pagamento de cartão');
    await page.locator('#movement-search-form button.primary').click();
    await page.getByRole('button', { name: /Conferir pagamento registrado: Pagamento de cartão/ }).first().click();
    assert.equal(await page.locator('#payment-cancel-dialog input[name=payment_id]').inputValue(), String(paymentId));
    assert.equal(await page.locator('#entry-dialog').evaluate(dialog => dialog.open), false);
    assert.deepEqual(errors, []);
    console.log('APROVADO: busca abriu a conferência do pagamento na fatura, com a identidade correta.');
    await page.evaluate(() => { byId('payment-cancel-dialog').close(); searchDialog.close(); });
    let historyArrived;
    let deliverHistory;
    const historyRequest = new Promise(resolve => { historyArrived = resolve; });
    const holdHistory = new Promise(resolve => { deliverHistory = resolve; });
    await page.route('**/card-purchases/' + first, async route => {
      historyArrived();
      await holdHistory;
      await route.continue();
    }, { times: 1 });
    await page.evaluate(id => {
      showFinanceView('cards');
      window.qaCardPage = loadCards(String(id), '2026-10-20');
    }, first);
    await historyRequest;
    const statement=page.locator('#card-statement');
    const purchaseRow=statement.getByText('Mercado de teste',{exact:true});
    await purchaseRow.waitFor({state:'attached'});
    await purchaseRow.evaluate(e=>{for(let a=e.parentElement;a;a=a.parentElement)if(a.tagName==='DETAILS')a.open=true;});
    await purchaseRow.waitFor();
    assert.equal(await page.locator('#card-purchases').evaluate(table => table.hidden), true);
    assert.equal(await page.locator('#new-card-purchase').isEnabled(), true);
    deliverHistory();
    await page.evaluate(() => window.qaCardPage);
    await page.locator('#card-purchases tbody tr').filter({hasText:'Mercado de teste'}).first().waitFor({state:'attached'});
    assert.deepEqual(errors, []);
    console.log('APROVADO: fatura do mês aparece no Edge com o histórico de compras ainda aguardando a rede.');
    await page.locator('#card-consultations [aria-controls="card-statement-panel"]').click();
    const oldInvoice = url => url.pathname.endsWith('/card-statement/' + first) && url.searchParams.get('month') === '2026-08';
    let routeOldInvoice;
    const oldInvoiceArrived = new Promise(resolve => { routeOldInvoice = resolve; });
    const aborted = page.waitForEvent('requestfailed', { predicate: request => oldInvoice(new URL(request.url())) });
    await page.route(oldInvoice, route => { routeOldInvoice(route); }, { times: 1 });
    await page.evaluate(() => {
      byId('card-invoice-month').value = '2026-08';
      window.qaOldInvoice = loadCardInvoiceStatement();
    });
    const heldInvoice = await oldInvoiceArrived;
    await page.evaluate(async () => {
      byId('card-invoice-month').value = '2026-10';
      await loadCardInvoiceStatement();
    });
    assert.match((await aborted).failure().errorText, /ABORTED/);
    await heldInvoice.abort().catch(() => {});
    await page.evaluate(() => window.qaOldInvoice);
    await page.locator('#card-statement').getByText('Mercado de teste', { exact: true }).waitFor();
    console.log('APROVADO: trocar a fatura no Edge cancela a consulta anterior e mantém a lista do mês selecionado.');
    const editEndpoint=url=>/\/card-purchase\/\d+$/.test(url.pathname);
    let editArrived;
    const oldEditRequest=new Promise(resolve=>{editArrived=resolve;});
    await page.route(editEndpoint,route=>editArrived(route),{times:1});
    const staleButton=page.getByRole('button',{name:'Editar compra Mercado de teste',exact:true});
    await staleButton.evaluate(button=>{window.qaStalePurchaseButton=button;});
    await staleButton.click();
    const heldEdit=await oldEditRequest;
    await page.evaluate(async()=>{
      byId('card-invoice-month').value='2026-08';
      await loadCardInvoiceStatement();
    });
    const oldEditResponse=page.waitForResponse(response=>editEndpoint(new URL(response.url())));
    await heldEdit.continue();
    await (await oldEditResponse).finished();
    await page.waitForFunction(()=>!window.qaStalePurchaseButton.disabled);
    assert.equal(await page.locator('#purchase-dialog').evaluate(dialog=>dialog.open),false);
    console.log('APROVADO: edição atrasada da fatura anterior não abre sobre a nova fatura do mesmo cartão.');
    let accountsArrived;
    let deliverOldAccounts;
    const accountsCaptured = new Promise(resolve => { accountsArrived = resolve; });
    const holdAccounts = new Promise(resolve => { deliverOldAccounts = resolve; });
    await page.route('**/accounts', async route => {
      const response = await route.fetch();
      accountsArrived();
      await holdAccounts;
      await route.fulfill({ response });
    }, { times: 1 });
    await page.evaluate(() => { window.qaOldAccounts = loadLists(); });
    await accountsCaptured;
    await page.locator('#menu-open').click();
    await page.locator('[data-menu-action=logout]').click();
    await page.locator('#alias').fill(user);
    await page.locator('#password').fill(password);
    await page.locator('#access-submit').click();
    await page.locator('#menu-open').click();
    await page.locator('[data-menu-action=accounts]').click();
    await page.getByText('Conta de teste',{exact:false}).filter({visible:true}).first().waitFor();
    await page.keyboard.press('Escape');
    await page.locator('#account-catalog-dialog').waitFor({state:'hidden'});
    await page.evaluate(async () => {
      await api('/api/workspaces/' + workspace + '/accounts', { request_key: crypto.randomUUID(),
        name: 'Conta cadastrada na sessão atual QA', initial_day: '2026-01-01',
        amount: '50', account_type: 'checking' });
      await loadLists();
    });
    deliverOldAccounts();
    await page.evaluate(() => window.qaOldAccounts);
    await page.locator('#accounts').getByText('Conta cadastrada na sessão atual QA', { exact:false }).waitFor({state:'attached'});
    await page.locator('#menu-open').click();
    await page.locator('[data-menu-action=accounts]').click();
    await page.getByText('Conta cadastrada na sessão atual QA',{exact:false}).filter({visible:true}).first().waitFor();
    assert.deepEqual(errors, []);
    console.log('APROVADO: resposta da sessão anterior não retira conta criada após entrar novamente no mesmo espaço.');
  } finally {
    if (browser) await browser.close();
    output.close();
    fixture.stdin.end();
    if (fixture.exitCode === null) await once(fixture, 'exit');
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
