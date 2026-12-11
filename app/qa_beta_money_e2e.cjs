const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { readFile } = require('node:fs/promises');
const path = require('node:path');
const readline = require('node:readline');
const { chromium } = require('playwright');

async function main() {
  const fixture = spawn(process.argv[2], ['-B', path.join(__dirname, 'qa_beta_browser.py'),
    '--emitir-convite-ficticio'], {stdio:['pipe','pipe','inherit']});
  const output = readline.createInterface({input:fixture.stdout});
  let browser;
  try {
    const [line] = await Promise.race([
      once(output, 'line'), once(fixture, 'exit').then(code => { throw new Error('Fixture saiu: ' + code); }),
    ]);
    const {qa_url, invite, reset_code} = JSON.parse(line);
    assert.match(qa_url, /^http:\/\/127\.0\.0\.1:\d+$/);
    browser = await chromium.launch({channel:'msedge',headless:true});
    const width = process.argv.includes('--mobile') ? 390 : process.argv.includes('--wide') ? 1900 : 1200;
    const page = await browser.newPage({viewport:{width,height:800}});
    async function capture(view) {
      const folder = process.env.TERAKRON_QA_VISUAL_DIR;
      if (!folder) return;
      await page.evaluate(() => {
        window.scrollTo(0, 0);
        document.querySelectorAll('.table-wrap').forEach(region => { region.scrollLeft = 0; });
      });
      const history=page.locator('#card-purchase-history,#card-invoice-history');const opened=await history.evaluateAll(items=>items.map(d=>d.open));if(view==='cartoes')await history.evaluateAll(items=>items.forEach(d=>d.open=false));
      await page.screenshot({path:path.join(folder, `${view}-${width}.png`)});
      if(view==='cartoes')await history.evaluateAll((items,values)=>items.forEach((d,i)=>d.open=values[i]),opened);
    }
    async function assertTableFits(selector) {
      if (width === 390) {
        const widths = await page.locator(selector).evaluate(table => {
          const region = table.parentElement;
          return [region.scrollWidth, region.clientWidth];
        });
        assert.ok(widths[0] - widths[1] <= 1, `${selector}: largura ${widths.join(' / ')} px`);
      }
    }
    page.on('pageerror',error=>console.error('ERRO JS:',error.message));
    page.on('response',response=>{if(response.url().includes('/card-statement/')&&response.status()>=400)console.error('ERRO consulta:',response.status(),response.url());});
    page.setDefaultTimeout(30000);
    async function navigate(name) {
      const button = page.getByRole('button', {name, exact:true});
      if (await button.isVisible()) {await button.click();if(name==='Cartões')await page.locator('#card-purchase-history,#card-invoice-history').evaluateAll(items=>items.forEach(d=>d.open=true));return;}
      await page.locator('#menu-open').click();
      const action = {Extrato:'ledger', 'Orçamento':'budget', 'Cartões':'cards'}[name];
      await page.locator(`[data-menu-action="${action}"]`).click();
      if(name==='Cartões')await page.locator('#card-purchase-history,#card-invoice-history').evaluateAll(items=>items.forEach(d=>d.open=true));
    }
    page.on('response',async r=>{if(r.status()>=400)console.error('HTTP',r.status(),r.url(),await r.text().catch(()=>''));});
    await page.goto(qa_url);await page.locator('#agree').click();await page.getByRole('button',{name:'Criar conta',exact:true}).click();await page.locator('#alias').fill('qa-recorrencia');await page.locator('#registration-email').fill('browser-qa@terakron.com.br');await page.locator('#password').fill('Abcde123!');await page.locator('#invite').fill(invite);await page.locator('#access-submit').click();console.log('CADASTRO',await page.locator('#access-form').innerText());await page.getByText('Cadastro concluído.',{exact:false}).waitFor();await page.locator('#password').fill('Abcde123!');const [login]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/beta/login')),page.locator('#access-submit').click()]);const ws=(await login.json()).workspace,base='/api/workspaces/'+ws;
    await page.locator('#account-form [name=account_type] option').first().waitFor({state:'attached'});
    for(const name of ['Nome muito longo de conta QA para alinhamento','Conta QA curta']){
      await page.locator('#new-account').click();const f=page.locator('#account-form');await f.locator('[name=name]').fill(name);await f.locator('[name=amount]').fill('1000000');assert.equal(await f.locator('[name=amount]').inputValue(),'10.000,00');await f.locator('button.primary').click();await page.locator('#account-dialog').waitFor({state:'hidden'});
    }
    await page.locator('#accounts .account-actions').nth(1).waitFor();const positions=await page.locator('#accounts .account-actions').evaluateAll(groups=>groups.map(g=>Array.from(g.querySelectorAll('button')).map(b=>Math.round(b.getBoundingClientRect().left))));assert.deepEqual(positions[0],positions[1]);assert.equal(positions[0].length,2);
    for(const [typed,formatted] of [['100','1,00'],['56734','567,34'],['5.839,57','5.839,57']]){
      await page.locator('#new-entry').click();const f=page.locator('#entry-form');await f.locator('[name=description]').fill('Máscara QA '+typed);await f.locator('[name=kind]').selectOption('income');await f.locator('[name=status]').selectOption('movements');await f.locator('[name=amount]').fill(typed);assert.equal(await f.locator('[name=amount]').inputValue(),formatted);
      const [saved]=await Promise.all([page.waitForRequest(r=>r.url().endsWith('/movements')&&r.method()==='POST'),f.locator('button.primary').click()]);assert.equal(saved.postDataJSON().amount,formatted.replaceAll('.','').replace(',','.'));await page.locator('#entry-dialog').waitFor({state:'hidden'});
    }
    await page.locator('#new-entry').click();const amount=page.locator('#entry-form [name=amount]');await amount.fill('');await amount.evaluate(el=>{const data=new DataTransfer();data.setData('text','R$ 5.839,57');el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));});assert.equal(await amount.inputValue(),'5.839,57');await page.locator('#entry-form .cancel').click();
    console.log('APROVADO: digitação100→1,00 e56734→567,34, milhares e colagem5839,57, payload canônico sem reescala e ações de duas contas alinhadas.');
  } finally {
    if (browser) await browser.close();
    output.close();
    fixture.stdin.end();
  }
}

main().catch(error => { console.error(error.stack || error.message); process.exitCode = 1; });
