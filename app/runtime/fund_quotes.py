"""Consulta de cotas públicas sem transmitir dados da carteira à CVM."""
import csv
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from threading import BoundedSemaphore
from time import monotonic
from decimal import Decimal, InvalidOperation
from io import BytesIO, TextIOWrapper
import re
from urllib.error import HTTPError
from urllib.request import urlopen
from zipfile import ZipFile

from investment_records import FUND_CLASSES, canonical_cnpj

MAX_DOWNLOAD = 32 * 1024 * 1024
_online_slots = BoundedSemaphore(2)


class QuoteSelectionRequired(ValueError):
    def __init__(self, field, choices, message):
        super().__init__(message)
        self.field = field
        self.choices = sorted(choices)


def registered_fund(db, asset):
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('investment_assets','investment_asset_identifiers')")}
    if len(tables) == 2:
        row = db.execute("""SELECT i.value,a.kind FROM investment_assets a JOIN investment_asset_identifiers i
            ON i.asset=a.id AND i.field='cnpj' WHERE a.active=1 AND a.id=?""", (asset,)).fetchone()
        if row and row[1] in FUND_CLASSES:
            return canonical_cnpj(row[0])
    raise ValueError("Selecione um fundo ativo com CNPJ cadastrado.")


@lru_cache(maxsize=128)
def _lookup(cnpj, cutoff, subclass, class_cnpj, period):
    if not _online_slots.acquire(blocking=False):
        raise RuntimeError("Consulta ocupada.")
    try:
        result = fund_quote(cnpj, cutoff, subclass, class_cnpj)
        return dict(result, consultada_em=datetime.now(timezone.utc).isoformat())
    finally:
        _online_slots.release()


def portfolio_fund_quote(cnpj, filters, today):
    cutoff = today
    if 'ate' in filters:
        try:
            cutoff = date.fromisoformat(filters['ate'])
        except ValueError:
            raise ValueError("Informe uma data válida para a cota.") from None
        if cutoff.isoformat() != filters['ate'] or cutoff > today or cutoff.year < 2000:
            raise ValueError("Informe uma data válida até hoje.")
    return _lookup(cnpj, cutoff, filters.get('subclasse'), filters.get('classe'), int(monotonic() // 300))


def cvm_rows(stream, cnpj, cutoff):
    fields = csv.DictReader(stream, delimiter=";")
    identifier = next((f for f in ("CNPJ_FUNDO_CLASSE", "CNPJ_FUNDO") if f in (fields.fieldnames or ())), None)
    if not identifier or not {"VL_QUOTA", "DT_COMPTC"}.issubset(fields.fieldnames):
        raise ValueError("Informe Diário com colunas desconhecidas.")
    for row in fields:
        if re.sub(r"[./-]", "", row[identifier].strip().upper()) != cnpj:
            continue
        day = date.fromisoformat(row["DT_COMPTC"])
        if day <= cutoff:
            yield day, (row.get("ID_SUBCLASSE") or "").strip(), row["VL_QUOTA"].strip()


REGISTRY_URL = "https://dados.cvm.gov.br/dados/FI/CAD/DADOS/registro_fundo_classe.zip"


def registry_rows(archive, name, required):
    entry = archive.getinfo(name)
    if entry.file_size > 150 * 1024 * 1024:
        raise ValueError("Cadastro CVM excede o limite da consulta.")
    with archive.open(entry) as stream, TextIOWrapper(stream, encoding="latin-1", newline="") as text:
        reader = csv.DictReader(text, delimiter=";")
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("Cadastro da CVM com colunas desconhecidas.")
        yield from reader


def fund_classes(cnpj, cutoff):
    with urlopen(REGISTRY_URL, timeout=30) as response:
        payload = response.read(MAX_DOWNLOAD + 1)
    if len(payload) > MAX_DOWNLOAD:
        raise ValueError("Cadastro CVM excede o limite da consulta.")
    with ZipFile(BytesIO(payload)) as archive:
        funds = registry_rows(archive, "registro_fundo.csv", {"CNPJ_Fundo", "ID_Registro_Fundo"})
        ids = {r["ID_Registro_Fundo"] for r in funds
               if re.sub(r"[./-]", "", r["CNPJ_Fundo"].strip().upper()) == cnpj}
        if not ids:
            return set()
        classes = registry_rows(archive, "registro_classe.csv",
                                {"ID_Registro_Fundo", "CNPJ_Classe", "Data_Inicio"})
        return {canonical_cnpj(r["CNPJ_Classe"].strip().upper()) for r in classes
                if r["ID_Registro_Fundo"] in ids and r["CNPJ_Classe"].strip()
                and (not r["Data_Inicio"] or date.fromisoformat(r["Data_Inicio"]) <= cutoff)}


def fund_quote(cnpj, cutoff, subclass=None, class_cnpj=None):
    cnpj = canonical_cnpj(cnpj.strip().upper())
    classes = fund_classes(cnpj, cutoff)
    if class_cnpj:
        identifier = canonical_cnpj(class_cnpj.strip().upper())
        if identifier not in classes:
            raise ValueError("O cadastro CVM não vincula a classe escolhida ao fundo nessa data.")
    elif len(classes) > 1:
        raise QuoteSelectionRequired("classe", classes, "Escolha o CNPJ da classe com --classe: " + ", ".join(sorted(classes)))
    else:
        identifier = next(iter(classes), cnpj)
    previous_month_end = cutoff.replace(day=1) - timedelta(days=1)
    for reference in (cutoff, previous_month_end):
        quote = monthly_fund_quote(identifier, reference, subclass)
        if quote is not None:
            quote["cnpj_consultado"] = cnpj
            return quote
    raise ValueError("Sem cota para o CNPJ e a subclasse até a data consultada no mês ou no mês anterior.")


@lru_cache(maxsize=128)
def application_fund_quote(cnpj, day, window):
    if not _online_slots.acquire(blocking=False):
        raise RuntimeError("Consulta de cota ocupada. Tente novamente.")
    try:
        return monthly_fund_quote(cnpj,day,None,exact=True)
    finally:
        _online_slots.release()


def monthly_fund_quote(cnpj, cutoff, subclass, *, exact=False):
    month = cutoff.strftime("%Y%m")
    filename = "inf_diario_fi_" + month
    url = "https://dados.cvm.gov.br/dados/FI/DOC/INF_DIARIO/DADOS/" + filename + ".zip"
    try:
        with urlopen(url, timeout=30) as response:
            payload = response.read(MAX_DOWNLOAD + 1)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    if len(payload) > MAX_DOWNLOAD:
        raise ValueError("Arquivo CVM excede o limite da consulta.")
    with ZipFile(BytesIO(payload)) as archive:
        entry = archive.getinfo(filename + ".csv")
        if entry.file_size > 150 * 1024 * 1024:
            raise ValueError("Informe Diário excede o limite da consulta.")
        with archive.open(entry) as stream, TextIOWrapper(stream, encoding="latin-1", newline="") as text:
            records = [record for record in cvm_rows(text, cnpj, cutoff) if not exact or record[0]==cutoff]
    subclasses = {code for _,code,_ in records}
    if subclass is None and len(subclasses) > 1:
        raise QuoteSelectionRequired("subclasse", subclasses, "Escolha a subclasse do CNPJ. Identificadores publicados: " +
                         ", ".join(code or "(sem identificador)" for code in sorted(subclasses)))
    selected = [(day, value) for day, code, value in records if subclass is None or code == subclass]
    if not selected:
        return None
    latest = max(day for day,_ in selected)
    try:
        values = {Decimal(value.replace(",", ".")) for day,value in selected if day == latest}
    except InvalidOperation:
        raise ValueError("A publicação mais recente contém cota ausente ou inválida.") from None
    if len(values) != 1 or not all(value.is_finite() and value > 0 for value in values):
        raise ValueError("Cota ausente ou divergente na publicação mais recente.")
    return dict(cnpj=cnpj, subclasse=subclass if subclass is not None else next(iter(subclasses)),
                data=latest.isoformat(), valor=format(values.pop(), "f"), moeda="BRL", fonte=url)


