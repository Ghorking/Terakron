"""Load Excel 97–2003 workbooks as inert cells after checking the BIFF stream."""
from io import StringIO
from struct import unpack_from

import xlrd
from xlrd.biffh import XL_BOUNDSHEET, XL_BOUNDSHEET_VB_MODULE, XL_FILEPASS, XL_FORMULA_OPCODES, XL_OBJ, XL_SUPBOOK
from xlrd.compdoc import CompDoc, SIGNATURE

from finance_validation import FinanceValidationError


def checked_workbook(raw):
    if not raw.startswith(SIGNATURE):
        raise FinanceValidationError('O arquivo não é uma planilha Excel .xls (97–2003). Confira a extensão.',code='204')
    log = StringIO()
    try:
        compound = CompDoc(raw, logfile=log)
        streams = {node.name.casefold() for node in compound.dirlist}
        if {'encryptioninfo','encryptedpackage'} <= streams:
            raise FinanceValidationError('O Excel está protegido por senha. Salve uma cópia sem senha.',code='204')
        if any(node.etype == 1 for node in compound.dirlist):
            raise FinanceValidationError('Excel com macro ou objeto incorporado não é aceito.',code='204')
        stream = compound.get_named_stream('Workbook') or compound.get_named_stream('Book')
        if not stream:
            raise ValueError('Fluxo de trabalho ausente.')
        inspect_biff8(stream)
        workbook = xlrd.open_workbook(file_contents=stream,on_demand=True,ragged_rows=True,logfile=log)
        if not 1 <= workbook.nsheets <= 24:
            workbook.release_resources()
            raise FinanceValidationError('Excel .xls deve ter entre 1 e 24 planilhas.',code='204')
        return workbook
    except FinanceValidationError:
        raise
    except Exception:
        raise FinanceValidationError('Excel .xls inválido ou não compatível. Confira o arquivo e tente novamente.',code='204') from None


def inspect_biff8(stream):
    if len(stream)<8 or unpack_from('<H',stream)[0]!=0x0809 or unpack_from('<H',stream,4)[0]!=0x0600:
        raise FinanceValidationError('Use uma planilha Excel .xls no formato Excel 97–2003.',code='204')
    offset = 0
    while offset+4 <= len(stream):
        opcode,length = unpack_from('<HH',stream,offset)
        start = offset+4
        end = start+length
        if opcode==0 and length==0:
            if any(stream[offset:]):
                raise ValueError('Preenchimento BIFF inválido.')
            return
        if end>len(stream):
            raise ValueError('Registro BIFF incompleto.')
        if opcode in XL_FORMULA_OPCODES:
            raise FinanceValidationError('Excel .xls com fórmulas não é aceito. Cole os valores e gere nova prévia.',code='204')
        if opcode==XL_FILEPASS:
            raise FinanceValidationError('O Excel está protegido por senha. Salve uma cópia sem senha.',code='204')
        if opcode==XL_BOUNDSHEET and length>=6 and stream[start+5] in (0x01, XL_BOUNDSHEET_VB_MODULE):
            raise FinanceValidationError('Excel com planilha de macro não é aceito.',code='204')
        if opcode==XL_OBJ and not is_static_picture(stream[start:end]):
            raise FinanceValidationError('Excel com objeto incorporado não é aceito.',code='204')
        if opcode==XL_SUPBOOK and (length<4 or unpack_from('<H',stream,start+2)[0]!=0x0401):
            raise FinanceValidationError('Excel com vínculos externos não é aceito.',code='204')
        offset=end
    if offset!=len(stream) and any(stream[offset:]):
        raise ValueError('Registro BIFF incompleto.')


def is_static_picture(data):
    # BIFF8 ftCmo for a picture, optionally followed by ftCf/ftPioGrbit,
    # with a zero picture flag word and no OLE reference, formula, or control.
    if len(data) not in (26, 38) or unpack_from('<HHH', data) != (0x15, 18, 8):
        return False
    tail = data[22:]
    if len(tail) == 12 + 4:
        return tail == bytes.fromhex('07000200ffff08000200000000000000')
    return tail == b'\0\0\0\0'


def values(sheet, number, datemode):
    result=[]
    for cell in sheet.row(number):
        if cell.ctype==xlrd.XL_CELL_ERROR:
            raise FinanceValidationError(f'Linha {number+1}: células com erro não são aceitas.',code='204')
        if cell.ctype==xlrd.XL_CELL_DATE:
            try:
                value=xlrd.xldate_as_datetime(cell.value,datemode).date()
            except (ValueError,OverflowError):
                raise FinanceValidationError(f'Linha {number+1}: data inválida no Excel.',code='204') from None
        elif cell.ctype==xlrd.XL_CELL_BOOLEAN:
            value=bool(cell.value)
        else:
            value=None if cell.ctype in (xlrd.XL_CELL_EMPTY,xlrd.XL_CELL_BLANK) else cell.value
        result.append(value)
    return result

