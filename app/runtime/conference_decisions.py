"""Protótipo puro P22D: valida uma decisão, sem banco, API ou gravação."""
from datetime import date
from account_dates import today_in_sao_paulo
import re


class ConferenceDecisions:
    @classmethod
    def batch(cls,choices,selected,operations,targets):
        """Combina decisões contra fotografias do servidor, ainda sem gravar."""
        if not isinstance(selected,list) or len(selected)>2000 or any(type(n) is not int or n<2 for n in selected) or len(set(selected))!=len(selected):
            raise ValueError('Seleção inválida.')
        if not isinstance(choices,list) or len(choices)>len(selected):raise ValueError('Conferências inválidas.')
        if not isinstance(operations,dict) or not isinstance(targets,dict):raise ValueError('Fotografias do servidor inválidas.')
        decisions=[];lines=set();references=set()
        for choice in choices:
            if not isinstance(choice,dict):raise ValueError('Conferência inválida.')
            line=choice.get('line');reference=choice.get('reference')
            if type(line) is not int or line not in selected or line in lines:raise ValueError('Confira somente linhas selecionadas, sem repetição.')
            if not isinstance(reference,str) or reference in references:raise ValueError('Duas linhas não podem conferir o mesmo alvo.')
            target=targets.get(line,{})
            if not isinstance(target,dict):raise ValueError('Fotografia de linha inválida.')
            decisions.append(cls.validate(choice,operations.get(line),target.get(reference)))
            lines.add(line);references.add(reference)
        return dict(decisions=decisions,count=len(decisions),realizations=sum(d['realize'] for d in decisions),
                    preserved_realized=sum(d['preserve_existing_financial'] for d in decisions),writes_performed=False)

    @staticmethod
    def day(value,label):
        try:parsed=date.fromisoformat(value)
        except (ValueError,TypeError):raise ValueError(label+': data inválida.') from None
        if parsed.isoformat()!=value or parsed>today_in_sao_paulo():raise ValueError(label+': informe hoje ou data anterior.')
        return value

    @classmethod
    def validate(cls,choice,operation,target):
        if not isinstance(choice,dict) or set(choice)!={'line','reference','signature','window_days','checked','reconciled_day'}:
            raise ValueError('Decisão de conferência inválida.')
        if type(choice['line']) is not int or choice['line']<2:raise ValueError('Escolha uma linha válida.')
        if choice['checked'] is not True:raise ValueError('Confirme explicitamente a conferência antes de salvar.')
        if type(choice['window_days']) is not int or not 0<=choice['window_days']<=31:raise ValueError('Janela inválida.')
        if not isinstance(choice['signature'],str) or not re.fullmatch(r'[0-9a-f]{64}',choice['signature']):raise ValueError('Fotografia inválida.')
        if not isinstance(target,dict) or target.get('reference')!=choice['reference'] or target.get('signature')!=choice['signature']:
            raise ValueError('A correspondência mudou. Compare novamente.')
        if not isinstance(operation,dict) or operation.get('planned') or operation.get('kind') not in ('income','expense','transfer'):
            raise ValueError('Escolha uma linha realizada válida.')
        file_day=cls.day(operation.get('day'),'Data do arquivo')
        status=target.get('status');reference=choice['reference']
        if status=='realized':
            if target.get('already_reconciled') and choice['reconciled_day']!=target.get('reconciled_day'):
                raise ValueError('Este lançamento já está conciliado. Use Vincular para preservar a conferência existente.')
            pattern=r't:[1-9][0-9]*' if operation['kind']=='transfer' else r'm:[1-9][0-9]*'
            actual=cls.day(target.get('day'),'Data do realizado')
        elif status=='planned':
            pattern=r'p:(?:e:[1-9][0-9]*|t:[1-9][0-9]*:[1-9][0-9]*)' if operation['kind']=='transfer' else r'p:(?:e:[1-9][0-9]*|r:[1-9][0-9]*:[1-9][0-9]*)'
            actual=file_day
        else:raise ValueError('Correspondência inválida.')
        if not isinstance(reference,str) or not re.fullmatch(pattern,reference):raise ValueError('Natureza e referência incompatíveis.')
        # O núcleo financeiro e a disponibilidade ainda deverão ser revalidados
        # pelo motor e pelo serviço transacional futuro. Este módulo não os substitui.
        proof=cls.day(choice['reconciled_day'],'Data da conferência')
        if proof<actual:raise ValueError('A conferência não pode anteceder a realização.')
        if status=='realized' and abs((date.fromisoformat(actual)-date.fromisoformat(file_day)).days)>choice['window_days']:
            raise ValueError('Realizado fora da janela escolhida.')
        if status=='planned':
            try:expected=date.fromisoformat(target.get('day',''))
            except (ValueError,TypeError):raise ValueError('Escolha uma previsão datada.') from None
            if expected.isoformat()!=target['day'] or abs((expected-date.fromisoformat(file_day)).days)>choice['window_days']:
                raise ValueError('Previsão fora da janela escolhida.')
        return dict(line=choice['line'],reference=reference,state=3,reconciled_day=proof,
                    realized_day=actual,file_day=file_day,realize=status=='planned',
                    preserve_existing_financial=status=='realized',date_difference=actual!=file_day)
