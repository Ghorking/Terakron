const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const readline = require('node:readline');
const path = require('node:path');
const { chromium } = require('playwright');

(async () => {
  const fixture = spawn(process.env.TERAKRON_QA_PYTHON, [
    '-B', path.join(__dirname, 'qa_beta_browser_10045.py'), '--emitir-convite-ficticio','--local-layout-qa',
  ], {stdio:['pipe','pipe','inherit']});
  let browser;
  try {
    const output = readline.createInterface({input:fixture.stdout});
    const [line] = await Promise.race([
      once(output,'line'), once(fixture,'exit').then(code => { throw Error('Fixture encerrada '+code); }),
    ]);
    const {qa_url,user,password} = JSON.parse(line);
    browser = await chromium.launch({channel:'msedge'});
    const page = await browser.newPage({viewport:{width:1100,height:750}});
    page.setDefaultTimeout(12000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(new URL('/entrar',qa_url).href);
    await page.locator('#alias').fill(user);
    await page.locator('#password').fill(password);
    await page.locator('#access-submit').click();
    await page.locator('#workspace').waitFor();
    const release = page.getByRole('button',{name:'Fechar novidades'});
    if(await release.isVisible())await release.click();
    await page.evaluate(async () => {
      const base = '/api/workspaces/'+workspace+'/';
      const post = (route,data) => api(base+route,{request_key:crypto.randomUUID(),...data});
      const parent = await post('categories',{name:'Alimentação QA',kind:'expense'});
      await post('categories',{name:'Restaurante QA',kind:'expense',parent_id:parent.id});
      await post('categories',{name:'Supermercado QA',kind:'expense',parent_id:parent.id});
      const bank = await post('accounts',{name:'Conta QA orçamento',initial_day:'2026-11-01',amount:'900',account_type:'checking'});
      await post('movements',{account_id:bank.id,category_id:parent.id,description:'Despesa sem subcategoria QA',kind:'expense',amount:'20',day:'2026-11-02'});
    });
    await page.locator('#show-budget').click();
    await page.evaluate(() => {
      const month = byId('budget-month');
      month.value = '2026-11';
      month.dispatchEvent(new Event('change',{bubbles:true}));
    });
    const table = page.locator('#budget-table');
    const parent = table.locator('.budget-root').filter({hasText:'Alimentação QA'});
    const dialog = page.locator('#budget-dialog');
    const amount = dialog.locator('[name="amount"]');
    const expand = async () => {
      const toggle = parent.locator('[aria-expanded]');
      if (await toggle.getAttribute('aria-expanded') === 'false') await toggle.click();
    };
    const edit = name => table.getByRole('button',{name:'Editar meta de '+name,exact:true}).click();
    const save = async value => {
      await amount.fill(value);
      await dialog.getByRole('button',{name:'Salvar meta'}).click();
    };
    await expand();
    await edit('Restaurante QA');
    await save('100,00');
    await dialog.waitFor({state:'hidden'});
    await parent.getByText(/100,00/).waitFor();
    await expand();
    await edit('Supermercado QA');
    await save('150,00');
    await dialog.waitFor({state:'hidden'});
    await parent.getByText(/250,00/).waitFor();
    await edit('Alimentação QA');
    assert.match(await dialog.locator('#budget-parent-minimum').textContent(), /250,00/);
    await save('249,99');
    const rejection = page.locator('#draft-conflict-message');
    await rejection.waitFor();
    assert.match(await rejection.textContent(), /250,00/);
    await page.locator('#draft-conflict-close').click();
    assert.equal(await amount.inputValue(),'249,99');
    await save('350,00');
    await dialog.waitFor({state:'hidden'});
    await parent.getByText(/350,00/).waitFor();
    await page.reload();
    await page.locator('#show-budget').click();
    await page.evaluate(() => {
      const month = byId('budget-month');
      month.value = '2026-11';
      month.dispatchEvent(new Event('change',{bubbles:true}));
    });
    await page.setViewportSize({width:390,height:700});
    await expand();
    const direct = table.locator('.budget-child').filter({hasText:'Sem subcategoria'});
    assert.equal(await direct.getByRole('button',{name:/Editar meta/}).count(),0);
    const restaurant = table.locator('.budget-child').filter({hasText:'Restaurante QA'});
    assert.equal(await restaurant.getByRole('button',{name:/Ver lançamentos/}).count(),1);
    await edit('Restaurante QA');
    assert.equal(await amount.inputValue(),'100,00');
    await page.keyboard.press('Escape');
    const staleMonth=url=>url.pathname.endsWith('/budget/2026-10');
    let octoberArrived;
    const october=new Promise(resolve=>{octoberArrived=resolve;});
    await page.route(staleMonth,route=>octoberArrived(route),{times:1});
    const canceled=page.waitForEvent('requestfailed',{predicate:request=>staleMonth(new URL(request.url()))});
    await page.evaluate(()=>{byId('budget-month').value='2026-10';window.qaOctoberBudget=loadBudget();});
    const held=await october;
    await page.evaluate(async()=>{byId('budget-month').value='2026-11';await loadBudget();});
    assert.match((await canceled).failure().errorText,/ABORTED/);
    await held.abort().catch(()=>{});
    await page.evaluate(()=>window.qaOctoberBudget);
    await parent.getByText(/350,00/).waitFor();
    console.log('APROVADO: ao trocar competência, o Edge cancela a consulta anterior do orçamento.');
    assert.deepEqual(errors,[]);
    console.log('APROVADO: lápis, metas persistidas, mínimo, recarga, consulta preservada, desktop e celular.');
  } finally {
    if (browser) await browser.close();
    fixture.stdin.end();
    if (fixture.exitCode === null) await once(fixture,'exit');
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
