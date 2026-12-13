const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { readFile } = require('node:fs/promises');
const path = require('node:path');
const readline = require('node:readline');
const { chromium } = require('playwright');

async function main() {
  const fixture = spawn(process.env.TERAKRON_QA_PYTHON, [
    '-B', path.join(process.env.TERAKRON_QA_STAGE || __dirname, 'qa_beta_browser_10045.py'), '--emitir-convite-ficticio','--local-layout-qa',
    ...(process.argv.some(flag=>['--export-invoice-period','--import-choices-auto'].includes(flag))?['--downloads-qa']:[]),
    ...(process.argv.includes('--support-operator-qa')?['--support-operator-qa']:[]),
    ...(process.argv.includes('--analysis-investment-icons')?['--investimentos']:[]),
    ...(process.argv.some(value=>['--investment-checking-portfolio','--investment-cash-operations','--investment-valuation-history','--investment-ticker-review','--investment-history-note','--investment-history-cancel','--investment-note-progress','--investment-read-order','--institution-icons','--analytical-dashboard'].includes(value))?['--investimentos']:[]),
  ], {stdio:['pipe','pipe','inherit']});
  const output = readline.createInterface({input:fixture.stdout});
  let browser;
  try {
    const [line] = await Promise.race([
      once(output, 'line'), once(fixture, 'exit').then(code => { throw Error('Fixture encerrada '+code); }),
    ]);
    const {qa_url,user,password} = JSON.parse(line);
    const executablePath=process.env.TERAKRON_QA_BROWSER_EXECUTABLE;
    browser = await chromium.launch(executablePath?{executablePath}:{channel:'msedge'});
    const desktopWidth=process.argv.some(flag=>['--import-warning-layout','--import-help-captures'].includes(flag))?1680:1200;
    const context = await browser.newContext({viewport:{width:process.argv.includes('--mobile')?390:desktopWidth,height:process.argv.includes('--short-window')?520:800},
      hasTouch:process.argv.includes('--mobile')&&process.argv.includes('--import-conference-finance-day'),
      deviceScaleFactor:(process.argv.includes('--import-help-captures')||process.argv.includes('--capture-10074'))&&!process.argv.includes('--mobile')?2:1,
      timezoneId:process.argv.some(arg=>['--import-conference-finance-day','--audit-session-reset'].includes(arg))?'Pacific/Kiritimati':undefined});
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.stack||error.message));
    page.setDefaultTimeout(12000);
    await page.goto(new URL('/entrar',qa_url).href);
    await page.locator('#alias').fill(user);
    await page.locator('#password').fill(password);
    await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}
    if(process.argv.includes('--import-ai-config')||process.argv.includes('--goal-notices')){await page.locator('#import-statement').waitFor({state:'visible'});if(await page.getByRole('button',{name:'Fechar novidades'}).isVisible())await page.getByRole('button',{name:'Fechar novidades'}).click();}
    else {await page.locator('#import-statement').waitFor({state:'visible'});if(await page.getByRole('button',{name:'Fechar novidades'}).isVisible())await page.getByRole('button',{name:'Fechar novidades'}).click();}

    if(process.argv.includes('--invoice-balance-check')){
      const card=await page.evaluate(async()=>{
        const base='/api/workspaces/'+workspace;
        const bank=await api(base+'/accounts',{
          request_key:'invoice-check-bank',name:'Banco QA',initial_day:'2026-01-01',amount:'1000',account_type:'unclassified'
        });
        const data={name:'Cartão QA',limit:'1000',initial_balance:'0',opening_due:'',
          payment_account_id:bank.id,closing_day:10,due_day:20,closing_policy:'next'};
        const quote=await api(base+'/card-preview',{...data,request_key:crypto.randomUUID()});
        return api(base+'/cards',{...data,request_key:crypto.randomUUID(),expected_signature:quote.signature});
      });
      await page.evaluate(()=>loadLists(true));
      await page.locator('#show-cards').click();
      await page.locator('#card-select').selectOption(String(card.card_id));
      await page.locator('#import-card-purchases').click();
      const csv='Fatura\nPESSOA FICTICIA - 9001\nData;Histórico;;Valor (US$);Valor (R$)\n'+
        '01/11/2026;SALDO ANTERIOR;;0,00;100,00\n'+
        '01/11/2026;PAGAMENTO;;0,00;-60,00\n'+
        '02/11/2026;Compra exterior QA 2/3;;10,00;54,31\n'+
        '03/11/2026;Estorno QA;;0,00;-9,50\n'+
        '04/11/2026;Tarifa QA;;0,00;3,20\n'+
        'Total da fatura em Real:;;;;88,02\n';
      await page.locator('#import-file').setInputFiles({name:'fatura-qa.csv',mimeType:'text/csv',buffer:Buffer.from(csv)});
      await page.locator('#import-preview-button').click();
      await page.locator('#import-preview .import-line-warning').filter({
        hasText:'total declarado da fatura diverge dos lançamentos reconhecidos em R$ 0,01'
      }).waitFor();
      assert.equal(await page.locator('#import-preview tr[data-line]').count(),4);
      assert.deepEqual(errors,[]);
      console.log('PASS: invoice total difference is visible without adding the opening or total rows');
      return;
    }
    if(process.argv.includes('--statement-balance-check')){
      const bank=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/accounts',{
        request_key:'balance-check-browser',name:'Banco QA',initial_day:'2026-01-01',amount:'1000',account_type:'unclassified'
      }));
      await page.evaluate(()=>loadLists(true));
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bank.id));
      const csv='Data;Histórico;Documento;Valor;Saldo\n'+
        '01/10/2026;Saldo anterior;-;;-25,00\n'+
        '02/10/2026;Crédito QA;101;50,00;25,00\n'+
        '03/10/2026;Tarifa QA;102;-25,00;0,00\n'+
        '04/10/2026;Saldo final;-;;0,01\n';
      await page.locator('#import-file').setInputFiles({
        name:'saldo-qa.csv',mimeType:'text/csv',buffer:Buffer.from(csv)
      });
      await page.locator('#import-preview-button').click();
      await page.locator('#import-preview .import-line-warning').filter({hasText:'divergem dos lançamentos reconhecidos em R$ 0,01'}).waitFor();
      assert.equal(await page.locator('#import-preview tr[data-line]').count(),2);
      console.log('PASS: statement difference is visible in the preview and balance rows stay non-importable');
      return;
    }
    if(process.argv.includes('--goal-notices')){
      const setup=await page.evaluate(async()=>{
        const base='/api/workspaces/'+workspace;
        const bank=(await api(base+'/accounts',{request_key:'goal-ui-bank-qa',name:'Banco QA',initial_day:'2025-01-01',amount:'10000',account_type:'unclassified'})).id;
        const category=(await api(base+'/categories',{request_key:'goal-ui-cat-qa',kind:'expense',name:'Alimentação QA',parent_id:null})).id;
        await api(base+'/budget',{request_key:'goal-ui-budget-qa',category_id:category,month:'2026-10',scope:'month',amount:'1000'});
        const common={account_id:bank,category_id:category,kind:'expense',day:'2026-10-10',description:'Mercado QA'};
        await api(base+'/movements',{...common,request_key:'goal-ui-first-qa',amount:'790'});
        await api(base+'/movements',{...common,request_key:'goal-ui-near-qa',amount:'20'});
        return common;
      });
      const toast=page.locator('#goal-notice-toast');await toast.waitFor({state:'visible'});
      assert.match(await toast.innerText(),/81%/);
      await toast.getByRole('button',{name:'Fechar aviso da meta'}).click();await toast.waitFor({state:'hidden'});
      await page.evaluate(common=>api('/api/workspaces/'+workspace+'/movements',{...common,request_key:'goal-ui-near-qa',amount:'20'}),setup);
      assert.equal(await toast.isVisible(),false);
      await page.evaluate(common=>api('/api/workspaces/'+workspace+'/movements',{...common,request_key:'goal-ui-reach-qa',amount:'190'}),setup);
      await toast.waitFor({state:'visible'});assert.match(await toast.innerText(),/100%/);
      await page.screenshot({path:path.join(__dirname,'goal-notice-'+(process.argv.includes('--mobile')?'mobile':'desktop')+'.png')});
      await toast.getByRole('button',{name:'Ver meta'}).click();
      assert.equal(await page.locator('#budget-month').inputValue(),'2026-10');
      await page.locator('#budget-table').waitFor({state:'visible'});
      await toast.getByRole('button',{name:'Fechar aviso da meta'}).click();
      await page.evaluate(async common=>{
        const base='/api/workspaces/'+workspace;
        const category=(await api(base+'/categories',{request_key:'goal-import-ui-category',kind:'expense',name:'Importação metas QA',parent_id:null})).id;
        await api(base+'/budget',{request_key:'goal-import-ui-budget',category_id:category,month:'2026-10',scope:'month',amount:'1000'});
        await api(base+'/movements',{...common,category_id:category,request_key:'goal-import-ui-before',amount:'790'});
      },setup);
      await page.locator('#show-ledger').click();await page.locator('#import-statement').click();
      await page.locator('#import-file').setInputFiles({name:'meta-importada.csv',mimeType:'text/csv',buffer:Buffer.from('data;descricao;tipo;valor;conta;estado;categoria\n2026-10-11;Mercado importado QA;Despesa;20;Banco QA;Realizado;Importação metas QA\n')});
      await page.locator('#import-preview-button').click();await page.locator('#import-select-valid').click();
      await page.locator('#import-commit-button').click();await toast.waitFor({state:'visible'});
      assert.match(await toast.innerText(),/Importação metas QA/);assert.match(await toast.innerText(),/81%/);
      await toast.getByRole('button',{name:'Fechar aviso da meta'}).click();
      await page.evaluate(async common=>{
        const base='/api/workspaces/'+workspace;
        const category=(await api(base+'/categories',{request_key:'goal-zero-ui-category',kind:'expense',name:'Limite zero QA',parent_id:null})).id;
        await api(base+'/budget',{request_key:'goal-zero-ui-budget',category_id:category,month:'2026-10',scope:'month',amount:'0'});
        await api(base+'/movements',{...common,category_id:category,request_key:'goal-zero-ui-expense',amount:'1'});
      },setup);
      await toast.waitFor({state:'visible'});assert.match(await toast.innerText(),/limite zero/);assert.doesNotMatch(await toast.innerText(),/NaN|Infinity/);
      assert.deepEqual(errors,[]);console.log('PASS: bank/import visible milestones and zero ceiling without invalid percentage');return;
    }
    if(process.argv.includes('--import-ai-config')){
      await page.evaluate(()=>api('/api/workspaces/'+workspace+'/accounts',{request_key:'ai-bank-browser',name:'Banco QA',initial_day:'2026-01-01',amount:'1000',account_type:'unclassified'}));
      await page.locator('#import-statement').click();
      await page.getByText('Configurações da importação',{exact:true}).click();
      const option=page.locator('#import-ai');
      assert.equal(await option.isChecked(),false);
      await option.check();
      await page.waitForFunction(()=>document.querySelector('#import-ai-status').textContent==='IA ativada.');
      await page.reload();
      await page.locator('#import-statement').click();
      await page.getByText('Configurações da importação',{exact:true}).click();
      await page.waitForFunction(()=>document.querySelector('#import-ai-status').textContent==='IA ativada.');
      assert.equal(await option.isChecked(),true);
      await option.uncheck();
      await page.waitForFunction(()=>document.querySelector('#import-ai-status').textContent.includes('desativada'));
      await page.screenshot({path:path.join(__dirname,'ia-config-'+(process.argv.includes('--mobile')?'mobile':'desktop')+'.png')});
      await option.check();
      await page.waitForFunction(()=>document.querySelector('#import-ai-status').textContent==='IA ativada.');
      await page.evaluate(async()=>{
        const base='/api/workspaces/'+workspace;
        for(const [i,name] of ['PET QA','Carro QA'].entries())await api(base+'/categories',{request_key:'ai-browser-category-'+i,kind:'expense',name,parent_id:null});
        const text='Data;Descrição;Tipo;Valor;Conta;Categoria\n'+Array.from({length:6},(_,i)=>`${i+1}/11/2026;${i<3?'clinica veterinaria consulta animal':'oficina mecanica reparo automovel'};Despesa;10,00;Banco QA;${i<3?'PET QA':'Carro QA'}\n`).join('');
        const content=btoa(unescape(encodeURIComponent(text)));
        const preview=await api(base+'/imports/preview',{filename:'treino.csv',source:'ai-browser-train',content});
        if(preview.rows.some(row=>row.errors.length))throw Error('Fixture de treino inválida');
        await api(base+'/imports/commit',{preview_id:preview.preview_id,lines:preview.rows.map(row=>row.line),allow_duplicates:false});
      });
      await page.locator('#import-file').setInputFiles({name:'ai-new.csv',mimeType:'text/csv',buffer:Buffer.from('Data;Descrição;Tipo;Valor;Conta\n20/11/2026;consulta clinica veterinaria exemplo;Despesa;15,00;Banco QA\n')});
      await page.locator('#import-preview-button').click();
      await page.getByRole('button',{name:'Usar sugestão',exact:true}).waitFor();
      const [aiAccepted]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),page.getByRole('button',{name:'Usar sugestão',exact:true}).click()]);
      assert.equal((await aiAccepted.json()).rows[0].classification,'PET QA');
      await page.getByRole('button',{name:'Usar sugestão',exact:true}).waitFor({state:'hidden'});

      await page.screenshot({path:path.join(__dirname,'ia-suggestion-'+(process.argv.includes('--mobile')?'mobile':'desktop')+'.png')});
      if(process.argv.includes('--manual-ai')){
        await page.locator('#import-back').click();
        const aiAccounts=await page.evaluate(async()=>{
          const base='/api/workspaces/'+workspace;
          const banks=await api(base+'/accounts');
          const bank=(Array.isArray(banks)?banks:banks.rows).find(r=>r.name==='Banco QA');
          const card={name:'Cartão IA QA',limit:'1000',initial_balance:'0',opening_due:'',payment_account_id:bank.id,closing_day:10,due_day:20,closing_policy:'next'};
          const quoted=await api(base+'/card-preview',{...card,request_key:crypto.randomUUID()});
          const created=await api(base+'/cards',{...card,request_key:crypto.randomUUID(),expected_signature:quoted.signature});
          await loadLists(true);await refresh();
          return {bank:bank.id,card:created.card_id};
        });
        for(const [button,dialogId,panelId] of [['#new-entry','#entry-dialog','#entry-ai'],['#new-card-purchase','#purchase-dialog','#purchase-ai']]){
          if(dialogId==='#purchase-dialog')await page.locator('#show-cards').click();
          await page.locator(button).click();
          const modal=page.locator(dialogId),panel=page.locator(panelId);
          await panel.waitFor({state:'visible'});
          await modal.locator('[name=description]').fill('consulta clinica veterinaria exemplo');
          await modal.locator('[name=amount]').fill('37,65');
          const ask=panel.getByRole('button',{name:'Sugerir categoria com IA'});
          let releaseResponse, responseReady;
          const held=new Promise(resolve=>{releaseResponse=resolve;});
          const ready=new Promise(resolve=>{responseReady=resolve;});
          await page.route('**/imports/ai-suggest',async route=>{
            const response=await route.fetch();
            responseReady();
            await held;
            await route.fulfill({response});
          },{times:1});
          const staleResponse=page.waitForResponse(response=>response.url().endsWith('/imports/ai-suggest'));
          await ask.click();
          try {
            await Promise.race([ready,page.waitForTimeout(10000).then(()=>{throw Error('Resposta de IA não capturada');})]);
            await modal.locator('[name=description]').fill('descrição alterada durante consulta');
          } finally { releaseResponse(); }
          assert.equal(await (await staleResponse).finished(),null);
          await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
          assert.equal(await panel.getByRole('button',{name:'Usar sugestão',exact:true}).count(),0);
          assert.equal(await modal.locator('[name=category_id]').inputValue(),'');
          await modal.locator('[name=description]').fill('consulta clinica veterinaria exemplo');
          const before=await modal.evaluate(d=>Object.fromEntries(new FormData(d.querySelector('form'))));
          await panel.getByRole('button',{name:'Sugerir categoria com IA'}).click();
          await panel.getByRole('button',{name:'Usar sugestão',exact:true}).waitFor();
          assert.equal(await modal.locator('[name=category_id]').inputValue(),'');
          await panel.getByRole('button',{name:'Dispensar',exact:true}).click();
          assert.equal(await modal.locator('[name=category_id]').inputValue(),'');
          await panel.getByRole('button',{name:'Sugerir categoria com IA'}).click();
          await panel.getByRole('button',{name:'Usar sugestão',exact:true}).click();
          assert.match(await modal.locator('[name=category_id] option:checked').textContent(),/PET QA/);
          const after=await modal.evaluate(d=>Object.fromEntries(new FormData(d.querySelector('form'))));
          for(const [key,value] of Object.entries(before))if(key!=='category_id')assert.equal(after[key],value,key);
          await panel.getByRole('button',{name:'Sugerir categoria com IA'}).click();
          assert.match(await panel.innerText(),/já preenchida foi preservada/);
          const bounds=await modal.evaluate(d=>({client:d.clientWidth,scroll:d.scrollWidth}));
          assert(bounds.scroll<=bounds.client+2,bounds);
          await page.screenshot({path:path.join(__dirname,'ia-manual-'+(dialogId==='#entry-dialog'?'banco':'cartao')+'-'+(process.argv.includes('--mobile')?'mobile':'desktop')+'.png')});
          await modal.locator('.close-dialog').click();
        }
        if(process.argv.includes('--manual-ai-review')){
          const editFixtures=await page.evaluate(async accounts=>{
            const base='/api/workspaces/'+workspace+'/';
            const post=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
            const description='consulta clinica veterinaria exemplo';
            await post('movements',{account_id:accounts.bank,kind:'expense',description,amount:'37.65',day:'2026-10-09'});
            const ledger=(await api(base+'statement/2026-10')).rows.find(row=>row.description===description);
            const purchase={card_id:accounts.card,description,amount:'37.65',purchased:'2026-10-09',invoice_month:'2026-10',installments:1,realize:true};
            const quote=await post('card-purchase-preview',purchase);
            const result=await post('card-purchases',{...purchase,expected_signature:quote.signature});
            return {ledger,card:await api(base+'card-purchase/'+result.purchase_id)};
          },aiAccounts);
          for(const [kind,dialogId,panelId] of [['ledger','#entry-dialog','#entry-ai'],['card','#purchase-dialog','#purchase-ai']]){
            await page.evaluate(({kind,item})=>kind==='ledger'?openEntry(item):openCardPurchaseEdit(item),{kind,item:editFixtures[kind]});
            const dialog=page.locator(dialogId),panel=page.locator(panelId);
            const snapshot=()=>dialog.evaluate(element=>Object.fromEntries(new FormData(element.querySelector('form'))));
            const before=await snapshot();
            await panel.getByRole('button',{name:'Sugerir categoria com IA'}).click();
            await panel.getByRole('button',{name:'Usar sugestão',exact:true}).click();
            assert.match(await dialog.locator('[name=category_id] option:checked').textContent(),/PET QA/);
            const after=await snapshot();
            for(const [key,value] of Object.entries(before))if(key!=='category_id')assert.equal(after[key],value,key);
            await dialog.locator('.close-dialog').click();
          }
          await page.locator('#show-ledger').click();
          await page.locator('#import-statement').click();
          for(const [name,format,dialogId,panelId] of [
            ['conta-ia.csv','Data;Descrição;Tipo;Valor;Conta\n10/10/2026;consulta clinica veterinaria exemplo;Despesa;37,65;Banco QA\n','#entry-dialog','#entry-ai'],
            ['cartao-ia.csv','Data;Descrição;Tipo;Valor;Conta\n10/10/2026;consulta clinica veterinaria exemplo;Despesa;37,65;Cartão IA QA\n','#purchase-dialog','#purchase-ai'],
          ]){
            await page.locator('#import-file').setInputFiles({name,mimeType:'text/csv',buffer:Buffer.from(format)});
            await page.locator('#import-preview-button').click();
            await page.locator('#import-preview').getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
            const dialog=page.locator(dialogId),panel=page.locator(panelId);
            await panel.getByRole('button',{name:'Sugerir categoria com IA'}).click();
            await panel.getByRole('button',{name:'Usar sugestão',exact:true}).click();
            assert.equal(await dialog.locator('#import-bank-category-path,#import-card-category-path').inputValue(),'PET QA');
            assert.match(await dialog.locator('[name=description]').inputValue(),/veterinaria exemplo/);
            const reviewed=page.waitForResponse(response=>response.url().endsWith('/imports/preview'));
            await dialog.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
            const payload=await (await reviewed).json();
            assert.equal(payload.rows?.find(row=>row.line===2)?.raw?.categoria,'PET QA',JSON.stringify({name,payload}).slice(0,2000));
            if(await dialog.isVisible())await dialog.locator('.close-dialog').click();
            await page.locator('#import-back').click();
            if(name==='conta-ia.csv')await page.locator('#import-statement').click();
          }
        }
        await page.locator('#show-ledger').click();
        await page.evaluate(()=>api('/api/workspaces/'+workspace+'/imports/ai-settings',{enabled:false}));
        await page.locator('#new-entry').click();
        await page.waitForTimeout(400);
        assert.equal(await page.locator('#entry-ai').isVisible(),false);
        await page.locator('#entry-dialog .close-dialog').click();
        if(process.argv.includes('--analysis-ai')){
          await page.evaluate(async()=>{
            const base='/api/workspaces/'+workspace;
            await api(base+'/imports/ai-settings',{enabled:true});
            const banks=await api(base+'/accounts');const bank=(Array.isArray(banks)?banks:banks.rows).find(r=>r.name==='Banco QA');
            const cat=await api(base+'/categories',{request_key:crypto.randomUUID(),kind:'expense',name:'Alimentação IA QA',parent_id:null});
            await api(base+'/budget',{request_key:crypto.randomUUID(),category_id:cat.id,month:'2026-11',scope:'month',amount:'1000'});
            const movement={account_id:bank.id,category_id:cat.id,description:'Mercado IA QA',kind:'expense',day:'2026-11-10'};
            await api(base+'/movements',{...movement,request_key:crypto.randomUUID(),amount:'810'});
            const {day,...planned}=movement;
            await api(base+'/planned',{...planned,expected_day:day,request_key:crypto.randomUUID(),amount:'500'});
          });
          const notice=page.locator('#goal-notice-toast');if(await notice.isVisible())await notice.getByRole('button',{name:'Fechar aviso da meta'}).click();
          await page.locator('#show-dashboard').click();
          await page.evaluate(()=>{
            document.querySelector('#dashboard-start').value='2026-11-01';
            document.querySelector('#dashboard-end').value='2026-11-30';
            document.querySelector('#dashboard-end').dispatchEvent(new Event('change',{bubbles:true}));
          });
          const insights=page.locator('#dashboard-ai');await insights.getByText(/81%/).waitFor();
          const text=await insights.innerText();assert.match(text,/Alimentação IA QA/);assert.match(text,/190,00/);assert.doesNotMatch(text,/131%/);
          assert(await insights.locator('.negative').count()>0);
          await page.screenshot({path:path.join(__dirname,'ia-analises-'+(process.argv.includes('--mobile')?'mobile':'desktop')+'.png')});
          await page.locator('#dashboard-status').selectOption('planned');
          assert.match(await insights.innerText(),/filtro está em Só previsto/);
          await page.evaluate(async()=>{await api('/api/workspaces/'+workspace+'/imports/ai-settings',{enabled:false});window.dispatchEvent(new CustomEvent('terakron:ai-setting-changed',{detail:{workspace,enabled:false}}));});
          assert.equal(await insights.isVisible(),false);
          console.log('PASS: analysis observations use actual 81%, preserve proportional period, exclude 500 planned, negative classes and optional off');
        }
        console.log('PASS: manual bank/card AI accept/discard, filled category and draft preserved, disabled mode hidden, desktop/mobile bounds');
      }
      assert.deepEqual(errors,[]);
      console.log('PASS: AI configuration default, persistence, disable and layout');return;
    }
    if(process.argv.includes('--import-auto-fill-config')){
      await page.evaluate(()=>api('/api/workspaces/'+workspace+'/accounts',{request_key:'auto-bank-qa',name:'Banco teste local',initial_day:'2026-01-01',amount:'1000',account_type:'unclassified'}));
      await page.locator('#import-statement').click();
      const option=page.locator('#import-auto-fill');
      await page.getByText('Configurações da importação',{exact:true}).click();
      assert.equal(await option.isChecked(),false);
      await option.check();
      await page.reload();
      await page.locator('#import-statement').click();
      await page.getByText('Configurações da importação',{exact:true}).click();
      assert.equal(await option.isChecked(),true);
      await page.locator('#import-file').setInputFiles({name:'auto-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('Data;Descrição;Tipo;Valor;Conta\n12/10/2026;Fornecedor Exemplo QA;Despesa;10,00;Banco teste local\n')});
      const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
        page.locator('#import-preview-button').click()]);
      assert.equal(response.status(),200);
      const result=await response.json();
      assert.equal(result.rows[0].contact_accepted,true,JSON.stringify(result.rows[0]));
      assert.equal(await page.locator('#import-preview').getByRole('checkbox',{name:/Confirmar contato|Confirmar categoria|Confirmar descrição/}).count(),0);
      await page.locator('#import-setup > summary').click();
      await option.uncheck();
      await page.waitForFunction(()=>!document.querySelector('#import-auto-fill').disabled);
      await page.reload();
      await page.locator('#import-statement').click();
      assert.equal(await option.isChecked(),false);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: configuração persistente, sem tiques do histórico e autopreenchimento na prévia.');
      return;
    }
    if(process.argv.includes('--analysis-investment-icons')){
      for(const layout of ['standard','integrated','digital','modern','premium']){
        await page.evaluate(value=>document.documentElement.dataset.layout=value,layout);
        await page.locator('#menu-open').click();
        for(const [selector,name] of [['[data-menu-action=dashboard]','analysis'],['[data-menu-action=investments]','investments'],['#show-dashboard','analysis'],['#invest-open','investments']]){
          const icon=page.locator(selector+' svg[data-icon='+name+']');
          assert.equal(await icon.count(),1,{layout,selector});
          const style=await icon.evaluate(node=>({width:getComputedStyle(node).width,height:getComputedStyle(node).height,stroke:getComputedStyle(node).strokeWidth}));
          assert.deepEqual(style,{width:'16px',height:'16px',stroke:'1.6px'});
        }
        await page.locator('#menu-close').click();
      }
      await page.locator('#show-dashboard').click();
      await page.locator('#dashboard-view').waitFor();
      await page.locator('#invest-open').click();
      await page.locator('#investments-view').waitFor();
      assert.deepEqual(errors,[]);
      console.log('APROVADO: ícones de Análises e Investimentos nos cinco layouts, 16 px e traço 1,6 px, com navegação preservada.');
      return;
    }
    if(process.argv.includes('--menu-groups-persist')){
      const groups=page.locator('[data-menu-group]');
      assert.equal(await groups.count(),5);
      const access=await page.locator('#main-menu [data-menu-action]').evaluateAll(nodes=>nodes.map(node=>node.dataset.menuAction));
      await page.locator('#menu-open').click();
      const catalogs=page.locator('[data-menu-group=catalogs]');
      await catalogs.locator(':scope > summary').click();
      await page.waitForFunction(()=>localStorage.getItem('terakron.menu.group.catalogs')==='closed');
      await page.locator('#menu-close').click();
      await page.locator('#menu-open').click();
      assert.equal(await catalogs.evaluate(node=>node.open),false);
      await page.reload();
      await page.locator('#menu-open').click();
      assert.equal(await catalogs.evaluate(node=>node.open),false);
      await catalogs.locator(':scope > summary').focus();
      await page.keyboard.press('Enter');
      await page.waitForFunction(()=>localStorage.getItem('terakron.menu.group.catalogs')==='open');
      await page.reload();
      await page.locator('#menu-open').click();
      assert.equal(await catalogs.evaluate(node=>node.open),true);
      assert.deepEqual(await page.locator('#main-menu [data-menu-action]').evaluateAll(nodes=>nodes.map(node=>node.dataset.menuAction)),access);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: grupos do menu preservam estado após reabrir e recarregar, com todos os acessos.');
      return;
    }
    if(process.argv.includes('--help-10072')||process.argv.includes('--help-10073')||process.argv.includes('--help-10074')){
      const latest=process.argv.includes('--help-10074');
      const newGuide=process.argv.includes('--help-10073');
      const pdf='/tutorial-importacao-'+(latest?'1.0074':newGuide?'1.0073':'1.0072')+'.pdf';
      const topic='/tutorial#classificar-na-previa';
      assert.equal(await page.locator(`a[href="${pdf}"]`).count(),1);
      assert.equal(await page.locator(`a[href="${topic}"]`).count(),1);
      const guide=await page.request.get(new URL(pdf,qa_url).href);
      assert.equal(guide.status(),200);
      assert.equal((await guide.body()).subarray(0,5).toString('ascii'),'%PDF-');
      const prior='/tutorial-importacao-'+(latest?'1.0073':newGuide?'1.0072':'1.0071')+'.pdf';
      assert.equal((await page.request.get(new URL(prior,qa_url).href)).status(),404);
      await page.goto(new URL(topic,qa_url).href);
      const section=page.locator('#classificar-na-previa');
      assert.match(await section.innerText(),/Serviços \/ Manutenção/);
      assert.match(await section.innerText(),/Oficina Exemplo/);
      if(newGuide)assert.match(await section.innerText(),/Regras de preenchimento/);
      if(latest){assert.match(await section.innerText(),/Ignorar por regra/);assert.match(await section.innerText(),/Transferência por regra/);}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a Ajuda abre o PDF ativo e o tutorial de classificação atualizado.');
      return;
    }
    if(process.argv.includes('--import-help-illustrated')){
      const target=page.locator('a[href="/tutorial#importacao-passo-a-passo"]');
      assert.equal(await target.count(),1);
      await page.goto(new URL(await target.getAttribute('href'),qa_url).href);
      const steps=page.locator('#importacao-passo-a-passo .tutorial-example');
      assert.equal(await steps.count(),14);
      await steps.evaluateAll(images=>images.forEach(image=>{image.loading='eager';}));
      await page.waitForFunction(()=>[...document.querySelectorAll('.tutorial-example')]
        .every(img=>img.complete&&img.naturalWidth>0&&img.alt.includes('dados fictícios')));
      const png=await page.request.get(new URL('/tutorial?ilustracao=10',qa_url).href);
      assert.equal(png.status(),200);
      assert.equal(png.headers()['content-type'],'image/png');
      assert.equal((await png.body()).subarray(1,4).toString('ascii'),'PNG');
      const overflow=await page.evaluate(()=>[...document.querySelectorAll('article,table,figure,img')]
        .filter(node=>node.getBoundingClientRect().right>innerWidth)
        .map(node=>[node.id||node.tagName,node.getBoundingClientRect().right]));
      assert.deepEqual(overflow,[]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: Ajuda abre as 14 etapas com imagens, ilustração por HTTPS e sem rolagem lateral.');
      return;
    }
    const {cardId,bankId} = await page.evaluate(async testHistory => {
      const post = (route,data) => api('/api/workspaces/'+workspace+'/'+route,
        {request_key:crypto.randomUUID(),...data});
      const bank = await post('accounts',{name:'Banco teste local',initial_day:'2026-01-01',
        amount:'500',account_type:'checking'});
      await post('categories',{name:'Serviços QA web',kind:'expense'});
      const card = {name:'Cartão teste local',limit:'1000',initial_balance:'0',
        opening_due:'',payment_account_id:bank.id,closing_day:10,due_day:20,closing_policy:'next'};
      const quoted = await post('card-preview',card);
      const created = await post('cards',{...card,expected_signature:quoted.signature});
      if (testHistory) {
        const root=await post('categories',{name:'Alimentação QA',kind:'expense',parent_id:null});
        const child=await post('categories',{name:'Mercado QA',kind:'expense',parent_id:root.id});
        const contact=await post('contacts',{name:'Central QA'});
        await post('movements',{account_id:bank.id,description:'MERCADO CENTRAL 1234',amount:'31.10',
          kind:'expense',day:'2026-10-08',category_id:child.id,contact_id:contact.id});
      }
      if (testHistory==='card') {
        const root=await post('categories',{name:'Compras no cartão QA',kind:'expense',parent_id:null});
        const child=await post('categories',{name:'Mercado do cartão QA',kind:'expense',parent_id:root.id});
        const first=await post('contacts',{name:'Contato do cartão QA'});
        const other=await post('contacts',{name:'Contato de outro cartão QA'});
        await post('contacts',{name:'Contato informado QA'});
        const extra={...card,name:'Outro cartão QA'};
        const extraQuote=await post('card-preview',extra);
        const otherCard=(await post('cards',{...extra,expected_signature:extraQuote.signature})).card_id;
        for(const [target,contact] of [[created.card_id,first],[otherCard,other]]){
          const purchase={card_id:target,description:'MERCADO CENTRAL 9850',amount:'31.10',
            purchased:'2026-10-08',installments:1,realize:true,category_id:child.id,contact_id:contact.id};
          const quote=await post('card-purchase-preview',purchase);
          await post('card-purchases',{...purchase,expected_signature:quote.signature});
        }
      }
      return {cardId:created.card_id,bankId:bank.id};
    },process.argv.includes('--card-import-history')||process.argv.includes('--entry-suggest-history')?'card':process.argv.includes('--import-history-similarity'));
    if(process.argv.includes('--appearance-modern-blue')){
      assert.equal(await page.locator('html').getAttribute('data-theme'),'blue');
      await page.evaluate(async account_id=>{
        await api('/api/workspaces/'+workspace+'/movements',{request_key:crypto.randomUUID(),account_id,
          day:'2026-05-29',kind:'expense',amount:'19.90',description:'Ícones QA'});
        await loadLists(true);
        byId('month').value='2026-05';
        byId('month').dispatchEvent(new Event('change'));
      },bankId);
      const copy=page.getByRole('button',{name:'Copiar Ícones QA',exact:true});
      const remove=page.getByRole('button',{name:'Excluir Ícones QA',exact:true});
      const actions=page.locator('#entries tbody tr').filter({hasText:'Ícones QA'}).locator('.mobile-row-actions > summary');
      if(process.argv.includes('--mobile'))await actions.click();
      await remove.waitFor();
      const rendered=await page.evaluate(()=>{
        const menu=byId('main-menu');
        const styles=()=>['#menu-open','#show-ledger','#export-statement','[aria-label="Copiar Ícones QA"]','[aria-label="Excluir Ícones QA"]'].map(selector=>{
          const icon=document.querySelector(selector+' .appearance-icon');
          const computed=getComputedStyle(icon);
          return [icon.dataset.icon,icon.querySelector('path').getAttribute('d'),computed.strokeWidth,computed.strokeLinecap,computed.strokeLinejoin,icon.getBoundingClientRect().width];
        });
        const combinations=[];
        for(const layout of menu.querySelectorAll('[data-layout-choice]')){
          layout.click();
          for(const theme of menu.querySelectorAll('[data-theme-choice]')){
            theme.click();
            combinations.push(styles());
          }
        }
        menu.querySelector('[data-layout-choice="standard"]').click();
        menu.querySelector('[data-theme-choice="green"]').click();
        return combinations;
      });
      assert.equal(rendered.length,25);
      assert(rendered[0].every(icon=>icon[3]==='square'&&icon[5]>0));
      rendered.forEach(combination=>assert.deepEqual(combination,rendered[0]));
      await copy.press('Enter');
      await page.locator('#entry-dialog').waitFor();
      await page.locator('#entry-dialog').getByRole('button',{name:'Cancelar',exact:true}).click();
      if(process.argv.includes('--mobile')&&!await remove.isVisible())await actions.click();
      await remove.press('Enter');
      await page.locator('#delete-entry-dialog').waitFor();
      await page.reload();
      assert.equal(await page.locator('html').getAttribute('data-theme'),'green');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: Azul inicial, preferência Verde preservada e ícones idênticos nas 25 combinações.');
      return;
    }
    if(process.argv.includes('--shared-day-calendar')){
      await page.evaluate(()=>loadLists(true));
      await page.locator('#show-ledger').click();
      await page.locator('#new-entry').click();
      const entry=page.locator('#entry-dialog');
      const day=entry.locator('[name=day]');
      await day.evaluate(input=>{
        input.value='2026-11-25';input.min='2026-11-24';input.max='2026-11-28';
        input.dataset.calendarEvents='';
        for(const name of ['input','change'])input.addEventListener(name,()=>{input.dataset.calendarEvents+=name+' ';});
      });
      const wrapper=day.locator('..');
      const trigger=wrapper.locator('.month-br-picker');
      const panel=wrapper.locator('.day-br-picker');
      const typed=wrapper.locator('.month-br-text');
      assert.equal(await typed.inputValue(),'25/11/2026');
      await trigger.click();
      await panel.waitFor();
      assert.equal(await panel.getByRole('button',{name:/25 de novembro/}).getAttribute('aria-pressed'),'true');
      assert(await panel.getByRole('button',{name:/29 de novembro/}).isDisabled());
      assert(await panel.getByRole('button',{name:'Próximo mês'}).isDisabled());
      assert(await panel.evaluate(node=>{
        const rect=node.getBoundingClientRect();
        return rect.left>=0&&rect.top>=0&&rect.right<=innerWidth&&rect.bottom<=innerHeight;
      }));
      await page.keyboard.press('ArrowRight');
      await page.keyboard.press('Enter');
      await panel.waitFor({state:'hidden'});
      assert.equal(await typed.inputValue(),'26/11/2026');
      assert.equal(await day.inputValue(),'2026-11-26');
      assert.equal(await day.getAttribute('data-calendar-events'),'input change ');
      await trigger.click();
      await panel.waitFor();
      await page.keyboard.press('Escape');
      await panel.waitFor({state:'hidden'});
      assert(await entry.isVisible());
      assert(await trigger.evaluate(node=>node===document.activeElement));
      await typed.fill('27112026');
      await typed.press('Tab');
      assert.equal(await day.inputValue(),'2026-11-27');
      await entry.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>byId('card-limit').textContent.includes('1.000,00'));
      await page.locator('#new-card-purchase').click();
      const purchase=page.locator('#purchase-dialog');
      const purchased=purchase.locator('[name=purchased]');
      await purchased.evaluate(input=>{input.value='2026-11-25';});
      const purchaseDate=purchased.locator('..'),purchasePanel=purchaseDate.locator('.day-br-picker');
      await purchaseDate.locator('.month-br-picker').click();
      await purchasePanel.getByRole('button',{name:'Próximo mês'}).click();
      await purchasePanel.getByRole('button',{name:/, 1 de dezembro/}).click();
      assert.equal(await purchased.inputValue(),'2026-12-01');
      assert.equal(await purchaseDate.locator('.month-br-text').inputValue(),'01/12/2026');
      assert.equal(await purchase.locator('[name=invoice_month]').locator('..').locator('.day-br-picker').count(),0);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: calendário compartilhado no Extrato e Cartões, limites, formato, teclado e competência preservada.');
      return;
    }
    if(process.argv.includes('--import-description-width')){
      await page.locator('#show-cards').click();
      await page.locator('#import-card-purchases').click();
      await page.getByRole('radio',{name:'Nubank · Cartão de crédito',exact:true}).check();
      await page.locator('#import-account').selectOption({label:'Cartão teste local · Cartão'});
      await page.locator('#import-invoice-month').evaluate(input=>{
        input.value='2026-03';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      await page.locator('#import-file').setInputFiles({name:'fatura-largura-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('date,title,amount\n2026-03-05,Compra fictícia QA,25.70\n')});
      await page.locator('#import-preview-button').click();
      const table=page.locator('#import-preview');
      const description=table.getByRole('textbox',{name:'Editar Descrição da linha 2',exact:true});
      const geometry=()=>description.evaluate(input=>({
        field:input.getBoundingClientRect().width,
        container:input.closest('#import-preview').clientWidth,
      }));
      await description.waitFor();
      const middle=await geometry();
      assert(middle.container>=771&&middle.container<=910&&middle.field>=65,JSON.stringify(middle));
      await description.fill('Compra revisada na tabela QA');
      const [checked]=await Promise.all([page.waitForResponse(reply=>reply.url().endsWith('/imports/preview')),description.press('Tab')]);
      assert.equal((await checked.json()).rows[0].description,'Compra revisada na tabela QA');
      for(const w of [1680,390]){
        await page.setViewportSize({width:w,height:800});
        await page.waitForFunction(width=>window.innerWidth===width,w);
        const size=await geometry();
        assert(size.field>=65,JSON.stringify([w,size]));
      }
      await page.setViewportSize({width:390,height:640});
      await table.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      await page.locator('#purchase-dialog').waitFor();
      assert.deepEqual(errors,[]);
      console.log('APROVADO: descrição visível em 1200, 1680 e 390 px e revisão acessível a 390 × 640 px.');
      return;
    }
    if(process.argv.includes('--wealth-history-cancel-query')){
      await page.evaluate(()=>{
        const original=window.fetch,marker=byId('wealth-history-chart').dataset;
        let query=0;
        window.fetch=(input,options)=>{
          if(String(input).includes('/wealth-history?')&&++query%2){
            marker.pending=String(query);
            return new Promise((resolve,reject)=>{
              options.signal?.addEventListener('abort',()=>{
                marker.canceled=marker.pending;reject(options.signal.reason);
              },{once:true});
            });
          }
          return original(input,options);
        };
      });
      const dialog=page.locator('#wealth-history-dialog'),chart=dialog.locator('#wealth-history-chart');
      const open=page.getByRole('button',{name:'Evolução patrimonial',exact:true});
      await open.click();
      await page.waitForFunction(()=>byId('wealth-history-chart').dataset.pending==='1');
      await dialog.getByRole('button',{name:'Consultar',exact:true}).click();
      assert.equal(await chart.getAttribute('data-canceled'),'1');
      await dialog.getByText('Evolução consolidada das contas registradas.',{exact:true}).waitFor();
      await dialog.getByRole('button',{name:'Consultar',exact:true}).click();
      await page.waitForFunction(()=>byId('wealth-history-chart').dataset.pending==='3');
      await page.keyboard.press('Escape');
      await page.waitForFunction(()=>byId('wealth-history-chart').dataset.canceled==='3');
      assert.equal(await chart.evaluate(node=>node.wealthRows),undefined);
      await page.locator('#show-budget').click();
      await page.waitForLoadState('networkidle');
      await page.evaluate(()=>{
        const original=window.fetch,marker=byId('budget-balance-dialog').dataset;
        let first=true;
        window.fetch=(input,options)=>{
          if(first&&/\/budget\/\d{4}-\d{2}$/.test(String(input))){
            first=false;marker.query='pending';
            return new Promise((resolve,reject)=>{
              options.signal?.addEventListener('abort',()=>{
                marker.query='aborted';reject(options.signal.reason);
              },{once:true});
            });
          }
          return original(input,options);
        };
      });
      const balance=page.locator('#budget-balance-dialog'),balanceOpen=page.locator('#budget-balance-open');
      await balanceOpen.click();
      await page.waitForFunction(()=>byId('budget-balance-dialog').dataset.query==='pending');
      await page.keyboard.press('Escape');
      await page.waitForFunction(()=>byId('budget-balance-dialog').dataset.query==='aborted');
      await balanceOpen.click();
      await balance.getByText(/Orçado e realizado do mês/).waitFor();
      assert.equal(await balance.locator('#budget-balance-table tbody tr').count(),3);
      assert(await balance.locator('#budget-comparison-chart svg').isVisible());
      assert.deepEqual(errors,[]);
      console.log('APROVADO: evolução patrimonial e balanço do orçamento cancelam consultas descartadas.');
      return;
    }
    if(process.argv.includes('--template-keeps-manual-draft')){
      await page.route('**/entry-templates?*',route=>{
        const scope=new URL(route.request().url()).searchParams.get('scope');
        return route.fulfill({status:200,json:{rows:[{id:1,description:'Modelo QA',fields:scope==='card'
          ? {card_id:cardId,amount:'99.00',installments:1,repetition:'single'} : {account_id:bankId,kind:'expense',amount:'99.00'}}]}});
      });
      await page.evaluate(()=>loadLists(true));
      for(const [open,selector] of [['#new-entry','#entry-dialog'],['#new-card-purchase','#purchase-dialog']]){
        if(open==='#new-card-purchase')await page.locator('#show-cards').click();
        await page.locator(open).click();
        const dialog=page.locator(selector),amount=dialog.locator('[name=amount]');
        const description=dialog.locator('[name=description]');
        await amount.fill('35,79');
        await description.fill('Modelo QA');
        const choices=dialog.getByRole('combobox',{name:'Escolher modelo de lançamento'});
        await choices.waitFor();
        await description.press('Tab');
        assert.equal(await amount.inputValue(),'35,79');
        await choices.selectOption('1');
        assert.equal(await amount.inputValue(),'99,00');
        await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: um modelo com descrição igual não substitui o valor digitado antes da busca.');
      return;
    }
    if(process.argv.includes('--invoice-refund-reopen')){
      await page.evaluate(async card_id=>{
        const base='/api/workspaces/'+workspace+'/';
        const post=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
        const input={card_id,description:'Compra para estorno QA',purchased:'2026-05-04',invoice_month:'2026-05',installments:1,amount:'100.00',realize:true};
        const quote=await post('card-purchase-preview',input);
        await post('card-purchases',{...input,expected_signature:quote.signature});
      },cardId);
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!byId('new-card-purchase').disabled);
      const dialog=page.locator('#invoice-refund-dialog');
      const open=description=>page.evaluate(({cardId,description})=>{
        openInvoiceRefund({id:cardId,name:'Cartão teste local'},{due:'2026-05-20'});
        const form=byId('invoice-refund-form');
        form.elements.description.value=description;
        form.elements.day.value='2026-05-12';
        form.elements.amount.value='15,00';
      },{cardId,description});
      let reached,release;
      const started=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-invoice-refund-preview',async route=>{
        const result=await route.fetch();reached(result.status());await held;
        await route.fulfill({response:result}).catch(()=>{});
      },{times:1});
      const quote=dialog.getByRole('button',{name:'Conferir crédito',exact:true});
      try{
        await open('Estorno abandonado QA');await quote.click();
        assert.equal(await started,200);
        await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
        await open('Estorno confirmado QA');await quote.click();
        const confirm=dialog.getByRole('button',{name:'Confirmar crédito',exact:true});
        await confirm.waitFor();
        release();
        const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-invoice-refund')),confirm.click()]);
        assert(saved.ok(),await saved.text());
        assert.equal(saved.request().postDataJSON().description,'Estorno confirmado QA');
        await dialog.waitFor({state:'hidden'});
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a conferência anterior não interfere no novo estorno da fatura.');
      return;
    }
    if(process.argv.includes('--card-edit-reopen')){
      const [first,second]=await page.evaluate(async card_id=>{
        const base='/api/workspaces/'+workspace+'/';
        const post=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
        const rows=[];
        for(const description of ['Compra anterior QA','Compra atual QA']){
          const input={card_id,description,purchased:'2026-05-04',invoice_month:'2026-05',installments:1,amount:'25.00',realize:true};
          const quote=await post('card-purchase-preview',input);
          const {purchase_id}=await post('card-purchases',{...input,expected_signature:quote.signature});
          rows.push(await api(base+'card-purchase/'+purchase_id));
        }
        return rows;
      },cardId);
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!byId('new-card-purchase').disabled);
      const dialog=page.locator('#purchase-dialog'),desc=dialog.locator('[name=description]');
      let notify,release;
      const started=new Promise(resolve=>{notify=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-purchase-edit-preview',async route=>{
        const reply=await route.fetch();notify(reply.status());
        await held;await route.fulfill({response:reply}).catch(()=>{});
      },{times:1});
      const open=purchase=>page.evaluate(item=>openCardPurchaseEdit(item),purchase);
      const preview=dialog.getByRole('button',{name:'Conferir alterações',exact:true});
      try{
        await open(first);await desc.fill('Edição antiga QA');await preview.click();
        assert.equal(await started,200);
        await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
        await open(second);await desc.fill('Edição atual QA');await preview.click();
        const confirm=dialog.getByRole('button',{name:'Confirmar alterações',exact:true});
        await confirm.waitFor();
        release();
        const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-purchase-edit')),confirm.click()]);
        assert(saved.ok(),await saved.text());
        const read=id=>page.evaluate(id=>api('/api/workspaces/'+workspace+'/card-purchase/'+id),id);
        assert.equal((await read(first.id)).entry.description,'Compra anterior QA');
        assert.equal((await read(second.id)).entry.description,'Edição atual QA');
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: somente a edição reaberta altera a compra escolhida.');
      return;
    }
    if(process.argv.includes('--catalog-archive-keeps-current')){
      const contact=await page.evaluate(async()=>{
        const result=await api('/api/workspaces/'+workspace+'/contacts',{request_key:crypto.randomUUID(),name:'Contato arquivado QA'});
        await loadLists(true);
        await openCatalog('contacts');
        return result.id;
      });
      const dialog=page.locator('#catalog-dialog');
      let arrived,release;
      const started=new Promise(resolve=>{arrived=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/contact-archive',async route=>{
        const reply=await route.fetch();arrived(reply.ok());await held;
        await route.fulfill({response:reply}).catch(()=>{});
      },{times:1});
      try{
        await dialog.getByRole('button',{name:'Arquivar Contato arquivado QA'}).click();
        assert(await started);
        await page.evaluate(()=>openCatalog('categories'));
        const title=dialog.getByRole('heading',{name:'Categorias e subcategorias',exact:true});
        await title.waitFor();
        const response=page.waitForResponse(r=>r.url().endsWith('/contact-archive'));
        release();await response;await page.waitForLoadState('networkidle');
        assert(await title.isVisible());
        assert(await page.evaluate(async id=>(await api('/api/workspaces/'+workspace+'/contacts')).find(row=>row.id===id)?.archived,contact));
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: arquivar contato preserva o cadastro aberto posteriormente.');
      return;
    }
    if(process.argv.includes('--card-plan-cancel-reopen')){
      const samples=await page.evaluate(async card_id=>{
        const base='/api/workspaces/'+workspace+'/';
        const post=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
        const purchases=[];
        for(const description of ['Previsão anterior QA','Previsão atual QA']){
          const p={card_id,description,purchased:'2026-05-04',installments:1,amount:'40.00',invoice_month:'2026-05',realize:false};
          const quote=await post('card-purchase-preview',p);
          const saved=await post('card-purchases',{...p,expected_signature:quote.signature});
          purchases.push(await api(base+'card-purchase/'+saved.purchase_id));
        }
        return purchases;
      },cardId);
      const show=sample=>page.evaluate(p=>openCardPlanCancel(p),sample);
      const dialog=page.locator('#card-plan-cancel-dialog'),reason=dialog.locator('[name=reason]');
      let entered,release;
      const started=new Promise(resolve=>{entered=resolve;});
      const holding=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-plan-cancel-preview',async route=>{
        const reply=await route.fetch();
        entered(reply.status());await holding;
        await route.fulfill({response:reply}).catch(()=>{});
      },{times:1});
      try{
        await show(samples[0]);await reason.fill('Motivo anterior QA');
        await dialog.getByRole('button',{name:'Conferir cancelamento',exact:true}).click();
        assert.equal(await started,200);
        await dialog.getByRole('button',{name:'Fechar cancelamento da previsão',exact:true}).click();
        await show(samples[1]);await reason.fill('Motivo atual QA');
        await dialog.getByRole('button',{name:'Conferir cancelamento',exact:true}).click();
        const confirm=dialog.getByRole('button',{name:'Confirmar cancelamento',exact:true});
        await confirm.waitFor();release();
        assert.equal(await reason.inputValue(),'Motivo atual QA');
        const [saved]=await Promise.all([page.waitForResponse(reply=>reply.url().endsWith('/card-plan-cancel')),confirm.click()]);
        assert(saved.ok(),await saved.text());
        assert.equal(saved.request().postDataJSON().purchase_id,samples[1].id);
      }finally{release();}
      const result=await page.evaluate(async samples=>Promise.all(samples.map(async p=>{
        try{
          const stored=await api('/api/workspaces/'+workspace+'/card-purchase/'+p.id);
          return stored.entry.cancellation_reason??null;
        }catch(error){
          if(error.message.includes('Compra excluída.'))return 'excluída';
          throw error;
        }
      })),samples);
      assert.deepEqual(result,[null,'excluída']);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: somente a previsão da nova conferência foi cancelada.');
      return;
    }
    if(process.argv.includes('--card-refund-cancel-reopen')){
      const samples=await page.evaluate(async card_id=>{
        const base='/api/workspaces/'+workspace+'/';
        const post=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
        const ids=[];
        for(const description of ['Compra anterior QA','Compra atual QA']){
          const p={card_id,description,purchased:'2026-05-04',installments:1,amount:'44.00',invoice_month:'2026-05',realize:true};
          const quote=await post('card-purchase-preview',p);
          const saved=await post('card-purchases',{...p,expected_signature:quote.signature});
          const credit={purchase_id:saved.purchase_id,invoice_due:'2026-05-20',day:'2026-05-06',amount:'10.00',reason:'Crédito QA'};
          const refund=await post('card-refund-preview',credit);
          await post('card-refunds',{...credit,expected_signature:refund.signature});
          const list=await api(base+'card-purchase-credits/'+saved.purchase_id);
          ids.push({description,purchase:saved.purchase_id,credit:list.rows[0]});
        }
        return ids;
      },cardId);
      const show=sample=>page.evaluate(s=>openCardRefundCancel({entry:{description:s.description}},s.credit),sample);
      const dialog=page.locator('#card-refund-cancel-dialog');
      const reason=dialog.locator('[name=reason]');
      let entered,release;
      const started=new Promise(resolve=>{entered=resolve;});
      const holding=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-refund-cancel-preview',async route=>{
        const reply=await route.fetch();
        entered(reply.status());await holding;
        await route.fulfill({response:reply}).catch(()=>{});
      },{times:1});
      try{
        await show(samples[0]);
        await reason.fill('Abertura anterior QA');
        await dialog.getByRole('button',{name:'Conferir cancelamento',exact:true}).click();
        assert.equal(await started,200);
        await dialog.getByRole('button',{name:'Fechar cancelamento do crédito',exact:true}).click();
        await show(samples[1]);
        await reason.fill('Crédito atual QA');
        await dialog.getByRole('button',{name:'Conferir cancelamento',exact:true}).click();
        const confirm=dialog.getByRole('button',{name:'Confirmar cancelamento',exact:true});
        await confirm.waitFor();
        release();
        assert.equal(await reason.inputValue(),'Crédito atual QA');
        const [saved]=await Promise.all([page.waitForResponse(reply=>reply.url().endsWith('/card-refund-cancel')),confirm.click()]);
        assert(saved.ok(),await saved.text());
        assert.equal(saved.request().postDataJSON().reversal_id,samples[1].credit.reversal_id);
      }finally{release();}
      const results=await page.evaluate(samples=>Promise.all(samples.map(async ({purchase})=>{
        const list=await api('/api/workspaces/'+workspace+'/card-purchase-credits/'+purchase);
        return list.rows[0].cancellation_reason;
      })),samples);
      assert.deepEqual(results,[null,'Crédito atual QA']);
      const form=page.locator('#card-refund-dialog');
      const openCredit=async (sample,amount)=>{
        await page.evaluate(s=>openCardRefund({active:true},{id:s.purchase,
          entry:{description:s.description,realized_day:'2026-05-04'}}),sample);
        await form.locator('[name=day]').evaluate(input=>{input.value='2026-05-07';});
        await form.locator('[name=invoice_due]').evaluate(input=>{input.value='2026-05-20';});
        await form.locator('[name=amount]').fill(amount);
      };
      let creditEntered,releaseCredit;
      const creditStarted=new Promise(resolve=>{creditEntered=resolve;});
      const creditHeld=new Promise(resolve=>{releaseCredit=resolve;});
      await page.route('**/card-refund-preview',async route=>{
        const reply=await route.fetch();
        creditEntered(reply.status());await creditHeld;
        await route.fulfill({response:reply}).catch(()=>{});
      },{times:1});
      try{
        await openCredit(samples[0],'2,00');
        await form.getByRole('button',{name:'Conferir crédito',exact:true}).click();
        assert.equal(await creditStarted,200);
        await form.getByRole('button',{name:'Fechar crédito',exact:true}).click();
        await openCredit(samples[1],'4,00');
        await form.getByRole('button',{name:'Conferir crédito',exact:true}).click();
        const confirm=form.getByRole('button',{name:'Confirmar crédito',exact:true});
        await confirm.waitFor();
        releaseCredit();
        await form.locator('#card-refund-allocations').getByText(/4,00/).waitFor();
        const [receipt]=await Promise.all([page.waitForResponse(reply=>reply.url().endsWith('/card-refunds')),confirm.click()]);
        assert(receipt.ok(),await receipt.text());
        assert.equal(receipt.request().postDataJSON().purchase_id,samples[1].purchase);
      }finally{releaseCredit();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: reabrir concessão e cancelamento de crédito preserva a nova conferência.');
      return;
    }
    if(process.argv.includes('--account-archive-session-switch')){
      const [first,second]=await page.evaluate(async()=>{
        const accounts=[];
        for(const name of ['Conta anterior QA','Conta atual QA']){
          accounts.push(await api('/api/workspaces/'+workspace+'/accounts',{
            request_key:crypto.randomUUID(),name,account_type:'checking',initial_day:'2026-01-01',amount:'25',
          }));
        }
        return accounts;
      });
      const dialog=page.locator('#account-archive-dialog');
      const confirm=dialog.getByRole('button',{name:'Confirmar',exact:true});
      const open=(id,name)=>page.evaluate(account=>openAccountArchive(account),{id,name,active:true});
      let reached,release;
      const started=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/workspaces/*/account-archive',async route=>{
        const result=await route.fetch();
        reached(result.status());
        await held;
        await route.fulfill({response:result}).catch(()=>{});
      },{times:1});
      try{
        await open(first.id,'Conta anterior QA');
        await confirm.click();
        assert.equal(await started,200);
        await page.evaluate(()=>byId('logout').click());
        await page.locator('#alias').fill(user);
        await page.locator('#password').fill(password);
        await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}
        await page.locator('#logout').waitFor();
        await open(second.id,'Conta atual QA');
        const original=page.waitForResponse(r=>r.url().endsWith('/account-archive'));
        release();
        await original;
        await page.waitForLoadState('networkidle');
        assert(await dialog.isVisible());
        assert.match(await dialog.locator('#account-archive-description').textContent(),/Conta atual QA/);
        const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/account-archive')),confirm.click()]);
        assert.equal(saved.status(),200,await saved.text());
        const accounts=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/accounts'));
        assert.equal(accounts.find(account=>account.id===first.id).active,false);
        assert.equal(accounts.find(account=>account.id===second.id).active,false);
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: arquivamento concluído na sessão anterior não fecha a confirmação da sessão atual.');
      return;
    }
    if(process.argv.includes('--stale-workspace-response')){
      await page.evaluate(()=>loadLists(true));
      const dialog=page.locator('#account-dialog');
      const form=dialog.locator('form');
      const name=form.locator('[name=name]');
      const login=async()=>{
        await page.evaluate(()=>byId('logout').click());
        await page.locator('#alias').fill(user);
        await page.locator('#password').fill(password);
        await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}
        await page.locator('#logout').waitFor();
      };
      for(const method of ['POST','GET']){
        let reached,release;
        const started=new Promise(resolve=>{reached=resolve;});
        const held=new Promise(resolve=>{release=resolve;});
        let first=true;
        const hold=async route=>{
          if(!first||route.request().method()!==method){await route.fallback();return;}
          first=false;
          reached();
          await held;
          await route.fulfill({status:401,json:{error:'Sessão anterior QA'}}).catch(()=>{});
        };
        const endpoint='**/workspaces/*/accounts';
        await page.route(endpoint,hold);
        try{
          if(method==='POST'){
            await page.locator('#new-account').click();
            await name.fill('Cadastro da primeira sessão QA');
            await form.locator('button.primary').click();
          }else{
            await page.evaluate(()=>window.dispatchEvent(new Event('terakron:refresh')));
          }
          await started;
          await login();
          await page.locator('#new-account').click();
          await name.fill('Rascunho da sessão atual QA');
          const response=page.waitForResponse(reply=>reply.status()===401&&reply.url().endsWith('/accounts'));
          release();
          await response;
          await page.waitForLoadState('networkidle');
          assert(await dialog.isVisible());
          assert.equal(await name.inputValue(),'Rascunho da sessão atual QA');
          assert(await form.locator('.form-error').isHidden());
          await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
        }finally{
          release();
          await page.unroute(endpoint,hold);
        }
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: falhas atrasadas de gravação e atualização preservam a sessão nova e o rascunho.');
      return;
    }
    if(process.argv.includes('--entry-forms-session-reset')){
      await page.evaluate(()=>loadLists(true));
      await page.locator('#show-ledger').click();
      const metric=page.locator('#ledger-metrics [data-metric=final]');
      await page.waitForFunction(()=>byId('ledger-metrics').querySelector('[data-metric=final]').textContent.includes('500,00'));
      await page.locator('#new-entry').click();
      const entry=page.locator('#entry-dialog');
      await entry.locator('[name=description]').fill('Rascunho privado do Extrato QA');
      await entry.locator('[name=amount]').fill('83,77');
      await entry.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>byId('card-limit').textContent.includes('1.000,00'));
      await page.locator('#new-card-purchase').click();
      const purchase=page.locator('#purchase-dialog');
      await purchase.locator('[name=description]').fill('Rascunho privado do Cartão QA');
      await purchase.locator('[name=amount]').fill('91,63');
      await page.evaluate(()=>resetSession());
      assert.equal(await metric.textContent(),'');
      assert.equal(await page.locator('#summary [data-total=final]').textContent(),'');
      for(const field of await page.locator('#card-summary dd,#selected-invoice-summary [data-invoice],#invoice-metrics dd').allTextContents()){
        assert.equal(field,'');
      }
      for(const dialog of [entry,purchase]){
        assert(await dialog.isHidden());
        assert.equal(await dialog.locator('[name=description]').inputValue(),'');
        assert.equal(await dialog.locator('[name=amount]').inputValue(),'');
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a troca de sessão limpa os rascunhos privados dos dois formulários.');
      return;
    }
    if(process.argv.includes('--import-help-captures')){
      const {captureImportTutorial}=require('./qa_capturas_tutorial_importacao.cjs');
      await captureImportTutorial(page,cardId,bankId,process.argv.includes('--mobile'));
      return;
    }
    if(process.argv.includes('--deleted-ledger-close')){
      await page.evaluate(async account_id=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const entry=await post('movements',{account_id,description:'Lançamento restaurável QA',
          amount:'11.30',kind:'expense',day:'2026-05-04'});
        await post('delete-entry',{entry_id:entry.id,expected_revision:entry.revision,deleted:true});
        const fetchDeleted=window.fetch;
        window.fetch=(url,options)=>{
          if(!String(url).endsWith('/deleted'))return fetchDeleted(url,options);
          window.fetch=fetchDeleted;
          window.qaDeletedAborted=false;
          return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
            window.qaDeletedAborted=true;
            reject(options.signal.reason);
          },{once:true}));
        };
      },bankId);
      const deleted=page.locator('#deleted-dialog');
      const menu=async()=>{
        await page.locator('#menu-open').click();
        await page.getByRole('link',{name:'Lançamentos excluídos',exact:true}).click();
      };
      await menu();
      await page.waitForFunction(()=>window.qaDeletedAborted===false);
      await page.keyboard.press('Escape');
      await deleted.waitFor({state:'hidden'});
      await page.waitForFunction(()=>window.qaDeletedAborted===true);
      await menu();
      await deleted.getByRole('button',{name:'Restaurar Lançamento restaurável QA',exact:true}).click();
      const dialog=page.locator('#delete-entry-dialog');
      const [restored]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/delete-entry')),
        dialog.getByRole('button',{name:'Restaurar',exact:true}).click()]);
      assert.equal(restored.status(),200,await restored.text());
      await page.waitForFunction(()=>!byId('delete-entry-dialog').open);
      const result=await page.evaluate(async()=>{
        const base=`/api/workspaces/${workspace}`;
        return Promise.all([api(base+'/deleted'),api(base+'/statement/2026-05')]);
      });
      assert(!result[0].rows.some(row=>row.description==='Lançamento restaurável QA'));
      assert(result[1].rows.some(row=>row.description==='Lançamento restaurável QA'&&row.cents===-1130));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: fechar Excluídos cancela a leitura e a abertura seguinte permite restaurar o lançamento original.');
      return;
    }
    if(process.argv.includes('--audit-session-reset')){
      const dialog=page.locator('#audit-dialog');
      const rows=dialog.locator('tbody tr');
      await page.locator('#audit-open').click();
      await rows.first().waitFor();
      const recorded=await page.evaluate(async()=>{
        const {rows}=await api(`/api/workspaces/${workspace}/audit`);
        const instant=new Date(rows[0].created_at);
        return [instant.toLocaleString('pt-BR',{timeZone:'America/Sao_Paulo'}),instant.toLocaleString('pt-BR')];
      });
      assert.notEqual(recorded[0],recorded[1]);
      assert.equal(await rows.first().locator('td').first().textContent(),recorded[0]);
      await page.evaluate(()=>window.dispatchEvent(new CustomEvent('terakron:workspace',{detail:{workspace}})));
      assert.equal(await rows.count(),0,'A troca de contexto deve limpar as linhas imediatamente.');
      assert.equal(await dialog.isHidden(),true);

      await page.evaluate(()=>{
        const fetchAudit=window.fetch;
        window.fetch=(url,options)=>{
          if(!String(url).endsWith('/audit'))return fetchAudit(url,options);
          window.fetch=fetchAudit;
          window.qaAuditAborted=false;
          return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
            window.qaAuditAborted=true;
            reject(options.signal.reason);
          },{once:true}));
        };
      });
      await page.locator('#audit-open').click();
      await page.waitForFunction(()=>window.qaAuditAborted===false);
      await page.keyboard.press('Escape');
      await dialog.waitFor({state:'hidden'});
      await page.waitForFunction(()=>window.qaAuditAborted===true);
      await page.locator('#audit-open').click();
      await rows.first().waitFor();
      await page.evaluate(()=>resetSession());
      assert.equal(await dialog.isHidden(),true,'O histórico deve fechar com a sessão.');
      assert.equal(await rows.count(),0,'As alterações do espaço anterior devem sair do documento.');
      assert.equal(await dialog.locator('#audit-status').textContent(),'');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: encerramento da sessão limpa e fecha o histórico de alterações.');
      return;
    }
    if(process.argv.includes('--ledger-occurrence-latest')){
      await page.evaluate(async account_id=>{
        for(const [description,amount] of [['Série para editar QA','9.00'],['Série para copiar QA','19.00']]){
          await api(`/api/workspaces/${workspace}/recurring`,{account_id,description,amount,
            day:'2026-10-10',kind:'expense',frequency:'month',interval:1,count:2,first_paid:false,request_key:crypto.randomUUID()});
        }
        await loadLists(true);
        byId('month').value='2026-10';
        await refresh();
      },bankId);
      const requests=[];
      await page.route('**/occurrence/*/*/*',async route=>{
        const held=new Promise(resolve=>requests.push({url:route.request().url(),release:resolve}));
        const response=await route.fetch();
        await held;
        await route.fulfill({response});
      });
      const open=async (action,name)=>{
        const row=page.locator('#entries tbody tr').filter({hasText:name});
        if(process.argv.includes('--mobile')){
          const controls=row.locator('.mobile-row-actions');
          if(!await controls.evaluate(node=>node.open))await controls.locator('summary').click();
        }
        await row.getByRole('button',{name:action+' '+name,exact:true}).click();
      };
      async function waitForRequests(count){
        const until=Date.now()+4000;
        while(requests.length<count&&Date.now()<until)await new Promise(resolve=>setTimeout(resolve,25));
        assert.equal(requests.length,count);
      }
      const dialog=page.locator('#entry-dialog');
      try{
        await open('Editar','Série para editar QA');
        await waitForRequests(1);
        await open('Copiar','Série para copiar QA');
        await waitForRequests(2);
        const oldResult=page.waitForResponse(response=>response.url()===requests[0].url);
        requests[0].release();
        assert.equal((await oldResult).status(),200);
        await page.waitForFunction(()=>[...document.querySelectorAll('#entries button')].some(button=>
          button.getAttribute('aria-label')==='Editar Série para editar QA'&&!button.disabled));
        assert(await dialog.isHidden());
        requests[1].release();
        await dialog.waitFor();
        assert.equal(await dialog.locator('[name=description]').inputValue(),'Série para copiar QA');
        assert.equal(await dialog.locator('[name=amount]').inputValue(),'19,00');
        await page.keyboard.press('Escape');
        await dialog.waitFor({state:'hidden'});
        await open('Excluir','Série para editar QA');
        await waitForRequests(3);
        await open('Excluir','Série para copiar QA');
        await waitForRequests(4);
        const deletion=page.locator('#delete-entry-dialog');
        const obsolete=page.waitForResponse(response=>response.url()===requests[2].url);
        requests[2].release();
        await obsolete;
        await page.waitForFunction(()=>[...document.querySelectorAll('#entries button')].some(button=>
          button.getAttribute('aria-label')==='Excluir Série para editar QA'&&!button.disabled));
        assert(await deletion.isHidden());
        requests[3].release();
        await deletion.locator('#delete-entry-description').getByText(/Série para copiar QA/).waitFor();
        const saved=page.waitForResponse(response=>response.url().endsWith('/delete-occurrence'));
        await deletion.getByRole('button',{name:'Excluir',exact:true}).click();
        const result=await saved;
        assert(result.ok(),await result.text());
        assert.equal(String(result.request().postDataJSON().recurrence_id),requests[3].url.split('/').at(-2));
        await deletion.waitFor({state:'hidden'});
        await page.locator('#entries tbody').getByText('Série para copiar QA',{exact:true}).waitFor({state:'detached'});
        await page.waitForLoadState('networkidle');
        await open('Excluir','Série para editar QA');
        await waitForRequests(5);
        await open('Editar','Série para editar QA');
        await waitForRequests(6);
        const priorAction=page.waitForResponse(response=>response.url()===requests[4].url);
        requests[4].release();
        await priorAction;
        await page.waitForFunction(()=>[...document.querySelectorAll('#entries button')].some(button=>
          button.getAttribute('aria-label')==='Excluir Série para editar QA'&&!button.disabled));
        assert(await deletion.isHidden());
        requests[5].release();
        await dialog.waitFor();
        assert.equal(await dialog.locator('[name=description]').inputValue(),'Série para editar QA');
      }finally{for(const request of requests)request.release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: editar, copiar e excluir usam somente a ocorrência solicitada por último.');
      return;
    }
    if(process.argv.includes('--ledger-reversal-latest')){
      await page.evaluate(async account_id=>{
        for(const [description,amount] of [['Débito anterior QA','9.00'],['Débito escolhido QA','19.00']]){
          await api(`/api/workspaces/${workspace}/movements`,{account_id,description,amount,
            day:'2026-10-10',kind:'expense',request_key:crypto.randomUUID()});
        }
        const month=byId('month');
        month.value='2026-10';
        month.dispatchEvent(new Event('change',{bubbles:true}));
      },bankId);
      const open=async name=>{
        const row=page.locator('#entries tbody tr').filter({hasText:name});
        if(process.argv.includes('--mobile'))await row.locator('.mobile-row-actions > summary').click();
        await row.getByRole('button',{name:'Conferir estornos: '+name,exact:true}).click();
      };
      const dialog=page.locator('#ledger-reversal-dialog');
      let requested,release;
      const first=new Promise(resolve=>{requested=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/ledger-reversal-preview',async route=>{
        const reply=await route.fetch();
        requested({status:reply.status(),reference:route.request().postDataJSON().reference});
        await held;
        await route.fulfill({response:reply});
      },{times:1});
      try{
        await open('Débito anterior QA');
        const before=await first;
        assert.equal(before.status,200);
        const next=page.waitForResponse(response=>response.url().endsWith('/ledger-reversal-preview'));
        await open('Débito escolhido QA');
        const chosen=(await next).request().postDataJSON().reference;
        assert.notEqual(before.reference,chosen);
        await dialog.locator('#ledger-reversal-summary').getByText(/Débito escolhido QA/).waitFor();
        await dialog.locator('[name=amount]').fill('8,00');
        release();
        await page.waitForLoadState('networkidle');
        assert.match(await dialog.locator('#ledger-reversal-summary').textContent(),/Débito escolhido QA/);
        assert.equal(await dialog.locator('[name=amount]').inputValue(),'8,00');
        await dialog.locator('[name=reason]').fill('Estorno parcial QA');
        const saved=page.waitForResponse(response=>response.url().endsWith('/ledger-reversal'));
        await dialog.getByRole('button',{name:'Registrar estorno',exact:true}).click();
        const result=await saved;
        assert.equal(result.status(),201,await result.text());
        assert.equal(result.request().postDataJSON().reference,chosen);
        await dialog.waitFor({state:'hidden'});
      }finally{release();}
      await page.locator('#movement-search-open').click();
      const search=page.locator('#movement-search-form');
      await search.locator('[name=q]').fill('Débito escolhido QA');
      await search.getByRole('button',{name:'Buscar',exact:true}).click();
      const results=page.locator('#movement-search-results');
      await results.getByRole('button',{name:'Conferir estornos: Débito escolhido QA',exact:true}).click();
      await dialog.getByRole('heading',{name:'Estornos do lançamento',exact:true}).waitFor();
      await dialog.locator('#ledger-reversal-history').getByText(/8,00/).waitFor();
      await dialog.getByRole('button',{name:'Fechar',exact:true}).click();
      await results.getByRole('button',{name:'Cancelar estorno: Estorno: Débito escolhido QA',exact:true}).click();
      await dialog.getByRole('heading',{name:'Cancelar estorno',exact:true}).waitFor();
      assert.match(await dialog.locator('#ledger-reversal-summary').textContent(),/Lançamento original preservado/);
      assert(await page.locator('#entry-dialog').isHidden());
      await dialog.locator('[name=reason]').fill('Rascunho privado QA');
      await page.evaluate(()=>resetSession());
      assert.equal(await dialog.locator('[name=reason]').inputValue(),'');
      assert.equal(await dialog.locator('#ledger-reversal-summary').textContent(),'');
      assert.equal(await dialog.locator('#ledger-reversal-history li').count(),0);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: estorno preserva o lançamento escolhido e o valor digitado após resposta de outra linha.');
      return;
    }
    if(process.argv.includes('--email-recovery-reopen')){
      await page.locator('#logout').click();
      await page.locator('#access-recovery').click();
      await page.route('**/api/beta/recovery-email-request',route=>
        route.fulfill({status:200,json:{result:'Etapa fictícia de recuperação'}}));
      let sequence=0;
      await page.route('**/api/beta/recovery-email-verify',route=>
        route.fulfill({status:200,json:{grant:'qa-recovery-'+(++sequence)}}));
      const dialog=page.locator('#recovery-password-dialog'),form=page.locator('#recovery-password-form');
      async function open(email){
        await page.locator('#alias').fill(email);
        await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}
        await page.locator('#password').fill('SenhaTemporaria1!');
        await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}
        await dialog.waitFor();
      }
      async function fill(password){
        await form.locator('[name=password]').fill(password);
        await form.locator('[name=confirmation]').fill(password);
      }
      let started,release;
      const pending=new Promise(resolve=>{started=resolve;});
      const hold=new Promise(resolve=>{release=resolve;});
      await page.route('**/api/beta/recovery-email-reset',async route=>{
        const {grant}=route.request().postDataJSON();
        if(grant==='qa-recovery-1'){
          started();
          await hold;
          await route.fulfill({status:400,json:{error:'Erro da primeira tentativa QA'}});
        }else{
          assert.equal(grant,'qa-recovery-2');
          await route.fulfill({status:200,json:{result:'Troca fictícia concluída'}});
        }
      });
      try{
        await open('primeiro@example.invalid');
        await fill('PrimeiraSenha1!');
        await form.locator('.primary').click();
        await pending;
        await dialog.getByRole('button',{name:'Fechar redefinição de senha'}).click();
        await dialog.waitFor({state:'hidden'});
        await open('segundo@example.invalid');
        await fill('SegundaSenha1!');
        const prior=page.waitForResponse(r=>r.url().endsWith('/recovery-email-reset'));
        release();
        assert.equal((await prior).status(),400);
        await page.waitForLoadState('networkidle');
        assert(await form.locator('.form-error').isHidden());
        assert.equal(await form.locator('[name=password]').inputValue(),'SegundaSenha1!');
        await form.locator('.primary').click();
        await page.getByText('Troca fictícia concluída',{exact:true}).waitFor();
        assert(await dialog.isHidden());
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: resposta da primeira recuperação não desabilita nem altera a segunda.');
      return;
    }
    if(process.argv.includes('--signup-abandon-draft')){
      await page.locator('#logout').click();
      await page.locator('#access-mode').click();
      const form=page.locator('#access-form'),mode=form.locator('#access-mode');
      await form.locator('#registration-email').fill('privado@example.invalid');
      await form.locator('#invite').fill('4321');
      await form.locator('#invite-consent').check();
      await mode.click();
      await mode.click();
      assert.equal(await form.locator('#registration-email').inputValue(),'');
      assert.equal(await form.locator('#invite').inputValue(),'');
      assert.equal(await form.locator('#invite-consent').isChecked(),false);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: voltar ao login elimina e-mail, convite e aceite do cadastro abandonado.');
      return;
    }
    if(process.argv.includes('--signup-resend-navigation')){
      await page.locator('#logout').click();
      await page.locator('#access-mode').click();
      const form=page.locator('#access-form');
      await form.locator('#alias').fill('qatardio');
      await form.locator('#registration-email').fill('antigo@example.invalid');
      await form.locator('#invite').fill('4321');
      await form.locator('#invite-consent').check();
      const signup='**/api/beta/signup-request';
      await page.route(signup,route=>route.fulfill({status:200,json:{flow:'fixture-signup',result:'Código da etapa atual QA'}}),{times:1});
      await form.locator('#access-submit').click();
      await form.locator('#signup-resend').waitFor();
      let resendStarted,release;
      const pending=new Promise(resolve=>{resendStarted=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route(signup,async route=>{
        resendStarted();
        await held;
        await route.fulfill({status:200,json:{flow:'fixture-old',result:'Código da etapa anterior QA'}});
      },{times:1});
      try{
        await form.locator('#signup-resend').click();
        await pending;
        await form.locator('#signup-correct-email').click();
        await form.locator('#registration-email').fill('corrigido@example.invalid');
        const response=page.waitForResponse(r=>r.url().endsWith('/signup-request'));
        release();
        assert.equal((await response).status(),200);
        await page.waitForLoadState('networkidle');
        assert(await form.locator('#registration-email').isVisible());
        assert.equal(await form.locator('#registration-email').inputValue(),'corrigido@example.invalid');
        assert.equal(await page.getByText('Código da etapa anterior QA',{exact:true}).count(),0);
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: reenvio atrasado de código não interrompe a correção de e-mail.');
      return;
    }
    if(process.argv.includes('--analytical-dashboard')){
      const report=await page.evaluate(async({cardId,bankId})=>{
        const root=`/api/workspaces/${workspace}/`;
        const post=(route,data)=>api(root+route,{...data,request_key:crypto.randomUUID()});
        await post('accounts',{name:'Banco secundário Dashboard QA',initial_day:'2026-01-01',
          amount:'120',account_type:'checking'});
        const bankContact=(await post('contacts',{name:'Contato do banco Dashboard QA'})).id;
        const cardContact=(await post('contacts',{name:'Contato do cartão Dashboard QA'})).id;
        await post('movements',{account_id:bankId,description:'Receita Dashboard QA',amount:'80.00',kind:'income',day:'2026-10-02',contact_id:bankContact});
        const category=(await post('categories',{name:'Alimentação Dashboard QA',kind:'expense'})).id;
        const subcategory=(await post('categories',{name:'Supermercado Dashboard QA',kind:'expense',parent_id:category})).id;
        await post('budget',{category_id:subcategory,amount:'0.01',scope:'month',month:'2026-04'});
        const halfMonth=await api(root+'dashboard?start=2026-04-01&end=2026-04-15');
        if(halfMonth.targets[category]!==1||halfMonth.targets[subcategory]!==1)throw Error('Rateio perdeu meio centavo na meta.');
        const purchase={card_id:cardId,purchased:'2026-10-04',description:'Compra Dashboard QA',amount:'24.00',
          invoice_month:'2026-10',installments:1,realize:true,category_id:subcategory,contact_id:cardContact};
        const quote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:quote.signature});
        const payment={card_id:cardId,source_id:bankId,invoice_due:'2026-10-20',day:'2026-10-20',amount:'10.00'};
        const payQuote=await post('card-payment-preview',payment);
        await post('card-payments',{...payment,expected_signature:payQuote.signature});
        return api(root+'dashboard?start=2026-10-01&end=2026-10-31');
      },{cardId,bankId});
      const rows=report.economic.filter(row=>row.day>='2026-10-01'&&row.state==='actual');
      assert.equal(rows.reduce((sum,row)=>sum+row.cents,0),5600);
      assert.equal(rows.find(row=>row.card===cardId).cents,-2400);
      assert.equal(report.cash.filter(row=>row.account===bankId&&row.day==='2026-10-20'&&row.state==='actual')[0].cents,-1000);
      assert.deepEqual(report.agenda.map(({account,card,cents})=>({account,card,cents})),[
        {account:bankId,card:cardId,cents:-1400},
      ]);
      const dash=page.locator('#dashboard-view');
      const tabs=page.locator('.workspace-tabs button');
      assert.deepEqual(await tabs.allTextContents(),['Extrato','Cartões','Orçamento','Investimentos','Análises']);
      await tabs.first().focus();
      for (const id of ['show-cards','show-budget','invest-open','show-dashboard']){
        await page.keyboard.press('Tab');
        assert.equal(await page.evaluate(()=>document.activeElement.id),id);
      }
      await page.locator('#menu-open').click();
      await page.locator('#main-menu').getByRole('link',{name:'Análises',exact:true}).click();
      await dash.locator('#dashboard-tiles .tile').first().waitFor();
      assert.equal(await page.locator('#show-dashboard').getAttribute('aria-pressed'),'true');
      const guide=await page.request.get(new URL('/tutorial#dashboard-analitico',qa_url).href);
      assert.equal(guide.status(),200);
      assert.match(await guide.text(),/<article id="dashboard-analitico"><h2>Consultar Análises financeiras<\/h2>/);
      const titleStyle=await dash.getByRole('heading',{name:'Análises financeiras',exact:true}).evaluate(title=>{
        const root=document.documentElement;
        const previous=root.dataset.layout;
        root.dataset.layout='integrated';
        const style=getComputedStyle(title);
        const value={size:style.fontSize,font:style.fontFamily};
        if(previous===undefined)delete root.dataset.layout;
        else root.dataset.layout=previous;
        return value;
      });
      assert.equal(titleStyle.size,'20px');
      assert.match(titleStyle.font,/Segoe UI/);
      const filterLayout=await dash.locator('.filters').evaluate(panel=>{
        const visible=id=>panel.querySelector('#dashboard-'+id).getBoundingClientRect();
        const conditions=['account','card','category','subcategory','contact','status'].map(visible);
        const periods=[visible('presets'),visible('start'),visible('end')];
        return {allVisible:conditions.every(box=>box.width>0&&box.height>0),
          datesAligned:Math.abs(periods[1].top-periods[2].top)<1,
          periodRow:Math.abs(periods[0].bottom-periods[1].bottom)<1,
          conditionRows:new Set(conditions.map(box=>Math.round(box.top))).size,
          belowPeriod:conditions[0].top>Math.max(...periods.map(box=>box.bottom))};
      });
      assert.equal(filterLayout.allVisible,true);
      assert.equal(filterLayout.datesAligned,true);
      assert.equal(filterLayout.belowPeriod,true);
      if(!process.argv.includes('--mobile')){
        assert.equal(filterLayout.periodRow,true);
        assert.equal(filterLayout.conditionRows,1);
      }
      await dash.getByRole('button',{name:'12 meses',exact:true}).click();
      await dash.locator('[data-months="12"][aria-pressed="true"]').waitFor();
      await dash.locator('#dashboard-start').fill('2026-10-01');
      await dash.locator('#dashboard-end').fill('2026-10-31');
      await dash.locator('#dashboard-period-label').getByText(/01\/10\/2026 a 31\/10\/2026/).waitFor();
      assert.match(await dash.locator('#dashboard-tiles').innerText(),/R\$\s*56,00/);
      assert.match(await dash.locator('#dashboard-tiles .tile').first().innerText(),/R\$\s*690,00/);
      assert.match(await dash.locator('#dashboard-result-values tbody .negative').textContent(),/-R\$\s*24,00/);
      const expenseAxis=await page.evaluate(()=>{
        const target=document.querySelector('#dashboard-group-chart');
        const context=target.getContext('2d'),drawText=context.fillText;
        const labels=[];
        context.fillText=function(value,x,...rest){
          if(x===0)labels.push(value);
          return drawText.call(this,value,x,...rest);
        };
        try{document.querySelector('#dashboard-breakdown button').click();}
        finally{context.fillText=drawText;}
        return labels;
      });
      assert.deepEqual(expenseAxis,['-24','-16','-8','0']);
      assert.match(await dash.locator('#dashboard-group-values tbody .negative').textContent(),/-R\$\s*24,00/);
      await dash.locator('#dashboard-breakdown button').click();
      await dash.locator('#dashboard-start').fill('2026-11-01');
      assert.equal(await dash.locator('#dashboard-tiles .tile').count(),0);
      assert.equal(await dash.locator('.grid').isHidden(),true);
      await dash.getByText('Escolha uma data inicial igual ou anterior à data final.',{exact:true}).waitFor();
      await dash.locator('#dashboard-start').fill('2026-10-01');
      await dash.locator('#dashboard-tiles .tile').first().waitFor();
      assert.match(await dash.locator('#dashboard-tiles .tile').first().innerText(),/R\$\s*690,00/);
      let invalidRangeRequests=0;
      const countInvalidRange=request=>{if(request.url().includes('/dashboard?start=2025-10-01&end=2026-10-31'))invalidRangeRequests++;};
      page.on('request',countInvalidRange);
      await dash.locator('#dashboard-start').fill('2025-10-01');
      await dash.getByText('Escolha um período em ordem com até 366 dias.',{exact:true}).waitFor();
      assert(await dash.locator('.grid').isHidden());
      await dash.locator('#dashboard-start').fill('2026-10-01');
      await dash.locator('#dashboard-tiles .tile').first().waitFor();
      assert.equal(invalidRangeRequests,0);
      page.off('request',countInvalidRange);
      const invoiceProjection=dash.locator('#dashboard-agenda').getByText('Projeção de fatura · Cartão teste local',{exact:true});
      await invoiceProjection.waitFor();
      await dash.locator('#dashboard-account').selectOption(String(bankId));
      assert.equal(await invoiceProjection.count(),1);
      await dash.locator('#dashboard-account').selectOption({label:'Banco secundário Dashboard QA'});
      assert.equal(await invoiceProjection.count(),0);
      await dash.locator('#dashboard-account').selectOption('');
      const lastIncome=dash.locator('#dashboard-recent').getByText('Receita Dashboard QA',{exact:true});
      await lastIncome.waitFor();
      await dash.locator('#dashboard-status').selectOption('planned');
      assert.equal(await lastIncome.count(),0);
      assert.equal(await invoiceProjection.count(),1);
      await dash.locator('#dashboard-status').selectOption('actual');
      assert.equal(await lastIncome.count(),1);
      assert.equal(await invoiceProjection.count(),0);
      await dash.locator('#dashboard-status').selectOption('all');
      const recent=dash.locator('#dashboard-recent');
      await dash.locator('#dashboard-contact').selectOption({label:'Contato do banco Dashboard QA'});
      await recent.getByText('Receita Dashboard QA',{exact:true}).waitFor();
      assert.equal(await recent.locator('tbody tr').count(),1);
      await dash.locator('#dashboard-contact').selectOption('');
      await dash.locator('#dashboard-card').selectOption(String(cardId));
      await recent.getByText('Compra Dashboard QA',{exact:true}).waitFor();
      assert.equal(await recent.locator('tbody tr').count(),1,'Pagamento da fatura não é compra recente.');
      await dash.locator('#dashboard-category').selectOption({label:'Alimentação Dashboard QA'});
      await dash.locator('#dashboard-subcategory').selectOption({label:'Sem subcategoria'});
      await recent.getByText('Sem registros neste recorte.',{exact:true}).waitFor();
      await dash.locator('#dashboard-subcategory').selectOption({label:'Supermercado Dashboard QA'});
      await recent.getByText('Compra Dashboard QA',{exact:true}).waitFor();
      await dash.locator('#dashboard-subcategory').selectOption('');
      await dash.locator('#dashboard-category').selectOption('');
      await dash.locator('#dashboard-card').selectOption('');
      await dash.getByRole('button',{name:/Alimentação Dashboard QA/}).first().click();
      assert.match(await dash.locator('#dashboard-tiles').innerText(),/-R\$\s*24,00/);
      assert.match(await dash.locator('#dashboard-donut .ring .negative').textContent(),/-R\$\s*24,00/);
      assert(await dash.locator('#dashboard-cash-chart').evaluate(canvas=>canvas.width>0));
      const alternate='**/dashboard?start=2026-09-01&end=2026-10-31';
      let notify, resume, requests=0;
      const requested=new Promise(resolve=>{notify=resolve;});
      const held=new Promise(resolve=>{resume=resolve;});
      const delayDashboard=async route=>{requests++;notify();await held;await route.continue().catch(()=>{});};
      await page.route(alternate,delayDashboard);
      await page.evaluate(()=>{
        const original=window.fetch;
        window.qaDashboardAbort=false;
        window.fetch=(resource,options)=>{
          if(String(resource).includes('/dashboard?start=2026-09-01&end=2026-10-31'))options?.signal?.addEventListener('abort',()=>{window.qaDashboardAbort=true;},{once:true});
          return original(resource,options);
        };
      });
      try{
        await dash.locator('#dashboard-start').fill('2026-09-01');
        await Promise.race([requested,page.waitForTimeout(3000).then(()=>{throw Error('O novo período não foi consultado.');})]);
        await dash.locator('#dashboard-status').selectOption('actual');
        await dash.locator('#dashboard-status').selectOption('all');
        await dash.locator('#dashboard-start').fill('2026-10-01');
        await page.waitForFunction(()=>window.qaDashboardAbort);
        resume();
        assert.equal(requests,1);
        assert.equal(await dash.locator('.grid').isVisible(),true,'A grade do período já consultado deve reaparecer.');
        assert.match(await dash.locator('#dashboard-tiles').innerText(),/-R\$\s*24,00/);
      }finally{
        resume();
        await page.unroute(alternate,delayDashboard);
      }
      const overflow=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth?[]:
        [...document.querySelectorAll('#dashboard-view *, .workspace-nav *')].filter(node=>node.getBoundingClientRect().right>innerWidth+1)
          .slice(0,12).map(node=>[node.id||node.className,node.getBoundingClientRect().right]));
      assert.deepEqual(overflow,[]);
      await dash.locator('#dashboard-account').selectOption(String(bankId));
      assert.match(await dash.locator('#dashboard-tiles .tile').first().innerText(),/R\$\s*570,00/);
      await dash.locator('#dashboard-status').selectOption('actual');
      await dash.locator('[data-group="sub"]').click();
      const category=await dash.locator('#dashboard-category').inputValue();
      assert(category);
      const request=page.waitForRequest(r=>new URL(r.url()).pathname.endsWith('/dashboard'));
      await page.reload();
      const resumed=new URL((await request).url()).searchParams;
      assert.equal(resumed.get('start'),'2026-10-01');
      assert.equal(resumed.get('end'),'2026-10-31');
      await dash.locator('#dashboard-tiles .tile').first().waitFor();
      assert.equal(await dash.locator('#dashboard-category').inputValue(),category);
      assert.equal(await dash.locator('#dashboard-account').inputValue(),String(bankId));
      assert.equal(await dash.locator('#dashboard-status').inputValue(),'actual');
      assert.equal(await dash.locator('[data-group="sub"]').getAttribute('aria-pressed'),'true');
      assert.match(await dash.locator('#dashboard-tiles').innerText(),/-R\$\s*24,00/);
      await dash.getByRole('button',{name:'Limpar filtros',exact:true}).click();
      assert.equal(await dash.locator('#dashboard-account').inputValue(),'');
      assert.equal(await dash.locator('#dashboard-category').inputValue(),'');
      assert.equal(await dash.locator('#dashboard-status').inputValue(),'all');
      await page.locator('#show-ledger').click();
      assert(await dash.isHidden());
      const bounded=await page.evaluate(async bankId=>{
        const base=`/api/workspaces/${workspace}/`;
        const post=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
        const extra=await post('accounts',{name:'Outra conta recentes QA',initial_day:'2026-01-01',amount:'0',account_type:'checking'});
        for(let order=0;order<6;order++)await post('movements',{
          account_id:extra.id,description:'Receita posterior QA '+order,
          amount:'1.00',kind:'income',day:'2026-10-27',
        });
        const interval='start=2026-10-01&end=2026-10-31';
        const general=await api(base+'dashboard?'+interval);
        const filtered=await api(base+'dashboard-recent?'+interval+'&account='+bankId);
        return {general:general.recent,filtered:filtered.rows};
      },bankId);
      assert.equal(bounded.general.length,5);
      assert(bounded.general.every(row=>row.description.startsWith('Receita posterior QA')));
      assert(bounded.filtered.some(row=>row.description==='Receita Dashboard QA'));
      const badScope=await page.request.get(new URL(
        '/api/workspaces/33333333-3333-4333-8333-333333333333/dashboard-recent?start=2026-10-01&end=2026-10-31',qa_url).href);
      assert.equal(badScope.status(),401);
      await page.evaluate(()=>resetSession());
      assert.deepEqual(await dash.locator('#dashboard-account,#dashboard-card,#dashboard-category,#dashboard-subcategory,#dashboard-contact')
        .evaluateAll(fields=>fields.map(field=>field.options.length)),[1,1,1,1,1]);
      assert(!/Banco secundário Dashboard QA|Alimentação Dashboard QA/.test(await dash.textContent()));
      assert.equal(await dash.locator('#dashboard-wealth').textContent(),'');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: Dashboard autenticado, filtros, resposta atrasada e retorno ao Extrato, sem duplicar pagamento.');
      return;
    }
    if(process.argv.includes('--card-realization-race')){
      await page.evaluate(async cardId=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        for(const [description,purchased] of [['Compra anterior QA','2026-05-04'],['Compra atual QA','2026-05-06']]){
          const data={card_id:cardId,description,purchased,amount:'12.00',invoice_month:'2026-05',installments:1,realize:false};
          const quote=await post('card-purchase-preview',data);
          await post('card-purchases',{...data,expected_signature:quote.signature});
        }
        await loadLists(true);
      },cardId);
      await page.locator('#show-cards').click();
      await page.locator('#card-consultations [aria-controls="card-purchase-history"]').click();
      const history=page.locator('#card-purchase-history');
      const dialog=page.locator('#card-realization-dialog');
      const open=name=>history.getByRole('button',{name:'Realizar '+name,exact:true}).click();
      const check=()=>dialog.getByRole('button',{name:'Conferir realização',exact:true}).click();
      let requested,release;
      const started=new Promise(resolve=>{requested=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-realization-preview',async route=>{
        const result=await route.fetch();
        requested(result.status());
        await held;
        await route.fulfill({status:503,json:{error:'Consulta anterior QA'}}).catch(()=>{});
      },{times:1});
      try{
        await open('Compra anterior QA');
        await check();
        assert.equal(await started,200);
        await dialog.getByRole('button',{name:'Fechar realização',exact:true}).click();
        await open('Compra atual QA');
        assert.equal(await dialog.locator('[name=realized_day]').inputValue(),'2026-05-06');
        await check();
        const confirm=dialog.getByRole('button',{name:'Confirmar realização',exact:true});
        await confirm.waitFor();
        release();
        await page.waitForLoadState('networkidle');
        assert(await dialog.locator('.form-error').isHidden());
        await confirm.click();
        await dialog.waitFor({state:'hidden'});
        await history.getByRole('button',{name:'Realizar Compra anterior QA',exact:true}).waitFor();
        await page.waitForFunction(()=>{
          const row=[...document.querySelectorAll('#card-purchases tbody tr')].find(r=>r.textContent.includes('Compra atual QA'));
          return row?.querySelector('.entry-state')?.dataset.state==='Confirmado';
        });
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: prévia de realização fechada não interfere na data nem na confirmação de outra compra.');
      return;
    }
    if(process.argv.includes('--card-invoice-link-keeps-navigation')){
      await page.evaluate(async id=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const purchase={card_id:id,purchased:'2026-05-04',description:'Compra para vínculo QA',amount:'14.00',invoice_month:'2026-05',installments:1,realize:true};
        const quote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:quote.signature});
      },cardId);
      await page.locator('#show-cards').click();
      await page.locator('#card-summary:not([hidden])').waitFor({state:'attached'});
      const history=page.locator('#card-invoice-history');
      await page.evaluate(id=>loadCards(id,'2026-05-20'),cardId);
      assert(await history.isVisible());
      await page.locator('#card-consultations [aria-controls="card-statement-panel"]').click();
      let started,release;
      const arrived=new Promise(resolve=>{started=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-invoices/'+cardId,async route=>{started();await held;await route.continue();},{times:1});
      await page.evaluate(id=>{window.invoiceLinkQA=loadCards(id,'2026-05-20');},cardId);
      const consultation=page.locator('#card-consultations [aria-controls="card-purchase-history"]');
      try{
        await arrived;
        await consultation.click();
      }finally{release();}
      await page.evaluate(async()=>{await window.invoiceLinkQA;});
      assert.equal(await consultation.getAttribute('aria-current'),'true');
      assert(await history.isHidden());
      assert.equal(await page.locator('#card-invoice-month').inputValue(),'2026-05');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: o vínculo localiza a fatura, e respostas atrasadas respeitam a consulta escolhida depois.');
      return;
    }
    if(process.argv.includes('--card-summary-independent')){
      await page.evaluate(async card_id=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        for(const realize of [true,false]){
          const data={card_id,description:realize?'Compra confirmada QA':'Compra prevista QA',purchased:'2026-05-04',
            invoice_month:'2026-05',installments:2,amount:'18.00',realize};
          const quote=await post('card-purchase-preview',data);
          await post('card-purchases',{...data,expected_signature:quote.signature});
        }
      },cardId);
      let release;
      const held=new Promise(resolve=>{release=resolve;});
      const membersUrl='**/card-members/'+cardId;
      const statementUrl='**/card-statement/'+cardId+'?*';
      await page.route(membersUrl,async route=>{
        await held;
        await route.fulfill({status:503,json:{error:'Portadores indisponíveis QA'}});
      },{times:1});
      await page.route(statementUrl,async route=>{await held;await route.continue();},{times:1});
      const membersStarted=page.waitForRequest(request=>new URL(request.url()).pathname.endsWith('/card-members/'+cardId));
      const statementStarted=page.waitForRequest(request=>new URL(request.url()).pathname.endsWith('/card-statement/'+cardId));
      const summary=page.locator('#card-summary:not([hidden])');
      try{
        await page.locator('#show-cards').click();
        await Promise.all([membersStarted,statementStarted]);
        await summary.waitFor({state:'attached',timeout:4000});
        assert.match(await page.locator('#card-limit').textContent(),/1\.000,00/);
        assert(await page.locator('#new-card-purchase').isDisabled());
      }finally{release();}
      await page.waitForFunction(()=>document.querySelector('#card-message').textContent.includes('Portadores indisponíveis QA'));
      await page.locator('#selected-invoice-summary:not([hidden])').waitFor({state:'attached'});
      assert.equal(await summary.count(),1);
      await page.locator('#card-invoice-month').evaluate(input=>{
        input.value='2026-05';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const invoice=page.locator('#card-statement');
      for(const [name,id] of [
        ['Ver parcelas de Compra confirmada QA','#card-purchase-schedule-dialog'],
        ['Conciliar compra Compra confirmada QA','#card-conference-dialog'],
        ['Confirmar compra Compra prevista QA','#card-realization-dialog'],
      ]){
        const description=name.includes('prevista')?'Compra prevista QA':'Compra confirmada QA';
        const row=invoice.locator('tbody tr').filter({hasText:description});
        await row.waitFor();
        if(process.argv.includes('--mobile'))await row.locator('.mobile-row-actions summary').click();
        await row.getByRole('button',{name,exact:true}).click();
        const action=page.locator(id);
        await action.waitFor({state:'visible'});
        await page.keyboard.press('Escape');
        await action.waitFor({state:'hidden'});
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: limite e saldo aparecem enquanto portadores e lançamentos aguardam, e permanecem após falha dos portadores.');
      return;
    }
    if(process.argv.includes('--card-editor-recent-classifications')){
      const ids=await page.evaluate(async card_id=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const {id:parent_id}=await post('categories',{name:'Principal arquivada QA',kind:'expense'});
        const {id:inactive}=await post('categories',{name:'Filha indisponível QA',kind:'expense',parent_id});
        const historical={card_id,category_id:inactive,description:'Compra histórica na categoria arquivada QA',
          purchased:'2026-05-03',invoice_month:'2026-05',installments:1,amount:'10.00',realize:true};
        const oldQuote=await post('card-purchase-preview',historical);
        await post('card-purchases',{...historical,expected_signature:oldQuote.signature});
        await post('category-archive',{category_id:parent_id,archived:true});
        await loadLists(true);
        const {id:category_id}=await post('categories',{name:'Categoria nova de cartão QA',kind:'expense'});
        const {id:contact_id}=await post('contacts',{name:'Contato novo de cartão QA'});
        const {member_id}=await post('card-member-save',{card_id,name:'Portador já vinculado QA',kind:'main',active:true,expected_revision:0});
        const purchase={card_id,category_id,contact_id,member_id,description:'Compra de cadastros novos QA',
          purchased:'2026-05-04',invoice_month:'2026-05',installments:1,amount:'14.00',realize:true};
        const quote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:quote.signature});
        return {category_id,contact_id,inactive,member_id};
      },cardId);
      let memberRequested,releaseMembers;
      const memberStarted=new Promise(resolve=>{memberRequested=resolve;});
      const membersHeld=new Promise(resolve=>{releaseMembers=resolve;});
      await page.route('**/card-members/'+cardId,async route=>{memberRequested();await membersHeld;await route.continue();},{times:1});
      await page.locator('#show-cards').click();
      const history=page.locator('#card-purchases');
      const dialog=page.locator('#purchase-dialog');
      try{
        await memberStarted;
        await page.locator('#card-consultations [aria-controls="card-purchase-history"]').click();
        const received=page.waitForResponse(r=>/\/card-purchase\/\d+$/.test(r.url()));
        await history.getByRole('button',{name:'Editar compra Compra de cadastros novos QA',exact:true}).click();
        assert.equal((await received).status(),200);
        assert(await dialog.isHidden());
      }finally{releaseMembers();}
      await dialog.waitFor();
      const category=dialog.locator('[name=category_id]');
      assert.equal(await category.inputValue(),String(ids.category_id));
      assert.equal(await dialog.locator('[name=contact_id]').inputValue(),String(ids.contact_id));
      assert.equal(await dialog.locator('[name=member_id]').inputValue(),String(ids.member_id));
      assert.equal(await category.locator('option[value="'+ids.inactive+'"]').count(),0);
      await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
      await history.getByRole('button',{name:'Editar compra Compra histórica na categoria arquivada QA',exact:true}).click();
      await dialog.waitFor();
      assert.equal(await category.inputValue(),String(ids.inactive));
      await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
      await history.getByRole('button',{name:'Clonar compra Compra histórica na categoria arquivada QA',exact:true}).click();
      await dialog.waitFor();
      assert.equal(await category.evaluate(select=>select.selectedOptions[0]?.textContent),'Sem categoria');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: edição da compra conserva cadastros recentes, preserva o portador e exclui subcategoria indisponível.');
      return;
    }
    if(process.argv.includes('--purchase-history-description')){
      const oldest=await page.evaluate(async cardId=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const parent=await post('categories',{name:'Serviços do histórico QA',kind:'expense'});
        const child=await post('categories',{name:'Categoria exclusiva QA',kind:'expense',parent_id:parent.id});
        const purchase={card_id:cardId,purchased:'2026-05-04',amount:'4.00',invoice_month:'2026-05',installments:1};
        const create=async data=>{
          const quote=await post('card-purchase-preview',data);
          return (await post('card-purchases',{...data,expected_signature:quote.signature})).purchase_id;
        };
        const identity=await create({...purchase,description:'Primeira compra histórica QA',category_id:child.id,realize:true,installments:2});
        const credit={purchase_id:identity,invoice_due:'2026-05-20',day:'2026-05-06',amount:'1.00',reason:'Crédito exclusivo QA'};
        const refund=await post('card-refund-preview',credit);
        await post('card-refunds',{...credit,expected_signature:refund.signature});
        for(let index=1;index<=51;index++){
          await create({...purchase,description:'Compra histórica comum QA '+index,realize:false});
        }
        await loadLists(true);
        return identity;
      },cardId);
      const initial=await page.evaluate(id=>api(`/api/workspaces/${workspace}/card-purchases/${id}`),cardId);
      assert.equal(initial.rows.length,50);
      const dayAndAmount=await page.evaluate(id=>api(
        `/api/workspaces/${workspace}/card-purchases/${id}?day_query=06052026&amount_query=%2B1.00`),cardId);
      assert.equal(dayAndAmount.rows.length,1);
      assert.equal(dayAndAmount.rows[0].id,oldest);
      assert.equal(dayAndAmount.rows[0].credit_only,true);
      assert.equal(dayAndAmount.rows[0].credits[0].cents,100);
      const historyEndpoint='**/card-purchases/'+cardId;
      let releaseHistory;
      const historyHeld=new Promise(resolve=>{releaseHistory=resolve;});
      await page.route(historyEndpoint,async route=>{
        await historyHeld;
        await route.fulfill({status:503,json:{error:'Histórico indisponível QA'}});
      },{times:1});
      const requestedHistory=page.waitForRequest(request=>request.url().endsWith('/card-purchases/'+cardId));
      await page.locator('#show-cards').click();
      const card=page.locator('#card-select');
      try{
        await card.locator('option[value="'+cardId+'"]').waitFor({state:'attached'});
        if(await card.inputValue()!==String(cardId))await card.selectOption(String(cardId));
        await requestedHistory;
        await page.locator('#card-summary:not([hidden])').waitFor({state:'attached',timeout:4000});
        assert.match(await page.locator('#card-limit').textContent(),/1\.000,00/);
        await page.locator('#card-consultations [aria-controls="card-purchase-history"]').click();
      }finally{
        releaseHistory();
      }
      const retryHistory=page.getByRole('button',{name:'Tentar novamente',exact:true});
      await retryHistory.click();
      try{await page.locator('#card-purchases tbody tr[data-card-purchase]').first().waitFor({state:'attached',timeout:4000});}
      catch(error){
        const notice=await page.locator('#card-message').textContent();
        throw new Error('Histórico indisponível: '+notice+' '+errors.join(' '),{cause:error});
      }
      const table=page.locator('#card-purchases'),body=table.locator('tbody');
      await body.getByText('Compra histórica comum QA 51',{exact:false}).waitFor();
      assert.equal(await body.getByText('Primeira compra histórica QA',{exact:false}).count(),0);
      await table.getByRole('button',{name:'Filtrar por Descrição',exact:true}).click();
      const field=table.getByRole('searchbox',{name:'Filtrar por Descrição',exact:true});
      await page.evaluate(()=>{
        const original=window.fetch,marker=byId('card-purchases').dataset;
        window.fetch=(input,options)=>{
          const url=new URL(input,location.href);
          if(url.pathname.includes('/card-purchases/')&&url.searchParams.get('description_query')==='consulta substituída QA'){
            marker.oldPurchaseQuery='pending';
            return new Promise((resolve,reject)=>{
              options.signal?.addEventListener('abort',()=>{
                marker.oldPurchaseQuery='aborted';reject(options.signal.reason);
              },{once:true});
            });
          }
          return original(input,options);
        };
      });
      await field.fill('consulta substituída QA');
      await page.waitForFunction(()=>byId('card-purchases').dataset.oldPurchaseQuery==='pending');
      async function filter(term){
        const [response]=await Promise.all([page.waitForResponse(r=>{
          const address=new URL(r.url());
          return address.pathname.endsWith('/card-purchases/'+cardId)&&
            (address.searchParams.get('description_query')||'')===term;
        }),field.fill(term)]);
        assert.equal(response.status(),200,await response.text());
        return response.json();
      }
      assert.equal((await filter('CATEGORIA EXCLUSIVA QA')).rows[0].id,oldest);
      assert.equal(await table.getAttribute('data-old-purchase-query'),'aborted');
      await table.getByRole('button',{name:'Editar compra Primeira compra histórica QA'}).waitFor();
      assert.equal((await filter('primeira compra  historica')).rows[0]?.id,oldest);
      const normalizedCredit=(await filter('CREDITO\u00a0EXCLUSIVO')).rows[0];
      assert.equal(normalizedCredit?.id,oldest);
      assert.equal(normalizedCredit?.credit_only,true);
      const creditResult=(await filter('Crédito exclusivo QA')).rows[0];
      assert.equal(creditResult.id,oldest);
      assert.match(creditResult.credits[0].reason,/Crédito exclusivo QA/);
      try{await body.locator('.card-credit-row').filter({hasText:'Crédito exclusivo QA'}).waitFor({timeout:5000});}
      catch(error){throw new Error(await body.evaluate(node=>[...node.rows].map(row=>({text:row.textContent,classes:row.className}))).then(JSON.stringify),{cause:error});}
      assert.deepEqual((await filter('sem resultado qa')).rows,[]);
      await page.getByText('Nenhuma compra corresponde ao filtro.').waitFor();
      const first=await filter('histórica');
      assert.equal(first.rows.length,50);
      assert.ok(first.next_before);
      const cursor=page.waitForResponse(r=>{
        const params=new URL(r.url()).searchParams;
        return params.get('description_query')==='histórica'&&params.get('before')===String(first.next_before);
      });
      await page.locator('#card-purchases-more').click();
      const second=await (await cursor).json();
      assert.equal(second.rows.length,2);
      assert.ok(second.rows.some(item=>item.id===oldest));
      await table.getByRole('button',{name:'Editar compra Primeira compra histórica QA'}).waitFor();
      await filter('');
      assert.ok(!(await table.getByRole('button',{name:'Editar compra Primeira compra histórica QA'}).isVisible()));
      if(!process.argv.includes('--mobile')){
        const filters=[
          ['Data','day_query','04052026'],['Status','state_query','Confirmado'],
          ['Parcelas','installment_query','1/2'],['Valor','amount_query','-R$ 4,00']
        ];
        for(const [label,param,value] of filters){
          const name='Filtrar por '+label;
          await table.getByRole('button',{name,exact:true}).click();
          const input=table.getByRole('searchbox',{name,exact:true});
          const [response]=await Promise.all([page.waitForResponse(r=>{
            const address=new URL(r.url());
            return address.pathname.endsWith('/card-purchases/'+cardId)&&address.searchParams.get(param)===value;
          }),input.fill(value)]);
          assert.equal(response.status(),200,await response.text());
        }
        await table.getByRole('button',{name:'Editar compra Primeira compra histórica QA'}).waitFor();
        assert.equal(await body.locator('tr:not([hidden])').count(),1);
        const conflict=await page.evaluate(id=>api(`/api/workspaces/${workspace}/card-purchases/${id}?day_query=06%2F05%2F2026&state_query=Confirmado`),cardId);
        assert.deepEqual(conflict.rows,[]);
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: filtros encontram compras e créditos em todo o histórico, preservam a paginação e combinam critérios na mesma linha.');
      return;
    }
    if(process.argv.includes('--import-restore-card')){
      await page.locator('#show-cards').click();
      await page.locator('#card-select').selectOption(String(cardId));
      await page.locator('#import-card-purchases').click();
      await page.locator('#import-file').setInputFiles({name:'restaurar-cartao-qa.csv',mimeType:'text/csv',buffer:Buffer.from(
        'date,title,amount\n2026-10-08,Compra do arquivo QA,60.00\n')});
      await page.locator('#import-preview-button').click();
      const row=page.locator('#import-preview tr[data-line="2"]');
      const review=page.locator('#purchase-dialog');
      const inlineDescription=row.getByRole('textbox',{name:'Editar Descrição da linha 2',exact:true});
      const edit=()=>row.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      await edit();
      const description=review.locator('[name=description]');
      await description.fill('Correção aplicada QA');
      await review.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
      await review.waitFor({state:'hidden'});
      assert.equal(await inlineDescription.inputValue(),'Correção aplicada QA');
      await edit();
      await description.fill('Rascunho cartão QA');
      const restore=review.getByRole('button',{name:'Usar linha original',exact:true});
      if(await restore.isHidden())await review.getByText('Dados complementares',{exact:true}).click();
      await page.route('**/imports/preview',route=>route.fulfill({
        status:503,json:{error:'Falha na restauração do cartão QA.',code:'901'}
      }),{times:1});
      await restore.click();
      await review.getByText(/Falha na restauração do cartão QA/).waitFor();
      assert.equal(await description.inputValue(),'Rascunho cartão QA');
      assert.equal(await inlineDescription.inputValue(),'Correção aplicada QA');
      assert(await page.locator('#import-commit-button').isDisabled());
      await restore.click();
      await review.waitFor({state:'hidden'});
      assert.equal(await inlineDescription.inputValue(),'Compra do arquivo QA');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: falha ao restaurar compra preserva a revisão aberta e nova tentativa recupera a linha do arquivo.');
      return;
    }
    if (process.argv.includes('--ledger-attachment-form')) {
      await page.evaluate(()=>loadLists(true));
      const sample=path.join(__dirname,'tests','fixtures','extrato-pdf-qa.pdf');
      const another=path.join(__dirname,'tests','fixtures','fatura-pdf-qa.pdf');
      const dialog=page.locator('#entry-dialog');
      const field=name=>dialog.locator('[name="'+name+'"]');
      const file=dialog.locator('#entry-receipt-file');
      await page.locator('#month').evaluate(input=>{
        input.value='2026-10';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      await page.locator('#new-entry').click();
      await field('account_id').selectOption(String(bankId));
      await field('status').selectOption('movements');
      await field('description').fill('Lançamento com comprovante QA');
      await field('amount').fill('18,20');
      await field('day').fill('2026-10-11');
      await file.setInputFiles(sample);
      await dialog.getByText('extrato-pdf-qa.pdf · a anexar',{exact:true}).waitFor();
      const [created]=await Promise.all([
        page.waitForResponse(r=>r.url().endsWith('/movement-with-attachment')),
        dialog.getByRole('button',{name:'Salvar lançamento',exact:true}).click()
      ]);
      assert.equal(created.status(),201,await created.text());
      const saved=await created.json();
      await dialog.waitFor({state:'hidden'});
      const row=page.locator('#entries tbody tr').filter({hasText:'Lançamento com comprovante QA'});
      const edit=row.getByRole('button',{name:'Editar Lançamento com comprovante QA',exact:true});
      await page.evaluate(id=>{
        const fetchReceipt=window.fetch;
        window.fetch=(url,options)=>{
          if(!String(url).endsWith('/entry-attachments/'+id))return fetchReceipt(url,options);
          window.fetch=fetchReceipt;
          window.qaReceiptAborted=false;
          return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
            window.qaReceiptAborted=true;
            reject(options.signal.reason);
          },{once:true}));
        };
      },saved.id);
      if(process.argv.includes('--mobile'))await row.locator('.mobile-row-actions summary').click();
      await edit.click();
      await page.waitForFunction(()=>window.qaReceiptAborted===false);
      await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.waitForFunction(()=>window.qaReceiptAborted===true);
      let releaseReceipts;
      const receiptGate=new Promise(resolve=>{releaseReceipts=resolve;});
      const receiptUrl='**/entry-attachments/'+saved.id;
      await page.route(receiptUrl,async route=>{await receiptGate;await route.continue();},{times:1});
      if(process.argv.includes('--mobile')&&!(await edit.isVisible()))await row.locator('.mobile-row-actions summary').click();
      await edit.click();
      try{
        await dialog.locator('#entry-receipt-add').click();
        await dialog.getByText('Aguarde a consulta dos comprovantes deste lançamento.').waitFor();
        await file.setInputFiles(another);
        assert.equal(await dialog.locator('#entry-receipt-list li').count(),0);
      }finally{releaseReceipts();}
      const consult=dialog.getByRole('link',{name:'Consultar extrato-pdf-qa.pdf',exact:true});
      await consult.waitFor();
      assert.equal(await dialog.locator('#entry-receipt-message').isHidden(),true);
      const [download]=await Promise.all([page.waitForEvent('download'),consult.click()]);
      assert.equal(download.suggestedFilename(),'comprovante.pdf');
      const removal=page.locator('#entry-receipt-delete');
      await dialog.getByRole('button',{name:'Excluir extrato-pdf-qa.pdf',exact:true}).click();
      await removal.getByRole('button',{name:'Cancelar',exact:true}).click();
      await consult.waitFor();
      await dialog.getByRole('button',{name:'Excluir extrato-pdf-qa.pdf',exact:true}).click();
      await removal.getByRole('button',{name:'Confirmar',exact:true}).click();
      await consult.waitFor({state:'hidden'});
      await file.setInputFiles(another);
      await dialog.getByText('fatura-pdf-qa.pdf · a anexar',{exact:true}).waitFor();
      const [changed]=await Promise.all([
        page.waitForResponse(r=>r.url().endsWith('/edit-entry-with-attachments')),
        dialog.getByRole('button',{name:'Salvar lançamento',exact:true}).click()
      ]);
      assert.equal(changed.status(),200,await changed.text());
      await dialog.waitFor({state:'hidden'});
      const records=await page.evaluate(entry=>api('/api/workspaces/'+workspace+'/entry-attachments/'+entry),saved.id);
      assert.deepEqual(records.rows.map(item=>[item.name,item.deleted]),
        [['extrato-pdf-qa.pdf',true],['fatura-pdf-qa.pdf',false]]);
      await page.locator('#new-entry').click();
      await file.setInputFiles(sample);
      await dialog.getByText('extrato-pdf-qa.pdf · a anexar',{exact:true}).waitFor();
      await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.locator('#new-entry').click();
      assert.equal(await dialog.locator('#entry-receipt-list li').count(),0);
      assert.deepEqual(errors,[]);
      console.log('Edge conferiu anexo na criação, download, cancelamento e troca em edição sem gravar rascunho cancelado.');
      return;
    }
    if(process.argv.includes('--category-delete-catalog-race')){
      const category=await page.evaluate(async()=>{
        const url='/api/workspaces/'+workspace+'/categories';
        await api(url,{request_key:crypto.randomUUID(),name:'Categoria removida QA',kind:'expense',parent_id:null});
        await loadLists(true);
        await openCatalog('categories');
        return classifications.categories.find(item=>item.name==='Categoria removida QA');
      });
      const catalog=page.locator('#catalog-dialog'),dialog=page.locator('#category-removal-dialog');
      await page.route('**/category-removal-preview',route=>
        route.fulfill({status:503,json:{error:'Impacto indisponível QA'}}),{times:1});
      await page.evaluate(item=>openCategoryRemovalPreview(item,classifications.categories),category);
      await dialog.getByText(/Impacto indisponível QA/).waitFor();
      await dialog.getByRole('button',{name:'Conferir impacto',exact:true}).click();
      const confirm=dialog.getByRole('button',{name:'Confirmar exclusão',exact:true});
      await confirm.waitFor();
      let reached,release;
      const started=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/workspaces/*/accounts',async route=>{
        const result=await route.fetch();
        reached(result.ok());
        await held;
        await route.fulfill({response:result}).catch(()=>{});
      },{times:1});
      try{
        await confirm.click();
        assert(await started);
        await dialog.waitFor({state:'hidden'});
        await page.evaluate(()=>openCatalog('contacts'));
        const title=catalog.getByRole('heading',{name:'Pagadores e recebedores',exact:true});
        await title.waitFor();
        const response=page.waitForResponse(r=>r.url().endsWith('/accounts'));
        release();await response;await page.waitForLoadState('networkidle');
        assert(await title.isVisible());
        assert.equal(await page.evaluate(id=>
          api('/api/workspaces/'+workspace+'/categories').then(rows=>rows.some(row=>row.id===id)),category.id),false);
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a exclusão é gravada sem reabrir o cadastro anterior sobre o atual.');
      return;
    }
    if(process.argv.includes('--category-tree-approved')){
      const form=page.locator('#category-form');
      const schedule=page.locator('#budget-schedule-form');
      const field=(scope,name)=>scope.locator('[name="'+name+'"]');
      const classifications=()=>page.evaluate(()=>api('/api/workspaces/'+workspace+'/categories'));
      await page.locator('#show-budget').click();
      await page.locator('#budget-month').evaluate(input=>{input.value='2026-10';input.dispatchEvent(new Event('change',{bubbles:true}));});
      await page.locator('#new-category').click();
      await field(form,'name').fill('Tributos QA');
      await field(form,'subcategory_name').fill('Imposto QA');
      const actionOffsets=await form.evaluate(el=>[...el.querySelectorAll('.category-name-action')].map(group=>{
        const a=group.querySelector('input').getBoundingClientRect(),b=group.querySelector('button').getBoundingClientRect();
        return {gap:b.left-a.right,vertical:(a.top+a.bottom-b.top-b.bottom)/2,field:a.height,button:b.height};
      }));
      assert(actionOffsets.every(offset=>offset.gap>=0&&Math.abs(offset.vertical)<=2),JSON.stringify(actionOffsets));
      async function goal(target,amount){
        await form.getByRole('button',{name:'Definir meta',exact:true}).click();
        await schedule.locator('#budget-schedule-target').selectOption(target);
        await field(schedule,'amount').fill(amount);
        await schedule.getByRole('checkbox',{name:'Todos os meses',exact:true}).check();
        await schedule.getByRole('checkbox',{name:'Abril',exact:true}).uncheck();
        await schedule.getByRole('button',{name:'Aplicar meta',exact:true}).click();
        await schedule.waitFor({state:'hidden'});
      }
      await goal('subcategory','120,00');
      await goal('category','100,00');
      const submit=form.getByRole('button',{name:'Salvar categoria',exact:true});
      const rejected=page.waitForResponse(r=>r.url().endsWith('/category-tree'));
      await submit.click();
      assert.equal((await rejected).status(),400);
      assert.deepEqual((await classifications()).filter(row=>row.name==='Tributos QA'||row.name==='Imposto QA'),[]);
      assert.equal(await field(form,'subcategory_name').inputValue(),'Imposto QA');
      await goal('category','200,00');
      const accepted=page.waitForResponse(r=>r.url().endsWith('/category-tree'));
      await submit.click();
      const response=await accepted;
      assert.equal(response.status(),201,await response.text());
      const saved=await response.json();
      await form.waitFor({state:'hidden'});
      const rows=await classifications();
      assert.equal(rows.find(row=>row.id===saved.id).parent_id,saved.category_id);
      assert.equal(rows.find(row=>row.id===saved.category_id).name,'Tributos QA');
      const targets=await page.evaluate(async ids=>Promise.all(ids.map(async id=>{
        const schedule=await api('/api/workspaces/'+workspace+'/budget-schedule/2026/'+id);
        return schedule.targets;
      })),[saved.category_id,saved.id]);
      for(const [index,values] of targets.entries()){
        assert.equal(Object.keys(values).length,11);
        assert.equal(values['4'],undefined);
        assert.equal(values['5'],index===0?20000:12000);
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: categoria e subcategoria novas com duas metas no mesmo envio, rollback integral e nomes preservados após erro.');
      return;
    }
    if (process.argv.includes('--import-monthly-history')) {
      await page.evaluate(async()=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{request_key:crypto.randomUUID(),...data});
        for(const [kind,parent,child,name] of [
          ['income','Recebimentos QA','Benefício QA','Instituto Fictício'],
          ['expense','Saúde QA','Mensalidade QA','Operadora Fictícia'],
        ]){
          const root=await post('categories',{kind,name:parent});
          await post('categories',{kind,name:child,parent_id:root.id});
          await post('contacts',{name});
        }
      });
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles({
        name:'extrato-marco-ficticio.csv',mimeType:'text/csv',buffer:Buffer.from([
          'Data;Histórico;Docto.;Crédito (R$);Débito (R$);Saldo (R$)',
          '02/03/2026;Transf Pgt Benefício QA;1;750,00;;1250,00',
          '02/03/2026;Pagto Cobrança QA;2;;-142,90;1107,10',
          ';Operadora Fictícia;;;;',
        ].join('\n')),
      });
      await page.locator('#import-preview-button').click();
      const editor=page.locator('#entry-dialog');
      const pencil=line=>page.getByRole('button',{name:'Corrigir linha '+line,exact:true});
      for(const [line,root,subcategory,contact] of [
        [2,'Recebimentos QA','Benefício QA','Instituto Fictício'],
        [3,'Saúde QA','Mensalidade QA','Operadora Fictícia'],
      ]){
        if(line===2){
          const [before]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/import-history')),pencil(line).click()]);
          assert.deepEqual(await before.json(),[]);
        }else await pencil(line).click();
        await page.locator('#import-bank-category-path').fill(root);
        await page.locator('#import-bank-category-path').dispatchEvent('change');
        const more=editor.locator('summary').filter({hasText:'Dados complementares'});
        if(!await page.locator('#correction-subcategoria').isVisible())await more.click();
        await page.locator('#correction-subcategoria').fill(subcategory);
        await page.locator('#correction-pessoa').fill(contact);
        const [preview]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
          editor.getByRole('button',{name:'Aplicar e conferir',exact:true}).click()]);
        assert.equal(preview.status(),200);
        assert.equal((await preview.json()).rows.find(item=>item.line===line).classification,root+' / '+subcategory);
        await editor.waitFor({state:'hidden'});
      }
      const receipt=page.waitForResponse(r=>r.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      const committed=await receipt;
      assert.equal(committed.status(),201,await committed.text());
      assert.equal((await committed.json()).count,2);
      const history=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/import-history'));
      assert(history.every(item=>item.category_id&&item.contact_id),JSON.stringify(history));
      assert.equal(history.length,2,JSON.stringify(history));
      await page.locator('#import-preview-button').waitFor();
      await page.locator('#import-account').selectOption(String(bankId));
      const csv=[
        'Data;Histórico;Docto.;Crédito (R$);Débito (R$);Saldo (R$)',
        '01/04/2026;Transf Pgt Benefício QA;1;750,00;;1357,10',
        '01/04/2026;Pagto Cobrança QA;2;;-140,20;1216,90',
        ';Operadora Fictícia;;;;'
      ].join('\n');
      await page.locator('#import-file').setInputFiles({
        name:'extrato-abril-ficticio.csv',mimeType:'text/csv',buffer:Buffer.from(csv),
      });
      await page.locator('#import-preview-button').click();
      const row=line=>page.locator('#import-preview tr[data-line="'+line+'"]');
      const box=page.locator('#import-classification-suggestions');
      const fromApril=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/import-history'));
      for(const [line,match,category,value,kind] of [
        [2,/Recebimentos QA.*Benefício QA.*Instituto Fictício/,'Recebimentos QA / Benefício QA',75000,'income'],
        [3,/Saúde QA.*Mensalidade QA.*Operadora Fictícia/,'Saúde QA / Mensalidade QA',14020,'expense'],
      ]){
        await row(line).getByRole('button',{name:'Corrigir linha '+line,exact:true}).click();
        if(line===2)assert.equal((await (await fromApril).json()).length,2);
        await box.getByRole('button',{name:match}).click();
        const saved=page.waitForResponse(response=>response.url().endsWith('/imports/preview'));
        await page.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
        const checked=(await (await saved).json()).rows.find(item=>item.line===line);
        assert.equal(checked.classification,category);
        assert.equal(checked.cents,value);
        assert.equal(checked.kind,kind);
        assert.equal(checked.day,'2026-04-01');
        assert.deepEqual(checked.duplicates,[]);
        await page.locator('#entry-dialog').waitFor({state:'hidden'});
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: o histórico de março sugere classificações para abril pelo lápis, com valores e lançamentos independentes.');
      return;
    }
    if (process.argv.includes('--ledger-bulk-mixed-status')) {
      await page.evaluate(async account_id=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{request_key:crypto.randomUUID(),...data});
        await post('movements',{account_id,description:'Já realizado QA',amount:'12.40',day:'2026-10-12',kind:'income'});
        await post('planned',{account_id,description:'Ainda previsto QA',amount:'13.50',expected_day:'2026-10-13',kind:'income'});
        await loadLists();
        const month=document.getElementById('month');
        month.value='2026-10';
        month.dispatchEvent(new Event('change',{bubbles:true}));
      },bankId);
      await page.locator('#cashflow-mode').check();
      const row=description=>page.locator('#entries tbody tr').filter({hasText:description});
      await row('Já realizado QA').locator('input[type=checkbox]').check();
      await row('Ainda previsto QA').locator('input[type=checkbox]').check();
      await page.getByRole('button',{name:'Alterar status',exact:true}).click();
      const preview=page.locator('#bulk-ledger-state-dialog');
      let requested,release;
      const started=new Promise(resolve=>{requested=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/ledger-bulk-state-preview',async route=>{
        const response=await route.fetch();
        requested(response.status());
        await held;
        await route.fulfill({status:503,json:{error:'Falha de conferência antiga QA'}}).catch(()=>{});
      },{times:1});
      try{
        await preview.getByRole('button',{name:'Conferir alterações',exact:true}).click();
        assert.equal(await started,200);
        await preview.getByRole('button',{name:'Fechar alteração em lote',exact:true}).click();
        await page.getByRole('button',{name:'Alterar status',exact:true}).click();
        await preview.getByRole('button',{name:'Conferir alterações',exact:true}).click({timeout:3000});
        await preview.getByText('Já realizado QA · Já realizado. Sem alteração.',{exact:true}).waitFor();
        release();
        await page.waitForLoadState('networkidle');
        assert(await preview.locator('.form-error').isHidden());
      }finally{release();}
      const saved=page.waitForResponse(res=>res.url().endsWith('/ledger-bulk-state'));
      await preview.getByRole('button',{name:'Confirmar alterações',exact:true}).click();
      const response=await saved;
      assert.equal(response.status(),201,await response.text());
      assert.equal((await response.json()).count,1);
      await preview.waitFor({state:'hidden'});
      await row('Ainda previsto QA').getByText('Confirmado',{exact:false}).waitFor();
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a prévia mostra a linha já realizada e a confirmação só atualiza a previsão.');
      return;
    }
    if (process.argv.includes('--import-other-tab-catalog')) {
      const other=await page.context().newPage();
      await other.goto(qa_url);
      await other.waitForFunction(()=>typeof workspace!=='undefined'&&Boolean(workspace));
      if(await other.getByRole('button',{name:'Fechar novidades'}).isVisible()){
        await other.getByRole('button',{name:'Fechar novidades'}).click();
      }
      const add=(route,data)=>other.evaluate(([route,data])=>api('/api/workspaces/'+workspace+'/'+route,
        {request_key:crypto.randomUUID(),...data}),[route,data]);
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles({
        name:'catalogo-duas-abas.csv',mimeType:'text/csv',
        buffer:Buffer.from('Data;Descrição;Tipo;Valor;Conta\n12/10/2026;Primeira despesa QA;Despesa;56,70;Banco teste local\n13/10/2026;Segunda despesa QA;Despesa;42,00;Banco teste local\n'),
      });
      await page.locator('#import-preview-button').click();
      const row=line=>page.locator('#import-preview tr[data-line="'+line+'"]');
      const selection=line=>row(line).locator('input[type=checkbox]');
      await selection(3).uncheck();
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      const description=page.locator('#entry-form [name=description]');
      await description.fill('Rascunho que permanece QA');
      let previewPosts=0;
      page.on('request',request=>{if(request.url().endsWith('/imports/preview'))previewPosts++;});
      await other.bringToFront();
      const category=await add('categories',{kind:'expense',name:'Saúde em outra aba QA'});
      await add('categories',{kind:'expense',name:'Plano em outra aba QA',parent_id:category.id});
      await add('contacts',{name:'Contato em outra aba QA'});
      const bank=await add('accounts',{name:'Conta em outra aba QA',initial_day:'2026-01-01',
        amount:'500',account_type:'checking'});
      const card={name:'Cartão em outra aba QA',limit:'1000',initial_balance:'0',opening_due:'',
        payment_account_id:bankId,closing_day:10,due_day:20,closing_policy:'next'};
      await add('cards',{...card,expected_signature:(await add('card-preview',card)).signature});
      await page.bringToFront();
      await page.locator('#import-categories-list option[value="Saúde em outra aba QA"]').waitFor({state:'attached'});
      await page.locator('#import-contacts-list option[value="Contato em outra aba QA"]').waitFor({state:'attached'});
      await page.locator('#import-account option').filter({hasText:'Cartão em outra aba QA'}).waitFor({state:'attached'});
      await page.locator('#entry-form [name=destination_id] option[value="'+bank.id+'"]').waitFor({state:'attached'});
      assert.equal(await description.inputValue(),'Rascunho que permanece QA');
      assert.equal(await page.locator('#import-account').inputValue(),String(bankId));
      assert(await selection(2).isChecked());
      assert.equal(await selection(3).isChecked(),false);
      assert.equal(previewPosts,0);
      await page.locator('#import-bank-category-path').fill('Saúde em outra aba QA');
      await page.locator('#import-bank-category-path').dispatchEvent('change');
      await page.locator('#import-subcategories-list option[value="Plano em outra aba QA"]').waitFor({state:'attached'});
      await page.locator('#entry-dialog summary').filter({hasText:'Dados complementares'}).click();
      await page.locator('#correction-subcategoria').fill('Plano em outra aba QA');
      await page.locator('#correction-pessoa').fill('Contato em outra aba QA');
      const updated=page.waitForResponse(response=>response.url().endsWith('/imports/preview'));
      await page.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
      assert.equal((await updated).status(),200);
      await page.locator('#entry-dialog').waitFor({state:'hidden'});
      assert.match(await row(2).textContent(),/Saúde em outra aba QA \/ Plano em outra aba QA/);
      assert.match(await row(2).textContent(),/Contato em outra aba QA/);
      assert(await selection(2).isChecked());
      assert.equal(await selection(3).isChecked(),false);
      if(!process.argv.includes('--mobile')){
        await row(3).locator('td[data-import-field="categoria"] .import-cell-picker')
          .evaluate(button=>button.click());
        const picker=row(3).locator('td[data-import-field="categoria"] select');
        await picker.locator('option').filter({hasText:'Saúde em outra aba QA / Plano em outra aba QA'})
          .waitFor({state:'attached'});
        await add('categories',{kind:'expense',name:'Categoria com seletor aberto QA'});
        await picker.locator('option').filter({hasText:'Categoria com seletor aberto QA'})
          .waitFor({state:'attached'});
        assert.equal(await picker.inputValue(),'');
        await picker.press('Escape');
      }
      assert.equal(await selection(3).isChecked(),false);
      const contactsRoute='**/api/workspaces/*/contacts';
      let holdCatalog,returnCatalog;
      const heldCatalog=new Promise(resolve=>{holdCatalog=resolve;});
      const delayedCatalog=new Promise(resolve=>{returnCatalog=resolve;});
      await page.route(contactsRoute,async route=>{
        const response=await route.fetch();
        holdCatalog(response.status());
        await delayedCatalog;
        await route.fulfill({response});
      },{times:1});
      try{
        await page.evaluate(()=>window.dispatchEvent(new Event('terakron:catalog-changed')));
        assert.equal(await heldCatalog,200);
        await add('contacts',{name:'Contato novo durante leitura QA'});
        const latestOption=page.locator('#import-contacts-list option[value="Contato novo durante leitura QA"]');
        await latestOption.waitFor({state:'attached'});
        const recheck=page.waitForResponse(response=>response.url().endsWith('/imports/preview'));
        returnCatalog();
        assert.equal((await recheck).status(),200);
        await page.waitForLoadState('networkidle');
        assert.equal(await latestOption.count(),1,'O catálogo já atualizado não volta a uma resposta antiga.');
        assert.equal(await selection(3).isChecked(),false);
      }finally{returnCatalog();}
      await page.evaluate(()=>resetSession());
      assert.equal(await page.locator('#import-contacts-list option').count(),0);
      assert.equal(await page.locator('#import-account option').filter({hasText:'Cartão em outra aba QA'}).count(),0);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: duas abas compartilham os cadastros sem recarregar, reenviar a prévia ou perder as marcas e o rascunho.');
      return;
    }
    if (process.argv.includes('--institution-btg')) {
      await page.locator('#new-account').click();
      const form=page.locator('#account-form');
      const institution=form.locator('[name=institution_code]');
      const logo=form.locator('img[src="/bank-logos/btg.png"]');
      const name=form.locator('[name=name]');
      await name.fill('BTG exemplo');
      await logo.waitFor();
      for(const code of ['30306294','29650082','43815158','59281253']){
        await institution.selectOption(code);
        await logo.waitFor();
        assert(await logo.evaluate(async image=>{await image.decode();return image.naturalWidth>0;}));
      }
      await institution.selectOption('00000000');
      await form.locator('img[src="/bank-logos/banco-do-brasil.png"]').waitFor();
      for(const [code,brand] of [['44475245','xp'],['05389174','xp'],['61855045','bradesco'],
                                  ['61194353','itau'],['30822936','banco-do-brasil']]){
        await institution.selectOption(code);
        await form.locator('img[src="/bank-logos/'+brand+'.png"]').waitFor();
      }
      await institution.selectOption('43446335');
      assert.equal(await form.locator('#account-bank-detection img').count(),0);
      await name.fill('Minha carteira de teste');
      await institution.selectOption('29650082');
      await logo.waitFor();
      await form.locator('[name=account_type]').selectOption('investment');
      await form.locator('[name=initial_day]').fill('2026-01-01');
      await form.locator('[name=amount]').fill('0,00');
      await form.getByRole('button',{name:'Salvar conta',exact:true}).click();
      const account=page.locator('#accounts li').filter({hasText:'Minha carteira de teste'});
      await account.locator('img[src="/bank-logos/btg.png"]').waitFor();
      await account.getByRole('button',{name:/Editar/}).click();
      await logo.waitFor();
      assert.equal(await institution.inputValue(),'29650082');
      assert.deepEqual(errors,[]);
      console.log('Edge conferiu a marca BTG por apelido e vínculo, precedência de outra instituição e reabertura com o código da Asset Management.');
      return;
    }
    if (process.argv.includes('--ledger-sticky-header')) {
      await page.evaluate(async () => {
        const rows = Array.from({length:26},(_,index)=>
          String(index+1).padStart(2,'0')+'/10/2026;Lançamento QA '+index+';Despesa;3,00;Banco teste local;Realizado');
        const value = new TextEncoder().encode(['Data;Descrição;Tipo;Valor;Conta;Status',...rows].join('\n'));
        const base='/api/workspaces/'+workspace+'/imports/';
        const quote=await api(base+'preview',{filename:'rolagem.csv',source:'rolagem-qa',
          content:btoa(String.fromCharCode(...value))});
        await api(base+'commit',{preview_id:quote.preview_id,lines:quote.rows.map(row=>row.line),allow_duplicates:false});
        byId('month').value='2026-10';
        await loadLists();
        await refresh();
      });
      const table=page.locator('#entries');
      const scroll=table.locator('..');
      await table.locator('tbody tr').first().waitFor();
      async function testAlignment(){
        const state=await scroll.evaluate(wrapper=>{
          wrapper.scrollTop=250;
          const table=wrapper.querySelector('table'), rect=element=>element.getBoundingClientRect();
          const headers=[...table.tHead.rows[0].cells];
          return {scrollTop:wrapper.scrollTop, position:getComputedStyle(table.tHead).position,
            pinned:Math.abs(rect(table.tHead).top-rect(wrapper).top),
            columns:headers.filter(h=>getComputedStyle(h).display!=='none').map(h=>{
              const row=table.tBodies[0].rows[0];
              return Math.abs(rect(h).left-rect(row.cells[h.cellIndex]).left);
            })};
        });
        assert(state.scrollTop>=200 && state.position==='sticky' && state.pinned<2,state);
        assert(state.columns.length>=8 && state.columns.every(gap=>gap<1),state);
      }
      assert(await table.evaluate(element=>element.classList.contains('columns-adjusted')));
      await testAlignment();
      await page.locator('#filter-account').selectOption(String(bankId));
      await page.waitForFunction(()=>document.querySelector('#entries').classList.contains('single-account'));
      await testAlignment();
      assert.deepEqual(errors,[]);
      console.log('Edge conferiu cabeçalho do Extrato fixo com colunas ajustadas e contas filtradas.');
      return;
    }
    if (process.argv.includes('--align-bank-import-actions')) {
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      const csv='Data;Descrição;Tipo;Valor;Conta;Status;Categoria;Contato\n'+
        '03/03/2026;Rendimento QA;Receita;0,78;Banco teste local;Realizado;Categoria de exemplo;Contato de exemplo\n';
      await page.locator('#import-file').setInputFiles({name:'alinhamento.csv',mimeType:'text/csv',buffer:Buffer.from(csv)});
      await page.locator('#import-preview-button').click();
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      const dialog=page.locator('#entry-dialog');
      await dialog.getByRole('heading',{name:'Revisar lançamento importado em conta corrente'}).waitFor();
      const centers=await dialog.locator('.import-adopted:has(:is(#correction-categoria,#correction-pessoa))')
        .evaluateAll(fields=>fields.map(field=>{
          const rect=element=>element.getBoundingClientRect();
          const input=rect(field.querySelector('input')),button=rect(field.querySelector('button.icon'));
          return Math.abs(input.top+input.height/2-button.top-button.height/2);
        }));
      assert(centers.length===2&&centers.every(offset=>offset<1),centers);
      const plus=dialog.getByRole('button',{name:'Criar contato',exact:true});
      await plus.click();
      await page.locator('#import-quick-create').waitFor();
      await page.locator('#import-quick-create-cancel').click();
      await dialog.waitFor();
      assert.equal(await dialog.locator('#correction-pessoa').inputValue(),'Contato de exemplo');
      assert.deepEqual(errors,[]);
      console.log('Edge conferiu centralização dos dois botões com avisos e o retorno ao formulário.');
      return;
    }
    if (process.argv.includes('--edit-imported-ledger')) {
      const other = await page.evaluate(async () => {
        const post = (route,data) => api('/api/workspaces/'+workspace+'/'+route,
          {request_key:crypto.randomUUID(),...data});
        const account = await post('accounts',{name:'Conta de origem QA',initial_day:'2026-01-01',
          amount:'500',account_type:'checking'});
        const value = new TextEncoder().encode('Data;Descrição;Tipo;Valor;Conta;Status\n09/10/2026;TED recebida QA;Receita;30,00;Banco teste local;Realizado\n');
        const quote = await api('/api/workspaces/'+workspace+'/imports/preview',{filename:'ted.csv',source:'ted-qa',
          content:btoa(String.fromCharCode(...value))});
        await api('/api/workspaces/'+workspace+'/imports/commit',
          {preview_id:quote.preview_id,lines:[quote.rows[0].line],allow_duplicates:false});
        byId('month').value='2026-10';
        await loadLists();
        await refresh();
        return account.id;
      });
      const entry = page.locator('#entries tbody tr').filter({hasText:'TED recebida QA'});
      await entry.getByRole('button',{name:'Editar TED recebida QA',exact:true}).click();
      const modal = page.locator('#entry-dialog');
      const field = name => modal.locator('[name="'+name+'"]');
      assert.equal(await field('status').isEnabled(),true);
      assert.equal(await field('status').inputValue(),'movements');
      await field('kind').selectOption('transfer');
      assert.equal(await field('destination_id').inputValue(),String(bankId));
      assert.equal(await field('account_id').inputValue(),'');
      await field('account_id').selectOption(String(other));
      assert.equal(await field('description').inputValue(),'TED recebida QA');
      assert.equal(await field('day').inputValue(),'2026-10-09');
      await field('kind').selectOption('income');
      assert.equal(await field('account_id').inputValue(),String(bankId));
      await field('kind').selectOption('transfer');
      assert.equal(await field('account_id').inputValue(),String(other));
      await page.locator('#filter-account').evaluate((select,account)=>{select.value=String(account);},bankId);
      await modal.getByRole('button',{name:'Salvar lançamento'}).click();
      await modal.waitFor({state:'hidden'});
      await entry.getByText('⇄ TED recebida QA',{exact:true}).waitFor();
      await entry.getByRole('button',{name:'Editar TED recebida QA',exact:true}).click();
      assert.equal(await field('kind').inputValue(),'transfer');
      await field('status').selectOption('planned');
      assert.equal(await modal.locator('#entry-day-label').textContent(),'Data prevista');
      assert.equal(await field('day').inputValue(),'2026-10-09');
      await modal.getByRole('button',{name:'Salvar lançamento'}).click();
      await modal.waitFor({state:'hidden'});
      await page.locator('#cashflow-mode').check();
      await entry.getByText('Previsto',{exact:false}).waitFor();
      assert.deepEqual(errors,[]);
      console.log('Edge verificou troca de natureza, contas preservadas e edição de status no formulário do Extrato.');
      return;
    }
    if(process.argv.includes('--category-trash')){
      const seed=await page.evaluate(async bankId=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const category=async (name,parent_id=null)=>(await post('categories',{name,kind:'expense',parent_id})).id;
        const origin=await category('Informática QA');
        const child=await category('Cursos QA',origin);
        const sibling=await category('Serviços digitais QA',origin);
        const destination=await category('Educação QA');
        const training=await category('Capacitação QA',destination);
        const empty=await category('Sem vínculos QA');
        for(const [category_id,description] of [[origin,'Equipamento QA'],[child,'Curso QA'],[sibling,'Hospedagem QA']]){
          await post('movements',{account_id:bankId,description,category_id,kind:'expense',amount:'20',day:'2026-11-05'});
        }
        await post('category-archive',{category_id:child,archived:true});
        return {origin,child,sibling,destination,training,empty};
      },bankId);
      await page.locator('#menu-open').click();
      await page.locator('[data-menu-action=categories]').click();
      const table=page.locator('#category-general-rows'), dialog=page.locator('#category-removal-dialog');
      const action=(scope,name)=>scope.getByRole('button',{name,exact:true});
      const open=name=>action(table,'Excluir '+name).click();
      const categoryRows=()=>page.evaluate(()=>api(`/api/workspaces/${workspace}/categories`));
      await open('Informática QA / Cursos QA');
      await dialog.getByRole('heading',{name:'Excluir subcategoria'}).waitFor();
      await dialog.locator('select').selectOption(String(seed.training));
      await action(dialog,'Conferir impacto').click();
      await action(dialog,'Transferir e excluir').waitFor();
      await action(dialog,'Cancelar').click();
      assert((await categoryRows()).some(row=>row.id===seed.child&&row.archived));
      await open('Informática QA / Cursos QA');
      await dialog.locator('select').selectOption(String(seed.training));
      await action(dialog,'Conferir impacto').click();
      await action(dialog,'Transferir e excluir').click();
      await action(table,'Excluir Informática QA / Cursos QA').waitFor({state:'detached'});
      await open('Informática QA');
      await dialog.locator('select').selectOption(String(seed.destination));
      await action(dialog,'Conferir impacto').click();
      await action(dialog,'Transferir e excluir').waitFor();
      assert.match(await dialog.innerText(),/Serviços digitais QA passará para Educação QA com 1 lançamento/);
      const bounds=await dialog.boundingBox();
      assert(Math.abs(bounds.x+bounds.width/2-page.viewportSize().width/2)<=1);
      await action(dialog,'Transferir e excluir').click();
      await action(table,'Excluir Educação QA / Serviços digitais QA').waitFor();
      await open('Sem vínculos QA');
      await action(dialog,'Confirmar exclusão').waitFor();
      assert(!(await dialog.locator('select').isVisible()));
      // Simulate a second tab inserting a transaction while the confirmation is open.
      await page.evaluate(({empty,bankId})=>api(`/api/workspaces/${workspace}/movements`,{
        request_key:crypto.randomUUID(),account_id:bankId,category_id:empty,kind:'expense',description:'Novo vínculo QA',amount:'10',day:'2026-11-05'
      }),{empty:seed.empty,bankId});
      await action(dialog,'Confirmar exclusão').click();
      await dialog.locator('select').waitFor({state:'visible'});
      assert.match(await dialog.innerText(),/vínculos mudaram/);
      await action(dialog,'Cancelar').click();
      const unused=await page.evaluate(()=>api(`/api/workspaces/${workspace}/categories`,{
        request_key:crypto.randomUUID(),kind:'expense',name:'Remover vazio QA',parent_id:null
      }));
      await page.evaluate(async()=>{await loadLists(true);await openCatalog('categories');});
      await open('Remover vazio QA');
      await action(dialog,'Confirmar exclusão').click();
      await action(table,'Excluir Remover vazio QA').waitFor({state:'detached'});
      const categories=await categoryRows();
      assert(!categories.some(row=>[seed.origin,seed.child,unused.id].includes(row.id)));
      assert.equal(categories.find(row=>row.id===seed.sibling).parent_id,seed.destination);
      const bank=await page.evaluate(async id=>(await api(`/api/workspaces/${workspace}/accounts`)).find(row=>row.id===id),bankId);
      assert.equal(bank.cents,43000);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: lixeira, cancelamento, transferência, subcategorias, exclusão sem vínculos e proteção de prévia antiga.');
      return;
    }
    if(process.argv.includes('--budget-seasonal')){
      const action=(scope,name)=>scope.getByRole('button',{name,exact:true});
      const parent=await page.evaluate(async()=>{
        const created=await api(`/api/workspaces/${workspace}/categories`,{
          request_key:crypto.randomUUID(),kind:'expense',name:'Carro QA',parent_id:null});
        await loadLists(true);
        return created.id;
      });
      await page.locator('#show-budget').click();
      await page.locator('#budget-month').evaluate(input=>{input.value='2026-03';input.dispatchEvent(new Event('change',{bubbles:true}));});
      const category=page.locator('#category-dialog'),schedule=page.locator('#budget-schedule-dialog');
      await page.locator('#new-category').click();
      await category.locator('[name=name]').fill('Carro QA');
      await category.locator('[name=subcategory_name]').fill('IPVA QA');
      await action(category,'Definir meta').click();
      await schedule.getByRole('heading',{name:'Definir meta',exact:true}).waitFor();
      assert.equal(await schedule.locator('[name=year]').inputValue(),'2026');
      await schedule.locator('[name=amount]').fill('400,00');
      for(const name of ['Janeiro','Fevereiro','Março'])await schedule.getByRole('checkbox',{name,exact:true}).check();
      const target=schedule.locator('#budget-schedule-target');
      await target.selectOption('category');
      await schedule.locator('[name=year]').fill('2027');
      await schedule.locator('[name=amount]').fill('200,00');
      await schedule.getByRole('checkbox',{name:'Abril',exact:true}).check();
      await target.selectOption('subcategory');
      assert.equal(await schedule.locator('[name=year]').inputValue(),'2026');
      assert.equal(await schedule.locator('[name=amount]').inputValue(),'400,00');
      assert.deepEqual(await schedule.locator('#budget-schedule-months input:checked').evaluateAll(inputs=>inputs.map(input=>input.value)),['1','2','3']);
      await target.selectOption('category');
      assert.equal(await schedule.locator('[name=year]').inputValue(),'2027');
      assert.equal(await schedule.locator('[name=amount]').inputValue(),'200,00');
      assert(await schedule.getByRole('checkbox',{name:'Abril',exact:true}).isChecked());
      await target.selectOption('subcategory');
      await action(schedule,'Aplicar meta').click();
      await schedule.waitFor({state:'hidden'});
      await action(category,'Salvar categoria').click();
      await category.waitFor({state:'hidden'});
      const state=await page.evaluate(async()=>{
        const base=`/api/workspaces/${workspace}`;
        const {id}= (await api(base+'/categories')).find(row=>row.name==='IPVA QA');
        const schedule=await api(base+'/budget-schedule/2026/'+id);
        const child=(result)=>result.rows.flatMap(row=>row.children).find(row=>row.category_id===id);
        const periods=await Promise.all(['2026-02','2026-04'].map(month=>api(base+'/budget/'+month)));
        return {id,schedule,planned:periods.map(period=>child(period).planned)};
      });
      assert.deepEqual(state.schedule.targets,{1:40000,2:40000,3:40000});
      const unsaved=await page.evaluate(id=>api(`/api/workspaces/${workspace}/budget-schedule/2027/${id}`),parent);
      assert.deepEqual(unsaved.targets,{});
      assert.equal(await page.evaluate(async id=>(await api('/api/workspaces/'+workspace+'/categories'))
        .find(row=>row.id===id).parent_id,state.id),parent);
      assert.deepEqual(state.planned,[40000,null]);
      await page.getByRole('button',{name:'Editar meta de Carro QA',exact:true}).waitFor();
      const edit=page.getByRole('button',{name:'Editar meta de IPVA QA',exact:true});
      if(!(await edit.isVisible())){
        const row=page.locator('#budget-table tbody tr').filter({hasText:'Carro QA'}).first();
        await row.locator('button[aria-expanded=false]').click();
      }
      await edit.click();
      const budget=page.locator('#budget-dialog');
      await page.evaluate(()=>{
        const fetchSchedule=window.fetch;
        window.qaSchedules=[];
        window.fetch=(url,options)=>{
          if(!String(url).includes('/budget-schedule/'))return fetchSchedule(url,options);
          const request={aborted:false};
          window.qaSchedules.push(request);
          if(window.qaSchedules.length===2)window.fetch=fetchSchedule;
          return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
            request.aborted=true;
            reject(options.signal.reason);
          },{once:true}));
        };
      });
      await action(budget,'Selecionar meses').click();
      await page.waitForFunction(()=>window.qaSchedules.length===1);
      await schedule.locator('[name=year]').fill('2027');
      await page.waitForFunction(()=>window.qaSchedules.length===2&&window.qaSchedules[0].aborted);
      await action(schedule,'Cancelar').click();
      await page.waitForFunction(()=>window.qaSchedules.every(request=>request.aborted));
      await action(budget,'Selecionar meses').click();
      await page.waitForFunction(()=>document.getElementById('budget-schedule-all').indeterminate);
      await schedule.getByRole('checkbox',{name:'Todos os meses',exact:true}).click();
      assert.equal(await schedule.locator('#budget-schedule-months input:checked').count(),12);
      await schedule.locator('[name=amount]').fill('500,00');
      await action(schedule,'Salvar meta').click();
      await schedule.waitFor({state:'hidden'});
      const saved=await page.evaluate(id=>api(`/api/workspaces/${workspace}/budget-schedule/2026/${id}`),state.id);
      assert.deepEqual(Object.values(saved.targets),Array(12).fill(50000));
      await page.locator('#new-category').click();
      await category.locator('[name=name]').fill('Meta adiada QA');
      await action(category,'Salvar categoria').click();
      await category.waitFor({state:'hidden'});
      assert(await schedule.isHidden());
      assert(await page.evaluate(async()=>(await api(`/api/workspaces/${workspace}/categories`)).some(row=>row.name==='Meta adiada QA')));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: oferta da meta ao criar a categoria, seleção manual, edição e todos os meses em um clique.');
      return;
    }
    if(process.argv.includes('--draft-conflict')){
      const seed=await page.evaluate(async()=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const root=await post('categories',{name:'Assinaturas QA',kind:'expense',parent_id:null});
        const child=await post('categories',{name:'Serviços QA',kind:'expense',parent_id:root.id});
        await post('budget',{category_id:child.id,scope:'forward',amount:'150',month:'2026-12'});
        return root;
      });
      const warning=page.getByRole('alertdialog');
      await page.evaluate(()=>loadLists(true));
      const close=()=>warning.getByRole('button',{name:'Fechar aviso'}).click();
      await page.locator('#show-budget').click();
      await page.locator('#budget-month').evaluate(input=>{input.value='2026-12';input.dispatchEvent(new Event('change',{bubbles:true}));});
      await page.getByRole('button',{name:'Editar meta de Assinaturas QA',exact:true}).click();
      const budget=page.locator('#budget-form'), amount=budget.locator('[name=amount]');
      await amount.fill('100,00');
      await budget.getByRole('button',{name:'Salvar meta',exact:true}).click();
      await warning.getByRole('heading',{name:'Meta incompatível'}).waitFor();
      assert.match(await warning.innerText(),/150,00.*12\/2026/s);
      await close();
      await page.waitForFunction(()=>document.activeElement===document.querySelector('#budget-form [name=amount]'));
      assert.equal(await amount.inputValue(),'100,00');
      assert.equal(await budget.locator('[name=scope]').inputValue(),'forward');
      await amount.fill('180,00');
      await budget.getByRole('button',{name:'Salvar meta',exact:true}).click();
      await page.locator('#budget-dialog').waitFor({state:'hidden'});
      await page.locator('#show-ledger').click();
      await page.locator('#new-entry').click();
      const entry=page.locator('#entry-form');
      await entry.locator('[name=description]').fill('Rascunho preservado');
      await entry.locator('[name=amount]').fill('100,00');
      await page.evaluate(id=>{document.querySelector('#entry-form [name=category_id]').value=String(id);},seed.id);
      await entry.locator('[name=kind]').selectOption('income');
      await warning.getByRole('heading',{name:'Dados incompatíveis'}).waitFor();
      assert.match(await warning.innerText(),/Assinaturas QA.*Receita/s);
      await close();
      assert.equal(await entry.locator('[name=kind]').inputValue(),'expense');
      assert.equal(await entry.locator('[name=category_id]').inputValue(),String(seed.id));
      assert.equal(await entry.locator('[name=amount]').inputValue(),'100,00');
      assert.equal(await entry.locator('[name=description]').inputValue(),'Rascunho preservado');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: aviso preciso permite voltar à meta e ao lançamento com os dados intactos.');
      return;
    }
    if(process.argv.includes('--preserve-form-drafts')){
      const other=await page.evaluate(()=>api(`/api/workspaces/${workspace}/accounts`,{
        request_key:crypto.randomUUID(),name:'Destino QA',amount:'100',initial_day:'2026-01-01',account_type:'checking'
      }));
      await page.evaluate(()=>loadLists(true));
      await page.locator('#new-entry').click();
      const entry=page.locator('#entry-form');
      const kind=entry.locator('[name=kind]'),destination=entry.locator('[name=destination_id]');
      await kind.selectOption('transfer');
      await destination.selectOption(String(other.id));
      await entry.locator('[name=description]').fill('Transferência QA');
      await entry.locator('[name=amount]').fill('100,00');
      await kind.selectOption('expense');
      assert(await destination.isDisabled());
      assert.equal(await entry.locator('[name=description]').inputValue(),'Transferência QA');
      assert.equal(await entry.locator('[name=amount]').inputValue(),'100,00');
      await kind.selectOption('transfer');
      assert.equal(await destination.inputValue(),String(other.id));
      await entry.getByRole('button',{name:'Cancelar',exact:true}).click();

      await page.locator('#show-cards').click();
      await page.locator('#new-card-purchase').click();
      const purchase=page.locator('#purchase-form');
      const repetition=purchase.locator('[name=repetition]'), mode=purchase.locator('[name=amount_mode]');
      await repetition.selectOption('installment');
      await mode.selectOption('installment');
      await purchase.locator('[name=description]').fill('Compra QA');
      await purchase.locator('[name=amount]').fill('100,00');
      await purchase.locator('[name=installments]').fill('3');
      await repetition.selectOption('single');
      assert(await mode.isDisabled());
      assert.equal(await purchase.locator('#purchase-amount-label').innerText(),'Valor total (R$)');
      assert.equal(await purchase.locator('[name=amount]').inputValue(),'100,00');
      await repetition.selectOption('installment');
      assert.equal(await mode.inputValue(),'installment');
      assert.equal(await purchase.locator('[name=installments]').inputValue(),'3');
      assert.equal(await purchase.locator('[name=description]').inputValue(),'Compra QA');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: destino de transferência e modo de valor por parcela continuam no rascunho quando o campo fica temporariamente desativado.');
      return;
    }
    if(process.argv.includes('--institution-icons')){
      const assets=[];
      page.on('response',response=>{if(response.url().includes('/bank-logos/'))assets.push([new URL(response.url()).pathname,response.status()]);});
      page.on('requestfailed',request=>{if(request.url().includes('/bank-logos/'))assets.push([new URL(request.url()).pathname,request.failure()?.errorText]);});
      const icon=async (scope,brand,state='visible')=>{
        const image=scope.locator(`img[src="/bank-logos/${brand}.png"]`).first();
        try {
          await image.waitFor({state});
          assert(await image.evaluate(async element=>{await element.decode();return element.naturalWidth>0;}));
        }catch(error){
          const card=await page.locator('#card-select').inputValue();
          throw new Error(`Ícone ${brand} indisponível: ${JSON.stringify(assets)}; cartão ${card}; ${errors}; ${await scope.innerHTML()}`,{cause:error});
        }
      };
      await page.locator('#new-account').click();
      const form=page.locator('#account-form'), name=form.locator('[name=name]'), select=form.locator('[name=institution_code]');
      await name.fill('Itaú Unibanco QA');
      await icon(form,'itau');
      await name.fill('Minha carteira QA');
      await select.selectOption('00000000');
      await form.locator('[name=account_type]').selectOption('checking');
      await form.locator('[name=initial_day]').fill('2026-01-01');
      await form.locator('[name=amount]').fill('100,00');
      await icon(form,'banco-do-brasil');
      const created=page.waitForResponse(response=>response.request().method()==='POST'&&response.url().endsWith('/accounts'));
      await form.getByRole('button',{name:'Salvar conta',exact:true}).click();
      const reply=await created;
      assert(reply.ok(), await reply.text());
      const related=await page.evaluate(async()=>{
        const base='/api/workspaces/'+workspace+'/';
        const post=(route,data)=>api(base+route,{request_key:crypto.randomUUID(),...data});
        const account=(await api(base+'accounts')).find(item=>item.name==='Minha carteira QA');
        await post('movements',{account_id:account.id,description:'Extra QA',kind:'expense',amount:'12.00',day:'2026-11-18'});
        await post('portfolio-link',{account:String(account.id),bank:'',name:'Carteira QA',revision:'0'});
        const attrs={name:'XP QA',limit:'500',initial_balance:'0',initial_day:'2026-01-01',
          opening_due:'',payment_account_id:account.id,closing_day:10,due_day:20,closing_policy:'next'};
        const quote=await post('card-preview',attrs);
        const created=await post('cards',{...attrs,expected_signature:quote.signature});
        return {account,card:created.card_id};
      });
      assert.equal(related.account.institution_code,'00000000');
      assert(await page.evaluate(async()=>{const image=new Image();image.src='/bank-logos/xp.png';await image.decode();return image.naturalWidth>0;}));
      await icon(page.locator('#accounts li').filter({hasText:'Minha carteira QA'}),'banco-do-brasil');
      assert.equal(await page.locator('#accounts li').filter({hasText:'Banco teste local'}).locator('[data-icon=bank]').count(),1);
      await page.locator('#filter-account').selectOption(String(related.account.id));
      await icon(page.locator('#filter-account').locator('..'),'banco-do-brasil');
      await page.locator('#month').evaluate(input=>{input.value='2026-11';input.dispatchEvent(new Event('change',{bubbles:true}));});
      const movement=page.locator('tr').filter({hasText:'Extra QA'});
      await movement.waitFor();
      const rowIcons=await movement.locator('img[src="/bank-logos/banco-do-brasil.png"]').count();
      assert.equal(rowIcons,2);
      await page.locator('#show-cards').click();
      await page.waitForFunction(cardId=>[...document.querySelector('#card-select').options].some(option=>option.value===String(cardId)),related.card);
      await page.waitForFunction(()=>!document.getElementById('import-card-purchases').disabled);
      await page.locator('#card-select').selectOption(String(related.card));
      assert.equal(await page.locator('#card-select').inputValue(),String(related.card));
      await icon(page.locator('#card-select').locator('..'),'xp');
      await page.locator('#import-card-purchases').click();
      await icon(page.locator('#import-account').locator('..'),'xp');
      await page.locator('#import-file').setInputFiles({name:'cartao.csv',mimeType:'text/csv',
        buffer:Buffer.from('Data;Descrição;Tipo;Valor\n18/11/2026;Importação QA;Despesa;12,00\n','utf8')});
      await page.locator('#import-invoice-month').evaluate(input=>{input.value='2026-12';input.dispatchEvent(new Event('change',{bubbles:true}));});
      await page.getByRole('button',{name:'Gerar prévia',exact:true}).click();
      await icon(page.locator('#import-summary-data'),'xp');
      const table=page.locator('#import-preview tbody');
      const mobile=process.argv.includes('--mobile');
      await icon(table,'xp',mobile?'attached':'visible');
      assert.equal(await table.locator('[data-import-field=conta]').isVisible(),!mobile);
      await page.getByRole('button',{name:'Importar selecionados',exact:true}).click();
      await page.getByText(/Importação concluída:/).waitFor();
      const destination=page.locator('#import-account');
      const mark=destination.locator('..').locator('.account-select-mark');
      assert.equal(await destination.inputValue(),'');
      assert.equal(await mark.isVisible(),false);
      assert.equal(await mark.locator('img').count(),0);
      await destination.selectOption(String(related.account.id));
      await icon(destination.locator('..'),'banco-do-brasil');
      await destination.selectOption('');
      assert.equal(await mark.isVisible(),false);
      await page.getByRole('button',{name:'Voltar aos lançamentos',exact:true}).click();
      await page.locator('#invest-open').click();
      await page.locator('#portfolio-history details').filter({hasText:'Carteiras'}).locator('summary').click();
      await icon(page.locator('#portfolio-history'),'banco-do-brasil');
      await page.locator('#menu-open').click();
      await page.locator('[data-menu-action=accounts]').click();
      await icon(page.locator('#account-catalog-items li').filter({hasText:'Minha carteira QA'}),'banco-do-brasil');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: vínculo persistente e ícones no Extrato, Cartões, Importação, Investimentos e Cadastro.');
      return;
    }
    if(process.argv.includes('--exclude-inactive-from-ledger-sidebar')){
      const archived=await page.evaluate(async()=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const account=await post('accounts',{name:'X25 fictícia',initial_day:'2026-01-01',amount:'200',account_type:'checking'});
        await post('movements',{account_id:account.id,description:'Histórico de X25 QA',amount:'8.00',kind:'expense',day:'2026-11-03'});
        await post('account-archive',{account_id:account.id,active:false,expected_active:true});
        await loadLists(true);
        return account.id;
      });
      const sidebar=page.locator('#accounts');
      assert.match(await sidebar.innerText(),/Banco teste local/);
      assert.doesNotMatch(await sidebar.innerText(),/X25 fictícia/);
      await page.locator('#month').evaluate(input=>{input.value='2026-11';input.dispatchEvent(new Event('change',{bubbles:true}));});
      await page.locator('#filter-account').selectOption(String(archived));
      await page.getByText('Histórico de X25 QA',{exact:true}).waitFor();
      await page.locator('#menu-open').click();
      await page.locator('[data-menu-action=accounts]').click();
      await page.getByRole('button',{name:'Reativar conta X25 fictícia',exact:true}).click();
      await page.locator('#account-archive-dialog').getByRole('button',{name:'Confirmar',exact:true}).click();
      await sidebar.getByRole('button',{name:'Inativar conta X25 fictícia',exact:true}).waitFor();
      assert.deepEqual(errors,[]);
      console.log('APROVADO: lista exclui a conta inativa e o filtro histórico e o cadastro continuam acessíveis.');
      return;
    }
    if(process.argv.includes('--investment-note-progress')){
      const account=await page.evaluate(async()=>{
        const url='/api/workspaces/'+workspace+'/accounts';
        return (await api(url,{request_key:crypto.randomUUID(),name:'Conta de liquidação QA',
          initial_day:'2026-01-01',amount:'1000',account_type:'brokerage'})).id;
      });
      await page.locator('#invest-open').click();
      await page.locator('#portfolio-note-open').click();
      const note=page.locator('#portfolio-note');
      await note.locator('[name=account_id]').selectOption(String(account));
      await note.locator('input[type=file]').setInputFiles(path.join(process.env.TERAKRON_QA_SINACOR,'duas-notas.pdf'));
      await note.getByRole('button',{name:'Conferir PDF',exact:true}).click();
      const confirm=note.getByRole('button',{name:'Confirmar nota',exact:true});
      await note.getByText(/O líquido calculado confere/).waitFor();
      const selector=note.locator('#portfolio-note-select');
      assert.equal(await selector.inputValue(),'0');
      const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('investment-notes/commit')),confirm.click()]);
      assert.equal(saved.status(),201,await saved.text());
      await page.waitForFunction(()=>document.querySelector('#portfolio-note-select').value==='1');
      assert(await confirm.isEnabled());
      await selector.selectOption('0');
      assert(await confirm.isDisabled());
      assert.deepEqual(errors,[]);
      console.log('APROVADO: gravar a primeira nota abre a próxima sem gravá-la e preserva o recibo ao voltar.');
      return;
    }
    if(process.argv.includes('--investment-history-cancel')){
      await page.locator('#invest-open').click();
      const open=page.locator('#note-history-open'),history=page.locator('#note-history');
      await page.evaluate(()=>{
        const original=window.fetch;
        window.qaNoteHistory=[];
        window.fetch=(url,options)=>{
          if(!String(url).includes('/investment-notes?'))return original(url,options);
          const request={aborted:false};
          window.qaNoteHistory.push(request);
          if(window.qaNoteHistory.length===2)window.fetch=original;
          return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
            request.aborted=true;
            reject(options.signal.reason);
          },{once:true}));
        };
      });
      await open.click();
      await page.waitForFunction(()=>window.qaNoteHistory.length===1);
      await history.locator('#note-history-search').fill('Corretora QA');
      await page.waitForFunction(()=>window.qaNoteHistory.length===2&&window.qaNoteHistory[0].aborted);
      await history.getByRole('button',{name:'Fechar histórico',exact:true}).click();
      await history.waitFor({state:'hidden'});
      await page.waitForFunction(()=>window.qaNoteHistory.every(request=>request.aborted));
      await open.click();
      await history.getByText('Nenhuma nota encontrada.',{exact:true}).waitFor();
      assert.equal(await history.locator('#note-history-search').inputValue(),'');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: filtros e fechamento cancelam o Histórico de notas pendente, e reabrir consulta de novo.');
      return;
    }
    if(['--investment-history-note','--investment-valuation-history','--investment-ticker-review'].some(flag=>process.argv.includes(flag))){
      const account=await page.evaluate(async ()=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{...data,request_key:crypto.randomUUID()});
        const account=(await post('accounts',{name:'Investimentos QA',amount:'0',initial_day:'2026-01-01',account_type:'brokerage'})).id;
        const cash=(await post('accounts',{name:'Conta corrente da corretora QA',amount:'0',initial_day:'2026-01-01',account_type:'checking'})).id;
        await post('portfolio-link',{account:String(account),bank:String(cash),name:'Corretora QA',revision:'0'});
        await post('asset-add',{name:'Fundo QA',asset_class:'FII'});
        await post('asset-add',{name:'Ação QA',asset_class:'Ação'});
        await post('position-add',{account:String(account),asset:'1',day:'2026-10-12',quantity:'2.5'});
        await post('position-add',{account:String(account),asset:'2',day:'2026-11-03',quantity:'1'});
        await post('quote-add',{asset:'1',day:'2026-10-19',price:'10.22',source:'Fonte QA'});
        return account;
      });
      await page.locator('#invest-open').click();
      await page.locator('#portfolio-history-open').click();
      const valuation=page.locator('#portfolio-valuation');
      await valuation.getByText(/Ação QA · Sem cotação/).first().waitFor();
      await valuation.locator('#portfolio-valuation-asset').selectOption({label:'Fundo QA'});
      await valuation.locator('tbody tr').last().getByText(/25,55/).waitFor();
      assert.match(await valuation.locator('tbody tr').last().innerText(),/19\/10\/2026.*Fonte QA/);
      await valuation.locator('#portfolio-valuation-account').selectOption(String(account));
      await valuation.locator('#portfolio-valuation-start').selectOption('2026-10');
      const october=page.waitForResponse(r=>r.url().includes('start=2026-10&end=2026-10'));
      await valuation.locator('#portfolio-valuation-end').selectOption('2026-10');
      assert.equal((await october).status(),200);
      await valuation.locator('tbody tr').getByText(/25,55/).waitFor();
      assert.equal(await valuation.locator('tbody tr').count(),1);
      await valuation.locator('#portfolio-valuation-start').selectOption('2026-11');
      await valuation.getByText(/Escolha até 120 meses em ordem/).waitFor();
      assert.equal(await valuation.locator('#portfolio-valuation-asset').inputValue(),'1');
      await valuation.getByRole('button',{name:/Investimentos/}).click();
      await page.getByRole('button',{name:'Desempenho',exact:true}).filter({visible:true}).first().click();
      await page.getByRole('button',{name:'Balanço patrimonial',exact:true}).filter({visible:true}).first().click();
      const balancePanel=page.locator('#portfolio-balance');
      const missingQuote=balancePanel.getByText(/Ação QA · Sem cotação/).first();
      await missingQuote.waitFor({state:'attached'});
      await missingQuote.evaluate(e=>{for(let a=e.parentElement;a;a=a.parentElement)if(a.tagName==='DETAILS')a.open=true;});
      await missingQuote.waitFor();
      await balancePanel.locator('input[type=month]').evaluate(input=>{
        input.value='2026-10';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      await balancePanel.getByText('Fechamento em 31/10/2026').waitFor();
      assert.match(await balancePanel.locator('tbody').innerText(),/Posições com cotação\s+R\$\s*25,55/);
      await balancePanel.getByRole('button',{name:/Investimentos/}).click();
      console.log('APROVADO: evolução histórica, competência, conta e balanço com cobertura parcial.');
      if(process.argv.includes('--investment-valuation-history')&&!process.argv.includes('--investment-history-note'))return;
      await page.getByRole('button',{name:'Movimentações',exact:true}).filter({visible:true}).first().click();
      await page.getByRole('button',{name:'Importar notas de corretagem',exact:true}).filter({visible:true}).first().click();
      const note=page.locator('#portfolio-note');
      const review=note.locator('#portfolio-note-review');
      const confirm=note.locator('#portfolio-note-confirm');
      const status=note.locator('#portfolio-note-status');
      const samples=process.env.TERAKRON_QA_SINACOR;
      await note.locator('[name=account_id]').selectOption(String(account));
      const file=note.locator('input[type=file]');
      async function chooseFile(name) {
        if (!await review.isVisible()) await note.getByRole('button',{name:'Alterar PDFs'}).click();
        await file.setInputFiles(path.join(samples,name));
      }
      await chooseFile('divergente.pdf');
      await review.click();
      if(process.argv.includes('--investment-ticker-review')){
        await note.getByText(/Identificação pendente: EMPRESA FICTÍCIA ON/).filter({visible:true}).first().waitFor();
        await note.getByRole('button',{name:'Validar ticker',exact:true}).first().waitFor();
        assert.equal(await confirm.isDisabled(),true);
        assert.match(await note.locator('#portfolio-note-totals').innerText(),/Líquido da nota\s+R\$\s*9,82/);
        console.log('APROVADO: nota fictícia lida, líquido de R$ 9,82 e identificação pendente com ação para validar ticker.');
        return;
      }
      await note.locator('#note-difference').waitFor();
      assert.match(await note.locator('#note-difference').innerText(),/Diferença entre impresso e calculado/i);
      assert.equal(await confirm.isDisabled(),true);
      await chooseFile('opcoes.pdf');
      await review.click();
      await note.getByText(/linha de negociação ilegível/).waitFor();
      await chooseFile('premios.pdf');
      await review.click();
      await note.getByText(/O líquido calculado confere/).waitFor();
      await note.getByText('FAKXA999 · 12/26',{exact:true}).waitFor();
      await chooseFile('valida.pdf');
      await review.click();
      await note.getByText(/O líquido calculado confere/).waitFor();
      assert.match(await note.locator('#portfolio-note-totals').innerText(),/IRRF retido.*0,02/s);
      assert.match(await note.locator('#portfolio-note-facts').innerText(),/Pregão.*Liquidação.*Conta de liquidação/s);
      assert(await note.locator('.portfolio-note-asset table').count()>0);
      assert(await note.locator('.portfolio-note-layout').evaluate(layout=>{
        const summary=layout.querySelector('aside').getBoundingClientRect();
        const assets=layout.querySelector('#portfolio-note-groups').getBoundingClientRect();
        return innerWidth<=760?assets.top>=summary.bottom:assets.left>=summary.right;
      }));
      const before=await page.evaluate(async()=>api('/api/workspaces/'+workspace+'/investments'));
      const balances=await page.evaluate(async()=>api('/api/workspaces/'+workspace+'/accounts'));
      const [response]=await Promise.all([
        page.waitForResponse(r=>r.url().includes('investment-notes/commit')),confirm.click()
      ]);
      assert.equal(response.status(),201,await response.text());
      assert.equal((await response.json()).already_saved,false);
      await status.filter({hasText:'Nota confirmada'}).waitFor();
      await review.click();
      await note.getByText(/O líquido calculado confere/).waitFor();
      await confirm.click();
      await status.filter({hasText:'Esta nota já foi confirmada'}).waitFor();
      const registrations=await page.evaluate(async()=>{
        const result=await api('/api/workspaces/'+workspace+'/audit');
        return result.rows.filter(row=>row.entity==='investment_notes');
      });
      assert.equal(registrations.length,1);
      assert.equal(registrations[0].action,'investment-note-confirm');
      assert.match(registrations[0].actor,/^beta:/);
      assert.equal(registrations[0].after.account_id,account);
      assert(!('document_sha256' in registrations[0].after)&&!('trades_json' in registrations[0].after));
      let interceptedCommit, releaseCommit;
      const commitReceived=new Promise(resolve=>{interceptedCommit=resolve;});
      const commitGate=new Promise(resolve=>{releaseCommit=resolve;});
      await page.route('**/investment-notes/commit',async route=>{
        const response=await route.fetch();
        interceptedCommit(response.status());
        await commitGate;await route.fulfill({response});
      },{times:1});
      await review.click();
      await note.getByText(/O líquido calculado confere/).waitFor();
      await confirm.click();
      assert.equal(await commitReceived,201);
      const closeNote=note.getByRole('button',{name:'Fechar conferência da nota'});
      await closeNote.click();
      let interceptedCatalog, releaseCatalog;
      const catalogReceived=new Promise(resolve=>{interceptedCatalog=resolve;});
      const catalogGate=new Promise(resolve=>{releaseCatalog=resolve;});
      await page.route('**/investment-note-accounts',async route=>{
        interceptedCatalog();await catalogGate;await route.continue().catch(()=>{});
      },{times:1});
      await page.locator('#portfolio-note-open').click();
      await catalogReceived;
      try{
        await file.setInputFiles(path.join(samples,'divergente.pdf'));
        const finished=page.waitForResponse(r=>r.url().endsWith('investment-notes/commit'));
        releaseCommit();
        await finished;
        assert(await review.isDisabled(),'O recibo antigo não pode desbloquear uma nova consulta.');
      }finally{releaseCommit();releaseCatalog();}
      await note.locator('[name=account_id]').selectOption(String(account));
      await review.click();
      await note.getByText(/Diferença de/).waitFor();
      const content=(await readFile(path.join(samples,'valida.pdf'))).toString('base64');
      const changedPdf=(await readFile(path.join(samples,'valida.pdf'))).toString('latin1')+'\n';
      const changedContent=Buffer.from(changedPdf,'latin1').toString('base64');
      const replay=await page.evaluate(async ({content,changedContent,account})=>{
        const base='/api/workspaces/'+workspace+'/';
        const other=(await api(base+'accounts',{request_key:crypto.randomUUID(),name:'Segunda corretora QA',
          initial_day:'2026-01-01',amount:'0',account_type:'brokerage'})).id;
        const preview=await api(base+'investment-notes/preview',{content,account_id:account});
        if(preview.previous_note?.match!=='same_pdf')throw Error('A conferência não reconheceu a nota confirmada.');
        const rejected=async(path,body)=>{
          try{await api(base+path,body);return 200;}catch(error){return error.status;}
        };
        const wrongAccountSignature=await rejected('investment-notes/commit',{content,account_id:other,signature:preview.signature});
        const second=await api(base+'investment-notes/preview',{content,account_id:other});
        if(second.previous_note?.match!=='other_account')throw Error('A conferência perdeu a conta do PDF confirmado.');
        const sameDocument=await rejected('investment-notes/commit',{content,account_id:other,signature:second.signature});
        const changed=await api(base+'investment-notes/preview',{content:changedContent,account_id:account});
        if(changed.previous_note?.match!=='same_number')throw Error('A conferência perdeu o número da nota confirmada.');
        const sameKey=await rejected('investment-notes/commit',{content:changedContent,account_id:account,signature:changed.signature});
        const reencoded=await api(base+'investment-notes/preview',{content:changedContent,account_id:other});
        if(reencoded.previous_note?.match!=='other_account')throw Error('O mesmo conteúdo não deve ser importado em outra conta.');
        const otherEncoding=await rejected('investment-notes/commit',{content:changedContent,account_id:other,signature:reencoded.signature});
        const unauthorized=await fetch(base+'investment-notes/preview',{method:'POST',credentials:'omit',
          headers:{'Content-Type':'application/json'},body:JSON.stringify({content,account_id:account})});
        return {wrongAccountSignature,sameDocument,sameKey,otherEncoding,anonymous:unauthorized.status,other};
      },{content,changedContent,account});
      assert.equal(replay.wrongAccountSignature,400);
      assert.equal(replay.sameDocument,400);
      assert.equal(replay.sameKey,400);
      assert.equal(replay.otherEncoding,400);
      assert.equal(replay.anonymous,401);
      if(process.argv.includes('--note-digest-guard')){
        if(process.argv.includes('--investment-session-reset')){
          await note.getByRole('button',{name:'Fechar conferência da nota'}).click();
          await page.locator('#note-history-open').click();
          await page.locator('#note-history').getByRole('button',{name:/Ver nota/}).first().click();
          await page.locator('#note-settle-open').click();
          await page.locator('#note-settle-status').getByText(/Liquidação registrada/).waitFor();
          assert((await page.locator('#note-detail-context').textContent()).includes('Investimentos QA'));
          await page.evaluate(()=>resetSession());
          for(const id of ['note-settle','note-detail','note-history','portfolio-balance','portfolio-valuation','invest-dialog']){
            assert(await page.locator('#'+id).isHidden(),id);
          }
          for(const id of ['note-detail-context','note-settle-name','note-history-rows','note-settle-account',
            'portfolio-balance-items','portfolio-valuation-rows','portfolio-history']){
            assert.equal(await page.locator('#'+id).textContent(),'',id);
          }
          assert.deepEqual(errors,[]);
        }
        console.log('APROVADO: catálogo de contas preservado e a nota regravada é bloqueada em outra conta.');
        return;
      }
      const after=await page.evaluate(async()=>api('/api/workspaces/'+workspace+'/investments'));
      const currentBalances=await page.evaluate(async()=>api('/api/workspaces/'+workspace+'/accounts'));
      assert.deepEqual(after,before);
      const parsedDraft=await page.evaluate(({content,account})=>api('/api/workspaces/'+workspace+'/investment-notes/preview',{content,account_id:account}),{content,account});
      const postedAccount=parsedDraft.cash_account_id;
      assert.notEqual(postedAccount,account);
      assert.equal(currentBalances.find(a=>a.id===postedAccount).cents-balances.find(a=>a.id===postedAccount).cents,parsedDraft.reported_net_cents);
      assert.deepEqual(currentBalances.filter(a=>a.id!==replay.other&&a.id!==postedAccount),balances.filter(a=>a.id!==postedAccount));
      await note.getByRole('button',{name:'Fechar conferência da nota'}).click();
      await page.locator('#note-history-open').click();
      const ledger=page.locator('#note-history');
      await ledger.getByRole('searchbox').fill('inexistente');
      await ledger.getByText('Nenhuma nota encontrada.').waitFor();
      await ledger.getByRole('searchbox').fill('xp');
      const first=ledger.getByRole('button',{name:/Ver nota /});
      await first.waitFor();
      assert.equal(await first.count(),1);
      const brokerFilter=ledger.getByRole('button',{name:'Filtrar por Corretora',exact:true});
      await brokerFilter.click();
      const brokerField=ledger.getByRole('searchbox',{name:'Filtrar por Corretora',exact:true});
      const filterRequest=page.waitForResponse(r=>new URL(r.url()).searchParams.get('broker_query')==='corretora inexistente');
      await brokerField.fill('corretora inexistente');
      assert.equal((await filterRequest).status(),200);
      await ledger.getByText('Nenhuma nota encontrada.').waitFor();
      await brokerField.fill('XP');
      await first.waitFor();
      await brokerField.fill('');
      await first.waitFor();
      await brokerFilter.click();
      await first.click();
      const details=page.locator('#note-detail');
      await details.waitFor({state:'visible'});
      assert.match(await details.locator('p').innerText(),/Investimentos QA · Pregão em .* · Liquidação em /);
      assert.equal(await details.locator('tbody tr').count(),2);
      assert.match(await details.locator('tbody').innerText(),/Compra.*Venda/s);
      await page.evaluate(()=>{
        const fetchSettlement=window.fetch;
        window.fetch=(url,options)=>{
          if(!String(url).endsWith('/investment-notes/settlement-preview'))return fetchSettlement(url,options);
          window.fetch=fetchSettlement;
          window.qaSettlementAborted=false;
          return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
            window.qaSettlementAborted=true;
            reject(options.signal.reason);
          },{once:true}));
        };
      });
      await details.getByRole('button',{name:'Liquidação da nota'}).click();
      await page.waitForFunction(()=>window.qaSettlementAborted===false);
      await page.getByRole('button',{name:'Fechar liquidação'}).click();
      await page.waitForFunction(()=>window.qaSettlementAborted===true);
      await details.getByRole('button',{name:'Liquidação da nota'}).click();
      await page.locator('#note-settle-status').getByText('Liquidação registrada no Extrato.').waitFor();
      await page.getByRole('button',{name:'Fechar liquidação'}).click();
      await details.getByRole('button',{name:'Fechar'}).click();
      assert.equal(await ledger.getByRole('searchbox').inputValue(),'xp');
      const historyCodes=await page.evaluate(async()=>{
        const route='/api/workspaces/'+workspace+'/investment-notes';
        return Promise.all([fetch(route,{credentials:'omit'}),fetch(route+'/99999'),fetch(route+'?before=-1'),
          fetch(route.replace(workspace,crypto.randomUUID()))].map(async r=>(await r).status));
      });
      assert.deepEqual(historyCodes,[401,404,400,401]);
      const mixedContent=(await readFile(path.join(samples,'day-parcial.pdf'))).toString('base64');
      const liquidity=await page.evaluate(async({account,bank,mixedContent})=>{
        const base='/api/workspaces/'+workspace+'/';
        const mixed={account_id:account,content:mixedContent,review_day_trades:true};
        const draft=await api(base+'investment-notes/preview',mixed);
        const {id:note_id}=await api(base+'investment-notes/commit',{...mixed,signature:draft.signature});
        const post=(path,data)=>api(base+path,data);
        const preview=(account_id)=>post('investment-notes/settlement-preview',{note_id,account_id});
        const failed=async action=>{try{await action();return 200;}catch(error){return error.status;}};
        const unlinked=await failed(()=>preview(bank));
        await post('portfolio-link',{account:String(account),bank:String(bank),name:'Carteira XP QA',revision:'1',request_key:crypto.randomUUID()});
        const old=await preview(bank);
        const amount=(old.net_cents/100).toFixed(2);
        await post('movements',{request_key:crypto.randomUUID(),kind:'income',account_id:bank,description:'Crédito de liquidação XP QA',amount,day:old.settlement_day});
        await post('movements',{request_key:crypto.randomUUID(),kind:'income',account_id:bank,description:'Outro crédito do mesmo valor QA',amount,day:old.settlement_day});
        const stale=await failed(()=>post('investment-notes/settlement',{note_id,account_id:bank,revision:old.revision,choice:'create'}));
        const fresh=await preview(bank);
        const store=()=>api(base+'accounts');
        const before=await store();
        const body={note_id,account_id:bank,revision:fresh.revision,choice:'link',movement_id:fresh.matches[0].id};
        const first=await post('investment-notes/settlement',body);
        const second=await post('investment-notes/settlement',body);
        const wrong=await failed(()=>post('investment-notes/settlement',{...body,movement_id:fresh.matches[1].id}));
        const after=await store();
        return {unlinked,stale,wrong,before,after,first,second};
      },{account,bank:bankId,mixedContent});
      assert.equal(liquidity.unlinked,400);assert.equal(liquidity.stale,400);assert.equal(liquidity.wrong,400);
      assert.deepEqual(liquidity.before,liquidity.after);
      assert.equal(liquidity.first.already_saved,false);assert.equal(liquidity.second.already_saved,true);
      assert.equal(liquidity.first.entry_id,liquidity.second.entry_id);
      for(const [filename,net,future] of [['debito.pdf',-1019,false],['futura.pdf',981,true]]){
        const content=(await readFile(path.join(samples,filename))).toString('base64');
        const result=await page.evaluate(async({content,account})=>{
          const base='/api/workspaces/'+workspace+'/';
          const route=base+'investment-notes/';
          const balance=async()=>(await api(base+'accounts')).find(a=>a.id===account).cents;
          const preview=await api(route+'preview',{content,account_id:account});
          const before=await balance();
          const draft={content,account_id:account,cash_account_id:preview.cash_account_id,signature:preview.signature};
          let warned=false;
          let note;
          try{
            note=await api(route+'commit',draft);
          }catch(error){
            if(!error.balanceConfirmation)throw error;
            if(await balance()!==before)throw Error('A prévia de saldo negativo alterou o caixa.');
            warned=true;
            if((await api(base+'investment-notes?q='+preview.number)).rows.length)throw Error('A nota ficou gravada após a reversão.');
            note=await api(route+'commit',{...draft,balance_confirmation:error.balanceConfirmation});
          }
          const ids={note_id:note.id,account_id:account};
          const plan=await api(route+'settlement-preview',ids);
          const first=plan.existing;
          if(!first||first.state!==note.settlement_state)throw Error('A importação não vinculou o caixa.');
          const data={...ids,choice:'create',revision:plan.revision};
          const retry=await api(route+'commit',draft);
          const filter='?account_id='+account+'&include_planned='+(plan.future?'1':'0');
          const statement=await api(base+'statement/'+plan.settlement_day.slice(0,7)+filter);
          const posted=statement.rows.filter(row=>row.description==='Liquidação XP · Nota '+plan.number);
          const delta=(await balance())-before;
          let afterDeletion;
          if(plan.net_cents<0){
            const entry=statement.rows.find(r=>r.description==='Liquidação XP · Nota '+plan.number);
            await api(base+'delete-entry',{request_key:crypto.randomUUID(),entry_id:first.entry_id,expected_revision:entry.revision,deleted:true});
            const changed=await api(route+'settlement-preview',ids);
            try{await api(route+'settlement',data);}catch(error){afterDeletion=[changed.existing.state,error.status,(await balance())-before];}
          }
          return {net:plan.net_cents,future:plan.future,delta,first,retry,warned,afterDeletion,
                  posted:posted.map(row=>[row.day,row.cents]),expectedDay:plan.settlement_day,
                  differentDays:plan.settlement_day>plan.trading_day};
        },{content,account:replay.other});
        assert.equal(result.net,net);assert.equal(result.future,future);assert.ok(result.differentDays);
        assert.equal(result.delta,future?0:net);assert.equal(result.retry.already_saved,true);
        assert.equal(result.first.entry_id===null,net===0);
        assert.deepEqual(result.posted,net===0?[]:[[result.expectedDay,net]]);
        assert.equal(result.warned,net<0);
        if(net<0)assert.deepEqual(result.afterDeletion,['deleted',400,0]);
      }
      assert.deepEqual(errors,[]);
      const partial=(await readFile(path.join(samples,'day-parcial.pdf'))).toString('base64');
      const incomplete=(await readFile(path.join(samples,'day-incompleta.pdf'))).toString('base64');
      const parsed=await page.evaluate(async({account,partial,incomplete})=>{
        const base='/api/workspaces/'+workspace+'/investment-notes';
        const draft={content:partial,account_id:account,review_day_trades:true};
        const preview=await api(base+'/preview',draft);
        const saved=await api(base+'/commit',{...draft,signature:preview.signature});
        const detail=await api(base+'/'+saved.id);
        let reason;
        try{await api(base+'/preview',{...draft,content:incomplete});}catch(error){reason=error.message;}
        return {number:detail.number,quantities:detail.trades.map(t=>[t.quantity,t.day_trade_quantity,t.regular_quantity]),reason};
      },{account,partial,incomplete});
      assert.deepEqual(parsed.quantities,[[2,2,0],[3,2,1]]);
      assert.match(parsed.reason,/falta a compra ou venda correspondente/);
      await ledger.getByRole('searchbox').fill(parsed.number);
      await ledger.getByRole('button',{name:'Ver nota '+parsed.number,exact:true}).click();
      async function checkMixed(panel){
        const quantities=table=>table.locator('tbody tr td:nth-child('+(panel===note?2:3)+')').allTextContents();
        const day=panel.getByRole('table',{name:/^Day trade/});
        await day.waitFor();
        assert.deepEqual(await quantities(day),['2','2']);
        assert.deepEqual(await quantities(panel.getByRole('table',{name:/^Operações normais/})),['1']);
      }
      await checkMixed(details);
      await details.getByRole('button',{name:'Fechar',exact:true}).click();
      await ledger.getByRole('button',{name:'Fechar histórico'}).click();
      const compatibleContent=(await readFile(path.join(samples,'premios.pdf'))).toString('base64');
      const priorCash=await page.evaluate(async({content,account,bank})=>{
        const base='/api/workspaces/'+workspace+'/';
        const p=await api(base+'investment-notes/preview',{content,account_id:account});
        await api(base+'movements',{account_id:bank,day:p.settlement_day,description:'Crédito já lançado QA',
          kind:'income',amount:(p.reported_net_cents/100).toFixed(2),request_key:crypto.randomUUID()});
        for(let index=0;index<50;index++)await api(base+'movements',{account_id:bank,day:p.settlement_day,
          description:'Outra correspondência '+index,kind:'income',amount:(p.reported_net_cents/100).toFixed(2),request_key:crypto.randomUUID()});
        return (await api(base+'accounts')).find(a=>a.id===bank).cents;
      },{content:compatibleContent,account,bank:bankId});
      await page.locator('#portfolio-note-open').click();
      await note.locator('[name=account_id]').selectOption(String(account));
      await file.setInputFiles(path.join(samples,'day-incompleta.pdf'));await review.click();
      await note.getByText(/falta a compra ou venda correspondente/).waitFor();
      assert(await note.locator('#portfolio-note-confirm').isDisabled());
      await file.setInputFiles(path.join(samples,'day-parcial.pdf'));await review.click();await checkMixed(note);
      await confirm.click();
      await status.filter({hasText:'Esta nota já foi confirmada'}).waitFor();
      await file.setInputFiles(path.join(samples,'premios.pdf'));await review.click();
      await note.getByText(/O líquido calculado confere/).waitFor();await confirm.click();
      const settle=page.locator('#note-settle');
      const saved=settle.getByRole('button',{name:'Confirmar liquidação'});
      await settle.getByText('Escolha como tratar o lançamento encontrado.').waitFor();
      assert(await saved.isDisabled());
      await settle.getByRole('radio',{name:/Crédito já lançado QA/}).check();
      const more=settle.getByRole('button',{name:'Ver mais lançamentos'});
      let releasePage;
      const heldPage=new Promise(resolve=>{releasePage=resolve;});
      await page.route('**/investment-notes/settlement-preview',async route=>{
        await heldPage;
        await route.fulfill({status:503,json:{error:'Busca adicional indisponível QA'}});
      },{times:1});
      try{
        await more.click();
        assert(await more.isDisabled());
        await more.evaluate(button=>button.click());
      }finally{releasePage();}
      await settle.getByText(/Busca adicional indisponível QA/).waitFor();
      assert(await settle.getByRole('radio',{name:/Crédito já lançado QA/}).isChecked());
      assert(await more.isEnabled());
      await more.click();
      await settle.getByRole('radio',{name:/Outra correspondência 49”/}).waitFor();
      assert(await settle.getByRole('radio',{name:/Crédito já lançado QA/}).isChecked());
      await settle.getByRole('button',{name:'Confirmar vínculo'}).click();
      await settle.getByText('Liquidação registrada no Extrato.').waitFor();
      assert.equal(await page.evaluate(async bank=>(await api('/api/workspaces/'+workspace+'/accounts')).find(a=>a.id===bank).cents,bankId),priorCash);
      await settle.getByRole('button',{name:'Fechar liquidação'}).click();
      await note.getByRole('button',{name:'Fechar conferência da nota'}).click();
      const multi=(await readFile(path.join(samples,'duas-notas.pdf'))).toString('base64');
      const combined=await page.evaluate(async({multi,account})=>{
        const route='/api/workspaces/'+workspace+'/investment-notes';
        const source={content:multi,account_id:account,review_day_trades:true};
        const {notes}=await api(route+'/preview',{...source,list_notes:true});
        const [known,zero]=notes;
        const draft={...source,note_index:zero.note_index,cash_account_id:zero.cash_account_id};
        let mismatch;
        try{await api(route+'/commit',{...draft,signature:known.signature});}catch(error){mismatch=error.status;}
        return {count:notes.length,known:known.previous_note.match,net:zero.reported_net_cents,
          number:zero.number,mismatch};
      },{multi,account});
      assert.equal(combined.count,2);
      assert.equal(combined.known,'same_number');
      assert.equal(combined.mismatch,400);
      assert.equal(combined.net,0);
      await page.locator('#portfolio-note-open').click();
      await note.locator('[name=account_id]').selectOption(String(account));
      await file.setInputFiles(path.join(samples,'duas-notas.pdf'));
      await review.click();
      await status.getByText('Esta nota já está cadastrada nesta conta.').waitFor();
      assert(await confirm.isDisabled());
      await note.getByRole('button',{name:'Pular nota'}).click();
      assert(await confirm.isEnabled(),await status.textContent());
      const [multiCommit]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/investment-notes/commit')),confirm.click()]);
      assert.equal(multiCommit.status(),201);
      assert.equal((await multiCommit.json()).settlement_state,'zero');
      await status.getByText(/Nota confirmada/).waitFor();
      await note.locator('#portfolio-note-select').selectOption('0');
      await note.locator('#portfolio-note-select').selectOption('1');
      assert(await confirm.isDisabled());
      await note.getByRole('button',{name:'Fechar conferência da nota'}).click();
      await page.locator('#portfolio-manage').click();
      await page.locator('#invest-action').selectOption('cash');
      const cashField=page.locator('#invest-form [name=account]');
      await cashField.selectOption(String(bankId));
      await cashField.selectOption(String(account));
      await page.locator('#invest-action').selectOption('asset-add');
      const assetForm=page.locator('#invest-form');
      await assetForm.locator('[name=name]').fill('Ativo com identificadores QA');
      await assetForm.locator('[name=asset_class]').selectOption('Fundo');
      await assetForm.getByLabel('Código de negociação').fill('qaab11');
      await assetForm.getByLabel('CNPJ do emissor ou fundo').fill('12.ABC.345/01DE-34');
      await assetForm.getByRole('button',{name:'Salvar'}).click();
      await page.locator('#invest-result').getByText(/dígitos verificadores/).waitFor();
      assert.equal(await assetForm.locator('[name=name]').inputValue(),'Ativo com identificadores QA');
      await assetForm.getByLabel('CNPJ do emissor ou fundo').fill('12.ABC.345/01DE-35');
      const [assetSaved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/asset-add')),assetForm.getByRole('button',{name:'Salvar'}).click()]);
      assert.ok(assetSaved.ok());
      await page.locator('#invest-action').selectOption('asset-edit');
      await assetForm.locator('[name=asset]').selectOption({label:'Ativo com identificadores QA'});
      assert.equal(await assetForm.getByLabel('Código de negociação').inputValue(),'QAAB11');
      assert.equal(await assetForm.getByLabel('CNPJ do emissor ou fundo').inputValue(),'12ABC34501DE35');
      await page.locator('#invest-dialog').evaluate(dialog=>dialog.close());
      console.log('APROVADO: histórico, caixa por liquidação e quantidades de day trade no PDF fictício.');
      return;
    }
    if(process.argv.includes('--investment-cash-operations')){
      const broker=await page.evaluate(async bank=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{...data,request_key:crypto.randomUUID()});
        const {id}=await post('accounts',{name:'Corretora caixa QA',amount:'150',initial_day:'2026-01-01',account_type:'brokerage'});
        await post('portfolio-link',{account:String(id),bank:String(bank),name:'Carteira fictícia',revision:'0'});
        return id;
      },bankId);
      await page.reload();
      const form=page.locator('#entry-form');
      const cases=[
        ['Aplicação','transfer',bankId,broker],['Resgate','transfer',broker,bankId],
        ['Transferência','transfer',broker,null],['Rendimento','income',broker],['Juros','income',broker],
        ...['Perda','Custos operacionais','IR','IOF','Custódia'].map(name=>[name,'expense',broker])
      ];
      for(const [name,kind,source,destination] of cases){
        await page.locator('#invest-open').click();
        await page.locator('#portfolio-cash').click();
        await page.locator('#portfolio-option').selectOption(String(broker));
        await page.locator('#portfolio-next').click();
        await page.locator('#portfolio-option').selectOption(name);
        await page.locator('#portfolio-next').click();
        await form.waitFor({state:'visible'});
        assert.equal(await form.locator('[name=kind]').inputValue(),kind,name);
        assert.equal(await form.locator('[name=account_id]').inputValue(),String(source),name);
        assert.equal(await form.locator('[name=description]').inputValue(),name);
        if(kind==='transfer'){
          assert.equal(await form.locator('[name=destination_id]').inputValue(),destination?String(destination):'',name);
          if(!destination)await form.locator('[name=destination_id]').selectOption(String(bankId));
        }
        await form.locator('[name=status]').selectOption('movements');
        await form.locator('[name=amount]').fill('1,00');
        const posted=page.waitForResponse(r=>r.url().endsWith('/movements')&&r.request().method()==='POST');
        await form.getByRole('button',{name:'Salvar lançamento'}).click();
        const response=await posted;
        assert.ok(response.ok(),name+' '+JSON.stringify(await response.json()));
        await form.waitFor({state:'hidden'});
      }
      const balances=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/accounts'));
      assert.equal(balances.find(a=>a.id===broker).cents,14600);
      await page.locator('#invest-open').click();
      await page.locator('#portfolio-cash').click();
      await page.locator('#portfolio-option').selectOption(String(broker));
      await page.locator('#portfolio-next').click();
      await page.locator('#portfolio-option').selectOption('Resgate');
      const other=await context.newPage();
      await other.goto(qa_url);
      await other.waitForFunction(()=>Boolean(workspace));
      const newBank=await other.evaluate(async account=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{...data,request_key:crypto.randomUUID()});
        const {id}=await post('accounts',{name:'Novo caixa em outra aba',amount:'0',initial_day:'2026-01-01',account_type:'checking'});
        await post('portfolio-link',{account:String(account),bank:String(id),name:'Carteira fictícia',revision:'1'});
        return id;
      },broker);
      await other.close();
      await page.locator('#portfolio-next').click();
      await form.waitFor({state:'visible'});
      assert.equal(await form.locator('[name=destination_id]').inputValue(),String(newBank));
      assert.equal(await form.locator('[name=destination_id] option:checked').innerText(),'Novo caixa em outra aba');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: dez operações da carteira no Extrato e sentido da aplicação e do resgate.');
      return;
    }
    if(process.argv.includes('--investment-read-order')){
      const addAsset=name=>page.evaluate(name=>api('/api/workspaces/'+workspace+'/asset-add',
        {name,asset_class:'FII',request_key:crypto.randomUUID()}),name);
      async function holdInvestments(){
        let received,release;
        const read=new Promise(resolve=>{received=resolve;});
        const hold=new Promise(resolve=>{release=resolve;});
        await page.route('**/investments',async route=>{
          const response=await route.fetch();
          received(response.status());
          await hold;
          await route.fulfill({response}).catch(()=>{});
        },{times:1});
        return {read,release};
      }
      const investments=page.locator('#invest-open'),summary=page.locator('#portfolio-summary');
      await addAsset('Primeiro ativo QA');
      const home=await holdInvestments();
      try{
        await investments.click();
        assert.equal(await home.read,200);
        await page.locator('#show-ledger').click();
        await addAsset('Segundo ativo QA');
        await investments.click();
        await summary.getByText(/2 ativo/).waitFor();
      }finally{home.release();}
      await page.waitForLoadState('networkidle');
      assert.match(await summary.textContent(),/2 ativo/);

      const capture=await holdInvestments();
      const manage=page.locator('#portfolio-manage'),dialog=page.locator('#invest-dialog');
      const history=dialog.locator('#invest-history').getByText('Terceiro ativo QA',{exact:false});
      try{
        await manage.click();
        assert.equal(await capture.read,200);
        await dialog.locator('#invest-close').click();
        await addAsset('Terceiro ativo QA');
        await manage.click();
        await history.waitFor({state:'attached'});
      }finally{capture.release();}
      await page.waitForLoadState('networkidle');
      assert.equal(await history.count(),1);
      const account=await page.evaluate(async bank=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{...data,request_key:crypto.randomUUID()});
        const {id}=await post('accounts',{name:'Corretora para fluxo QA',amount:'25.00',account_type:'brokerage',initial_day:'2026-01-01'});
        await post('movements',{account_id:id,destination_id:bank,kind:'transfer',day:'2026-10-03',description:'Saída da corretora QA',amount:'6.00'});
        return id;
      },bankId);
      await dialog.locator('#invest-close').click();
      await manage.click();
      const fieldErrors=await page.evaluate(async account=>{
        const base='/api/workspaces/'+workspace+'/';
        const cases=[
          ['position-add',{account:String(account),asset:'1',day:'2026-10-07',quantity:'indefinida'}],
          ['quote-add',{asset:'1',day:'2026-10-07',price:'1,123456789',source:'Corretora QA'}],
          ['event-add',{account:String(account),asset:'1',day:'2026-10-40',description:'Evento fictício'}],
          ['event-add',{account:'Conta inválida',asset:'1',day:'2026-10-07',description:'Evento fictício'}],
          ['portfolio-link',{account:String(account),bank:'Conta inválida',revision:'0',name:'Vínculo inválido QA'}],
        ];
        const errors=[];
        for(const [route,body] of cases){
          try{await api(base+route,{...body,request_key:crypto.randomUUID()});}
          catch(error){errors.push([error.status,error.field]);}
        }
        return errors;
      },account);
      assert.deepEqual(fieldErrors,[[400,'quantity'],[400,'price'],[400,'day'],[400,'account'],[400,'bank']]);
      const investForm=dialog.locator('#invest-form');
      const saveInvestment=investForm.locator('button.primary');
      await dialog.locator('#invest-action').selectOption('asset-add');
      await investForm.locator('[name=asset_class]').selectOption('FII');
      await investForm.locator('[name=name]').fill('Ativo enviado QA');
      const staleSaveRefresh=await holdInvestments();
      try{
        await saveInvestment.click();
        assert.equal(await staleSaveRefresh.read,200);
        await investForm.locator('[name=name]').fill('Rascunho posterior QA');
      }finally{staleSaveRefresh.release();}
      await dialog.locator('#invest-history').getByText(/Ativo enviado QA/).waitFor({state:'attached'});
      assert.equal(await investForm.locator('[name=name]').inputValue(),'Rascunho posterior QA');

      await dialog.locator('#invest-action').selectOption('event-add');
      await investForm.locator('[name=account]').selectOption(String(account));
      await investForm.locator('[name=asset]').selectOption({label:'Ativo enviado QA'});
      await investForm.locator('[name=description]').fill('Evento único após falha de leitura QA');
      await page.route('**/investments',route=>route.fulfill({status:503,json:{error:'Leitura indisponível QA'}}),{times:1});
      await saveInvestment.click();
      await dialog.locator('#invest-result').getByText(/Registro salvo/).waitFor();
      assert.equal(await investForm.locator('[name=description]').inputValue(),'Evento único após falha de leitura QA');
      await saveInvestment.click();
      const savedEvent=dialog.locator('#invest-history').getByText(/Evento único após falha de leitura QA/);
      await savedEvent.waitFor({state:'attached'});
      assert.equal(await savedEvent.count(),1);
      await dialog.locator('#invest-action').selectOption('cash');
      const filters=dialog.locator('#invest-form');
      await filters.locator('[name=account]').selectOption(String(account));
      await filters.locator('[name=month]').fill('2026-10');
      const read=filters.locator('button.primary');
      const statement='**/statement/2026-10?account_id='+account;
      let started,release;
      const arrived=new Promise(resolve=>{started=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route(statement,async route=>{started();await held;await route.continue();},{times:1});
      try{
        await read.click();
        await arrived;
        await filters.locator('[name=month]').fill('2026-11');
      }finally{release();}
      await read.waitFor();
      await page.waitForLoadState('networkidle');
      const result=dialog.locator('#invest-result');
      assert.equal(await result.textContent(),'');
      await filters.locator('[name=month]').fill('2026-10');
      await read.click();
      const outgoing=result.locator('p').filter({hasText:'Transferências enviadas'});
      await outgoing.waitFor();
      assert.match(await outgoing.locator('.negative').textContent(),/-R\$\s*6,00/);
      await filters.locator('[name=month]').fill('2026-11');
      assert.equal(await result.textContent(),'');
      await dialog.locator('#invest-close').click();
      await page.route('**/investments',
        route=>route.fulfill({status:503,json:{error:'Posições indisponíveis QA'}}),{times:1});
      await investments.click();
      await summary.getByText(/Posições indisponíveis QA/).waitFor();
      await page.locator('#portfolio-cash').click();
      const wizard=page.locator('#portfolio-wizard');
      await wizard.locator('#portfolio-option').selectOption(String(account));
      await wizard.locator('#portfolio-next').click();
      assert.equal(await wizard.locator('#portfolio-label').textContent(),'Escolha a operação');
      await wizard.locator('#portfolio-back').click();
      await wizard.locator('#portfolio-back').click();
      const background=await holdInvestments();
      try{
        await investments.click();
        assert.equal(await background.read,200);
        await addAsset('Ativo só no cadastro atualizado QA');
        await manage.click();
        await dialog.locator('#invest-form:not([hidden])').waitFor();
      }finally{background.release();}
      await page.waitForLoadState('networkidle');
      await dialog.locator('#invest-action').selectOption('asset-edit');
      await dialog.locator('[name=asset]').selectOption({label:'Ativo só no cadastro atualizado QA'});
      await dialog.locator('#invest-close').click();
      const failedSnapshot=route=>route.fulfill({status:503,json:{error:'Histórico indisponível QA'}});
      await page.route('**/investments',failedSnapshot);
      try{
        const [accountsReply]=await Promise.all([
          page.waitForResponse(response=>response.url().endsWith('/investment-note-accounts')),
          page.locator('#portfolio-note-open').click(),
        ]);
        assert.equal(accountsReply.status(),200);
        assert.deepEqual(await accountsReply.json(),[{id:account,name:'Corretora para fluxo QA'}]);
        await page.locator('#portfolio-note-form [name=account_id]').selectOption(String(account));
        assert(await page.locator('#portfolio-note-review').isEnabled());
      }finally{await page.unroute('**/investments',failedSnapshot);}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: carteira e cadastro seguem a última abertura, fluxo mantém filtro e sinal e operações abrem sem a leitura das posições.');
      return;
    }
    if(process.argv.includes('--investment-checking-portfolio')){
      const readAccount=()=>page.evaluate(async id=>(await api(`/api/workspaces/${workspace}/accounts`)).find(item=>item.id===id),bankId);
      const before=await readAccount();
      await page.locator('#invest-open').click();
      await page.locator('#portfolio-manage').click();
      const form=page.locator('#invest-form'), action=page.locator('#invest-action');
      await action.selectOption('portfolio-link');
      await form.locator('[name=account]').selectOption(String(bankId));
      assert.equal(await form.locator(`[name=bank] option[value="${bankId}"]`).evaluate(option=>option.disabled),true);
      await form.locator('[name=name]').fill('Carteira na conta corrente QA');
      const saved=page.waitForResponse(r=>r.url().endsWith('/portfolio-link'));
      await form.getByRole('button',{name:'Salvar',exact:true}).click();
      assert((await saved).ok());
      assert.deepEqual(await readAccount(),before);
      const snapshot=await page.evaluate(()=>api(`/api/workspaces/${workspace}/investments`));
      assert.deepEqual(snapshot.portfolios,[{account:bankId,bank:null,name:'Carteira na conta corrente QA',revision:1}]);
      await action.selectOption('position-add');
      await form.locator('[name=account]').selectOption(String(bankId));
      await action.selectOption('event-add');
      await form.locator('[name=account]').selectOption(String(bankId));
      const comparison=await page.evaluate(async id=>{
        const base='/api/workspaces/'+workspace+'/';
        const write=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
        const day=currentFinanceDay(),month=day.slice(0,7);
        const statement=async()=>(await api(base+'statement/'+month+'?account_id='+id)).summary;
        const previous=await statement();
        await write('asset-add',{name:'Ação fictícia QA',asset_class:'Ação'});
        const asset=String((await api(base+'investments')).assets.find(a=>a.name==='Ação fictícia QA').id);
        await write('position-add',{account:String(id),asset,day,quantity:'4'});
        await write('quote-add',{asset,day,price:'11.25',source:'Fonte fictícia'});
        const valued=await statement();
        const valuation=async()=>(await api(base+'investment-history?asset='+asset)).points.at(-1).cents;
        const position=await valuation();
        const rangeUrl=base+'investment-history?account='+id+'&asset='+asset+'&start='+month+'&end='+month;
        const series=await api(rangeUrl);
        if(series.points.length!==1||series.points[0].cents!==position)throw Error('Período da carteira divergente.');
        for(const suffix of ['&account='+id,'&extra=1']){
          if((await fetch(rangeUrl+suffix)).status!==400)throw Error('Filtro duplicado ou desconhecido aceito.');
        }
        const url=base+'investment-balance/'+month;
        const beforeBalance=await api(url);
        await write('movements',{account_id:id,kind:'income',amount:'3.19',day,description:'Crédito fictício da corretora'});
        const afterBalance=await api(url);
        const codes=await Promise.all([fetch(url,{credentials:'omit'}),fetch(url.replace(workspace,crypto.randomUUID())),
          fetch(base+'investment-balance/2026-13')].map(async request=>(await request).status));
        return {previous,valued,posted:await statement(),position,afterPosting:await valuation(),month,beforeBalance,afterBalance,codes};
      },bankId);
      assert.deepEqual(comparison.previous,comparison.valued);
      assert.equal(comparison.position,4500);assert.equal(comparison.afterPosting,4500);
      assert.equal(comparison.posted.final-comparison.previous.final,319);
      assert.deepEqual(comparison.codes,[401,401,400]);
      assert.equal(comparison.beforeBalance.position_assets_cents,4500);
      assert.equal(comparison.afterBalance.position_assets_cents,4500);
      assert.equal(comparison.afterBalance.net_cents-comparison.beforeBalance.net_cents,319);
      await action.selectOption('cash');
      await form.locator('[name=account]').selectOption(String(bankId));
      await form.locator('[name=month]').fill(comparison.month);
      const report=page.waitForResponse(r=>r.url().includes('/statement/'+comparison.month+'?account_id='+bankId));
      await form.getByRole('button',{name:'Consultar',exact:true}).click();
      assert.ok((await report).ok());
      await page.locator('#invest-result').getByText('Saldo final',{exact:false}).waitFor();
      assert.deepEqual(errors,[]);
      console.log('APROVADO: carteira diretamente na conta corrente sem alterar saldo, tipo ou identidade bancária.');
      return;
    }
    if(process.argv.includes('--import-replace-initial-preview')){
      await page.locator('#import-statement').click();
      const file=page.locator('#import-file'),generate=page.locator('#import-preview-button');
      const assign=(name,description)=>file.setInputFiles({name,mimeType:'text/csv',buffer:Buffer.from(
        'Data;Descrição;Tipo;Valor;Conta\n12/10/2026;'+description+';Despesa;10,00;Banco teste local\n')});
      let arrived,release;
      const pending=new Promise(resolve=>{arrived=resolve;});
      const hold=new Promise(resolve=>{release=resolve;});
      await page.route('**/imports/preview',async route=>{
        const old=await route.fetch();
        arrived(old.status());
        await hold;
        await route.fulfill({response:old}).catch(()=>{});
      },{times:1});
      try{
        await assign('antes-qa.csv','Arquivo anterior QA');
        await generate.click();
        assert.equal(await pending,200);
        await assign('depois-qa.csv','Arquivo atual QA');
        await generate.click({timeout:4000});
        await page.locator('#import-preview').getByText('Arquivo atual QA',{exact:true}).waitFor({state:'attached'});
      }finally{release();}
      assert.equal(await page.locator('#import-preview').getByText('Arquivo anterior QA',{exact:true}).count(),0);
      const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/commit')),
        page.locator('#import-commit-button').click()]);
      assert.equal(saved.status(),201,await saved.text());
      assert.equal((await saved.json()).count,1);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: troca de arquivo libera nova prévia durante a primeira conferência, e só o arquivo atual é importado.');
      return;
    }
    if(process.argv.includes('--import-new-file-during-row-check')){
      await page.locator('#show-cards').click();
      await page.locator('#card-select').selectOption(String(cardId));
      await page.locator('#import-card-purchases').click();
      const file=page.locator('#import-file'),previewButton=page.locator('#import-preview-button');
      const table=page.locator('#import-preview');
      const assign=(name,description)=>file.setInputFiles({name,mimeType:'text/csv',buffer:Buffer.from(
        'date,title,amount\n2026-10-08,'+description+',10.00\n')});
      await assign('primeira-conferencia-qa.csv','Contato anterior QA');
      await previewButton.click();
      const prior=table.getByRole('checkbox',{name:/Confirmar contato/});
      await prior.waitFor();
      let started,release;
      const arrived=new Promise(resolve=>{started=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/imports/preview',async route=>{
        const response=await route.fetch();
        started(response.status());
        await held;
        await route.fulfill({response});
      },{times:1});
      try{
        await prior.check();
        assert.equal(await arrived,200);
        await assign('segunda-conferencia-qa.csv','Contato atual QA');
        await previewButton.click();
        await table.getByText('Contato atual QA',{exact:true}).waitFor({state:'attached'});
      }finally{release();}
      await page.waitForLoadState('networkidle');
      assert.equal(await table.getByText('Contato anterior QA',{exact:true}).count(),0);
      assert.equal(await table.getByRole('checkbox',{name:/Confirmar contato/}).isChecked(),false);
      assert(await page.locator('#import-commit-button').isEnabled());
      const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/commit')),
        page.locator('#import-commit-button').click()]);
      assert.equal(saved.status(),201,await saved.text());
      assert.equal((await saved.json()).count,1);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: nova planilha pode ser conferida e importada enquanto uma confirmação do arquivo anterior aguarda resposta.');
      return;
    }
    if(process.argv.includes('--import-cancel-invalid-card')){
      await page.locator('#show-cards').click();
      await page.locator('#card-select').selectOption(String(cardId));
      await page.locator('#import-card-purchases').click();
      const field=page.locator('#import-file');
      await field.waitFor();
      const file={name:'fatura-com-erros.csv',mimeType:'text/csv',
        buffer:Buffer.from('date,title,amount\n2026-08-03,Linha sem valor,abc\n')};
      await field.setInputFiles(file);
      const review=async()=>{
        const response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
        await page.locator('#import-preview-button').click();
        const data=await (await response).json();
        assert.ok(data.rows.length && data.rows.every(row=>row.errors.length));
        await page.locator('#import-workbench').waitFor();
      };
      await review();
      const destination=await page.locator('#import-account').inputValue();
      assert.ok(destination);
      if(process.env.TERAKRON_GUIA_R6){
        await page.locator('#import-dialog > .actions .cancel').scrollIntoViewIfNeeded();
        await page.locator('#import-dialog').screenshot({path:path.join(process.env.TERAKRON_GUIA_R6,'cancelar.png')});
      }
      await page.locator('#import-dialog > .actions .cancel').click();
      await field.waitFor();
      assert.ok(page.url().endsWith('#importacao'));
      assert.equal(await page.locator('#import-account').inputValue(),destination);
      assert.equal(await field.evaluate(el=>el.files[0].name),file.name);
      await review();
      return;
    }
    if(process.argv.includes('--import-inline-date-mask')){
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles({name:'data-previa-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('data;descricao;tipo;valor\n5/8/26;DATA QA;despesa;5,00\n')});
      await page.locator('#import-preview-button').click();
      await page.getByRole('button',{name:'Corrigir linha 2'}).click();
      const review=page.locator('#entry-dialog');
      assert.equal(await review.locator('[name=day]').inputValue(),'2026-08-05');
      await review.getByRole('button',{name:'Cancelar',exact:true}).click();
      const name='Editar Data da linha 2';
      await page.getByRole('button',{name,exact:true}).click();
      const edit=page.getByRole('textbox',{name,exact:true});
      await edit.fill('08082026');
      assert.equal(await edit.inputValue(),'08/08/2026');
      const rechecked=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await edit.press('Enter');
      assert.equal((await (await rechecked).json()).rows[0].day,'2026-08-08');
      await page.getByRole('button',{name,exact:true}).filter({hasText:'08/08/2026'}).waitFor();
      if(process.argv.includes('--mobile')){
        assert.deepEqual(errors,[]);
        console.log('APROVADO: data digitada sem barras na tabela do celular.');
        return;
      }
      await page.locator('#import-back').click();
      await page.locator('#show-cards').click();
      await page.locator('#card-select').selectOption(String(cardId));
      await page.locator('#import-card-purchases').click();
      await page.locator('#import-file').setInputFiles({name:'fatura-mes-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('date,title,amount\n2026-10-08,COMPETÊNCIA QA,7.00\n')});
      await page.locator('#import-preview-button').click();
      const invoiceName='Editar Fatura da linha 2';
      await page.getByRole('button',{name:invoiceName,exact:true}).click();
      const invoice=page.getByRole('textbox',{name:invoiceName,exact:true});
      await invoice.fill('132026');
      await invoice.press('Enter');
      assert.equal(await invoice.inputValue(),'132026');
      assert.match(await invoice.evaluate(input=>input.validationMessage),/MM\/AAAA/);
      assert(await page.locator('#import-commit-button').isDisabled());
      await invoice.press('Escape');
      assert(await page.locator('#import-commit-button').isEnabled());
      await page.getByRole('button',{name:invoiceName,exact:true}).click();
      await invoice.fill('132026');
      await invoice.press('Enter');
      assert(await page.locator('#import-commit-button').isDisabled());
      const monthResult=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await invoice.fill('112026');
      await invoice.press('Enter');
      const [row]=(await (await monthResult).json()).rows;
      assert(row.invoice_due.startsWith('2026-11'));
      assert.equal(row.raw.mes_fatura,'2026-11');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: data digitada sem barras, competência inválida mantida para correção e mês correto conferido.');
      return;
    }
    if(process.argv.includes('--import-rules-large-preview')||process.argv.includes('--import-rules-large-matched')){
      const matched=process.argv.includes('--import-rules-large-matched');
      const labels=matched?await page.evaluate(async()=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{...data,request_key:crypto.randomUUID()});
        return {contact:(await post('contacts',{name:'Contato capacidade QA'})).id,category:(await post('categories',{name:'Categoria capacidade QA',kind:'expense'})).id};
      }):null;
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      const data=Array.from({length:2000},(_,index)=>`05/08/2026;COMPRA FICTÍCIA ${index};despesa;${(1+index/100).toFixed(2).replace('.',',')}`);
      await page.locator('#import-file').setInputFiles({name:'regras-lote-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from(['data;descricao;tipo;valor',...data].join('\n'))});
      const checked=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await page.locator('#import-preview-button').click();
      const response=await checked;
      assert(response.ok());
      const result=await response.json();
      assert.equal(result.rows.length,2000);
      assert.equal(result.rows.filter(row=>row.rule_offer&&!row.errors.length).length,2000);
      const create=page.getByRole('button',{name:'Criar regra para a linha 2001',exact:true});
      await page.locator('#import-search').fill('COMPRA FICTÍCIA 1999');
      await create.click();
      await page.getByRole('dialog',{name:'Criar regra de preenchimento'}).waitFor();
      if(matched){
        const form=page.locator('#import-rule-dialog');
        await form.getByLabel('Palavra ou frase').fill('COMPRA FICTÍCIA');
        await form.getByLabel('Descrição',{exact:true}).fill('Compra classificada QA');
        await form.getByLabel('Contato',{exact:true}).selectOption(String(labels.contact));
        await form.getByLabel('Categoria / Subcategoria').selectOption(String(labels.category));
        const before=Date.now(),checked=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
        await form.getByRole('button',{name:'Salvar regra'}).click();
        const result=await (await checked).json();
        await form.waitFor({state:'hidden'});
        assert.equal(result.rows.filter(row=>row.rule_suggestion).length,2000);
        assert.equal(await page.locator('#import-preview tr[data-rule-line]').count(),2000);
        assert.equal(await page.locator('#import-preview tr[data-line]:visible').count(),1);
        const elapsed=Date.now()-before;
        assert(elapsed<12000,'Prévia de 2000 sugestões excedeu 12 segundos: '+elapsed);
        assert.deepEqual(errors,[]);
        console.log('APROVADO: 2000 sugestões alinhadas em '+elapsed+' ms, com uma correspondência visível após a busca.');
        return;
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: prévia das regras no limite de 2.000 linhas, com filtro e criação acessíveis.');
      return;
    }
    if(process.argv.includes('--import-bank-spacing')){
      const account=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/accounts',{
        request_key:crypto.randomUUID(),name:'Bradesco',initial_day:'2026-01-01',amount:'100',account_type:'checking'}));
      await page.locator('#import-statement').click();
      for(const width of [1280,390]){
        await page.setViewportSize({width,height:850});
        await page.locator('#import-account').selectOption(String(account.id));
        const spacing=await page.locator('#import-account').evaluate(select=>{
          const icon=select.parentElement.querySelector('.account-select-mark img'),box=select.getBoundingClientRect();
          return {gap:box.left+parseFloat(getComputedStyle(select).paddingLeft)-icon.getBoundingClientRect().right,name:select.selectedOptions[0].textContent};
        });
        assert(spacing.gap>=11,JSON.stringify({width,spacing}));
        assert.equal(spacing.name,'Bradesco');
        await page.locator('#import-account').selectOption('');
        assert.equal(await page.locator('#import-account').evaluate(select=>select.parentElement.querySelector('.account-select-mark').hidden),true);
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: nome Bradesco separado do ícone por pelo menos 11 px em desktop e celular, e opção vazia sem ícone.');
      return;
    }
    if(process.argv.includes('--import-sticky-regression')){
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles({name:'titulos-bb-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('Data,Lançamento,Detalhes,N° documento,Valor,Tipo Lançamento\n'+
          Array.from({length:30},(_,i)=>`05/08/2026,Pix - Enviado,05/08 14:17 CONTATO QA ${i},${i+1},"-50,00",Saída`).join('\n'))});
      await page.locator('#import-preview-button').click();
      await page.locator('#import-preview tbody tr[data-line="2"]').waitFor();
      for(const size of [{width:1450,height:850},{width:1200,height:520},{width:390,height:800}]){
        await page.setViewportSize(size);
        await page.waitForTimeout(150);
        const state=await page.evaluate(()=>{
          const wrapper=document.querySelector('#import-preview'),list=wrapper.parentElement;
          const header=wrapper.querySelector('thead'),tools=document.querySelector('#import-selection-tools');
          const scrolling=getComputedStyle(wrapper).overflowY==='auto'?wrapper:list;
          const initial=header.getBoundingClientRect().top,toolsTop=tools.getBoundingClientRect().top;
          scrolling.scrollTop=350;
          return new Promise(resolve=>requestAnimationFrame(()=>resolve({
            position:getComputedStyle(header).position,scroll:scrolling.scrollTop,
            headerTop:header.getBoundingClientRect().top,initial,toolsTop,
            currentToolsTop:tools.getBoundingClientRect().top,
            section:scrolling===list,scrollTop:scrolling.getBoundingClientRect().top,
          })));
        });
        assert(state.scroll>150,{size,state});
        assert.equal(state.position,'sticky');
        if(!state.section){
          assert(Math.abs(state.headerTop-state.initial)<2,JSON.stringify({size,state}));
          assert(Math.abs(state.currentToolsTop-state.toolsTop)<2,{size,state});
        }else assert(Math.abs(state.headerTop-state.scrollTop)<15,{size,state});
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: títulos fixos em 1450×850, 1200×520 e 390×800; filtros fixos nas janelas desktop.');
      return;
    }
    if(process.argv.includes('--import-rule-management')){
      const setup=await page.evaluate(async account=>{
        const base='/api/workspaces/'+workspace+'/',post=(route,data)=>api(base+route,{...data,...(!route.startsWith('imports/')?{request_key:crypto.randomUUID()}:{})});
        const contact=await post('contacts',{name:'Contato gestão regra QA'});
        const category=await post('categories',{name:'Categoria gestão regra QA',kind:'expense'});
        const payload={filename:'gestao-regra.csv',source:'gestao-regra',default_account_id:account,
          content:btoa('Data;Descrição;Tipo;Valor;Conta\n05/08/2026;GESTAO REGRA QA;despesa;19,50;Banco teste local\n')};
        const original=await post('imports/preview',payload);
        const rule={phrase:'GESTAO REGRA QA',description:'Descrição anterior QA',contact_id:contact.id,category_id:category.id};
        const created=await post('imports/preview',{...payload,previous_preview:original.preview_id,create_rule:{line:2,rule}});
        const id=created.rows[0].rule_suggestion.id;
        const accepted=await post('imports/preview',{...payload,previous_preview:created.preview_id,corrections:[{line:2,values:{aceite_regra:String(id)}}]});
        return {payload,accepted,id,contact_id:contact.id,category_id:category.id};
      },bankId);
      await page.locator('#menu-open').click();
      await page.getByRole('link',{name:'Regras de preenchimento',exact:true}).click();
      const rules=page.locator('#import-rules-dialog'),editor=page.locator('#import-rule-dialog');
      await rules.getByRole('button',{name:'Editar regra GESTAO REGRA QA'}).click();
      await editor.getByLabel('Descrição',{exact:true}).fill('Descrição editada QA');
      const saved=page.waitForResponse(r=>r.url().endsWith('/imports/rule-edit'));
      await editor.getByRole('button',{name:'Salvar regra'}).click();
      assert.equal((await saved).status(),200);
      await editor.waitFor({state:'hidden'});
      await rules.getByText(/Descrição editada QA/).waitFor();
      if(process.argv.includes('--capture-10074'))await rules.screenshot({path:path.join(__dirname,'../guia-10074-imagens/cadastros.png')});
      const proof=await page.evaluate(async setup=>{
        const base='/api/workspaces/'+workspace+'/imports/';
        let rejection='';
        try{await api(base+'commit',{preview_id:setup.accepted.preview_id,lines:[2],allow_duplicates:false});}
        catch(error){rejection=error.message;}
        const preview=await api(base+'preview',{...setup.payload,corrections:[{line:2,values:{aceite_regra:setup.id+':1'}}]});
        return {rejection,preview};
      },setup);
      assert.match(proof.rejection,/regra.*alterada/);
      assert.equal(proof.preview.rows[0].description,'Descrição editada QA');
      await rules.getByRole('button',{name:'Editar regra GESTAO REGRA QA'}).click();
      const deactivated=page.waitForResponse(r=>r.url().endsWith('/imports/rule-deactivate'));
      await editor.getByRole('button',{name:'Desativar regra',exact:true}).click();
      assert.equal((await deactivated).status(),200);
      await editor.waitFor({state:'hidden'});
      await rules.getByText(/Desativada/).waitFor();
      const preview=await page.evaluate(payload=>api('/api/workspaces/'+workspace+'/imports/preview',payload),setup.payload);
      assert.equal(preview.rows[0].rule_suggestion,undefined);
      assert(preview.rows[0].rule_offer);
      if(process.argv.includes('--import-rule-inactive-draft')){
        await rules.getByRole('button',{name:'Fechar regras'}).click();
        await page.locator('#import-statement').click();
        await page.locator('#import-account').selectOption(String(bankId));
        await page.locator('#import-file').setInputFiles({name:'regra-desativada-qa.csv',mimeType:'text/csv',buffer:Buffer.from(
          'Data;Descrição;Tipo;Valor;Conta\n05/08/2026;GESTAO REGRA QA;despesa;19,50;Banco teste local\n')});
        await page.locator('#import-preview-button').click();
        await page.getByRole('button',{name:'Criar regra para a linha 2',exact:true}).click();
        await editor.getByLabel('Palavra ou frase').fill('GESTAO REGRA QA');
        await editor.getByLabel('Descrição',{exact:true}).fill('Rascunho preservado QA');
        await editor.getByLabel('Contato',{exact:true}).selectOption(String(setup.contact_id));
        await editor.getByLabel('Categoria / Subcategoria').selectOption(String(setup.category_id));
        const rejected=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
        await editor.getByRole('button',{name:'Salvar regra'}).click();
        assert.equal((await rejected).status(),400);
        assert.match(await editor.locator('#import-rule-error').textContent(),/desativada/);
        assert.equal(await editor.getByLabel('Descrição',{exact:true}).inputValue(),'Rascunho preservado QA');
        assert(await editor.isVisible());
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: menu lista e edita regras próprias, invalida confirmação antiga e desativa sem apagar histórico.');
      return;
    }
    if(process.argv.includes('--bank-picker-icons')){
      await page.evaluate(async()=>{
        for(const name of ['BB','Bradesco'])await api('/api/workspaces/'+workspace+'/accounts',{name,amount:'100',request_key:crypto.randomUUID(),initial_day:'2020-01-01',account_type:'checking'});
        await loadLists(true);
      });
      const selector=page.locator('#filter-account');
      await selector.click();
      assert.equal(await selector.evaluate(s=>s.matches(':open')),true);
      for(const [label,logo] of [['BB','banco-do-brasil'],['Bradesco','bradesco']]){
        const option=selector.locator('option').filter({hasText:new RegExp('^'+label+'$')});
        assert.equal(await option.locator('img').getAttribute('src'),'/bank-logos/'+logo+'.png');
        assert.ok((await option.locator('img').boundingBox()).width>=16);
      }
      await page.keyboard.press('Escape');
      return;
    }
    if(process.argv.includes('--wealth-multi')){
      await page.evaluate(async()=>{
        for(const [name,amount] of [['BB QA','150'],['Bradesco QA','250']])
          await api('/api/workspaces/'+workspace+'/accounts',{name,amount,request_key:crypto.randomUUID(),initial_day:'2020-01-01',account_type:'checking'});
      });
      await page.getByRole('button',{name:'Evolução patrimonial',exact:true}).click();
      await page.locator('#wealth-history-chart svg').waitFor();
      const resultBox=page.locator('#wealth-history-chart');
      const before=await resultBox.boundingBox();
      const consult=page.locator('#wealth-history-form button[type=submit]');
      const summary=page.locator('#wealth-account-summary');
      const buttonBox=await consult.boundingBox(), summaryBox=await summary.boundingBox();
      assert.ok(buttonBox.x>=summaryBox.x+summaryBox.width-1);
      assert.ok(Math.abs(buttonBox.y+buttonBox.height-summaryBox.y-summaryBox.height)<3);
      let queries=0;
      page.on('request',req=>{if(req.url().includes('wealth-history?'))queries++;});
      await summary.click();
      await page.locator('#wealth-history-account').getByLabel('BB QA',{exact:true}).check();
      const response=page.waitForResponse(r=>r.url().includes('wealth-history?')&&decodeURIComponent(r.url()).includes(','));
      await page.locator('#wealth-history-account').getByLabel('Bradesco QA',{exact:true}).check();
      if(process.env.TERAKRON_GUIA_R6){
        const rect=await page.locator('#wealth-history-dialog').boundingBox();
        await page.screenshot({clip:{...rect,height:Math.min(rect.height,310)},path:path.join(process.env.TERAKRON_GUIA_R6,'patrimonio.png')});
      }
      assert.equal(queries,0);
      assert.ok(Math.abs(before.y-(await resultBox.boundingBox()).y)<1);
      await consult.click();
      assert.equal(await page.locator('#wealth-account-picker').evaluate(el=>el.open),false);
      const data=await (await response).json();
      assert.equal(data.rows.at(-1).cents,40000,JSON.stringify(data));
      assert.equal(data.comparison.rows.at(-1).projected,40000);
      return;
    }
    if(process.argv.includes('--support-tickets')){
      await page.locator('#app-help-open').click();
      await page.locator('#support-open').click();
      await page.locator('#support-new').click();
      const form=page.locator('#support-form');
      await form.getByLabel('E-mail de login').fill(user);
      const area=await form.getByLabel('Descrição').boundingBox();
      const subject=await form.getByLabel('Assunto').boundingBox();
      assert.ok(Math.abs(area.width-subject.width)<2 && area.height>=128);
      await form.getByLabel('Assunto').fill('Conferir fatura QA');
      await form.getByLabel('Descrição').fill('Chamado fictício do titular.');
      await form.getByLabel('Tipo').selectOption('question');
      if(process.env.TERAKRON_GUIA_R6)await page.locator('#support-editor').screenshot({path:path.join(process.env.TERAKRON_GUIA_R6,'chamado.png')});
      await form.getByText('Enviar chamado').click();
      await page.locator('#support-status').filter({hasText:'Chamado registrado com o protocolo TK-'}).waitFor();
      await page.locator('#support-close').click();
      await page.locator('#support-open').click();
      await page.locator('#support-rows summary').filter({hasText:'Conferir fatura QA'}).click();
      assert.match(await page.locator('#support-rows').innerText(),/Dúvida · Chamado fictício/);
      if(process.argv.includes('--support-operator-qa')){
        await page.locator('#support-close').click();
        await page.locator('#support-queue-open').click();
        const queue=page.locator('#support-queue');
        await queue.getByRole('button',{name:'Assumir chamado'}).click();
        const state=queue.getByRole('combobox',{name:/Situação de TK/});
        await state.waitFor();
        if(process.env.TERAKRON_GUIA_R6)await page.locator('#support-queue').screenshot({path:path.join(process.env.TERAKRON_GUIA_R6,'atendimento.png')});
        await state.selectOption('resolved');
        await queue.getByRole('button',{name:'Atualizar situação'}).click();
        await page.waitForFunction(()=>document.querySelector('#support-queue-rows select')?.options[0].value==='resolved');
        await queue.getByRole('button',{name:'Fechar fila'}).click();
        await page.locator('#support-open').click();
        await page.locator('#support-rows summary').filter({hasText:'Resolvido'}).waitFor();
      }
      console.log('Chamado aberto e consultado pelo titular com protocolo persistido.');
      return;
    }
    if(process.argv.includes('--import-templates')){
      await page.locator('#import-statement').click();
      const checkDownload=async(control,name)=>{
        const event=page.waitForEvent('download');
        await control.click();
        const file=await event;
        assert.equal(file.suggestedFilename(),name);
        const bytes=await readFile(await file.path());
        if(name.endsWith('.xlsx')||name.includes('completo')){
          assert.deepEqual(bytes,await readFile(path.join(__dirname,'runtime/beta_static',name)));
        }else{
          assert.equal(bytes.toString('utf8').trim().split(';').length,15);
        }
      };
      for(const ext of ['xlsx','csv']){
        const name='modelo-completo-terakron.'+ext;
        await checkDownload(page.locator('a[download="'+name+'"]'),name);
      }
      await page.getByText('Padrão Excel e regras de importação',{exact:true}).click();
      await page.getByText('Compatibilidade com arquivos anteriores',{exact:true}).click();
      await checkDownload(page.getByText('Baixar Excel simples',{exact:true}),'modelo-importacao-terakron.xlsx');
      await checkDownload(page.locator('#import-template-download'),'modelo-importacao-terakron.csv');
      console.log('Quatro downloads conferidos pela página de importação.');
      return;
    }
    if(process.argv.includes('--import-transfer-rule')){
      const incoming=process.argv.includes('--incoming');
      const fieldLabel=incoming?'Conta de origem':'Conta de destino';
      const target=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/accounts',{
        request_key:crypto.randomUUID(),name:'Destino regra QA',initial_day:'2026-01-01',amount:'100',account_type:'checking'}));
      const before=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/statement/2026-08'));
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      const transferFile={name:'transferencia-regra-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('Data,Lançamento,Detalhes,N° documento,Valor,Tipo Lançamento\n'+
          (incoming?'05/08/2026,TED-Crédito em Conta,MINHA OUTRA CONTA,1,"500,00",Entrada\n':
          '05/08/2026,Pix - Enviado,05/08 14:17 MINHA OUTRA CONTA,1,"-50,00",Saída\n'))};
      await page.locator('#import-file').setInputFiles(transferFile);
      await page.locator('#import-preview-button').click();
      await page.getByRole('button',{name:'Criar regra para a linha 2',exact:true}).click();
      const editor=page.locator('#import-rule-dialog');
      await editor.getByLabel('Palavra ou frase').fill('MINHA OUTRA CONTA');
      await editor.getByLabel('Descrição',{exact:true}).fill('Transferência minha conta QA');
      await editor.getByLabel('Natureza',{exact:true}).selectOption('transfer');
      await editor.getByLabel(fieldLabel,{exact:true}).selectOption(String(target.id));
      await editor.getByRole('button',{name:'Nova forma de pagamento ou recebimento',exact:true}).click();
      const create=page.locator('#import-rule-create-dialog');
      await create.getByLabel('Nome',{exact:true}).fill('Meio transferência QA');
      await create.getByRole('button',{name:'Salvar cadastro'}).click();
      await create.waitFor({state:'hidden'});
      assert.equal(await editor.getByLabel('Descrição',{exact:true}).inputValue(),'Transferência minha conta QA');
      assert.equal(await editor.getByLabel(fieldLabel,{exact:true}).inputValue(),String(target.id));
      assert.match(await editor.getByLabel('Forma de pagamento ou recebimento').locator('option:checked').textContent(),/Meio transferência QA/);
      if(process.argv.includes('--capture-10074')){
        const box=await editor.boundingBox(),height=Math.ceil(box.height/2);
        await page.screenshot({path:path.join(__dirname,'../guia-10074-imagens/transferencia-1.png'),clip:{x:box.x,y:box.y,width:box.width,height}});
        await page.screenshot({path:path.join(__dirname,'../guia-10074-imagens/transferencia-2.png'),clip:{x:box.x,y:box.y+height,width:box.width,height:box.height-height}});
      }
      let response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await editor.getByRole('button',{name:'Salvar regra'}).click();
      let preview=await (await response).json();
      assert.equal(preview.rows[0].kind,incoming?'income':'expense');
      const imported=preview.rows[0].account;
      response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await page.getByRole('checkbox',{name:'Confirmar regra da linha 2',exact:true}).check();
      preview=await (await response).json();
      assert.equal(preview.rows[0].kind,'transfer',JSON.stringify(preview));
      assert.equal(preview.rows[0].destination,incoming?imported:'Destino regra QA');
      assert.equal(preview.rows[0].account,incoming?'Destino regra QA':imported);
      assert.equal(preview.rows[0].cents,incoming?50000:5000);
      assert.equal(preview.rows[0].method,'Meio transferência QA');
      assert.equal(preview.rows[0].incoming_transfer,incoming);
      await page.waitForFunction(incoming=>{
        const amount=document.querySelector('#import-preview tr[data-line="2"] .amount');
        return amount && amount.classList.contains('negative')===!incoming &&
          document.querySelector('#import-summary-data').innerText.includes(incoming?'500,00':'50,00');
      },incoming);
      await page.locator('#import-select-valid').click();
      response=page.waitForResponse(r=>r.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      assert.equal((await response).status(),201);
      const after=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/statement/2026-08'));
      const paired=after.rows.filter(row=>row.description==='Transferência minha conta QA');
      assert.equal(paired.length,2,paired);
      assert.deepEqual(paired.map(row=>row.cents).sort((a,b)=>a-b),incoming?[-50000,50000]:[-5000,5000]);
      assert.equal(new Set(paired.map(row=>row.transfer_id)).size,1);
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles(transferFile);
      response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await page.locator('#import-preview-button').click();
      const replay=await (await response).json();
      assert.ok(replay.rows[0].duplicates.length,JSON.stringify(replay.rows[0]));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: transferência',incoming?'recebida de R$ 500':'enviada de R$ 50','com duas pontas vinculadas e reenvio identificado.');
      return;
    }
    if(process.argv.includes('--import-deleted-card-series')){
      const result=await page.evaluate(async cardId=>{
        const base='/api/workspaces/'+workspace+'/',post=(route,data)=>api(base+route,{...data,...(!route.startsWith('imports/')?{request_key:crypto.randomUUID()}:{})});
        const card=(await api(base+'cards')).find(item=>item.id===cardId);
        const file='Data;Descrição;Tipo;Valor;Conta;ID Único\n05/08/2026;Serie excluida QA;despesa;19,50;;serie-excluida-qa\n';
        const payload={filename:'serie-excluida.csv',source:'serie-excluida',default_account_id:card.account_id,default_card_id:cardId,
          import_profile:'card-auto',content:btoa(unescape(encodeURIComponent(file))),
          corrections:[{line:2,values:{repeticao_cartao:'finite',frequencia_cartao:'month',intervalo_cartao:'1',ocorrencias_cartao:'2'}}]};
        const preview=await post('imports/preview',payload);
        if(preview.rows[0].errors.length)throw Error(JSON.stringify(preview.rows));
        await post('imports/commit',{preview_id:preview.preview_id,lines:[2],allow_duplicates:false});
        const purchases=[];
        for(const item of (await api(base+'card-purchases/'+cardId)).rows){
          const purchase=await api(base+'card-purchase/'+item.id);
          if(purchase.entry.description==='Serie excluida QA')purchases.push(purchase);
        }
        if(purchases.length!==2)throw Error('Série incompleta: '+JSON.stringify(purchases));
        const remove=async purchase=>{
          const data={purchase_id:purchase.id,expected_revision:purchase.entry.revision,reason:'Exclusão QA'};
          const quote=await post('card-purchase-delete-preview',data);
          await post('card-purchase-delete',{...data,expected_signature:quote.signature});
        };
        await remove(purchases[0]);
        const partial=await post('imports/preview',payload);
        if(!partial.rows[0].duplicates.length&&!partial.rows[0].errors.length)throw Error('A ocorrência ainda ativa deixou de proteger a série.');
        await remove(purchases[1]);
        const deleted=await post('imports/preview',payload);
        if(deleted.rows[0].duplicates.length||deleted.rows[0].errors.length)throw Error('Série excluída continua bloqueada: '+JSON.stringify(deleted.rows));
        const receipt=await post('imports/commit',{preview_id:deleted.preview_id,lines:[2],allow_duplicates:false});
        const replay=await post('imports/preview',payload);
        if(!replay.rows[0].duplicates.length&&!replay.rows[0].errors.length)throw Error('Novo reenvio ativo não protegido.');
        return receipt;
      },cardId);
      assert.equal(result.count,1);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: série de cartão parcialmente ativa continua protegida; exclusão completa libera reimportação e conserva proteção do novo lote.');
      return;
    }
    if(process.argv.includes('--import-deleted-duplicates')){
      const evidence=await page.evaluate(async account=>{
        const base='/api/workspaces/'+workspace+'/';
        const file='Data;Descrição;Tipo;Valor;Conta;ID Único\n05/08/2026;Excluído importação QA;receita;19,50;Banco teste local;externo:qa-excluido\n06/08/2026;Ativo importação QA;receita;7,00;Banco teste local;externo:qa-ativo\n';
        const payload={filename:'excluidos-qa.csv',source:'excluidos-qa',default_account_id:account,
          content:btoa(unescape(encodeURIComponent(file)))};
        const post=(route,data)=>api(base+route,{...data,...(!route.startsWith('imports/')?{request_key:crypto.randomUUID()}:{})});
        let preview=await post('imports/preview',payload);
        if(preview.rows.some(row=>row.errors.length))throw Error(JSON.stringify(preview.rows));
        await post('imports/commit',{preview_id:preview.preview_id,lines:[2,3],allow_duplicates:false});
        const statement=await api(base+'statement/2026-08');
        const entry=statement.rows.find(row=>row.description==='Excluído importação QA');
        await post('delete-entry',{entry_id:entry.entry_id||entry.id,expected_revision:entry.revision,deleted:true});
        preview=await post('imports/preview',payload);
        if(preview.rows[0].errors.length||preview.rows[0].duplicates.length)throw Error('Excluído bloqueado: '+JSON.stringify(preview.rows[0]));
        if(!preview.rows[1].duplicates.length&&!preview.rows[1].errors.length)throw Error('Ativo deixou de ser protegido.');
        const result=await post('imports/commit',{preview_id:preview.preview_id,lines:[2],allow_duplicates:false});
        const replay=await post('imports/preview',payload);
        if(!replay.rows[0].duplicates.length&&!replay.rows[0].errors.length)throw Error('Reimportação ativa não protegida.');
        const history=await api(base+'import-history');
        return {result,history,rows:(await api(base+'statement/2026-08')).rows};
      },bankId);
      assert.equal(evidence.result.count,1);
      assert.equal(evidence.rows.filter(row=>row.description==='Excluído importação QA').length,1);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: excluído e seu ID externo liberados para reimportar; ativo e reenvio continuam protegidos; histórico preservado.');
      return;
    }
    if(process.argv.includes('--import-ignore-rule')){
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles({name:'rende-facil-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('Data,Lançamento,Detalhes,N° documento,Valor,Tipo Lançamento\n'+
          '05/08/2026,BB Rende Fácil,Rende Facil,1,"76,50",Entrada\n'+
          '06/08/2026,BB Rende Fácil,Rende Facil,2,"-76,50",Saída\n'+
          '07/08/2026,Pix recebido,OUTRO CONTATO QA,3,"15,00",Entrada\n')});
      await page.locator('#import-preview-button').click();
      await page.getByRole('button',{name:'Criar regra para a linha 2',exact:true}).click();
      const editor=page.locator('#import-rule-dialog');
      await editor.getByLabel('Palavra ou frase').fill('BB Rende Fácil');
      await editor.getByLabel('Ação',{exact:true}).selectOption('ignore');
      assert.equal(await editor.getByLabel('Contato',{exact:true}).isVisible(),false);
      let response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await editor.getByRole('button',{name:'Salvar regra'}).click();
      assert.equal((await response).status(),200);
      const rule=line=>page.getByRole('checkbox',{name:'Confirmar regra da linha '+line,exact:true});
      response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await rule(2).check();
      let data=await (await response).json();
      assert.equal(data.rows[0].rule_ignored,true);
      await page.locator('#import-summary-data').filter({hasText:'61,50'}).waitFor();
      assert.equal(data.rows[1].rule_ignored,undefined);
      if(process.argv.includes('--capture-10074')){
        await page.setViewportSize({width:1680,height:1000});
        await page.locator('#import-filter').selectOption('all');
        const descriptionHeader=page.locator('#import-preview thead th').filter({hasText:/Descrição/}).first();
        await descriptionHeader.focus();
        for(let step=0;step<48;step++){
          const width=(await descriptionHeader.boundingBox()).width;
          if(width>=390&&width<=410)break;
          await page.keyboard.press(width<390?'Alt+Shift+ArrowRight':'Alt+Shift+ArrowLeft');
        }
        const ruleRow=page.locator('#import-preview tr[data-rule-line="2"]');
        const box=await ruleRow.locator('.import-rule-suggestion').boundingBox();
        assert(box.width>350,JSON.stringify(box));
        const originalBox=await page.locator('#import-preview tr[data-line="2"]').boundingBox(),suggestionBox=await ruleRow.boundingBox();
        const last=await page.locator('#import-preview tr[data-line="2"] td').last().boundingBox();
        assert(last.x+last.width<=originalBox.x+originalBox.width+2,JSON.stringify({originalBox,last}));
        await page.screenshot({path:path.join(__dirname,'../guia-10074-imagens/ignorar.png'),clip:{x:originalBox.x,y:originalBox.y,width:originalBox.width,height:suggestionBox.y+suggestionBox.height-originalBox.y}});
      }
      assert.equal(await page.locator('tbody tr[data-line="2"] input[data-line="2"]').isDisabled(),true);
      assert.equal(await page.locator('tbody tr[data-line="3"] input[data-line="3"]').isDisabled(),false);
      const rejected=await page.evaluate(async preview=>{
        try{await api('/api/workspaces/'+workspace+'/imports/commit',{preview_id:preview.preview_id,lines:[2],allow_duplicates:false});return '';}
        catch(error){return error.message;}
      },data);
      assert.match(rejected,/ignorar/);
      response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await rule(2).uncheck();
      data=await (await response).json();
      assert.equal(data.rows[0].rule_ignored,undefined);
      assert.equal(await page.locator('tbody tr[data-line="2"] input[data-line="2"]').isDisabled(),false);
      for(const line of [2,3]){
        response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
        await rule(line).check();
        assert.equal((await response).status(),200);
      }
      await page.locator('#import-select-valid').click();
      const imported=page.waitForResponse(r=>r.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      assert.equal((await imported).status(),201);
      const ledger=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/statement/2026-08'));
      assert(!ledger.rows.some(row=>row.description.includes('Rende')));
      assert(ledger.rows.some(row=>row.description.includes('OUTRO CONTATO QA')));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: regra ignora entrada e saída apenas com confirmação, permite desfazer e impede seleção forjada na API.');
      return;
    }
    if(process.argv.includes('--import-column-mapping')){
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      if(process.argv.includes('--split-column-mapping')){
        const csv='Quando;Histórico;Saída informada;Entrada informada\n'+
          '10/11/2026;Tarifa QA;21,50;\n11/11/2026;Crédito QA;;40,00\n12/11/2026;Linha ambígua QA;9,00;10,00\n';
        await page.locator('#import-file').setInputFiles({
          name:'debito-credito-qa.csv',mimeType:'text/csv',buffer:Buffer.from(csv)
        });
        await page.locator('#import-preview-button').click();
        const mapping=page.locator('#import-column-dialog');
        await mapping.getByLabel('Significado de Quando').selectOption('data');
        await mapping.getByLabel('Significado de Saída informada').selectOption('debito');
        await mapping.getByLabel('Significado de Entrada informada').selectOption('credito');
        const response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
        await mapping.getByRole('button',{name:'Continuar para a prévia'}).click();
        const result=await (await response).json();
        assert.equal(result.rows.length,3);
        assert.equal(result.rows[0].kind,'expense');
        assert.equal(result.rows[1].kind,'income');
        await page.locator('#import-preview .import-line-warning').filter({
          hasText:'deve indicar apenas um débito ou um crédito'
        }).waitFor();
        assert.ok(result.rows[2].errors.length);
        assert.deepEqual(errors,[]);
        console.log('PASS: split debit/credit mapping and line-specific conflict are visible in preview');
        return;
      }
      const upload=()=>page.locator('#import-file').setInputFiles({name:'colunas-novas.csv',mimeType:'text/csv',
        buffer:Buffer.from(process.argv.includes('--native-column-extra')
          ? 'Data;Histórico;Documento;Valor;D/C;Saldo;Canal;Detalhamento\n05/11/2026;Consulta QA;101;12,00;D;988,00;Pix;Clínica Exemplo QA\n'
          : 'Data;Histórico;Valor;Canal;Detalhamento\n05/11/2026;Consulta QA;-12,00;Pix;Clínica Exemplo QA\n')});
      await upload();
      const [challenge]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),page.locator('#import-preview-button').click()]);
      assert.equal(challenge.status(),200,await challenge.text());
      assert.equal((await challenge.json()).column_mapping_required,true);
      assert.deepEqual(errors,[]);
      const mapping=page.locator('#import-column-dialog');
      await mapping.waitFor();
      await mapping.getByLabel('Significado de Canal').selectOption('meio');
      await mapping.getByLabel('Significado de Detalhamento').selectOption('pessoa');
      const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')&&
        Boolean(r.request().postDataJSON().column_mapping)),mapping.getByRole('button',{name:'Continuar para a prévia'}).click()]);
      assert.equal(response.status(),200,await response.text());
      const interpreted=await response.json();
      assert.equal(interpreted.rows[0].raw.meio,'Pix');
      assert.equal(interpreted.rows[0].kind,'expense');
      assert.equal(Math.abs(interpreted.rows[0].cents),1200);
      await page.locator('#import-setup > summary').click();
      await page.getByRole('button',{name:'Revisar colunas',exact:true}).click();
      await mapping.getByLabel('Significado de Canal').selectOption('ignore');
      const [ignored]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
        mapping.getByRole('button',{name:'Continuar para a prévia'}).click()]);
      assert.equal(ignored.status(),200,await ignored.text());
      assert.equal((await ignored.json()).rows[0].raw.meio,undefined);
      await page.locator('#import-back').locator('..').locator('button.cancel').click();
      await upload();
      const [again]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
        page.locator('#import-preview-button').click()]);
      assert.equal(again.status(),200);
      assert.equal((await again.json()).column_mapping_info.selected[process.argv.includes('--native-column-extra')?6:3],'ignore');
      assert.equal(await mapping.isVisible(),false);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: identificar/ignorar colunas no navegador, revisar escolhas e reutilizar preferência pessoal.');
      return;
    }
    if(process.argv.includes('--import-choices-auto')){

      await page.locator('#import-statement').click();
      const radios=page.locator('#import-profile input[type=radio]');
      assert.equal(await radios.count(),2);
      await page.getByRole('radio',{name:'Conta corrente',exact:true}).check();
      await page.locator('#import-account').selectOption(String(bankId));
      const assign=async filename=>page.locator('#import-file').setInputFiles({
        name:filename,mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        buffer:await readFile(path.resolve('../arquivos de importação/itaú',filename))});
      await assign('Extrato_Bancario_Itau_Ficticio.xlsx');
      assert.deepEqual(errors,[]);
      await page.locator('#import-source').fill('itau-tipo-qa');
      const [bank]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
        page.locator('#import-preview-button').click()]);
      assert.equal(bank.status(),200,await bank.text());
      const bankRows=(await bank.json()).rows;
      assert.equal(bankRows.length,5);
      assert(bankRows.every(row=>!row.errors.length),JSON.stringify(bankRows));
      await page.locator('#import-back').locator('..').locator('button.cancel').click();
      await page.getByRole('radio',{name:'Cartão de crédito',exact:true}).check();
      await page.locator('#import-account').selectOption({label:'Cartão teste local · Cartão'});
      await assign('Fatura_Cartao_Itau_Ficticia.xlsx');
      const [card]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
        page.locator('#import-preview-button').click()]);
      assert.equal(card.status(),200,await card.text());
      const cardRows=(await card.json()).rows;
      assert.equal(cardRows.length,5);
      assert(cardRows.every(row=>!row.errors.length&&row.card_id===cardId),JSON.stringify(cardRows));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: só Conta corrente/Cartão, extrato e fatura Itaú detectados pelo arquivo, destinos separados e cinco linhas válidas em cada prévia.');
      return;
    }
    if(process.argv.includes('--import-fill-rules')||process.argv.includes('--import-rule-quick-add')||process.argv.includes('--import-rule-optional')||process.argv.includes('--import-rule-search')){
      const labels=await page.evaluate(async()=>{
        const post=(type,data)=>api('/api/workspaces/'+workspace+'/'+type,{...data,request_key:crypto.randomUUID()});
        const contact=(await post('contacts',{name:'Centro Veterinário QA'})).id;
        const root=(await post('categories',{name:'Pets QA',kind:'expense'})).id;
        const category=(await post('categories',{name:'Veterinário QA',kind:'expense',parent_id:root})).id;
        return {contact,category};
      });
      const original='Pix - Enviado - 05/08 14:17 CENTRO VETERINARIO QA';
      const open=async()=>{
        await page.locator('#import-statement').click();
        await page.locator('#import-account').selectOption(String(bankId));
        await page.locator('#import-file').setInputFiles({name:'pix-regras-bb-qa.csv',mimeType:'text/csv',
          buffer:Buffer.from('Data,Lançamento,Detalhes,N° documento,Valor,Tipo Lançamento\n'+
            '05/08/2026,Pix - Enviado,05/08 14:17 CENTRO VETERINARIO QA,1,"-50,00",Saída\n'+
            '06/08/2026,CENTRO VETERINARIO QA Pix enviado,,2,"-20,00",Saída\n'+
            '07/08/2026,Pix recebido,CENTRO QA VETERINARIO,3,"15,00",Entrada\n')});
        await page.locator('#import-preview-button').click();
      };
      await open();
      const create=page.getByRole('button',{name:'Criar regra para a linha 2',exact:true});
      const editor=page.locator('#import-rule-dialog');
      await create.click();
      await editor.getByLabel('Palavra ou frase').fill('CENTRO VETERINÁRIO QA');
      await editor.getByLabel('Descrição',{exact:true}).fill('Consulta veterinária QA');
      if(process.argv.includes('--import-rule-search')){
        const search=name=>editor.locator('#import-rule-form-'+name+'-search');
        const contact=search('contact'),category=search('category'),method=search('payment');
        await contact.fill('Centro');
        assert(await editor.locator('#import-rule-form-contact-options option').count()>0);
        await contact.fill('Contato criado pela busca QA');
        await contact.blur();
        const offer=editor.getByRole('button',{name:'Adicionar contato',exact:true});
        await offer.click();
        const create=page.locator('#import-rule-create-dialog');
        assert.equal(await create.getByLabel('Nome',{exact:true}).inputValue(),'Contato criado pela busca QA');
        await create.getByRole('button',{name:'Cancelar',exact:true}).click();
        assert.equal(await contact.inputValue(),'Contato criado pela busca QA');
        assert.equal(await editor.getByLabel('Descrição',{exact:true}).inputValue(),'Consulta veterinária QA');
        await offer.click();
        await create.getByRole('button',{name:'Salvar cadastro',exact:true}).click();
        await create.waitFor({state:'hidden'});
        assert.equal(await contact.inputValue(),'Contato criado pela busca QA');
        await category.fill('Pets QA / Novo cuidado QA');await category.blur();
        await editor.getByRole('button',{name:'Adicionar categoria',exact:true}).click();
        assert.equal(await create.getByLabel('Nome',{exact:true}).inputValue(),'Novo cuidado QA');
        assert.equal(await create.locator('select[name=parent_id]').inputValue(),
          String((await page.evaluate(()=>api('/api/workspaces/'+workspace+'/categories'))).find(c=>c.name==='Pets QA').id));
        await create.getByRole('button',{name:'Salvar cadastro',exact:true}).click();
        await create.waitFor({state:'hidden'});
        assert.equal(await category.inputValue(),'Pets QA / Novo cuidado QA');
        await category.fill('Pets QA / Veterinário QA');
        await category.dispatchEvent('change');
        assert.equal(await editor.locator('select[name=category_id]').inputValue(),String(labels.category));
        await method.fill('Forma criada pela busca QA');await method.blur();
        await editor.getByRole('button',{name:'Adicionar forma de pagamento ou recebimento',exact:true}).click();
        assert.equal(await create.getByLabel('Nome',{exact:true}).inputValue(),'Forma criada pela busca QA');
        await create.getByRole('button',{name:'Salvar cadastro',exact:true}).click();
        await create.waitFor({state:'hidden'});
        assert.equal(await method.inputValue(),'Forma criada pela busca QA');
        assert.equal(await category.inputValue(),'Pets QA / Veterinário QA');
        for(const name of ['contact_id','category_id','payment_method_id']){
          const field=editor.locator('select[name="'+name+'"]').locator('..').locator('input.contact-search');
          const inputBox=await field.boundingBox();
          const buttonBox=await editor.locator('[data-rule-create="'+({contact_id:'contacts',category_id:'categories',payment_method_id:'payment-methods'}[name])+'"]').boundingBox();
          assert(Math.abs(inputBox.y+inputBox.height/2-buttonBox.y-buttonBox.height/2)<8);
        }
        await editor.screenshot({path:'tmp/lote-200-v10068/regras-busca-'+(process.argv.includes('--mobile')?'mobile':'desktop')+'.png'});

        await editor.getByRole('button',{name:'Salvar regra',exact:true}).click();
        await editor.waitFor({state:'hidden'});
        const table=page.locator('#import-preview');
        const row=table.locator('tr[data-rule-line="2"]');
        assert.match(await row.textContent(),/Contato criado pela busca QA/);
        await row.getByRole('checkbox').check();
        await page.waitForFunction(()=>document.querySelector('tr[data-rule-line="2"]')?.classList.contains('import-rule-confirmed'));
        assert.deepEqual(errors,[]);
        console.log('APROVADO: busca local, novo contato e forma com confirmação, cancelar/salvar preservam rascunho e categoria/subcategoria selecionada.');
        return;
      }
      if(process.argv.includes('--import-rule-optional')){
        const table=page.locator('#import-preview');
        assert.equal(await table.locator('th[data-import-field="mes_fatura"]').isVisible(),false);
        await editor.getByLabel('Contato',{exact:true}).selectOption('');
        await editor.getByLabel('Categoria / Subcategoria').selectOption('');
        assert.equal(await editor.locator('select[required]').count(),0);
        await editor.getByRole('button',{name:'Salvar regra',exact:true}).click();
        await editor.waitFor({state:'hidden'});
        const check=table.locator('tr[data-rule-line="2"]').getByRole('checkbox');
        await check.check();
        await page.waitForFunction(()=>document.querySelector('tr[data-line="2"] input.import-cell-field')?.value==='Consulta veterinária QA' ||
          [...document.querySelectorAll('tr[data-line="2"] input')].some(n=>n.value==='Consulta veterinária QA'));
        assert.equal(await table.locator('th[data-import-field="mes_fatura"]').isVisible(),false);
        assert.deepEqual(errors,[]);
        await page.locator('#import-back').locator('..').locator('button.cancel').click();
        await page.locator('#import-file').setInputFiles({name:'misto-qa.csv',mimeType:'text/csv',buffer:Buffer.from(
          'Data;Descrição;Tipo;Valor;Conta\n12/10/2026;Banco QA;Despesa;10,00;Banco teste local\n13/10/2026;Compra cartão QA;Despesa;20,00;Cartão teste local\n'.replaceAll('\\n','\n'))});
        const [mixed]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),page.locator('#import-preview-button').click()]);
        assert.equal(mixed.status(),200,await mixed.text());
        const mixedRows=await mixed.json();
        assert.equal(await table.locator('table').evaluate(n=>n.classList.contains('import-bank-only')),false,JSON.stringify(mixedRows.rows));
        if(!process.argv.includes('--mobile'))assert.equal(await table.locator('th[data-import-field="mes_fatura"]').isVisible(),true);
        await page.locator('#import-search').fill('Banco QA');
        if(!process.argv.includes('--mobile'))assert.equal(await table.locator('th[data-import-field="mes_fatura"]').isVisible(),true);
        console.log('APROVADO: regra só com descrição salva, confirmação por linha, banco sem Fatura e lote misto com coluna preservada ao filtrar.');
        return;
      }
      await editor.getByLabel('Contato',{exact:true}).selectOption(String(labels.contact));
      await editor.getByLabel('Categoria / Subcategoria').selectOption(String(labels.category));
      if(process.argv.includes('--import-rule-quick-add')){
        const create=page.locator('#import-rule-create-dialog');
        for(const [button,name,field] of [['Novo contato','Contato novo regra QA','contact_id'],['Nova categoria','Pets nova regra QA','category_id'],['Nova subcategoria','Veterinário nova regra QA','category_id']]){
          await editor.getByRole('button',{name:button,exact:true}).click();
          await create.getByLabel('Nome',{exact:true}).fill(name);
          await create.getByRole('button',{name:'Salvar cadastro'}).click();
          await create.waitFor({state:'hidden'});
          assert.equal(await editor.getByLabel('Descrição',{exact:true}).inputValue(),'Consulta veterinária QA');
          assert.match(await editor.locator(`[name=${field}] option:checked`).textContent(),new RegExp(name));
        }
        labels.contact=Number(await editor.locator('[name=contact_id]').inputValue());
        labels.category=Number(await editor.locator('[name=category_id]').inputValue());
        await editor.getByRole('button',{name:'Novo contato',exact:true}).click();
        await create.getByRole('button',{name:'Cancelar',exact:true}).click();
        assert.equal(await editor.locator('[name=contact_id]').inputValue(),String(labels.contact));
      }
      const save=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await editor.getByRole('button',{name:'Salvar regra'}).click();
      const saved=await save;
      assert.equal(saved.status(),200,await saved.text());
      await editor.waitFor({state:'hidden'});
      const rule=line=>page.getByRole('checkbox',{name:'Confirmar regra da linha '+line,exact:true});
      await rule(2).waitFor();
      assert.equal(await page.locator('#import-preview .import-rule-original').getByText('Original: '+original,{exact:true}).count(),1);
      if(process.argv.includes('--import-rules-aligned')){
        assert.equal(await page.locator('#import-preview tr[data-line]').count(),3);
        assert.equal(await page.locator('#import-preview tr[data-rule-line]').count(),2);
        const suggestion=page.locator('#import-preview tr[data-rule-line="2"]');
        assert.match(await suggestion.locator('[data-import-field=pessoa]').textContent(),/Contato novo regra QA/);
        if(!process.argv.includes('--mobile')){
          for(const field of ['pessoa','categoria']){
            const header=await page.locator('#import-preview thead [data-import-field='+field+']').boundingBox();
            const cell=await suggestion.locator('[data-import-field='+field+']').boundingBox();
            assert(Math.abs(header.x-cell.x)<2,JSON.stringify({header,cell,field}));
          }
        }
        await page.locator('#import-search').fill('Veterinário nova regra QA');
        assert.equal(await page.locator('#import-preview tr[data-line]:visible').count(),2);
        assert.equal(await page.locator('#import-preview tr[data-rule-line]:visible').count(),2);
        await page.locator('#import-search').fill('sem correspondência xyz');
        assert.equal(await page.locator('#import-preview tr[data-rule-line]:visible').count(),0);
        await page.locator('#import-search').fill('');
        assert.equal(await page.locator('#import-preview tr[data-line]:visible').count(),3);
        if(!process.argv.includes('--mobile')){
          const categoryHeader=page.locator('#import-preview thead th[data-import-field=categoria]');
          await categoryHeader.locator('.column-filter-button').click();
          await categoryHeader.locator('.column-query').fill('sem correspondência xyz');
          assert.equal(await page.locator('#import-preview tr[data-rule-line]:visible').count(),0);
          await categoryHeader.locator('.column-query').fill('');
          assert.equal(await page.locator('#import-preview tr[data-rule-line]:visible').count(),2);
          await categoryHeader.locator('.column-filter-button').click();
        }
      }
      assert.equal(await rule(3).isChecked(),false);
      assert.equal(await rule(4).count(),0);
      const rechecked=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await rule(2).check();
      const after=(await (await rechecked).json()).rows;
      assert.equal(after[0].description,'Consulta veterinária QA');
      assert.equal(after[0].classification,process.argv.includes('--import-rule-quick-add')?'Pets nova regra QA / Veterinário nova regra QA':'Pets QA / Veterinário QA');
      assert.equal(after[1].description,'CENTRO VETERINARIO QA Pix enviado');
      assert.equal(after[1].rule_accepted,undefined);
      await page.locator('#import-commit-button').click();
      await page.getByText(/Importação concluída: 3 lançamento/).waitFor();
      assert.equal(await editor.locator('select[name=contact_id] option,select[name=category_id] option').count(),0);
      const ledger=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/statement/2026-08'));
      assert(ledger.rows.some(row=>row.description==='Consulta veterinária QA'&&row.category_id===labels.category));
      assert(ledger.rows.some(row=>row.description==='CENTRO VETERINARIO QA Pix enviado'&&row.category_id!==labels.category));
      await page.locator('#import-back').click();
      const reopening=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await open();
      const replay=(await (await reopening).json()).rows;
      assert(replay[0].rule_suggestion&&replay[0].duplicates.length);
      assert(replay[1].rule_suggestion&&!replay[1].rule_accepted);
      await page.locator('#import-back').click();
      await page.locator('#show-cards').click();
      await page.locator('#card-select').selectOption(String(cardId));
      await page.locator('#import-card-purchases').click();
      await page.locator('#import-file').setInputFiles({name:'compra-regras-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('date,title,amount\n2026-10-08,COMPRA CENTRO VETERINARIO QA,7.00\n')});
      await page.locator('#import-preview-button').click();
      await rule(2).waitFor();
      const cardPreview=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await rule(2).check();
      const [purchase]=(await (await cardPreview).json()).rows;
      assert.equal(purchase.classification,process.argv.includes('--import-rule-quick-add')?'Pets nova regra QA / Veterinário nova regra QA':'Pets QA / Veterinário QA');
      assert.equal(purchase.card_id,cardId);
      const imported=page.waitForResponse(r=>r.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      assert.equal((await imported).status(),201);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: regra persistida, descrição original, sequência de palavras e confirmação por linha.');
      return;
    }
    if(process.argv.includes('--bank-import-contact-confirmation')){
      const subcategory=await page.evaluate(async bank=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{...data,request_key:crypto.randomUUID()});
        const contact=(await post('contacts',{name:'Oficina fictícia QA'})).id;
        const category=(await post('categories',{name:'Veículo QA',kind:'expense'})).id;
        const child=(await post('categories',{name:'Revisões QA',kind:'expense',parent_id:category})).id;
        await post('categories',{name:'Receita do teste QA',kind:'income'});
        await post('movements',{account_id:bank,description:'Revisão do carro QA',amount:'5',kind:'expense',
          day:'2026-08-05',contact_id:contact,category_id:category});
        return child;
      },bankId);
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles({name:'extrato-bb-sugestoes-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('Data,Lançamento,Detalhes,N° documento,Valor,Tipo Lançamento\n'+
          '06/08/2026,Pix - Enviado,06/08 14:17 Oficina fictícia QA,1,"-9,00",Saída\n'+
          '07/08/2026,Pix - Enviado,07/08 09:15 Prestador de teste QA,2,"-8,00",Saída\n')});
      await page.locator('#import-preview-button').click();
      const table=page.locator('#import-preview');
      const description=table.getByRole('textbox',{name:'Editar Descrição da linha 2',exact:true});
      await description.waitFor();
      assert.equal(await description.inputValue(),'Revisão do carro QA');
      const accepted=async control=>{
        const result=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
        await control.filter({visible:true}).check();
        assert((await result).ok());
        await page.waitForFunction(()=>!byId('import-commit-button').disabled);
      };
      await accepted(table.getByRole('checkbox',{name:'Confirmar contato da linha 2',exact:true}));
      await accepted(table.getByRole('checkbox',{name:'Confirmar descrição da linha 2',exact:true}));
      if(!process.argv.includes('--mobile')){
        await accepted(table.getByRole('checkbox',{name:'Confirmar categoria da linha 2',exact:true}));
      }
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      const categoryPicker=page.locator('#import-bank-category-path');
      const categoryOptions=page.locator('#import-bank-category-options option');
      const kind=page.locator('#entry-form select[name=kind]');
      assert((await categoryOptions.allTextContents()).includes('Veículo QA / Revisões QA'));
      await kind.selectOption('income');
      assert((await categoryOptions.allTextContents()).includes('Receita do teste QA'));
      assert(!(await categoryOptions.allTextContents()).includes('Veículo QA / Revisões QA'));
      await kind.selectOption('expense');
      await categoryPicker.fill('Veículo QA / Revisões QA');
      await categoryPicker.dispatchEvent('change');
      assert.equal(await page.locator('#correction-subcategoria').inputValue(),'Revisões QA');
      const categoryReview=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await page.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
      assert((await categoryReview).ok());
      await page.locator('#entry-dialog').waitFor({state:'hidden'});
      await page.waitForFunction(()=>!byId('import-commit-button').disabled);
      await accepted(table.getByRole('checkbox',{name:'Confirmar contato da linha 3',exact:true}));
      const free=table.getByRole('textbox',{name:'Editar Descrição da linha 3',exact:true});
      assert.equal(await free.inputValue(),'Pix - Enviado - 07/08 09:15 Prestador de teste QA');
      await free.fill('Manutenção paga QA');
      const review=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await free.press('Enter');
      assert((await review).ok());
      await page.locator('#import-commit-button').click();
      await page.getByText(/Importação concluída: 2 lançamento/).waitFor();
      const ledger=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/statement/2026-08'));
      assert(ledger.rows.some(row=>row.description==='Manutenção paga QA'&&row.contact_id));
      const contacts=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/contacts'));
      assert(contacts.some(contact=>contact.name==='Prestador de teste QA'));
      assert(ledger.rows.some(row=>row.description==='Revisão do carro QA'&&row.cents===-900&&row.category_id===subcategory));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: o Extrato confirma sugestões na tabela e grava a edição direta com o mesmo fluxo do cartão.');
      return;
    }
    if(process.argv.includes('--card-import-contact-confirmation')){
      await page.evaluate(async({card,bank})=>{
        const base='/api/workspaces/'+workspace+'/';
        const post=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
        const contact=(await post('contacts',{name:'TarcisioFerreia'})).id;
        const parent=(await post('categories',{name:'Carro QA',kind:'expense'})).id;
        const category=(await post('categories',{name:'Lava Rápido QA',kind:'expense',parent_id:parent})).id;
        const purchase={card_id:card,description:'Lava Rápido',amount:'12.00',purchased:'2026-09-09',
          invoice_month:'2026-09',installments:1,realize:true,contact_id:contact,category_id:category};
        const quote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:quote.signature});
        const profile={name:'Outro cartão de histórico QA',limit:'1000',initial_balance:'0',initial_day:'2026-01-01',
          opening_due:'',payment_account_id:bank,closing_day:10,due_day:20,closing_policy:'next'};
        const cardQuote=await post('card-preview',profile);
        const otherCard=(await post('cards',{...profile,expected_signature:cardQuote.signature})).card_id;
        const other={...purchase,card_id:otherCard,purchased:'2026-09-12',invoice_month:'2026-10',description:'Descrição de outro cartão QA'};
        const otherQuote=await post('card-purchase-preview',other);
        await post('card-purchases',{...other,expected_signature:otherQuote.signature});
        await loadLists(true);
      },{card:cardId,bank:bankId});
      await page.locator('#show-cards').click();
      await page.locator('#card-select').selectOption(String(cardId));
      await page.locator('#import-card-purchases').click();
      if(process.argv.includes('--check-import-setup-order')){
        const fields=['#import-file','#import-account','#import-invoice-field'];
        await page.locator('#import-invoice-field').waitFor();
        const [file,account,invoice]=await Promise.all(fields.map(field=>page.locator(field).boundingBox()));
        if(process.argv.includes('--mobile'))assert(file.y<account.y&&account.y<invoice.y);
        else assert(file.x<account.x&&account.x<invoice.x);
        if(process.argv.includes('--setup-order-only')){
          console.log('APROVADO: Arquivo, Conta ou cartão e Fatura na ordem correta.');
          return;
        }
      }
      await page.locator('#import-file').setInputFiles({name:'contato-fatura-qa.csv',mimeType:'text/csv',buffer:Buffer.from(
        'date,title,amount\n2026-10-08,TarcisioFerreia,60.00\n2026-10-09,Padaria da Praca QA 1/2,31.40\n2026-10-10,Sem aceite QA,10.00\n')});
      await page.locator('#import-preview-button').click();
      const table=page.locator('#import-preview'), rows=table.locator('tbody tr[data-line]');
      const history=table.getByRole('checkbox',{name:/Confirmar descrição/});
      await history.waitFor();
      assert.equal(await rows.first().getByRole('textbox',{name:/Editar Descrição/}).inputValue(),'Lava Rápido');
      assert.match(await rows.first().innerText(),/TarcisioFerreia/);
      const recheck=async control=>{
        const label=await control.getAttribute('aria-label');
        const [changed]=await Promise.all([
          page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
          control.check()
        ]).catch(error=>{throw Error(label+': '+error.message,{cause:error});});
        assert.ok(changed.ok(),label);
        await page.waitForFunction(()=>!document.querySelector('#import-commit-button').disabled);
        assert(await control.isChecked());
      };
      await recheck(history);
      if(process.argv.includes('--check-historical-import-category')&&!process.argv.includes('--mobile')){
        const category=rows.first().getByRole('checkbox',{name:/Confirmar categoria/});
        assert.equal(await category.isChecked(),false);
        await recheck(category);
        assert.match(await rows.first().locator('[data-import-field=categoria]').innerText(),/Carro QA \/ Lava Rápido QA/);
      }
      await recheck(rows.nth(1).getByRole('checkbox',{name:/Confirmar contato/}));
      const direct=rows.nth(2).getByRole('textbox',{name:/Editar Descrição/});
      await direct.fill('Descrição editada na tabela QA');
      const revalidated=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await direct.press('Tab');
      assert.ok((await revalidated).ok());
      await page.waitForFunction(()=>!document.querySelector('#import-commit-button').disabled);
      assert.equal(await rows.locator('input[data-line]:checked').count(),3);
      assert.equal(await page.evaluate(async()=> (await api('/api/workspaces/'+workspace+'/contacts')).some(x=>x.name==='Padaria da Praca QA')),false);
      const observer=await page.context().newPage();
      await observer.goto(qa_url);
      await observer.waitForFunction(()=>typeof workspace!=='undefined'&&Boolean(workspace));
      const releaseNotice=observer.getByRole('button',{name:'Fechar novidades'});
      if(await releaseNotice.isVisible())await releaseNotice.click();
      await observer.locator('#import-statement').click();
      await observer.locator('#import-account option[value="'+bankId+'"]').waitFor({state:'attached'});
      const newContact=observer.locator('#import-contacts-list option[value="Padaria da Praca QA"]');
      assert.equal(await newContact.count(),0);
      const saved=page.waitForResponse(r=>r.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      const response=await saved;assert.equal(response.status(),201,await response.text());
      const receipt=await response.json();
      assert.equal(receipt.contact_catalog_changed,true);
      await newContact.waitFor({state:'attached'});
      assert.equal(await observer.locator('#import-contacts-list option[value="Sem aceite QA"]').count(),0);
      await observer.close();
      const contacts=await page.evaluate(async()=>api('/api/workspaces/'+workspace+'/contacts'));
      assert(contacts.some(x=>x.name==='Padaria da Praca QA'));assert(!contacts.some(x=>x.name==='Sem aceite QA'));
      assert(!contacts.some(x=>x.name==='Padaria da Praca QA 1/2'));
      const recorded=await page.evaluate(id=>api('/api/workspaces/'+workspace+'/card-purchase/'+id),receipt.records[0].purchase_id);
      assert.equal(recorded.entry.description,'Lava Rápido');
      if(process.argv.includes('--check-historical-import-category')&&!process.argv.includes('--mobile'))assert.ok(recorded.entry.category_id);
      const edited=await page.evaluate(id=>api('/api/workspaces/'+workspace+'/card-purchase/'+id),receipt.records[2].purchase_id);
      assert.equal(edited.entry.description,'Descrição editada na tabela QA');
      const repeated=await page.evaluate(async({card,source})=>api('/api/workspaces/'+workspace+'/imports/preview',
        {filename:'contato-fatura-qa.csv',source,default_card_id:card,content:btoa('date,title,amount\n2026-10-08,TarcisioFerreia,60.00\n')}),{card:cardId,source:receipt.source||'contato-fatura-qa'});
      assert(repeated.rows[0].duplicates.length,JSON.stringify(repeated.rows[0]));
      const duplicateTest=await page.evaluate(async card=>{
        const base='/api/workspaces/'+workspace+'/imports/';
        const args={filename:'texto-duplicado-qa.csv',source:'texto-duplicado-qa',default_card_id:card,
          content:btoa('date,title,amount\n2026-10-18,TarcisioFerreia,42.00\n2026-10-18,TarcisioFerreia,42.00\n')};
        const initial=await api(base+'preview',args);
        const [first,second]=initial.rows;
        const changed=await api(base+'preview',{...args,previous_preview:initial.preview_id,
          corrections:[{line:first.line,values:{aceite_descricao:first.description_suggestion}}]});
        let rejected;
        try{await api(base+'commit',{preview_id:changed.preview_id,lines:[first.line,second.line],allow_duplicates:false});}
        catch(error){rejected=error.status;}
        return {accepted:changed.rows[0].description_accepted,duplicates:changed.rows[1].duplicates,rejected};
      },cardId);
      assert.equal(duplicateTest.accepted,true);
      assert(duplicateTest.duplicates.some(item=>item.includes('do arquivo')));
      assert.equal(duplicateTest.rejected,400);
      if(process.argv.includes('--check-historical-import-category')){
        const classifications=await page.evaluate(async card=>{
          const base='/api/workspaces/'+workspace+'/';
          const args={filename:'categoria-historica-qa.csv',source:'categoria-historica-qa',default_card_id:card,
            content:btoa('date,title,amount\n2026-10-11,TarcisioFerreia,60.00\n2026-10-12,TarcisioFerreia,61.00\n2026-10-13,TarcisioFerreia,62.00\n')};
          const initial=await api(base+'imports/preview',args);
          const [first,second,third]=initial.rows;
          const suggestion=first.category_suggestion;
          if(!suggestion)throw new Error(JSON.stringify(first));
          const updated=await api(base+'imports/preview',{...args,previous_preview:initial.preview_id,corrections:[
            {line:first.line,values:{aceite_categoria:String(suggestion.id)}},
            {line:third.line,values:{categoria:'Carro QA',aceite_categoria:String(suggestion.id)}}]});
          const receipt=await api(base+'imports/commit',{preview_id:updated.preview_id,lines:[first.line,second.line,third.line],allow_duplicates:false});
          return {initial:first,rows:updated.rows,entries:await Promise.all(receipt.records.map(record=>
            api(base+'card-purchase/'+record.purchase_id).then(result=>result.entry)))};
        },cardId);
        assert.equal(classifications.initial.classification,'');
        assert.equal(classifications.initial.category_suggestion.label,'Carro QA / Lava Rápido QA');
        assert.equal(classifications.rows[0].category_accepted,true);
        assert.equal(classifications.rows[1].classification,'');
        assert.equal(classifications.rows[2].category_suggestion,undefined);
        assert.equal(classifications.rows[2].classification,'Carro QA');
        assert.equal(classifications.entries[0].category_id,classifications.initial.category_suggestion.id);
        assert.equal(classifications.entries[1].category_id,null);
        assert.notEqual(classifications.entries[2].category_id,classifications.entries[0].category_id);
        console.log('APROVADO: classificação histórica explícita, independente da descrição e sem sobrescrever edição manual.');
        const contactMatching=await page.evaluate(async card=>{
          const base='/api/workspaces/'+workspace+'/';
          const post=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
          const extra=(await post('contacts',{name:'Mercado Extra da Praça QA'})).id;
          const historic={card_id:card,description:'Compras da semana QA',amount:'12.00',purchased:'2026-09-09',
            invoice_month:'2026-09',installments:1,realize:true,contact_id:extra};
          const quote=await post('card-purchase-preview',historic);
          await post('card-purchases',{...historic,expected_signature:quote.signature});
          await post('contacts',{name:'Loja Central da Praça QA'});
          await post('contacts',{name:'Loja Central de Bairro QA'});
          const args={filename:'nome-parcela-qa.csv',source:'nome-parcela-qa',default_card_id:card,
            content:btoa('date,title,amount\n2026-10-20,MERCADO EXTRA-1499 1/2,60.00\n2026-10-21,LOJA CENTRAL-55 2/3,61.00\n2026-10-22,Loja Central de Bairro QA 1/2,62.00\n')};
          const initial=await api(base+'imports/preview',args);
          const [first,second,third]=initial.rows;
          const updated=await api(base+'imports/preview',{...args,previous_preview:initial.preview_id,
            corrections:[{line:first.line,values:{aceite_contato:first.contact_suggestion,
              aceite_descricao:first.description_suggestion}}]});
          const receipt=await api(base+'imports/commit',{preview_id:updated.preview_id,lines:[first.line],allow_duplicates:false});
          const recorded=await api(base+'card-purchase/'+receipt.records[0].purchase_id);
          const contacts=await api(base+'contacts');
          return {first,second,third,accepted:updated.rows[0],extra,entry:recorded.entry,contacts};
        },cardId);
        assert.equal(contactMatching.first.contact_suggestion,'Mercado Extra da Praça QA');
        assert.equal(contactMatching.first.contact_accepted,undefined);
        assert.equal(contactMatching.first.raw.descricao,'MERCADO EXTRA-1499 1/2');
        assert.deepEqual(contactMatching.accepted.installment_hint,{number:1,total:2});
        assert.equal(contactMatching.accepted.notices.filter(notice=>notice.includes('Parcela 1/2 identificada')).length,1);
        assert.equal(contactMatching.second.contact_suggestion,undefined);
        assert.equal(contactMatching.third.contact_suggestion,'Loja Central de Bairro QA');
        assert.equal(contactMatching.entry.contact_id,contactMatching.extra);
        assert.equal(contactMatching.entry.description,'Compras da semana QA');
        assert(!contactMatching.contacts.some(contact=>contact.name==='MERCADO EXTRA-1499 1/2'));
        console.log('APROVADO: contato existente por prefixo único, parcela preservada e homônimos exigem escolha manual.');
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: descrição histórica, confirmações separadas e cadastro somente ao importar.');
      return;
    }
    if(process.argv.includes('--card-review-category-choices')){
      await page.evaluate(async()=>{
        const create=(name,kind,parent_id=null)=>api(`/api/workspaces/${workspace}/categories`,
          {name,kind,parent_id,request_key:crypto.randomUUID()});
        const parent=await create('Animais QA','expense');
        const other=await create('Assinaturas QA','expense');
        const income=await create('Receitas QA','income');
        await create('Loja QA','expense',parent.id);
        await create('Plano QA','expense',parent.id);
        await create('Plano QA','expense',other.id);
        await create('Fora do cartão QA','income',income.id);
      });
      await page.locator('#show-cards').click();
      await page.locator('#card-select').selectOption(String(cardId));
      await page.locator('#import-card-purchases').click();
      await page.locator('#import-file').setInputFiles({name:'categorias-cartao-qa.csv',mimeType:'text/csv',buffer:Buffer.from(
        'date,title,amount\n2026-10-08,COMPRA COM EDITOR QA,22.15\n2026-10-09,OUTRA COMPRA QA,31.40\n')});
      await page.locator('#import-preview-button').click();
      const modal=page.locator('#purchase-dialog');
      const category=modal.locator('#import-card-category-path');
      const subcategory=modal.getByRole('combobox',{name:'Subcategoria',exact:true});
      const details=modal.getByText('Dados complementares',{exact:true});
      const choices=()=>category.evaluate(input=>Array.from(input.list.options,option=>option.value));
      const open=line=>page.getByRole('button',{name:'Corrigir linha '+line,exact:true}).click();
      async function set(field,value){
        await field.fill(value);
        await field.press('Tab');
      }
      async function apply(expected,index){
        const response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
        await modal.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
        const result=await (await response).json();
        assert.equal(result.rows[index].classification,expected);
        await modal.waitFor({state:'hidden'});
      }
      await page.evaluate(card=>{
        const nativeFetch=window.fetch;
        window.fetch=(url,options)=>{
          if(!window.qaImportHolderStarted&&String(url).endsWith('/card-members/'+card)){
            window.qaImportHolderStarted=true;
            return new Promise((resolve,reject)=>options?.signal?.addEventListener('abort',()=>{
              window.qaImportHolderCancelled=true;
              reject(options.signal.reason);
            },{once:true}));
          }
          return nativeFetch(url,options);
        };
      },cardId);
      await open(2);
      await page.waitForFunction(()=>window.qaImportHolderStarted);
      await modal.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.waitForFunction(()=>window.qaImportHolderCancelled);
      const holders=page.waitForResponse(r=>r.url().endsWith('/card-members/'+cardId));
      await open(2);
      assert((await holders).ok());
      const holderOptions=page.locator('#import-members-list option');
      await holderOptions.first().waitFor({state:'attached'});
      await set(category,'Categoria sem cadastro QA');
      await apply('',0);
      await holderOptions.first().waitFor({state:'detached'});
      await open(2);
      await modal.getByRole('button',{name:'Corrigir',exact:true}).click();
      assert(await category.evaluate(input=>input===document.activeElement&&input.selectionEnd===input.value.length));
      await set(category,'Animais QA');
      await details.click();
      await set(subcategory,'Loja QA');
      await apply('Animais QA / Loja QA',0);
      await open(3);
      assert.ok((await choices()).includes('Assinaturas QA / Plano QA'),'A segunda linha permite escolher a subcategoria no próprio campo Categoria');
      assert.ok(!(await choices()).includes('Receitas QA / Fora do cartão QA'));
      await set(category,'Assinaturas QA / Plano QA');
      await apply('Assinaturas QA / Plano QA',1);
      await open(2);
      assert.equal(await category.inputValue(),'Animais QA / Loja QA');
      await set(category,'Assinaturas QA');
      await apply('Assinaturas QA',0);
      await open(2);
      assert.equal(await category.inputValue(),'Assinaturas QA');
      await set(category,'Animais QA / Plano QA');
      await apply('Animais QA / Plano QA',0);
      assert.deepEqual(await page.locator('#import-preview tbody input[type=checkbox][data-line]').evaluateAll(rows=>rows.map(row=>row.checked)),[true,true]);
      const commit=page.waitForResponse(r=>r.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      assert.equal((await commit).status(),201);
      const statement=await page.evaluate(id=>api(`/api/workspaces/${workspace}/card-statement/${id}?month=2026-10`),cardId);
      const imported=statement.rows.filter(row=>['COMPRA COM EDITOR QA','OUTRA COMPRA QA'].includes(row.description));
      assert.equal(new Set(imported.map(row=>row.category_id)).size,2);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: segunda linha, reabertura, troca de categoria e gravação das subcategorias preservadas.');
      return;
    }
    if(process.argv.includes('--bradesco-statement-contacts')){
      const knownId=await page.evaluate(async ()=>(await api(`/api/workspaces/${workspace}/contacts`,{
        request_key:crypto.randomUUID(),name:'Recebedor existente QA',
      })).id);
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      const csv=[
        'Data;Histórico;Docto.;Crédito (R$);Débito (R$);Saldo (R$)',
        '10/03/2026;Pix Recebido;1;42,50;;542,50',
        ';Rem: Enviado pelo banco QA 10/03;;;;',
        '11/03/2026;Pix Automático;2;;-16,12;526,38',
        ';Dest. Recebedor a cadastrar QA;;;;',
      ].join('\n');
      await page.locator('#import-file').setInputFiles({name:'bradesco-contatos-qa.csv',mimeType:'text/csv',buffer:Buffer.from(csv)});
      await page.locator('#import-preview-button').click();
      const table=page.locator('#import-preview');
      const choose=table.getByRole('button',{name:'Editar Contato da linha 2',exact:true});
      assert.equal(await choose.textContent(),'Enviado pelo banco QA');
      assert.match(await table.locator('.import-warning-row').first().textContent(),/Contato: sem vínculo/);
      const picker=table.getByRole('combobox',{name:'Editar Contato da linha 2',exact:true});
      await choose.click();
      assert.equal(await picker.inputValue(),'Enviado pelo banco QA');
      await picker.press('Escape');
      await picker.press('Tab');
      assert.equal(await choose.textContent(),'Enviado pelo banco QA');
      await choose.click();
      const recheck=()=>page.waitForResponse(response=>response.url().endsWith('/imports/preview'));
      let response=recheck();
      await picker.selectOption('Recebedor existente QA');
      assert.equal((await (await response).json()).rows[0].contact,'Recebedor existente QA');
      await page.waitForFunction(()=>!document.querySelector('#import-commit-button').disabled);
      await table.getByRole('button',{name:'Adicionar contato da linha 4',exact:true}).click();
      const popup=page.locator('#import-quick-create');
      const name=popup.getByLabel('Nome');
      assert.equal(await name.inputValue(),'Recebedor a cadastrar QA');
      await name.fill('Recebedor cadastrado pela revisão QA');
      response=recheck();
      await popup.getByRole('button',{name:'Salvar cadastro'}).click();
      assert.equal((await (await response).json()).rows[1].contact,'Recebedor cadastrado pela revisão QA');
      await popup.waitFor({state:'hidden'});
      assert.deepEqual(await table.locator('tbody input[type=checkbox]').evaluateAll(inputs=>inputs.map(input=>input.checked)),[true,true]);
      const placing=page.waitForResponse(reply=>reply.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      assert.equal((await placing).status(),201);
      const ledger=await page.evaluate(()=>api(`/api/workspaces/${workspace}/statement/2026-03`));
      assert.equal(ledger.rows.find(row=>row.description==='Pix Recebido').contact_id,knownId);
      assert(ledger.rows.find(row=>row.description==='Pix Automático').contact_id);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: contatos Bradesco aparecem na tabela, permitem escolha e cadastro editável e são vinculados ao confirmar.');
      return;
    }
    if(process.argv.includes('--import-payment-catalog-race')||process.argv.includes('--import-payment-session-race')){
      await page.evaluate(async card=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{request_key:crypto.randomUUID(),...data});
        const purchase={card_id:card,description:'Compra QA',purchased:'2026-09-08',amount:'60',installments:1,realize:true};
        const quote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:quote.signature});
      },cardId);
      await page.locator('#show-cards').click();
      await page.locator('#import-card-purchases').click();
      await page.locator('input[name=import_profile][value=card-bradesco]').check();
      await page.locator('#import-account').selectOption({label:'Cartão teste local · Cartão'});
      await page.locator('#import-invoice-month').fill('2026-10');
      await page.locator('#import-file').setInputFiles({name:'pagamento-qa.csv',mimeType:'text/csv',buffer:Buffer.from([
        'TITULAR - 9001;;;;','Data;Histórico;;Valor (US$);Valor (R$)',
        '20/09;SALDO ANTERIOR;;0,00;60,00','20/09;PAGTO. POR DEB EM C/C;;0,00;-60,00',
        '05/10;Compra QA;;0,00;15,00','Total da fatura em Real:;;;;0,00',
      ].join('\n'))});
      const [initial]=await Promise.all([page.waitForResponse(reply=>reply.url().endsWith('/imports/preview')),
        page.locator('#import-preview-button').click()]);
      assert(initial.ok());
      let entered,release;
      const started=new Promise(resolve=>{entered=resolve;});
      const hold=new Promise(resolve=>{release=resolve;});
      await page.route('**/imports/preview',async route=>{entered();await hold;await route.continue();},{times:1});
      const payment=page.locator('#import-payment-dialog');
      const open=page.getByRole('button',{name:'Conferir pagamento',exact:true});
      try {
        await page.evaluate(()=>window.dispatchEvent(new CustomEvent('terakron:catalog-changed')));
        await started;
        await open.click();
        assert(await payment.isHidden());
        const refreshed=page.waitForResponse(reply=>reply.url().endsWith('/imports/preview'));
        const quote=page.waitForResponse(reply=>reply.url().endsWith('/imports/payment-preview'));
        release();
        const preview=await (await refreshed).json();
        const reply=await quote;
        assert(reply.ok(),await reply.text());
        assert.equal(reply.request().postDataJSON().preview_id,preview.preview_id);
        await payment.waitFor();
        await payment.locator('#import-payment-close').click();
        await page.evaluate(()=>{
          const original=window.fetch;
          window.fetch=(input,options)=>{
            if(!String(input).endsWith('/imports/payment-preview'))return original(input,options);
            window.fetch=original;
            const marker=byId('import-payment-dialog').dataset;
            marker.abandonment='pending';
            return new Promise((resolve,reject)=>{
              options.signal?.addEventListener('abort',()=>{
                marker.abandonment='aborted';reject(options.signal.reason);
              },{once:true});
            });
          };
        });
        await open.click();
        await page.waitForFunction(()=>byId('import-payment-dialog').dataset.abandonment==='pending');
        await payment.locator('#import-payment-close').click();
        await page.waitForFunction(()=>byId('import-payment-dialog').dataset.abandonment==='aborted');
        const reopened=page.waitForResponse(r=>r.url().endsWith('/imports/payment-preview'));
        await open.click();
        assert((await reopened).ok());
        const source=payment.locator('#import-payment-bank');
        if(await source.isVisible()&&await source.inputValue()!==String(bankId))await source.selectOption(String(bankId));
        const confirm=payment.locator('#import-payment-confirm');
        if(process.argv.includes('--import-payment-session-race')){
          let acceptSave,releaseSave;
          const saveStarted=new Promise(resolve=>{acceptSave=resolve;});
          const saveGate=new Promise(resolve=>{releaseSave=resolve;});
          await page.route('**/imports/payment',async route=>{
            const response=await route.fetch();
            acceptSave(response.status());
            await saveGate;
            await route.fulfill({response});
          },{times:1});
          const owner=await page.evaluate(()=>workspace);
          try{
            await confirm.click();
            assert.equal(await saveStarted,201);
            await page.evaluate(()=>byId('logout').click());
            await page.locator('#alias').fill(user);
            await page.locator('#password').fill(password);
            await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}
            await page.locator('#logout').waitFor();
            assert.equal(await page.evaluate(()=>workspace),owner);
            await page.evaluate(()=>{
              const marker=byId('import-payment-dialog').dataset;
              marker.obsoleteRefresh='none';
              window.addEventListener('terakron:refresh',event=>{
                if(event.detail?.preserveImportPreview)marker.obsoleteRefresh='dispatched';
              });
            });
            const finished=page.waitForResponse(r=>r.url().endsWith('/imports/payment'));
            releaseSave();
            assert((await finished).ok());
            const result=await page.evaluate(async ({owner,cardId})=>{
              const payments=await api('/api/workspaces/'+owner+'/card-payments/'+cardId);
              return {count:payments.rows.length,refresh:byId('import-payment-dialog').dataset.obsoleteRefresh};
            },{owner,cardId});
            assert.deepEqual(result,{count:1,refresh:'none'});
            assert.deepEqual(errors,[]);
            console.log('APROVADO: o pagamento permanece gravado uma vez após reabrir a sessão, sem atualizar a nova tela pela resposta antiga.');
            return;
          }finally{releaseSave();}
        }
        const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/payment')),confirm.click()]);
        assert(saved.ok(),await saved.text());
        await payment.getByText(/Pagamento já registrado/).waitFor();
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: pedido de conferir pagamento aguarda a prévia atual, abre e confirma uma vez.');
      return;
    }
    if(process.argv.includes('--import-forecast-approval')){
      const planned=await page.evaluate(async bankId=>{
        const create=(description,amount,kind)=>api(`/api/workspaces/${workspace}/planned`,{
          request_key:crypto.randomUUID(),account_id:bankId,expected_day:'2026-03-01',description,kind,amount,
        });
        return {
          rent:(await create('Aluguel previsto QA','145.00','expense')).id,
          income:(await create('Recebimento mensal QA','750.32','income')).id,
        };
      },bankId);
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      const csv=[
        'Data;Histórico;Docto.;Crédito (R$);Débito (R$);Saldo (R$)',
        '02/03/2026;Aluguel no banco QA;1;;-145,00;355,00',
        '02/03/2026;Recebimento mensal QA;2;750,31;;1105,31',
        '02/03/2026;Linha independente QA;3;;-12,00;1093,31',
      ].join('\n');
      await page.locator('#import-file').setInputFiles({name:'previsoes-qa.csv',mimeType:'text/csv',buffer:Buffer.from(csv)});
      await page.locator('#import-preview-button').click();
      const table=page.locator('#import-preview'),comparison=page.locator('#import-comparison-dialog');
      const commit=page.locator('#import-commit-button');
      await table.getByText(/Possível previsão · diferença de R\$ 0,01/).waitFor();
      const exact=table.locator('tr[data-line="2"] input[type=checkbox]');
      const cent=table.locator('tr[data-line="3"] input[type=checkbox]');
      await table.locator('tr[data-line="4"] input[data-line]').uncheck();
      assert(await exact.isDisabled()&&await cent.isDisabled()&&await commit.isDisabled());
      await table.getByRole('button',{name:'Comparar linha 3',exact:true}).click();
      await comparison.getByText(/Previsto.*750,32/).waitFor();
      assert(await comparison.getByText(/No extrato.*750,31/).isVisible());
      await comparison.locator('#import-comparison-window').selectOption('7');
      await comparison.getByRole('button',{name:'Realizar esta previsão',exact:true}).waitFor();
      await comparison.locator('#import-comparison-proof').fill('2026-03-05');
      const oldCandidates=await comparison.getByRole('button',{name:'Realizar esta previsão',exact:true}).elementHandle();
      const refreshedCandidates=page.waitForResponse(reply=>reply.url().endsWith('/imports/candidates'));
      await page.evaluate(()=>window.dispatchEvent(new CustomEvent('terakron:catalog-changed')));
      const refreshResponse=await refreshedCandidates.catch(async error=>{
        throw Error([error.message,await page.locator('#import-error').textContent(),await comparison.locator('#import-comparison-message').textContent(),errors.join('\n')].join('\n'));
      });
      assert.equal(refreshResponse.status(),200);
      await page.waitForFunction(node=>!node.isConnected,oldCandidates);
      await comparison.getByRole('button',{name:'Realizar esta previsão',exact:true}).waitFor();
      assert.equal(await comparison.locator('#import-comparison-window').inputValue(),'7');
      assert.equal(await comparison.locator('#import-comparison-proof').inputValue(),'2026-03-05');
      await comparison.locator('#import-comparison-done').click();
      assert(await cent.isDisabled());
      await table.getByRole('button',{name:'Comparar linha 2',exact:true}).click();
      await comparison.getByRole('button',{name:'Importar como novo',exact:true}).click();
      await table.getByRole('button',{name:'Comparar linha 3',exact:true}).click();
      await comparison.getByRole('button',{name:'Realizar esta previsão',exact:true}).click();
      await comparison.waitFor({state:'hidden'});
      assert(await exact.isChecked()&&await cent.isChecked());
      const editor=page.locator('#entry-dialog');
      await table.getByRole('button',{name:'Corrigir linha 4',exact:true}).click();
      await editor.locator('[name=description]').fill('Linha independente revisada QA');
      const unrelated=page.waitForResponse(reply=>reply.url().endsWith('/imports/preview'));
      await editor.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
      assert.equal((await unrelated).status(),200);
      await editor.waitFor({state:'hidden'});
      await table.locator('tr[data-line="2"]').getByText(/Criar um novo lançamento/).waitFor();
      assert(await exact.isChecked()&&await cent.isChecked());
      await table.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      await editor.locator('[name=description]').fill('Aluguel de março QA');
      const rechecked=page.waitForResponse(reply=>reply.url().endsWith('/imports/preview'));
      await editor.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
      assert.equal((await rechecked).status(),200);
      await editor.waitFor({state:'hidden'});
      assert(await cent.isChecked());
      assert(await exact.isDisabled());
      assert(await table.locator('tr[data-line="3"]').getByRole('button',{name:'Remover escolha da linha 3'}).isVisible());
      await table.getByRole('button',{name:'Comparar linha 2',exact:true}).click();
      await comparison.getByRole('button',{name:'Importar como novo',exact:true}).click();
      assert(await exact.isChecked()&&await cent.isChecked());
      const getStatement=()=>page.evaluate(()=>api(`/api/workspaces/${workspace}/statement/2026-03?include_planned=1`));
      const pending=await getStatement();
      assert.equal(pending.rows.filter(row=>row.entry_id===planned.income)[0].cents,75032);
      const response=page.waitForResponse(reply=>reply.url().endsWith('/imports/commit'));
      await commit.click();
      const receipt=await response;
      assert.equal(receipt.status(),201,await receipt.text());
      assert.equal((await receipt.json()).realized_plan_count,1);
      await page.waitForFunction(()=>/Novos: 1.*Previsões realizadas: 1/.test(document.getElementById('import-message').textContent));
      const ledger=await getStatement();
      const realized=ledger.rows.filter(row=>row.entry_id===planned.income);
      assert.equal(realized.length,1);
      assert.deepEqual([realized[0].day,realized[0].cents],['2026-03-02',75031]);
      assert.equal(ledger.rows.filter(row=>row.entry_id===planned.rent)[0].day,'2026-03-01');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: revisar outra linha preserva a previsão já escolhida e a realização ocorre uma única vez ao confirmar.');
      return;
    }
    if(process.argv.includes('--import-switch-to-transfer')){
      const otherId=await page.evaluate(async ()=>(await api(`/api/workspaces/${workspace}/accounts`,{
        request_key:crypto.randomUUID(),name:'Outra conta QA',initial_day:'2026-01-01',amount:'100',account_type:'checking',
      })).id);
      await page.evaluate(()=>loadLists());
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      const csv='Data;Histórico;Docto.;Crédito (R$);Débito (R$);Saldo (R$)\n'+
        '09/03/2026;Ted Dif.titul;1;;-145,00;355,00\n';
      await page.locator('#import-file').setInputFiles({name:'bradesco-ted-qa.csv',mimeType:'text/csv',buffer:Buffer.from(csv)});
      await page.locator('#import-preview-button').click();
      const table=page.locator('#import-preview');
      await table.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      const review=page.locator('#entry-dialog');
      await review.getByRole('heading',{name:'Revisar lançamento importado em conta corrente'}).waitFor();
      const kind=review.getByLabel('Natureza');
      const target=review.locator('#destination-field select');
      assert.equal(await kind.inputValue(),'expense');
      const amount=await review.locator('[name=amount]').inputValue();
      await kind.selectOption('transfer');
      await target.waitFor();
      assert.equal(await target.evaluate(select=>select.required),true);
      await target.selectOption(String(otherId));
      await kind.selectOption('expense');
      await target.waitFor({state:'hidden'});
      await kind.selectOption('transfer');
      assert.equal(await target.inputValue(),String(otherId));
      assert.equal(await review.locator('[name=description]').inputValue(),'Ted Dif.titul');
      assert.equal(await review.locator('[name=amount]').inputValue(),amount);
      assert.equal(await review.locator('[name=day]').inputValue(),'2026-03-09');
      const response=page.waitForResponse(reply=>reply.url().endsWith('/imports/preview'));
      await review.getByRole('button',{name:'Aplicar e conferir'}).click();
      const [transfer]=(await (await response).json()).rows;
      assert.deepEqual([transfer.kind,transfer.account,transfer.destination,transfer.cents,transfer.errors],
        ['transfer','Banco teste local','Outra conta QA',14500,[]]);
      await review.waitFor({state:'hidden'});
      const row=table.locator('tr[data-line="2"]');
      assert(await row.locator('input[type=checkbox]').isChecked());
      await row.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      assert.equal(await target.inputValue(),String(otherId));
      await review.getByRole('button',{name:'Cancelar',exact:true}).click();
      await review.waitFor({state:'hidden'});
      const confirmation=page.waitForResponse(reply=>reply.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      assert.equal((await confirmation).status(),201);
      const statement=await page.evaluate(()=>api(`/api/workspaces/${workspace}/statement/2026-03`));
      const legs=statement.rows.filter(row=>row.description==='Ted Dif.titul');
      assert.deepEqual(legs.map(row=>row.cents).sort((a,b)=>a-b),[-14500,14500]);
      assert(legs.every(row=>row.is_transfer));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: conta de destino aparece ao converter despesa do extrato em transferência e é preservada no lote.');
      return;
    }
    if(process.argv.includes('--shared-import-bank-income')){
      const table=page.locator('#import-preview');
      const summary=page.locator('.import-summary');
      const review=page.locator('#entry-dialog');
      const descriptions=['Crédito inicial QA','Tarifa QA','Recebimento fictício QA'];
      const rows=descriptions.map((description,index)=>
        `0${index+1}/03/2026;${description};${index===1?'Despesa':'Receita'};5.505,18;Banco teste local`);
      rows.push(...Array.from({length:282},(_,index)=>
        `04/03/2026;Recebimento QA ${index};Receita;12,90;Banco teste local`));
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles({name:'extrato-marco-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from(['data;descricao;tipo;valor;conta',...rows].join('\n'))});
      await page.locator('#import-preview-button').click();
      await summary.getByRole('heading',{name:'Conta e extrato'}).waitFor();
      await table.getByRole('button',{name:'Corrigir linha 4',exact:true}).click();
      await review.getByRole('heading',{name:'Revisar lançamento importado em conta corrente'}).waitFor();
      assert.equal(await review.locator('[name=kind]').inputValue(),'income');
      assert.equal(await review.locator('[name=description]').inputValue(),descriptions[2]);
      assert.equal(await summary.locator('input,select,textarea').count(),0);
      assert(await page.locator('#import-correction-dialog').isHidden());
      const bounds=await review.boundingBox();
      const viewport=page.viewportSize();
      assert(Math.abs(bounds.x+bounds.width/2-viewport.width/2)<=2);
      assert(Math.abs(bounds.y+bounds.height/2-viewport.height/2)<=2);
      await review.getByRole('button',{name:'Cancelar',exact:true}).click();
      await review.waitFor({state:'hidden'});
      await page.reload();
      assert.deepEqual(errors,[]);
      console.log('APROVADO: receita na linha 4 de extrato com 285 linhas abre o pop-up centralizado.');
      return;
    }
    if(process.argv.includes('--shared-import-panels')){
      const input=page.locator('#import-file');
      const summary=page.locator('.import-summary');
      const review=page.locator('#entry-dialog');
      const table=page.locator('#import-preview');
      const selected=table.locator('tbody input[type=checkbox]');
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await input.setInputFiles({name:'extrato-qa.csv',mimeType:'text/csv',buffer:Buffer.from(
        'data;descricao;tipo;valor;conta\n12/10/2026;COMPRA A QA;Despesa;18,70;Banco teste local\n'+
        '13/10/2026;COMPRA B QA;Despesa;25,40;Banco teste local\n'+
        '31/11/2026;DATA INVÁLIDA QA;Despesa;20,00;Banco teste local\n')});
      await page.locator('#import-preview-button').click();
      await summary.getByRole('heading',{name:'Conta e extrato'}).waitFor();
      assert.match(await summary.innerText(),/Banco teste local.*12\/10\/2026 a 13\/10\/2026/s);
      assert.equal(await summary.locator('input,select,button').count(),0);
      const summaryTerms=summary.locator('dl dt');
      await summaryTerms.evaluateAll(terms=>{window.savedSummaryTerms=terms;});
      await selected.nth(1).uncheck();
      assert.match(await summary.innerText(),/1 de 3/);
      assert(await summaryTerms.evaluateAll(terms=>terms.every((term,i)=>term===window.savedSummaryTerms[i])));
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      await review.getByRole('heading',{name:'Revisar lançamento importado em conta corrente'}).waitFor();
      assert.match(await summary.locator('#import-summary-line').textContent(),/Linha 2/);
      await review.locator('[name=description]').fill('COMPRA A AJUSTADA QA');
      const received=page.waitForResponse(response=>response.url().endsWith('/imports/preview'));
      await review.getByRole('button',{name:'Aplicar e conferir'}).click();
      assert.equal((await (await received).json()).rows[0].description,'COMPRA A AJUSTADA QA');
      await review.waitFor({state:'hidden'});
      assert.deepEqual(await selected.evaluateAll(nodes=>nodes.map(node=>node.checked)),[true,false,false]);
      assert(await summary.locator('#import-summary-line').isHidden());
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      await review.locator('[name=description]').fill('DESCARTAR QA');
      await review.getByRole('button',{name:'Cancelar',exact:true}).click();
      await review.waitFor({state:'hidden'});
      assert.match(await table.innerText(),/COMPRA A AJUSTADA QA/);
      assert.doesNotMatch(await table.innerText(),/DESCARTAR QA/);
      const commit=page.waitForResponse(response=>response.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      assert.equal((await commit).status(),201);
      await page.locator('#import-back').click();
      await page.locator('#new-entry').click();
      await review.getByRole('heading',{name:'Novo lançamento',exact:true}).waitFor();
      assert(await review.locator('[name=account_id]').isEnabled());
      await review.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.locator('#show-cards').click();
      await page.locator('#card-select').selectOption(String(cardId));
      await page.locator('#import-card-purchases').click();
      await input.setInputFiles({name:'fatura-qa.csv',mimeType:'text/csv',buffer:Buffer.from(
        'date,title,amount\n2026-10-08,COMPRA EM FATURA QA,22.15\n')});
      await page.locator('#import-preview-button').click();
      await summary.getByRole('heading',{name:'Cartão e fatura'}).waitFor();
      assert.match(await summary.innerText(),/Cartão teste local.*Vencimento/s);
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      const card=page.locator('#purchase-dialog');
      await card.getByRole('heading',{name:'Revisar lançamento importado no cartão'}).waitFor();
      const box=await card.boundingBox();
      assert.ok(Math.abs(box.x+box.width/2-(page.viewportSize().width/2))<2);
      await card.locator('[name=repetition]').selectOption('fixed');
      await card.locator('[name=end_mode]').selectOption('endless');
      assert(await card.locator('[name=count]').isHidden());
      assert(await card.getByText('Valor por ocorrência (R$)',{exact:true}).isVisible());
      const recheck=page.waitForResponse(response=>response.url().endsWith('/imports/preview'));
      await card.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
      const revision=await (await recheck).json();
      assert.match(revision.rows[0].notices.join(),/Recorrência sem término/);
      assert.deepEqual(revision.rows[0].errors,[]);
      await card.waitFor({state:'hidden'});
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      assert.equal(await card.locator('[name=end_mode]').inputValue(),'endless');
      await card.getByRole('button',{name:'Cancelar',exact:true}).click();
      const cardCommit=page.waitForResponse(response=>response.url().endsWith('/imports/commit'));
      await page.locator('#import-commit-button').click();
      const cardResult=await cardCommit;
      const receipt=await cardResult.json();
      assert.equal(cardResult.status(),201,JSON.stringify(receipt));
      assert.equal(receipt.records[0].record_type,'card_fixed_series');
      const future=await page.evaluate(async id=>{
        const result=await api(`/api/workspaces/${workspace}/card-statement/${id}?month=2026-11`);
        return result;
      },cardId);
      assert.match(JSON.stringify(future),/COMPRA EM FATURA QA/);
      assert.match(JSON.stringify(future),/Previsto/);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: resumo muda de conta para cartão e a revisão usa os formulários compartilhados com tiques preservados.');
      return;
    }
    if(process.argv.includes('--card-member-picker')){
      const seed=await page.evaluate(async ({cardId,bankId})=>{
        const path='/api/workspaces/'+workspace+'/';
        const post=(route,body)=>api(path+route,{...body,request_key:crypto.randomUUID()});
        const member=async (name,kind,active,id=cardId,holder_id=null)=>(await post('card-member-save',
          {card_id:id,name,kind,active,holder_id,expected_revision:0})).member_id;
        const main=await member('Pessoa Exemplo - 0007','main',true);
        const virtual=await member('Pessoa Exemplo - 7421','virtual',true,cardId,main);
        await member('Portador inativo QA','dependent',false);
        const other={name:'Outro cartão QA',limit:'1000',initial_balance:'0',opening_due:'',
          payment_account_id:bankId,closing_day:10,due_day:20,closing_policy:'next'};
        const cardQuote=await post('card-preview',other);
        const otherCard=(await post('cards',{...other,expected_signature:cardQuote.signature})).card_id;
        await member('Somente no outro cartão QA','dependent',true,otherCard);
        const data={card_id:cardId,member_id:main,purchased:'2026-05-04',realize:false,amount:'15.00'};
        const purchase={...data,description:'Compra para editar QA',installments:1,invoice_month:'2026-05'};
        const quote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:quote.signature});
        const fixed={...data,description:'Série fixa para editar QA',frequency:'month',interval:1};
        const fixedQuote=await post('card-fixed-preview',fixed);
        await post('card-fixed',{...fixed,expected_signature:fixedQuote.signature});
        return {main,virtual,otherCard};
      },{cardId,bankId});
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      const cards=page.locator('#card-select');
      if(await cards.inputValue()!==String(cardId))await cards.selectOption(String(cardId));
      if(process.argv.includes('--profile-virtual-holder')){
        await page.locator('#invoice-options > summary').click();
        await page.locator('#edit-card-profile').click();
        const profile=page.locator('#card-profile-dialog');
        await profile.getByRole('button',{name:'Editar portador Pessoa Exemplo - 7421',exact:true}).click();
        const editor=profile.locator('#card-profile-member-editor');
        assert.equal(await editor.locator('[name=holder_id]').inputValue(),String(seed.main));
        await editor.locator('[name=name]').fill('Virtual revisado QA');
        await editor.getByRole('button',{name:'Salvar portador',exact:true}).click();
        await editor.waitFor({state:'hidden'});
        const saved=await page.evaluate(async ({cardId,id})=>
          (await api(`/api/workspaces/${workspace}/card-members/${cardId}`)).find(row=>row.id===id),
          {cardId,id:seed.virtual});
        assert.equal(saved.name,'Virtual revisado QA');
        assert.equal(saved.holder_id,seed.main);
        assert.deepEqual(errors,[]);
        console.log('APROVADO: editar o nome do cartão virtual no cadastro preserva o titular vinculado.');
        return;
      }
      await page.locator('#card-invoice-month').evaluate(input=>{
        input.value='2026-05';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const purchase=page.locator('#purchase-dialog'),picker=page.locator('#card-members-dialog');
      const plus=purchase.getByRole('button',{name:'Escolher ou gerenciar portadores'});
      const chosen=purchase.locator('#purchase-holder');
      const useVirtual=picker.getByRole('button',{name:'Usar Pessoa Exemplo - 7421',exact:true});
      async function openPicker(field) {
        const {gap,center}=await plus.evaluate((button,id)=>{
          const b=button.getBoundingClientRect(),f=document.getElementById(id).getBoundingClientRect();
          return {gap:b.left-f.right,center:Math.abs(b.top+b.height/2-f.top-f.height/2)};
        },field);
        assert(gap>=5&&center<=2,JSON.stringify({gap,center}));
        await plus.click();
        await useVirtual.waitFor();
        assert.equal(await picker.getByRole('button',{name:'Usar Portador inativo QA',exact:true}).count(),0);
        assert.equal(await picker.getByRole('button',{name:'Usar Somente no outro cartão QA',exact:true}).count(),0);
        const boxes=await useVirtual.evaluate(button=>{
          const use=button.getBoundingClientRect(),edit=button.nextElementSibling.getBoundingClientRect();
          const name=button.closest('li').firstElementChild.getBoundingClientRect();
          return [use.left-name.right,edit.left-use.right];
        });
        assert(boxes[0]>=8&&boxes[1]>=4,JSON.stringify(boxes));
      }
      await page.locator('#new-card-purchase').click();
      await purchase.locator('[name=description]').fill('Rascunho preservado QA');
      await openPicker('purchase-holder');
      await useVirtual.press('Enter');
      assert.equal(await chosen.inputValue(),String(seed.virtual));
      assert(await plus.evaluate(button=>document.activeElement===button));
      assert.equal(await purchase.locator('[name=description]').inputValue(),'Rascunho preservado QA');
      await purchase.getByRole('button',{name:'Cancelar',exact:true}).click();
      for(const description of ['Compra para editar QA','Série fixa para editar QA']){
        await page.getByRole('button',{name:'Editar compra pela descrição '+description,exact:true}).click();
        await openPicker('purchase-holder');
        if(description.startsWith('Compra')){
          await picker.getByRole('button',{name:'Editar portador Pessoa Exemplo - 0007',exact:true}).click();
          await picker.locator('[name=name]').fill('Pessoa Revisada - 0007');
          await picker.getByRole('button',{name:'Salvar portador',exact:true}).click();
          await picker.waitFor({state:'hidden'});
          assert.equal(await chosen.inputValue(),String(seed.main));
          assert.equal(await chosen.locator('option:checked').textContent(),'Pessoa Revisada - 0007');
        }else{
          await useVirtual.click();
          assert.equal(await chosen.inputValue(),String(seed.virtual));
        }
        assert.equal(await purchase.locator('[name=description]').inputValue(),description);
        await purchase.getByRole('button',{name:'Cancelar',exact:true}).click();
      }
      await page.locator('#import-card-purchases').click();
      await page.locator('#import-file').setInputFiles({name:'portador-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('Data;Estabelecimento;Portador;Valor;Parcela\n12/05/2026;Compra importada QA;SEM CADASTRO;25,00;-\n')});
      await page.locator('#import-preview-button').click();
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      const holder=purchase.locator('#correction-cartao');
      assert.equal(await holder.inputValue(),'SEM CADASTRO');
      await openPicker('correction-cartao');
      await picker.getByRole('button',{name:'Novo portador',exact:true}).click();
      const longName='Portador recém cadastrado QA com nome comprido para testar o alinhamento';
      await picker.locator('[name=name]').fill(longName);
      await picker.getByRole('button',{name:'Salvar portador',exact:true}).click();
      await picker.waitFor({state:'hidden'});
      assert.equal(await holder.inputValue(),longName);
      assert.equal(await purchase.locator('[name=description]').inputValue(),'Compra importada QA');
      const [review]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
        purchase.getByRole('button',{name:'Aplicar e conferir',exact:true}).click()]);
      assert.equal(review.status(),200);
      const result=await review.json();
      assert.deepEqual(result.rows[0].errors,[]);
      assert.equal(result.rows[0].raw.portador,longName);
      assert.equal(await cards.inputValue(),String(cardId));
      const memberships=await page.evaluate(async ({cardId,otherCard})=>Promise.all(
        [cardId,otherCard].map(id=>api(`/api/workspaces/${workspace}/card-members/${id}`))),{cardId,otherCard:seed.otherCard});
      const newMember=memberships[0].find(member=>member.name===longName&&member.active);
      assert(newMember);
      assert(!memberships[1].some(member=>member.name===longName));
      await purchase.waitFor({state:'hidden'});
      await page.locator('#import-preview input[data-line="2"]').check();
      const [commit]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/commit')),
        page.getByRole('button',{name:'Importar selecionados',exact:true}).click()]);
      const receipt=await commit.json();
      assert.equal(commit.status(),201,JSON.stringify(receipt));
      const recorded=await page.evaluate(id=>api(`/api/workspaces/${workspace}/card-purchase/${id}`),
        receipt.records[0].purchase_id);
      assert(recorded?.member_id===newMember.id,JSON.stringify({recorded,receipt}));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: quatro formulários com escolha, edição e inclusão no cartão correto, sem descartar o rascunho.');
      return;
    }
    if(process.argv.includes('--entry-suggest-history')){
      let reads=0;
      page.on('request',request=>{if(new URL(request.url()).pathname.endsWith('/import-history'))reads++;});
      await page.evaluate(async()=>{await loadLists(true);await refresh();});
      const ledger=page.locator('#entry-dialog'), card=page.locator('#purchase-dialog');
      await page.locator('#new-entry').click();
      await ledger.locator('[name=amount]').fill('82,39');
      const ledgerDescription=ledger.locator('[name=description]');
      await ledgerDescription.fill('CENTRAL MERCADO 7350');
      const ledgerChoices=ledger.getByRole('group',{name:'Sugestões do histórico'});
      const classification=ledgerChoices.getByRole('button',{name:'Alimentação QA / Mercado QA · Central QA'});
      await classification.waitFor();
      assert.doesNotMatch(await ledgerChoices.textContent(),/Contato do cartão QA/);
      await ledger.locator('[name=kind]').selectOption('transfer');
      assert(await ledgerChoices.isHidden());
      await ledger.locator('[name=kind]').selectOption('expense');
      await classification.press('Enter');
      assert.equal(await ledger.locator('#entry-form-category-search').inputValue(),'Alimentação QA / Mercado QA');
      assert.equal(await ledger.locator('#entry-form-contact-search').inputValue(),'Central QA');
      assert.equal(await ledger.locator('[name=amount]').inputValue(),'82,39');
      assert.equal(reads,1);
      await ledger.getByRole('button',{name:'Cancelar',exact:true}).click();

      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      const cards=page.locator('#card-select');
      if(await cards.inputValue()!==String(cardId))await cards.selectOption(String(cardId));
      await page.locator('#new-card-purchase').click();
      await card.locator('#purchase-form-contact-search').fill('Contato informado QA');
      const cardDescription=card.locator('[name=description]');
      await cardDescription.fill('CENTRAL MERCADO 7350');
      const cardChoices=card.getByRole('group',{name:'Sugestões do histórico'});
      const match=cardChoices.getByRole('button',{name:/Mercado do cartão QA · Contato do cartão QA/});
      await match.waitFor();
      assert.doesNotMatch(await cardChoices.textContent(),/Central QA|Contato de outro cartão QA/);
      await cardDescription.fill('CENTRAL MERCADO 7350 OUTUBRO');
      await match.click();
      assert.equal(await card.locator('#purchase-form-category-search').inputValue(),'Compras no cartão QA / Mercado do cartão QA');
      assert.equal(await card.locator('#purchase-form-contact-search').inputValue(),'Contato informado QA');
      assert.equal(reads,2);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: os formulários sugerem a classificação do próprio módulo e cartão, preservam texto e valor e consultam uma vez por formulário.');
      return;
    }
    if(process.argv.includes('--card-registration-late-preview')){
      await page.evaluate(()=>loadLists(true));
      await page.locator('#show-cards').click();
      await page.locator('#new-card').click();
      const dialog=page.locator('#card-dialog'), form=dialog.locator('#card-form');
      const name=form.locator('[name=name]'), limit=form.locator('[name=limit]');
      await name.fill('Cartão de teste do limite atual QA');
      await limit.fill('1.000,00');
      await form.locator('[name=initial_balance]').fill('0,00');
      await form.locator('[name=closing_day]').fill('10');
      await form.locator('[name=due_day]').fill('20');
      let notify,release;
      const started=new Promise(ok=>{notify=ok;});
      const held=new Promise(ok=>{release=ok;});
      await page.route('**/card-preview',async route=>{notify();await held;await route.continue();},{times:1});
      const [first]=await Promise.all([page.waitForRequest(r=>r.url().endsWith('/card-preview')),
        form.getByRole('button',{name:'Conferir prévia'}).click()]);
      const late=page.waitForResponse(r=>r.request()===first);
      void late.catch(()=>{});
      try{
        await started;
        await limit.fill('2.500,00');
        await form.getByRole('button',{name:'Conferir prévia'}).click();
        await form.getByRole('button',{name:'Confirmar cartão'}).waitFor();
        assert.match(await form.locator('#card-preview-message').textContent(),/2\.500,00/);
      }finally{release();}
      assert.equal((await late).status(),200);
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
      assert.match(await form.locator('#card-preview-message').textContent(),/2\.500,00/);
      const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/cards')&&r.request().method()==='POST'),
        form.getByRole('button',{name:'Confirmar cartão'}).click()]);
      assert.equal(saved.status(),201,await saved.text());
      assert.equal(saved.request().postDataJSON().limit,'2500.00');
      await dialog.waitFor({state:'hidden'});
      assert.deepEqual(errors,[]);
      console.log('APROVADO: cadastro de cartão mantém o limite atual quando uma prévia anterior chega atrasada.');
      return;
    }
    if(process.argv.includes('--reload-filters')){
      await page.evaluate(async({bankId,cardId})=>{
        const post=(name,body)=>api(`/api/workspaces/${workspace}/${name}`,{request_key:crypto.randomUUID(),...body});
        for(const [day,title] of [['2026-03-04','Papelaria QA'],['2026-03-06','Mercado QA']]){
          await post('movements',{account_id:bankId,description:title,amount:'10.30',kind:'expense',day});
          const input={card_id:cardId,description:title,amount:'11.50',purchased:day,installments:1,realize:true};
          const quote=await post('card-purchase-preview',input);
          await post('card-purchases',{...input,expected_signature:quote.signature});
        }
      },{bankId,cardId});
      const setMonth=id=>page.locator(id).evaluate(field=>{
        field.value='2026-03';field.dispatchEvent(new Event('change',{bubbles:true}));
      });
      await setMonth('#month');
      const ledger=page.locator('#entries');
      await ledger.getByText('Papelaria QA',{exact:true}).waitFor();
      await ledger.getByRole('button',{name:/^Filtrar por Descrição$/i}).click();
      const ledgerQuery=ledger.getByRole('searchbox',{name:/^Filtrar por Descrição$/i});
      const ledgerResponse=()=>page.waitForResponse(r=>{
        const url=new URL(r.url());
        return url.pathname.endsWith('/statement/2026-03')&&url.searchParams.get('description')==='Mercado';
      });
      const filteredLedger=ledgerResponse();
      await ledgerQuery.fill('Mercado');
      assert.equal((await filteredLedger).status(),200);
      const resumedLedger=ledgerResponse();
      await page.reload();
      assert.equal((await resumedLedger).status(),200);
      assert.equal(await ledgerQuery.inputValue(),'Mercado');
      await ledger.getByText('Mercado QA',{exact:true}).waitFor();
      assert.equal(await ledger.getByText('Papelaria QA',{exact:true}).count(),0);

      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#card-select').disabled);
      if(await page.locator('#card-select').inputValue()!==String(cardId))await page.locator('#card-select').selectOption(String(cardId));
      await setMonth('#card-invoice-month');
      const card=page.locator('#card-statement');
      await card.getByText('Papelaria QA',{exact:true}).waitFor();
      await page.locator('#invoice-search-open').click();
      await page.locator('#card-statement-search').fill('Mercado');
      await page.locator('#invoice-search-dialog').getByRole('button',{name:'Ver lançamentos'}).click();
      await card.getByRole('button',{name:/^Filtrar por Data da operação$/i}).click();
      const day=card.getByRole('searchbox',{name:/^Filtrar por Data da operação$/i});
      const cardResponse=()=>page.waitForResponse(r=>{
        const url=new URL(r.url());
        return url.pathname.includes('/card-statement/')&&url.searchParams.get('q')==='Mercado'&&url.searchParams.get('day_query')==='06/03/2026';
      });
      const filteredCard=cardResponse();
      await day.fill('06/03/2026');
      assert.equal((await filteredCard).status(),200);
      const resumedCard=cardResponse();
      await page.reload();
      assert.equal((await resumedCard).status(),200);
      assert.equal(await day.inputValue(),'06/03/2026');
      assert.equal(await page.locator('#card-statement-search').inputValue(),'Mercado');
      await card.getByText('Mercado QA',{exact:true}).waitFor();
      assert.equal(await card.getByText('Papelaria QA',{exact:true}).count(),0);
      await page.locator('#logout').click();
      await page.locator('#access').waitFor();
      assert.equal(await page.evaluate(()=>sessionStorage.getItem(financeLocationKey)),null);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: F5 mantém filtros do Extrato e da fatura e sair limpa o estado da sessão local.');
      return;
    }
    if(process.argv.includes('--closure-code-reopen')){
      await page.route('**/api/beta/profile',async route=>{
        const response=await route.fetch();
        await route.fulfill({response,json:{...await response.json(),closure_available:true}});
      });
      const profile=page.locator('#profile-dialog'),closure=page.locator('#closure-dialog');
      const open=()=>page.evaluate(()=>openProfile());
      const requestCode=async()=>{
        await profile.getByText('Encerrar minha conta',{exact:true}).click();
        await profile.getByRole('button',{name:'Enviar código de encerramento',exact:true}).click();
      };
      let reached,release,number=0;
      const started=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/api/beta/closure-code',async route=>{
        if(++number===1){reached();await held;}
        await route.fulfill({status:200,json:{result:'Código fictício QA'}}).catch(()=>{});
      });
      try{
        await open();
        await requestCode();
        await started;
        await profile.getByRole('button',{name:'Fechar meu cadastro',exact:true}).click();
        await open();
        const stale=page.waitForResponse(r=>r.url().endsWith('/closure-code'));
        release();
        await stale;
        await page.waitForLoadState('networkidle');
        assert(await profile.isVisible());
        assert(await closure.isHidden());
        await requestCode();
        await closure.waitFor();
        assert.deepEqual(errors,[]);
      }finally{release();}
      console.log('APROVADO: somente o pedido da abertura atual permite continuar o encerramento.');
      return;
    }
    if(process.argv.includes('--header-profile-name')){
      const label=page.locator('#header-profile-name');
      await label.waitFor();
      assert.equal(await label.textContent(),user.split('@')[0]);
      await page.locator('#menu-open').click();
      await page.locator('#main-menu').getByRole('link',{name:'Meu cadastro',exact:true}).press('Enter');
      const dialog=page.locator('#profile-dialog');
      await dialog.locator('#profile-details > summary').click();
      const fullName='Alexandra de Oliveira Nascimento e Albuquerque QA';
      await dialog.locator('[name=name]').fill(fullName);
      await dialog.getByRole('button',{name:'Salvar cadastro',exact:true}).click();
      await dialog.getByText(/^Cadastro salvo/).waitFor();
      await dialog.getByRole('button',{name:'Fechar meu cadastro'}).click();
      assert.equal(await label.textContent(),fullName);
      assert.equal(await label.getAttribute('title'),fullName);
      const bounds=await label.evaluate(node=>{
        const help=node.previousElementSibling.getBoundingClientRect(), exit=node.nextElementSibling.getBoundingClientRect();
        const label=node.getBoundingClientRect();
        return {help:help.right,begin:label.left,end:label.right,exit:exit.left,width:label.width,
          viewport:innerWidth,document:document.documentElement.scrollWidth};
      });
      assert(bounds.help<bounds.begin&&bounds.end<bounds.exit&&bounds.width>0,JSON.stringify(bounds));
      assert.equal(bounds.viewport,bounds.document);
      await page.reload();
      await label.waitFor();
      assert.equal(await label.textContent(),fullName);
      await page.locator('#logout').click();
      await page.locator('#access').waitFor();
      assert(await label.isHidden());
      assert.equal(await label.textContent(),'');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: nome entre Ajuda e Sair, apelido opcional, nome longo, recarga e limpeza ao sair.');
      return;
    }
    if(process.argv.includes('--profile-load-latest')){
      const dialog=page.locator('#profile-dialog'), name=dialog.locator('[name=name]');
      let notify,release;
      const started=new Promise(ok=>{notify=ok;});
      const held=new Promise(ok=>{release=ok;});
      await page.route('**/api/beta/profile',async route=>{notify();await held;await route.continue();},{times:1});
      const first=page.evaluate(()=>openProfile());
      try{
        await started;
        await page.evaluate(()=>openProfile());
        await dialog.waitFor();
        await dialog.locator('#profile-details > summary').click();
        await name.fill('Nome digitado em outra abertura QA');
      }finally{release();}
      await first;
      assert.equal(await name.inputValue(),'Nome digitado em outra abertura QA');
      assert(await name.isVisible());
      await page.evaluate(()=>openProfile());
      assert.equal(await name.inputValue(),'Nome digitado em outra abertura QA');
      let committed,sendResult;
      const saved=new Promise(resolve=>{committed=resolve;});
      const dispatch=new Promise(resolve=>{sendResult=resolve;});
      await page.route('**/api/beta/profile-save',async route=>{
        const response=await route.fetch();
        committed(response.status());
        await dispatch;
        await route.fulfill({response});
      },{times:1});
      try{
        await dialog.getByRole('button',{name:'Salvar cadastro',exact:true}).click();
        assert.equal(await saved,200);
        await dialog.getByRole('button',{name:'Fechar meu cadastro'}).click();
        await page.evaluate(()=>openProfile());
        await dialog.locator('#profile-details > summary').click();
        assert.equal(await name.inputValue(),'Nome digitado em outra abertura QA');
        await name.fill('Rascunho novo preservado QA');
        const late=page.waitForResponse(response=>response.url().endsWith('/profile-save'));
        sendResult();
        assert.equal((await late).status(),200);
        await page.waitForFunction(()=>!document.querySelector('#profile-details-form [name=name]').disabled);
        assert.equal(await name.inputValue(),'Rascunho novo preservado QA');
        assert.equal(await dialog.locator('#profile-details-result').textContent(),'');
        await dialog.getByRole('button',{name:'Salvar cadastro',exact:true}).click();
        await dialog.getByText(/^Cadastro salvo/).waitFor();
        await dialog.getByRole('button',{name:'Salvar cadastro',exact:true}).click();
        await dialog.getByText('Nenhuma alteração foi feita.',{exact:true}).waitFor();
      }finally{sendResult();}
      const email=dialog.locator('#profile-email-form');
      let sending,sendEmailResponse;
      const requested=new Promise(resolve=>{sending=resolve;});
      const delayed=new Promise(resolve=>{sendEmailResponse=resolve;});
      await page.route('**/api/beta/email-code',async route=>{
        sending();
        await delayed;
        await route.fulfill({status:200,json:{result:'Resultado da abertura anterior QA'}});
      },{times:1});
      try{
        if(!await dialog.locator('#profile-email-details').evaluate(node=>node.open))
          await dialog.locator('#profile-email-details > summary').click();
        await email.locator('[name=email]').fill('primeiro@example.invalid');
        await email.locator('[name=password]').fill(password);
        await email.getByRole('button',{name:'Enviar código',exact:true}).click();
        await requested;
        await dialog.getByRole('button',{name:'Fechar meu cadastro'}).click();
        await page.evaluate(()=>openProfile());
        if(!await dialog.locator('#profile-email-details').evaluate(node=>node.open))
          await dialog.locator('#profile-email-details > summary').click();
        const address=email.locator('[name=email]');
        await address.fill('rascunho@example.invalid');
        await email.locator('[name=password]').fill(password);
        const late=page.waitForResponse(response=>response.url().endsWith('/email-code'));
        sendEmailResponse();
        assert.equal((await late).status(),200);
        await page.waitForLoadState('networkidle');
        assert.equal(await address.inputValue(),'rascunho@example.invalid');
        assert.equal((await email.locator('[name=password]').inputValue())===password,true);
        assert.equal(await dialog.getByText('Resultado da abertura anterior QA',{exact:true}).count(),0);
      }finally{sendEmailResponse();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: Meu cadastro preserva o nome digitado após consulta ou gravação atrasadas de uma abertura anterior.');
      return;
    }
    if(process.argv.includes('--factor-status-close')){
      await page.evaluate(()=>{
        const original=window.fetch,marker=byId('profile-dialog').dataset;
        let first=true;
        window.fetch=(input,options)=>{
          if(first&&String(input)==='/api/beta/factor-status'){
            first=false;marker.factorQuery='pending';
            return new Promise((resolve,reject)=>{
              options.signal?.addEventListener('abort',()=>{
                marker.factorQuery='aborted';reject(options.signal.reason);
              },{once:true});
            });
          }
          return original(input,options);
        };
      });
      const dialog=page.locator('#profile-dialog');
      await page.evaluate(()=>openProfile());
      await page.waitForFunction(()=>byId('profile-dialog').dataset.factorQuery==='pending');
      await dialog.getByRole('button',{name:'Fechar meu cadastro'}).click();
      await page.waitForFunction(()=>byId('profile-dialog').dataset.factorQuery==='aborted');
      assert.equal(await dialog.locator('#profile-trusted-devices').textContent(),'');
      assert.equal(await dialog.locator('#profile-factor-status').textContent(),'');
      await page.evaluate(()=>openProfile());
      await dialog.locator('#profile-factor-status').getByText(/Autenticação adicional desativada/).waitFor({state:'attached'});
      const close=dialog.getByRole('button',{name:'Fechar meu cadastro'});
      await close.click();
      await page.route('**/api/beta/factor-status',route=>route.fulfill({status:200,json:{
        method:'totp',backup_codes_remaining:3,email_available:false,
        trusted_devices:[{id:'qa-device',created:1780000000,expires:1798500000}],
      }}));
      let reached,release;
      const started=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/api/beta/factor-trust-revoke',async route=>{
        reached();await held;
        await route.fulfill({status:503,json:{error:'Revogação anterior QA'}}).catch(()=>{});
      },{times:1});
      const openTrust=async()=>{
        await page.evaluate(()=>openProfile());
        const trusted=dialog.locator('#profile-trusted-devices');
        await trusted.locator('li').waitFor({state:'attached'});
        await trusted.evaluate(list=>{
          for(let parent=list.parentElement;parent;parent=parent.parentElement)if(parent instanceof HTMLDetailsElement)parent.open=true;
        });
      };
      try{
        await openTrust();
        const revoke=dialog.getByRole('button',{name:'Revogar todos'});
        await revoke.click();await started;
        await close.click();
        await openTrust();
        assert(await revoke.isEnabled());
        const stale=page.waitForResponse(response=>response.url().endsWith('/factor-trust-revoke'));
        release();await stale;await page.waitForLoadState('networkidle');
        assert.equal(await dialog.getByText(/Revogação anterior QA/).count(),0);
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: fechar Meu cadastro cancela a leitura de segurança e a revogação anterior não altera a nova abertura.');
      return;
    }
    if(process.argv.includes('--factor-dialog-reopen')){
      const dialog=page.locator('#profile-dialog');
      const credentials=dialog.locator('#profile-factor-start [name=password]');
      const proof=dialog.locator('#profile-factor-proof');
      const secret=dialog.locator('#profile-factor-secret');
      const open=async()=>{
        await page.evaluate(()=>openProfile());
        const security=dialog.locator('details:has(> #profile-factor-status)');
        if(!await security.evaluate(node=>node.open))await security.locator(':scope > summary').click();
        await dialog.getByText('Autenticação adicional desativada. A ativação é opcional.',{exact:true}).waitFor();
      };
      let received,release;
      const started=new Promise(resolve=>{received=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await open();
      await page.route('**/api/beta/factor-setup',async route=>{
        const response=await route.fetch();
        received(response.status());
        await held;
        await route.fulfill({response});
      },{times:1});
      try{
        await credentials.fill(password);
        await dialog.getByRole('button',{name:'Configurar método',exact:true}).click();
        assert.equal(await started,200);
        await dialog.getByRole('button',{name:'Fechar meu cadastro'}).click();
        await open();
        assert.equal(await credentials.inputValue(),'');
        await credentials.fill(password);
        const late=page.waitForResponse(response=>response.url().endsWith('/factor-setup'));
        release();
        assert.equal((await late).status(),200);
        await page.waitForLoadState('networkidle');
        assert.equal((await credentials.inputValue())===password,true);
        assert.equal(await proof.isHidden(),true);
        assert.equal(Boolean(await secret.inputValue()),false);
        await dialog.getByRole('button',{name:'Configurar método',exact:true}).click();
        await dialog.getByText(/Aguarde 30 segundos/).waitFor();
        assert.equal(await proof.isHidden(),true);
        await dialog.getByRole('button',{name:'Fechar meu cadastro'}).click();
        await page.waitForFunction(()=>!document.getElementById('profile-factor-secret').value);
        assert.equal(await page.evaluate(async()=>!(await api('/api/beta/factor-status',{})).method),true);
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a chave de 2FA aparece somente na abertura que solicitou a configuração.');
      return;
    }
    if(process.argv.includes('--delete-reconciled-ledger')){
      const entry=await page.evaluate(async bankId=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const saved=await post('movements',{account_id:bankId,description:'Mercado conciliado QA',amount:'50.00',
          kind:'expense',day:'2026-05-09'});
        const read=await api(`/api/workspaces/${workspace}/statement/2026-05`);
        const row=read.rows.find(item=>item.entry_id===saved.id);
        await post('ledger-bulk-conference',{items:[{id:saved.id,revision:row.revision}],reconciled:true,day:'2026-05-10'});
        await loadLists(true);
        return saved.id;
      },bankId);
      await page.locator('#month').evaluate(input=>{
        input.value='2026-05';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const table=page.locator('#entries'),row=table.locator('tbody tr').filter({hasText:'Mercado conciliado QA'});
      await row.waitFor();
      assert.equal(await row.locator('.entry-state').textContent(),'Conciliado');
      assert.equal(await row.getByRole('button',{name:'Editar Mercado conciliado QA',exact:true}).count(),0);
      const remove=async()=>{
        if(process.argv.includes('--mobile'))await row.locator('.mobile-row-actions > summary').click();
        await row.getByRole('button',{name:'Excluir Mercado conciliado QA',exact:true}).click();
      };
      let sent=0;
      page.on('request',r=>{if(r.url().endsWith('/delete-entry'))sent++;});
      const dialog=page.locator('#delete-entry-dialog');
      await remove();
      await dialog.getByRole('heading',{name:'Você realmente quer excluir?'}).waitFor();
      assert.equal(await dialog.locator('input:not([type=hidden]),textarea,select').count(),0);
      await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
      assert(await row.isVisible());assert.equal(sent,0);
      await remove();
      const committed=page.waitForResponse(r=>r.url().endsWith('/delete-entry'));
      await dialog.getByRole('button',{name:'Confirmar',exact:true}).click();
      const response=await committed;
      assert.equal(response.status(),200,await response.text());
      const payload=response.request().postDataJSON();
      assert.equal(payload.confirm_reconciled,true);assert.equal(payload.entry_id,entry);
      assert(!Object.hasOwn(payload,'reason'));
      await row.waitFor({state:'detached'});
      const statement=await page.evaluate(()=>api(`/api/workspaces/${workspace}/statement/2026-05`));
      assert.equal(statement.summary.final,50000);
      const trash=page.locator('#deleted-dialog');
      let requested,release;
      const started=new Promise(resolve=>{requested=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/deleted',async route=>{
        requested();
        await held;
        await route.fulfill({status:200,json:{rows:[],truncated:false}});
      },{times:1});
      const older=page.evaluate(()=>openMenuDestination('deleted'));
      try{
        await started;
        await trash.evaluate(dialog=>dialog.close());
        await trash.waitFor({state:'hidden'});
        await page.evaluate(()=>openMenuDestination('deleted'));
        const restore=trash.getByRole('button',{name:'Restaurar Mercado conciliado QA',exact:true});
        await restore.waitFor();
        release();
        await older;
        assert(await restore.isVisible());
        await restore.click();
        await dialog.getByRole('button',{name:'Restaurar',exact:true}).click();
        await dialog.waitFor({state:'hidden'});
      }finally{release();}
      await row.waitFor();assert.equal(await row.locator('.entry-state').textContent(),'Confirmado');
      assert.equal(await trash.locator('#deleted-results li').count(),0);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: cesto no Extrato exclui conciliado com uma confirmação sem motivo, preserva Cancelar e restaura como Confirmado.');
      return;
    }
    if(process.argv.includes('--ledger-contact-column')){
      await page.evaluate(async bankId=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const client=await post('contacts',{name:'Clínica Boa Vista QA'});
        await post('movements',{account_id:bankId,description:'Consulta de maio QA',amount:'28.00',kind:'expense',
          contact_id:client.id,day:'2026-05-09'});
        await post('planned',{account_id:bankId,description:'Consulta prevista QA',amount:'30.00',kind:'expense',
          contact_id:client.id,expected_day:'2026-05-14'});
        await post('movements',{account_id:bankId,description:'Tarifa de maio QA',amount:'6.00',kind:'expense',day:'2026-05-08'});
        await loadLists(true);
        await api(`/api/workspaces/${workspace}/statement/2026-05`);
      },bankId);
      await page.locator('#month').evaluate(input=>{
        input.value='2026-05';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const table=page.locator('#entries'),item=table.locator('tbody tr').filter({hasText:'Consulta de maio QA'});
      const empty=table.locator('tbody tr').filter({hasText:'Tarifa de maio QA'});
      const contact=item.locator('td.entry-contact'),fallback=item.locator('.entry-contact-meta');
      await item.waitFor();
      assert.equal(await contact.textContent(),'Clínica Boa Vista QA');
      assert.equal(await empty.locator('td.entry-contact').textContent(),'—');
      if(process.argv.includes('--mobile')){
        assert(await contact.isHidden()&&await fallback.isVisible());
        assert.equal(await fallback.textContent(),'Clínica Boa Vista QA');
      }else{
        assert(await contact.isVisible()&&await fallback.isHidden());
        const headings=await table.evaluate(el=>['.entry-category','.entry-contact','.entry-account'].map(sel=>
          el.querySelector('thead '+sel).getBoundingClientRect().left));
        assert(headings[0]<headings[1]&&headings[1]<headings[2],headings);
        const gear=page.locator('#ledger-view').getByRole('button',{name:'Configurar colunas',exact:true});
        const preferences=page.getByRole('dialog',{name:'Colunas da página'});
        const check=preferences.getByRole('checkbox',{name:'Contato',exact:true});
        await gear.click();await check.uncheck();
        await preferences.getByRole('button',{name:'Cancelar',exact:true}).click();
        assert(await contact.isVisible()&&await fallback.isHidden());
        await gear.click();await check.uncheck();
        await preferences.getByRole('button',{name:'Aplicar',exact:true}).click();
        assert(await contact.isHidden()&&await fallback.isVisible());
        await page.reload();await item.waitFor();
        assert(await contact.isHidden()&&await fallback.isVisible());
        await gear.click();await check.check();
        await preferences.getByRole('button',{name:'Aplicar',exact:true}).click();
        assert(await contact.isVisible()&&await fallback.isHidden());
        await table.getByRole('button',{name:'Filtrar por Contato',exact:true}).click();
        const filtered=page.waitForResponse(r=>new URL(r.url()).searchParams.get('column_contact')==='clinica boa');
        await table.getByRole('searchbox',{name:'Filtrar por Contato',exact:true}).fill('clinica boa');
        const response=await filtered;
        assert.equal(response.status(),200,await response.text());
        const result=await response.json();
        assert(result.rows.every(row=>row.description.startsWith('Consulta')));
        assert(result.rows.some(row=>row.description==='Consulta prevista QA'));
        await empty.waitFor({state:'hidden'});
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: Contato no Extrato, linha sem vínculo, ocultação, retorno sob a descrição e filtro por nome.');
      return;
    }
    if(process.argv.includes('--card-consultation-menu')){
      const otherCard=await page.evaluate(async ({cardId,bankId})=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const card={name:'Segundo cartão QA',limit:'1000',initial_balance:'0',opening_due:'',
          payment_account_id:bankId,closing_day:10,due_day:20,closing_policy:'next'};
        const registered=await post('card-preview',card);
        const other=(await post('cards',{...card,expected_signature:registered.signature})).card_id;
        for(const [description,month,target] of [['Compra de maio QA','2026-05',cardId],['Compra de junho QA','2026-06',cardId],
          ['Compra do segundo cartão QA','2026-05',other]]){
          const purchase={card_id:target,description,amount:'50.00',purchased:month+'-05',invoice_month:month,installments:1,realize:true};
          const quote=await post('card-purchase-preview',purchase);
          await post('card-purchases',{...purchase,expected_signature:quote.signature});
        }
        const payment={card_id:cardId,source_id:bankId,invoice_due:'2026-05-20',day:'2026-05-18',amount:'15.00'};
        const quote=await post('card-payment-preview',payment);
        await post('card-payments',{...payment,expected_signature:quote.signature});
        await loadLists(true);
        return other;
      },{cardId,bankId});
      await page.locator('#show-cards').click();
      const card=page.locator('#card-select'),month=page.locator('#card-invoice-month');
      const chosen=page.locator('#cards-title');
      const nav=page.getByRole('navigation',{name:'Consultas do cartão'});
      const menu=panel=>nav.locator(`button[aria-controls=${panel}]`);
      const setMonth=value=>month.evaluate((input,value)=>{
        input.value=value;input.dispatchEvent(new Event('change',{bubbles:true}));
      },value);
      const open=async (panel,title)=>{
        await menu(panel).press('Enter');
        assert.equal(await menu(panel).getAttribute('aria-current'),'true');
        assert.equal(await chosen.textContent(),title);
        assert.equal(await page.evaluate(()=>document.activeElement.id),'cards-title');
        const visible=await menu(panel).evaluate(button=>{
          const panel=document.getElementById(button.getAttribute('aria-controls'));
          return !panel.hidden&&panel.closest('.ledger')&&document.getElementById('card-consultations').closest('aside')!==null;
        });
        assert.equal(visible,true);
      };
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      if(await card.inputValue()!==String(cardId))await card.selectOption(String(cardId));
      await setMonth('2026-05');
      const statement=page.locator('#card-statement');
      await statement.locator('tbody tr').filter({hasText:'Compra de maio QA'}).waitFor();
      await open('card-purchase-history','Histórico de compras — todos os meses');
      const purchases=page.locator('#card-purchases');
      await purchases.locator('tbody tr').filter({hasText:'Compra de maio QA'}).waitFor();
      assert(await purchases.locator('tbody tr').filter({hasText:'Compra de junho QA'}).isVisible());
      assert(await purchases.getByRole('button',{name:'Clonar compra Compra de maio QA',exact:true}).isVisible());
      assert(await statement.isHidden());
      let acceptOldPurchase, releaseOldPurchase;
      const oldPurchaseReached=new Promise(resolve=>{acceptOldPurchase=resolve;});
      const oldPurchaseGate=new Promise(resolve=>{releaseOldPurchase=resolve;});
      await page.route(/\/card-purchase\/\d+$/,async route=>{
        const response=await route.fetch();
        acceptOldPurchase();
        await oldPurchaseGate;
        await route.fulfill({response});
      },{times:1});
      const editMay=purchases.getByRole('button',{name:'Editar compra Compra de maio QA',exact:true});
      await editMay.click();
      await oldPurchaseReached;
      try{
        await open('card-invoice-history','Histórico de faturas e pagamentos');
        await open('card-purchase-history','Histórico de compras — todos os meses');
      }finally{releaseOldPurchase();}
      await page.waitForFunction(()=>[...byId('card-purchases').querySelectorAll('button')]
        .find(button=>button.getAttribute('aria-label')==='Editar compra Compra de maio QA')?.disabled===false);
      const purchaseDialog=page.locator('#purchase-dialog');
      assert(!(await purchaseDialog.isVisible()),'A edição pendente pertence à consulta anterior.');
      await editMay.click();
      await purchaseDialog.waitFor();
      assert.equal(await page.locator('#purchase-form [name=description]').inputValue(),'Compra de maio QA');
      await page.keyboard.press('Escape');
      await purchaseDialog.waitFor({state:'hidden'});
      await open('card-invoice-history','Histórico de faturas e pagamentos');
      const invoices=page.locator('#card-invoices');
      assert(await invoices.getByText('20/05/2026',{exact:true}).isVisible());
      assert(await invoices.getByText('20/06/2026',{exact:true}).isVisible());
      assert(await invoices.getByRole('button',{name:'Registrar pagamento da fatura · 20/06/2026'}).isVisible());
      await open('card-payment-history','Pagamentos da fatura');
      const payments=page.locator('#card-payment-table');
      await payments.getByText('20/05/2026',{exact:true}).waitFor();
      await payments.getByRole('button',{name:'Filtrar por Fatura',exact:true}).click();
      const paymentFilter=payments.getByRole('searchbox',{name:'Filtrar por Fatura',exact:true});
      await page.evaluate(()=>{
        const original=window.fetch,marker=byId('card-payment-table').dataset;
        window.fetch=(input,options)=>{
          const url=new URL(input,location.href);
          if(url.pathname.includes('/card-payments/')&&url.searchParams.get('invoice_query')==='04/2026'){
            marker.oldPaymentQuery='pending';
            return new Promise((resolve,reject)=>{
              options.signal?.addEventListener('abort',()=>{
                marker.oldPaymentQuery='aborted';reject(options.signal.reason);
              },{once:true});
            });
          }
          return original(input,options);
        };
      });
      await paymentFilter.fill('04/2026');
      await page.waitForFunction(()=>byId('card-payment-table').dataset.oldPaymentQuery==='pending');
      await paymentFilter.fill('06/2026');
      assert.equal(await payments.getAttribute('data-old-payment-query'),'aborted');
      await page.locator('#card-payment-message').getByText(/Nenhum pagamento corresponde/).waitFor();
      assert(await paymentFilter.isVisible());
      await paymentFilter.fill('05/2026');
      await payments.getByText('20/05/2026',{exact:true}).waitFor();
      await paymentFilter.fill('20052026');
      await payments.getByText('20/05/2026',{exact:true}).waitFor();
      await payments.getByRole('button',{name:'Filtrar por Valor',exact:true}).click();
      const paymentAmount=payments.getByRole('searchbox',{name:'Filtrar por Valor',exact:true});
      await paymentAmount.fill('+R$ 15,00');
      await payments.getByText('20/05/2026',{exact:true}).waitFor();
      await paymentAmount.fill('-R$ 15,00');
      await page.locator('#card-payment-message').getByText(/Nenhum pagamento corresponde/).waitFor();
      await paymentAmount.fill('');
      await payments.getByText('20/05/2026',{exact:true}).waitFor();
      await paymentFilter.fill('');
      await payments.getByText('20/05/2026',{exact:true}).waitFor();
      await payments.getByRole('button',{name:'Cancelar pagamento registrado'}).click();
      const confirmCancel=page.locator('#payment-cancel-dialog');
      await confirmCancel.waitFor();
      await page.keyboard.press('Escape');
      await confirmCancel.waitFor({state:'hidden'});
      assert(await payments.getByText('20/05/2026',{exact:true}).isVisible());
      assert.equal(await month.inputValue(),'2026-05');
      let releaseInvoices;
      const invoicesHeld=new Promise(resolve=>{releaseInvoices=resolve;});
      await page.route('**/card-invoices/'+otherCard,async route=>{
        await invoicesHeld;
        await route.continue();
      },{times:1});
      try{
        await card.selectOption(String(otherCard));
        await page.locator('#card-payment-message').getByText('Nenhum pagamento registrado.',{exact:true}).waitFor({timeout:4000});
      }finally{releaseInvoices();}
      assert.equal(await month.inputValue(),'2026-05');
      assert.equal(await card.inputValue(),String(otherCard));
      await open('card-statement-panel','Lançamentos do cartão');
      await statement.locator('tbody tr').filter({hasText:'Compra do segundo cartão QA'}).waitFor();
      assert(await page.locator('#invoice-filter-open').isVisible());
      await card.selectOption(String(cardId));
      await setMonth('2026-06');
      await statement.locator('tbody tr').filter({hasText:'Compra de junho QA'}).waitFor();
      assert.equal(await month.inputValue(),'2026-06');
      await open('card-purchase-history','Histórico de compras — todos os meses');
      await purchases.getByRole('button',{name:'Filtrar por Descrição',exact:true}).click();
      const purchaseFilter=purchases.getByRole('searchbox',{name:'Filtrar por Descrição',exact:true});
      await purchaseFilter.fill('Compra de junho QA');
      await purchases.locator('tbody tr').filter({hasText:'Compra de junho QA'}).waitFor();
      assert.equal(await purchases.locator('tbody tr').filter({hasText:'Compra de maio QA'}).count(),0);
      await open('card-payment-history','Pagamentos da fatura');
      await payments.getByText('20/05/2026',{exact:true}).waitFor();
      if(!await paymentFilter.isVisible())await payments.getByRole('button',{name:'Filtrar por Fatura',exact:true}).click();
      await paymentFilter.fill('05/2026');
      await payments.getByText('20/05/2026',{exact:true}).waitFor();
      await page.reload();
      await payments.getByText('20/05/2026',{exact:true}).waitFor();
      assert.equal(await paymentFilter.inputValue(),'05/2026');
      assert(await paymentFilter.isVisible());
      assert.equal(await menu('card-payment-history').getAttribute('aria-current'),'true');
      assert.equal(await card.inputValue(),String(cardId));
      assert.equal(await month.inputValue(),'2026-06');
      assert(await page.locator('#access').isHidden());
      assert(await page.locator('#card-statement-panel').isHidden());
      await open('card-purchase-history','Histórico de compras — todos os meses');
      await purchases.locator('tbody tr').filter({hasText:'Compra de junho QA'}).waitFor();
      assert.equal(await purchases.locator('tbody tr').filter({hasText:'Compra de maio QA'}).count(),0);
      assert.equal(await purchaseFilter.inputValue(),'Compra de junho QA');
      console.log('APROVADO: F5 restaura a consulta interna, o cartão e o mês depois de retomar uma sessão válida.');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: as quatro consultas de Cartões ocupam o painel principal, com teclado, cartão, mês e ações preservados.');
      return;
    }
    if(process.argv.includes('--card-total-preview-reopen')){
      await page.locator('#show-cards').click();
      const add=page.locator('#new-card-purchase');
      const form=page.locator('#purchase-form'),dialog=page.locator('#purchase-dialog');
      const allocations=form.locator('#purchase-allocations li');
      const field=name=>form.locator(`[name=${name}]`);
      async function prepare(description,value){
        await add.click();
        await field('description').fill(description);
        await field('amount').fill(value);
        await field('repetition').selectOption('installment');
        await field('installments').fill('3');
        assert.equal(await field('amount_mode').inputValue(),'total');
      }
      let reached,release;
      const waiting=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-purchase-preview',async route=>{
        const description=route.request().postDataJSON().description;
        if(description==='Primeiro total QA'){reached();await held;}
        await route.continue();
      });
      const previewFor=description=>page.waitForResponse(r=>r.url().endsWith('/card-purchase-preview')&&r.request().postDataJSON().description===description);
      await prepare('Primeiro total QA','90,00');
      const first=previewFor('Primeiro total QA');
      await form.locator('.primary').click();
      await waiting;
      await page.keyboard.press('Escape');
      await dialog.waitFor({state:'hidden'});
      try{
        await prepare('Total atual QA','100,00');
        const actual=previewFor('Total atual QA');
        await form.locator('.primary').click();
        const result=await actual;
        assert.equal(result.status(),200,await result.text());
        assert.deepEqual((await result.json()).allocations.map(row=>row.cents),[3334,3333,3333]);
        await allocations.first().waitFor();
        assert.match(await allocations.first().textContent(),/33,34/);
      }finally{release();}
      assert.equal((await first).status(),200);
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
      assert.match(await allocations.first().textContent(),/33,34/);
      const commit=page.waitForResponse(r=>r.url().endsWith('/card-purchases')&&r.request().method()==='POST');
      await form.locator('.primary').click();
      const persisted=await commit;
      assert.equal(persisted.status(),201,await persisted.text());
      assert.equal(persisted.request().postDataJSON().description,'Total atual QA');
      assert.equal(persisted.request().postDataJSON().amount,'100.00');
      await dialog.waitFor({state:'hidden'});
      assert.deepEqual(errors,[]);
      console.log('APROVADO: ao reabrir, o formulário aceita apenas a prévia do total atual e distribui os centavos corretamente.');
      return;
    }
    if(process.argv.includes('--card-unit-amount-bounds')){
      await page.locator('#show-cards').click();
      await page.locator('#new-card-purchase').click();
      const form=page.locator('#purchase-form');
      const field=name=>form.locator(`[name=${name}]`);
      const submit=form.locator('button.primary');
      const requests=[];
      page.on('request',r=>{if(r.url().endsWith('/card-purchase-preview'))requests.push(r.postDataJSON());});
      await field('description').fill('Valor unitário QA');
      await field('repetition').selectOption('installment');
      await field('amount_mode').selectOption('installment');
      await field('installments').fill('1');
      await field('amount').fill('50,00');
      await submit.click();
      await form.locator('.form-error').waitFor();
      assert.match(await form.locator('.form-error').textContent(),/Informe pelo menos duas parcelas para usar o valor de cada parcela/);
      assert.equal(requests.length,0);
      await field('amount').fill('500.000.000,00');
      await field('installments').fill('2');
      await submit.click();
      await form.locator('.form-error').waitFor();
      assert.match(await form.locator('.form-error').textContent(),/Valor total da compra fora do limite permitido/);
      assert.equal(requests.length,0);
      await field('amount').fill('24,91');
      await field('installments').fill('3');
      const preview=page.waitForResponse(r=>r.url().endsWith('/card-purchase-preview'));
      await submit.click();
      const response=await preview;
      assert.equal(response.status(),200,await response.text());
      assert.equal(requests[0].amount,'74.73');
      assert.deepEqual((await response.json()).allocations.map(row=>row.cents),[2491,2491,2491]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: valor por parcela verifica quantidade e limite financeiro antes da requisição e mantém centavos exatos.');
      return;
    }
    if(process.argv.includes('--card-category-keeps-typed-name')){
      await page.locator('#show-cards').click();
      await page.locator('#new-card-purchase').click();
      const form=page.locator('#purchase-form'),catalog=page.locator('#category-dialog');
      const search=form.locator('#purchase-form-category-search'),name=catalog.locator('[name=name]');
      const description='Compra em análise QA',category='Material artesanal QA';
      await form.locator('[name=description]').fill(description);
      await search.fill(category);
      await form.locator('#purchase-add-category').click();
      assert.equal(await name.inputValue(),category);
      assert.equal(await catalog.locator('[name=subcategory_name]').inputValue(),'');
      await page.keyboard.press('Escape');
      assert.equal(await search.inputValue(),category);
      await form.getByRole('button',{name:'Adicionar categoria',exact:true}).click();
      assert.equal(await name.inputValue(),category);
      const created=page.waitForResponse(r=>r.url().endsWith('/category-tree')&&r.request().method()==='POST');
      await catalog.getByRole('button',{name:'Salvar categoria',exact:true}).click();
      const reply=await created;
      assert.equal(reply.status(),201,await reply.text());
      const record=await reply.json();
      await catalog.waitFor({state:'hidden'});
      assert.equal(await form.locator('[name=category_id]').inputValue(),String(record.id));
      assert.equal(await search.inputValue(),category);
      assert.equal(await form.locator('[name=description]').inputValue(),description);
      const rows=await page.evaluate(()=>api(`/api/workspaces/${workspace}/categories`));
      assert.deepEqual(rows.filter(row=>row.name===category).map(row=>[row.id,row.parent_id,row.kind]),[[record.id,null,'expense']]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: adicionar uma categoria principal à compra reaproveita o nome digitado e preserva o rascunho.');
      return;
    }
    if(process.argv.includes('--card-delete-confirmation')){
      const month='2026-05',due='2026-05-20';
      await page.evaluate(async ({cardId,bankId,month,due})=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const purchases=[];
        for(const [description,installments] of [['Compra parcelada QA',2],['Compra selecionada QA',1],['Compra que fica QA',1]]){
          const purchase={card_id:cardId,purchased:'2026-05-04',description,amount:'26.00',invoice_month:month,installments,realize:true};
          const quote=await post('card-purchase-preview',purchase);
          purchases.push((await post('card-purchases',{...purchase,expected_signature:quote.signature})).purchase_id);
        }
        const credit={purchase_id:purchases[0],invoice_due:due,day:'2026-05-06',amount:'2.00',reason:'Estorno de teste QA'};
        const refund=await post('card-refund-preview',credit);
        await post('card-refunds',{...credit,expected_signature:refund.signature});
        const payment={card_id:cardId,source_id:bankId,invoice_due:due,day:'2026-05-18',amount:'5.00'};
        const quote=await post('card-payment-preview',payment);
        await post('card-payments',{...payment,expected_signature:quote.signature});
      },{cardId,bankId,month,due});
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      await page.locator('#card-invoice-month').evaluate((input,value)=>{
        input.value=value;input.dispatchEvent(new Event('change',{bubbles:true}));
      },month);
      const table=page.locator('#card-statement'),dialog=page.locator('#card-delete-dialog');
      const cancel=dialog.getByRole('button',{name:'Cancelar',exact:true});
      const confirm=dialog.getByRole('button',{name:'Confirmar',exact:true});
      const remove=async name=>{
        if(process.argv.includes('--mobile')){
          const row=table.locator('tr[data-invoice-row]').filter({has:page.getByText(name,{exact:true})});
          await row.locator('.mobile-row-actions > summary').click();
        }
        await table.getByRole('button',{name:'Excluir compra '+name,exact:true}).click();
      };
      const check=name=>table.getByRole('checkbox',{name:'Selecionar '+name,exact:true});
      const statement=month=>page.evaluate(({cardId,month})=>api(`/api/workspaces/${workspace}/card-statement/${cardId}?month=${month}`),{cardId,month});
      let commits=0;
      page.on('request',req=>{if(req.url().endsWith('/card-bulk-delete'))commits++;});
      let reached,release;
      const started=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-bulk-delete-preview',async route=>{
        const result=await route.fetch();reached(result.ok());await held;
        await route.fulfill({response:result}).catch(()=>{});
      },{times:1});
      try{
        await remove('Compra selecionada QA');
        assert(await started);
        await page.locator('#logout').click();
        await page.locator('#alias').fill(user);await page.locator('#password').fill(password);
        await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}await page.locator('#logout').waitFor();
        await page.locator('#show-cards').click();
        await page.waitForFunction(()=>!byId('new-card-purchase').disabled);
        await page.locator('#card-invoice-month').evaluate((input,value)=>{
          input.value=value;input.dispatchEvent(new Event('change',{bubbles:true}));
        },month);
        await remove('Compra parcelada QA');
        await dialog.waitFor();
        const stale=page.waitForResponse(r=>r.url().endsWith('/card-bulk-delete-preview'));
        release();await stale;await page.waitForLoadState('networkidle');
        assert.match(await dialog.locator('li').textContent(),/Compra parcelada QA/);
      }finally{release();}
      await dialog.getByRole('heading',{name:'Você realmente quer excluir?',exact:true}).waitFor();
      assert.equal(await dialog.locator('input,textarea').count(),0);
      assert(await dialog.locator('#card-delete-note').isHidden());
      assert.match(await dialog.locator('li').textContent(),/2 parcelas/);
      await cancel.click();
      await dialog.waitFor({state:'hidden'});
      assert.equal(commits,0);

      await check('Compra parcelada QA').check();
      await check('Compra selecionada QA').check();
      const bulk=page.getByRole('button',{name:'Excluir selecionados',exact:true});
      await bulk.click();
      await dialog.waitFor();
      assert(await dialog.locator('#card-delete-note').isVisible());
      assert.equal(await dialog.locator('li').count(),2);
      await page.route('**/card-bulk-delete',route=>{
        const sent=route.request().postDataJSON();
        return route.continue({postData:JSON.stringify({...sent,expected_signature:'0'.repeat(64)})});
      },{times:1});
      const forbidden=page.waitForResponse(r=>r.url().endsWith('/card-bulk-delete'));
      await confirm.click();
      assert.equal((await forbidden).status(),400);
      assert.equal((await statement(month)).rows.filter(row=>row.kind==='purchase').length,3);
      await cancel.click();
      await bulk.click();
      await dialog.waitFor();
      const command=page.waitForResponse(r=>r.url().endsWith('/card-bulk-delete'));
      await confirm.click();
      const reply=await command;
      assert.equal(reply.status(),201,await reply.text());
      assert.equal((await reply.json()).count,2);
      await dialog.waitFor({state:'hidden'});
      const remaining=await statement(month);
      assert.deepEqual(remaining.rows.filter(row=>row.kind==='purchase').map(row=>row.description),['Compra que fica QA']);
      assert.equal(remaining.rows.filter(row=>row.kind==='credit').length,0);
      assert.equal(remaining.summary.paid_cents,500);
      assert.equal((await statement('2026-06')).rows.filter(row=>row.kind==='purchase').length,0);
      await page.locator('#card-consultations [aria-controls="card-purchase-history"]').click();
      await page.locator('#card-purchases').getByRole('button',{name:'Excluir compra Compra que fica QA',exact:true}).click();
      await dialog.waitFor();
      const single=page.waitForResponse(r=>r.url().endsWith('/card-bulk-delete'));
      await confirm.click();
      const last=await single;
      assert.equal(last.status(),201,await last.text());
      assert.equal((await last.json()).count,1);
      assert.equal((await statement(month)).summary.paid_cents,500);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: confirmação simples e exclusão de compras em lote preservam pagamento, removem parcelas e créditos e respeitam Cancelar.');
      return;
    }
    if(process.argv.includes('--card-export-dialog-resets')){
      await page.evaluate(()=>loadLists(true));
      const modal=page.locator('#export-dialog'),model=modal.locator('#export-layout'),scope=modal.locator('#export-scope');
      const requests=[];
      page.on('request',req=>{if(/\/card-export\/|\/(?:excel|export)\//.test(req.url()))requests.push(req.url());});
      await page.locator('#export-statement').click();
      await model.selectOption('detail');
      await page.keyboard.press('Escape');
      await modal.waitFor({state:'hidden'});
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#export-card-purchases').disabled);
      await page.locator('#card-invoice-month').evaluate(input=>{
        input.value='2026-05';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      await page.locator('#export-card-purchases').click();
      assert.equal(await model.inputValue(),'spreadsheet');
      assert(await scope.isVisible());
      assert.equal(await scope.inputValue(),'month');
      assert.match(await scope.locator('option:checked').textContent(),/Maio 2026/);
      await scope.selectOption('all');
      await model.selectOption('detail');
      assert(await scope.isHidden());
      await page.keyboard.press('Escape');
      await page.locator('#export-card-purchases').click();
      assert.equal(await model.inputValue(),'spreadsheet');
      assert.equal(await scope.inputValue(),'month');
      assert(await modal.locator('#export-download').isHidden());
      assert.deepEqual(requests,[]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: exportar compras reabre com a fatura selecionada, sem baixar dados nem herdar o relatório completo.');
      return;
    }
    if(process.argv.includes('--account-type-migration-reopen')){
      const [first,second]=await page.evaluate(async()=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{...data,request_key:crypto.randomUUID()});
        const items=[];
        for(const name of ['Tipo anterior QA','Tipo atual QA']){
          const type=await post('account-types',{name});
          const account=await post('accounts',{name:'Conta '+name,account_type:type.id,initial_day:'2026-01-01',amount:'21.15'});
          items.push({...type,account:account.id});
        }
        await loadLists(true);
        return items;
      });
      const dialog=page.locator('#account-type-migration-dialog');
      const target=dialog.locator('select'),button=dialog.locator('.primary');
      const open=type=>page.evaluate(item=>openAccountTypeMigration(item),type);
      let reached,release;
      const started=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/account-type-migrate-preview',async route=>{
        const response=await route.fetch();
        reached(response.status());
        await held;
        await route.fulfill({response}).catch(()=>{});
      },{times:1});
      try{
        await open(first);
        await target.selectOption('checking');
        await button.click();
        assert.equal(await started,200);
        await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
        await open(second);
        await target.selectOption('checking');
        await button.click();
        await dialog.getByText(/O tipo “Tipo atual QA” será excluído/).waitFor();
        release();
        const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/account-type-migrate')),button.click()]);
        assert.equal(saved.status(),201,await saved.text());
        await dialog.waitFor({state:'hidden'});
        const accounts=await page.evaluate(()=>api('/api/workspaces/'+workspace+'/accounts'));
        assert.equal(accounts.find(account=>account.id===first.account).account_type,first.id);
        assert.equal(accounts.find(account=>account.id===second.account).account_type,'checking');
      } finally {release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a migração reaberta usa só o tipo e a prévia atuais.');
      return;
    }
    if(process.argv.includes('--account-post-archived-type')){
      const typeId=await page.evaluate(async()=>{
        const type=await api('/api/workspaces/'+workspace+'/account-types',
          {name:'Tipo arquivado durante gravação QA',request_key:crypto.randomUUID()});
        await loadLists(true);
        return type.id;
      });
      await page.locator('#new-account').click();
      const account=page.locator('#account-form'),type=account.locator('[name=account_type]');
      await type.selectOption(typeId);
      await account.locator('[name=name]').fill('Conta nova após trocar o tipo QA');
      await page.evaluate(type_id=>api('/api/workspaces/'+workspace+'/account-type-archive',
        {type_id,archived:true,request_key:crypto.randomUUID()}),typeId);
      const submit=account.getByRole('button',{name:'Salvar conta',exact:true});
      const [rejected]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/accounts')),submit.click()]);
      assert.equal((await rejected.json()).field,'account_type');
      await page.locator('#draft-conflict-message').getByText(/Tipo arquivado durante gravação QA.*deixou de estar disponível/).waitFor();
      await page.locator('#draft-conflict-close').click();
      await page.waitForFunction(()=>document.activeElement?.name==='account_type');
      assert.equal(await account.locator('[name=name]').inputValue(),'Conta nova após trocar o tipo QA');
      await type.selectOption('checking');
      const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/accounts')),submit.click()]);
      assert.equal(saved.status(),201,await saved.text());
      await page.locator('#accounts li').filter({hasText:'Conta nova após trocar o tipo QA'}).waitFor({state:'attached'});
      assert.deepEqual(errors,[]);
      console.log('APROVADO: servidor identifica o tipo arquivado antes que o formulário atualize o catálogo.');
      return;
    }
    if(process.argv.includes('--ledger-accounts-during-catalog-failure')){
      await page.evaluate(async()=>{
        await loadLists(true);
        await api('/api/workspaces/'+workspace+'/accounts',{request_key:crypto.randomUUID(),
          name:'Conta disponível QA',amount:'0',account_type:'checking',initial_day:'2026-01-01'});
      });
      let arrived,release;
      const started=new Promise(resolve=>{arrived=resolve;});
      const hold=new Promise(resolve=>{release=resolve;});
      await page.route('**/categories',async route=>{
        arrived();
        await hold;
        await route.fulfill({status:503,json:{error:'Categorias indisponíveis QA'}});
      },{times:1});
      const newAccount=page.locator('#accounts li').filter({hasText:'Conta disponível QA'});
      try{
        await page.evaluate(()=>{window.ledgerListQA=loadLists(true).then(()=>null,error=>error.message);});
        await started;
        await newAccount.waitFor({state:'attached',timeout:4000});
      }finally{release();}
      assert.match(await page.evaluate(async()=>await window.ledgerListQA),/Categorias indisponíveis QA/);
      assert.equal(await newAccount.count(),1);
      assert.equal(await page.locator('#filter-category option').filter({hasText:'Serviços QA web'}).count(),1);
      await page.evaluate(()=>loadLists(true));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: as contas são atualizadas enquanto o catálogo falha, sem perder as categorias já carregadas.');
      return;
    }
    if(process.argv.includes('--ledger-catalog-refresh-order')){
      await page.evaluate(()=>loadLists(true));
      const filter=page.locator('#filter-category');
      await page.locator('#toggle-filters').click();
      const chosen=await filter.locator('option').filter({hasText:'Serviços QA web'}).getAttribute('value');
      await filter.selectOption(chosen);
      await page.locator('#new-account').click();
      const accountType=page.locator('#account-form [name=account_type]');
      await accountType.selectOption('investment');
      await page.evaluate(async()=>{
        const originalApi=api;
        const gate=new Promise(resolve=>{window.releaseOldLedgerLists=resolve;});
        const snapshots=[];
        api=(...args)=>{
          const request=originalApi(...args);
          snapshots.push(request);
          return request.then(async response=>{await gate;return response;});
        };
        try{window.oldLedgerLists=loadLists(true);}finally{api=originalApi;}
        await Promise.all(snapshots);
      });
      const bank=page.locator('#accounts li').filter({hasText:'Conta nova QA'});
      try{
        await page.evaluate(async()=>{
          const post=(path,data)=>api('/api/workspaces/'+workspace+'/'+path,{...data,request_key:crypto.randomUUID()});
          await post('accounts',{name:'Conta nova QA',initial_day:'2026-01-01',amount:'0',account_type:'checking'});
          await post('categories',{name:'Categoria nova QA',kind:'expense'});
          await loadLists(true);
        });
        assert.equal(await bank.count(),1);
        assert.equal(await filter.locator('option').filter({hasText:'Categoria nova QA'}).count(),1);
        assert.equal(await accountType.inputValue(),'investment');
        assert.equal(await filter.inputValue(),chosen);
      }finally{await page.evaluate(()=>window.releaseOldLedgerLists());}
      await page.evaluate(async()=>{await window.oldLedgerLists;});
      assert.equal(await bank.count(),1);
      assert.equal(await filter.locator('option').filter({hasText:'Categoria nova QA'}).count(),1);
      assert.equal(await filter.inputValue(),chosen);
      const typeId=await page.evaluate(async()=>{
        const type=await api('/api/workspaces/'+workspace+'/account-types',
          {name:'Tipo em alteração QA',request_key:crypto.randomUUID()});
        await loadLists(true);
        return type.id;
      });
      await accountType.selectOption(typeId);
      const account=page.locator('#account-form');
      const accountName=account.locator('[name=name]');
      await accountName.fill('Rascunho de conta QA');
      await page.evaluate(async type_id=>{
        await api('/api/workspaces/'+workspace+'/account-type-archive',
          {type_id,archived:true,request_key:crypto.randomUUID()});
        await loadLists(true);
      },typeId);
      assert.equal(await accountType.inputValue(),typeId);
      await account.getByRole('button',{name:'Salvar conta',exact:true}).click();
      await page.locator('#draft-conflict-message').getByText(/Tipo em alteração QA.*deixou de estar disponível/).waitFor();
      await page.locator('#draft-conflict-close').click();
      assert.equal(await accountName.inputValue(),'Rascunho de conta QA');
      await page.waitForFunction(()=>document.activeElement?.name==='account_type');
      await accountType.selectOption('checking');
      assert.equal(await accountType.locator('[data-unavailable]').count(),0);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: atualização fora de ordem mantém contas e categorias novas, filtro selecionado e tipo da conta em edição.');
      return;
    }
    if(process.argv.includes('--ledger-save-invalid-response')){
      await page.evaluate(()=>loadLists(true));
      const dialog=page.locator('#entry-dialog');
      const field=name=>dialog.locator('[name="'+name+'"]');
      const save=dialog.getByRole('button',{name:'Salvar lançamento',exact:true});
      await page.locator('#new-entry').click();
      await field('account_id').selectOption(String(bankId));
      await field('status').selectOption('movements');
      await field('description').fill('Resposta inválida QA');
      await field('amount').fill('11,60');
      await field('day').fill('2026-10-11');
      let originalStatus,originalKey;
      await page.route('**/movements',async route=>{
        originalKey=route.request().postDataJSON().request_key;
        originalStatus=(await route.fetch()).status();
        await route.fulfill({status:200,contentType:'text/html',body:'<html>Resposta do proxy QA</html>'});
      },{times:1});
      await save.click();
      await dialog.getByText(/304 - A resposta do TeraKron chegou em formato inválido/).waitFor();
      assert.equal(originalStatus,201);
      assert.equal(await field('description').inputValue(),'Resposta inválida QA');
      const [retried]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/movements')),save.click()]);
      assert.equal(retried.status(),201,await retried.text());
      assert.equal(retried.request().postDataJSON().request_key,originalKey);
      await dialog.waitFor({state:'hidden'});
      const result=await page.evaluate(bank=>api(`/api/workspaces/${workspace}/statement/2026-10?account_id=${bank}`),bankId);
      assert.equal(result.rows.filter(row=>row.description==='Resposta inválida QA').length,1);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: resposta fora do formato mantém o rascunho e a repetição não duplica uma transação já gravada.');
      return;
    }
    if(process.argv.includes('--ledger-save-keeps-new-editor')){
      await page.evaluate(()=>loadLists(true));
      const dialog=page.locator('#entry-dialog');
      const field=name=>dialog.locator('[name="'+name+'"]');
      await page.locator('#new-entry').click();
      await field('account_id').selectOption(String(bankId));
      await field('status').selectOption('movements');
      await field('description').fill('Lançamento anterior QA');
      await field('amount').fill('9,25');
      await field('day').fill('2026-10-11');
      let releaseSave,saveArrived;
      const responseGate=new Promise(resolve=>{releaseSave=resolve;});
      const arrived=new Promise(resolve=>{saveArrived=resolve;});
      const saveUrl='**/movements';
      await page.route(saveUrl,async route=>{
        const response=await route.fetch();
        saveArrived(response.status());
        await responseGate;
        await route.fulfill({response});
      },{times:1});
      let saved;
      await dialog.getByRole('button',{name:'Salvar lançamento',exact:true}).click();
      try{
        assert.equal(await arrived,201);
        await dialog.evaluate(element=>element.close());
        await dialog.waitFor({state:'hidden'});
        await page.locator('#new-entry').click();
        await field('description').fill('Novo rascunho QA');
        saved=page.waitForResponse(response=>response.url().endsWith('/movements')&&response.request().method()==='POST');
      }finally{releaseSave();}
      assert.equal((await saved).status(),201);
      await page.waitForLoadState('networkidle');
      assert.equal(await field('description').inputValue(),'Novo rascunho QA');
      assert.equal(await dialog.isVisible(),true);
      const recorded=await page.evaluate(bank=>api(`/api/workspaces/${workspace}/statement/2026-10?account_id=${bank}`),bankId);
      assert.equal(recorded.rows.filter(row=>row.description==='Lançamento anterior QA').length,1);
      assert.equal(recorded.rows.filter(row=>row.description==='Novo rascunho QA').length,0);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: resposta da gravação anterior preserva o novo formulário e não duplica o lançamento.');
      return;
    }
    if(process.argv.includes('--realize-occurrence-target-month')){
      await page.evaluate(async bank=>{
        await api(`/api/workspaces/${workspace}/recurring`,{request_key:crypto.randomUUID(),account_id:bank,
          kind:'expense',description:'Ocorrência com mudança de mês QA',amount:'22.00',day:'2026-05-07',
          frequency:'month',interval:1,count:2,first_paid:false});
        await loadLists(true);
        byId('filter-account').value=bank;
        byId('month').value='2026-05';
        await refresh();
      },bankId);
      const entry=page.locator('#entries tbody tr').filter({hasText:'Ocorrência com mudança de mês QA'});
      await entry.getByRole('button',{name:'Editar Ocorrência com mudança de mês QA',exact:true}).click();
      const form=page.locator('#entry-form');
      await form.waitFor();
      assert.equal(await form.locator('[name=day]').inputValue(),'2026-05-07');
      await form.locator('[name=status]').selectOption('movements');
      await form.getByRole('button',{name:'Confirmar realização',exact:true}).click();
      const confirm=page.locator('#realization-date-dialog');
      assert.equal(await confirm.locator('#realization-date').inputValue(),'2026-05-07');
      await confirm.locator('.month-br-text').fill('03/06/2026');
      const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/realize-occurrence')),
        confirm.locator('#realization-date-confirm').click()]);
      assert.equal(response.status(),200,await response.text());
      await page.waitForFunction(()=>document.querySelector('#month').value==='2026-06');
      assert.equal(await page.locator('#filter-account').inputValue(),String(bankId));
      await entry.filter({hasText:'03/06/2026'}).waitFor();
      const june=await page.evaluate(bank=>api(`/api/workspaces/${workspace}/statement/2026-06?account_id=${bank}`),bankId);
      const occurrences=june.rows.filter(row=>row.description==='Ocorrência com mudança de mês QA');
      assert.deepEqual(occurrences.map(row=>[row.day,row.state]).sort(),[['2026-06-03','Confirmado'],['2026-06-07','Previsto']]);
      assert.equal(occurrences.find(row=>row.state==='Confirmado').expected_day,'2026-05-07');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: realização recorrente toma a data prevista por padrão, abre o mês efetivo e mantém a próxima previsão.');
      return;
    }
    if(process.argv.includes('--card-recurrence-calendar-boundary')){
      const outcome=await page.evaluate(async cardId=>{
        const member=(await api(`/api/workspaces/${workspace}/card-members/${cardId}`))[0].id;
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const common={card_id:cardId,member_id:member,description:'Regra de calendário QA',
          amount:'15.00',category_id:null,realize:false};
        const rejected=[];
        for(const [route,extra] of [['card-recurring-preview',{count:2}],['card-fixed-preview',{}]]){
          try{
            await post(route,{...common,...extra,purchased:'9999-12-01',frequency:'week',interval:10});
            rejected.push(null);
          }catch(error){rejected.push({status:error.status,field:error.field,message:error.message});}
        }
        const accepted=await post('card-recurring-preview',{...common,purchased:'2026-01-31',
          frequency:'month',interval:1,count:3});
        const current=await api(`/api/workspaces/${workspace}/card-statement/${cardId}?month=2026-03`);
        return {rejected,dates:accepted.rows.map(row=>row.day),current:current.rows};
      },cardId);
      assert.deepEqual(outcome.rejected.map(({status,field})=>[status,field]),[[400,'count'],[400,'interval']]);
      assert(outcome.rejected.every(error=>error.message.includes('ultrapassa o calendário de faturas')));
      assert.deepEqual(outcome.dates,['2026-01-31','2026-02-28','2026-03-31']);
      assert.deepEqual(outcome.current,[]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: série finita ou sem término informa limite de calendário no campo certo e preserva a âncora mensal.');
      return;
    }
    if(process.argv.includes('--card-conference-session-switch')){
      const [first,second]=await page.evaluate(async card_id=>{
        const base='/api/workspaces/'+workspace+'/';
        const post=(route,data)=>api(base+route,{...data,request_key:crypto.randomUUID()});
        const purchases=[];
        for(const description of ['Conferência anterior QA','Conferência atual QA']){
          const input={card_id,description,purchased:'2026-05-04',invoice_month:'2026-05',installments:1,amount:'25.00',realize:true};
          const quote=await post('card-purchase-preview',input);
          const {purchase_id}=await post('card-purchases',{...input,expected_signature:quote.signature});
          purchases.push(await api(base+'card-purchase/'+purchase_id));
        }
        return purchases;
      },cardId);
      const dialog=page.locator('#card-conference-dialog');
      const save=dialog.getByRole('button',{name:'Confirmar conferência',exact:true});
      const open=purchase=>page.evaluate(item=>openCardConference(item),purchase);
      let reached,release;
      const held=new Promise(resolve=>{release=resolve;});
      const entered=new Promise(resolve=>{reached=resolve;});
      await page.route('**/card-conference',async route=>{
        const result=await route.fetch();
        reached(result.ok());
        await held;
        await route.fulfill({response:result}).catch(()=>{});
      },{times:1});
      try{
        await open(first);await save.click();
        assert(await entered);
        await page.evaluate(()=>byId('logout').click());
        await page.locator('#alias').fill(user);await page.locator('#password').fill(password);
        await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}
        await page.locator('#logout').waitFor();
        await open(second);
        const stale=page.waitForResponse(r=>r.url().endsWith('/card-conference'));
        release();await stale;await page.waitForLoadState('networkidle');
        assert(await dialog.isVisible());
        assert.match(await dialog.locator('#card-conference-description').textContent(),/Conferência atual QA/);
        const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-conference')),save.click()]);
        assert(saved.ok(),await saved.text());
        const read=id=>page.evaluate(id=>api('/api/workspaces/'+workspace+'/card-purchase/'+id),id);
        assert.equal((await read(first.id)).entry.state,3);
        assert.equal((await read(second.id)).entry.state,3);
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a resposta anterior não interfere na nova conferência de compra.');
      return;
    }
    if(process.argv.includes('--card-future-selected-month')){
      await page.evaluate(async cardId=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const member=(await api(`/api/workspaces/${workspace}/card-members/${cardId}`))[0].id;
        const setup={card_id:cardId,member_id:member,description:'Compromisso recorrente distante QA',purchased:'2026-05-04',
          frequency:'month',interval:1,realize:false,amount:'15.00',category_id:null};
        const fixed=await post('card-fixed-preview',setup);
        await post('card-fixed',{...setup,expected_signature:fixed.signature});
        const one={card_id:cardId,member_id:member,description:'Compra futura explícita QA',purchased:'2026-11-04',
          invoice_month:'2037-08',installments:1,realize:false,amount:'19.50'};
        const single=await post('card-purchase-preview',one);
        await post('card-purchases',{...one,expected_signature:single.signature});
      },cardId);
      const month='2036-04';
      const requests=[];
      page.on('request',req=>{if(req.url().includes('?after_month='))requests.push(req.url());});
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      await page.locator('#card-invoice-month').evaluate((input,value)=>{
        input.value=value;input.dispatchEvent(new Event('change',{bubbles:true}));
      },month);
      await page.locator('#card-statement').getByText('Compromisso recorrente distante QA',{exact:true}).waitFor();
      assert.equal(requests.length,0);
      const future=page.locator('#card-future-commitments');
      await page.locator('#invoice-options > summary').click();
      let started,release;
      const held=new Promise(resolve=>{release=resolve;});
      const entered=new Promise(resolve=>{started=resolve;});
      await page.route('**/card-invoices/*?after_month=2036-04',async route=>{
        started();
        await held;
        await route.fulfill({status:503,json:{error:'Consulta indisponível QA'}}).catch(()=>{});
      },{times:1});
      try{
        await page.locator('#invoice-show-future').click();
        await entered;
        await future.locator('summary').click();
        assert.equal(await future.getAttribute('open'),null);
        const failed=page.waitForResponse(r=>r.url().includes('after_month=2036-04')&&r.status()===503);
        release();
        await failed;
        await page.waitForLoadState('networkidle');
      }finally{release();}
      const [response]=await Promise.all([page.waitForResponse(r=>r.url().includes('after_month=2036-04')),
        page.locator('#invoice-show-future').click()]);
      const projection=await response.json();
      assert.equal(response.status(),200,JSON.stringify(projection));
      assert.equal(projection.count,13);
      assert.equal(projection.invoices.length,12);
      assert.equal(projection.invoices[0].due,'2036-05-20');
      const first=future.getByRole('button',{name:'Abrir fatura 20/05/2036',exact:true});
      await first.waitFor();
      assert.match(await future.locator('li').first().textContent(),/15,00/);
      await first.click();
      await future.getByRole('button',{name:'Abrir fatura 20/06/2036',exact:true}).waitFor();
      assert.equal(await page.locator('#card-invoice-month').inputValue(),'2036-05');
      assert.equal(requests.length,3);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: compromissos recorrentes seguem a fatura selecionada e mostram as 12 próximas competências sob demanda.');
      return;
    }
    if(process.argv.includes('--budget-suggestion-latest')){
      await page.evaluate(async account_id=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        for(const [name,amount] of [['Média anterior QA','9.00'],['Média atual QA','19.00']]){
          const {id:category_id}=await post('categories',{name,kind:'expense'});
          for(const day of ['2026-07-05','2026-08-05','2026-09-05'])
            await post('movements',{account_id,category_id,description:name,amount,day,kind:'expense'});
        }
      },bankId);
      await page.locator('#show-budget').click();
      await page.locator('#budget-month').evaluate(input=>{
        input.value='2026-10';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const dialog=page.locator('#budget-dialog');
      const edit=name=>page.getByRole('button',{name:'Editar meta de '+name,exact:true}).click();
      const consult=async()=>{
        await dialog.locator('#budget-suggestion > summary').click();
        await dialog.locator('#budget-suggest-load').click({timeout:3000});
      };
      let requested,release;
      const started=new Promise(resolve=>{requested=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/budget-suggestion/**',async route=>{
        const response=await route.fetch();
        requested(response.status());
        await held;
        await route.fulfill({response}).catch(()=>{});
      },{times:1});
      try{
        await edit('Média anterior QA');
        await consult();
        assert.equal(await started,200);
        await page.keyboard.press('Escape');
        await edit('Média atual QA');
        await consult();
        await dialog.locator('#budget-suggest-status').getByText(/Sugestão: R\$\s*19,00/).waitFor();
        release();
        await page.waitForLoadState('networkidle');
        await dialog.locator('#budget-suggest-apply').click();
        assert.equal(await dialog.locator('[name=amount]').inputValue(),'19,00');
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: sugestão de meta cancelada não impede nova consulta nem troca o valor sugerido.');
      return;
    }
    if(process.argv.includes('--budget-scope-preserves-amounts')){
      const parent=await page.evaluate(async()=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const category=await post('categories',{kind:'expense',name:'Meta com exceção QA'});
        for(const [month,scope,amount] of [['2026-01','forward','150.00'],['2026-05','month','300.00']]){
          await post('budget',{month,scope,amount,category_id:category.id});
        }
        return category.id;
      });
      await page.locator('#show-budget').click();
      await page.locator('#budget-month').evaluate(input=>{
        input.value='2026-05';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      await page.getByRole('button',{name:'Editar meta de Meta com exceção QA',exact:true}).click();
      const form=page.locator('#budget-form');
      const amount=form.locator('[name=amount]'),scope=form.locator('[name=scope]');
      assert.equal(await scope.inputValue(),'forward');
      assert.equal(await amount.inputValue(),'150,00');
      await scope.selectOption('month');
      assert.equal(await amount.inputValue(),'300,00');
      await scope.selectOption('forward');
      assert.equal(await amount.inputValue(),'150,00');
      await scope.selectOption('month');
      assert.equal(await amount.inputValue(),'300,00');
      await amount.fill('200,00');
      await scope.selectOption('forward');
      assert.equal(await amount.inputValue(),'200,00');
      await scope.selectOption('month');
      assert.equal(await amount.inputValue(),'200,00');
      await amount.fill('');
      await scope.selectOption('forward');
      assert.equal(await amount.inputValue(),'');
      await amount.fill('200,00');
      let submitted,respond;
      const started=new Promise(resolve=>{submitted=resolve;});
      const held=new Promise(resolve=>{respond=resolve;});
      await page.route('**/budget',async route=>{
        const result=await route.fetch();
        submitted(result.status());
        await held;
        await route.fulfill({response:result});
      },{times:1});
      try{
        await form.locator('.primary').click();
        assert.equal(await started,200);
        await page.locator('#budget-dialog').evaluate(dialog=>dialog.close());
        await page.getByRole('button',{name:'Editar meta de Meta com exceção QA',exact:true}).click();
        await amount.fill('222,00');
        const committed=page.waitForResponse(r=>r.url().endsWith('/budget')&&r.request().method()==='POST');
        respond();
        assert.equal((await committed).status(),200);
        await page.waitForLoadState('networkidle');
        assert.equal(await amount.inputValue(),'222,00');
        assert(await form.isVisible());
        await page.keyboard.press('Escape');
      }finally{respond();}
      const reports=await page.evaluate(async()=>{
        const periods=['2026-04','2026-05','2026-06'];
        return Promise.all(periods.map(month=>api(`/api/workspaces/${workspace}/budget/${month}`)));
      });
      const rows=reports.map(report=>report.rows.find(row=>row.category_id===parent));
      assert.deepEqual(rows.map(row=>row.planned),[15000,30000,20000]);
      assert.deepEqual(rows.map(row=>row.default_planned),[15000,20000,20000]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: alcance padrão ao abrir, rascunho preservado ao alternar, inclusive vazio intencional, e exceção mensal intacta.');
      return;
    }
    if(process.argv.includes('--budget-refresh-after-entry-edit')){
      const category=await page.evaluate(async account_id=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const {id:category_id}=await post('categories',{kind:'expense',name:'Despesa em orçamento QA'});
        await post('movements',{description:'Lançamento no orçamento QA',amount:'12.30',kind:'expense',account_id,category_id,day:'2026-05-08'});
        return category_id;
      },bankId);
      await page.locator('#show-budget').click();
      await page.locator('#budget-month').evaluate(input=>{
        input.value='2026-05';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const branch=page.getByRole('button',{name:'Ver lançamentos deste orçamento de Despesa em orçamento QA',exact:true});
      await page.evaluate(()=>{
        const original=window.fetch;
        window.fetch=(url,options)=>{
          if(!String(url).includes('/budget-details/2026-05'))return original(url,options);
          window.fetch=original;
          window.qaBudgetDetailAborted=false;
          return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
            window.qaBudgetDetailAborted=true;
            reject(options.signal.reason);
          },{once:true}));
        };
      });
      await branch.click();
      await page.waitForFunction(()=>window.qaBudgetDetailAborted===false);
      await branch.click();
      await page.waitForFunction(()=>window.qaBudgetDetailAborted===true);
      await page.evaluate(()=>{
        const original=window.fetch;
        window.fetch=(url,options)=>{
          if(!String(url).includes('/budget-details/2026-05'))return original(url,options);
          window.fetch=original;
          window.qaBudgetMonthAborted=false;
          return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
            window.qaBudgetMonthAborted=true;
            reject(options.signal.reason);
          },{once:true}));
        };
      });
      await branch.click();
      await page.waitForFunction(()=>window.qaBudgetMonthAborted===false);
      const month=page.locator('#budget-month');
      const change=value=>month.evaluate((input,date)=>{
        input.value=date;input.dispatchEvent(new Event('change',{bubbles:true}));
      },value);
      const june=page.waitForResponse(response=>response.url().endsWith('/budget/2026-06'));
      await change('2026-06');
      await page.waitForFunction(()=>window.qaBudgetMonthAborted===true);
      assert.equal((await june).status(),200);
      const may=page.waitForResponse(response=>response.url().endsWith('/budget/2026-05'));
      await change('2026-05');
      assert.equal((await may).status(),200);
      await branch.waitFor();
      if(await branch.getAttribute('aria-expanded')==='false')await branch.click();
      const detail=page.locator('#budget-entries-'+category);
      await detail.getByRole('button',{name:'Editar Lançamento no orçamento QA',exact:true}).click();
      const editor=page.locator('#entry-dialog');
      await editor.waitFor();
      assert.equal(await editor.locator('[name=category_id]').inputValue(),String(category));
      await editor.locator('[name=amount]').fill('28,55');
      const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/edit-entry')),
        editor.getByRole('button',{name:'Salvar lançamento',exact:true}).click()]);
      assert.equal(saved.status(),200,await saved.text());
      const summary=page.locator('#budget-table tr.budget-root').filter({hasText:'Despesa em orçamento QA'});
      await summary.getByText(/28,55/).waitFor({state:'attached'});
      assert.equal(await branch.getAttribute('aria-expanded'),'true');
      await detail.getByText(/28,55/).waitFor();
      assert.equal(await detail.getByText(/12,30/).count(),0);
      await page.reload();
      await detail.getByText(/28,55/).waitFor();
      assert.equal(await branch.getAttribute('aria-expanded'),'true');
      assert.equal(await page.locator('#budget-month').inputValue(),'2026-05');
      const monthly=page.locator('#budget-summary-groups');
      assert.match(await monthly.textContent(),/28,55/);
      await page.evaluate(()=>resetSession());
      assert.equal(await monthly.textContent(),'');
      assert.equal(await page.locator('#budget-message').textContent(),'');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: editar pelo Orçamento atualiza total e lançamento, e F5 mantém o detalhamento do mês.');
      return;
    }
    if(process.argv.includes('--budget-month-conflict')){
      const category=await page.evaluate(async()=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const {id}=await post('categories',{kind:'expense',name:'Conflito meta QA'});
        await post('budget',{month:'2026-01',scope:'forward',amount:'150.00',category_id:id});
        return id;
      });
      await page.locator('#show-budget').click();
      await page.locator('#budget-month').evaluate(input=>{
        input.value='2026-05';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const edit=page.getByRole('button',{name:'Editar meta de Conflito meta QA',exact:true});
      await edit.click();
      const dialog=page.locator('#budget-form');
      const amount=dialog.locator('[name=amount]');
      await dialog.locator('[name=scope]').selectOption('month');
      assert.equal(await amount.inputValue(),'150,00');
      const saveElsewhere=(amount)=>page.evaluate(({category,amount})=>api(`/api/workspaces/${workspace}/budget`,{
        month:'2026-05',scope:'month',amount,category_id:category,request_key:crypto.randomUUID(),
      }),{category,amount});
      const reports=()=>page.evaluate(async category=>{
        const results=await Promise.all(['2026-04','2026-05','2026-06'].map(month=>api(`/api/workspaces/${workspace}/budget/${month}`)));
        return results.map(result=>result.rows.find(row=>row.category_id===category));
      },category);
      await saveElsewhere('230.00');
      const observeSave=()=>page.waitForResponse(r=>r.url().endsWith('/budget')&&r.request().method()==='POST');
      await amount.fill('300,00');
      const rejected=observeSave();
      await dialog.locator('.primary').click();
      const conflict=await rejected;
      assert.equal(conflict.status(),400,await conflict.text());
      assert.match(await conflict.text(),/A meta deste mês mudou/);
      assert.deepEqual((await reports()).map(row=>row.planned),[15000,23000,15000]);
      await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.evaluate(()=>loadBudget());
      await edit.click();
      await dialog.locator('[name=scope]').selectOption('month');
      assert.equal(await amount.inputValue(),'230,00');
      await amount.fill('300,00');
      const accepted=observeSave();
      await dialog.locator('.primary').click();
      const result=await accepted;
      assert.equal(result.status(),200,await result.text());
      const rows=await reports();
      assert.deepEqual(rows.map(row=>row.planned),[15000,30000,15000]);
      assert.deepEqual(rows.map(row=>row.monthly_planned),[null,30000,null]);
      assert.deepEqual(rows.map(row=>row.default_planned),[15000,15000,15000]);
      await edit.click();
      await dialog.locator('[name=scope]').selectOption('forward');
      assert.equal(await amount.inputValue(),'150,00');
      await page.evaluate(category_id=>api(`/api/workspaces/${workspace}/budget`,{
        month:'2026-04',scope:'forward',amount:'240.00',category_id,request_key:crypto.randomUUID(),
      }),category);
      await amount.fill('320,00');
      const staleDefault=observeSave();
      await dialog.locator('.primary').click();
      const defaultConflict=await staleDefault;
      assert.equal(defaultConflict.status(),400);
      assert.match(await defaultConflict.text(),/A meta padrão mudou/);
      assert.equal(await amount.inputValue(),'320,00');
      assert.deepEqual((await reports()).map(row=>row.planned),[24000,30000,24000]);
      await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.evaluate(()=>loadBudget());
      await edit.click();
      await dialog.locator('[name=scope]').selectOption('forward');
      assert.equal(await amount.inputValue(),'240,00');
      await amount.fill('320,00');
      const updatedDefault=observeSave();
      await dialog.locator('.primary').click();
      assert.equal((await updatedDefault).status(),200);
      assert.deepEqual((await reports()).map(row=>row.planned),[24000,30000,32000]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a edição da meta mensal e da meta padrão detecta alteração concorrente e preserva as exceções.');
      return;
    }
    if(process.argv.includes('--invoice-filter-apply')){
      await page.evaluate(async card=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        for(const [description,realize] of [['Compra confirmada QA',true],['Compra prevista QA',false]]){
          const payload={card_id:card,description,amount:'21.50',purchased:'2026-05-03',
            invoice_month:'2026-05',installments:1,realize};
          const quote=await post('card-purchase-preview',payload);
          await post('card-purchases',{...payload,expected_signature:quote.signature});
        }
      },cardId);
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      await page.locator('#card-invoice-month').evaluate(input=>{
        input.value='2026-05';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const table=page.locator('#card-statement');
      const planned=table.getByText('Compra prevista QA',{exact:true});
      const posted=table.getByText('Compra confirmada QA',{exact:true});
      await posted.waitFor();
      await planned.waitFor();
      const requests=[];
      const isInvoice=req=>new URL(req.url()).pathname.endsWith('/card-statement/'+cardId);
      page.on('request',req=>{if(isInvoice(req))requests.push(new URL(req.url()).searchParams);});
      const filter=page.locator('#invoice-filter-dialog');
      const open=()=>page.locator('#invoice-filter-open').click();
      const chosen=filter.locator('#card-statement-state');
      await open();
      await chosen.selectOption('planned');
      await filter.locator('#card-statement-order').selectOption('chronological');
      await filter.locator('#card-statement-flow').selectOption('1');
      await page.keyboard.press('Escape');
      await filter.waitFor({state:'hidden'});
      assert.equal(requests.length,0);
      assert(await posted.isVisible());
      await open();
      assert.equal(await chosen.inputValue(),'');
      assert.equal(await filter.locator('#card-statement-order').inputValue(),'asc');
      assert.equal(await filter.locator('#card-statement-flow').inputValue(),'0');
      await chosen.selectOption('planned');
      await filter.locator('#card-statement-flow').selectOption('1');
      await filter.getByRole('button',{name:'Ver lançamentos',exact:true}).click();
      await posted.waitFor({state:'hidden'});
      await planned.waitFor();
      assert.equal(requests.length,1);
      assert.equal(requests[0].get('state'),'planned');
      assert.equal(requests[0].get('include_planned'),'1');
      await open();
      assert.equal(await chosen.inputValue(),'planned');
      await filter.getByRole('button',{name:'Limpar busca e filtros',exact:true}).click();
      await page.keyboard.press('Escape');
      await posted.waitFor();
      assert.equal(requests.length,2);
      assert.equal(requests[1].get('state'),'');
      assert.equal(requests[1].get('include_planned'),'0');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: filtros de Cartões editáveis, Escape sem alteração, aplicação única e limpeza dos filtros.');
      return;
    }
    if(process.argv.includes('--card-fixed-delete-recheck')){
      const month='2026-05',desc='Recorrência para excluir QA';
      await page.evaluate(async ({cardId,desc})=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const payload={card_id:cardId,description:desc,purchased:'2026-05-04',
          frequency:'month',interval:1,realize:false,amount:'15.00',category_id:null};
        const quote=await post('card-fixed-preview',payload);
        await post('card-fixed',{...payload,expected_signature:quote.signature});
      },{cardId,desc});
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      await page.locator('#card-invoice-month').evaluate((input,value)=>{
        input.value=value;input.dispatchEvent(new Event('change',{bubbles:true}));
      },month);
      const open=page.getByRole('button',{name:'Excluir compra '+desc,exact:true});
      await open.click();
      const dialog=page.locator('#card-delete-dialog');
      const confirm=dialog.getByRole('button',{name:'Confirmar',exact:true});
      await confirm.waitFor();
      assert.equal(await dialog.getByRole('heading').innerText(),'Você tem certeza da exclusão?');
      assert.equal(await dialog.locator('[name=reason]').count(),0);
      const bounds=await dialog.boundingBox(),viewport=page.viewportSize();
      assert(bounds.width<=300&&Math.abs(bounds.x+bounds.width/2-viewport.width/2)<1);
      await dialog.getByRole('button',{name:'Cancelar',exact:true}).click();
      await dialog.waitFor({state:'hidden'});
      await open.click();
      await page.route('**/card-fixed-delete',async route=>{
        const data=route.request().postDataJSON();
        await route.continue({postData:JSON.stringify({...data,expected_signature:'0'.repeat(64)})});
      },{times:1});
      const refused=page.waitForResponse(r=>r.url().endsWith('/card-fixed-delete'));
      await confirm.click();
      assert.equal((await refused).status(),400);
      assert(await dialog.isVisible());
      const restatement=month=>page.evaluate(({cardId,month})=>api(`/api/workspaces/${workspace}/card-statement/${cardId}?month=${month}`),{cardId,month});
      assert.equal((await restatement(month)).rows.length,1);
      const retry=page.waitForResponse(r=>r.url().endsWith('/card-fixed-delete'));
      await confirm.click();
      const success=await retry;
      assert.equal(success.status(),201,await success.text());
      assert.equal((await restatement(month)).rows.length,0);
      assert.equal((await restatement('2026-06')).rows[0].cents,-1500);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: exclusão de ocorrência aceita nova conferência após assinatura recusada e preserva a série.');
      return;
    }
    if(process.argv.includes('--catalog-menu-latest')){
      const menu=page.locator('#main-menu'),open=page.locator('#menu-open');
      const dialog=page.locator('#catalog-dialog');
      let reached,release;
      const started=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/workspaces/*/categories',async route=>{
        const response=await route.fetch();
        reached(response.status());
        await held;
        await route.fulfill({response}).catch(()=>{});
      },{times:1});
      try{
        await open.click();
        await menu.getByRole('link',{name:'Pagadores e recebedores',exact:true}).click();
        assert.equal(await started,200);
        await open.click();
        await menu.getByRole('link',{name:'Categorias e subcategorias',exact:true}).click();
        const title=dialog.getByRole('heading',{name:'Categorias e subcategorias',exact:true});
        await title.waitFor();
        const stale=page.waitForResponse(r=>r.url().endsWith('/categories'));
        release();
        await stale;
        await page.waitForLoadState('networkidle');
        assert(await title.isVisible());
        assert.deepEqual(errors,[]);
      }finally{release();}
      console.log('APROVADO: uma consulta anterior do menu não troca o cadastro aberto.');
      return;
    }
    if(process.argv.includes('--account-card-catalog-close')){
      for(const item of [
        {menu:'Contas',path:'/accounts',catalog:'#account-catalog-dialog',edit:'#account-dialog',
          label:'Editar cadastro da conta Banco teste local'},
        {menu:'Cadastro de cartões',path:'/cards',catalog:'#card-catalog-dialog',edit:'#card-profile-dialog',
          label:'Editar cadastro do cartão Cartão teste local'},
      ]){
        const openMenu=()=>page.locator('#menu-open').click();
        const access=()=>page.getByRole('link',{name:item.menu,exact:true}).click();
        await openMenu();
        await page.evaluate(path=>{
          const fetchList=window.fetch;
          window.qaCatalogAborted=null;
          window.fetch=(url,options)=>{
            if(!String(url).endsWith(path))return fetchList(url,options);
            window.fetch=fetchList;
            window.qaCatalogAborted=false;
            return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
              window.qaCatalogAborted=true;
              reject(options.signal.reason);
            },{once:true}));
          };
        },item.path);
        await access();
        await page.waitForFunction(()=>window.qaCatalogAborted===false);
        await page.keyboard.press('Escape');
        await page.waitForFunction(()=>window.qaCatalogAborted===true);
        await openMenu();
        await access();
        await page.locator(item.catalog).getByRole('button',{name:item.label,exact:true}).click();
        const edit=page.locator(item.edit);
        await edit.waitFor();
        await page.keyboard.press('Escape');
        await edit.waitFor({state:'hidden'});
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: fechar cadastros cancela a leitura e a reabertura mantém os atalhos de edição de conta e cartão.');
      return;
    }
    if(process.argv.includes('--catalog-reopen-current')){
      const menu=page.locator('#main-menu');
      for(const [action,name,endpoint,title,code] of [
        ['accounts','account','accounts','Banco teste local',200],
        ['card-catalog','card','cards','Cartão teste local',503],
      ]){
        const dialog=page.locator('#'+name+'-catalog-dialog');
        const list=page.locator('#'+name+'-catalog-items');
        const open=async()=>{
          await page.locator('#menu-open').click();
          await menu.locator('[data-menu-action="'+action+'"]').click();
          await dialog.waitFor();
        };
        let entered,release;
        const started=new Promise(resolve=>{entered=resolve;});
        const held=new Promise(resolve=>{release=resolve;});
        await page.route('**/'+endpoint,async route=>{
          entered();await held;
          await route.fulfill({status:code,contentType:'application/json',
            body:code===200?'[]':'{"error":"Falha de um cadastro antigo."}'});
        },{times:1});
        try{
          await open();
          await started;
          await page.keyboard.press('Escape');
          await dialog.waitFor({state:'hidden'});
          await open();
          await list.getByText(title,{exact:true}).waitFor();
          const stale=page.waitForResponse(r=>r.url().endsWith('/'+endpoint)&&r.status()===code);
          release();
          await stale;
          await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
          assert(await list.getByText(title,{exact:true}).isVisible());
          assert(await page.locator('#'+name+'-catalog-error').isHidden());
          await page.keyboard.press('Escape');
          await dialog.waitFor({state:'hidden'});
        }finally{release();}
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: Cadastros de contas e cartões mantêm a consulta atual após retorno atrasado do catálogo anterior.');
      return;
    }
    if(process.argv.includes('--import-catalog-binding')){
      const existing=await page.evaluate(async()=>{
        const saved=await api(`/api/workspaces/${workspace}/contacts`,{request_key:crypto.randomUUID(),name:'Contato Existente QA'});
        await loadLists(true);
        return saved.id;
      });
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles({
        name:'classificacao-catalogo-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('data;descricao;tipo;valor;conta;estado;categoria\n'+
          '10/10/2026;Compra com categoria QA;Despesa;18,70;Banco teste local;Realizado;serviços qa web\n'+
          '11/10/2026;Compra revisão concorrente QA;Despesa;25,40;Banco teste local;Realizado;\n'),
      });
      await page.locator('#import-preview-button').click();
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      const reviewer=page.locator('#entry-dialog');
      const category=page.locator('#category-dialog');
      const preview=()=>page.waitForResponse(r=>r.url().endsWith('/imports/preview')&&r.request().method()==='POST');
      const apply=()=>reviewer.getByRole('button',{name:'Aplicar e conferir',exact:true}).click();
      await reviewer.locator('summary').filter({hasText:'Dados complementares'}).click();
      await reviewer.getByRole('button',{name:'Criar subcategoria',exact:true}).click();
      assert.equal(await category.locator('[name=name]').inputValue(),'Serviços QA web');
      await category.locator('[name=subcategory_name]').fill('Manutenção QA');
      await category.getByRole('button',{name:'Salvar categoria',exact:true}).click();
      await category.waitFor({state:'hidden'});
      await page.waitForFunction(()=>document.querySelector('#correction-subcategoria').value==='Manutenção QA');
      let response=preview();
      await apply();
      assert.equal((await (await response).json()).rows[0].classification,'Serviços QA web / Manutenção QA');
      await reviewer.waitFor({state:'hidden'});
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      await reviewer.getByRole('button',{name:'Criar contato',exact:true}).click();
      const contact=page.locator('#import-quick-create');
      await contact.locator('#import-quick-create-name').fill('contato existente qa');
      response=page.waitForResponse(r=>r.url().endsWith('/contacts')&&r.request().method()==='POST');
      await contact.getByRole('button',{name:'Salvar cadastro',exact:true}).click();
      const reuse=await (await response).json();
      assert.equal(reuse.id,existing);
      assert.equal(reuse.matched_existing,true);
      await contact.waitFor({state:'hidden'});
      assert.equal(await reviewer.locator('#correction-pessoa').inputValue(),'Contato Existente QA');
      response=preview();
      await apply();
      assert.equal((await (await response).json()).rows[0].contact,'Contato Existente QA');
      await reviewer.waitFor({state:'hidden'});
      await page.getByRole('button',{name:'Corrigir linha 3',exact:true}).click();
      {
        const create=reviewer.getByRole('button',{name:'Criar contato',exact:true});
        const name=contact.getByLabel('Nome');
        const save=contact.getByRole('button',{name:'Salvar cadastro',exact:true});
        let entered,release;
        const started=new Promise(resolve=>{entered=resolve;});
        const held=new Promise(resolve=>{release=resolve;});
        const delay=async route=>{
          if(route.request().method()!=='POST'||route.request().postDataJSON().name!=='Cadastro anterior QA')return route.continue();
          const saved=await route.fetch();
          entered();await held;await route.fulfill({response:saved}).catch(()=>{});
        };
        await page.route('**/contacts',delay);
        try {
          await create.click();await name.fill('Cadastro anterior QA');await save.click();await started;
          await contact.getByRole('button',{name:'Cancelar',exact:true}).click();await contact.waitFor({state:'hidden'});
          await create.click();await name.fill('Contato da abertura atual QA');
          assert(await save.isEnabled());
          const stale=page.waitForResponse(r=>r.url().endsWith('/contacts')&&r.request().method()==='POST');
          release();assert((await stale).ok());
          await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
          assert(await contact.isVisible());
          assert.equal(await name.inputValue(),'Contato da abertura atual QA');
          await save.click();await contact.waitFor({state:'hidden'});
          assert.equal(await reviewer.locator('#correction-pessoa').inputValue(),'Contato da abertura atual QA');
        } finally {release();await page.unroute('**/contacts',delay);}
      }
      await reviewer.getByRole('button',{name:'Criar categoria',exact:true}).click();
      await category.locator('[name=name]').fill('Cadastro tardio QA');
      let entered,release;
      const refreshing=new Promise(resolve=>{entered=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      const delay=async route=>{
        if(route.request().method()==='GET'){entered();await held;}
        await route.continue();
      };
      await page.route('**/categories',delay);
      try{
        await category.getByRole('button',{name:'Salvar categoria',exact:true}).click();
        await refreshing;
        await category.evaluate(dialog=>dialog.close());
        await category.waitFor({state:'hidden'});
        await reviewer.locator('#import-bank-category-path').fill('Serviços QA web');
        release();
        await page.waitForFunction(()=>classifications.categories.some(item=>item.name==='Cadastro tardio QA'));
        assert.equal(await reviewer.locator('#import-bank-category-path').inputValue(),'Serviços QA web');
        response=preview();
        await apply();
        assert.equal((await (await response).json()).rows[1].classification,'Serviços QA web');
      }finally{release();await page.unrouteAll({behavior:'wait'});}
      await reviewer.waitFor({state:'hidden'});
      await page.getByRole('button',{name:'Corrigir linha 3',exact:true}).click();
      const correction=page.locator('#correction-descricao');
      assert.equal(await correction.inputValue(),'Compra revisão concorrente QA');
      await reviewer.getByRole('button',{name:'Criar contato',exact:true}).click();
      const privateName=contact.locator('#import-quick-create-name');
      await privateName.fill('Nome particular de teste QA');
      await page.evaluate(()=>resetSession());
      assert.equal(await privateName.inputValue(),'');
      assert.equal(await page.locator('#import-summary-data').textContent(),'');
      assert.equal(await page.locator('#import-preview tbody tr').count(),0);
      assert.equal(await page.locator('#correction-descricao').count()?(await correction.inputValue()):'', '');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: importação mantém a categoria principal, reaproveita contato existente e preserva edição após resposta atrasada.');
      return;
    }
    if(process.argv.includes('--ledger-cancel-shadowed-month')){
      await page.evaluate(async account_id=>{
        const post=(description,day)=>api(`/api/workspaces/${workspace}/movements`,{
          request_key:crypto.randomUUID(),account_id,kind:'expense',amount:'10.00',description,day});
        await post('Saída de maio QA','2026-05-04');
        await post('Saída de junho QA','2026-06-04');
        const fetchStatement=window.fetch;
        window.fetch=(url,options)=>{
          if(!String(url).includes('/statement/2026-05'))return fetchStatement(url,options);
          window.fetch=fetchStatement;
          window.qaStatementAborted=false;
          return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
            window.qaStatementAborted=true;
            reject(options.signal.reason);
          },{once:true}));
        };
      },bankId);
      const navigate=month=>page.locator('#month').evaluate((input,value)=>{
        input.value=value;
        input.dispatchEvent(new Event('change',{bubbles:true}));
      },month);
      const table=page.locator('#entries');
      await navigate('2026-05');
      await page.waitForFunction(()=>window.qaStatementAborted===false);
      await navigate('2026-06');
      await page.waitForFunction(()=>window.qaStatementAborted===true);
      await table.getByText('Saída de junho QA',{exact:true}).waitFor();
      assert.equal(await table.getByText('Saída de maio QA',{exact:true}).count(),0);
      assert.match(await page.locator('#statement-opening-date').textContent(),/31\/05\/2026/);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: mudar o mês cancela a consulta substituída do Extrato e apresenta o saldo anterior e o lançamento do mês atual.');
      return;
    }
    if(process.argv.includes('--cashflow-reordered-balance')){
      await page.evaluate(async bank=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{request_key:crypto.randomUUID(),account_id:bank,...data});
        await post('movements',{kind:'expense',description:'Liquidação QA',amount:'15.00',day:'2026-05-07'});
        await post('planned',{kind:'expense',description:'Previsão QA',amount:'22.00',expected_day:'2026-05-07'});
        await loadLists(true);
        byId('filter-account').value=bank;
        byId('month').value='2026-05';
        byId('statement-order').value='asc';
        await refresh();
      },bankId);
      const table=page.locator('#entries'),balance=table.locator('th.entry-balance');
      const posted=table.locator('tbody tr').filter({hasText:'Liquidação QA'}).locator('.entry-balance');
      const pending=table.locator('tbody tr').filter({hasText:'Previsão QA'}).locator('.entry-balance');
      assert.match(await posted.textContent(),/485,00/);
      assert.equal((await pending.textContent()).trim(),'—');
      await page.locator('button.column-settings:visible').first().click();
      const dialog=page.locator('dialog.column-settings-dialog[open]');
      await dialog.getByRole('button',{name:'Mover Saldo para cima',exact:true}).click();
      await dialog.getByRole('button',{name:'Aplicar',exact:true}).click();
      await dialog.waitFor({state:'hidden'});
      const position=await balance.evaluate(th=>th.style.getPropertyValue('--column-position'));
      assert.equal(position,'5');
      const other=table.locator('thead th').nth(5);
      const originalHint=await other.getAttribute('title');
      for(const projected of [true,false]){
        const response=page.waitForResponse(r=>r.url().includes('/statement/2026-05?'));
        await page.locator('#cashflow-mode').setChecked(projected);
        const url=new URL((await response).url());
        assert.equal(url.searchParams.get('account_id'),String(bankId));
        assert.equal(url.searchParams.get('order'),'asc');
        assert.equal(url.searchParams.get('include_planned'),projected?'1':null);
        const hint=projected?'Saldo projetado ao fim do dia':'Saldo realizado após o lançamento';
        await page.waitForFunction(label=>document.querySelector('#entry-balance-label').textContent===label,projected?'Saldo projetado':'Saldo');
        assert((await balance.getAttribute('title')).includes(hint));
        assert((await balance.getAttribute('title')).includes('Alt + Shift'));
        assert.equal(await balance.evaluate(th=>th.style.getPropertyValue('--column-position')),position);
        assert.equal(await other.getAttribute('title'),originalHint);
        assert.match(await posted.textContent(),projected?/463,00/:/485,00/);
        assert.match(await pending.textContent(),projected?/463,00/:/—/);
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: saldo realizado e projetado respeitam a coluna reordenada, a ajuda de teclado e os filtros do extrato.');
      return;
    }
    if(process.argv.includes('--money-paste-currency-units')){
      async function paste(field,value,range=null){
        return field.evaluate((input,{clipboard,range})=>{
          input.setSelectionRange(...(range??[0,input.value.length]));
          const data=new DataTransfer();data.setData('text',clipboard);
          input.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));
          return {value:input.value,valid:input.checkValidity()};
        },{clipboard:value,range});
      }
      await page.evaluate(()=>loadLists(true));
      await page.locator('#new-account').click();
      const account=page.locator('#account-form');
      const opening=account.locator('[name=amount]');
      assert.deepEqual(await paste(opening,'−R$ 1.234'),{value:'-1.234,00',valid:true});
      assert(await opening.evaluate(input=>input.classList.contains('negative')));
      await account.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.locator('#new-entry').click();
      const form=page.locator('#entry-form'),amount=form.locator('[name=amount]');
      await amount.pressSequentially('1234');
      assert.equal(await amount.inputValue(),'12,34');
      assert.deepEqual(await paste(amount,'99',[3,5]),{value:'12,99',valid:true});
      assert.deepEqual(await paste(amount,'100'),{value:'1,00',valid:true});
      assert.deepEqual(await paste(amount,'R$ 100'),{value:'100,00',valid:true});
      assert.deepEqual(await paste(amount,'1.234'),{value:'1.234,00',valid:true});
      assert.deepEqual(await paste(amount,'R$ 1.2.345'),{value:'1.234,00',valid:false});
      assert.deepEqual(await paste(amount,'-R$ 14'),{value:'1.234,00',valid:false});
      assert.deepEqual(await paste(amount,'R$ 14'),{value:'14,00',valid:true});
      await form.locator('[name=account_id]').selectOption(String(bankId));
      await form.locator('[name=description]').fill('Valor colado em reais QA');
      await form.locator('[name=status]').selectOption('planned');
      const committed=page.waitForResponse(r=>r.url().endsWith('/planned')&&r.request().method()==='POST');
      await form.getByRole('button',{name:'Salvar lançamento',exact:true}).click();
      const response=await committed;
      assert.equal(response.status(),201,JSON.stringify(await response.json()));
      assert.equal(response.request().postDataJSON().amount,'14.00');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: centavos ao digitar, edição parcial e colagem com símbolo ou milhar preservam o valor em reais.');
      return;
    }
    if(process.argv.includes('--find-overdue-statement')){
      const current=await page.evaluate(()=>currentFinanceDay());
      const first=current.slice(0,7);
      const previous=new Date(current+'T12:00:00Z');
      previous.setUTCDate(previous.getUTCDate()-1);
      const past=previous.toISOString().slice(0,10),pastMonth=past.slice(0,7);
      await page.evaluate(async ({bankId,current,past,pastMonth})=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{request_key:crypto.randomUUID(),account_id:bankId,...data});
        await post('planned',{kind:'expense',description:'Compromisso vencido QA',amount:'11.00',expected_day:past});
        await post('planned',{kind:'expense',description:'Compromisso de hoje QA',amount:'12.00',expected_day:current});
        await post('movements',{kind:'expense',description:'Compromisso realizado QA',amount:'13.00',day:past});
        await post('recurring',{kind:'expense',description:'Série vencida QA',amount:'14.00',day:past,frequency:'month',interval:1,count:2,first_paid:false});
        await loadLists(true);
        byId('filter-account').value=bankId;
        byId('month').value=pastMonth;
        await refresh();
      },{bankId,current,past,pastMonth});
      assert.match(await page.locator('#overdue-warning').textContent(),/^2 lançamento/);
      const table=page.locator('#entries');
      await table.getByRole('button',{name:'Filtrar por Status',exact:true}).click();
      const query=table.getByRole('searchbox',{name:'Filtrar por Status',exact:true});
      const filtered=page.waitForResponse(r=>r.url().includes('column_status=vencido'));
      await query.fill('vencido');
      const result=await (await filtered).json();
      const descriptions=result.rows.map(row=>row.description).sort();
      assert.deepEqual(descriptions,['Compromisso vencido QA','Série vencida QA']);
      await table.locator('tbody tr').filter({hasText:'Compromisso vencido QA'}).waitFor();
      assert.equal(await table.locator('tbody tr').count(),2);
      if(first!==pastMonth){
        const todayRows=await page.evaluate(({bankId,first})=>api(`/api/workspaces/${workspace}/statement/${first}?account_id=${bankId}&column_status=vencido`),{bankId,first});
        assert.deepEqual(todayRows.rows,[]);
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: filtro Vencido encontra previsão avulsa e recorrente, sem listar lançamento realizado ou previsto para hoje.');
      return;
    }
    if(process.argv.includes('--paste-formatted-dates')){
      async function paste(field,value){
        return field.evaluate((input,fromClipboard)=>{
          const data=new DataTransfer();
          data.setData('text',fromClipboard);
          input.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));
          return input.value;
        },value);
      }
      await page.evaluate(()=>loadLists(true));
      await page.locator('#new-entry').click();
      const form=page.locator('#entry-form');
      const native=form.locator('[name=day]');
      const day=form.locator('.month-br-control:has([name=day]) .month-br-text');
      await day.fill('03112026');
      assert.equal(await day.inputValue(),'03/11/2026');
      assert.equal(await native.inputValue(),'2026-11-03');
      assert.equal(await paste(day,'2026-04-07'),'07/04/2026');
      assert.equal(await native.inputValue(),'2026-04-07');
      assert.equal(await paste(day,'8/4/26'),'08/04/2026');
      assert.equal(await native.inputValue(),'2026-04-08');
      assert.equal(await paste(day,'2026-02-30'),'30/02/2026');
      assert.equal(await native.inputValue(),'');
      assert.equal(await day.evaluate(node=>node.checkValidity()),false);
      await day.clear();
      assert.equal(await day.inputValue(),'');
      await form.getByRole('button',{name:'Cancelar',exact:true}).click();
      const month=page.locator('#month-br');
      await month.focus();
      assert.equal(await paste(month,'2026-11'),'11/2026');
      assert.equal(await page.locator('#month').inputValue(),'2026-11');
      await month.press('Tab');
      await page.locator('#import-statement').click();
      await page.locator('#import-file').setInputFiles({name:'datas-qa.csv',mimeType:'text/csv',buffer:Buffer.from(
        'data;descricao;tipo;valor;conta;estado\n04/05/2026;DATAS QA;despesa;15,70;Banco teste local;realizado\n')});
      await page.locator('#import-preview-button').click();
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      assert.equal(await paste(page.locator('#correction-data'),'2026-05-07'),'07/05/2026');
      assert.equal(await paste(page.locator('#correction-data_prevista'),'6/5/26'),'06/05/2026');
      assert.equal(await paste(page.locator('#correction-data_conferencia'),'2026-05-08'),'08/05/2026');
      const extraDate=page.locator('#correction-data_conferencia');
      await extraDate.evaluate(input=>{for(let node=input.parentElement;node;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true;});
      const extraWrap=extraDate.locator('..');
      await extraWrap.locator('.month-br-picker').click();
      const extraCalendar=extraWrap.locator('.day-br-picker');
      assert.equal(await extraCalendar.getByRole('button',{name:/, 8 de maio/}).getAttribute('aria-pressed'),'true');
      await extraCalendar.getByRole('button',{name:/, 9 de maio/}).click();
      assert.equal(await extraDate.inputValue(),'09/05/2026');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: datas e competências coladas, máscara brasileira, data impossível, limpeza e revisão da importação.');
      return;
    }
    if(process.argv.includes('--contact-catalog-keeps-draft')){
      await page.evaluate(()=>loadLists(true));
      const catalog=page.locator('#catalog-dialog');
      const catalogName=catalog.locator('[name=name]');
      const add=catalog.getByRole('button',{name:'Adicionar cadastro',exact:true});
      const getContacts=()=>page.evaluate(()=>api(`/api/workspaces/${workspace}/contacts`));
      for(const [target,kind] of [['#new-entry','entry'],['#new-card-purchase','purchase']]){
        if(kind==='purchase')await page.locator('#show-cards').click();
        await page.locator(target).click();
        const form=page.locator(`#${kind}-form`);
        const search=form.locator(`#${kind}-form-contact-search`);
        const amount=form.locator('[name=amount]');
        const day=form.locator(kind==='entry'?'[name=day]':'[name=purchased]');
        const dateBefore=await day.inputValue();
        await amount.fill('12,34');
        await form.locator('[name=description]').fill('Rascunho preservado QA');
        const name=`Contato novo ${kind} QA`;
        const offer=form.getByRole('button',{name:'Adicionar contato',exact:true}).filter({visible:true});
        await search.fill(name);
        await offer.click();
        assert.equal(await catalogName.inputValue(),name);
        await page.keyboard.press('Escape');
        await catalog.waitFor({state:'hidden'});
        assert(!(await getContacts()).some(row=>row.name===name));
        await search.fill(name);
        await offer.click();
        const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/contacts')&&r.request().method()==='POST'),add.click()]);
        assert.equal(response.status(),201);
        const {id}=await response.json();
        await catalog.waitFor({state:'hidden'});
        assert.equal(await form.locator('[name=contact_id]').inputValue(),String(id));
        assert.equal(await search.inputValue(),name);
        assert.equal(await day.inputValue(),dateBefore);
        assert.equal(await amount.inputValue(),'12,34');
        assert.equal(await form.locator('[name=description]').inputValue(),'Rascunho preservado QA');
        assert.equal((await getContacts()).filter(row=>row.name===name).length,1);
        if(kind==='purchase'){
          await search.fill('Contato enviado e fechado QA');
          await offer.click();
          let notify,release;
          const started=new Promise(resolve=>{notify=resolve;});
          const held=new Promise(resolve=>{release=resolve;});
          await page.route('**/contacts',async route=>{notify();await held;await route.continue();},{times:1});
          try{
            await add.click();
            await started;
            await catalog.evaluate(dialog=>dialog.close());
            await catalog.waitFor({state:'hidden'});
            await search.fill('Rascunho de outro contato QA');
            const refreshed=page.waitForResponse(r=>r.url().endsWith('/contacts')&&r.request().method()==='GET');
            release();
            await refreshed;
            await page.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok))));
            assert(await catalog.isHidden());
            assert.equal(await search.inputValue(),'Rascunho de outro contato QA');
          }finally{release();}
        }
        await form.getByRole('button',{name:'Cancelar',exact:true}).click();
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: cadastro contextual preserva o rascunho e uma resposta depois de fechar não reabre o catálogo.');
      return;
    }
    if(process.argv.includes('--ledger-editor-catalog-tabs')){
      await page.evaluate(()=>loadLists(true));
      const other=await page.context().newPage();
      await other.goto(qa_url);
      await other.waitForFunction(()=>typeof workspace!=='undefined'&&Boolean(workspace));
      const source=page.locator('#entry-form');
      await page.locator('#new-entry').click();
      await source.locator('[name=description]').fill('Rascunho enquanto cadastro em outra aba QA');
      await source.locator('[name=amount]').fill('15,00');
      const add=(route,data)=>other.evaluate(([route,data])=>api('/api/workspaces/'+workspace+'/'+route,
        {...data,request_key:crypto.randomUUID()}),[route,data]);
      const category=await add('categories',{kind:'expense',name:'Categoria em outra aba QA'});
      const contact=await add('contacts',{name:'Contato em outra aba QA'});
      await source.locator('[name=category_id] option[value="'+category.id+'"]').waitFor({state:'attached'});
      await source.locator('[name=contact_id] option[value="'+contact.id+'"]').waitFor({state:'attached'});
      const method=await add('payment-methods',{name:'Meio em outra aba QA',kinds:['expense']});
      await source.locator('[name=payment_method_id] option[value="'+method.id+'"]').waitFor({state:'attached'});
      assert.equal(await source.locator('[name=description]').inputValue(),'Rascunho enquanto cadastro em outra aba QA');
      assert.equal(await source.locator('[name=amount]').inputValue(),'15,00');
      await other.close();
      assert.deepEqual(errors,[]);
      console.log('APROVADO: outra aba atualiza categorias, contatos e meios sem apagar o rascunho do lançamento.');
      return;
    }
    if(process.argv.includes('--search-during-filter-edit')){
      await page.evaluate(async account_id=>{
        for(const description of ['Despesa inicial QA','Despesa revisada QA']){
          await api(`/api/workspaces/${workspace}/movements`,{account_id,description,kind:'expense',amount:'5.00',
            day:'2026-05-03',request_key:crypto.randomUUID()});
        }
      },bankId);
      await page.locator('#movement-search-open').click();
      const form=page.locator('#movement-search-form'),result=page.locator('#movement-search-results');
      const text=form.locator('[name=q]'),button=form.getByRole('button',{name:'Buscar',exact:true});
      await text.fill('inicial');
      let received,release;
      const started=new Promise(resolve=>{received=resolve;});
      const hold=new Promise(resolve=>{release=resolve;});
      await page.route('**/movement-search?*',async route=>{
        const response=await route.fetch();
        received(response.status());
        await hold;
        await route.fulfill({response});
      },{times:1});
      try{
        await button.click();
        assert.equal(await started,200);
        await text.fill('revisada');
        assert(await result.isHidden());
        assert(await button.isEnabled());
        await button.click();
        await result.getByText('Despesa revisada QA',{exact:true}).waitFor();
      }finally{release();}
      await page.waitForLoadState('networkidle');
      assert.equal(await result.getByText('Despesa inicial QA',{exact:true}).count(),0);
      const choice=await page.evaluate(async account_id=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const {id:category_id}=await post('categories',{name:'Categoria só na outra aba QA',kind:'expense'});
        const {id:contact_id}=await post('contacts',{name:'Contato só na outra aba QA'});
        await post('movements',{account_id,description:'Busca com cadastro novo QA',amount:'15.00',kind:'expense',
          category_id,contact_id,day:'2026-05-03'});
        return {category_id,contact_id};
      },bankId);
      await text.fill('Busca com cadastro novo QA');
      await button.click();
      await result.getByRole('button',{name:'Editar Busca com cadastro novo QA',exact:true}).click();
      const editor=page.locator('#entry-dialog');
      await editor.waitFor();
      assert.equal(await editor.locator('[name=category_id]').inputValue(),String(choice.category_id));
      assert.equal(await editor.locator('[name=contact_id]').inputValue(),String(choice.contact_id));
      await editor.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.getByRole('button',{name:'Fechar busca',exact:true}).click();
      const cloneCategory=await page.evaluate(async account_id=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const {id:category_id}=await post('categories',{name:'Categoria da cópia recém-criada QA',kind:'expense'});
        await post('movements',{account_id,description:'Lançamento para copiar QA',amount:'8.00',kind:'expense',
          category_id,day:'2026-05-03'});
        byId('month').value='2026-05';
        await refresh();
        return category_id;
      },bankId);
      const row=page.locator('#entries tbody tr').filter({hasText:'Lançamento para copiar QA'});
      if(process.argv.includes('--mobile'))await row.locator('.mobile-row-actions > summary').click();
      await row.getByRole('button',{name:'Copiar Lançamento para copiar QA',exact:true}).click();
      await editor.waitFor();
      assert.equal(await editor.locator('[name=category_id]').inputValue(),String(cloneCategory));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: busca ignora o resultado anterior, e edição e cópia preservam cadastros recém-criados.');
      return;
    }
    if(process.argv.includes('--search-all-result-columns')){
      await page.evaluate(async bank=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        for(let i=0;i<52;i++){
          await post('movements',{account_id:bank,description:i?'Despesa recente QA '+i:'Despesa\u00a0 antiga QA',
            amount:i?'1.00':'7.25',kind:'expense',day:'2026-05-04'});
        }
        await post('planned',{account_id:bank,description:'Previsão de\u00a0 luz QA',amount:'7.25',kind:'expense',expected_day:'2026-05-05'});
      },bankId);
      await page.locator('#movement-search-open').click();
      const form=page.locator('#movement-search-form'),results=page.locator('#movement-search-results');
      const search=form.getByRole('button',{name:'Buscar',exact:true});
      await search.click();
      await results.getByText('Despesa recente QA 51',{exact:true}).waitFor();
      assert.equal(await results.getByText('Despesa antiga QA',{exact:true}).count(),0);
      await page.locator('#movement-search-more').click();
      const old=results.locator('tbody tr').filter({hasText:'Despesa antiga QA'});
      await old.getByRole('button',{name:'Editar Despesa antiga QA',exact:true}).click();
      const editor=page.locator('#entry-dialog');
      await editor.locator('[name=amount]').fill('7,31');
      await editor.getByRole('button',{name:'Salvar lançamento',exact:true}).click();
      await editor.waitFor({state:'hidden'});
      await old.getByText(/7,31/).waitFor();
      assert.equal(await results.locator('tbody tr').count(),52);
      const setFilter=async(label,param,value)=>{
        const field=results.getByRole('searchbox',{name:'Filtrar por '+label,exact:true});
        if(!await field.isVisible())await results.getByRole('button',{name:'Filtrar por '+label,exact:true}).click();
        const requested=page.waitForResponse(response=>{
          const url=new URL(response.url());
          return url.pathname.endsWith('/movement-search')&&(url.searchParams.get(param)||'')===value;
        });
        await field.fill(value);
        assert.equal((await requested).status(),200);
        await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
        assert(await field.evaluate(el=>document.activeElement===el));
      };
      await setFilter('Valor','column_amount','-R$ 7,31');
      await results.getByText('Despesa antiga QA',{exact:true}).waitFor();
      await setFilter('Conta','column_account','BANCO TESTE');
      await setFilter('Data','column_day','04052026');
      assert.equal(await results.locator('tbody tr').count(),1);
      await setFilter('Descrição','column_description','despesa antiga');
      await results.getByText('Despesa antiga QA',{exact:true}).waitFor();
      const monthly=await page.evaluate(()=>api(`/api/workspaces/${workspace}/statement/2026-05?description=despesa%20antiga`));
      assert.equal(monthly.rows.length,1);
      assert.equal(monthly.rows[0].cents,-731);
      await setFilter('Descrição','column_description','');
      await setFilter('Data','column_day','');
      await setFilter('Valor','column_amount','');
      await form.locator('#search-scope').selectOption('planned');
      await form.evaluate(node=>{node.elements.start.value='2026-05-01';node.elements.end.value='2026-05-31';});
      await search.click();
      await results.getByText('Previsão de luz QA',{exact:true}).waitFor();
      await setFilter('Descrição','column_description','previsao de  luz');
      assert.equal(await results.locator('tbody tr').count(),1);
      await setFilter('Status','column_state','inexistente');
      assert.equal(await results.locator('tbody tr').count(),0);
      await setFilter('Status','column_state','');
      await results.getByText('Previsão de luz QA',{exact:true}).waitFor();
      assert.deepEqual(errors,[]);
      console.log('APROVADO: as colunas da busca consultam todas as páginas, combinam filtros e preservam foco e previsões.');
      return;
    }
    if(process.argv.includes('--search-state-stays-in-scope')){
      await page.evaluate(async bank=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        await post('movements',{account_id:bank,description:'Confirmado de teste QA',amount:'7.25',kind:'expense',day:'2026-05-04'});
        await post('planned',{account_id:bank,description:'Previsto de teste QA',amount:'7.25',kind:'expense',expected_day:'2026-05-05'});
      },bankId);
      await page.locator('#movement-search-open').click();
      const form=page.locator('#movement-search-form');
      const state=form.locator('#search-state');
      const search=form.getByRole('button',{name:'Buscar',exact:true});
      const results=page.locator('#movement-search-results');
      await state.selectOption('2');
      await search.click();
      await results.getByText('Confirmado de teste QA',{exact:true}).waitFor();
      let notify,release;
      const started=new Promise(resolve=>{notify=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      const searchRequest=r=>new URL(r.url()).pathname.endsWith('/movement-search');
      await page.route(/\/movement-search\?/,async route=>{notify();await held;await route.continue();},{times:1});
      try{
        await search.click();
        await started;
        await form.locator('#search-scope').selectOption('planned');
        assert.equal(await state.inputValue(),'');
        assert(await search.isEnabled());
        const stale=page.waitForResponse(searchRequest);
        release();
        await stale;
        await page.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok))));
        assert(await results.isHidden());
        assert(await page.locator('#movement-search-more').isHidden());
      }finally{release();}
      await form.evaluate(node=>{
        node.elements.start.value='2026-05-01';node.elements.end.value='2026-05-31';
      });
      await state.selectOption('1');
      await search.click();
      await results.getByText('Previsto de teste QA',{exact:true}).waitFor();
      assert.equal(await results.getByText('Confirmado de teste QA',{exact:true}).count(),0);
      await form.locator('#search-account option').filter({hasText:'Banco teste local'}).waitFor({state:'attached'});
      await page.evaluate(()=>resetSession());
      assert.equal(await page.locator('#movement-search-dialog').isHidden(),true);
      assert.equal(await results.locator('tbody tr').count(),0);
      assert.equal(await form.locator('#search-account option').count(),1);
      assert.equal(await form.locator('#search-category option').count(),2);
      assert.equal(await form.locator('#search-contact option').count(),1);
      assert.equal(await form.locator('#search-method option').count(),1);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: filtros e respostas antigas isolados por conjunto e sessão.');
      return;
    }
    if(process.argv.includes('--recurrence-preview-calendar')){
      await page.evaluate(()=>loadLists(true));
      await page.locator('#new-entry').click();
      const form=page.locator('#entry-form');
      await form.locator('[name=repeat]').check();
      const day=form.locator('.month-br-control:has([name=day]) .month-br-text');
      const frequency=form.locator('[name=frequency]');
      const interval=form.locator('[name=interval]');
      const count=form.locator('[name=count]');
      const preview=page.locator('#repeat-preview');
      await day.fill('31012026');
      await frequency.selectOption('month');
      await interval.fill('1');
      await count.fill('3');
      assert.match(await preview.textContent(),/31\/01\/2026 · 28\/02\/2026 · 31\/03\/2026/);
      await interval.clear();
      assert.equal(await preview.textContent(),'');
      await interval.fill('2');
      assert.match(await preview.textContent(),/31\/01\/2026 · 31\/03\/2026 · 31\/05\/2026/);
      await day.fill('31129998');
      await frequency.selectOption('year');
      await interval.fill('1');
      assert.equal(await preview.textContent(),'A recorrência ultrapassa as datas suportadas.');
      await count.fill('2');
      assert.match(await preview.textContent(),/31\/12\/9998 · 31\/12\/9999/);
      await count.clear();
      assert.match(await preview.textContent(),/31\/12\/9998 · 31\/12\/9999/);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: datas da série preservam a âncora, o intervalo e o limite do calendário aceito pela gravação.');
      return;
    }
    if(process.argv.includes('--card-category-suggests-parent')){
      const parents=await page.evaluate(async()=>{
        const post=data=>api(`/api/workspaces/${workspace}/categories`,{request_key:crypto.randomUUID(),kind:'expense',...data});
        const root=await post({name:'Categoria da compra QA',parent_id:null});
        const child=await post({name:'Subcategoria original QA',parent_id:root.id});
        await loadLists(true);
        return {root:root.id,child:child.id};
      });
      await page.locator('#show-cards').click();
      await page.locator('#new-card-purchase').click();
      const form=page.locator('#purchase-form'),catalog=page.locator('#category-dialog');
      const category=form.locator('[name=category_id]');
      const search=form.locator('#purchase-form-category-search');
      async function choose(label){
        await search.fill(label);
        await search.press('ArrowDown');
        await search.press('Enter');
      }
      const add=form.locator('#purchase-add-category');
      const parent=catalog.locator('[name=name]');
      await add.click();
      assert.equal(await parent.inputValue(),'');
      await page.keyboard.press('Escape');
      await choose('Categoria da compra QA');
      assert.equal(await category.inputValue(),String(parents.root));
      await add.click();
      assert.equal(await parent.inputValue(),'Categoria da compra QA');
      await page.keyboard.press('Escape');
      await choose('Categoria da compra QA / Subcategoria original QA');
      assert.equal(await category.inputValue(),String(parents.child));
      await add.click();
      assert.equal(await parent.inputValue(),'Categoria da compra QA');
      await catalog.locator('[name=subcategory_name]').fill('Nova subcategoria QA');
      const saved=page.waitForResponse(r=>r.url().endsWith('/category-tree')&&r.request().method()==='POST');
      await catalog.getByRole('button',{name:'Salvar categoria',exact:true}).click();
      const response=await saved,record=await response.json();
      assert.equal(response.status(),201,JSON.stringify(record));
      await catalog.waitFor({state:'hidden'});
      assert.equal(await category.inputValue(),String(record.id));
      const loaded=await page.evaluate(()=>api(`/api/workspaces/${workspace}/categories`));
      assert.equal(loaded.find(row=>row.id===record.id).parent_id,parents.root);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: criar subcategoria na compra sugere a categoria principal e preenche a nova subcategoria no formulário.');
      return;
    }
    if(process.argv.includes('--bulk-conference-day')){
      const month='2026-05';
      await page.evaluate(async ({bankId,cardId,month})=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        for(const day of ['2026-05-04','2026-05-07']){
          await post('movements',{account_id:bankId,description:'Extrato QA '+day,amount:'10.00',kind:'expense',day});
          const purchase={card_id:cardId,description:'Cartão QA '+day,amount:'10.00',purchased:day,
            invoice_month:month,installments:1,realize:true};
          const quote=await post('card-purchase-preview',purchase);
          await post('card-purchases',{...purchase,expected_signature:quote.signature});
        }
        await loadLists(true);
      },{bankId,cardId,month});
      const review=page.locator('#bulk-conference-review');
      const field=review.locator('#bulk-conference-day');
      const dateEditor=review.locator('#bulk-conference-day-br');
      const confirm=review.getByRole('button',{name:'Confirmar alterações',exact:true});
      async function setMonth(selector){
        await page.locator(selector).evaluate((input,date)=>{
          input.value=date;input.dispatchEvent(new Event('change',{bubbles:true}));
        },month);
      }
      async function reconcile(scope, route, labels, day){
        for(const label of labels) await scope.getByRole('checkbox',{name:'Selecionar '+label,exact:true}).check();
        const actions=page.locator('#'+await scope.getAttribute('id')+'-bulk-status');
        await actions.getByRole('button',{name:'Conciliar selecionados',exact:true}).click();
        assert.equal(await field.inputValue(),'');
        assert.equal(await dateEditor.inputValue(),'');
        assert.match(await review.locator('ul').innerText(),/04\/05\/2026/);
        assert.match(await review.locator('ul').innerText(),/07\/05\/2026/);
        if(day){
          const conflict=page.locator('#draft-conflict-dialog');
          await dateEditor.fill('03/05/2026');
          await confirm.click();
          await conflict.waitFor({state:'visible'});
          assert.match(await conflict.innerText(),/Cartão QA.*realização em 0[47]\/05\/2026/);
          await conflict.getByRole('button',{name:'Fechar aviso'}).click();
          assert.equal(await field.inputValue(),'2026-05-03');
          await page.waitForFunction(()=>document.activeElement?.id==='bulk-conference-day-br');
          await dateEditor.fill(day.split('-').reverse().join('/'));
        }
        const [response]=await Promise.all([
          page.waitForResponse(r=>r.url().endsWith('/'+route)),confirm.click()
        ]);
        assert.equal(response.request().postDataJSON().day,day);
        assert.equal(response.status(),201,await response.text());
        await review.waitFor({state:'hidden'});
        assert.equal(await field.isDisabled(),true);
      }
      await setMonth('#month');
      await reconcile(page.locator('#entries'),'ledger-bulk-conference',['Extrato QA 2026-05-04','Extrato QA 2026-05-07'],'');
      await page.locator('#show-cards').click();
      await setMonth('#card-invoice-month');
      await reconcile(page.locator('#card-statement'),'card-bulk-conference',['Cartão QA 2026-05-04','Cartão QA 2026-05-07'],'2026-05-09');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: conciliação pela previsão individual no Extrato e pela data alternativa em Cartões.');
      return;
    }
    if(process.argv.includes('--card-bulk-status-keeps-context')){
      const month='2026-05';
      await page.evaluate(async ({cardId,month})=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        for(const label of ['Uma','Duas','Três']){
          const payload={card_id:cardId,description:'Compra QA '+label,amount:'14.00',purchased:'2026-05-04',
            invoice_month:month,installments:1,realize:false};
          const quote=await post('card-purchase-preview',payload);
          await post('card-purchases',{...payload,expected_signature:quote.signature});
        }
        await loadLists(true);
      },{cardId,month});
      const check=label=>page.getByRole('checkbox',{name:'Selecionar Compra QA '+label,exact:true});
      const showInvoice=async()=>{
        await page.locator('#show-cards').click();
        await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
        await page.locator('#card-invoice-month').evaluate((input,date)=>{
          input.value=date;input.dispatchEvent(new Event('change',{bubbles:true}));
        },month);
        await check('Uma').waitFor();
      };
      await showInvoice();
      const action=page.getByRole('button',{name:'Marcar como realizado',exact:true});
      const review=page.locator('#bulk-conference-review');
      const endpoint='**/card-bulk-state-preview';
      async function abandonPreview(change){
        let entered,release;
        const started=new Promise(resolve=>{entered=resolve;});
        const held=new Promise(resolve=>{release=resolve;});
        await page.route(endpoint,async route=>{entered();await held;await route.continue();},{times:1});
        const response=page.waitForResponse(r=>r.url().endsWith('/card-bulk-state-preview'));
        try{
          await action.click();
          await started;
          await change();
        }finally{release();}
        assert.equal((await response).status(),200);
        await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
        assert(await review.isHidden());
      }
      await check('Uma').check();
      await abandonPreview(()=>page.locator('#show-ledger').click());
      await showInvoice();
      await check('Uma').check();
      await abandonPreview(()=>check('Duas').check());
      let reached,release;
      const entered=new Promise(resolve=>{reached=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route(endpoint,async route=>{
        const quote=await route.fetch();reached(quote.ok());await held;
        await route.fulfill({response:quote}).catch(()=>{});
      },{times:1});
      try{
        await action.click();
        assert(await entered);
        await page.locator('#logout').click();
        await page.locator('#alias').fill(user);await page.locator('#password').fill(password);
        await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}await page.locator('#logout').waitFor();
        await showInvoice();
        await check('Uma').check();await check('Duas').check();
        await action.click();
        await review.waitFor({state:'visible'});
        const stale=page.waitForResponse(r=>r.url().endsWith('/card-bulk-state-preview'));
        release();await stale;await page.waitForLoadState('networkidle');
      }finally{release();}
      assert.equal(await review.locator('li').count(),2);
      const commit=page.waitForResponse(r=>r.url().endsWith('/card-bulk-state'));
      await review.getByRole('button',{name:'Confirmar alterações',exact:true}).click();
      const response=await commit,receipt=await response.json();
      assert.equal(response.status(),201,JSON.stringify(receipt));
      assert.equal(receipt.count,2);
      const entries=await page.evaluate(({cardId,month})=>api(`/api/workspaces/${workspace}/card-statement/${cardId}?month=${month}`),{cardId,month});
      assert.equal(entries.rows.find(row=>row.description==='Compra QA Uma').state,'Confirmado');
      assert.equal(entries.rows.find(row=>row.description==='Compra QA Duas').state,'Confirmado');
      assert.equal(entries.rows.find(row=>row.description==='Compra QA Três').state,'Previsto');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: revisão em lote ignora respostas de outra tela e seleção antiga, e altera somente as compras escolhidas.');
      return;
    }
    if(process.argv.includes('--planned-payment-opens-source')){
      const due='2026-06-20',paymentDay='2026-07-02',month='2026-07';
      const planned=await page.evaluate(async ({cardId,bankId,due,paymentDay,month})=>{
        const post=(route,payload)=>api(`/api/workspaces/${workspace}/${route}`,{...payload,request_key:crypto.randomUUID()});
        const purchase={card_id:cardId,description:'Compra de junho QA',purchased:'2026-06-04',
          amount:'27.90',invoice_month:due.slice(0,7),installments:1,realize:true};
        const purchaseQuote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:purchaseQuote.signature});
        const close={card_id:cardId,invoice_due:due,state:'closed',reason:'Fatura QA',payment_mode:'planned',
          payment:{source_id:bankId,day:paymentDay,amount:'27.90'}};
        const closeQuote=await post('card-invoice-close-preview',close);
        await post('card-invoice-close',{...close,expected_signature:closeQuote.signature});
        const statement=await api(`/api/workspaces/${workspace}/statement/${month}?account_id=${bankId}`);
        return statement.rows.find(row=>row.state==='Pagamento previsto');
      },{cardId,bankId,due,paymentDay,month});
      assert.equal(planned.day,paymentDay);
      assert.equal(planned.invoice_due,due);
      assert.equal(planned.cents,-2790);
      await page.locator('#show-cards').click();
      await page.locator('#card-consultations [aria-controls="card-purchase-history"]').click();
      await page.locator('#show-ledger').click();
      await page.locator('#month').evaluate((input,value)=>{
        input.value=value;input.dispatchEvent(new Event('change',{bubbles:true}));
      },month);
      const link=page.getByRole('button',{name:/Abrir fatura de origem: Pagamento previsto/});
      await link.waitFor();
      assert.match(await link.locator('xpath=ancestor::tr').innerText(),/02\/07\/2026/);
      await link.click();
      const selected=page.locator('#card-invoices tr.selected-invoice');
      await selected.waitFor();
      assert.equal(await selected.locator('td').first().textContent(),'20/06/2026');
      assert(await selected.evaluate(row=>row===document.activeElement));
      assert.equal(await page.locator('#card-invoice-month').inputValue(),'2026-06');
      assert.equal(await page.locator('#card-select').inputValue(),String(cardId));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: débito previsto em julho abre a fatura de junho pelo Extrato.');
      return;
    }
    if(process.argv.includes('--closing-uses-planned-payment-day')){
      const due='2026-06-20',paymentDay='2026-06-17';
      await page.evaluate(async({cardId,bankId,due,paymentDay})=>{
        const post=(route,data)=>api(`/api/workspaces/${workspace}/${route}`,{...data,request_key:crypto.randomUUID()});
        const purchase={card_id:cardId,description:'Compra para fechar fatura QA',purchased:'2026-06-04',
          amount:'27.90',invoice_month:'2026-06',installments:1,realize:true};
        const quote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:quote.signature});
        const close={card_id:cardId,invoice_due:due,state:'closed',reason:'Fatura QA',payment_mode:'planned',
          payment:{source_id:bankId,day:paymentDay,amount:'27.90'}};
        for(const payload of [close,{card_id:cardId,invoice_due:due,state:'open',reason:'Reaberta QA'}]){
          const preview=await post('card-invoice-close-preview',payload);
          await post('card-invoice-close',{...payload,expected_signature:preview.signature});
        }
        await loadLists(true);
      },{cardId,bankId,due,paymentDay});
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      await page.locator('#card-invoice-month').evaluate(input=>{
        input.value='2026-06';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const closeInvoice=page.getByRole('button',{name:'Fechar fatura 20/06/2026',exact:true});
      await closeInvoice.click();
      const form=page.locator('#card-closing-form');
      let requested,release;
      const started=new Promise(resolve=>{requested=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-invoice-close-preview',async route=>{
        const result=await route.fetch();
        requested(result.status());
        await held;
        await route.fulfill({status:503,json:{error:'Fechamento anterior QA'}}).catch(()=>{});
      },{times:1});
      try{
        await form.getByRole('button',{name:'Conferir fatura',exact:true}).click();
        assert.equal(await started,200);
        await form.getByRole('button',{name:'Fechar conferência da fatura',exact:true}).click();
        await closeInvoice.click();
        await form.locator('[name=payment_mode]').selectOption('realized');
        assert.equal(await form.locator('[name=day]').inputValue(),paymentDay);
        const [preview]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-invoice-close-preview')),
          form.getByRole('button',{name:'Conferir fatura',exact:true}).click()]);
        const quote=await preview.json();
        assert.equal(preview.status(),200,JSON.stringify(quote));
        assert.equal(quote.payment.payload.day,paymentDay);
        release();
        await page.waitForLoadState('networkidle');
        assert(await form.locator('.form-error').isHidden());
      }finally{release();}
      const [commit]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-invoice-close')),
        form.getByRole('button',{name:'Confirmar fechamento',exact:true}).click()]);
      assert(commit.ok(),JSON.stringify(await commit.json()));
      const statement=await page.evaluate(bank=>api(`/api/workspaces/${workspace}/statement/2026-06?account_id=${bank}`),bankId);
      const payments=statement.rows.filter(row=>row.card_payment_id);
      assert.equal(payments.length,1);
      assert.equal(payments[0].day,paymentDay);
      assert.equal(payments[0].cents,-2790);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: fechar fatura realiza uma única vez na data do pagamento previsto, mesmo quando difere do vencimento.');
      return;
    }
    if(process.argv.includes('--export-invoice-period')){
      await page.evaluate(async card=>{
        for(const [day,month,description,realize] of [['2026-05-04','2026-05','COMPRA MAIO QA',true],['2026-06-04','2026-06','COMPRA JUNHO QA',false]]){
          const body={request_key:crypto.randomUUID(),card_id:card,purchased:day,invoice_month:month,
            description,realize,amount:'14.20',installments:1};
          const quote=await api(`/api/workspaces/${workspace}/card-purchase-preview`,body);
          await api(`/api/workspaces/${workspace}/card-purchases`,{...body,expected_signature:quote.signature});
        }
      },cardId);
      await page.locator('#show-cards').click();
      await page.locator('#export-card-purchases').waitFor();
      await page.waitForFunction(()=>!document.querySelector('#export-card-purchases').disabled);
      await page.locator('#card-invoice-month').evaluate(input=>{
        input.value='2026-06';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const found=await page.evaluate(card=>api(`/api/workspaces/${workspace}/card-statement/${card}?`+
        new URLSearchParams({month:'2026-06',q:'  COMPRA\u00a0   JUNHO QA '})),cardId);
      assert.deepEqual(found.rows.map(row=>row.description),['COMPRA JUNHO QA']);
      await page.locator('#export-card-purchases').click();
      const modal=page.locator('#export-dialog');
      const layout=page.locator('#export-layout'),scope=page.locator('#export-scope');
      const button=name=>modal.getByRole('button',{name:`Preparar ${name}`,exact:true});
      const link=name=>modal.getByRole('link',{name:`Baixar ${name}`,exact:true});
      async function download(name,invoice){
        const prepare=button(name);
        const [response]=await Promise.all([page.waitForResponse(r=>r.url().includes('/card-export/')),
          prepare.click()]).catch(async error=>{
          throw new Error(`${name}: ${await modal.innerText()} (${errors.join('; ')})`,{cause:error});
        });
        assert.equal(response.status(),200);
        assert.equal(new URL(response.url()).searchParams.get('month'),invoice);
        const [download]=await Promise.all([page.waitForEvent('download'),link(name).click()]);
        return [await readFile(await download.path()),download.suggestedFilename()];
      }
      assert(await scope.isVisible());
      assert.equal(await scope.inputValue(),'month');
      assert.match(await scope.locator('option[value="month"]').textContent(),/Junho 2026/);
      const [csv,csvName]=await download('CSV','2026-06');
      assert.equal(csvName,`compras_cartao_${cardId}_2026-06.csv`);
      assert(csv.toString().includes('COMPRA JUNHO QA')&&!csv.toString().includes('COMPRA MAIO QA'));
      const [excel,excelName]=await download('Excel','2026-06');
      assert.equal(excelName,`compras_cartao_${cardId}_2026-06.xlsx`);
      const replay=await page.evaluate(({filename,content})=>api(`/api/workspaces/${workspace}/imports/preview`,{filename,content,source:'fatura-exportada-qa'}),
        {filename:excelName,content:excel.toString('base64')});
      assert.equal(replay.rows.length,1);
      assert.equal(replay.rows[0].invoice_due,'2026-06-20');
      assert.equal(replay.rows[0].planned,true);
      await scope.selectOption('all');
      assert(await link('Excel').isHidden());
      const [all]=await download('CSV',null);
      assert(all.toString().includes('COMPRA JUNHO QA')&&all.toString().includes('COMPRA MAIO QA'));
      await layout.selectOption('detail');
      assert(await scope.isHidden());
      await download('CSV',null);
      await page.evaluate(()=>{
        const original=window.fetch;
        window.exportSignals=[];
        window.fetch=(path,options)=>{
          if(String(path).includes('/card-export/'))window.exportSignals.push(options?.signal);
          return original(path,options);
        };
      });
      let signalStarted,release;
      const started=new Promise(resolve=>{signalStarted=resolve;});
      const pending=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-export/**',async route=>{signalStarted();await pending;await route.abort().catch(()=>{});},{times:1});
      try{
        await button('CSV').click();
        await started;
        await modal.getByRole('button',{name:'Cancelar',exact:true}).click();
        await page.waitForFunction(()=>window.exportSignals[0]?.aborted===true);
      }finally{release();}
      await page.locator('#export-card-purchases').click();
      assert(await link('CSV').isHidden());
      await download('CSV','2026-06');
      await modal.getByRole('button',{name:'Cancelar',exact:true}).click();
      await page.locator('#show-ledger').click();
      await page.locator('#export-statement').click();
      assert(await scope.isHidden());
      assert.deepEqual(errors,[]);
      console.log('APROVADO: downloads CSV/Excel da fatura, reimportação, todos os meses, detalhado e isolamento do Extrato.');
      return;
    }
    if(process.argv.includes('--contact-picker-compatible-names')){
      const ids=await page.evaluate(async()=>{
        const rows=[];
        for(const name of ['João de Souza QA','Álvaro QA','Àlvaro QA']){
          const result=await api(`/api/workspaces/${workspace}/contacts`,{request_key:crypto.randomUUID(),name});
          rows.push(String(result.id));
        }
        await loadLists(true);
        return rows;
      });
      for(const [open,kind] of [['#new-entry','entry'],['#new-card-purchase','purchase']]){
        if(kind==='purchase')await page.locator('#show-cards').click();
        await page.locator(open).click();
        const form=page.locator(`#${kind}-form`);
        const contact=form.locator('[name="contact_id"]');
        const search=form.locator(`#${kind}-form-contact-search`);
        await search.fill('JOAO\u00a0  DE    SOUZA QA');
        await search.press('Tab');
        assert.equal(await search.inputValue(),'João de Souza QA');
        assert.equal(await contact.inputValue(),ids[0]);
        await search.fill('ALVARO QA');
        await search.press('Tab');
        assert.equal(await contact.inputValue(),'');
        assert(await form.getByText('Há contatos com esse nome. Escolha na lista completa.').isVisible());
        await search.fill('Àlvaro QA');
        await search.press('Tab');
        assert.equal(await contact.inputValue(),ids[2]);
        await search.fill('JOAO  DE SOUZA QA');
        await search.press('Tab');
        const description=`Busca de contato ${kind} QA`;
        await form.locator('[name=description]').fill(description);
        await form.locator('[name=amount]').fill('2,50');
        if(kind==='entry'){
          await form.locator('[name=account_id]').selectOption(String(bankId));
          await form.locator('[name=status]').selectOption('movements');
          assert.equal(await page.locator('#open-credit-purchase').count(),0);
          assert.equal(await form.locator('[name=payment_method_id] option[value="card-purchase"]').count(),0);
          await form.locator('[name=repeat]').check();await page.locator('#repeat-options').waitFor({state:'visible'});
          await form.locator('[name=repeat]').uncheck();
          await page.locator('#entry-receipts').waitFor({state:'visible'});
          await page.screenshot({path:path.join(__dirname,'entry-card-style-'+(process.argv.includes('--mobile')?'mobile':'desktop')+'.png')});
          const month=(await form.locator('[name=day]').inputValue()).slice(0,7);
          const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/movements')),
            form.getByRole('button',{name:'Salvar lançamento'}).click()]);
          assert.equal(response.status(),201,JSON.stringify(await response.json()));
          const statement=await page.evaluate(month=>api(`/api/workspaces/${workspace}/statement/${month}`),month);
          assert.equal(String(statement.rows.find(row=>row.description===description)?.contact_id),ids[0]);
        }else{
          await form.getByRole('button',{name:'Conferir lançamento'}).click();
          const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-purchases')),
            form.getByRole('button',{name:'Salvar previsão'}).click()]);
          const saved=await response.json();
          assert.equal(response.status(),201,JSON.stringify(saved));
          const purchase=await page.evaluate(id=>api(`/api/workspaces/${workspace}/card-purchase/${id}`),saved.purchase_id);
          assert.equal(String(purchase.entry.contact_id),ids[0]);
        }
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: busca local de contatos no Extrato e Cartões, incluindo espaços, acentos e homônimos.');
      return;
    }
    if(process.argv.includes('--inactive-card-selector')){
      const {other,account}=await page.evaluate(async({cardId,bankId})=>{
        const post=(name,body)=>api(`/api/workspaces/${workspace}/${name}`,{request_key:crypto.randomUUID(),...body});
        const card={name:'Cartão ativo alternativo QA',limit:'1000',initial_balance:'0',opening_due:'',
          payment_account_id:bankId,closing_day:10,due_day:20,closing_policy:'next'};
        const quote=await post('card-preview',card);
        const {card_id:other}=await post('cards',{...card,expected_signature:quote.signature});
        const all=await api(`/api/workspaces/${workspace}/cards`);
        return {other,account:all.find(c=>c.id===cardId).account_id};
      },{cardId,bankId});
      await page.locator('#show-cards').click();
      const select=page.locator('#card-select'), edit=page.locator('#edit-card-profile');
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      if(await select.inputValue()!==String(cardId))await select.selectOption(String(cardId));
      const previousMonth=await page.locator('#card-invoice-month').inputValue();
      await page.evaluate(account=>api(`/api/workspaces/${workspace}/account-archive`,
        {request_key:crypto.randomUUID(),account_id:account,active:false,expected_active:true}),account);
      let notify,release;
      const started=new Promise(ok=>{notify=ok;});
      const held=new Promise(ok=>{release=ok;});
      await page.route(/\/api\/workspaces\/[^/]+\/cards$/,async route=>{notify();await held;await route.continue();},{times:1});
      await page.evaluate(card=>{void loadCards(card,'2025-07-20');},cardId);
      try{
        await started;
        assert(await select.isDisabled());
        assert(await edit.isDisabled());
      }finally{release();}
      await page.waitForFunction(id=>document.querySelector('#card-select').value===String(id)&&
        !document.querySelector('#new-card-purchase').disabled,other);
      assert.deepEqual(await select.locator('option').evaluateAll(items=>items.map(item=>item.value)),[String(other)]);
      assert.equal(await page.locator('#card-invoice-month').inputValue(),previousMonth);
      await page.evaluate(async id=>{
        await api(`/api/workspaces/${workspace}/account-archive`,
          {request_key:crypto.randomUUID(),account_id:id,active:true,expected_active:false});
      },account);
      await page.evaluate(card=>loadCards(card,'2025-07-20'),cardId);
      assert.equal(await select.inputValue(),String(cardId));
      assert.equal(await page.locator('#card-invoice-month').inputValue(),'2025-07');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: seletor desativa ações antigas durante atualização, ignora cartão inativo e preserva competência ao reativar.');
      return;
    }
    if(process.argv.includes('--clone-card-stays-on-origin')){
      const ids=await page.evaluate(async({cardId,bankId})=>{
        const post=(name,body)=>api(`/api/workspaces/${workspace}/${name}`,{request_key:crypto.randomUUID(),...body});
        const card={name:'Outro cartão clonagem QA',limit:'1000',initial_balance:'0',opening_due:'',
          payment_account_id:bankId,closing_day:10,due_day:20,closing_policy:'next'};
        const second=await post('card-preview',card);
        const {card_id:other}=await post('cards',{...card,expected_signature:second.signature});
        const input={card_id:cardId,description:'Compra original da clonagem QA',purchased:'2026-06-04',
          amount:'24.89',installments:3,first_installment:2,realize:true};
        const quote=await post('card-purchase-preview',input);
        const purchase=await post('card-purchases',{...input,expected_signature:quote.signature});
        const next={...input,description:'Outra compra do mesmo cartão QA',installments:1,first_installment:1};
        const nextQuote=await post('card-purchase-preview',next);
        await post('card-purchases',{...next,expected_signature:nextQuote.signature});
        return {other,purchase:purchase.purchase_id};
      },{cardId,bankId});
      await page.locator('#show-cards').click();
      const cards=page.locator('#card-select');
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      if(await cards.inputValue()!==String(cardId))await cards.selectOption(String(cardId));
      const history=page.locator('#card-purchase-history');
      await page.locator('#card-consultations [aria-controls="card-purchase-history"]').press('Enter');
      const clone=history.getByRole('button',{name:'Clonar compra Compra original da clonagem QA',exact:true});
      const modal=page.locator('#purchase-dialog');
      await clone.waitFor().catch(async error=>{throw new Error(
        (await history.innerText())+' '+(await page.locator('#card-message').textContent()),{cause:error});});
      let notify,release;
      const started=new Promise(ok=>{notify=ok;});
      const held=new Promise(ok=>{release=ok;});
      await page.route(`**/card-purchase/${ids.purchase}`,async route=>{notify();await held;await route.continue();},{times:1});
      const late=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith(`/card-purchase/${ids.purchase}`));
      void late.catch(()=>{});
      try{
        await clone.click();
        await started;
        await cards.selectOption(String(ids.other));
        await clone.waitFor({state:'detached'});
      }finally{release();}
      await late;
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
      assert(await modal.isHidden());
      await cards.selectOption(String(cardId));
      if(await history.isHidden())await page.locator('#card-consultations [aria-controls="card-purchase-history"]').press('Enter');
      let queued,releaseClone;
      const requested=new Promise(resolve=>{queued=resolve;});
      const heldClone=new Promise(resolve=>{releaseClone=resolve;});
      await page.route(`**/card-purchase/${ids.purchase}`,async route=>{
        const reply=await route.fetch();
        queued();
        await heldClone;
        await route.fulfill({response:reply});
      },{times:1});
      try{
        await clone.click();
        await requested;
        await history.getByRole('button',{name:'Editar compra Outra compra do mesmo cartão QA',exact:true}).click();
        await modal.waitFor();
        const description=modal.locator('[name=description]');
        await description.fill('Rascunho da compra escolhida QA');
        const oldClone=page.waitForResponse(r=>r.url().endsWith('/card-purchase/'+ids.purchase));
        releaseClone();
        assert.equal((await oldClone).status(),200);
        await page.waitForLoadState('networkidle');
        assert.equal(await description.inputValue(),'Rascunho da compra escolhida QA');
        await page.keyboard.press('Escape');
        await modal.waitFor({state:'hidden'});
      }finally{releaseClone();}
      await clone.click();
      await modal.waitFor();
      const form=modal.locator('#purchase-form');
      assert.equal(await form.locator('[name=card_id]').inputValue(),String(cardId));
      assert.equal(await form.locator('[name=first_installment]').inputValue(),'2');
      assert.equal(await form.locator('[name=installments]').inputValue(),'3');
      await form.locator('[name=description]').fill('Compra clonada QA');
      await form.getByRole('button',{name:'Conferir parcelas'}).click();
      const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-purchases')),
        form.getByRole('button',{name:'Salvar previsão'}).click()]);
      const saved=await response.json();
      assert.equal(response.status(),201,JSON.stringify(saved));
      assert.notEqual(saved.purchase_id,ids.purchase);
      const [original,copy]=await page.evaluate(ids=>Promise.all(ids.map(id=>api(`/api/workspaces/${workspace}/card-purchase/${id}`))),
        [ids.purchase,saved.purchase_id]);
      assert(original.entry.realized&&!copy.entry.realized);
      assert.equal(copy.card_id,cardId);
      assert.equal(copy.original_cents,2489);
      assert.deepEqual(copy.allocations.map(row=>row.display_number),[2,3]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: resposta atrasada não abre clone em outro cartão, e nova previsão preserva parcelas e identidade própria.');
      return;
    }
    if(process.argv.includes('--manual-invoice-while-loading')){
      await page.locator('#show-cards').click();
      await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
      {
        await page.evaluate(()=>{
          const fetchInvoice=window.fetch;
          window.qaInvoiceRequests=[];
          window.fetch=(url,options)=>{
            if(!String(url).includes('/card-cycle/'))return fetchInvoice(url,options);
            const request={aborted:false};
            window.qaInvoiceRequests.push(request);
            if(window.qaInvoiceRequests.length===3)window.fetch=fetchInvoice;
            return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
              request.aborted=true;
              reject(options.signal.reason);
            },{once:true}));
          };
        });
        const newPurchase=page.locator('#new-card-purchase');
        const form=page.locator('#purchase-form');
        await newPurchase.click();
        await page.waitForFunction(()=>window.qaInvoiceRequests.length===1);
        await form.locator('[name=purchased]').evaluate(input=>{
          input.value='2026-06-10';
          input.dispatchEvent(new Event('input',{bubbles:true}));
        });
        await page.waitForFunction(()=>window.qaInvoiceRequests.length===2&&window.qaInvoiceRequests[0].aborted);
        await form.locator('#purchase-invoice-month-br').fill('08/2026');
        await page.waitForFunction(()=>window.qaInvoiceRequests.every(request=>request.aborted));
        await form.locator('[name=description]').fill('Competência manual com cancelamento QA');
        await form.locator('[name=amount]').fill('10,00');
        const [preview]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-purchase-preview')),
          form.getByRole('button',{name:'Conferir lançamento',exact:true}).click()]);
        assert.equal(preview.status(),200,await preview.text());
        assert.equal((await preview.json()).allocations[0].due.slice(0,7),'2026-08');
        const [committed]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-purchases')),
          form.getByRole('button',{name:'Salvar previsão',exact:true}).click()]);
        assert.equal(committed.status(),201,await committed.text());
        const saved=await committed.json();
        const entry=await page.evaluate(id=>api(`/api/workspaces/${workspace}/card-purchase/${id}`),saved.purchase_id);
        assert.equal(entry.allocations[0].due.slice(0,7),'2026-08');
        await page.waitForFunction(()=>!byId('new-card-purchase').disabled);
        await newPurchase.click();
        await page.waitForFunction(()=>window.qaInvoiceRequests.length===3);
        await form.getByRole('button',{name:'Cancelar',exact:true}).click();
        await page.waitForFunction(()=>window.qaInvoiceRequests.every(request=>request.aborted));
        await newPurchase.click();
        await page.waitForFunction(()=>Boolean(byId('purchase-form').elements.invoice_month.value));
        assert.deepEqual(errors,[]);
        console.log('APROVADO: data nova, fatura manual e fechamento cancelam cálculos antigos; a próxima abertura consulta normalmente.');
      }
      return;
    }
    if(process.argv.includes('--import-conference-finance-day')){
      await page.evaluate(account_id=>api('/api/workspaces/'+workspace+'/movements',{
        request_key:crypto.randomUUID(),account_id,description:'Recebimento conferência QA',
        amount:'31',kind:'income',day:'2026-10-08',
      }),bankId);
      await page.clock.setFixedTime(new Date('2026-11-27T02:00:00Z'));
      assert.equal(await page.evaluate(()=>new Date().getDate()),27);
      await page.locator('#import-statement').click();
      await page.locator('#import-account').selectOption(String(bankId));
      await page.locator('#import-file').setInputFiles({name:'conferencia-fuso-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('data;descricao;tipo;valor;conta;estado\n08/10/2026;Outro recebimento QA;receita;31,00;Banco teste local;realizado\n')});
      await page.locator('#import-preview-button').click();
      const row=page.locator('#import-preview tbody tr[data-line="2"]');
      const compare=row.getByRole('button',{name:'Comparar linha 2'});
      if(process.argv.includes('--mobile')){
        await page.locator('.import-list.import-scroll-section').waitFor();
        await page.setViewportSize({width:390,height:1000});
        await page.locator('.import-list.import-scroll-section').waitFor({state:'detached'});
        assert.equal(await page.locator('#import-preview thead').evaluate(header=>getComputedStyle(header).position),'sticky');
        await page.setViewportSize({width:390,height:800});
        await page.locator('.import-list.import-scroll-section').waitFor();
        await compare.tap();
      }else await compare.click();
      const dialog=page.locator('#import-comparison-dialog'),proof=dialog.locator('#import-comparison-proof');
      const reconcile=dialog.getByRole('button',{name:'Vincular e conciliar',exact:true});
      await reconcile.waitFor();
      await page.evaluate(()=>{
        const original=window.fetch;
        const calls=document.querySelector('#import-comparison-dialog').dataset;
        window.fetch=(url,options)=>{
          if(String(url).endsWith('/imports/candidates')){
            const days=JSON.parse(options.body).window_days;
            if(days===31||days===7){
              calls.lastHeldWindow=String(days);
              return new Promise((resolve,reject)=>{
                options.signal?.addEventListener('abort',()=>{
                  calls.lastAbortedWindow=String(days);
                  reject(options.signal.reason);
                },{once:true});
              });
            }
          }
          return original(url,options);
        };
      });
      const dateWindow=dialog.locator('#import-comparison-window');
      await dateWindow.selectOption('31');
      assert.equal(await dialog.getAttribute('data-last-held-window'),'31');
      await dateWindow.selectOption('0');
      assert.equal(await dialog.getAttribute('data-last-aborted-window'),'31');
      await reconcile.waitFor();
      await dateWindow.selectOption('7');
      await dialog.locator('#import-comparison-close').click();
      assert.equal(await dialog.getAttribute('data-last-aborted-window'),'7');
      if(process.argv.includes('--mobile'))await compare.tap();
      else await compare.click();
      await reconcile.waitFor();
      assert.equal(await proof.getAttribute('max'),'2026-11-26');
      await proof.evaluate(node=>{node.value='2026-11-27';});
      await reconcile.click();
      await dialog.getByText(/Informe uma data de conferência/).waitFor();
      const proofWrap=proof.locator('..');
      await proofWrap.locator('.month-br-picker').click();
      const proofCalendar=proofWrap.locator('.day-br-picker');
      assert(await proofCalendar.getByRole('button',{name:/, 27 de novembro/}).isDisabled());
      await proofCalendar.getByRole('button',{name:/, 26 de novembro/}).click();
      assert.equal(await proof.inputValue(),'2026-11-26');
      await reconcile.click();
      await row.getByRole('button',{name:'Remover escolha da linha 2'}).waitFor({state:'attached'});
      await page.locator('#import-comparison-done').click();
      await page.locator('#import-back').click();
      await page.clock.setFixedTime(new Date('2026-12-01T02:00:00Z'));
      await page.locator('#show-cards').click();
      await page.locator('#import-card-purchases').click();
      const month=page.locator('#import-invoice-month');
      await month.evaluate(node=>{node.value='';});
      await page.locator('#import-invoice-month-br').locator('..').locator('button.month-br-picker').click();
      const picker=page.locator('#import-invoice-month-picker');
      assert.equal(await picker.locator('select').inputValue(),'11');
      await picker.getByRole('button',{name:'Este mês',exact:true}).click();
      assert.equal(await month.inputValue(),'2026-11');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: conferência e competência do importador seguem Brasília nas viradas de dia e mês.');
      return;
    }
    if(process.argv.includes('--import-protect-pending-other-tab')){
      const second=await context.newPage();
      await second.goto(qa_url);
      await second.locator('#import-statement').click();
      await page.locator('#import-statement').click();
      await page.locator('#import-file').setInputFiles({name:'duas-abas-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('data;descricao;tipo;valor;conta;estado\n04/05/2026;DUAS ABAS QA;despesa;15,70;Banco teste local;realizado\n')});
      await page.locator('#import-preview-button').click();
      const commit=page.locator('#import-commit-button');
      await commit.waitFor();
      let posts=0,release,notify;
      const started=new Promise(resolve=>{notify=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/imports/commit',async route=>{posts++;notify();await held;await route.continue();});
      try{
        await commit.click();
        await started;
        const discard=second.locator('#import-recovery-discard');
        await discard.waitFor();
        await discard.click();
        await discard.click();
        await second.getByText('Aguarde a importação em andamento na outra aba antes de liberar um novo lote.',{exact:true}).waitFor();
        assert.equal(await second.locator('#import-preview-button').isDisabled(),true);
        assert(await second.evaluate(()=>Boolean(localStorage.getItem('terakron.import.pending:'+workspace))));
        release();
        await page.getByText(/Importação concluída: 1 lançamento/).waitFor();
        await discard.waitFor({state:'hidden'});
        assert.equal(posts,1);
        assert.equal(await second.evaluate(()=>localStorage.getItem('terakron.import.pending:'+workspace)),null);
      }finally{release();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a segunda aba não libera outro lote enquanto a primeira estiver gravando.');
      return;
    }
    if(process.argv.includes('--recover-import-after-reopen')||process.argv.includes('--recover-after-import-session')){
      const upload=page.locator('#import-statement');
      const previewButton=page.locator('#import-preview-button');
      const commit=page.locator('#import-commit-button');
      const recovery=page.locator('#import-recovery-check');
      await upload.click();
      await page.locator('#import-file').setInputFiles({name:'reconectar-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('data;descricao;tipo;valor;conta;estado\n04/05/2026;RECONECTAR QA;despesa;15,70;Banco teste local;realizado\n')});
      await page.route('**/imports/preview',route=>route.abort('failed'),{times:1});
      await previewButton.click();
      await page.getByText(/Não foi possível conectar ao TeraKron/).waitFor();
      await previewButton.click();
      await commit.waitFor();
      assert(await commit.isEnabled());
      if(process.argv.includes('--recover-after-import-session')){
        let notifyCommit,releaseCommit,receiptReads=0,posts=0;
        const commitStarted=new Promise(resolve=>{notifyCommit=resolve;});
        const commitGate=new Promise(resolve=>{releaseCommit=resolve;});
        const owner=await page.evaluate(()=>workspace);
        page.on('request',request=>{if(request.url().includes('/imports/result?'))receiptReads++;});
        await page.route('**/imports/commit',async route=>{
          posts++;
          const response=await route.fetch();
          notifyCommit(response.status());
          await commitGate;
          await route.fulfill({response});
        });
        try{
          await commit.click();
          assert.equal(await commitStarted,201);
          await page.evaluate(()=>byId('logout').click());
          await page.locator('#alias').fill(user);
          await page.locator('#password').fill(password);
          await page.locator('#access-submit').click();
    // A release matching the fixture may open its notice after the app shell.
    try{await page.getByRole('button',{name:'Fechar novidades'}).waitFor({state:'visible',timeout:3000});await page.getByRole('button',{name:'Fechar novidades'}).click();}catch{}
          await page.locator('#logout').waitFor();
          assert.equal(await page.evaluate(()=>workspace),owner);
          const saved=page.waitForResponse(r=>r.url().endsWith('/imports/commit'));
          releaseCommit();
          await (await saved).json();
          await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
          assert.equal(receiptReads,0);
          assert(await page.evaluate(owner=>Boolean(localStorage.getItem('terakron.import.pending:'+owner)),owner));
          await upload.click();
          await page.getByText(/Importação já concluída: 1 lançamento/).waitFor();
          assert.equal(await page.evaluate(owner=>localStorage.getItem('terakron.import.pending:'+owner),owner),null);
          assert.equal(receiptReads,1);
          assert.equal(posts,1);
        }finally{releaseCommit();}
        assert.deepEqual(errors,[]);
        console.log('APROVADO: reabrir a sessão preserva o recibo pendente; reabrir a importação consulta sem repetir a gravação.');
        return;
      }
      let posts=0,releaseFirstCheck,signalCheck;
      const firstCheckStarted=new Promise(resolve=>{signalCheck=resolve;});
      const firstCheckHeld=new Promise(resolve=>{releaseFirstCheck=resolve;});
      await page.route('**/imports/commit',async route=>{
        posts++;
        const response=await route.fetch();
        assert.equal(response.status(),201);
        await route.abort('failed');
      });
      await page.route(/\/imports\/result\?preview_id=/,async route=>{
        signalCheck();
        await firstCheckHeld;
        await route.fulfill({status:503,json:{error:'Consulta antiga indisponível no teste'}});
      },{times:1});
      try{
        await commit.click();
        await firstCheckStarted;
        assert(await recovery.isDisabled());
        await page.locator('#import-back').click();
        await upload.click();
        await page.getByText(/Importação já concluída: 1 lançamento/).waitFor();
        assert(await recovery.isHidden());
        assert.equal(posts,1);
        assert.equal(await page.evaluate(()=>localStorage.getItem('terakron.import.pending:'+workspace)),null);
      }finally{releaseFirstCheck();}
      assert.deepEqual(errors,[]);
      console.log('APROVADO: a prévia se recupera da queda e reabrir durante consulta recupera o recibo sem reenviar o lote.');
      return;
    }
    if(process.argv.includes('--import-warning-layout')){
      await page.locator('#menu-open').click();
      await page.locator('#main-menu').getByRole('link',{name:'Importar CSV / Excel'}).press('Enter');
      const preview=page.locator('#import-preview'),heading=page.locator('#import-destination-heading');
      const file=page.locator('#import-file'),generate=page.locator('#import-preview-button');
      async function generatePreview(name,text){
        await file.setInputFiles({name,mimeType:'text/csv',buffer:Buffer.from(text)});
        const response=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
        await generate.click();
        const result=await response;
        assert.equal(result.status(),200,await result.text());
        return result.json();
      }
      await page.getByRole('radio',{name:'Nubank · Cartão de crédito',exact:true}).check();
      await page.locator('#import-account').selectOption({label:'Cartão teste local · Cartão'});
      await page.locator('#import-invoice-month').evaluate(input=>{
        input.value='2026-03';input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const payload=await generatePreview('fatura-aviso-qa.csv','date,title,amount\n'+
        '2026-03-05,Compra válida QA,25.70\n2026-04-29,Compra fora da fatura QA,64.94\n');
      assert(!payload.rows[0].errors.length&&payload.rows[1].errors.length);
      assert.equal(await heading.textContent(),'Cartão');
      const warning=preview.locator('tbody tr[data-line="3"] + .import-warning-row > td');
      const valid=preview.locator('tr[data-line="2"] input'), invalid=preview.locator('tr[data-line="3"] input');
      assert(await valid.isChecked()&&await invalid.isDisabled());
      await warning.waitFor();
      assert.match(await warning.textContent(),/Fatura|fatura/);
      assert.equal(await page.locator('#import-filter-count').textContent(),'Exibindo 2 de 2 linhas');
      const geometry=()=>warning.evaluate(cell=>{
        const table=cell.closest('table');
        return {span:cell.colSpan,count:[...table.tHead.rows[0].cells].filter(th=>getComputedStyle(th).display!=='none').length,
          width:cell.getBoundingClientRect().width,table:table.getBoundingClientRect().width};
      });
      let measured=await geometry();
      assert.equal(measured.span,measured.count);
      assert(Math.abs(measured.width-measured.table)<2,JSON.stringify(measured));
      await page.locator('#import-search').fill('Compra válida QA');
      assert(await warning.isHidden());
      await page.locator('#import-search').fill('anterior');
      assert(await warning.isVisible());
      assert.equal(await page.locator('#import-filter-count').textContent(),'Exibindo 1 de 2 linhas');
      await page.locator('#import-search').clear();
      if(!process.argv.includes('--mobile')){
        const fatura=preview.locator('th[data-import-field=mes_fatura]');
        assert.match(await fatura.textContent(),/^Fatura/);
        assert(await heading.locator('..').getByRole('button',{name:'Filtrar por Cartão nas linhas carregadas'}).isVisible());
        const sizes=await preview.evaluate(area=>{
          const row=area.querySelector('tr[data-line="2"]');
          return {root:parseFloat(getComputedStyle(document.documentElement).fontSize),
            data:parseFloat(getComputedStyle(row.cells[2]).fontSize),
            description:parseFloat(getComputedStyle(row.cells[3]).fontSize),
            amount:parseFloat(getComputedStyle(row.cells[10]).fontSize)};
        });
        assert(Math.abs(sizes.data-(.76*sizes.root-4/3))<.06,JSON.stringify(sizes));
        assert(Math.abs(sizes.description-sizes.data-4/3)<.06&&sizes.description===sizes.amount);
        const contact=preview.locator('tr[data-line="2"] td[data-import-field=pessoa]');
        const center=await contact.locator('.import-empty').evaluate(button=>{
          const range=document.createRange();range.selectNodeContents(button);
          const text=range.getBoundingClientRect(),cell=button.closest('td').getBoundingClientRect();
          return (text.left+text.right-cell.left-cell.right)/2;
        });
        assert(Math.abs(center)<1.5,`Traço deslocado: ${center}`);
        assert(await contact.getByRole('button',{name:'Adicionar contato da linha 2'}).isVisible());
        await preview.getByRole('button',{name:'Configurar colunas'}).click();
        const columns=page.getByRole('dialog',{name:'Colunas da página'});
        await columns.getByRole('checkbox',{name:'Fatura',exact:true}).uncheck();
        await columns.getByRole('button',{name:'Aplicar',exact:true}).click();
        assert(await fatura.isHidden());
        await page.waitForFunction(()=>{
          const cell=document.querySelector('.import-warning-row > td');
          const headers=cell.closest('table').tHead.rows[0].cells;
          return cell.colSpan===[...headers].filter(th=>getComputedStyle(th).display!=='none').length;
        });
        measured=await geometry();
        assert(Math.abs(measured.width-measured.table)<2,JSON.stringify(measured));
      }
      await page.locator('#import-setup > summary').click();
      await page.getByRole('radio',{name:'Modelo TeraKron · Conta corrente'}).check();
      await page.locator('#import-account').selectOption(String(bankId));
      await generatePreview('extrato-aviso-qa.csv','Data;Descrição;Tipo;Valor\n04/03/2026;Despesa QA;Despesa;12,30\n');
      assert.equal(await heading.textContent(),'Conta');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: avisos de importação ocupam a linha, seguem filtros, preservam tiques, fonte compacta e cabeçalhos Conta/Cartão/Fatura.');
      return;
    }
    if(process.argv.includes('--import-menu-keep-setup')||process.argv.includes('--help-keeps-import')){
      const menu=page.locator('#main-menu');
      const file=page.locator('#import-file');
      const source=page.locator('#import-source');
      const account=page.locator('#import-account');
      const profile=page.getByRole('radio',{name:'Modelo TeraKron · Conta corrente'});
      async function navigate(label){
        await page.locator('#menu-open').click();
        await menu.getByRole('link',{name:label,exact:true}).press('Enter');
      }
      await navigate('Importar CSV / Excel');
      await profile.check();
      await account.selectOption(String(bankId));
      await file.setInputFiles({name:'continuar-menu-qa.csv',mimeType:'text/csv',buffer:Buffer.from(
        'Data;Descrição;Tipo;Valor;Conta;Status\n04/05/2026;PRIMEIRA LINHA QA;Despesa;21,50;;Realizado\n05/05/2026;SEGUNDA LINHA QA;Despesa;7,10;;Realizado\n')});
      await source.fill('Identificação escolhida no teste');
      if(process.argv.includes('--help-keeps-import')){
        const help=page.locator('#app-help-dialog');
        const importPage=page.locator('#import-dialog');
        const openHelp=async()=>{
          await navigate('Ajuda');
          await help.waitFor();
          assert(await importPage.isVisible());
          await page.keyboard.press('Escape');
          await help.waitFor({state:'hidden'});
          assert(await importPage.isVisible());
          assert(await page.locator('#menu-open').evaluate(button=>button===document.activeElement));
        };
        await openHelp();
        assert.equal(await source.inputValue(),'Identificação escolhida no teste');
        await page.locator('#import-preview-button').click();
        const rows=page.locator('#import-preview tbody input[type=checkbox]');
        await rows.nth(1).waitFor();
        await rows.nth(1).uncheck();
        await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
        const draft=page.locator('#correction-descricao');
        await draft.fill('Descrição ainda em revisão QA');
        await openHelp();
        assert.equal(await draft.inputValue(),'Descrição ainda em revisão QA');
        assert(await rows.nth(0).isChecked()&&!await rows.nth(1).isChecked());
        assert.deepEqual(errors,[]);
        console.log('APROVADO: Ajuda pelo menu mantém o arquivo, os tiques, o rascunho e o foco da importação.');
        return;
      }
      await navigate('Orçamento mensal');
      assert(await file.isHidden());
      await navigate('Importar CSV / Excel');
      await file.waitFor();
      assert.equal(await file.evaluate(node=>node.files[0]?.name),'continuar-menu-qa.csv');
      assert.equal(await source.inputValue(),'Identificação escolhida no teste');
      assert.equal(await account.inputValue(),String(bankId));
      assert(await profile.isChecked());
      const generate=page.locator('#import-preview-button');
      let signal,release;
      const started=new Promise(resolve=>{signal=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/imports/preview',async route=>{signal();await held;await route.continue();},{times:1});
      try{
        await generate.click();
        await started;
        await navigate('Orçamento mensal');
        await navigate('Importar CSV / Excel');
        await file.waitFor();
        assert(await generate.isDisabled());
        assert.equal(await file.evaluate(node=>node.files[0]?.name),'continuar-menu-qa.csv');
      }finally{release();}
      await generate.click();
      const rows=page.locator('#import-preview tbody input[type=checkbox]');
      await rows.nth(1).waitFor();
      assert(await rows.nth(1).isChecked());
      await rows.nth(1).uncheck();
      await navigate('Faturas de cartão');
      assert(await page.locator('#cards-view').isVisible());
      await navigate('Importar CSV / Excel');
      await rows.nth(1).waitFor();
      assert(await rows.nth(0).isChecked());
      assert.equal(await rows.nth(1).isChecked(),false);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: o menu, inclusive pelo teclado, conserva arquivo e configuração antes da prévia e mantém tiques depois dela.');
      return;
    }
    if (process.argv.includes('--account-bank-icons')) {
      await page.evaluate(async () => {
        for(const name of ['B_Bradesco','Banco Itaú QA','Bradesco Itaú']) {
          await api('/api/workspaces/'+workspace+'/accounts',{request_key:crypto.randomUUID(),name,
            initial_day:'2026-01-01',amount:'500',account_type:'checking'});
        }
      });
      await page.locator('#menu-open').click();
      await page.locator('#main-menu').getByRole('link',{name:'Contas',exact:true}).click();
      const catalog=page.locator('#account-catalog-dialog');
      const branded=catalog.locator('li').filter({hasText:'B_Bradesco'});
      const logo=branded.locator('img.account-bank-icon');
      await logo.waitFor();
      await page.waitForFunction(()=>document.querySelector('#account-catalog-items img')?.naturalWidth===96);
      assert.equal(await logo.getAttribute('src'),'/bank-logos/bradesco.png');
      assert.equal(await catalog.locator('li').filter({hasText:'Banco Itaú QA'}).locator('img').getAttribute('src'),'/bank-logos/itau.png');
      assert.equal(await catalog.locator('li').filter({hasText:'Bradesco Itaú'}).locator('svg[data-icon="bank"]').count(),1);
      await branded.getByRole('button',{name:'Editar cadastro da conta B_Bradesco'}).click();
      const form=page.locator('#account-form');
      const name=form.locator('[name=name]');
      await name.fill('Banco ITAU novo');
      assert.match(await form.locator('#account-bank-detection').textContent(),/Banco identificado · Itaú/);
      await name.fill('Conta comum');
      assert.match(await form.locator('#account-bank-detection').textContent(),/Ícone genérico/);
      await page.setViewportSize({width:390,height:700});
      assert(await page.locator('#account-dialog').evaluate(node=>node.getBoundingClientRect().right<=innerWidth));
      await form.getByRole('button',{name:'Cancelar',exact:true}).click();
      const saved=await page.evaluate(id=>api('/api/workspaces/'+id+'/accounts'),await page.evaluate(()=>workspace));
      assert(saved.some(account=>account.name==='B_Bradesco'&&account.cents===50000));
      assert.deepEqual(errors,[]);
      console.log('APROVADO: ícones oficiais locais, identificação no cadastro, fallback e edição cancelada sem alteração de saldo.');
      return;
    }
    if (process.argv.includes('--menu-new-tab')) {
      const menu = page.locator('#main-menu');
      await page.locator('#menu-open').click();
      const link = menu.getByRole('link',{name:'Faturas de cartão'});
      assert.equal(await link.getAttribute('href'),'#menu-cards');
      await link.click({button:'right'});
      assert(await menu.isVisible());
      assert(await page.locator('#ledger-view').isVisible());
      await page.keyboard.press('Escape');
      if (await menu.isHidden()) await page.locator('#menu-open').click();
      const openDestination = async label => {
        const [newTab] = await Promise.all([
          page.context().waitForEvent('page'),
          menu.getByRole('link',{name:label,exact:true}).click({modifiers:['Control']}),
        ]);
        return newTab;
      };
      const cardsTab = await openDestination('Faturas de cartão');
      await cardsTab.locator('#cards-view').waitFor({state:'visible'});
      assert(await cardsTab.locator('#access').isHidden());
      assert(await page.locator('#ledger-view').isVisible());
      await cardsTab.close();
      const importTab = await openDestination('Importar CSV / Excel');
      await importTab.locator('#import-dialog').waitFor({state:'visible'});
      assert(await page.locator('#import-dialog').isHidden());
      await importTab.close();
      await menu.getByRole('link',{name:'Orçamento mensal'}).press('Enter');
      await page.locator('#budget-view').waitFor({state:'visible'});
      assert(await menu.isHidden());
      assert.equal(await menu.getByRole('button',{name:'Sair',exact:true,includeHidden:true}).count(),1);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: menu com botão direito, nova aba autenticada em Cartões e Importação, navegação por teclado.');
      return;
    }
    await page.reload();
    if (process.argv.includes('--reload-view')) {
      const cardOptions=page.locator('#card-select option');
      await page.getByRole('button',{name:'Cartões',exact:true}).click();
      await cardOptions.filter({hasText:'Cartão teste local'}).waitFor({state:'attached'});
      const setMonth=(selector,month)=>page.locator(selector).evaluate((field,month)=>{
        field.value=month;
        field.dispatchEvent(new Event('change',{bubbles:true}));
      },month);
      const checkCard=page.waitForResponse(response=>response.url().includes('/card-statement/')&&response.url().includes('month=2026-08'));
      await setMonth('#card-invoice-month','2026-08');
      await checkCard;
      let sessionRelease, sessionStarted;
      const held=new Promise(resolve=>{sessionRelease=resolve;});
      const requested=new Promise(resolve=>{sessionStarted=resolve;});
      await page.route('**/api/beta/session',async route=>{sessionStarted();await held;await route.continue();},{times:1});
      await page.reload({waitUntil:'domcontentloaded'});
      await requested;
      for(const id of ['notice','access','workspace']) assert(await page.locator('#'+id).isHidden(),id);
      const resumed=page.waitForResponse(response=>response.url().endsWith('/api/beta/session'));
      sessionRelease();
      assert.equal((await resumed).status(),200,'A sessão do navegador continua válida.');
      await page.locator('#cards-view').waitFor();
      await cardOptions.filter({hasText:'Cartão teste local'}).waitFor({state:'attached'});
      assert.equal(await page.locator('#card-select').inputValue(),String(cardId));
      assert.equal(await page.locator('#card-invoice-month').inputValue(),'2026-08');
      assert(await page.locator('#ledger-view').isHidden());
      const sessionRoute='**/api/beta/session';
      await page.route(sessionRoute,route=>route.fulfill({status:503,json:{
        error:'Consulta temporariamente indisponível.',code:'901',reference:'2b2747191c1405f6'
      }}));
      await page.reload();
      await page.getByText(/Não foi possível confirmar a sessão.*Referência: 2b2747191c1405f6/).waitFor();
      assert(await page.locator('#access').isHidden());
      await page.unroute(sessionRoute);
      await page.reload();
      await page.locator('#cards-view').waitFor();
      assert.equal(await page.locator('#card-invoice-month').inputValue(),'2026-08');
      if(process.argv.includes('--session-reference-only')){
        assert.deepEqual(errors,[]);
        console.log('APROVADO: falha transitória mostra referência e a próxima recarga retoma a fatura anterior.');
        return;
      }
      await page.locator('#show-budget').click();
      await setMonth('#budget-month','2026-07');
      await page.reload();
      await page.locator('#budget-view').waitFor();
      assert.equal(await page.locator('#budget-month').inputValue(),'2026-07');
      await page.getByRole('button',{name:'Extrato',exact:true}).click();
      await page.locator('#filter-account').selectOption(String(bankId));
      await setMonth('#month','2026-09');
      await page.reload();
      await page.locator('#filter-account option').filter({hasText:'Banco teste local'}).waitFor({state:'attached'});
      assert.equal(await page.locator('#filter-account').inputValue(),String(bankId));
      assert.equal(await page.locator('#month').inputValue(),'2026-09');
      await page.locator('#import-statement').click();
      await page.locator('#import-dialog').waitFor();
      await page.reload();
      await page.locator('#import-dialog').waitFor();
      assert(await page.locator('#access').isHidden());
      await page.locator('#import-back').click();
      await page.locator('#logout').click();
      await page.locator('#access').waitFor();
      await page.reload();
      await page.locator('#access').waitFor();
      assert(await page.locator('#workspace').isHidden());
      assert.deepEqual(errors,[]);
      console.log('APROVADO: recarga preserva Cartões, mês, Orçamento, Extrato e Importação. Login só aparece sem sessão.');
      return;
    }
    const retryHistory=process.argv.includes('--temporary-history-failure');
    const historyMatches=(url,scope)=>url.pathname.endsWith('/import-history')&&
      (url.searchParams.get('scope')||'ledger')===(scope||'ledger');
    async function failHistoryOnce(scope){
      let failed;
      const failure=new Promise(resolve=>{failed=resolve;});
      await page.route(url=>historyMatches(url,scope),async route=>{
        await route.fulfill({status:503,contentType:'application/json',body:'{"error":"Indisponível temporariamente."}'});
        failed();
      },{times:1});
      return ()=>failure;
    }
    async function retryHistoryFromEditor(scope,box){
      await page.waitForFunction(()=>document.querySelector('#import-classification-suggestions').hidden);
      const response=page.waitForResponse(r=>historyMatches(new URL(r.url()),scope)&&r.status()===200);
      for(let i=0;i<15&&await box.isHidden();i++){
        await page.locator('#correction-descricao').dispatchEvent('input');
        await new Promise(resolve=>setTimeout(resolve,150));
      }
      assert.equal((await response).status(),200);
    }
    if (process.argv.includes('--import-history-similarity')) {
      await page.evaluate(async()=>{
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{request_key:crypto.randomUUID(),...data});
        const other=(await post('accounts',{name:'Outra conta de histórico QA',initial_day:'2026-01-01',
          amount:'100',account_type:'checking'})).id;
        const category=(await post('categories',{name:'Categoria da outra conta QA',kind:'expense'})).id;
        await post('movements',{account_id:other,description:'COMPRA CENTRAL MERCADO 0145',amount:'45.98',
          kind:'expense',day:'2026-10-09',category_id:category});
      });
      await page.locator('#filter-account option').filter({hasText:'Banco teste local'}).waitFor({state:'attached'});
      const failure=retryHistory?await failHistoryOnce(''):null;
      const file={
        name:'classificacao-ficticia.csv',mimeType:'text/csv',buffer:Buffer.from([
          'data;descricao;tipo;valor;conta;estado',
          '10/10/2026;COMPRA CENTRAL MERCADO 0145;Despesa;45,98;Banco teste local;Realizado',
        ].join('\n')),
      };
      const openImport=async()=>{
        await page.locator('#import-statement').click();
        await page.locator('#import-account').selectOption(String(bankId));
        await page.locator('#import-file').setInputFiles(file);
        await page.locator('#import-preview-button').click();
      };
      await openImport();
      if(process.argv.includes('--import-history-cancel')){
        await page.evaluate(()=>{
          const fetchOriginal=window.fetch;
          window.fetch=(resource,options)=>{
            if(!window.qaImportHistoryStarted&&String(resource).includes('/import-history?scope=ledger')){
              window.qaImportHistoryStarted=true;
              return new Promise((resolve,reject)=>options.signal?.addEventListener('abort',()=>{
                window.qaImportHistoryCancelled=true;
                reject(options.signal.reason);
              },{once:true}));
            }
            return fetchOriginal(resource,options);
          };
        });
        await page.getByRole('button',{name:'Corrigir linha 2'}).click();
        await page.waitForFunction(()=>window.qaImportHistoryStarted);
        const editor=page.locator('#entry-dialog');
        await editor.getByRole('button',{name:'Cancelar',exact:true}).click();
        await editor.waitFor({state:'hidden'});
        await page.locator('#import-dialog > .actions .cancel').click();
        await page.waitForFunction(()=>window.qaImportHistoryCancelled);
        assert.ok(await page.locator('#import-dialog').isVisible());
        assert.equal(await page.locator('#import-setup').evaluate(el=>el.open),true);
        assert.equal(await page.locator('#import-file').evaluate(el=>el.files[0]?.name),file.name);
        await page.locator('#import-preview-button').click();
      }
      const historyResponse=retryHistory?null:page.waitForResponse(r=>historyMatches(new URL(r.url()),''));
      await page.getByRole('button',{name:'Corrigir linha 2'}).click();
      const box=page.locator('#import-classification-suggestions');
      if(failure){await failure();await retryHistoryFromEditor('',box);}
      if(historyResponse){
        const result=await historyResponse;
        assert.equal(new URL(result.url()).searchParams.get('account_id'),String(bankId));
        const rows=await result.json();
        assert(rows.length&&rows.every(row=>row.account_id===bankId));
      }
      await box.getByRole('button',{name:/Alimentação QA.*Mercado QA.*Central QA/}).waitFor();
      assert.doesNotMatch(await box.innerText(),/Categoria da outra conta QA/);
      await page.locator('#correction-pessoa').fill('Contato digitado');
      await box.getByRole('button',{name:/Alimentação QA.*Mercado QA.*Central QA/}).click();
      assert.equal(await page.locator('#correction-categoria').inputValue(),'Alimentação QA');
      assert.equal(await page.locator('#correction-subcategoria').inputValue(),'Mercado QA');
      assert.equal(await page.locator('#correction-pessoa').inputValue(),'Contato digitado');
      assert.match(await page.locator('#correction-valor').inputValue(),/45[,.]98/);
      assert(await page.locator('#import-commit-button').isDisabled());
      const [review] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith('/imports/preview')),
        page.getByRole('button',{name:'Aplicar e conferir',exact:true}).click(),
      ]);
      const revised = (await review.json()).rows[0];
      assert.equal(revised.classification,'Alimentação QA / Mercado QA');
      assert.equal(revised.cents,4598);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: revisão bancária sugere por termos reordenados e preserva contato digitado e valor.');
      return;
    }
    await page.getByRole('button',{name:'Cartões',exact:true}).click();
    await page.locator('#card-select option').filter({hasText:'Cartão teste local'}).waitFor({state:'attached'});
    await page.locator('#card-select').selectOption(String(cardId));
    if(process.argv.includes('--card-opening-paste')){
      await page.locator('#new-card').click();
      const form=page.locator('#card-form');
      const field=name=>form.locator('[name="'+name+'"]');
      const due=field('opening_due');
      const dueLabel=form.locator('label').filter({hasText:'Vencimento da dívida inicial'});
      const paste=async (text,name='initial_balance')=>field(name).evaluate((input,text)=>{
        input.focus();
        input.select();
        const clipboard=new DataTransfer();
        clipboard.setData('text/plain',text);
        input.dispatchEvent(new ClipboardEvent('paste',{clipboardData:clipboard,bubbles:true,cancelable:true}));
      },text);
      await field('name').fill('Cartão com abertura revisada QA');
      await field('limit').fill('1000,00');
      await field('closing_day').fill('10');
      await field('due_day').fill('20');
      assert(await dueLabel.isHidden());
      await paste('-R$ 120,50');
      assert.equal(await field('initial_balance').evaluate(input=>[input.value,input.validationMessage].join('|')),'-120,50|');
      assert(await dueLabel.isVisible(),JSON.stringify(await due.evaluate(input=>input.closest('label').outerHTML)));
      await due.evaluate(input=>{input.value='2026-12-20';input.dispatchEvent(new Event('change',{bubbles:true}));});
      const quote=async()=>{
        const [reply]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/card-preview')),
          form.getByRole('button',{name:'Conferir prévia',exact:true}).click()]);
        assert.equal(reply.status(),200,await reply.text());
        await form.getByRole('button',{name:'Confirmar cartão',exact:true}).waitFor();
        return await reply.json();
      };
      assert.equal((await quote()).opening.dues[0].cents,12050);
      await paste('R$ 50,00');
      assert(await dueLabel.isHidden());
      assert.equal(await due.inputValue(),'');
      const credit=await quote();
      assert.equal(credit.opening.credit_cents,5000);
      assert.deepEqual(credit.opening.dues,[]);
      await paste('−R$ 30,00');
      assert(await dueLabel.isVisible());
      assert.equal(await field('initial_balance').inputValue(),'-30,00');
      assert.equal(await due.inputValue(),'');
      assert(await form.getByRole('button',{name:'Conferir prévia',exact:true}).isVisible());
      const limit=await field('limit').inputValue();
      await paste('−R$ 10,00','limit');
      assert.equal(await field('limit').inputValue(),limit);
      assert(await field('limit').evaluate(input=>!input.validity.valid));
      await form.getByRole('button',{name:'Cancelar',exact:true}).click();
      assert.deepEqual(errors,[]);
      console.log('APROVADO: vencimento da dívida acompanha o saldo colado, remove a data antiga e invalida a prévia anterior.');
      return;
    }
    if(process.argv.includes('--shared-card-series')){
      const purchase=page.locator('#purchase-dialog');
      await page.locator('#new-card-purchase').click();
      await purchase.locator('[name=repetition]').selectOption('fixed');
      await purchase.locator('[name=end_mode]').selectOption('endless');
      await purchase.locator('[name=description]').fill('Série fixa no formulário comum QA');
      await purchase.locator('[name=purchased]').fill('2026-04-15');
      await purchase.locator('[name=amount]').fill('24,90');
      await purchase.getByRole('button',{name:'Conferir recorrência',exact:true}).click();
      await purchase.locator('#purchase-allocations li').nth(11).waitFor();
      await purchase.getByRole('button',{name:'Salvar previsão',exact:true}).click();
      await purchase.waitFor({state:'hidden'});
      await page.getByRole('button',{name:'Editar compra pela descrição Série fixa no formulário comum QA',exact:true}).click();
      assert(await purchase.locator('[name=repetition]').isDisabled());
      assert(await purchase.locator('[name=amount_mode]').isHidden());
      await purchase.locator('[name=scope]').selectOption('future');
      await purchase.locator('[name=amount]').fill('26,10');
      await purchase.getByRole('button',{name:'Conferir alterações',exact:true}).click();
      await purchase.getByRole('button',{name:'Confirmar alterações',exact:true}).click();
      await purchase.waitFor({state:'hidden'});
      const series=page.locator('#card-statement tr[data-invoice-row]').filter({hasText:'Série fixa no formulário comum QA'});
      await series.waitFor();
      assert.match(await series.innerText(),/26,10/);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: recorrência fixa conserva o escopo de edição e as próximas previstas no formulário comum.');
      return;
    }
    if(process.argv.includes('--shared-card-form')){
      const reuseCase=process.argv.includes('--reuse-card-part');
      const holder=reuseCase?await page.evaluate(async card=>{
        const list=await api(`/api/workspaces/${workspace}/card-members/${card}`);
        return list.find(member=>member.kind==='main').name;
      },cardId):'';
      const modal=page.locator('#purchase-dialog');
      const purchase=modal.locator('#purchase-form');
      const field=name=>purchase.locator('[name="'+name+'"]');
      const submit=(route,button)=>Promise.all([
        page.waitForResponse(res=>res.url().endsWith(route)),
        modal.getByRole('button',{name:button,exact:true}).click(),
      ]).then(async ([res])=>{
        const data=await res.json();
        assert(res.ok(),JSON.stringify(data));
        return data;
      });
      await page.locator('#new-card-purchase').click();
      await modal.getByRole('heading',{name:'Novo lançamento no cartão'}).waitFor();
      await field('repetition').selectOption('installment');
      assert(await field('amount_mode').isVisible());
      await modal.getByRole('button',{name:'Cancelar',exact:true}).click();

      await page.locator('#import-card-purchases').click();
      await page.locator('#import-file').setInputFiles({
        name:'parcelas-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from(reuseCase
          ?`data;tipo;descricao;valor;estado;titular\n04/05/2026;despesa;ASSINATURA FICTÍCIA 7/12;24,90;realizado;${holder}\n05/05/2026;despesa;OUTRA COMPRA FICTÍCIA 3/3;10,25;realizado;${holder}\n`
          :'date,title,amount\n2026-05-04,ASSINATURA FICTÍCIA 7/12,24.90\n2026-05-05,OUTRA COMPRA FICTÍCIA 3/3,10.25\n'),
      });
      await page.locator('#import-preview-button').click();
      const selected=page.locator('#import-preview tbody input[type=checkbox][data-line]');
      await selected.nth(1).waitFor();
      assert.deepEqual(await selected.evaluateAll(items=>items.map(item=>item.checked)),[true,true]);
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      await modal.getByRole('heading',{name:'Revisar lançamento importado no cartão'}).waitFor();
      const suggestedInstallments=modal.getByRole('checkbox',{name:/Criar parcelas futuras/});
      await field('repetition').selectOption('installment');
      await field('installments').fill('9');
      await field('first_installment').fill('4');
      await field('amount_mode').selectOption('total');
      await suggestedInstallments.check();
      await suggestedInstallments.uncheck();
      assert.equal(await field('repetition').inputValue(),'installment');
      assert.equal(await field('installments').inputValue(),'9');
      assert.equal(await field('first_installment').inputValue(),'4');
      assert.equal(await field('amount_mode').inputValue(),'total');
      await suggestedInstallments.check();
      assert.equal(await field('amount_mode').inputValue(),'installment');
      assert.equal(await field('installments').inputValue(),'12');
      assert.equal(await field('first_installment').inputValue(),'7');
      if(process.argv.includes('--review-installment-source')){
        await field('description').fill('Descrição corrigida sem numeração QA');
        await field('installments').fill('11');
        const invalid=await submit('/imports/preview','Aplicar e conferir');
        assert.match(invalid.rows[0].errors.join(' '),/Confira as parcelas identificadas no arquivo/);
        await modal.getByText(/Confira as parcelas identificadas no arquivo/).waitFor();
        assert.equal(await modal.getByRole('checkbox',{name:/Criar parcelas futuras/}).count(),1);
        await modal.getByRole('button',{name:'Cancelar',exact:true}).click();
        await modal.waitFor({state:'hidden'});
        await page.locator('#import-filter').selectOption('valid');
        await page.locator('#import-search').fill('OUTRA COMPRA');
        const row=page.locator('#import-preview tbody tr[data-line="2"]');
        const columnFilter=page.locator('#import-preview').getByRole('button',{name:/Filtrar por Descrição/});
        await columnFilter.press('Enter');
        const columnQuery=page.locator('#import-preview thead .column-query:visible');
        await columnQuery.fill('OUTRA COMPRA');
        assert(await row.isVisible(),'A linha que perdeu a seleção deve continuar acessível.');
        assert(await row.getByRole('button',{name:'Corrigir linha 2',exact:true}).isVisible());
        assert.equal(await page.locator('#import-commit-button').isDisabled(),true);
        await row.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
        await field('installments').fill('12');
        const corrected=await submit('/imports/preview','Aplicar e conferir');
        assert.deepEqual(corrected.rows[0].errors,[]);
        assert.equal(corrected.rows[0].description,'Descrição corrigida sem numeração QA 7/12');
        assert.equal(corrected.rows[0].planned_installment_count,5);
        assert.equal(corrected.rows[0].cents,2490);
        await modal.waitFor({state:'hidden'});
        assert(await row.isVisible(),'A linha reparada deve ficar visível até a nova seleção.');
        await row.locator('input[data-line]').check();
        assert.equal(await row.isVisible(),false,'Depois da seleção, os filtros originais voltam a valer.');
        await page.locator('#import-search').fill('');
        const [saved]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/commit')),
          page.getByRole('button',{name:'Importar selecionados'}).click()]);
        const receipt=await saved.json();
        assert.equal(saved.status(),201,JSON.stringify(receipt));
        assert.equal(receipt.records[0].planned_installments.length,5);
        assert.equal(receipt.records[0].planned_installments[0].due,'2026-06-20');
        console.log('APROVADO: descrição manual preserva a parcela do arquivo e linha bloqueada continua visível até corrigir e selecionar.');
        return;
      }
      const preview=await submit('/imports/preview','Aplicar e conferir');
      assert.equal(preview.rows[0].cents,2490,JSON.stringify(preview.rows[0]));
      assert.equal(preview.rows[0].card_committed_cents,2490);
      assert.equal(preview.rows[0].planned_installment_count,5);
      await modal.waitFor({state:'hidden'});
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      assert(await modal.getByRole('checkbox',{name:/Criar parcelas futuras/}).isChecked());
      await modal.getByRole('button',{name:'Cancelar',exact:true}).click();
      await modal.waitFor({state:'hidden'});
      assert.deepEqual(await selected.evaluateAll(items=>items.map(item=>item.checked)),[true,true]);
      const [received]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/commit')),
        page.getByRole('button',{name:'Importar selecionados'}).click()]);
      const receipt=await received.json();
      assert.equal(received.status(),201,JSON.stringify(receipt));
      assert.deepEqual(receipt.records.map(record=>record.line),[2,3]);
      const purchaseId=receipt.records[0].purchase_id;
      assert.equal(receipt.records[1].planned_installments,undefined);
      const future=receipt.records[0].planned_installments[0];
      assert.equal(receipt.records[0].planned_installments.length,5);
      assert.equal(future.due,'2026-06-20');
      await page.waitForFunction(()=>document.querySelector('#import-message').textContent.includes('Importação concluída'));
      await page.locator('#import-back').click();
      await page.locator('#card-invoice-month').fill('2026-05');
      await page.locator('#card-invoice-month').dispatchEvent('change');
      const standalone=page.getByRole('button',{name:'Editar compra pela descrição OUTRA COMPRA FICTÍCIA 3/3',exact:true});
      await standalone.waitFor();
      assert.equal(await standalone.evaluate(button=>button.closest('tr').querySelector('.invoice-mobile').textContent),'Parcela 3/3');
      if(!process.argv.includes('--mobile')){
        await page.getByRole('button',{name:'Ver parcelas de ASSINATURA FICTÍCIA 7/12',exact:true}).click();
        const schedule=page.locator('#card-purchase-schedule-dialog');
        await schedule.getByRole('heading',{name:'Faturas da compra'}).waitFor();
        const parts=await schedule.locator('tbody tr td:first-child').allTextContents();
        assert.deepEqual(parts,['7/12','8/12','9/12','10/12','11/12','12/12']);
        await page.keyboard.press('Escape');
        const history=page.locator('#card-purchase-history');
        await page.locator('#card-consultations [aria-controls="card-purchase-history"]').click();
        const imported=history.locator('tbody tr').filter({hasText:'ASSINATURA FICTÍCIA 7/12'});
        await imported.waitFor({state:'attached'}).catch(async error=>{
          throw new Error('Histórico não carregado: '+await page.locator('#card-message').textContent(),{cause:error});
        });
        assert.equal(await imported.locator('td:nth-child(4)').textContent(),'7/12');
        await page.locator('#card-consultations [aria-controls="card-statement-panel"]').click();
      }
      await page.getByRole('button',{name:'Editar compra pela descrição ASSINATURA FICTÍCIA 7/12',exact:true}).click();
      await modal.getByRole('heading',{name:'Editar lançamento no cartão'}).waitFor();
      assert(await field('amount_mode').isHidden());
      assert.equal(await field('repetition').inputValue(),'single');
      assert.equal(await modal.locator('#purchase-amount-label').textContent(),'Valor da parcela (R$)');
      assert(await modal.getByRole('button',{name:'Créditos da compra'}).isVisible());
      await field('amount').fill('26,10');
      const quote=await submit('/card-purchase-edit-preview','Conferir alterações');
      assert.deepEqual(quote.allocations.map(part=>part.cents),[2610]);
      await submit('/card-purchase-edit','Confirmar alterações');
      await modal.waitFor({state:'hidden'});
      const saved=await page.evaluate(id=>api('/api/workspaces/'+workspace+'/card-purchase/'+id),purchaseId);
      assert.equal(saved.original_cents,2610);
      assert.deepEqual(saved.imported_part,{number:7,total:12});
      const forecast=await page.evaluate(id=>api('/api/workspaces/'+workspace+'/card-purchase/'+id),future.purchase_id);
      assert.equal(forecast.entry.realized,false);
      assert.equal(forecast.entry.cents,2490);
      assert.deepEqual(forecast.imported_part,{number:8,total:12});
      if(reuseCase){
        await page.locator('#import-card-purchases').click();
        await page.locator('#import-file').setInputFiles({name:'seguinte-qa.csv',mimeType:'text/csv',
          buffer:Buffer.from(`data;tipo;descricao;valor;estado;titular;mes_fatura\n04/05/2026;despesa;ASSINATURA FICTÍCIA 8/12;24,90;realizado;${holder};06/2026\n05/06/2026;despesa;Outra linha do lote QA;3,15;realizado;${holder};06/2026\n`)});
        const [previewResponse]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
          page.locator('#import-preview-button').click()]);
        const nextPreview=await previewResponse.json();
        assert.equal(previewResponse.status(),200,JSON.stringify(nextPreview));
        const comparisonRow=nextPreview.rows.find(row=>row.line===2);
        assert.equal(comparisonRow?.card_part_comparable,true,JSON.stringify(comparisonRow));
        const compare=page.getByRole('button',{name:'Comparar linha 2',exact:true});
        const comparison=page.locator('#import-comparison-dialog');
        const commit=page.getByRole('button',{name:'Importar selecionados',exact:true});
        await compare.click();
        await comparison.getByRole('button',{name:'Manter como novo'}).click();
        assert(await commit.isDisabled());
        await page.locator('#import-allow-duplicates').check();
        assert(await commit.isEnabled());
        await page.locator('#import-allow-duplicates').uncheck();
        await compare.click();
        await comparison.getByRole('button',{name:'Reaproveitar previsão'}).click();
        assert(await commit.isEnabled());
        await page.getByRole('button',{name:'Corrigir linha 3',exact:true}).click();
        await field('description').fill('Outra linha revisada QA');
        await submit('/imports/preview','Aplicar e conferir');
        await modal.waitFor({state:'hidden'});
        assert.equal(await page.locator('#import-preview input[data-line="2"]').isChecked(),false);
        assert(await commit.isDisabled(),'A prévia nova precisa de uma nova assinatura para reaproveitar a previsão.');
        await compare.click();
        await comparison.getByRole('button',{name:'Reaproveitar previsão'}).click();
        await page.locator('#import-preview input[data-line="3"]').uncheck();
        const before=await page.evaluate(id=>api('/api/workspaces/'+workspace+'/card-purchase/'+id),future.purchase_id);
        assert.equal(before.entry.realized,false);
        const [reply]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/commit')),commit.click()]);
        const imported=await reply.json();
        assert.equal(reply.status(),201,JSON.stringify(imported));
        assert.equal(imported.created_count,0);
        assert.equal(imported.records[0].purchase_id,future.purchase_id);
        assert.equal(imported.records[0].action,'realized_card_plan');
        const [reused,next]=await page.evaluate(ids=>Promise.all(ids.map(id=>api('/api/workspaces/'+workspace+'/card-purchase/'+id))),
          [future.purchase_id,receipt.records[0].planned_installments[1].purchase_id]);
        assert.equal(reused.entry.realized,true);
        assert.equal(next.entry.realized,false);
        console.log('APROVADO: comparação escolhe a previsão, conserva a identidade e realiza sem lançar outra compra.');
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: um pop-up para Novo, Editar e Importar. Futuras sob escolha, tiques e valores em centavos preservados.');
      return;
    }
    if(process.argv.includes('--import-keep-selection')){
      await page.evaluate(async cardId => {
        const post=(action,data)=>api('/api/workspaces/'+workspace+'/'+action,{request_key:crypto.randomUUID(),...data});
        const purchase={card_id:cardId,description:'Compra que exige revisão QA',purchased:'2026-09-05',
          amount:'25.70',installments:1,realize:true};
        const quote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:quote.signature});
      },cardId);
      await page.locator('#import-card-purchases').click();
      await page.locator('#import-file').setInputFiles({
        name:'selecao-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('date,title,amount\n2026-09-05,Compra que exige revisão QA,25.70\n2026-09-05,Compra nova QA,8.40\n'),
      });
      await page.locator('#import-preview-button').click();
      const duplicate=page.locator('#import-preview tr[data-line="2"] input[type=checkbox]');
      const fresh=page.locator('#import-preview tr[data-line="3"] input[type=checkbox]');
      await duplicate.waitFor();
      assert.equal(await duplicate.isChecked(),false);
      assert(await fresh.isChecked());
      await page.locator('#import-allow-duplicates').check();
      let release,start;
      const pending=new Promise(resolve=>{release=resolve;});
      const started=new Promise(resolve=>{start=resolve;});
      await page.route('**/imports/preview',async route=>{start();await pending;await route.continue();},{times:1});
      await page.evaluate(()=>window.dispatchEvent(new CustomEvent('terakron:catalog-changed')));
      await started;
      await duplicate.check();
      const first=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      release();
      await first;
      await page.getByRole('button',{name:'Importar selecionados'}).waitFor();
      await page.waitForFunction(()=>!document.getElementById('import-commit-button').disabled);
      assert(await duplicate.isChecked());
      assert(await fresh.isChecked());
      await page.getByRole('button',{name:'Corrigir linha 3',exact:true}).click();
      await page.locator('#purchase-form [name=amount]').fill('25,70');
      const [updated]=await Promise.all([
        page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
        page.getByRole('button',{name:'Aplicar e conferir',exact:true}).click(),
      ]);
      assert.equal(updated.status(),200);
      await page.locator('#purchase-dialog').waitFor({state:'hidden'});
      assert(await duplicate.isChecked());
      assert(await fresh.isChecked());
      assert.equal(await page.locator('#import-allow-duplicates').isChecked(),false);
      assert(await page.locator('#import-commit-button').isDisabled());
      await page.locator('#import-allow-duplicates').check();
      const [receipt]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/commit')),
        page.getByRole('button',{name:'Importar selecionados'}).click()]);
      const data=await receipt.json();
      assert.equal(receipt.status(),201,JSON.stringify(data));
      assert.deepEqual(data.records.map(row=>row.line),[2,3]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: marcas preservadas ao editar pelo lápis e reconferir; novo aviso pede aceite e o recibo inclui as linhas marcadas.');
      return;
    }
    if (process.argv.includes('--purchase-layout')) {
      const purchase = page.locator('#purchase-dialog');
      const form = purchase.locator('form');
      const field = name => form.locator('[name="'+name+'"]');
      await page.locator('#new-card-purchase').click();
      await purchase.waitFor();
      await form.locator('#purchase-invoice-suggestion').waitFor();
      async function checkLayout(width, height) {
        await page.setViewportSize({width,height});
        const result = await purchase.evaluate(dialog => {
          const bounds = selector => dialog.querySelector(selector).getBoundingClientRect();
          const body = dialog.querySelector('.purchase-fields');
          return {
            dialog:bounds('form').toJSON(), footer:bounds('.actions').toJSON(),
            date:bounds('[name=purchased]').top, amount:bounds('[name=amount]').top,
            status:bounds('[name=realize]').top, type:bounds('#card-entry-type').top,
            contact:bounds('#purchase-form-contact-search').toJSON(), contactButton:bounds('#purchase-add-contact').toJSON(),
            category:bounds('#purchase-form-category-search').toJSON(), categoryButton:bounds('#purchase-add-category').toJSON(),
            scrollWidth:body.scrollWidth, clientWidth:body.clientWidth,
          };
        });
        assert(result.footer.bottom <= height, JSON.stringify(result.footer));
        assert.equal(result.scrollWidth,result.clientWidth);
        const center = r => r.top + r.height / 2;
        assert(Math.abs(center(result.contact)-center(result.contactButton))<=2, JSON.stringify(result));
        assert(Math.abs(center(result.category)-center(result.categoryButton))<=2, JSON.stringify(result));
        if(width>=800) {
          assert.equal(result.type,result.status);
          assert.equal(result.date,result.amount);
        }
        return result;
      }
      const desktop = await checkLayout(1280,720);
      assert(desktop.dialog.height<=600, String(desktop.dialog.height));
      await field('description').fill('Compra compacta QA');
      await field('amount').fill('150,00');
      await field('repetition').selectOption('installment');
      await field('installments').fill('3');
      assert(await field('first_installment').isVisible());
      await checkLayout(1280,500);
      await field('repetition').selectOption('fixed');
      await field('end_mode').selectOption('endless');
      assert(await field('frequency').isVisible());
      assert(await field('invoice_month').isDisabled());
      await checkLayout(390,600);
      await checkLayout(320,500);
      await field('repetition').selectOption('single');
      const contact = form.locator('#purchase-form-contact-search');
      await contact.fill('Contato inexistente QA');
      await field('amount').click();
      assert(await form.getByText('Contato não encontrado. Deseja adicioná-lo?').isVisible());
      await checkLayout(390,540);
      await contact.fill('');
      await form.getByRole('button',{name:'Conferir lançamento',exact:true}).click();
      await form.locator('#purchase-preview').waitFor();
      assert(await form.locator('[name=remember_template]').isVisible());
      await form.getByRole('button',{name:'Cancelar',exact:true}).click();
      await purchase.waitFor({state:'hidden'});
      assert.deepEqual(errors,[]);
      console.log('APROVADO: layout do lançamento integrado no Edge, compra, parcelamento, recorrência, aviso, conferência e cancelamento.');
      return;
    }
    if (process.argv.includes('--payment-opt-out')) {
      await page.locator('#invoice-options > summary').click();
      await page.locator('#edit-card-profile').click();
      const profile=page.locator('#card-profile-form');
      await profile.getByLabel('Conta vinculada').selectOption({label:'Sem vínculo'});
      await profile.getByRole('button',{name:'Conferir alterações'}).click();
      await profile.locator('#card-profile-preview').waitFor();
      assert.match(await profile.locator('#card-profile-review-values').innerText(),/Sem vínculo/);
      await profile.getByRole('button',{name:'Confirmar alterações'}).click();
      await page.getByText('Dados do cartão atualizados.',{exact:true}).waitFor();
      await page.evaluate(async card => {
        const post=(route,data)=>api('/api/workspaces/'+workspace+'/'+route,{request_key:crypto.randomUUID(),...data});
        const purchase={card_id:card,description:'Compra QA sem vínculo',purchased:'2026-09-05',
          amount:'25',installments:1,realize:true};
        const quote=await post('card-purchase-preview',purchase);
        await post('card-purchases',{...purchase,expected_signature:quote.signature});
        const month=byId('card-invoice-month');
        month.value='2026-09';
        month.dispatchEvent(new Event('change',{bubbles:true}));
      },cardId);
      await page.getByRole('button',{name:'Pagar fatura',exact:true}).click();
      const pay=page.locator('#payment-dialog');
      const source=pay.locator('[name=source_id]');
      assert.equal(await source.inputValue(),'');
      let requested,release;
      const started=new Promise(resolve=>{requested=resolve;});
      const held=new Promise(resolve=>{release=resolve;});
      await page.route('**/card-payment-preview',async route=>{
        const result=await route.fetch();
        requested(result.status());
        await held;
        await route.fulfill({status:503,json:{error:'Prévia de pagamento anterior QA'}}).catch(()=>{});
      },{times:1});
      try{
        await source.selectOption({label:'Banco teste local'});
        await pay.getByRole('button',{name:'Conferir pagamento',exact:true}).click();
        assert.equal(await started,200);
        await pay.getByRole('button',{name:'Fechar pagamento',exact:true}).click();
        await page.getByRole('button',{name:'Pagar fatura',exact:true}).click();
        assert.equal(await source.inputValue(),'');
        await source.selectOption({label:'Banco teste local'});
        await pay.locator('[name=amount]').fill('10,00');
        await pay.getByRole('button',{name:'Conferir pagamento',exact:true}).click();
        const confirm=pay.getByRole('button',{name:'Confirmar pagamento realizado',exact:true});
        await confirm.waitFor();
        release();
        await page.waitForLoadState('networkidle');
        assert(await pay.locator('.form-error').isHidden());
        await confirm.click();
      }finally{release();}
      await pay.waitFor({state:'hidden'});
      await page.waitForFunction(()=>document.querySelector('#payment-invoice').textContent==='');
      assert.equal(await source.locator('option').count(),0);
      assert.equal(await pay.locator('#payment-preview').textContent(),'');
      const payments=await page.evaluate(id=>api(`/api/workspaces/${workspace}/card-payments/${id}`),cardId);
      assert.equal(payments.rows.length,1);
      assert.equal(Math.abs(payments.rows[0].cents),1000);
      await page.locator('#card-consultations [aria-controls="card-payment-history"]').click();
      const cancel=page.locator('#card-payment-table').getByRole('button',{name:'Cancelar pagamento registrado',exact:true});
      const cancelDialog=page.locator('#payment-cancel-dialog');
      const reason=cancelDialog.locator('[name=reason]');
      let cancelRequested,releaseCancel;
      const cancelStarted=new Promise(resolve=>{cancelRequested=resolve;});
      const cancelHeld=new Promise(resolve=>{releaseCancel=resolve;});
      await page.route('**/card-payment-cancel-preview',async route=>{
        const result=await route.fetch();
        cancelRequested(result.status());
        await cancelHeld;
        await route.fulfill({status:503,json:{error:'Cancelamento anterior QA'}}).catch(()=>{});
      },{times:1});
      try{
        await cancel.click();
        await reason.fill('Motivo anterior QA');
        await cancelDialog.getByRole('button',{name:'Conferir cancelamento',exact:true}).click();
        assert.equal(await cancelStarted,200);
        await cancelDialog.getByRole('button',{name:'Fechar cancelamento',exact:true}).click();
        await cancel.click();
        await reason.fill('Motivo válido QA');
        await cancelDialog.getByRole('button',{name:'Conferir cancelamento',exact:true}).click();
        const confirm=cancelDialog.getByRole('button',{name:'Confirmar cancelamento',exact:true});
        await confirm.waitFor();
        releaseCancel();
        await page.waitForLoadState('networkidle');
        assert(await cancelDialog.locator('.form-error').isHidden());
        await confirm.click();
        await cancelDialog.waitFor({state:'hidden'});
        await page.locator('#card-payment-table').getByText(/Cancelado · Motivo válido QA/).waitFor();
        assert.equal(await cancelDialog.locator('#payment-cancel-description').textContent(),'');
        assert.equal(await cancelDialog.locator('#payment-cancel-preview').textContent(),'');
        assert.equal(await reason.inputValue(),'');
      }finally{releaseCancel();}
      const invoice=await page.evaluate(id=>api(`/api/workspaces/${workspace}/card-invoices/${id}`),cardId);
      assert.equal(invoice.invoices.find(item=>item.due==='2026-09-20').remaining_cents,2500);
      const filtered=await page.evaluate(id=>{
        const params=new URLSearchParams({origin_query:'BANCO TESTE  LOCAL',invoice_query:'motivo\u00a0valido',amount_query:'10,00'});
        return api(`/api/workspaces/${workspace}/card-payments/${id}?${params}`);
      },cardId);
      assert.deepEqual(filtered.rows.map(row=>[row.card_payment_id,row.reason]),[
        [payments.rows[0].card_payment_id,'Motivo válido QA']
      ]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: Sem vínculo no cartão e escolha explícita de conta no pagamento.');
      return;
    }
    if (process.argv.includes('--approved-layout')) {
      await page.locator('#invoice-options > summary').click();
      await page.locator('#edit-card-profile').click();
      const dialog=page.locator('#card-profile-dialog');
      const profile=dialog.locator('#card-profile-form');
      await profile.locator('[name=name]').fill('Cartão QA compacto');
      await profile.locator('[name=limit]').fill('1.450,50');
      await profile.locator('[name=due_day]').fill('24');
      assert.match(await profile.locator('#card-profile-next-due').innerText(),/^24\//);
      await profile.locator('#card-profile-add-member').click();
      const member=dialog.locator('#card-member-form');
      await member.locator('[name=name]').fill('Portador QA');
      const [memberSaved]=await Promise.all([
        page.waitForResponse(r=>r.url().endsWith('/card-member-save')),
        member.locator('button.primary').click()
      ]);
      assert.equal(memberSaved.status(),201,await memberSaved.text());
      await profile.getByText('Portador QA',{exact:true}).waitFor();
      assert.equal(await profile.locator('[name=name]').inputValue(),'Cartão QA compacto');
      await profile.getByRole('button',{name:'Editar portador Portador QA'}).click();
      assert.equal(await member.locator('[name=name]').inputValue(),'Portador QA');
      await member.getByRole('button',{name:'Fechar',exact:true}).click();
      await profile.getByRole('button',{name:'Conferir alterações'}).click();
      await profile.locator('#card-profile-preview').waitFor();
      assert.match(await profile.locator('#card-profile-review-values').innerText(),/1\.450,50/);
      await profile.locator('#card-profile-back').click();
      await profile.locator('[name=closing_day]').fill('8');
      await profile.getByRole('button',{name:'Conferir alterações'}).click();
      await profile.getByRole('button',{name:'Confirmar alterações'}).click();
      await page.getByText('Dados do cartão atualizados.',{exact:true}).waitFor();
      assert.match(await page.locator('#card-rule').innerText(),/Dia 8.*Dia 24/s);
      await page.locator('#import-card-purchases').click();
      const field=page.locator('#import-invoice-month-br');
      await field.locator('..').locator('button.month-br-picker').click();
      await page.locator('#import-invoice-month-picker-year').fill('2025');
      await page.locator('#import-invoice-month-picker-month').selectOption('02');
      await page.locator('#import-invoice-month-picker').getByRole('button',{name:'Aplicar'}).click();
      assert.equal(await page.locator('#import-invoice-month').inputValue(),'2025-02');
      await field.locator('..').locator('button.month-br-picker').click();
      await page.locator('#import-invoice-month-picker').getByRole('button',{name:'Limpar'}).click();
      assert.equal(await page.locator('#import-invoice-month').inputValue(),'');
      await page.locator('#import-file').setInputFiles({
        name:'fatura-calendario-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('date,title,amount\n2026-02-05,Compra calendário QA,25.70\n'),
      });
      const reply=page.waitForResponse(r=>r.url().endsWith('/imports/preview'));
      await page.locator('#import-preview-button').click();
      assert.equal((await reply).status(),200);
      await page.getByRole('button',{name:'Corrigir linha 2'}).click();
      const correction=page.locator('#purchase-invoice-month-br');
      await correction.waitFor();
      const gap=await correction.evaluate(input=>{
        const style=getComputedStyle(input);
        const icon=input.parentElement.querySelector('button svg').getBoundingClientRect();
        return icon.left-input.getBoundingClientRect().right+parseFloat(style.paddingRight);
      });
      assert(gap>=10,'distância reservada ao calendário: '+gap);
      await correction.locator('..').locator('button.month-br-picker').click();
      await page.locator('#purchase-invoice-month-picker-year').fill('2026');
      await page.locator('#purchase-invoice-month-picker-month').selectOption('02');
      await page.locator('#purchase-invoice-month-picker').getByRole('button',{name:'Aplicar'}).click();
      assert.equal(await page.locator('#purchase-invoice-month').inputValue(),'2026-02');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: edição compacta, portadores e calendário de importação.');
      return;
    }
    if(process.argv.includes('--card-import-history')){
      const failure=retryHistory?await failHistoryOnce('card'):null;
      await page.locator('#import-card-purchases').click();
      await page.locator('#import-file').setInputFiles({name:'classificacao-cartao-qa.csv',mimeType:'text/csv',
        buffer:Buffer.from('date,title,amount\n2026-10-11,CENTRAL MERCADO 7350,43.10\n')});
      await page.locator('#import-preview-button').click();
      await page.getByRole('button',{name:'Corrigir linha 2',exact:true}).click();
      const modal=page.locator('#purchase-dialog');
      const suggestions=modal.locator('#import-classification-suggestions');
      if(failure){await failure();await retryHistoryFromEditor('card',suggestions);}
      const own=suggestions.getByRole('button',{name:/Contato do cartão QA/});
      await own.waitFor();
      assert.match(await suggestions.textContent(),/Mercado do cartão QA/);
      assert.doesNotMatch(await suggestions.textContent(),/Central QA|Contato de outro cartão QA/);
      await modal.locator('#correction-pessoa').fill('Contato informado QA');
      const category=suggestions.getByRole('button',{name:/Mercado do cartão QA/});
      await category.click();
      assert.equal(await modal.locator('#correction-pessoa').inputValue(),'Contato informado QA');
      assert.equal(await modal.locator('#correction-subcategoria').inputValue(),'Mercado do cartão QA');
      const [checked]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
        modal.getByRole('button',{name:'Aplicar e conferir',exact:true}).click()]);
      const entry=(await checked.json()).rows[0];
      assert.equal(checked.status(),200);
      assert.equal(entry.contact,'Contato informado QA');
      assert.equal(entry.classification,'Compras no cartão QA / Mercado do cartão QA');
      assert.deepEqual(errors,[]);
      console.log('APROVADO: sugestões do cartão selecionado, sem cruzar extrato ou outro cartão, com contato explícito preservado.');
      return;
    }
    await page.locator('#import-card-purchases').click();
    const columnSelection=process.argv.includes('--import-selection-filter-column');
    const inlineReview=columnSelection||process.argv.includes('--import-review-columns');
    await page.locator('#import-file').setInputFiles({
      name:'fatura-ficticia.csv',mimeType:'text/csv',
      buffer:Buffer.from('date,title,amount,category\n2026-10-05,Compra CSV local,25.70,Serviços QA web\n'+
        (inlineReview?'2026-10-06,Outra compra fictícia,18.20,Serviços QA web\n':'')),
    });
    await page.locator('#import-invoice-month').evaluate(input => {
      input.value = '';
      input.dispatchEvent(new Event('change',{bubbles:true}));
    });
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/imports/preview')),
      page.locator('#import-preview-button').click(),
    ]);
    const preview = await response.json();
    assert.equal(response.status(),200,JSON.stringify(preview));
    assert.deepEqual(preview.rows[0].errors,[]);
    assert.equal(preview.rows[0].invoice_due,'2026-10-20');
    assert.equal(preview.rows[0].classification,'Serviços QA web');
    const row = page.locator('#import-preview tbody tr[data-line="2"]');
    await row.waitFor();
    if(process.argv.includes('--centered-dialogs')){
      const centered=async id=>{
        const modal=page.locator('#'+id);
        await modal.waitFor();
        const box=await modal.boundingBox(),size=page.viewportSize();
        assert(await modal.evaluate(dialog=>dialog.matches(':modal')));
        assert(Math.abs(box.x+box.width/2-size.width/2)<1,JSON.stringify({id,box,size}));
        assert(Math.abs(box.y+box.height/2-size.height/2)<1,JSON.stringify({id,box,size}));
        assert(box.x>=0&&box.y>=0);
        assert(await modal.evaluate(dialog=>dialog.contains(document.activeElement)));
      };
      for(const [width,height,layout,theme] of [[1440,900,'standard','green'],[1200,720,'premium','gray'],
        [390,650,'digital','lavender'],[320,480,'modern','blue'],[320,350,'integrated','straw']]){
        await page.setViewportSize({width,height});
        await page.evaluate(({layout,theme})=>Object.assign(document.documentElement.dataset,{layout,theme}),{layout,theme});
        if(width>=1440){
          const contact=row.getByRole('button',{name:'Adicionar contato da linha 2'});
          await contact.press('Enter');
          await centered('import-quick-create');
          await page.keyboard.press('Escape');
          await page.locator('#import-quick-create').waitFor({state:'hidden'});
          await page.waitForFunction(()=>document.activeElement?.getAttribute('aria-label')==='Adicionar contato da linha 2');
          await row.getByRole('button',{name:'Adicionar categoria da linha 2'}).press('Enter');
          await centered('category-dialog');
          await page.keyboard.press('Escape');
        }
        await row.getByRole('button',{name:'Corrigir linha 2'}).press('Enter');
        await centered('purchase-dialog');
        await page.locator('#purchase-dialog').getByRole('button',{name:'Criar contato',exact:true}).press('Enter');
        await centered('import-quick-create');
        await page.keyboard.press('Escape');
        await page.waitForFunction(()=>document.activeElement?.getAttribute('aria-label')==='Criar contato');
        const nested=page.locator('#purchase-dialog').getByRole('button',{name:'Criar categoria',exact:true});
        await nested.press('Enter');
        await centered('category-dialog');
        await page.keyboard.press('Escape');
        await page.waitForFunction(()=>document.activeElement?.getAttribute('aria-label')==='Criar categoria');
        assert(await page.locator('#purchase-dialog').isVisible());
        await page.keyboard.press('Escape');
        await page.locator('#purchase-dialog').waitFor({state:'hidden'});
        const audit=await page.evaluate(()=>{
          const dialogs=[...document.querySelectorAll('dialog[id]')];
          const offCenter=[];
          for(const original of dialogs){
            const modal=original.cloneNode(true);
            modal.hidden=false;
            modal.removeAttribute('open');
            document.body.append(modal);
            modal.showModal();
            const {left,top,width,height}=modal.getBoundingClientRect();
            if(!width||!height||left<0||top<0||Math.abs(left+width/2-innerWidth/2)>=1||Math.abs(top+height/2-innerHeight/2)>=1){
              offCenter.push({id:modal.id,left,top,width,height});
            }
            modal.close();
            modal.remove();
          }
          return {count:dialogs.length,offCenter};
        });
        assert(audit.count>=50,audit);
        assert.deepEqual(audit.offCenter,[],JSON.stringify({width,height,theme,audit}));
      }
      assert.deepEqual(errors,[]);
      console.log('APROVADO: diálogos centralizados nos cinco temas e layouts, cadastro sobre a revisão e retorno do foco no Escape.');
      return;
    }
    if(inlineReview){
      await page.setViewportSize({width:1807,height:900});
      if(columnSelection){
        const table=page.locator('#import-preview');
        const other=table.locator('tbody tr[data-line="3"]');
        const firstCheck=row.locator('input[data-line]'), secondCheck=other.locator('input[data-line]');
        const header=table.getByRole('checkbox',{name:'Selecionar linhas válidas visíveis'});
        await page.locator('#import-clear-selection').click();
        await table.getByRole('button',{name:'Filtrar por Descrição nas linhas carregadas'}).click();
        const search=table.getByRole('searchbox',{name:'Filtrar por Descrição nas linhas carregadas'});
        await search.fill('Compra CSV local');
        assert(await other.isHidden());
        assert.equal(await page.locator('#import-filter-count').textContent(),'Exibindo 1 de 2 linhas');
        await page.locator('#import-select-valid').click();
        assert(await firstCheck.isChecked()&&!await secondCheck.isChecked());
        await header.uncheck();
        assert(!await firstCheck.isChecked()&&!await secondCheck.isChecked());
        await header.check();
        assert(await firstCheck.isChecked()&&!await secondCheck.isChecked());
        await search.fill('Outra compra fictícia');
        assert(await row.isHidden()&&await firstCheck.isChecked()&&!await secondCheck.isChecked());
        const [result]=await Promise.all([
          page.waitForResponse(r=>r.url().endsWith('/imports/commit')),
          page.locator('#import-commit-button').click(),
        ]);
        assert.equal(result.status(),201,await result.text());
        assert.deepEqual(result.request().postDataJSON().lines,[2]);
        assert.equal((await result.json()).records.length,1);
        await page.waitForFunction(()=>document.querySelector('#import-message').textContent.includes('Importação concluída'));
        await page.locator('#import-file').setInputFiles({
          name:'outro-arquivo-qa.csv',mimeType:'text/csv',
          buffer:Buffer.from('date,title,amount\n2026-10-07,Conserto de exemplo,16.00\n'),
        });
        await page.locator('#import-account').selectOption({label:'Cartão teste local · Cartão'});
        await page.locator('#import-preview-button').click();
        await table.getByRole('textbox',{name:'Editar Descrição da linha 2',exact:true}).waitFor();
        assert.equal(await table.locator('.column-query[aria-label="Filtrar por Descrição nas linhas carregadas"]').inputValue(),'');
        assert.equal(await page.locator('#import-filter-count').textContent(),'Exibindo 1 de 1 linhas');
        assert.deepEqual(errors,[]);
        console.log('APROVADO: botões selecionam só as linhas visíveis após filtrar por coluna e o lote conserva as marcas explícitas.');
        return;
      }
      const recheck=async action=>{
        const [reply]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),action()]);
        assert.equal(reply.status(),200,await reply.text());
        await page.waitForFunction(()=>!document.querySelector('#import-commit-button').disabled);
        return (await reply.json()).rows[0];
      };
      const header=page.getByRole('checkbox',{name:'Selecionar linhas válidas visíveis'});
      assert(await header.isChecked());
      await header.uncheck();
      assert.equal(await row.locator('input[type=checkbox]').isChecked(),false);
      await header.check();
      assert.equal(await row.locator('td[data-import-field=estado]').textContent(),'Realizado');
      const add=row.getByRole('button',{name:/Adicionar categoria da linha/});
      const style=await add.evaluate(element=>({
        background:getComputedStyle(element).backgroundColor,
        alignment:getComputedStyle(element.closest('td')).textAlign,
        spacing:element.getBoundingClientRect().left-element.previousElementSibling.getBoundingClientRect().right,
      }));
      assert.deepEqual([style.background,style.alignment],['rgba(0, 0, 0, 0)','right']);
      assert(style.spacing<=2);
      await add.click();
      const category=page.locator('#category-dialog');
      await category.locator('[name=name]').fill('Serviços QA web');
      await category.locator('[name=subcategory_name]').fill('Assinatura de teste');
      const classified=await recheck(()=>category.getByRole('button',{name:'Salvar categoria'}).click());
      assert.equal(classified.classification,'Serviços QA web / Assinatura de teste');
      await category.waitFor({state:'hidden'});
      await row.getByText('Serviços QA web / Assinatura de teste',{exact:true}).waitFor();
      assert.equal(await page.locator('#correction-subcategoria').inputValue(),'Assinatura de teste');
      const addContact=row.getByRole('button',{name:/Adicionar contato da linha/});
      await addContact.click();
      const contact=page.locator('#import-quick-create');
      await contact.getByLabel('Nome').fill('Contato em homologação fictícia');
      const linked=await recheck(()=>contact.getByRole('button',{name:'Salvar cadastro'}).click());
      assert.equal(linked.contact,'Contato em homologação fictícia');
      await row.getByText('Contato em homologação fictícia',{exact:true}).waitFor();
      const selectContact=row.getByRole('button',{name:/Editar Contato da linha/});
      await selectContact.click();
      const contactPicker=row.getByRole('combobox',{name:/Editar Contato da linha/});
      assert.equal(await contactPicker.inputValue(),'Contato em homologação fictícia');
      const removed=await recheck(()=>contactPicker.selectOption(''));
      assert.equal(removed.contact||'','');
      await selectContact.click();
      const reused=await recheck(()=>contactPicker.selectOption({label:'Contato em homologação fictícia'}));
      assert.equal(reused.contact,'Contato em homologação fictícia');
      const inlineDescription=row.getByRole('textbox',{name:/Editar Descrição da linha/});
      await inlineDescription.fill('Alteração cancelada');
      await inlineDescription.press('Escape');
      assert.equal(await inlineDescription.inputValue(),'Compra CSV local');
      await inlineDescription.fill('Compra CSV local revisada');
      assert.equal((await recheck(()=>inlineDescription.press('Enter'))).description,'Compra CSV local revisada');
      assert.equal(await inlineDescription.inputValue(),'Compra CSV local revisada');
      assert(await row.locator('input[type=checkbox]').isChecked());
      const other=page.locator('#import-preview tbody tr[data-line="3"]');
      const dateButton=row.getByRole('button',{name:/Editar Data da linha/});
      const inlineDate=row.getByRole('textbox',{name:/Editar Data da linha/});
      const editDate=async text=>{
        await dateButton.click();
        await inlineDate.fill(text);
        const [checked]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
          inlineDate.press('Enter')]);
        assert.equal(checked.status(),200,await checked.text());
        return (await checked.json()).rows[0];
      };
      assert((await editDate('31/02/2026')).errors.length);
      const selectedRow=row.locator('input[type=checkbox]');
      await page.waitForFunction(()=>document.querySelector('tr[data-line="2"] input[type="checkbox"]').disabled);
      assert(await other.locator('input[type=checkbox]').isChecked());
      assert(await page.locator('#import-commit-button').isDisabled());
      assert.deepEqual((await editDate('05/10/2026')).errors,[]);
      await selectedRow.check();
      assert(await other.locator('input[type=checkbox]').isChecked());
      for(const width of [1807,1440,1200,390,320]){
        await page.setViewportSize({width,height:900});
        const geometry=await page.locator('#import-workbench').evaluate(workbench=>
          [...workbench.querySelectorAll('.import-list,#import-preview,.import-editor')]
            .map(panel=>[panel.className,panel.scrollWidth,panel.clientWidth]));
        assert(geometry.every(([,scroll,client])=>scroll<=client+1),JSON.stringify({width,geometry}));
      }
      await page.setViewportSize({width:1807,height:900});
      const invalid=await page.locator('#import-correction-form').evaluate(form=>
        [...form.elements].filter(input=>input.willValidate&&!input.validity.valid)
          .map(input=>[input.id,input.validationMessage,input.value]));
      assert.deepEqual(invalid,[]);
      const [committed]=await Promise.all([
        page.waitForResponse(response=>response.url().endsWith('/imports/commit')),
        page.locator('#import-commit-button').click(),
      ]);
      const receipt=await committed.json();
      assert.equal(committed.status(),201,JSON.stringify(receipt));
      assert.deepEqual(receipt.records.map(record=>record.line),[2,3]);
      assert.deepEqual(errors,[]);
      console.log('APROVADO: edição na tabela validada sem clique no painel lateral, seleção e gravação preservadas.');
      return;
    }
    await row.locator('input[type=checkbox]').check();
    const [result] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/imports/commit')),
      page.locator('#import-commit-button').click(),
    ]);
    assert.equal(result.status(),201,await result.text());
    const bank = await page.evaluate(async identity => {
      const result = await api('/api/workspaces/'+workspace+'/accounts');
      return result.find(account => account.id===identity);
    },bankId);
    assert.equal(bank.cents,50000);
    assert.deepEqual(errors,[]);
    console.log('APROVADO: Edge importou CSV assinado com fatura automática, categoria ativa e saldo bancário preservado.');

    await page.evaluate(async card => {
      const post = (route, data) => api('/api/workspaces/'+workspace+'/'+route,
        {request_key:crypto.randomUUID(),...data});
      const purchase = {card_id:card,description:'Compra da fatura anterior QA',purchased:'2026-09-08',
        amount:'600',installments:1,realize:true};
      const quote = await post('card-purchase-preview',purchase);
      await post('card-purchases',{...purchase,expected_signature:quote.signature});
    },cardId);
    await page.locator('#import-file').setInputFiles({
      name:'bradesco-ficticio.csv',mimeType:'text/csv',buffer:Buffer.from([
        'TITULAR - 9001;;;;', 'Data;Histórico;;Valor (US$);Valor (R$)',
        '20/09;SALDO ANTERIOR;;0,00;600,00',
        '20/09;PAGTO. POR DEB EM C/C;;0,00;-600,00',
        '05/10;Compra concomitante QA;;0,00;15,00',
        'Total da fatura em Real:;;;;0,00',
      ].join('\n')),
    });
    await page.locator('input[name=import_profile][value=card-bradesco]').check();
    await page.locator('#import-account').selectOption({label:'Cartão teste local · Cartão'});
    await page.locator('#import-invoice-month').evaluate(input => {
      input.value='2026-10';input.dispatchEvent(new Event('change',{bubbles:true}));
    });
    const [bradescoPreview] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/imports/preview')),
      page.locator('#import-preview-button').click(),
    ]);
    const bradescoDraft=await bradescoPreview.json();
    const paymentRows=bradescoDraft.rows;
    assert.ok(paymentRows?.[0]?.payment,JSON.stringify(paymentRows));
    assert.deepEqual(paymentRows[1].errors,[]);
    const debit = page.locator('#import-preview tbody tr').filter({hasText:'PAGTO. POR DEB EM C/C'});
    assert.equal(paymentRows[0].kind,'card_payment');
    assert.equal(paymentRows[0].account,'Cartão teste local');
    await debit.getByRole('button',{name:'Conferir pagamento'}).click();
    await page.locator('#import-payment-bank').selectOption(String(bankId));
    const confirm = page.locator('#import-payment-confirm');
    const negative = page.locator('#import-payment-negative');
    await negative.check();
    let started, release;
    let posts=0;
    const sent = new Promise(resolve => { started=resolve; });
    const hold = new Promise(resolve => { release=resolve; });
    await page.route('**/imports/payment',async route => {
      posts++;
      started();
      await hold;
      await route.continue();
    });
    await confirm.click();
    await sent;
    try {
      assert.equal(await negative.isDisabled(),true);
      await negative.dispatchEvent('change');
      assert.equal(await confirm.isDisabled(),true);
    } finally { release(); }
    const refreshed = await page.waitForResponse(r => r.url().endsWith('/accounts')&&r.request().method()==='GET');
    assert.equal((await refreshed.json()).find(account=>account.id===bankId).cents,-10000);
    await page.locator('#import-payment-detail').getByText(/Pagamento já registrado/).waitFor();
    assert.equal(posts,1);
    assert.equal(await debit.count(),1);
    assert.deepEqual(errors,[]);
    console.log('APROVADO: confirmação Bradesco permanece bloqueada durante o envio e atualiza o extrato preservando a prévia.');

    const [remainingPurchases] = await Promise.all([
      page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
      page.locator('#import-payment-close').click(),
    ]);
    const refreshedDraft=await remainingPurchases.json();
    assert.equal(remainingPurchases.status(),200,JSON.stringify(refreshedDraft));
    assert.equal(remainingPurchases.request().postDataJSON().previous_preview,bradescoDraft.preview_id);
    assert.equal(refreshedDraft.rows[1].card_available_cents,paymentRows[1].card_available_cents+60000);
    assert.equal(await page.locator('#import-preview tbody tr').filter({hasText:'Compra concomitante QA'}).locator('input[type=checkbox]').isChecked(),true);
    console.log('APROVADO: pagamento atualiza o limite da compra selecionada no mesmo arquivo após fechar a conferência.');
    await page.getByRole('button',{name:'Voltar aos lançamentos',exact:true}).click();
    await page.locator('#import-card-purchases').click();
    await page.locator('#import-file').setInputFiles({
      name:'limite-parcelas-ficticio.csv',mimeType:'text/csv',buffer:Buffer.from([
        'Data;Descrição;Tipo;Valor;Cartão;Titular;Status;Parcelas;Parcela inicial',
        '05/10/2026;Apenas parcelas restantes QA;Despesa;1500,00;Cartão teste local;Titular;Realizado;5;4',
        '06/10/2026;Compra adicional QA;Despesa;450,00;Cartão teste local;Titular;Realizado;1;1',
      ].join('\n')),
    });
    const [limitResponse] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith('/imports/preview')),
      page.locator('#import-preview-button').click(),
    ]);
    const limitPreview = await limitResponse.json();
    assert.equal(limitResponse.status(),200,JSON.stringify(limitPreview));
    assert.equal(limitResponse.request().postDataJSON().previous_preview,refreshedDraft.preview_id);
    const oldDraftError=await page.evaluate(async id=>{
      try {
        await api(`/api/workspaces/${workspace}/imports/payment-preview`,{preview_id:id,line:4});
      } catch(error) { return error.message; }
    },refreshedDraft.preview_id);
    assert.match(oldDraftError,/prévia expirada ou indisponível/i);
    assert.deepEqual(limitPreview.rows.map(r=>[r.errors,r.card_committed_cents,r.planned]),[[[],60000,false],[[],45000,false]]);
    const choosePartial = page.locator('#import-preview tbody tr').filter({hasText:'Apenas parcelas restantes QA'}).locator('input[type=checkbox]');
    const chooseExtra = page.locator('#import-preview tbody tr').filter({hasText:'Compra adicional QA'}).locator('input[type=checkbox]');
    const acceptLimit = page.locator('#import-confirm-card-limit');
    const importButton = page.locator('#import-commit-button');
    await chooseExtra.uncheck();
    await choosePartial.check();
    assert.equal(await acceptLimit.isVisible(),false);
    assert.equal(await importButton.isEnabled(),true);
    await chooseExtra.check();
    await acceptLimit.check();
    assert.equal(await importButton.isEnabled(),true);
    await chooseExtra.uncheck();
    await chooseExtra.check();
    assert.equal(await acceptLimit.isChecked(),false);
    assert.equal(await importButton.isDisabled(),true);
    console.log('APROVADO: limite usa somente as parcelas remanescentes, e trocar a seleção invalida o aceite anterior.');

    await page.getByRole('button',{name:'Voltar aos lançamentos',exact:true}).click();
    await page.locator('#import-card-purchases').click();
    await page.locator('#import-file').setInputFiles({
      name:'credito-e-compra-ficticios.csv',mimeType:'text/csv',buffer:Buffer.from([
        'Tipo;Status;Data prevista;Data efetiva;Venc. Fatura;Valor previsto;Valor efetivo;Descrição;Conta;ID Único;Cartão',
        'Despesa;Realizado;06/10/2026;06/10/2026;20/10/2026;300,00;300,00;Crédito anterior QA;Cartão teste local;terakron-estorno:fixture:1;',
        'Despesa;Realizado;07/10/2026;07/10/2026;20/10/2026;-1100,00;-1100,00;Compra coberta pelo crédito QA;Cartão teste local;;Titular',
      ].join('\n')),
    });
    const [creditResponse]=await Promise.all([
      page.waitForResponse(r=>r.url().endsWith('/imports/preview')),
      page.locator('#import-preview-button').click(),
    ]);
    const creditPreview=await creditResponse.json();
    assert.equal(creditResponse.status(),200,JSON.stringify(creditPreview));
    assert.deepEqual(creditPreview.rows.map(row=>[row.kind,row.errors]),[['invoice_refund',[]],['expense',[]]]);
    const selectCredit=page.locator('#import-preview tbody tr').filter({hasText:'Crédito anterior QA'}).locator('input[type=checkbox]');
    await selectCredit.uncheck();
    assert.equal(await acceptLimit.isVisible(),true);
    await selectCredit.check();
    assert.equal(await acceptLimit.isVisible(),false);
    const [creditCommit]=await Promise.all([
      page.waitForResponse(r=>r.url().endsWith('/imports/commit')),
      importButton.click(),
    ]);
    const receipt=await creditCommit.json();
    assert.equal(creditCommit.status(),201,JSON.stringify(receipt));
    assert.deepEqual(receipt.records.map(row=>row.record_type),['card_invoice_credit','card_purchase']);
    console.log('APROVADO: crédito anterior da seleção recompõe o limite para a compra do mesmo lote.');

    await page.getByRole('button',{name:'Voltar aos lançamentos',exact:true}).click();
    await page.getByRole('button',{name:'Extrato',exact:true}).click();
    await page.locator('#import-statement').click();
    await page.locator('#import-account').selectOption(String(bankId));
    await page.evaluate(async account_id => {
      const entry=await api('/api/workspaces/'+workspace+'/movements',{
        request_key:crypto.randomUUID(),account_id,description:'Recebimento conferido QA',
        amount:'31',kind:'income',day:'2026-10-08',
      });
      await api('/api/workspaces/'+workspace+'/ledger-bulk-conference',{
        request_key:crypto.randomUUID(),reconciled:true,day:'2026-10-09',
        items:[{id:entry.id,revision:entry.revision}],
      });
    },bankId);
    await page.locator('#import-file').setInputFiles({
      name:'comparacao-ficticia.csv',mimeType:'text/csv',buffer:Buffer.from([
        'data;descricao;tipo;valor;conta;estado;data_conferencia',
        '08/10/2026;Mesmo recebimento QA;Receita;31,00;Banco teste local;Conciliado;09/10/2026',
        '10/10/2026;Recebimento independente QA;Receita;71,00;Banco teste local;Realizado;',
      ].join('\n')),
    });
    await page.locator('#import-preview-button').click();
    const linkedRow=page.locator('#import-preview tbody tr[data-line="2"]');
    const plainRow=page.locator('#import-preview tbody tr[data-line="3"]');
    const linkedCheck=linkedRow.locator('input[type=checkbox]');
    const plainCheck=plainRow.locator('input[type=checkbox]');
    const comparison=page.locator('#import-comparison-dialog');
    await linkedRow.getByRole('button',{name:'Comparar linha 2'}).click();
    const keepProof=comparison.getByRole('button',{name:'Vincular e manter conciliação'});
    await keepProof.waitFor();
    assert.equal(await comparison.locator('tbody tr td').first().textContent(),'08/10/2026');
    assert.equal(await page.locator('#import-comparison-proof').inputValue(),'2026-10-08');
    await keepProof.click();
    await page.locator('#import-comparison-done').click();
    assert.equal(await linkedCheck.isChecked(),true);
    await page.locator('#import-clear-selection').click();
    assert.equal(await linkedCheck.isDisabled(),true);
    assert.equal(await linkedRow.getByRole('button',{name:'Remover escolha da linha 2'}).count(),0);
    assert.equal(await plainCheck.isChecked(),false);
    console.log('APROVADO: comparação mostra data brasileira e limpar seleção remove a escolha e o botão associado.');

    await plainCheck.check();
    await page.evaluate(() => {
      const original=navigator.locks.request.bind(navigator.locks);
      navigator.locks.request=(...args)=>new Promise((resolve,reject)=>{
        window.resumeImportReservation=()=>{
          navigator.locks.request=original;
          original(...args).then(resolve,reject);
        };
      });
    });
    const commitRequests=[];
    page.on('request',request=>{if(request.url().endsWith('/imports/commit'))commitRequests.push(request);});
    await importButton.click();
    await page.waitForFunction(()=>typeof window.resumeImportReservation==='function');
    await plainCheck.uncheck();
    await page.evaluate(()=>window.resumeImportReservation());
    await page.getByText('A seleção mudou. Confira as linhas antes de confirmar novamente.').waitFor();
    assert.equal(commitRequests.length,0);
    assert.equal(await importButton.isDisabled(),true);
    console.log('APROVADO: confirmação suspensa com mudança de seleção enquanto o navegador aguarda a reserva.');

    await linkedRow.getByRole('button',{name:'Comparar linha 2'}).click();
    await keepProof.waitFor();
    const refresh=page.waitForResponse(response=>response.url().endsWith('/imports/preview'));
    await page.evaluate(()=>window.dispatchEvent(new CustomEvent('terakron:catalog-changed')));
    assert.equal((await refresh).status(),200);
    await comparison.waitFor({state:'hidden'});
    assert.equal(await linkedCheck.isDisabled(),true);
    assert.equal(commitRequests.length,0);
    assert.deepEqual(errors,[]);
    console.log('APROVADO: uma prévia substituída fecha a comparação anterior e invalida as escolhas antigas.');

    await page.getByRole('button',{name:'Voltar aos lançamentos',exact:true}).click();
    let releaseMembers;
    const delayMembers=new Promise(resolve=>{releaseMembers=resolve;});
    const holders=`**/card-members/${cardId}`;
    await page.route(holders,async route=>{await delayMembers;await route.continue();});
    try {
      await page.getByRole('button',{name:'Cartões',exact:true}).click();
      await page.locator('#card-select option').filter({hasText:'Cartão teste local'}).waitFor({state:'attached'});
      await page.locator('#card-select').selectOption(String(cardId));
      await page.locator('#card-invoice-month').evaluate(input=>{
        input.value='2026-10';
        input.dispatchEvent(new Event('change',{bubbles:true}));
      });
      const cardStatement=page.locator('#card-statement');
      await cardStatement.getByText('Compra CSV local',{exact:true}).waitFor();
      assert.equal(await page.locator('#new-card-purchase').isDisabled(),true);
      console.log('APROVADO: a fatura aparece mesmo com a consulta de portadores retida.');
    } finally {
      releaseMembers();
    }
    await page.waitForFunction(()=>!document.querySelector('#new-card-purchase').disabled);
    await page.unroute(holders);
  } finally {
    if (browser) await browser.close();
    output.close();
    fixture.stdin.end();
    if (fixture.exitCode === null) await once(fixture,'exit');
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
