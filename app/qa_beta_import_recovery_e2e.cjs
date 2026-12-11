const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { readFile } = require('node:fs/promises');
const path = require('node:path');
const readline = require('node:readline');
const { chromium } = require('playwright');

async function main() {
  const fixture = spawn(process.argv[2], ['-B', path.join(__dirname, 'qa_beta_browser_10045.py'),
    '--emitir-convite-ficticio'], {stdio:['pipe','pipe','inherit']});
  const output = readline.createInterface({input:fixture.stdout});
  let browser;
  try {
    const [line] = await Promise.race([
      once(output, 'line'), once(fixture, 'exit').then(code => { throw new Error('Fixture saiu: ' + code); }),
    ]);
    const {qa_url, user, password} = JSON.parse(line);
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
    page.on('console',m=>console.log('BROWSER',m.text()));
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
    await page.goto(qa_url);
    await page.locator('#alias').fill(user);
    await page.locator('#password').fill(password);
    const [login]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/beta/login')),page.locator('#access-submit').click()]);
    const ws=(await login.json()).workspace,base='/api/workspaces/'+ws;
    await page.locator('#release-notice').getByRole('button',{name:'Fechar novidades'}).click();
    const today=new Date(),day=[today.getFullYear(),String(today.getMonth()+1).padStart(2,'0'),String(today.getDate()).padStart(2,'0')].join('-'),month=day.slice(0,7);
    async function api(route,data,status=201){const reply=await page.evaluate(async({path,data})=>{const r=await fetch(path,data===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});return {status:r.status,text:await r.text()};},{path:base+route,data:data===undefined?undefined:{request_key:crypto.randomUUID(),...data}});assert.equal(reply.status,data===undefined?200:status,reply.text);return JSON.parse(reply.text);}

    await api('/accounts',{name:'Banco lote QA',amount:'100',initial_day:'2026-01-01',account_type:'unclassified'});const origin=(await api('/accounts'))[0].id;await page.reload();await page.locator('#new-entry:not([disabled])').waitFor();
    // Upload somente deCSV criado em memória, na fixture fictícia.
    async function openImport(){await page.locator('#menu-open').click();await page.locator('[data-menu-action="import"]').click();await page.locator('#import-dialog').waitFor();}
    await openImport();const br=day;const csv='data;tipo;conta;descricao;valor;estado;id_externo\n'+br+';despesa;Banco lote QA;CSV recuperável QA;1,25;confirmado;recuperacao-popup-qa\n';
    await page.locator('#import-file').setInputFiles({name:'ficticio-qa.csv',mimeType:'text/csv',buffer:Buffer.from(csv,'utf8')});await page.locator('#import-source').fill('fixture-lote-10027');await page.locator('#import-account').selectOption(String(origin));console.log('READ',await page.locator('#import-file').evaluate(async e=>await Promise.race([e.files[0].text(),new Promise(resolve=>setTimeout(()=>resolve('TIMEOUT'),2000))])));console.log('FILE',await page.locator('#import-file').evaluate(e=>[e.files.length,e.files[0]?.size,e.value]),'SOURCE',await page.locator('#import-source').inputValue());await page.locator('#import-preview-button').evaluate(e=>e.addEventListener('click',()=>console.log('PREVIEW CLICK')));const responsePromise=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));await page.locator('#import-preview-button').click();try{const response=await responsePromise;console.log('PREVIEW RESPONSE',response.status(),await response.text());}catch(error){console.log('IMPORT DIALOG',await page.locator('#import-dialog').innerText(),await page.locator('#import-file').evaluate(e=>[e.files.length,e.disabled]),await page.locator('#import-preview-button').isDisabled());throw error;}await page.locator('#import-preview tbody tr').waitFor();console.log('IMPORT PREVIEW',await page.locator('#import-preview').innerText());await page.locator('#import-preview tbody input[type=checkbox]:checked').waitFor();
    let resumeCommit;
    const committing = new Promise(resolve=>{resumeCommit=resolve;});
    let commitCalls=0,blockResults=true;await page.route('**/imports/commit',async route=>{commitCalls++;await committing;const response=await route.fetch();assert.equal(response.status(),201);await route.abort('failed');});await page.route('**/imports/result?*',route=>blockResults?route.abort('failed'):route.continue());
    await page.locator('#import-commit-button').click();
    const discard = page.locator('#import-recovery-discard');
    await page.waitForFunction(()=>document.querySelector('#import-recovery-discard').disabled);
    assert.equal(await page.evaluate(key=>JSON.parse(localStorage.getItem(key)).count,'terakron.import.pending:'+ws),1);
    resumeCommit();
    await page.locator('#import-recovery-message').filter({hasText:'tentativa foi preservada'}).waitFor();assert.equal(await page.locator('#import-preview-button').isDisabled(),true);assert.equal(await page.locator('#import-commit-button').isDisabled(),true);assert.equal(commitCalls,1);
    await page.waitForFunction(()=>!document.querySelector('#import-recovery-discard').disabled);
    const marker=await page.evaluate(key=>JSON.parse(localStorage.getItem(key)),'terakron.import.pending:'+ws);assert.deepEqual(Object.keys(marker).sort(),['count','preview_id']);assert.equal(marker.count,1);
    blockResults=false;await page.reload();await page.locator('#new-entry:not([disabled])').waitFor();await openImport();await page.locator('#import-message').filter({hasText:'Importação já concluída: 1'}).waitFor();assert.equal(commitCalls,1);assert.equal(await page.locator('#import-recovery').isVisible(),false);assert.equal(await page.locator('#import-file').inputValue(),'');assert.equal(await page.evaluate(key=>localStorage.getItem(key),'terakron.import.pending:'+ws),null);
    console.log('APROVADO: importação gravada com resposta perdida, resultado indisponível, recarga da página e recuperação do mesmo lote sem segundoPOST; formulário limpo e mensagem mantida.');
    await page.unroute('**/imports/commit');
    const before=await api('/accounts');
    const conference='data;tipo;conta;descricao;valor;estado;data_conferencia;id_externo\n'+day+';despesa;Banco lote QA;CSV recuperável QA;1,25;conciliado;'+day+';conferencia-popup-qa\n';
    await page.locator('#import-file').setInputFiles({name:'conferencia-ficticia.csv',mimeType:'text/csv',buffer:Buffer.from(conference,'utf8')});
    await page.locator('#import-source').fill('fixture-conferencia-10027');await page.locator('#import-account').selectOption(String(origin));await page.locator('#import-preview-button').click();
    await page.locator('#import-preview tbody tr[data-line]').waitFor();await page.getByRole('button',{name:/Comparar linha/}).click();
    await page.getByRole('button',{name:'Vincular e conciliar',exact:true}).waitFor();assert.equal(await page.locator('#import-comparison-proof').inputValue(),day);
    await page.getByRole('button',{name:'Vincular e conciliar',exact:true}).click();await page.locator('#import-comparison-close').click();
    await page.locator('#import-commit-button').click();await page.locator('#import-message').filter({hasText:/Importação concluída/}).waitFor();
    assert.deepEqual(await api('/accounts'),before);
    console.log('APROVADO: conciliação pelo comparador aceita data ISO válida, vincula realizado existente e preserva saldo sem segundo lançamento.');
    if(process.argv.includes('--recovery-only'))return;

    const draft = 'data;tipo;conta;descricao;valor\n2026-02-05;despesa;Banco lote QA;Data revisada QA;10,00\n';
    await page.locator('#import-file').setInputFiles({name:'datas-qa.csv',mimeType:'text/csv',buffer:Buffer.from(draft)});
    await page.locator('#import-preview-button').click();
    await page.getByRole('button',{name:'Corrigir linha 2'}).click();
    const review=page.locator('#entry-dialog');
    const openReview=async()=>page.getByRole('button',{name:'Corrigir linha 2'}).click();
    const correctedDate=review.locator('[name=day]');
    const description=review.locator('[name=description]');
    const apply=review.getByRole('button',{name:'Aplicar e conferir',exact:true});
    const row=page.locator('#import-preview tbody tr[data-line="2"]');
    const previewRoute='**/imports/preview';
    const simulateFailure=(route,message)=>route.fulfill({status:503,json:{error:message,code:'901'}});
    const applied=async()=>{
      const [response]=await Promise.all([
        page.waitForResponse(response=>response.url().endsWith('/imports/preview')),
        apply.click()
      ]);
      assert.equal(response.status(),200,await response.text());
      await review.waitFor({state:'hidden'});
    };

    let finishValidation, validationStarted;
    const validationPending=new Promise(resolve=>{validationStarted=resolve;});
    const allowFailure=new Promise(resolve=>{finishValidation=resolve;});
    await page.route(previewRoute,async route=>{
      validationStarted(route.request().postDataJSON());
      await allowFailure;
      await simulateFailure(route,'Falha temporária ao conferir QA.');
    },{times:1});
    await correctedDate.fill('2026-02-06');
    await description.fill('Rascunho mantido QA');
    await apply.click();
    try{
      const request=await Promise.race([validationPending,new Promise((_,reject)=>
        setTimeout(()=>reject(Error('A revisão não enviou a data editada.')),5000).unref())]);
      assert.equal(request.corrections[0].values.data,'06/02/2026');
      assert(await apply.isDisabled());
    }finally{finishValidation();}
    await review.getByText(/Falha temporária ao conferir QA/).waitFor();
    assert.equal(await correctedDate.inputValue(),'2026-02-06');
    assert.equal(await description.inputValue(),'Rascunho mantido QA');
    assert.match(await row.innerText(),/05\/02\/2026/);
    assert.deepEqual(await api('/accounts'),before);
    console.log('APROVADO: a conferência bloqueia novo envio enquanto aguarda e preserva o rascunho após falha.');

    let catalogRequests=0;
    await page.route('**/accounts',route=>{
      catalogRequests++;
      if(catalogRequests===1)return simulateFailure(route,'Falha de catálogo QA.');
      return route.continue();
    });
    await page.evaluate(()=>window.dispatchEvent(new CustomEvent('terakron:catalog-changed')));
    await apply.click();
    await review.getByText(/Falha de catálogo QA/).waitFor();
    assert.equal(await description.inputValue(),'Rascunho mantido QA');
    await applied();
    assert.equal(catalogRequests,2);
    await page.unroute('**/accounts');
    assert.match(await row.innerText(),/06\/02\/2026/);
    assert.match(await row.innerText(),/Rascunho mantido QA/);
    assert.deepEqual(await api('/accounts'),before);
    console.log('APROVADO: a revisão repete a consulta de catálogo após falha e preserva os lançamentos.');

    await page.locator('#import-back').click();
    await page.locator('#import-dialog').waitFor({state:'hidden'});
    await openImport();
    await page.waitForFunction(()=>!document.querySelector('#import-commit-button').disabled);
    await openReview();
    assert.equal(await correctedDate.inputValue(),'2026-02-06');
    assert.equal(await description.inputValue(),'Rascunho mantido QA');
    await review.getByText('Dados complementares',{exact:true}).click();
    const restore=review.getByRole('button',{name:'Usar linha original'});
    await description.fill('Alteração ainda não aplicada QA');
    await page.route(previewRoute,route=>simulateFailure(route,'Falha temporária ao usar linha original QA.'),{times:1});
    await restore.click();
    await review.getByText(/Falha temporária ao usar linha original QA/).waitFor();
    assert.equal(await description.inputValue(),'Alteração ainda não aplicada QA');
    assert.match(await row.innerText(),/Rascunho mantido QA/);
    assert(await page.locator('#import-commit-button').isDisabled());
    const [resetResponse]=await Promise.all([
      page.waitForResponse(response=>response.url().endsWith('/imports/preview')),
      restore.click()
    ]);
    assert.equal(resetResponse.status(),200);
    await review.waitFor({state:'hidden'});
    await page.locator('#import-filter').selectOption('all');
    assert.equal(await row.locator('[data-import-field=descricao] button').textContent(),'Data revisada QA');
    assert.match(await row.innerText(),/05\/02\/2026/);
    assert.equal(await row.locator('input[data-line]').isChecked(),false);
    assert.deepEqual(await api('/accounts'),before);
    console.log('APROVADO: reabrir a importação preserva a revisão aplicada e restaurar a linha recupera os dados do arquivo.');
  } finally {
    if (browser) await browser.close();
    output.close();
    fixture.stdin.end();
  }
}

main().catch(error => { console.error(error.stack || error.message); process.exitCode = 1; });
