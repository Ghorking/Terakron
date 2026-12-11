"""1.0088 r10: nota BM&F da XP com "Total líquido (#)" em 0,00 e vencimento marcado com "@" (dados fictícios)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'runtime'))

from sinacor_futures import parse_futures_note  # noqa: E402


def page(trades, bruto, proj, custos, normal, hash_total, liquido):
    header = ('C/V Mercadoria Vencimento Quantidade Preço/Ajuste Tipo Negócio '
              'Vlr de Operação/Ajuste D/C Taxa Operacional')
    return '\n'.join([
        'NOTA DE NEGOCIAÇÃO', header, *trades,
        'Venda disponível Compra disponível Venda Opções Compra Opções Valor dos negócios',
        f'0,00 0,00 0,00 0,00 {bruto}',
        'IRRF IRRF Day Trade (proj.) Taxa operacional Taxa registro BM&F Taxas BM&F (emol+f.gar)',
        f'0,00 {proj} 0,00 1,38 0,74 | D',
        '+Outros Custos Impostos Ajuste de posição Ajuste day trade Total de custos operacionais',
        f'0,00 0,00 0,00 {bruto} {custos}',
        'Outros IRRF operacional Total Conta Investimento Total Conta Normal Total liquido (#) Total líquido da nota',
        f'0,00 0,00 0,00 {normal} {hash_total} {liquido}',
        '+Custos BM&F, conforme Ofício Circular BM&F 079/2007-DG',
    ])


TRADES = ['C WDO V26 01/10/2026 1 5.165,50 DAY TRADE 99,09 C 0,00',
          'V WDO V26 @01/10/2026 1 5.167,00 DAY TRADE 84,09 D 0,00']


class NotaBmfTotal(unittest.TestCase):
    def test_total_hash_zero_e_arroba_no_vencimento(self):
        text = page(TRADES, '15,00 | C', '0,12', '2,12 | D', '12,76 | C', '0,00', '12,76 | C')
        result = parse_futures_note([text], '2026-09-16')
        self.assertEqual(result['reported_net_cents'], 1276)
        self.assertEqual(result['bmf_projected_irrf_cents'], 12)
        self.assertEqual(result['fees_cents'], 212)
        self.assertEqual(result['trades'][1]['futures_expiry'], '2026-10-01')

    def test_total_hash_com_outro_agregado(self):
        text = page(TRADES, '15,00 | C', '0,12', '2,12 | D', '12,76 | C', '9,90 | D', '12,76 | C')
        self.assertEqual(parse_futures_note([text], '2026-09-16')['reported_net_cents'], 1276)

    def test_liquido_da_nota_divergente_continua_recusado(self):
        text = page(TRADES, '15,00 | C', '0,12', '2,12 | D', '12,76 | C', '0,00', '12,86 | C')
        with self.assertRaises(ValueError):
            parse_futures_note([text], '2026-09-16')

    def test_conta_normal_divergente_continua_recusada(self):
        text = page(TRADES, '15,00 | C', '0,12', '2,12 | D', '12,66 | C', '0,00', '12,76 | C')
        with self.assertRaises(ValueError):
            parse_futures_note([text], '2026-09-16')


if __name__ == '__main__':
    unittest.main()
