"""Leitor das notas SINACOR do BTG Pactual (somente leitura do PDF)."""
from pathlib import Path
from datetime import datetime
import re
from caixa_pdf import extract
from sinacor_cash_trades import fold, parse_cash_trades, cents_from_text

M=r'(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+),[0-9]{2}'
FIELDS={'taxa de liquidacao/ccp':'taxa de liquidacao','taxa de transferencia de ativos':'taxa de transferencia',
        'taxa de registro':'taxa de registro','taxa de termo/opcoes':'taxa de termo/opcoes',
        'taxa a.n.a.':'taxa a.n.a.','emolumentos':'emolumentos','execucao casa':'execucao casa',
        'execucao':'execucao','iss* (sao paulo - sp)':'iss','outras bovespa':'outras bovespa'}
def parse(pages):
    identity=None;fees={};subtotals={};irrf=None;liquid=None;volume=None;clearing=False
    for page_number,page in enumerate(pages,1):
        lines=page.splitlines()
        header=next((i for i,x in enumerate(lines) if 'nota de corretagem' in fold(x) and 'data pregao' in fold(x)),None)
        if header is None or not any('btg pactual ctvm' in fold(x) for x in lines[:10]):raise ValueError('Emissor ou cabeçalho não reconhecido')
        match=re.search(r'(\d{4,15})\s+(\d{1,3})\s+(\d{2}/\d{2}/\d{4})',lines[header+1])
        if not match or int(match[2])!=page_number:raise ValueError('Sequência das folhas inválida')
        key=(match[1],datetime.strptime(match[3],'%d/%m/%Y').date().isoformat())
        if identity is not None and identity!=key:raise ValueError('Cabeçalhos divergentes')
        identity=key
        for raw in lines:
            line=' '.join(fold(raw).split())
            if 'corretagem / despesas' in line and 'total corretagem' not in line:clearing=True
            net=re.search(rf'\bliquido para (\d{{2}}/\d{{2}}/\d{{4}})\s+({M})\s+([dc])$',line)
            if net:
                if liquid is not None:raise ValueError('Líquido repetido')
                liquid=(datetime.strptime(net[1],'%d/%m/%Y').date().isoformat(),cents_from_text(net[2])*(-1 if net[3]=='d' else 1))
            v=re.search(rf'\bvalor das operacoes\s+({M})',line)
            if v:volume=cents_from_text(v[1])
            projected=re.search(rf'i\.r\.r\.f\. s/ operacoes, base r\$\s+{M}\s+({M})$',line)
            if projected:irrf=cents_from_text(projected[1])
            for label,kind in FIELDS.items():
                found=re.search(rf'(?<![a-z]){re.escape(label)}\s+({M})(?:\s+([dc]))?$',line)
                if found:
                    amount=cents_from_text(found[1])
                    if kind in fees:raise ValueError('Despesa repetida '+kind)
                    if amount and found[2]!='d':raise ValueError('Sinal de despesa ausente')
                    fees[kind]=amount
            match_clear=re.search(rf'(?<![a-z])clearing\s+({M})(?:\s+([dc]))?$',line)
            if match_clear and clearing:
                amount=cents_from_text(match_clear[1]);
                if amount and match_clear[2]!='d':raise ValueError('Sinal clearing ausente')
                if 'clearing' in fees:raise ValueError('Clearing repetido')
                fees['clearing']=amount
            for label in ('valor liquido das operacoes','total cblc','total bovespa / soma','total corretagem / despesas'):
                s=re.search(rf'{label}\s+({M})(?:\s+([dc]))?$',line)
                if s:
                    if label in subtotals:raise ValueError('Subtotal repetido')
                    subtotals[label]=cents_from_text(s[1])*(-1 if s[2]=='d' else 1)
    if liquid is None or irrf is None or volume is None:raise ValueError('Resumo incompleto')
    trades=parse_cash_trades(pages)
    gross=sum(x.gross_cents*(-1 if x.side=='C' else 1) for x in trades)
    if volume!=sum(x.gross_cents for x in trades):raise ValueError('Volume bruto divergente')
    if gross-sum(fees.values()) not in (liquid[1],liquid[1]+irrf):raise ValueError('Operações e taxas não fecham com líquido')
    if subtotals.get('valor liquido das operacoes')!=gross:raise ValueError('Subtotal líquido divergente')
    cblc=gross-fees.get('taxa de liquidacao',0)-fees.get('taxa de registro',0)-fees.get('taxa de transferencia',0)
    if subtotals.get('total cblc')!=cblc:raise ValueError('Subtotal CBLC divergente')
    if volume is not None:
        subtotals['valor das operacoes'] = volume
    return dict(identity=identity,trades=trades,pages=len(pages),fees=fees,subtotals=subtotals,irrf=irrf,settlement_day=liquid[0],net=liquid[1],gross=gross)

