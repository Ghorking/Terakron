"""Vínculos do cartão reutilizam os mesmos cadastros/validações bancários."""
from finance_validation import FinanceValidationError
from contacts import Contacts
from payment_methods import PaymentMethods

class CardClassifications:
    FIELDS=('contact_id','payment_method_id')

    @classmethod
    def normalize(cls,data,*,preserve_null=False):
        result={}
        for name in cls.FIELDS:
            if name not in data:continue
            value=data[name]
            if value is not None and (type(value) is not int or not 1<=value<=2**63-1):raise FinanceValidationError('Contato ou meio de pagamento inválido.')
            # Não altera o hash de comandos antigos sem vínculos.
            if value is not None or preserve_null:result[name]=value
        return result

    @staticmethod
    def validate(db,payload,current=None):
        current=current or {}
        contact=payload.get('contact_id',current.get('contact_id'))
        method=payload.get('payment_method_id',current.get('payment_method_id'))
        return dict(contact_id=Contacts.validate(db,contact,current.get('contact_id')),
                    payment_method_id=PaymentMethods.validate(db,method,'expense',current.get('payment_method_id')))
