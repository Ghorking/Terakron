function assetFields(fields) {
  const list = elNote('dl');
  for (const [label, value] of fields) {
    const field = elNote('div'), data = elNote('dd');
    if (typeof value === 'number') signed(value, data);
    else data.textContent = value;
    field.append(elNote('dt', label), data);
    list.append(field);
  }
  return list;
}

function executionList(fills, side) {
  const list = elNote('ol');
  list.className = 'asset-executions';
  fills.forEach((fill, index) => {
    const item = elNote('li');
    item.append(elNote('h4', 'Execução '+(index+1)), assetFields([
      ['Descrição no PDF', fill.security], ['Quantidade', String(fill.quantity)],
      ['Preço unitário', noteUnitPrice.format(Number(fill.unit_price))],
      ['Valor bruto', side*fill.gross_cents], ['Taxas', -fill.fee_cents]
    ]));
    list.append(item);
  });
  return list;
}

function assetCard(ticker, issuer, operation, fields) {
  const card = elNote('article');
  card.className = 'portfolio-note-asset note-asset-card';
  const header = elNote('div'), identity = elNote('div');
  header.className = 'asset-heading';
  identity.append(elNote('h3', ticker));
  if (issuer) identity.append(elNote('small', issuer));
  const side = elNote('span', operation);
  side.className = operation.startsWith('Venda') ? 'asset-side sale' : 'asset-side';
  header.append(identity, side);
  card.append(header, assetFields(fields));
  return card;
}
