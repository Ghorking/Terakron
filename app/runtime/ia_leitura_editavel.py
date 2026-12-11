"""Prepara somente referências da área de negócios. Não grava nem assina uma nota."""
import json,re
from hashlib import sha256
from note_ai_repair import candidates, proof
from sinacor_cash_trades import TRADE, fold

def draft(pages, questions, *, digest, token, workspace, account, index, number, day, total):
    # Vincular a sugestão à nota selecionada mesmo quando houver várias no PDF.
    starts=[]
    for pi,page in enumerate(pages):
        inside=False
        for li,raw in enumerate(page.splitlines()):
            label=fold(raw.strip())
            if label.startswith('negocios realizados') or label=='negociacoes':inside=True
            elif label.startswith(('resumo dos negocios','resumo financeiro')):inside=False
            elif inside and re.match(r'^\s*\d+\s*-',raw):starts.append((pi,li))
    if len(starts)!=1:return None
    pi,start=starts[0];lines=pages[pi].splitlines();end=start
    text=lines[start].strip();row=TRADE.fullmatch(text)
    repair=None
    if not row:
        hits=[x for x in candidates(pages) if x[:2]==(pi,start)]
        if len(hits)!=1:return None
        _,_,end,text=hits[0];row=TRADE.fullmatch(text)
        fingerprint=sha256(json.dumps([digest,number,day],separators=(',',':')).encode()).hexdigest() if total>1 else digest
        joins=[[pi,start,end]]
        repair=dict(joins=joins,signature=proof(token,[workspace,account,fingerprint,index],joins))
    if not row or fold(row['market']) not in ('vista','fracionario'):return None
    evidence=[q for q in questions if q['page']==pi+1 and start+1<=q['line']<=end+1]
    if not questions:return None
    return dict(page=pi+1,line=start+1,source=' '.join(lines[start:end+1])[:1000],
                suggested_tickers=list(dict.fromkeys(q['value'] for q in evidence if q['role']=='ticker')),repair=repair)
