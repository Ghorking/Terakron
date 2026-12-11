"""Assistência experimental somente após falha de leitura; nunca confirma valores."""
from investment_notes import extract_note_document
from ia_campos_candidata import suggest
from ia_perguntas_candidata import questions_from_selections,confirm

def preview(content,password,token,workspace,reader,model,select_pages=lambda pages:pages):
    digest,pages=extract_note_document(content,password=password)
    pages=select_pages(pages)
    try:
        reader(pages)
    except ValueError as error:
        if 'Exercício de opção ainda não é suportado' in str(error):
            raise ValueError(f'{error} A IA não consegue contabilizá-lo.') from None
    else:
        raise ValueError('A nota foi lida; a ajuda da IA não é necessária.')
    selections=suggest(pages,model)['suggestions']
    return questions_from_selections(selections,token,workspace,digest)

def answer(content,password,token,workspace,proposal,answers):
    digest,_=extract_note_document(content,password=password)
    return confirm(proposal,answers,token,workspace,digest)
