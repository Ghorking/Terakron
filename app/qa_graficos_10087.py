"""1.0087 r42: custo total por ponto da evolução (linha valor de mercado × custo) e presença dos
gráficos no pacote. Dados fictícios em memória."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from qa_eventos_corporativos_10087 import base, position, event
import investment_valuation as valuation


def point(db, day='2026-11-20'):
    result, = valuation.valuation_points(db, [day])
    return result


class CustoNaEvolucao(unittest.TestCase):
    def test_custo_soma_posicoes_abertas(self):
        db = base(); position(db, 1, '100', '10'); position(db, 4, '30', '100', account=8)
        self.assertEqual(point(db)['cost_cents'], 100000 + 300000)

    def test_desdobramento_preserva_custo_total(self):
        db = base(); position(db, 1, '100', '10')
        event(db, 'split', 1, ratio_from='1', ratio_to='2')
        self.assertEqual(point(db)['cost_cents'], 100000)

    def test_sem_posicao_sem_custo(self):
        db = base()
        self.assertIsNone(point(db)['cost_cents'])


class Pacote(unittest.TestCase):
    def test_graficos_injetados_antes_da_carteira(self):
        source = (ROOT / 'outputs' / 'layouts-notas' / 'graficos.js').read_text('utf-8')
        for name in ('function leveDonut', 'function leveLineChart', 'function leveBudgetBars'):
            self.assertIn(name, source)
        pages = (ROOT / 'homologacao_paginas_notas.py').read_text('utf-8')
        self.assertIn("'graficos.js'", pages)
        beta = (ROOT / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
        self.assertIn("typeof leveBudgetBars==='function'", beta)

    def test_ajuda_descreve_os_graficos(self):
        text = (ROOT / 'runtime' / 'help_tutorials.py').read_text('utf-8')
        self.assertIn('Gráficos da Visão geral', text)
        self.assertIn('Previsto × realizado por categoria', text)


if __name__ == '__main__':
    unittest.main()
