"""Audit the committed experiment data. Run validate.py and sweep.py to refresh."""
import csv
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).parent


class ReportTests(unittest.TestCase):
    def test_results(self):
        rows=json.loads((ROOT/'results.json').read_text())
        self.assertEqual(len(rows),21)
        for r in rows:
            self.assertEqual(r['offered'],r['delivered']+r['backlog']+r['resident'])
            self.assertLessEqual(r['max_port_gbps'],400)
            if r['drained']:
                self.assertEqual(r['offered'],r['delivered'])
            if r['config']['traffic']=='incast':
                self.assertEqual(r['max_port_gbps'],400)
        parity=[r for r in rows if r['config']['traffic']=='parity']
        self.assertEqual(parity[0]['offered'],parity[1]['offered'])
        self.assertGreater(parity[1]['wire_pct'],parity[0]['wire_pct'])

    def test_sweep(self):
        with (ROOT/'sweep.csv').open() as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),30)
        self.assertEqual(len({(r['speedup'],r['header_B'],r['seed']) for r in rows}),30)
        for seed in ('17','42','91'):
            self.assertEqual(len({r['offered_pct'] for r in rows if r['seed']==seed}),1)
