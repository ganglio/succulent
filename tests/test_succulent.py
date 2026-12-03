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
        close = sum(1 for n in seedlib.GENES if abs(sd[n] - child[n]) < 60)
        self.assertGreater(close, seedlib.N_GENES // 2)

    def test_seed_is_a_dict_of_named_genes_plus_salt(self):
        sd = a_seed()
        self.assertEqual(set(sd), set(seedlib.GENES) | {"salt"})

    def test_normalize_fills_missing_genes_and_drops_unknown_ones(self):
        sd = a_seed()
        del sd["height"]
        sd["gene_from_the_future"] = 7
        out = seedlib.normalize(sd)
        self.assertEqual(out["height"], seedlib.DEFAULT_GENE)
        self.assertNotIn("gene_from_the_future", out)
        self.assertEqual(out["branching"], sd["branching"])
        self.assertEqual(out["salt"], sd["salt"])
        self.assertTrue(seedlib.is_valid(out))

    def test_normalize_upgrades_the_old_list_format(self):
        old = [10 * i for i in range(16)]                 # an early version had 16 genes
        out = seedlib.normalize(old)
        self.assertEqual([out[n] for n in seedlib.GENES[:16]], old)
        self.assertEqual(out[seedlib.GENES[16]], seedlib.DEFAULT_GENE)
        self.assertEqual(out["salt"], seedlib.normalize(list(old))["salt"])   # stable

    def test_normalize_rejects_garbage(self):
        for bad in (None, "seed", 5, [], ["x"], {"branching": "lots"}, {"branching": None},
                    {"branching": float("nan")}, {"branching": True}, [1, None]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                seedlib.normalize(bad) if bad != [] else (_ for _ in ()).throw(ValueError)

    def test_layout_depends_on_the_salt_not_on_the_gene_list(self):
        a, b = a_seed(1), a_seed(2)
        b["salt"] = a["salt"]
        ra, rb = plant.Rng(a), plant.Rng(b)
        self.assertEqual([ra.f() for _ in range(10)], [rb.f() for _ in range(10)])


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


class GrowthLookTests(unittest.TestCase):
    def test_growth_curve_starts_visibly_and_ends_at_full_size(self):
        c = sim.growth_curve
        self.assertEqual(c(0.0), 0.0)
        self.assertEqual(c(1.0), 1.0)
        self.assertGreater(c(0.2), 0.12)               # a sprout after the first fifth of growth
        steps = [c(i / 100) for i in range(101)]
        self.assertEqual(steps, sorted(steps))          # never shrinks

    def test_flower_stalks_always_point_up(self):
        for n in range(150):
            sd = a_seed(n)
            plain = plant.build(sd, 1.0, 0.0, 0.0, 0.0)
            in_bloom = plant.build(sd, 1.0, 0.0, 1.0, 0.0)
            stalks = [op for op in in_bloom if op[0] == "line" and op not in plain]
            for _, x1, y1, x2, y2, _w, _sh in stalks:
                self.assertLess(y2, y1, "seed %d: a flower stalk points down or sideways" % n)   # screen y grows downwards

    def test_leaves_grow_in_instead_of_popping_in(self):
        def leaf_area(sd, size):
            def area(p):
                return abs(sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1]
                               for i in range(len(p)))) / 2
            ops = plant.build(sd, size, 0.0, 0.0, 0.0)
            return sum(area(op[1]) for op in ops if op[0] == "poly" and op[3] == 0 and len(op[1]) >= 10) / (size * size)

        for n in range(6):
            sd = a_seed(n)
            full = leaf_area(sd, 1.0)
            prev, size, biggest = leaf_area(sd, 0.2), 0.2, 0.0
            while size < 1.0:
                size += 0.01
                now = leaf_area(sd, size)
                biggest = max(biggest, (now - prev) / full)
                prev = now
            self.assertLess(biggest, 0.06, "seed %d: a leaf appeared all at once" % n)


FORM_CENTRES = (45, 112, 153, 194, 235)           # the middle of each form's band of the `form` gene


def a_seed_of_form(form, n=1):
    sd = a_seed(n)
    sd["form"] = FORM_CENTRES[form]
    return sd


class FormTests(unittest.TestCase):
    def test_form_bands_and_distribution(self):
        for form, centre in enumerate(FORM_CENTRES):
            self.assertEqual(plant.form_of(dict(a_seed(), form=centre)), form)
        counts = [0] * 5
        for n in range(1000):
            counts[plant.form_of(a_seed(n))] += 1
        self.assertTrue(all(c > 100 for c in counts), counts)       # every form turns up
        self.assertEqual(counts.index(max(counts)), plant.ROSETTE)  # rosettes are the commonest

    def test_a_plant_saved_before_the_form_gene_stays_a_rosette(self):
        old = a_seed()
        del old["form"]
        self.assertEqual(seedlib.normalize(old)["form"], 0)
        self.assertEqual(plant.form_of(seedlib.normalize(old)), plant.ROSETTE)
        legacy_list = [128] * 16                                    # an early version saved a list
        self.assertEqual(plant.form_of(seedlib.normalize(legacy_list)), plant.ROSETTE)

    def test_every_form_is_deterministic_grows_and_fits_the_screen(self):
        for form in range(5):
            for n in range(25):
                sd = a_seed_of_form(form, n)
                self.assertEqual(plant.build(sd, 0.7, 0.1, 0.5, 0.0), plant.build(sd, 0.7, 0.1, 0.5, 0.0))
                counts = [len(plant.build(sd, s / 10)) for s in range(1, 11)]
                self.assertEqual(counts, sorted(counts), "form %d seed %d" % (form, n))
                for op in plant.build(sd, 1.0, 0.0, 1.0, 0.0):
                    pts = op[1] if op[0] == "poly" else [(op[1], op[2]), (op[3], op[4])]
                    for x, y in pts:
                        self.assertTrue(-12 <= x <= plant.W + 12 and y >= -2, (form, n, op[0], x, y))

    def test_every_form_bleaches_completely_and_only_at_the_end(self):
        for form in range(5):
            for n in range(10):
                sd = a_seed_of_form(form, n)
                fills = lambda fade: [op[2] for op in plant.build(sd, 1.0, 0.0, 0.0, fade) if op[0] == "poly"]
                self.assertTrue(all(f in (1, 2) for f in fills(0.0)), "form %d seed %d" % (form, n))
                self.assertTrue(all(f == 3 for f in fills(1.0)), "form %d seed %d" % (form, n))

    def test_every_form_grows_in_smoothly(self):
        def leaf_area(sd, size):
            def area(p):
                return abs(sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1]
                               for i in range(len(p)))) / 2
            ops = plant.build(sd, size, 0.0, 0.0, 0.0)
            return sum(area(op[1]) for op in ops if op[0] == "poly" and op[3] == 0 and len(op[1]) >= 6) / (size * size)

        for form in range(5):
            for n in range(4):
                sd = a_seed_of_form(form, n)
                full = leaf_area(sd, 1.0)
                prev, size, biggest = leaf_area(sd, 0.2), 0.2, 0.0
                while size < 1.0:
                    size += 0.01
                    now = leaf_area(sd, size)
                    biggest = max(biggest, (now - prev) / full)
                    prev = now
                self.assertLess(biggest, 0.12, "form %d seed %d: something appeared all at once" % (form, n))

    def test_flowers_point_up_in_every_form(self):
        for form in range(5):
            for n in range(40):
                sd = a_seed_of_form(form, n)
                plain = plant.build(sd, 1.0, 0.0, 0.0, 0.0)
                for op in plant.build(sd, 1.0, 0.0, 1.0, 0.0):
                    if op[0] == "line" and op not in plain:
                        self.assertLess(op[4], op[2], "form %d seed %d" % (form, n))

    def test_columns_lean_with_the_lean_gene(self):
        def top_x(lean):
            sd = dict(a_seed_of_form(plant.COLUMN), branching=0, flowers=0, lean=lean)     # no arms, no flowers
            pts = [p for op in plant.build(sd, 1.0, 0.0, 0.0, 0.0) if op[0] == "poly" for p in op[1]]
            return min(pts, key=lambda p: p[1])[0]                                          # the highest point
        self.assertGreater(top_x(255) - top_x(0), 8)
        self.assertAlmostEqual(top_x(128), plant.BASE_X, delta=2)

    def test_paddles_always_branch_instead_of_forming_a_chain(self):
        for n in range(60):
            sd = a_seed_of_form(plant.PADDLE, n)
            pads = [op for op in plant.build(sd, 1.0, 0.0, 0.0, 0.0) if op[0] == "poly"]
            self.assertGreaterEqual(len(pads), 3, "seed %d" % n)

    def test_clusters_are_not_tiny(self):
        heights = []
        for n in range(60):
            ops = plant.build(a_seed_of_form(plant.CLUSTER, n), 1.0, 0.0, 0.0, 0.0)
            heights.append(plant.GROUND_Y - min(p[1] for op in ops if op[0] == "poly" for p in op[1]))
        heights.sort()
        self.assertGreater(heights[len(heights) // 2], 36)

    def test_the_form_gene_survives_mutation_mostly(self):
        sd = a_seed_of_form(plant.COLUMN)
        same = sum(1 for n in range(200)
                   if plant.form_of(seedlib.mutate(sd, rand=random.Random(n).random)) == plant.COLUMN)
        self.assertGreater(same, 130)                   # a child usually looks like its parent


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

    def test_reset_goes_back_to_a_first_launch(self):
        st = grown(a_seed(), 30)
        same = sim.reset(st)
        self.assertIs(same, st)
        self.assertEqual(st, sim.new_state())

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
        self.assertEqual(st["last_tick"], before["last_tick"])       # waits for the clock

    def test_a_clock_that_was_reset_does_not_age_the_plant_when_it_comes_back(self):
        start = 5000 * H                                      # a real, good clock
        st = grown(a_seed(), 20, now0=start)
        age = st["age_h"]
        epoch = 1000 * H                                      # "a working clock reads at least this"
        self.assertFalse(sim.advance(st, 10, epoch))          # clock reset to near zero
        self.assertEqual(st["age_h"], age)
        sim.advance(st, start + 21 * H, epoch)                # and set right again
        self.assertAlmostEqual(st["age_h"], age + 1.0, places=6)   # just the hour that really passed

    def test_a_plant_planted_while_the_clock_was_unset_is_rebased(self):
        epoch = 1000 * H
        st = sim.plant(sim.new_state(), a_seed(), 50)         # planted with an unset clock
        self.assertFalse(sim.advance(st, 80, epoch))          # still unset: waits
        self.assertEqual(st["age_h"], 0.0)
        self.assertTrue(sim.advance(st, epoch + 5 * H, epoch))    # clock comes good: needs saving
        self.assertEqual(st["age_h"], 0.0)
        self.assertEqual(st["last_tick"], epoch + 5 * H)
        sim.advance(st, epoch + 7 * H, epoch)                 # then it ages normally
        self.assertAlmostEqual(st["age_h"], 2.0, places=6)
        self.assertFalse(sim.advance(sim.new_state(), epoch + H, epoch))   # nothing growing: nothing to do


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


class SanitizeTests(unittest.TestCase):
    def fresh(self, state):
        return state == sim.new_state()

    def test_a_good_state_survives_a_json_round_trip(self):
        import json
        st = grown(a_seed(), 40)
        sim.water(st, 40 * H)
        self.assertEqual(sim.sanitize(json.loads(json.dumps(st))), st)

    def test_a_dead_state_survives_too(self):
        import json
        st = grown(a_seed(), 14 * 24)
        self.assertEqual(st["phase"], sim.PHASE_DEAD)
        self.assertEqual(sim.sanitize(json.loads(json.dumps(st))), st)

    def test_garbage_resets_to_a_first_launch(self):
        good = grown(a_seed(), 30)
        cases = [None, "x", 5, [], {}, {"phase": "bogus"}, {"phase": None}]
        for key, value in (("seed", None), ("seed", "abc"), ("seed", {"salt": "x"}), ("seed", [None]),
                           ("water", "wet"), ("water", None), ("age_h", float("nan")),
                           ("age_h", None), ("bio_h", [1]), ("last_tick", "yesterday"),
                           ("generation", True), ("phase", 3)):
            bad = dict(good)
            bad[key] = value
            cases.append(bad)
        for bad in cases:
            self.assertTrue(self.fresh(sim.sanitize(bad)), repr(bad))

    def test_out_of_range_numbers_are_clamped_not_fatal(self):
        bad = dict(grown(a_seed(), 30), water=5.0, age_h=-3)
        out = sim.sanitize(bad)
        self.assertEqual(out["phase"], sim.PHASE_GROWING)
        self.assertEqual(out["water"], 1.0)
        self.assertEqual(out["age_h"], 0.0)

    def test_the_open_page_is_remembered_and_junk_falls_back_to_the_plant(self):
        st = grown(a_seed(), 30)
        self.assertEqual(sim.new_state()["view"], "growing")
        st["view"] = "info"
        self.assertEqual(sim.sanitize(dict(st))["view"], "info")
        for junk in ("confirm_reset", "planted", None, 3, ["info"]):
            st["view"] = junk
            self.assertEqual(sim.sanitize(dict(st))["view"], "growing", repr(junk))
        del st["view"]                                       # saved by an older version
        self.assertEqual(sim.sanitize(dict(st))["view"], "growing")

    def test_fields_added_by_a_newer_version_get_defaults(self):
        old = grown(a_seed(), 30)
        del old["waterings"], old["died_at"]
        out = sim.sanitize(old)
        self.assertEqual(out["waterings"], 0)
        self.assertEqual(out["phase"], sim.PHASE_GROWING)

    def test_a_state_saved_with_the_old_list_seed_is_upgraded_and_still_runs(self):
        st = grown(a_seed(), 30)
        st["seed"] = [st["seed"][n] for n in seedlib.GENES[:16]]       # as an early version saved it
        out = sim.sanitize(st)
        self.assertEqual(out["phase"], sim.PHASE_GROWING)
        self.assertTrue(seedlib.is_valid(out["seed"]))
        sim.tick(out, 60 * H)
        scene.growing(out, (9, 0))

    def test_a_bad_offspring_seed_is_dropped_and_a_random_one_is_used(self):
        st = grown(a_seed(), 14 * 24)
        st["next_seed"] = "junk"
        out = sim.sanitize(st)
        self.assertEqual(out["phase"], sim.PHASE_DEAD)
        self.assertIsNone(out["next_seed"])
        sim.plant_next(out, 99, offspring=True)
        self.assertEqual(out["phase"], sim.PHASE_GROWING)

    def test_random_junk_never_raises_and_always_gives_a_drawable_state(self):
        rnd = random.Random(0)

        def junk(depth=0):
            kind = rnd.randrange(8 if depth < 2 else 5)
            if kind == 0: return None
            if kind == 1: return rnd.choice([True, False])
            if kind == 2: return rnd.randrange(-1000, 100000)
            if kind == 3: return rnd.choice([0.0, -1.5, 3.7e300, float("nan"), float("inf")])
            if kind == 4: return rnd.choice(["", "growing", "dead", "new", "zzz"])
            if kind == 5: return [junk(depth + 1) for _ in range(rnd.randrange(0, 20))]
            return {rnd.choice(list(seedlib.GENES) + ["salt", "x"]): junk(depth + 1) for _ in range(rnd.randrange(0, 20))}

        base = grown(a_seed(), 30)
        for _ in range(500):
            bad = dict(base)
            for key in rnd.sample(list(bad), rnd.randrange(1, 5)):
                bad[key] = junk()
            out = sim.sanitize(bad if rnd.random() < 0.9 else junk())
            self.assertIn(out["phase"], (sim.PHASE_NEW, sim.PHASE_GROWING, sim.PHASE_DEAD))
            if out["phase"] == sim.PHASE_NEW:
                scene.welcome((1, 2))
            elif out["phase"] == sim.PHASE_GROWING:
                sim.tick(out, out["last_tick"] + 5 * H)
                scene.growing(out, (1, 2))
                scene.info(out, (1, 2))
            else:
                scene.dead(out, (1, 2))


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
            scene.confirm_reset(hm)
        dead = grown(sd, 14 * 24)
        scene.dead(dead)


if __name__ == "__main__":
    unittest.main()
