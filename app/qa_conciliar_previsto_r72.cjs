'use strict';
// r72 (regra do Wilson, r50): conciliar um previsto realiza e concilia de uma vez, inclusive ocorrência de
// recorrência (sem lançamento próprio) e fora da lista principal. Este teste trava a regra contra regressões.
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const js = fs.readFileSync(path.join(__dirname, 'runtime', 'beta_static', 'beta.js'), 'utf8');
const rule = "if(reconciled&&isLedgerPlan({state})&&(check.bulkItem?.entry_id!=null||check.bulkItem?.occurrence)){planned.push(check);outcome='Será marcado como realizado e conciliado.';}";
assert(js.includes(rule), 'Conciliar previsto precisa aceitar lançamento e ocorrência de recorrência.');
assert(!/planned\.push\(check\)[^\n]*closest\('#entries'\)/.test(js) && !js.includes("check.bulkItem?.entry_id!=null&&check.closest('#entries')"),
  'A regra não pode depender da lista principal (#entries).');
assert(js.includes('occurrence_kind:r.kind,recurrence_id:r.id??r.recurrence_id,number:r.number,revision:Number(item.revision??0)'),
  'A realização em lote precisa enviar a ocorrência da recorrência.');
assert(js.includes("target:'realized',reason:'',confirm_reconciled:false,day:''"), 'Realiza antes de conciliar.');
// Saldo negativo é aviso: a confirmação assinada não pode voltar a travar o usuário.
const writes = fs.readFileSync(path.join(__dirname, 'runtime', 'beta_writes.py'), 'utf8');
assert(writes.includes('if not warnings or True:'), 'Saldo negativo não pode exigir confirmação (r71).');
// r73: estorno e transferência também são conciliáveis (transferência a partir de qualquer uma das duas contas).
const runtime = fs.readFileSync(path.join(__dirname, 'runtime', 'beta_runtime.py'), 'utf8');
assert(/CASE WHEN m\.id IS NOT NULL AND e\.state IN \(2,3\)\s+THEN e\.id END/.test(runtime), 'Estorno e transferência precisam ter seleção de conciliação no Extrato.');
const conference = fs.readFileSync(path.join(__dirname, 'runtime', 'bulk_conference.py'), 'utf8');
assert(!conference.includes('vinculados a estornos') && !conference.includes('Confira transferências'), 'Não pode haver trava para estorno ou transferência na conciliação.');console.log('APROVADO: conciliar previsto (lançamento ou recorrência) realiza e concilia direto; saldo negativo é só aviso.');
