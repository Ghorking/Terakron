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
    const today=new Date(),day=[today.getFullYear(),String(today.getMonth()+1).padStart(2,'0'),String(today.getDate()).padStart(2,'0')].join('-'),month=day.slice(0,7);
    async function api(route,data,status=201){const reply=await page.evaluate(async({path,data})=>{const r=await fetch(path,data===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});return {status:r.status,text:await r.text()};},{path:base+route,data:data===undefined?undefined:{request_key:crypto.randomUUID(),...data}});assert.equal(reply.status,data===undefined?200:status,reply.text);return JSON.parse(reply.text);}

    const bank=(await api('/accounts',{name:'Banco fatura QA',amount:'100',initial_day:'2026-01-01',account_type:'unclassified'})).id;
    const cardData={name:'Cartão importação QA',limit:'1000',initial_balance:'0',initial_day:'2026-01-01',opening_due:'',payment_account_id:bank,closing_day:10,due_day:20,closing_policy:'next'};
    const quote=await api('/card-preview',cardData,200),cid=(await api('/cards',{...cardData,expected_signature:quote.signature})).card_id;
    await page.reload();await page.locator('#new-entry:not([disabled])').waitFor();await navigate('Cartões');await page.locator('#card-select option').filter({hasText:'Cartão importação QA'}).waitFor({state:'attached'});await page.locator('#card-select').selectOption(String(cid));await page.locator('#card-invoice-month').fill('2026-12');await page.locator('#card-invoice-month').dispatchEvent('change');
    await page.locator('#new-card-purchase').click();const cardBox=await page.locator('#purchase-dialog').boundingBox();assert.ok(cardBox.y>=0&&cardBox.y+cardBox.height<=801);await capture('compra-padrao');await page.locator('#purchase-form .cancel').click();await navigate('Extrato');await page.locator('#new-entry').click();const bankBox=await page.locator('#entry-dialog').boundingBox();assert.equal(Math.round(cardBox.width),Math.round(bankBox.width));await capture('banco-padrao');await page.locator('#entry-form .cancel').click();await navigate('Cartões');
    await page.locator('#import-card-purchases').click();await page.locator('#import-dialog').waitFor();const selected=(await api('/cards')).find(c=>c.id===cid);assert.equal(await page.locator('#import-account').inputValue(),String(selected.account_id));assert.equal(await page.locator('#import-card').count(),0);assert.equal(await page.locator('#import-invoice-month').inputValue(),'2026-12');
    const csv=";Data;Valor;Descrição;Conta;Conta transferência;Cartão;Categoria;Subcategoria;Contato;Centro;Projeto;Forma;N. Documento;Observações;Data Competência;Tags\n;01/11/2026;-1,23;Fatura CSV Edge QA;Cartão importação QA;;Titular;;;;;;;;;;\n";await page.locator('#import-file').setInputFiles({name:'fatura-ficticia.csv',mimeType:'text/csv',buffer:Buffer.from(csv)});await page.locator('#import-preview-button').click();await page.locator('#import-preview tbody input:checked').waitFor();assert.match(await page.locator('#import-preview').innerText(),/2026-12-20/);await page.locator('#import-commit-button').click();await page.locator('#import-message').filter({hasText:'Importação concluída: 1'}).waitFor();await page.locator('#import-form .cancel').click();
    await page.locator('#card-statement tbody tr').filter({hasText:'Fatura CSV Edge QA'}).waitFor();const report=await api('/card-statement/'+cid+'?month=2026-12&include_planned=1');assert.equal(report.summary.purchase_cents,123);assert.equal((await api('/accounts')).find(a=>a.id===bank).cents,10000);
    console.log('APROVADO: atalho de importação na telaCartões preenche cartão/mês, prévia mostra vencimento, CSV confirmado aparece na fatura e banco é preservado.');
    await page.locator('#new-card-purchase').click();const form=page.locator('#purchase-form');await form.locator('[name=description]').fill('Compra contato Edge QA');await form.locator('[name=amount]').fill('100');
    for(const [button,name,field] of [['#purchase-add-contact','Contato Edge QA','contact_id'],['#purchase-add-method','Meio Edge QA','payment_method_id']]){
      await page.locator(button).click();await page.locator('#catalog-form [name=name]').fill(name);await page.locator('#catalog-form').getByRole('button',{name:'Adicionar cadastro',exact:true}).click();await page.locator('#catalog-dialog').waitFor({state:'hidden'});assert.equal(await form.locator('[name='+field+'] option:checked').textContent(),name);assert.equal(await form.locator('[name=amount]').inputValue(),'1,00');
    }
    await capture('compra-metadados-padrao');await form.getByRole('button',{name:/^Conferir (parcelas|lançamento|recorrência)$/,exact:true}).click();await form.getByRole('button',{name:'Salvar previsão',exact:true}).click();await page.locator('#purchase-dialog').waitFor({state:'hidden'});
    const item=page.locator('#card-statement tbody tr').filter({hasText:'Compra contato Edge QA'});await item.waitFor();assert.match(await item.innerText(),/Contato Edge QA/);assert.match(await item.innerText(),/Meio Edge QA/);await item.getByRole('button',{name:'Editar compra Compra contato Edge QA',exact:true}).click();const edit=page.locator('#purchase-form');assert.equal(await edit.locator('[name=contact_id] option:checked').textContent(),'Contato Edge QA');assert.equal(await edit.locator('[name=payment_method_id] option:checked').textContent(),'Meio Edge QA');await edit.locator('[name=contact_id]').selectOption('');await edit.locator('[name=payment_method_id]').selectOption('');await capture('compra-editar-padrao');await edit.getByRole('button',{name:'Conferir alterações',exact:true}).click();await edit.getByRole('button',{name:'Confirmar alterações',exact:true}).click();await page.locator('#purchase-dialog').waitFor({state:'hidden'});const changed=(await api('/card-statement/'+cid+'?month=2026-12')).rows.find(r=>r.description==='Compra contato Edge QA');assert.equal(changed.contact_id,null);assert.equal(changed.payment_method_id,null);
    console.log('APROVADO: contato/meio criados no pop-up sem perder rascunho, compra persiste vínculos no extrato/editor e permite limpar os dois pela edição.');

  } finally {
    if (browser) await browser.close();
    output.close();
    fixture.stdin.end();
  }
}

main().catch(error => { console.error(error.stack || error.message); process.exitCode = 1; });
