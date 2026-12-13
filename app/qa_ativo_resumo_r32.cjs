const assert = require('node:assert/strict');
const { join } = require('node:path');
const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch({ channel: 'msedge' });
  try {
    const page = await browser.newPage({ viewport: { width: 390, height: 800 } });
    await page.setContent('<header></header><main></main>');
    await page.addStyleTag({path:join(__dirname,'outputs/layouts-notas/paginas.css')});
    await page.addScriptTag({path:join(__dirname,'outputs/layouts-notas/ativo.js')});
    await page.evaluate(() => {
      Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async value=>{window.copied=value;}}});
      const element=(name,text)=>{ const node=document.createElement(name); if(text!=null)node.textContent=text; return node; };
      const action=(name,fn)=>{ const node=element('button',name); node.onclick=fn; return node; };
      const money=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
      window.showAsset=(rows,valuation,twoAccounts=false)=>{
        window.costCalls=0;
        window.api=async url=>{
          if(url.includes('/custos-posicao/')){
            window.costCalls++;
            return {positions:[{account:2,quantity:6,cost_cents:12000},{account:3,quantity:4,cost_cents:7200}]};
          }
          if(!url.includes('/historico/'))return {points:[]};
          window.historyUrl=url;
          return {operations:rows,as_of:'2026-03-31',unpriced_transfer:rows.some(r=>r.transferFixture)};
        };
        const item={id:7,name:'Fundo QA',kind:'FII',terms:{},codes:['FQA11'],
          positions:[{account:2,accountName:'Banco QA',quantity:1,cents:valuation,cost_cents:10000}]};
        if(twoAccounts)item.positions=[{account:2,accountName:'Conta A',quantity:6,cents:15000,cost_cents:12120},
                                      {account:3,accountName:'Conta B',quantity:4,cents:10000,cost_cents:7280}];
        investmentAssetPage({body:document.querySelector('main'),toolbar:document.querySelector('header'),
          catalogue:[item],initial:7,cutoff:'2026-03',account:twoAccounts?'':'2',base:'/qa/',element,action,money,
          noteDay:day=>day,back:()=>{},active:()=>true});
      };
    });
    const buy={day:'2025-03-31',cents:-10000,label:'Compra',account:2};
    const pending={day:'2026-02-01',cents:9000,label:'JCP · previsto',status:'previsto',account:2};
    const cases=[
      [[buy,pending],11000,'+10,00%'],
      [[{...buy,cents:-9900,fee_cents:100}],11000,'+10,00%'],
      [[buy,{...pending,status:'recebido',settlement:'2026-04-01'}],11000,'+10,00%'],
      [[buy],9000,'-10,00%'],
      [[{...buy,transferFixture:true}],11000,'transferência de custódia'],
      [[buy,{...buy,day:'2026-03-31',cents:10000,label:'Venda'}],null,'Indisponível'],
      [[{...buy,day:'2026-03-31'}],10000,'Indisponível'],
      [[buy,{snapshot:true,unpriced_adjustment:true,day:'2025-04-01'}],11000,'Indisponível']
    ];
    for(const [operations,valuation,expected] of cases){
      await page.evaluate(([ops,v])=>showAsset(ops,v),[operations,valuation]);
      const summary=page.locator('.investment-financial-summary');
      const result=await summary.locator('dd').innerText({timeout:4000});
      assert.ok(result.includes(expected),result);
      assert.equal(await page.evaluate(()=>historyUrl),'/qa/investment-review/historico/2026-03?asset=7&account=2');
    }
    for(const width of [320,390]){
      await page.setViewportSize({width,height:780});
      await page.evaluate(()=>showAsset([{account:2,label:'Provento',cents:300},{account:3,label:'Provento',cents:200}],25000,true));
      const panel=page.locator('.investment-position-comparison');
      const total=label=>panel.getByRole('row',{name:new RegExp('^'+label)}).getByRole('cell').last().innerText();
      assert.match(await total('Valor investido'),/194,00/);
      assert.match(await total('Proventos recebidos'),/5,00/);
      assert.equal(await page.evaluate(()=>costCalls),0);
      await panel.getByText('Sem custos',{exact:true}).click();
      assert.match(await total('Valor investido'),/192,00/);
      assert.match(await total('Resultado'),/58,00/);
      assert.match(await total('Custo médio'),/19,20/);
      await page.getByRole('button',{name:/Copiar resumo/}).click();
      const copy=await page.evaluate(()=>window.copied);
      assert.match(copy,/Conta A[\s\S]*Preço médio:/);
      assert.match(copy,/Conta B[\s\S]*Preço médio:/);
      assert.equal(await page.getByText('Detalhes por conta',{exact:true}).evaluate(el=>el.parentElement.open),false);
      await panel.getByText('Com custos',{exact:true}).click();
      assert.match(await total('Resultado'),/56,00/);
      await panel.getByText('Sem custos',{exact:true}).click();
      assert.equal(await page.evaluate(()=>costCalls),1);
      assert.ok(await panel.evaluate(p=>p.getBoundingClientRect().right<=innerWidth+1));
    }
    await page.evaluate(()=>{
      showAsset([],25000,true);
      const prior=window.api;
      window.api=url=>{
        if(!url.includes('/custos-posicao/'))return prior(url);
        window.costCalls++;
        if(window.costCalls===1)return Promise.reject(new Error('indisponível'));
        return new Promise(resolve=>window.finishCost=()=>resolve({
          positions:[{account:2,quantity:6,cost_cents:12000}]}));
      };
    });
    const comparison=page.locator('.investment-position-comparison');
    await comparison.getByText('Sem custos',{exact:true}).click();
    await comparison.getByRole('button',{name:'Tentar novamente'}).click();
    await comparison.getByText('Com custos',{exact:true}).click();
    await page.evaluate(()=>finishCost());
    const totalCost=comparison.getByRole('row',{name:/^Valor investido/}).getByRole('cell').last();
    assert.match(await totalCost.innerText(),/194,00/);
    await comparison.getByText('Sem custos',{exact:true}).click();
    assert.equal(await totalCost.innerText(),'—');
    assert.equal(await page.evaluate(()=>costCalls),2);
    console.log('APROVADO: falha recuperável, resposta tardia, cache por ativo e total com conta sem custo.');
    console.log('APROVADO: posição a 320 e 390 px, duas contas, soma, custo médio ponderado, proventos e alternância.');
    console.log('APROVADO: TIR no detalhe do ativo a 390 px, período histórico, conta, provento previsto, ganho, perda e dados insuficientes.');
  } finally { await browser.close(); }
})().catch(error=>{ console.error(error); process.exitCode=1; });
