const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {chromium} = require('playwright');

async function main() {
  const assets = join(__dirname, 'runtime', 'beta_static');
  const html = readFileSync(join(assets, 'index.html'), 'utf8');
  const script = readFileSync(join(assets, 'beta.js'), 'utf8');
  const dialog = html.match(/<dialog id="card-closing-dialog"[\s\S]*?<\/dialog>/)[0];
  const closing = script.slice(script.indexOf('let cardClosingQuote='), script.indexOf('let editingCardMembers='));
  const browser = await chromium.launch({channel:'msedge', headless:true});
  try {
    const page = await browser.newPage({viewport:{width:390,height:800}});
    await page.route('http://localhost/', route => route.fulfill({contentType:'text/html',body:'<select id=card-select><option>1</option></select>'+dialog}));
    await page.goto('http://localhost/');
    page.setDefaultTimeout(8000);
    await page.addScriptTag({content:`
      const byId = id => document.getElementById(id);
      const bankAccounts = [{id:1,name:'Banco QA'},{id:2,name:'Outro banco QA'}];
      const workspace = 'fixture';
      const accessGeneration = 1;
      const readDialogPreview = async (dialog,current,restore,read) => current() ? read() : null;
      const signed = (amount,node) => node.textContent = String(amount);
      const status = message => window.lastStatus = message;
      const loadLists = async () => {};
      const loadCardDetails = async () => {};
      const fixture = {due:'2026-06-20',total_cents:30000,paid_cents:0,remaining_cents:30000};
      const api = async (route,payload) => {
        window.previewPayload = payload;
        return {signature:'fixture',invoice:fixture,note:'Confira',payment:payload.payment && {remaining_after_cents:20000}};
      };
      const saveCommand = async (form,route,payload) => { window.savedPayload = payload; };
      const bindSubmit = (form,handler) => form.addEventListener('submit',event => {
        event.preventDefault(); handler(Object.fromEntries(new FormData(form)));
      });
      ${closing}
      window.openFixture = options => openCardClosing({id:1,name:'Cartão QA',payment_account_id:1},
        {...fixture,...options});
    `});
    const form = page.locator('#card-closing-form');
    const mode = form.locator('[name=payment_mode]');
    await page.evaluate(() => openFixture({payment_plan:{id:57,source_id:1,day:'2026-06-20',cents:10000}}));
    assert.deepEqual(await mode.locator('option').evaluateAll(options => options.map(option => option.value)),
      ['none','planned','realized']);
    assert.equal(await form.locator('#closing-payment-fields').isVisible(),false);
    await mode.selectOption('planned');
    assert.equal(await form.locator('[name=source_id]').inputValue(),'1');
    assert.equal(await form.locator('[name=day]').inputValue(),'2026-06-20');
    await form.locator('[name=source_id]').selectOption('2');
    await form.locator('[name=day]').fill('2026-07-01');
    await form.locator('[name=amount]').fill('100,00');
    await form.locator('.primary').click();
    await page.locator('#card-closing-impact').waitFor();
    assert.deepEqual(await page.evaluate(() => previewPayload.payment),
      {source_id:2,day:'2026-07-01',amount:'100,00'});
    await form.locator('.primary').click();
    await form.waitFor({state:'hidden'});
    assert.equal(await page.evaluate(() => savedPayload.payment_mode),'planned');
    await page.evaluate(() => openFixture({remaining_cents:-4928}));
    assert.equal(await mode.isVisible(),false);
    await form.locator('.primary').click();
    await page.locator('#card-closing-impact').waitFor();
    assert.equal(await page.evaluate(() => previewPayload.payment),undefined);
    await page.evaluate(() => document.querySelector('dialog').close());
    await page.evaluate(() => openFixture({}));
    await mode.selectOption('realized');
    await form.locator('.primary').click();
    await page.locator('#card-closing-impact').waitFor();
    assert.equal(await page.evaluate(() => previewPayload.payment_mode),'realized');
  } finally {
    await browser.close();
  }
  console.log('Aprovado em Edge: três opções, sugestões editáveis, prévia e fatura credora.');
}

main().catch(error => { console.error(error); process.exitCode = 1; });
