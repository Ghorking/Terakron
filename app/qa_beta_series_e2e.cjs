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
    page.on('response',async r=>{if(r.status()>=400)console.error('HTTP QA',r.status(),r.url(),await r.text());});
    await page.goto(qa_url);await page.locator('#agree').click();await page.getByRole('button',{name:'Criar conta',exact:true}).click();await page.locator('#alias').fill('qa-recorrencia');await page.locator('#registration-email').fill('browser-qa@terakron.com.br');await page.locator('#password').fill('Abcde123!');await page.locator('#invite').fill(invite);await page.locator('#access-submit').click();await page.getByText('Cadastro concluído.',{exact:false}).waitFor();await page.locator('#password').fill('Abcde123!');await page.locator('#access-submit').click();
    await page.locator('#account-form [name=account_type] option').first().waitFor({state:'attached'});await page.locator('#new-account').click();await page.locator('#account-form [name=name]').fill('Banco séries QA');await page.locator('#account-form [name=amount]').fill('1000');await page.locator('#account-form [name=initial_day]').fill('2026-01-01');await page.getByRole('button',{name:'Salvar conta',exact:true}).click();await page.locator('#accounts li').filter({hasText:'Banco séries QA'}).waitFor().catch(async e=>{throw new Error(e.message+'; '+await page.locator('#account-form .form-error').innerText());});
    await navigate('Cartões');await page.getByRole('button',{name:'Novo cartão',exact:true}).click();const card=page.locator('#card-form');await card.locator('[name=name]').fill('Cartão séries QA');await card.locator('[name=limit]').fill('1500');await card.locator('[name=initial_day]').fill('2026-01-01');await card.locator('[name=closing_day]').fill('10');await card.locator('[name=due_day]').fill('20');await card.locator('[name=initial_balance]').fill('0');await card.getByRole('button',{name:'Conferir prévia',exact:true}).click();await card.getByRole('button',{name:'Confirmar cartão',exact:true}).click();await card.waitFor({state:'hidden'});const purchase=page.locator('#purchase-form');
    await navigate('Cartões');
    await page.locator('#new-card-purchase').click();
    await purchase.locator('[name=repetition]').selectOption('fixed');
    await purchase.locator('[name=end_mode]').selectOption('endless');
    assert.equal(await purchase.locator('[name=count]').isDisabled(),true);
    await purchase.locator('[name=amount]').fill('7,25');await purchase.locator('[name=purchased]').fill('2026-01-31');await purchase.locator('[name=description]').fill('Sem fim Edge QA');
    await purchase.getByRole('button',{name:/^Conferir (parcelas|lançamento|recorrência)$/,exact:true}).click();await page.locator('#purchase-allocations li').nth(11).waitFor().catch(async e=>{throw new Error(e.message+'; '+await purchase.locator('.form-error').innerText());});
    await purchase.getByRole('button',{name:'Salvar previsão',exact:true}).click();await purchase.waitFor({state:'hidden'});
    async function invoiceMonth(value){await page.locator('#card-invoice-month').fill(value);await Promise.all([page.waitForResponse(r=>r.url().includes('/card-statement/')&&r.url().includes(value)),page.locator('#card-invoice-month').dispatchEvent('change')]);}
    await invoiceMonth('2036-02');
    let endlessRow=page.locator('#card-statement tr[data-invoice-row]').filter({hasText:'Sem fim Edge QA'});await endlessRow.waitFor();assert.match(await endlessRow.innerText(),/Fixa 121\/∞/);
    await endlessRow.getByRole('button',{name:'Editar compra Sem fim Edge QA',exact:true}).click();
    const seriesEdit=page.locator('#purchase-form');await seriesEdit.locator('[name=amount]').fill('8,25');
    await seriesEdit.getByRole('button',{name:'Conferir alterações',exact:true}).click();await seriesEdit.getByRole('button',{name:'Confirmar alterações',exact:true}).click();await page.locator('#purchase-dialog').waitFor({state:'hidden'});
    await endlessRow.waitFor();assert.match(await endlessRow.innerText(),/8,25/);assert.match(await endlessRow.innerText(),/121\/∞/);
    await invoiceMonth('2036-03');await endlessRow.waitFor();
    await endlessRow.getByRole('button',{name:'Editar compra Sem fim Edge QA',exact:true}).click();
    await seriesEdit.locator('[name=scope]').selectOption('future');await seriesEdit.locator('[name=amount]').fill('9,25');
    await seriesEdit.getByRole('button',{name:'Conferir alterações',exact:true}).click();await seriesEdit.getByRole('button',{name:'Confirmar alterações',exact:true}).click();await page.locator('#purchase-dialog').waitFor({state:'hidden'});
    await endlessRow.waitFor();assert.match(await endlessRow.innerText(),/9,25/);
    await endlessRow.getByRole('button',{name:'Excluir compra Sem fim Edge QA',exact:true}).click();
    const fixedDelete=page.locator('#card-delete-dialog');await fixedDelete.getByRole('button',{name:'Confirmar',exact:true}).click();await fixedDelete.waitFor({state:'hidden'});await endlessRow.waitFor({state:'hidden'});
    await invoiceMonth('2036-04');await endlessRow.waitFor();assert.match(await endlessRow.innerText(),/9,25/);
    await invoiceMonth('2026-04');await endlessRow.waitFor();
    await endlessRow.getByRole('button',{name:'Confirmar compra Sem fim Edge QA',exact:true}).click();
    await seriesEdit.getByRole('button',{name:'Conferir alterações',exact:true}).click();await seriesEdit.getByRole('button',{name:'Confirmar alterações',exact:true}).click();await page.locator('#purchase-dialog').waitFor({state:'hidden'});
    await endlessRow.getByRole('button',{name:'Conciliar compra Sem fim Edge QA',exact:true}).waitFor();
    await assertTableFits('#card-statement');await capture('cartoes');
    console.log('APROVADO: Edge série sem término, previsão distante, edição individual/futuras, exclusão e confirmação.');
  } finally {
    if (browser) await browser.close();
    output.close();
    fixture.stdin.end();
  }
}

main().catch(error => { console.error(error.stack || error.message); process.exitCode = 1; });
