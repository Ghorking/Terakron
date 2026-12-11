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

    for(const name of ['Banco lote QA','Destino lote QA'])await api('/accounts',{name,amount:'100',initial_day:'2026-01-01',account_type:'unclassified'});
    let accounts=await api('/accounts');const origin=accounts.find(a=>a.name==='Banco lote QA').id,destination=accounts.find(a=>a.name==='Destino lote QA').id;
    for(const [kind,name] of [['expense','Despesa popup QA'],['income','Receita popup QA'],['transfer','Transferência popup QA']])await api('/planned',{account_id:origin,kind,description:name,amount:'4',expected_day:day,...(kind==='transfer'?{destination_id:destination}:{})});
    await api('/recurring',{account_id:origin,kind:'expense',description:'Recorrente popup QA',amount:'4',day,frequency:'month',interval:1,count:3,first_paid:false});
    await page.reload();await page.locator('#filter-account option').filter({hasText:'Banco lote QA'}).waitFor({state:'attached'});await page.locator('#filter-account').selectOption(String(origin));const form=page.locator('#entry-form');
    for(const [name,amount] of [['Despesa popup QA','6,50'],['Receita popup QA','8,50'],['Transferência popup QA','9,50'],['Recorrente popup QA','7,25']]){
      let row=page.locator('#entries tbody tr').filter({hasText:name}).first();await row.waitFor();await row.getByRole('button',{name:'Editar '+name,exact:true}).click();await form.locator('[name=status]').selectOption('movements');await form.locator('button.primary').click();
      await page.locator('#realization-amount').fill('99,99');await page.getByRole('button',{name:'Voltar sem realizar',exact:true}).click();await page.locator('#realization-date-dialog').waitFor({state:'hidden'});assert.match(await row.innerText(),/Previsto/);
      await form.locator('button.primary').click();await page.locator('#realization-amount').fill('');await page.locator('#realization-date-confirm').click();assert.equal(await page.locator('#realization-date-dialog').isVisible(),true);assert.equal(await page.locator('#realization-amount').evaluate(e=>e.validity.valid),false);
      await page.locator('#realization-amount').fill(amount);await page.locator('#realization-date-confirm').click();await page.locator('#entry-dialog').waitFor({state:'hidden'});await row.getByText('Confirmado',{exact:true}).waitFor();assert.match(await row.innerText(),new RegExp(amount));
    }
    const totals=await api('/statement/'+month+'?account_id='+origin);assert.equal((totals.summary??totals.totals).final,8525);
    console.log('APROVADO: pop-up altera valor de despesa/receita/transferência/recorrência, cancela sem gravar e recusa terceira casa decimal.');
    // Upload somente deCSV criado em memória, na fixture fictícia.
    async function openImport(){await page.locator('#menu-open').click();await page.locator('[data-menu-action="import"]').click();await page.locator('#import-dialog').waitFor();}
    await openImport();const br=day;const csv='data;tipo;conta;descricao;valor;id_externo\n'+br+';despesa;Banco lote QA;CSV recuperável QA;1,25;recuperacao-popup-qa\n';
    await page.locator('#import-file').setInputFiles({name:'ficticio-qa.csv',mimeType:'text/csv',buffer:Buffer.from(csv,'utf8')});await page.locator('#import-source').fill('fixture-lote-10027');await page.locator('#import-account').selectOption(String(origin));await page.locator('#import-preview-button').click();await page.locator('#import-preview tbody tr').waitFor();console.log('IMPORT PREVIEW',await page.locator('#import-preview').innerText());await page.locator('#import-preview tbody input[type=checkbox]:checked').waitFor();
    let commitCalls=0,blockResults=true;await page.route('**/imports/commit',async route=>{commitCalls++;const response=await route.fetch();assert.equal(response.status(),201);await route.abort('failed');});await page.route('**/imports/result?*',route=>blockResults?route.abort('failed'):route.continue());
    await page.locator('#import-commit-button').click();await page.locator('#import-recovery-message').filter({hasText:'tentativa foi preservada'}).waitFor();assert.equal(await page.locator('#import-preview-button').isDisabled(),true);assert.equal(await page.locator('#import-commit-button').isDisabled(),true);assert.equal(commitCalls,1);
    const marker=await page.evaluate(key=>JSON.parse(localStorage.getItem(key)),'terakron.import.pending:'+ws);assert.deepEqual(Object.keys(marker).sort(),['count','preview_id']);assert.equal(marker.count,1);
    blockResults=false;await page.reload();await page.locator('#menu-open').waitFor();await openImport();await page.locator('#import-message').filter({hasText:'Importação já concluída: 1'}).waitFor();assert.equal(commitCalls,1);assert.equal(await page.locator('#import-recovery').isVisible(),false);assert.equal(await page.locator('#import-file').inputValue(),'');assert.equal(await page.evaluate(key=>localStorage.getItem(key),'terakron.import.pending:'+ws),null);
    console.log('APROVADO: importação gravada com resposta perdida, resultado indisponível, recarga da página e recuperação do mesmo lote sem segundoPOST; formulário limpo e mensagem mantida.');
  } finally {
    if (browser) await browser.close();
    output.close();
    fixture.stdin.end();
  }
}

main().catch(error => { console.error(error.stack || error.message); process.exitCode = 1; });
