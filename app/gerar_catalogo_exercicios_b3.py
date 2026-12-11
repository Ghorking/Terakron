"""Indexa o vínculo de exercício pelo identificador BVMF. Executar fora da requisição HTTP."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import argparse,gzip,json,re
import xml.etree.ElementTree as ET

def blocks(f):
    buf=b''
    while chunk:=f.read(1024*1024):
        parts=(buf+chunk).split(b'</Instrm>');buf=parts.pop()
        for part in parts:
            pos=part.rfind(b'<Instrm>')
            if pos>=0: yield part[pos:]+b'</Instrm>'
        if len(buf)>256_000:raise ValueError('Registro excedeu o limite')
    if b'<Instrm>' in buf:raise ValueError('Registro truncado')

def reference_id(el):
    if el is None or el.findtext('PlcOfListg/MktIdrCd')!='BVMF' or el.findtext('OthrId/Tp/Prtry')!='8':return ''
    return el.findtext('OthrId/Id','')

def index_report(f,day):
    ids={}; codes={}; ambiguous=set()
    for raw in blocks(f):
        if not any(tag in raw for tag in (b'<OptnOnEqtsInf>',b'<ExrcEqtsInf>',b'<EqtyInf>')):continue
        el=ET.fromstring(raw);e=el.find('InstrmInf')[0];get=e.findtext
        if el.findtext('RptParams/RptDtAndTm/Dt')!=day:raise ValueError('Pregão divergente')
        if (el.findtext('RptParams/ActvtyInd')!='true' or get('TradgCcy')!='BRL'
                or not (get('TradgStartDt','~')<=day<=get('TradgEndDt',''))):continue
        ident=reference_id(el.find('FinInstrmId'));ticker=get('TckrSymb','');isin=get('ISIN','')
        if not ident or not ticker or not isin:continue
        if e.tag=='ExrcEqtsInf':
            record=('exercise',ticker,isin,reference_id(e.find('OptnExrcInstrmId')),get('DlvryTp'))
            if ticker in codes and codes[ticker]!=ident:ambiguous.add(ticker)
            codes[ticker]=ident
        elif e.tag=='OptnOnEqtsInf':
            price=e.find('ExrcPric')
            if price is None or price.get('Ccy')!='BRL':continue
            record=('option',ticker,isin,reference_id(e.find('UndrlygInstrmId')),get('DlvryTp'),get('OptnTp'),get('XprtnDt'),price.text,get('PricFctr'))
        else: record=('equity',ticker,isin)
        if ident in ids and ids[ident]!=record:raise ValueError('Identificador BVMF conflitante')
        ids[ident]=record
    result={}
    for code,uid in codes.items():
        if code in ambiguous:continue
        x=ids[uid];o=ids.get(x[3]);u=o and ids.get(o[3]) if o and o[0]=='option' else None
        if (not u or u[0]!='equity' or x[2]!=o[2] or x[4]!=o[4] or o[4]!='1'
              or o[5] not in ('CALL','PUT') or not o[6] or day>o[6] or o[8]!='1'
              or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',o[7] or '') or Decimal(o[7])<=0):continue
        result[code]=[o[1],u[1],o[5],o[6],o[7],u[2],uid,x[3],o[3]]
    return result

def main():
    ap=argparse.ArgumentParser();ap.add_argument('archive',type=Path);ap.add_argument('day');ap.add_argument('output',type=Path);args=ap.parse_args()
    day=date.fromisoformat(args.day);name='IN'+day.strftime('%y%m%d')+'.zip';reports=[]
    with ZipFile(args.archive) as outer:
        inner=outer.getinfo(name)
        if inner.file_size>100_000_000:raise ValueError('Pacote excessivo')
        with ZipFile(BytesIO(outer.read(inner))) as z:
            for item in sorted(z.infolist(),key=lambda i:i.filename):
                if not item.filename.startswith('BVBG.028.') or not item.filename.endswith('.xml'):continue
                if item.file_size>1_500_000_000:raise ValueError('Relatório excessivo')
                with z.open(item) as f:reports.append((item.filename,index_report(f,args.day)))
    if not reports:raise ValueError('Relatório ausente')
    # Publica somente identidades coincidentes em todos os relatórios completos do pregão.
    records={k:v for k,v in reports[0][1].items() if all(r.get(k)==v for _,r in reports[1:])}
    if not records:raise ValueError('Nenhuma série confirmada')
    payload=dict(day=args.day,archive=name,sha256=sha256(args.archive.read_bytes()).hexdigest(),reports=[n for n,_ in reports],records=records)
    args.output.write_bytes(gzip.compress(json.dumps(payload,separators=(',',':'),sort_keys=True).encode(),mtime=0))
    print(len(records),'instrumentos de exercício confirmados')
if __name__=='__main__':main()
