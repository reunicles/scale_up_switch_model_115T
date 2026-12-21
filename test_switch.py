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


if __name__=='__main__':
    unittest.main()
