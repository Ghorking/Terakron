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
    page.setDefaultTimeout(10000);
    async function navigate(name) {
      const button = page.getByRole('button', {name, exact:true});
      if (await button.isVisible()) {await button.click();if(name==='Cartões')await page.locator('#card-purchase-history,#card-invoice-history').evaluateAll(items=>items.forEach(d=>d.open=true));return;}
      await page.locator('#menu-open').click();
      const action = {Extrato:'ledger', 'Orçamento':'budget', 'Cartões':'cards'}[name];
      await page.locator(`[data-menu-action="${action}"]`).click();
      if(name==='Cartões')await page.locator('#card-purchase-history,#card-invoice-history').evaluateAll(items=>items.forEach(d=>d.open=true));
    }
    page.on('response',async r=>{if(r.status()>=400)console.error('HTTP',r.status(),r.url(),await r.text().catch(()=>''));});
    await page.goto(qa_url);await page.locator('#agree').click();await page.getByRole('button',{name:'Criar conta',exact:true}).click();await page.locator('#alias').fill('qa-recorrencia');await page.locator('#registration-email').fill('browser-qa@terakron.com.br');await page.locator('#password').fill('Abcde123!');await page.locator('#invite').fill(invite);await page.locator('#access-submit').click();await page.getByText('Cadastro concluído.',{exact:false}).waitFor();await page.locator('#password').fill('Abcde123!');const [login]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/beta/login')),page.locator('#access-submit').click()]);const ws=(await login.json()).workspace,base='/api/workspaces/'+ws;
    await page.locator('#filter-account').waitFor();
    const initial=await page.evaluate(async()=>{const r=await fetch('/api/beta/session');return {status:r.status,body:await r.json(),cache:r.headers.get('cache-control')};});
    assert.equal(initial.status,200);assert.equal(initial.body.workspace,ws);assert.equal(initial.cache,'no-store');
    for(let i=0;i<3;i++){await page.reload();await page.locator('#filter-account').waitFor();assert.equal(await page.locator('#logout').isVisible(),true);assert.equal(await page.locator('#access').isVisible(),false);}
    const forbidden=await page.evaluate(async()=>{const r=await fetch('/api/beta/session?workspace=other');return r.status;});assert.equal(forbidden,400);
    await page.locator('#logout').click();await page.getByText('Sessão encerrada.',{exact:true}).waitFor();await page.reload();await page.locator('#agree').waitFor();assert.equal(await page.locator('#logout').isVisible(),false);
    assert.equal(await page.evaluate(async()=>(await fetch('/api/beta/session')).status),401);
    console.log('APROVADO: três recargas retomam sessão e workspace pelo cookie; resposta sem cache; parâmetros recusados; logout impede retomada após F5.');
  } finally {
    if (browser) await browser.close();
    output.close();
    fixture.stdin.end();
  }
}

main().catch(error => { console.error(error.stack || error.message); process.exitCode = 1; });
