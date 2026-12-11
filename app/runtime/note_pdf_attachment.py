"""Prepare only the physical PDF pages belonging to one confirmed broker note."""
from attachments import Attachments
from caixa_pdf import extract, fold


def prepare_note_attachment(note, content, name, *, password=None, verify_broker=False):
    from investment_notes import extract_note_document, group_xp_note_pages

    _, pages = extract_note_document(content, password=password)
    identity = (note['number'], note['trading_day'])
    indexes = next((source for key, source in group_xp_note_pages(pages, physical=True)
                    if key == identity), None)
    if not indexes:
        raise ValueError('Não foi possível localizar as folhas da nota escolhida no PDF.')
    if verify_broker:
        labels = (' '.join(fold(line).split()) for line in pages[indexes[0]].splitlines())
        fragments = {'XP': 'xp investimentos corretora', 'BTG Pactual': 'btg pactual ctvm'}
        broker_label = fragments.get(note['broker'])
        if not broker_label or not any(broker_label in line for line in labels):
            raise ValueError('A corretora no PDF não corresponde à nota do histórico.')
    for index in indexes:
        lines = (' '.join(fold(line).split()) for line in pages[index].splitlines())
        headers = sum('data pregao' in line and 'nota' in line for line in lines)
        if headers>1:
            raise ValueError('Duas notas compartilham a mesma folha. Para anexar, envie um PDF separado da nota escolhida.')
    if indexes == list(range(len(pages))):
        return Attachments.prepare(dict(name=name,content=content),pdf_password=password)
    prepared = Attachments.prepare(
        dict(name=f"nota-{identity[0]}-{identity[1]}.pdf",content=content),
        pdf_password=password,pdf_pages=indexes)
    copied = extract(prepared[3],document='sinacor',password=password)
    if len(copied)!=len(indexes) or [key for key, _ in group_xp_note_pages(copied)]!=[identity]:
        raise ValueError('Não foi possível verificar a cópia da nota para anexar.')
    return prepared
