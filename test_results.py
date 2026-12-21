"""Audit the committed experiment data. Run validate.py and sweep.py to refresh."""
import csv
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).parent


class ReportTests(unittest.TestCase):
    def test_results(self):
        rows=json.loads((ROOT/'results.json').read_text())
        self.assertEqual(len(rows),27)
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

    def test_matrix_matches_json(self):
        data = json.loads((ROOT/'results.json').read_text())
        table = [line.strip('|').split('|') for line in
                 (ROOT/'validation_report.md').read_text().splitlines()
                 if line.startswith('|')][2:]
        self.assertEqual(len(table), len(data))
        for row, r in zip(table, data):
            c = r['config']
            window = c['cycles'] - c['warmup']
            cap = window * c['ports'] * 4 * 400
            self.assertEqual(row[:2], [c['traffic'], f"{c['load']:.0%}"])
            for key, value in [('offered_pct', r['generated']*c['cell']),
                               ('wire_pct', r['wire']*c['cell']),
                               ('payload_pct', r['payload'])]:
                self.assertEqual(r[key], round(value*800/cap, 3))
            self.assertEqual(row[3:8], [str(r[key]) for key in
                ('offered_pct','wire_pct','payload_pct','max_port_gbps','source_end')])
            self.assertEqual(int(row[8]), r['resident'] + r['backlog'])
            self.assertEqual(row[9], str(r['transaction_p99']) if r['drained'] else '—')
            self.assertEqual(row[10], str(r['drained']))
            self.assertEqual(r['drained'], not (int(row[8]) or r['credit_returns_pending']))
            if not r['drained']:
                self.assertTrue(all(v is None for k,v in r.items() if k.endswith('_p99')))
            else:
                self.assertEqual(r['transactions_generated'], r['transactions_completed'])

    def test_paired_traces(self):
        data = json.loads((ROOT/'results.json').read_text())
        incasts = [r for r in data if r['config']['traffic'].endswith('incast')]
        self.assertEqual(len({r['offered'] for r in incasts}), 1)
        for r in incasts:
            self.assertEqual(r['max_port_gbps'], 400)
            if r['config']['traffic']=='remote_incast':
                self.assertEqual(r['local_cells'], 0)
                self.assertGreater(min(r['core0'], r['core1']), 0)
        gather = [r for r in data if r['config']['traffic']=='gather']
        self.assertEqual(len(gather), 6)
        readme = (ROOT/'README.md').read_text()
        for r in gather[:4]:
            c = r['config']
            left = r['backlog'] + r['resident']
            self.assertIn(f"| {c['credits']} | {c['port_credits']} | "
                          f"{r['wire_pct']:.3f}% | {left:,} |", readme)
        self.assertEqual(len({r['generated'] for r in gather[:4]}), 1)
        self.assertEqual(gather[-2]['generated'], gather[-1]['generated'])
        self.assertEqual(gather[-2]['offered'], gather[-1]['offered'])

    def test_documented_sweep_means(self):
        from statistics import mean
        with (ROOT/'sweep.csv').open() as f:
            rows = list(csv.DictReader(f))
        readme = (ROOT/'README.md').read_text()
        for speed in (1, 1.14, 1.25, 1.5, 2):
            means = [mean(float(r['wire_pct']) for r in rows
                          if float(r['speedup'])==speed and int(r['header_B'])==h)
                     for h in (0,16)]
            self.assertIn(f'| {speed:.2f}× | {means[0]:.2f}% | {means[1]:.2f}% |', readme)

    def test_architecture_figures(self):
        import re
        import xml.etree.ElementTree as ET
        spec = (ROOT/'switch_spec.md').read_text()
        paths = re.findall(r'!\[.*?\]\((diagrams/.*?\.svg)\)',spec)
        self.assertEqual(len(set(paths)), 7)
        for path in paths:
            root = ET.parse(ROOT/path).getroot()
            self.assertEqual(root.tag, '{http://www.w3.org/2000/svg}svg')
