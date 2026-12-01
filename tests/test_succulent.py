import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps", "succulent"))

import clock
import plant
import scene
import seed as seedlib
import sim

H = 3600


def a_seed(n=1):
    return seedlib.random_seed(random.Random(n).random)


def grown(seed, hours, now0=0):
    st = sim.plant(sim.new_state(), seed, now0)
    sim.tick(st, now0 + hours * H)
    return st


def tended(seed, hours):
    """Grown for `hours` by a keeper who waters before the plant ever dries out."""
    st = sim.plant(sim.new_state(), seed, 0)
    for h in range(1, int(hours) + 1):
        sim.tick(st, h * H)
        if st["water"] < 0.35:
            sim.water(st, h * H)
    return st


class SeedTests(unittest.TestCase):
    def test_random_seed_is_valid(self):
        for n in range(20):
            self.assertTrue(seedlib.is_valid(a_seed(n)))

    def test_mutate_stays_valid_and_is_a_variation(self):
        sd = a_seed()
        child = seedlib.mutate(sd, rand=random.Random(5).random)
        self.assertTrue(seedlib.is_valid(child))
        self.assertNotEqual(sd, child)
        close = sum(1 for a, b in zip(sd, child) if abs(a - b) < 60)
        self.assertGreater(close, seedlib.N_GENES // 2)


class PlantTests(unittest.TestCase):
    def test_deterministic(self):
        sd = a_seed()
        self.assertEqual(plant.build(sd, 0.6, 0.1, 0.5), plant.build(sd, 0.6, 0.1, 0.5))

    def test_different_seeds_differ(self):
        self.assertNotEqual(plant.build(a_seed(1), 1.0), plant.build(a_seed(2), 1.0))

    def test_grows_monotonically(self):
        sd = a_seed()
        counts = [len(plant.build(sd, s / 10)) for s in range(1, 11)]
        self.assertEqual(counts, sorted(counts))

    def test_stays_within_screen_sides_and_top(self):
        # below the bottom edge is harmless: the soil is drawn over it
        for n in range(60):
            for op in plant.build(a_seed(n), 1.0, 0.0, 1.0):
                pts = op[1] if op[0] == "poly" else [(op[1], op[2]), (op[3], op[4])]
                for x, y in pts:
                    self.assertTrue(-5 <= x <= plant.W + 5 and 0 <= y, (n, op[0], x, y))


    def _leaf_fills(self, sd, fade):
        return [op[2] for op in plant.build(sd, 1.0, 0.0, 0.0, fade) if op[0] == "poly"]

    def test_fade_bleaches_everything_by_the_end_and_never_before_it_starts(self):
        sd = a_seed()
        self.assertTrue(all(f in (1, 2) for f in self._leaf_fills(sd, 0.0)))
        self.assertTrue(all(f == 3 for f in self._leaf_fills(sd, 1.0)))

    def test_fade_is_gradual(self):
        sd = a_seed()
        white = [sum(1 for f in self._leaf_fills(sd, x / 10) if f == 3) for x in range(0, 11)]
        self.assertEqual(white, sorted(white))
        self.assertTrue(0 < white[5] < white[10], white)


class SimTests(unittest.TestCase):
    def test_average_life_is_about_a_week(self):
        lives = []
        for n in range(40):
            sd = a_seed(n)
            st = sim.plant(sim.new_state(), sd, 0)
            t = 0
            while st["phase"] == sim.PHASE_GROWING:
                t += H
                sim.tick(st, t)
                if st["water"] < 0.35:
                    sim.water(st, t)
            lives.append(st["age_h"] / 24)
        self.assertTrue(6.0 < sum(lives) / len(lives) < 8.0, lives)

    def test_neglect_kills_early(self):
        sd = a_seed()
        st = grown(sd, 14 * 24)
        self.assertEqual(st["phase"], sim.PHASE_DEAD)
        self.assertIn(st["cause"], ("thirst", "age"))
        self.assertLess(st["age_h"], sim.lifespan_h(sd))

    def test_overwatering_hurts(self):
        sd = a_seed()
        st = sim.plant(sim.new_state(), sd, 0)
        for _ in range(8):
            sim.water(st, 0)
        self.assertGreater(st["drown_h"], 0)

    def test_death_leaves_valid_offspring(self):
        st = grown(a_seed(), 14 * 24)
        self.assertTrue(seedlib.is_valid(st["next_seed"]))
        sim.plant_next(st, 99, offspring=True)
        self.assertEqual(st["phase"], sim.PHASE_GROWING)
        self.assertEqual(st["generation"], 2)

    def test_plant_is_fully_faded_when_it_dies(self):
        st = grown(a_seed(), 14 * 24)
        self.assertEqual(sim.view(st)["fade"], 1.0)

    def test_fade_start_comes_from_the_seed_between_75_and_90_percent(self):
        starts = [sim.fade_start(a_seed(n)) for n in range(200)]
        self.assertTrue(all(0.75 <= f <= 0.90 for f in starts))
        self.assertGreater(max(starts) - min(starts), 0.1)       # it really varies

    def test_plant_starts_fading_at_its_seeds_fade_start(self):
        sd = a_seed()
        life_h = sim.lifespan_h(sd)
        before = tended(sd, life_h * (sim.fade_start(sd) - 0.02))
        after = tended(sd, life_h * (sim.fade_start(sd) + 0.02))
        self.assertEqual(before["phase"], sim.PHASE_GROWING)
        self.assertEqual(sim.view(before)["fade"], 0.0)
        self.assertGreater(sim.view(after)["fade"], 0.0)

    def test_catch_up_is_same_as_ticking(self):
        sd = a_seed()
        one = grown(sd, 60)
        st = sim.plant(sim.new_state(), sd, 0)
        for h in range(1, 61):
            sim.tick(st, h * H)
        for k in ("age_h", "bio_h", "water", "dry_h"):
            self.assertAlmostEqual(one[k], st[k], places=6)

    def test_clock_going_backwards_is_harmless(self):
        st = grown(a_seed(), 10, now0=1000 * H)
        before = dict(st)
        sim.tick(st, 500 * H)
        self.assertEqual(st["age_h"], before["age_h"])


class ClockTests(unittest.TestCase):
    def test_epoch(self):
        self.assertEqual(clock.to_seconds((1970, 1, 1, 0, 0, 0)), 0)
        self.assertEqual(clock.to_seconds((2000, 3, 1, 12, 30, 15)), 951913815)
        self.assertEqual(clock.to_seconds((2026, 12, 2, 0, 0, 0)) - clock.to_seconds((2026, 12, 1, 0, 0, 0)), 86400)


    def test_local_hm(self):
        t = clock.to_seconds((2026, 12, 1, 23, 59, 30))
        self.assertEqual(clock.local_hm(t, 0), (23, 59))
        self.assertEqual(clock.local_hm(t, 60), (0, 59))
        self.assertEqual(clock.local_hm(t, -300), (18, 59))


class SceneTests(unittest.TestCase):
    def test_all_screens_build(self):
        sd = a_seed()
        st = grown(sd, 40)
        for hm in (None, (9, 5)):
            scene.welcome(hm)
            scene.seed_planted(sd, hm)
            scene.growing(st, hm)
            scene.info(st, hm)
            scene.dead(grown(sd, 14 * 24), hm)
        dead = grown(sd, 14 * 24)
        scene.dead(dead)


if __name__ == "__main__":
    unittest.main()
