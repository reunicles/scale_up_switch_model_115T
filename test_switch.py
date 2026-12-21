import unittest
from switch_sim import Config, Rate, Matcher, simulate


class Regression(unittest.TestCase):
    def run_case(self, **opts):
        r = simulate(Config(ports=4, cycles=256, drain=4000, load=.8, **opts))
        self.assertTrue(r['drained'])
        self.assertEqual(r['offered'],r['delivered'])
        return r

    def test_rate(self):
        for size in (64,128):
            gate=Rate(400,8*size)
            self.assertEqual(sum(gate.step() for _ in range(64)),3200//size)

    def test_match(self):
        req={(i,o):True for i in range(4) for o in range(4)}
        m=Matcher(1)
        winners=set()
        for _ in range(32):
            grants=list(m.match(req,1,4))
            for side in (0,1):
                self.assertEqual(len({g[side] for g in grants}),len(grants))
            winners.update(grants)
        self.assertEqual(len(winners),16)

    def test_incast(self):
        r=self.run_case(traffic='incast',port_credits=0,depth=64)
        self.assertGreater(r['blocked_slots'],0)
        self.assertLessEqual(r['max_port_gbps'],400)

    def test_local(self):
        r=self.run_case(traffic='local',pool=128)
        self.assertEqual(r.get('core0',0)+r.get('core1',0),0)

    def test_credit_delay(self):
        fast=self.run_case(credit_delay=1,port_credits=16)
        slow=self.run_case(credit_delay=120,port_credits=16)
        self.assertGreater(fast['wire_pct'],slow['wire_pct'])

    def test_striping(self):
        a=self.run_case(traffic='parity',route='parity')
        b=self.run_case(traffic='parity')
        self.assertEqual(a.get('core1',0),0)
        self.assertGreater(b['core1'],0)
        self.assertEqual(a['offered'],b['offered'])

    def test_replay(self):
        r=self.run_case(replay_every=7,replay_delay=4,traffic='agentic')
        self.assertEqual(r['replays'],r['offered']//7)

    def test_banks(self):
        self.assertGreater(self.run_case(scheduler='banked',banks=1)['bank_stalls'],0)

    def test_reproducible(self):
        self.assertEqual(self.run_case(route='hash'),self.run_case(route='hash'))

    def test_overload_is_visible(self):
        r=simulate(Config(traffic='incast',cycles=128,ports=4))
        self.assertFalse(r['drained'])
        self.assertEqual(r['offered'],r.get('delivered',0)+r['resident']+r['backlog'])


    def test_latency_cohort(self):
        for traffic, delay in [('local',81), ('permutation',82)]:
            r = self.run_case(traffic=traffic)
            self.assertGreaterEqual(r['switch_p99'], delay)
            self.assertEqual(r['transactions_generated'], r['transactions_completed'])
            self.assertIsNone(r['small_p99'])
        r = self.run_case(traffic='gather')
        self.assertEqual(r['small_p99'], r['transaction_p99'])

    def test_credit_only_drain(self):
        c = Config(ports=3, traffic='local', cycles=30, drain=100,
                   load=.2, credit_delay=200)
        r = simulate(c)
        self.assertEqual(r['offered'], r['delivered'])
        self.assertGreater(r['credit_returns_pending'], 0)
        self.assertFalse(r['drained'])
        self.assertIsNone(r['cell_p99'])

    def test_remote_incast(self):
        r = self.run_case(traffic='remote_incast', fan=8)
        self.assertEqual(r['local_cells'], 0)
        self.assertEqual(r['core0'] + r['core1'], r['delivered'])
        with self.assertRaises(ValueError):
            simulate(Config(traffic='remote_incast', ports=2, fan=7))

    def test_fractional_rate_with_header(self):
        gate = Rate(16384, (128+16)*8)
        self.assertEqual(sum(gate.step() for _ in range(9)), 128)

    def test_zero_demand(self):
        r = simulate(Config(load=0, cycles=4))
        self.assertTrue(r['drained'])
        self.assertEqual(r['wire'], 0)
        self.assertEqual(r['transactions_completed'], 0)
        self.assertIsNone(r['transaction_p99'])

    def test_destination_bound(self):
        for credits in (0, 1, 16):
            r = simulate(Config(ports=4, traffic='incast', load=1, cycles=80,
                                depth=5, port_credits=credits))
            self.assertEqual(r['resident'], min(credits or 5, 5))
            self.assertIsNone(r['transaction_p99'])


if __name__=='__main__':
    unittest.main()
