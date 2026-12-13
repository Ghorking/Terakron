'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = __dirname;
const html = fs.readFileSync(path.join(root, 'runtime/beta_static/index.html'), 'utf8');
const script = fs.readFileSync(path.join(root, 'runtime/beta_static/import-ui.js'), 'utf8');
const cardScript = fs.readFileSync(path.join(root, 'runtime/beta_static/beta.js'), 'utf8');
const search = fs.readFileSync(path.join(root, 'runtime/movement_search.py'), 'utf8');
const classifiers = fs.readFileSync(path.join(root, 'runtime/beta_static/import-classifications.js'), 'utf8');
const pageRouter = fs.readFileSync(path.join(root, 'runtime/beta_pages.py'), 'utf8');
const accessApi = fs.readFileSync(path.join(root, 'runtime/beta_access_http.py'), 'utf8');
const accountApi = fs.readFileSync(path.join(root, 'runtime/account_http.py'), 'utf8');
const imports = fs.readFileSync(path.join(root, 'runtime/beta_imports.py'), 'utf8');
const authorization = fs.readFileSync(path.join(root, 'runtime/authorized_finance.py'), 'utf8');
const writes = fs.readFileSync(path.join(root, 'runtime/beta_writes.py'), 'utf8');
const budgets = fs.readFileSync(path.join(root, 'runtime/budgets.py'), 'utf8');
const runtime = fs.readFileSync(path.join(root, 'runtime/beta_runtime.py'), 'utf8');
const store = fs.readFileSync(path.join(root, 'runtime/import_preview_store.py'), 'utf8');
const core = fs.readFileSync(path.join(root, 'runtime/file_imports.py'), 'utf8');
const cardExport = fs.readFileSync(path.join(root, 'runtime/card_purchase_export.py'), 'utf8');
assert(!script.includes('correction-meio') && !html.includes('card-implicit-method'), 'O campo de meio de pagamento voltou à importação ou ao cartão');
const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]);
assert.equal(new Set(ids).size, ids.length, 'IDs HTML duplicados');
for (const [, id] of script.matchAll(/byId\('([^']+)'\)/g)) {
  if (['correction-kind', 'correction-data', 'correction-tipo', 'correction-valor',
       'correction-conta', 'correction-cartao', 'correction-conta_destino', 'correction-descricao',
       'correction-categoria', 'correction-subcategoria', 'correction-pessoa',
       'correction-estado', 'correction-data_prevista',
       'correction-data_conferencia', 'correction-registro', 'correction-id_externo',
       'correction-mes_fatura', 'correction-parcelas', 'correction-parcela_inicial'].includes(id)) continue;
  assert(ids.includes(id) || script.includes(".id=" + JSON.stringify(id)) || script.includes(".id='" + id + "'"), `Elemento ausente: ${id}`);
}
// r77: import-ui.js é carregado sob demanda pelo beta.js (botão, menu de regras, link direto e segundo plano).
{
  const beta = fs.readFileSync(path.join(__dirname, 'runtime', 'beta_static', 'beta.js'), 'utf8');
  assert(!html.includes('src="/import-ui.js"') && /script\.src='\/import-ui\.js(?:\?notas=\d+)?'/.test(beta) &&
         beta.includes("closest?.('#import-statement')") && beta.includes("await loadImportUi();await window.TeraKronImportRules.open();") &&
         script.includes('window.terakronWorkspace?.()'), 'Script de importação não carregado sob demanda');
}
assert(html.includes('id="import-correction-dialog"') && html.includes('id="import-correction-reset"'), 'Janela de correção não integrada');
assert(html.includes('id="import-quick-create"') && html.includes('id="import-quick-create-save"') && html.includes('id="import-quick-create-help"'), 'Cadastro rápido da classificação não integrado à correção');
assert(html.includes('id="import-comparison-dialog"') && html.includes('id="import-comparison-list"'), 'Comparação assistida não integrada');
assert(html.includes('src="/import-classifications.js"'), 'Histórico de classificação não carregado');
assert(html.includes('id="import-template-download"') && html.includes('DD/MM/AAAA'), 'Modelo CSV e formato brasileiro não informados');
assert(html.includes('id="import-select-valid"') && html.includes('id="import-clear-selection"'), 'Ações de seleção em lote ausentes');
assert(html.includes('id="import-filter"') && html.includes('id="import-filter-count"'), 'Filtros da prévia ausentes');
assert(html.includes('value="valid">Válidas para importar') && html.includes('value="unselected">Não selecionadas'), 'Filtros de processamento em lote ausentes');
assert(html.includes('id="import-search"') && html.includes('placeholder="Descrição, conta ou categoria"'), 'Busca local da prévia ausente');
assert(script.includes("byId('import-search').addEventListener('input',updateCommitButton)"), 'Busca da prévia não atualiza a lista imediatamente');
assert(html.includes('data-import-field="categoria">Categoria') && html.includes('hidden>Detalhes</th>') && script.includes("importCell(tr,row,'categoria'"), 'Classificações da linha ausentes na prévia');
assert(html.includes('class="import-help"') && html.includes('Identificação estável da origem'), 'Instruções operacionais de importação ausentes');
assert(pageRouter.includes("'/import-ui.js'") && pageRouter.includes("'/import-classifications.js'"), 'Scripts de importação não permitidos no roteador estático');
assert(html.toLocaleLowerCase('pt-BR').includes('a transferência exige <code>conta_destino</code> e ignora categoria, subcategoria e contato.'), 'Regra de transferência ausente');
assert(script.includes('/imports/preview') && script.includes('const base=`/api/workspaces/${owner}/imports`') && script.includes('/imports/result'),
  'Rotas de prévia/commit/resultado incompletas');
assert(script.includes("['receita','Receita'],['despesa','Despesa'],['transferencia','Transferência']"),
  'Correção não envia os tipos aceitos pelo importador');
assert(script.includes('previous_preview:prior?.preview_id'), 'Revisão não substitui a prévia anterior');
assert(script.includes('allow_duplicates:byId(\'import-allow-duplicates\').checked'), 'Duplicatas sem confirmação explícita');
assert(script.includes('/imports/candidates') && script.includes("const conferences=chosen('conference_choices')") && script.includes('conference_choices:conferences,confirm_reconciliation:conferences.length>0'), 'Escolhas de comparação não seguem no lote');
assert(script.includes('Conciliação escolhida · pendente do lote') && script.includes('nada será vinculado ou conciliado até confirmar o lote'), 'A interface não informa que comparar não grava');
assert(script.includes('/import-history') && script.includes('renderClassificationSuggestions'), 'Sugestões de histórico ausentes');
assert(script.includes('function correctionInput(key,raw)') && script.includes("input.placeholder='DD/MM/AAAA'") && script.includes("input.placeholder='Ex.: 125,50'"), 'Correção não orienta data brasileira e valor decimal');
assert(script.includes('fillSuggestionList') && script.includes("'import-accounts-list'") && script.includes("'import-categories-list'") && script.includes("'import-subcategories-list'"), 'Editor de linha sem sugestões dos cadastros disponíveis');
assert(script.includes('async function saveQuickCreate()') && script.includes("let path='/categories',data={name}") && script.includes('data.parent_id=parent.id'), 'Criação explícita de categoria/subcategoria não integrada ao rascunho da importação');
assert(script.includes('quickCreateRequestKey=crypto.randomUUID()') && script.includes('quickCreateSignature'), 'Repetição de cadastro após resposta incerta não é idempotente');
assert(script.includes('A linha permanece em rascunho até ser conferida e o lote confirmado.'), 'A prévia não explica a gravação separada do cadastro');
assert(script.includes("path='/contacts'"), 'Criação explícita de contato ausente da correção');
assert(accessApi.includes('account-types|account-type-(?:edit') && accessApi.includes("list_fields = ('kinds',)") &&
  writes.includes("'account-types': {'request_key','name'}") && writes.includes("'account-type-edit': {'request_key','type_id','name'}") &&
  writes.includes("'contacts': {'request_key', 'name'}") && writes.includes("'payment-methods': {'request_key', 'name', 'kinds'}"),
  'Rotas de cadastro não estão protegidas pelo limite autenticado de escrita');
assert(html.includes('data-menu-action="account-types"') && html.includes('id="catalog-form"') &&
  cardScript.includes("['account-types', 'categories', 'contacts', 'payment-methods']") &&
  cardScript.includes("route = 'account-type-edit'") && cardScript.includes("data.kinds = [...form.querySelectorAll('[name=\"method_kind\"]:checked')].map(control => control.value)"),
  'Menu e edição de tipo de conta/naturezas de pagamento não estão ligados à interface');
assert(script.includes('function renderCorrectionCategoryLists(kind)') && script.includes('item.parent_id===selected.id'), 'Sugestões não respeitam a árvore categoria/subcategoria');
assert(script.includes('function isTransferRow(row)') && script.includes("transfer?'—':row.classification||row.category_suggestion?.label||'—'") && script.includes('row.destination?`→ ${row.destination}`'), 'Prévia não mostra vínculos reais e duas contas de transferência');
assert(script.includes("['estado','Status']") && script.includes("['data_prevista','Data prevista']") && script.includes("['data_conferencia','Data de conferência']"), 'Editor não cobre status e datas de referência');
assert(script.includes('function correctionStatusPatch') && script.includes("registro:selected==='confirmado'?'realizado':'planejado'"), 'Estado da correção não é traduzido para registro realizado ou previsto');
assert(script.includes('check.checked = selection.has(line)&&!check.disabled&&line!==resetLine') && script.includes('selectionToReview.add(line)'), 'Corrigir linha não deve selecioná-la implicitamente');
assert(script.includes('function filterPreviewRows()') && script.includes("mode==='reconciliation'&&(row.requires_reconciliation||forecastPending(row))") && script.includes("mode==='selected'&&selected"), 'Filtros locais por estado da linha não estão integrados');
assert(script.includes("mode==='valid'&&isBulkSelectable(row)") && script.includes("mode==='unselected'&&!selected"), 'Filtros de linhas prontas e ainda não selecionadas ausentes');
assert(script.includes('${duplicates} duplicata(s)/possível(is) repetição(ões)'), 'Resumo de seleção não informa erros, duplicatas e correspondências pendentes');
assert(cardScript.includes("const description=row.insertCell()") && cardScript.includes("state:item.state===3?'Conciliado':'Confirmado'"), 'Descrição nos resultados da pesquisa não abre edição com o estado e metadados corretos');
assert(cardScript.includes("const occurrenceMatch=/^([rt]):([1-9]\\d*):([1-9]\\d*)$/") &&
  cardScript.includes('if(occurrenceMatch)target.occurrence=') && cardScript.includes('else openStatementEntry(target,edit);'), 'Pesquisa não abre a edição de lançamentos previstos e ocorrências recorrentes');
assert(search.includes('p.id AS card_payment_id') && cardScript.includes('if(item.card_payment_id)openPaymentCancel(item);'),
  'Pesquisa deve encaminhar pagamentos ao fluxo próprio da fatura');
assert(cardScript.includes('editableStandalonePlan()') && cardScript.includes('isLedgerPlan(editingEntry) && !editingEntry?.occurrence') && cardScript.includes("['A definir','Previsto','Confirmado · previsto'].includes(item?.state)") && cardScript.includes("day.required = realized || editingEntry?.state !== 'A definir' || status.value === 'movements'"), 'A definir sem data não abre edição ou exige data antes de efetivar');
assert(cardScript.includes("state:item.planned?({0:'A definir',1:'Previsto',2:'Confirmado · previsto'}[item.state]||'Previsto')") && writes.includes("expected_day=(previous['expected_day'] or data['day']) if realize else") && writes.includes("data['day'] if return_to_plan or not realized else previous['expected_day']"), 'A definição sem data não ganha data fictícia; a edição preserva data prevista e realização usa a data efetiva');
assert(writes.includes("EDITABLE_ENTRY = \"\"\"e.deleted=0 AND e.state IN (0,1,2,3)") && writes.includes("EDITABLE_TRANSFER = \"\"\"e.deleted=0 AND e.state IN (0,1,2,3)"), 'Lançamentos A definir individuais, inclusive transferências, continuam editáveis');
assert(cardScript.includes('const historical = editingEntry ?? {}') && cardScript.includes('row.id === historical.category_id') && cardScript.includes('row.id === historical.contact_id') && cardScript.includes('row.id === historical.payment_method_id'), 'Edição de lançamento não preserva classificações previamente arquivadas');
assert(search.includes('e.revision') && search.includes('t.source_id,t.destination_id'), 'Pesquisa não fornece revisão e pontas da transferência para editar com segurança');
assert(cardScript.includes("'Abrir subcategorias'") && cardScript.includes("'Ver lançamentos deste orçamento'") && cardScript.includes("expanded ? '−' : '＋'"), 'Orçamento não oferece expansão clara da árvore categoria, subcategoria e lançamentos');
assert(cardScript.includes("const canEdit = item.source === 'movement' && item.entry_id != null && [2,3].includes(item.state)") && cardScript.includes("item.category_id,contact_id:item.contact_id,payment_method_id:item.payment_method_id"), 'Detalhes do orçamento não permitem editar lançamentos financeiros compatíveis');
assert(budgets.includes('e.id,e.state,e.revision,m.account_id,m.cents,m.category_id,m.contact_id,m.payment_method_id') && budgets.includes("LEFT JOIN lifecycle_entries e ON b.source='movement' AND e.movement_id=m.id"), 'Detalhes do orçamento não transportam identidade de edição do mesmo movimento');
assert(script.includes("byId('import-search').value.trim()") && script.includes('modeMatch&&matchesRowSearch(tr,query)') && script.includes('cached.normalized.includes(query)'), 'Busca local não combina com os filtros da prévia');
assert(script.includes("const visibleImportRows = 'tbody tr[data-line]:not([hidden],.column-filtered)'") && script.includes('querySelectorAll(visibleImportRows)') && script.includes('visibleLines.has(row.line)'), 'Seleção em lote não respeita as linhas visíveis');
assert(script.includes("amount.classList.add('amount')") && script.includes("amount.classList.add('negative')"), 'Valores negativos da prévia não seguem a regra visual');
assert(script.includes("row.kind!=='invoice_refund'&&(row.kind==='expense'") && script.includes('amountText'), 'Despesas importadas não aparecem negativas em vermelho na prévia');
assert(script.includes("original.textContent='Original: '") && script.includes('displayPreview(updated)') && script.includes('showCorrectionDiagnostics(row)'), 'Correções não aparecem claramente na prévia');
assert(classifiers.includes('history.profiles') && classifiers.includes("touched.has('pessoa')"), 'Sugestões não preservam classificação manual');
assert(accessApi.includes("imports/(preview|commit|candidates|payment-preview|payment|"), 'Rotas POST ausentes');
assert(accessApi.includes('3 * 1024 * 1024') && accessApi.includes('1024 * 1024') && accessApi.includes('65536'), 'Limites de corpo da rota ausentes');
assert(/require_write_access\(token, workspace\)[\s\S]*Imports\(None\).prepare_preview\(data\)[\s\S]*self.finance.bound\(token, workspace, write=True\)/.test(imports) &&
  authorization.includes("self._path(self._session(db,session_token,workspace,'write'))"),
  'Prévia não revalida autorização no limite de gravação');
assert(imports.includes('"conference_choices"') && accessApi.includes("'conference_choices':list"), 'Lote não valida as escolhas de conciliação');
assert(accountApi.includes("'import-history': 'import_history'") && runtime.includes('def import_history(self, token, workspace,') && runtime.includes('self.finance.connection(token, workspace)'), 'Histórico consultivo não está isolado no workspace');
assert(store.includes('TTL = 15 * 60') && store.includes('session_hash') && store.includes('MAX_PREVIEW_BYTES'),
  'Prévia sem sessão, expiração ou limite');
assert(core.includes('def prepare_preview(data)') && core.includes('self.finish_preview(db,token)'),
  'Preparação ou encerramento idempotente da prévia ausente');
assert(accountApi.includes('/imports/result') && imports.includes('def result(self, token, workspace, preview_id)'),
  'Consulta persistida do resultado ausente');
assert(html.includes('id="import-card-limit-field"') && script.includes('confirm_card_limit:byId(\'import-confirm-card-limit\').checked'),
  'Compras de cartão acima do limite não exigem confirmação explícita');
assert(script.includes('cardOverages.map') && script.includes('excedente'), 'Aceite do lote não identifica o excedente de cada cartão');
assert(script.includes("['cartao','Cartão / portador'],['mes_fatura','Mês da fatura (opcional)'],['parcelas','Parcelas']") && script.includes("'import-cards-list'"),
  'Editor da importação não permite corrigir cartão e parcelas');
assert(core.includes('service=CardPurchases(self.accounts)') && core.includes('purchase=service.preview(purchase_args') && core.includes("card_id=card['id']") &&
       core.includes('CardPurchases(self.accounts)') && core.includes('compra de cartão'),
  'Importação de compra de cartão, alocação de fatura ou detecção de duplicata ausente');
assert(core.includes('NOT EXISTS(SELECT 1 FROM card_purchases cp WHERE cp.entry_id=e.id)'),
  'Previsão de compra não deve aparecer duas vezes como possível duplicata');
assert(/if op\.get\('card_id'\):\s+with self\.accounts\.connect\(\) as db:\s+return self\.card_part_report\(db,row,token\)/.test(core), 'Comparação assistida permite comparar compra de cartão com movimento bancário');
assert(accountApi.includes('|card-export|') && runtime.includes('def card_export(') && cardExport.includes('write_excel'),
  'Exportação XLSX das compras do cartão sem rota ou formato Excel');
assert(html.includes('id="export-card-purchases"') && html.includes('id="card-purchases-more"') &&
       cardScript.includes('loadMoreCardPurchases') && cardScript.includes('/card-export/'),
  'Exportação do cartão ou paginação de histórico não integrada à interface');
assert(core.includes('allocations[:10]+allocations[-2:]'), 'Prévia de cronogramas grandes não limita o texto exibido');
assert(html.includes('valor total em <code>valor</code>') && html.includes('<code>conta</code> pode ficar vazia'), 'Instruções de importação de cartão não distinguem total, parcela e conta opcional');
assert(html.includes('Baixar CSV do mesmo padrão'), 'Modelo CSV não sinaliza que também comporta compras de cartão');
assert(script.includes('chosen.has(row.line)&&row.card_id&&!row.planned') &&
       core.includes("quote['exceeds_limit'] and not planned and not confirm_card_limit"), 'O limite deve ser conferido para compras realizadas, no saldo após as linhas anteriores.');
assert(core.includes('Compra realizada ultrapassa o limite em R$'), 'Prévia não explica o valor acima do limite do cartão');
console.log('APROVADO: contrato estático UI/API, compras e exportação de cartão, autorização, limites, prévia por sessão e consulta de resultado.');










