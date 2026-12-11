// Fluxo do lote em memória; os testes no Edge cobrem a API e a base de dados.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'outputs/layouts-notas/lote-assistido.js'),'utf8');
function node(){return {addEventListener(){},prepend(){},querySelector(){return node()},close(){this.open=false},showModal(){this.open=true}}}
async function simulate(failure,timeout=false,pending=false){
 const make=i=>({number:String(i+1),note_index:i+1,broker:'QA',trading_day:'2026-07-22',signature:'s'+i,
  trades:[{side:'C',instrument:{ticker:'QA3'}}],review:{pending:[],deduct:false,post_irrf:false,choices:{}},difference_cents:0,document:{}});
 const notes=Array.from({length:158},(_,i)=>make(i));notes[7].error='Exercício sem leitura';notes[11].previous_note={match:'same_pdf'};
 const batch={notes,failed:[],account_id:1};if(pending)batch.assisted={ignored:new Set(),done:new Set(),defaults:null,key:'teste',pending:20};let committed=new Set(),retry=0,receipt=0,progress={},previews=[];
 const ctx={byId:()=>node(),elNote:()=>node(),notePreview:node(),noteSkip:node(),workspace:'qa',noteRequest:1,noteBatch:batch,
  noteDialog:{hidden:false},noteSelector:{selectedIndex:0},noteStatus:{},noteConfirm:{disabled:false},sessionStorage:{setItem(){},removeItem(){}},
  noteDocumentSource:async()=>({}),showSelectedNote(){ctx.noteDraft={signature:notes[ctx.noteSelector.selectedIndex].signature};},
  batchReceipt(){receipt++},finishNoteBatch(){receipt++},homeDirty:false,queueMicrotask,
  async api(url,p){if(url.endsWith('/preview')){previews.push(p.note_index);if(timeout && p.note_index===21)throw Error('204 - A leitura do PDF excedeu o tempo disponível. Exporte um período menor.');return {notes:[{...notes[p.note_index-1]}]};}const i=ctx.noteSelector.selectedIndex;
    if(i===3&&!p.balance_confirmation){const e=Error('Saldo negativo');throw Object.assign(e,{code:'204',balanceConfirmation:'teste',balanceWarnings:[{day:'2026-07-22',account:'QA',cents:-10}]})}
    if(p.balance_confirmation){assert.equal(i,3);assert.equal(p.balance_confirmation,'teste');retry++}
    if(failure&&i===9)throw Error('Falha de conexão');assert.ok(!committed.has(i));committed.add(i);return {id:i+1,saved:true,settlement_state:'realized'};
  }};
 vm.createContext(ctx);await vm.runInContext(source+"\nrunAssistedLot({method:'value',duplicates:'skip',attach:false,deduct:false,post:false})",ctx);
 if(!pending){assert.equal(retry,1);assert.equal(notes[3].negativeWarnings[0].cents,-10);}assert.ok(!committed.has(7)&&!committed.has(11));
 if(pending){assert.equal(receipt,0);assert.equal(committed.size,0);assert.equal(batch.assisted.pending,20);assert.match(ctx.noteStatus.textContent,/excedeu/)} else if(failure){assert.equal(receipt,0);assert.equal(committed.size,8);assert.equal(batch.assisted.pending,9);assert.match(ctx.noteStatus.textContent,/Falha de conexão/)}
 else{assert.equal(receipt,1);assert.equal(committed.size,timeout?155:156);if(timeout){assert.ok(!committed.has(20));assert.match(notes[20].lotPendingReason,/excedeu/);assert.ok(committed.has(21))}assert.equal(notes[7].lotPendingReason,'Exercício sem leitura');assert.equal(batch.assisted.pending,null)}
 if(failure){
   // Usuário resolve a confirmação incerta no histórico e confirma a nota individualmente.
   batch.notes[9].savedMessage='Confirmada';batch.assisted.pending=null;failure=false;
   const before=previews.length;
   assert.equal(vm.runInContext('lotContinue(noteBatch,9)',ctx),true);
   await new Promise(resolve=>setImmediate(resolve));
   assert(previews.slice(before).every(index=>index>=11));
   assert.equal(batch.notes[7].lotPendingReason,'Exercício sem leitura');
   assert.equal(receipt,1);assert.equal(committed.size,155);
   assert.equal(ctx.noteSelector.selectedIndex,7);
 }
}
(async()=>{await simulate(false);await simulate(true);await simulate(false,true);await simulate(false,true,true);console.log('APROVADO: lote de 158, 156 confirmações, uma duplicata, uma pendência, aviso de saldo e parada por falha de comunicação.')})().catch(e=>{console.error(e);process.exitCode=1});
