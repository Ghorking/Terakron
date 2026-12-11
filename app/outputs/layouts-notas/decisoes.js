function renderNoteChoices(note, names, fmt) {
  const review = note.review;
  const fee = byId('note-adjust-fee');
  const chosen = review.choices.adjust_fee || '';
  byId('note-adjustment').hidden = review.auto_emoluments || !review.residual;
  fee.replaceChildren(new Option('Escolha a despesa', ''));
  for (const [key, cents] of Object.entries(note.printed_fees)) {
    const option = new Option((names[key] || key) + ' · ' + fmt(cents), key);
    option.disabled = cents < review.residual;
    fee.add(option);
  }
  fee.value = chosen;
  byId('note-remember-fee').checked = !!review.choices.remember_fee;
  const adjust = review.adjustment;
  byId('note-adjust-effect').textContent = adjust
    ? (names[adjust.fee] || adjust.fee) + ' passa de ' + fmt(adjust.before) + ' para ' + fmt(adjust.applied) + '.'
    : review.residual ? 'Diferença a ajustar de ' + fmt(Math.abs(review.residual)) + '.' : '';
  byId('note-post-irrf').hidden = false;
  const postChoice = review.choices.post_irrf ?? review.post_irrf;
  for (const radio of document.querySelectorAll('[name=note-post]')) {
    radio.checked = postChoice !== null && postChoice === (radio.value === 'yes');
  }
}
byId('note-adjust-fee').onchange = event => updateConference({adjust_fee:event.target.value});
byId('note-remember-fee').onchange = event => updateConference({remember_fee:event.target.checked});
byId('note-post-irrf').onchange = event => updateConference({post_irrf:event.target.value==='yes'});

function addManualTicker(label, trade, reviewedNote) {
  const input = elNote('input');
  input.type='text';
  input.maxLength=12;
  input.pattern='[A-Za-z0-9]{5,12}';
  input.required=true;
  input.placeholder='Código do ativo';
  input.setAttribute('aria-label','Código a validar para '+trade.security);
  input.value=reviewedNote.review.choices.tickers?.[trade.security] || '';
  const validate=elNote('button','Validar ticker');
  validate.type='button';
  validate.onclick=()=>{
    const code=input.value.trim().toUpperCase();
    if(!/^[A-Z0-9]{5,12}$/.test(code)){input.reportValidity();return;}
    updateConference({tickers:{...reviewedNote.review.choices.tickers,[trade.security]:code}});
  };
  label.append(input,validate);
}
