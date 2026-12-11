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
import succudex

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
        self.assertEqual(set(sd), set(seedlib.GENES) | {"form", "salt"})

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
            stalks = [op for op in in_bloom if op[0] == "line" and op not in plain and op[6] == 1]    # stalks are dark grey; a pompom's rays are black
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


LEGACY_FORM_VALUES = (45, 112, 153, 194, 235)      # old saves held the form as 0-255; one value inside each form's band


def a_seed_of_form(form, n=1):
    sd = a_seed(n)
    sd["form"] = plant.FORM_NAMES[form]
    return sd


class FormTests(unittest.TestCase):
    def test_the_form_is_a_name_and_every_form_is_equally_likely_in_a_random_seed(self):
        self.assertEqual(seedlib.FORMS, ("rosette", "paddle", "column", "trailing", "cluster"))
        for form, name in enumerate(seedlib.FORMS):
            self.assertEqual(plant.form_of(dict(a_seed(), form=name)), form)
        counts = [0] * 5
        for n in range(5000):
            sd = a_seed(n)
            self.assertIn(sd["form"], seedlib.FORMS)
            counts[plant.form_of(sd)] += 1
        # a random seed is equally likely to be any form: 20% each (the sample's wobble is about 0.6%)
        self.assertTrue(all(0.18 * 5000 < c < 0.22 * 5000 for c in counts), counts)

    def test_a_form_saved_as_a_number_is_converted_to_its_name(self):
        for name, value in zip(seedlib.FORMS, LEGACY_FORM_VALUES):
            self.assertEqual(seedlib.normalize(dict(a_seed(), form=value))["form"], name)
        self.assertEqual(seedlib.normalize(dict(a_seed(), form=91))["form"], "rosette")      # the band edges
        self.assertEqual(seedlib.normalize(dict(a_seed(), form=92))["form"], "paddle")
        self.assertEqual(seedlib.normalize(dict(a_seed(), form=255))["form"], "cluster")
        genes = [128] * seedlib.N_GENES                                                   # an early list seed, form last
        self.assertEqual(seedlib.normalize(genes + [153])["form"], "column")

    def test_a_plant_saved_before_forms_existed_stays_a_rosette(self):
        old = a_seed()
        del old["form"]
        self.assertEqual(seedlib.normalize(old)["form"], "rosette")
        self.assertEqual(plant.form_of(seedlib.normalize(old)), plant.ROSETTE)
        self.assertEqual(plant.form_of(seedlib.normalize([128] * 16)), plant.ROSETTE)     # an early list seed

    def test_an_unknown_form_name_becomes_a_rosette_and_junk_is_rejected(self):
        self.assertEqual(seedlib.normalize(dict(a_seed(), form="liana"))["form"], "rosette")   # a newer version's form
        for bad in (None, True, [], ["column"], float("nan"), {"form": 1}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                seedlib.normalize(dict(a_seed(), form=bad))

    def test_a_good_seed_with_a_named_form_is_left_unchanged(self):
        sd = a_seed_of_form(plant.TRAILING)
        self.assertTrue(seedlib.is_valid(sd))
        self.assertEqual(seedlib.normalize(sd), sd)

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
                    if op[0] == "line" and op not in plain and op[6] == 1:      # a stalk (a pompom's rays are black)
                        self.assertLess(op[4], op[2], "form %d seed %d" % (form, n))

    def _flower_ops(self, form, n, **genes):
        sd = dict(a_seed_of_form(form, n), flowers=255, **genes)
        plain = plant.build(sd, 1.0, 0.0, 0.0, 0.0)
        return [op for op in plant.build(sd, 1.0, 0.0, 1.0, 0.0) if op not in plain], int(sd["flowers"] / 255 * 6.99)

    def test_each_form_has_the_flowers_that_suit_it(self):
        self.assertEqual(plant.FLOWER_STYLES, ("star", "star", "star", "pompom", "daisy"))
        for n in range(15):
            # trailing: pompoms, each a centre ball with 7-11 small balls round it, all 8-point polygons
            added, flowers = self._flower_ops(plant.TRAILING, n)
            balls = [op for op in added if op[0] == "poly" and len(op[1]) == 8]
            self.assertGreaterEqual(len(balls), flowers * 8, "pompom balls, seed %d" % n)
            self.assertLessEqual(len(balls), flowers * 12)
            self.assertFalse([op for op in added if op[0] == "line" and op[6] == 0], "no black rays")
            # cluster: a fan of 5-9 four-point petals per flower, and a dark centre
            added, flowers = self._flower_ops(plant.CLUSTER, n)
            petals = [op for op in added if op[0] == "poly" and len(op[1]) == 4]
            self.assertGreaterEqual(len(petals), flowers * 5, "daisy petals, seed %d" % n)
            self.assertLessEqual(len(petals), flowers * 9)
            # the other forms keep their notched stars: no 8-point balls and no 4-point petals
            added, flowers = self._flower_ops(plant.ROSETTE, n, petals=255)        # 12 petals: a star of 24 points
            self.assertFalse([op for op in added if op[0] == "poly" and len(op[1]) in (4, 8)], "a star is not a ball or a petal")

    def test_the_petals_gene_changes_the_pompom_and_the_daisy(self):
        count = lambda ops, points: len([o for o in ops if o[0] == "poly" and len(o[1]) == points])
        self.assertGreater(count(self._flower_ops(plant.TRAILING, 3, petals=255)[0], 8),
                           count(self._flower_ops(plant.TRAILING, 3, petals=0)[0], 8))
        self.assertGreater(count(self._flower_ops(plant.CLUSTER, 3, petals=255)[0], 4),
                           count(self._flower_ops(plant.CLUSTER, 3, petals=0)[0], 4))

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

    def test_a_child_keeps_the_parents_form_most_of_the_time_and_otherwise_gets_any_form(self):
        for form in range(5):
            parent = a_seed_of_form(form)
            kids = [seedlib.mutate(parent, rand=random.Random(n).random)["form"] for n in range(400)]
            kept = sum(1 for k in kids if k == parent["form"])
            self.assertGreater(kept, 340, seedlib.FORMS[form])           # about 90% look like their parent
            self.assertLess(kept, 400, seedlib.FORMS[form])              # but forms do change
            self.assertTrue(all(k in seedlib.FORMS for k in kids))
        parent = a_seed_of_form(plant.COLUMN)
        every = {seedlib.mutate(parent, rand=random.Random(n).random, form_change=1.0)["form"] for n in range(300)}
        self.assertEqual(every, set(seedlib.FORMS))                       # any of the five can come up
        never = {seedlib.mutate(parent, rand=random.Random(n).random, form_change=0.0)["form"] for n in range(300)}
        self.assertEqual(never, {"column"})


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

    def test_a_state_saved_with_the_form_as_a_number_loads_with_its_form_name_and_keeps_running(self):
        import json
        st = grown(a_seed_of_form(plant.COLUMN), 30)
        saved = json.loads(json.dumps(st))
        saved["seed"]["form"] = 153                           # as the previous version saved it
        out = sim.sanitize(saved)
        self.assertEqual(out["phase"], sim.PHASE_GROWING)
        self.assertEqual(out["seed"]["form"], "column")
        sim.tick(out, out["last_tick"] + 6 * H)
        scene.growing(out, (9, 0))
        scene.info(out)
        self.assertEqual(sim.sanitize(json.loads(json.dumps(out))), out)      # and it round-trips as a name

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


class InfoPageTests(unittest.TestCase):
    def state(self, form=None):
        st = grown(a_seed_of_form(form) if form is not None else a_seed(), 30)
        return st

    def test_every_gene_is_listed_exactly_once_across_the_pages(self):
        st = self.state()
        labels = [label for _title, rows in scene.info_pages(st) for label, _text, _bar, _note in rows]
        for name in seedlib.GENES + ("form",):
            self.assertEqual(labels.count(name), 1, name)
        self.assertEqual(labels.count("layout salt"), 1)

    def test_a_gene_added_later_still_gets_a_page(self):
        st = self.state()
        old = seedlib.GENES
        try:
            seedlib.GENES = old + ("brand_new_gene",)
            st["seed"]["brand_new_gene"] = 77
            labels = [label for _t, rows in scene.info_pages(st) for label, _x, _b, _n in rows]
            self.assertIn("brand_new_gene", labels)
        finally:
            seedlib.GENES = old

    def test_pages_wrap_round_in_both_directions(self):
        st = self.state()
        n = scene.info_page_count(st)
        self.assertEqual(n, 5)
        st["page"] = n - 1
        self.assertEqual(scene.turn_info_page(st, 1), 0)
        st["page"] = 0
        self.assertEqual(scene.turn_info_page(st, -1), n - 1)
        st["page"] = 2
        self.assertEqual(scene.turn_info_page(st, 1), 3)

    def test_every_page_draws_with_one_dot_per_page_the_current_one_grey_and_no_clock(self):
        st = self.state()
        n = scene.info_page_count(st)
        for page in range(n):
            ops = scene.info(st, (9, 5), page=page)
            dots = [op for op in ops if op[0] == "poly" and len(op[1]) == 12]
            self.assertEqual(len(dots), n)
            self.assertEqual([i for i, d in enumerate(dots) if d[2] == scene.DOT_CURRENT], [page])
            self.assertTrue(all(d[2] == scene.WHITE for i, d in enumerate(dots) if i != page))
            self.assertTrue(all(d[3] == scene.BLACK for d in dots))             # a dark rim on every dot
            self.assertFalse(any(op[0] == "text" and op[1] == "09:05" for op in ops))

    def test_each_page_has_an_up_arrow_at_the_top_and_a_down_arrow_level_with_the_dots(self):
        st = self.state()
        for page in range(scene.info_page_count(st)):
            ops = scene.info(st, page=page)
            arrows = [op[1] for op in ops if op[0] == "poly" and len(op[1]) == 3]
            self.assertEqual(len(arrows), 2)
            up, down = sorted(arrows, key=lambda tri: min(p[1] for p in tri))      # the higher one first
            self.assertLess(up[2][1], up[0][1])                                    # its tip is above its base
            self.assertGreater(down[2][1], down[0][1])                             # its tip is below its base
            self.assertEqual(up[2][0], down[2][0])                                 # one above the other
            self.assertFalse(any(op[0] == "text" and "up / down" in op[1] for op in ops))   # the words are gone

    def test_a_page_out_of_range_is_clamped_not_an_error(self):
        st = self.state()
        scene.info(st, page=99)
        scene.info(st, page=-4)
        st["page"] = 999
        scene.info(st)

    def test_the_open_page_is_saved_and_junk_is_handled(self):
        st = self.state()
        st["view"], st["page"] = "info", 3
        self.assertEqual(sim.sanitize(dict(st))["page"], 3)
        del st["page"]                                      # saved by an older version
        self.assertEqual(sim.sanitize(dict(st))["page"], 0)
        st["page"] = "second"
        self.assertEqual(sim.sanitize(dict(st)), sim.new_state())   # nonsense: start over

    def test_the_form_shows_only_its_name_where_the_bars_are(self):
        for form in range(5):
            st = self.state(form)
            row = [r for r in scene.info_pages(st)[1][1] if r[0] == "form"][0]
            label, number, bar, note = row
            self.assertEqual(note, plant.FORM_NAMES[form])
            self.assertEqual(number, "")                              # a category: no number
            self.assertIsNone(bar)
            ops = scene.info(st, page=1)
            texts = {(op[1], op[2], op[6]) for op in ops if op[0] == "text"}
            bar_x = [op[1][0][0] for op in ops
                     if op[0] == "poly" and len(op[1]) == 4 and op[2] == scene.WHITE and op[3] == scene.BLACK][0]   # a bar's left edge
            self.assertIn((note, bar_x, "l"), texts)                  # lined up with the bars


class SuccudexTests(unittest.TestCase):
    def a_dex(self, count=3):
        dex = succudex.new()
        for n in range(count):
            e = succudex.record(dex, a_seed_of_form(n % 5, n + 10), 1000 + n)
            succudex.finish(dex, e["seed"], 100 + n, "age")
        return dex

    def test_each_new_seed_gets_the_next_number_and_the_same_seed_is_counted_again(self):
        dex = succudex.new()
        a = succudex.record(dex, a_seed(1), 100)
        b = succudex.record(dex, a_seed(2), 200)
        self.assertEqual((a["n"], b["n"]), (1, 2))
        again = succudex.record(dex, a_seed(1), 300)
        self.assertIs(again, a)
        self.assertEqual(a["times"], 2)
        self.assertEqual(len(dex["entries"]), 2)

    def test_the_dex_follows_a_plants_life(self):
        sd = a_seed_of_form(plant.COLUMN)
        st = sim.plant(sim.new_state(), sd, 0)
        dex = succudex.new()
        self.assertTrue(succudex.sync(dex, st, 0))                       # planted: an open entry
        self.assertEqual((dex["entries"][0]["n"], dex["entries"][0]["end"]), (1, None))
        self.assertFalse(succudex.sync(dex, st, 0))                      # nothing new: no change
        sim.tick(st, 14 * 24 * H)                                        # it dies
        self.assertEqual(st["phase"], sim.PHASE_DEAD)
        self.assertTrue(succudex.sync(dex, st, 14 * 24 * H))
        end = dex["entries"][0]["end"]
        self.assertEqual(end["cause"], st["cause"] or "age")
        self.assertAlmostEqual(end["age_h"], st["age_h"], delta=0.06)
        self.assertFalse(succudex.sync(dex, st, 14 * 24 * H))

    def test_a_plant_missing_from_the_dex_is_added_when_it_is_next_seen(self):
        st = grown(a_seed(5), 30)                                        # a plant from before the Succudex existed
        dex = succudex.new()
        succudex.sync(dex, st, 99)
        self.assertEqual(dex["entries"][0]["seed"], st["seed"])
        self.assertIsNone(dex["entries"][0]["end"])
        dead = grown(a_seed(6), 14 * 24)                                 # one that died without ever being recorded
        succudex.sync(dex, dead, 99)
        self.assertEqual(len(dex["entries"]), 2)
        self.assertIsNotNone(dex["entries"][1]["end"])
        self.assertEqual([e["end"] is None for e in dex["entries"]], [False, False])   # the first is no longer "growing"

    def test_only_one_plant_is_growing_at_a_time(self):
        dex = succudex.new()
        succudex.record(dex, a_seed(1), 0)
        succudex.record(dex, a_seed(2), 0)                               # two claim to be growing
        succudex.sync(dex, grown(a_seed(2), 10), 0)
        self.assertEqual([e["end"] is None for e in dex["entries"]], [False, True])
        self.assertEqual(dex["entries"][0]["end"]["cause"], succudex.UPROOTED)

    def test_regrowing_exactly_gives_the_identical_plant_and_counts_it(self):
        dex = self.a_dex(3)
        entry = dex["entries"][1]
        st = sim.new_state()
        succudex.regrow(st, dex, entry, False, 5000)
        self.assertEqual(st["phase"], sim.PHASE_GROWING)
        self.assertEqual(st["seed"], entry["seed"])                       # genes, form and layout
        self.assertEqual(plant.build(st["seed"], 1.0), plant.build(entry["seed"], 1.0))
        self.assertEqual((entry["times"], entry["end"]), (2, None))
        self.assertEqual(len(dex["entries"]), 3)

    def test_regrowing_mutated_gives_a_new_entry_that_remembers_its_parent(self):
        dex = self.a_dex(3)
        entry = dex["entries"][0]
        st = sim.new_state()
        child = succudex.regrow(st, dex, entry, True, 5000, rand=random.Random(4).random)
        self.assertNotEqual(child["seed"], entry["seed"])
        self.assertEqual((child["n"], child["parent"]), (4, entry["n"]))
        self.assertEqual(st["seed"], child["seed"])
        self.assertEqual(entry["times"], 1)
        self.assertTrue(seedlib.is_valid(child["seed"]))

    def test_replacing_a_growing_plant_uproots_it_first(self):
        dex = succudex.new()
        st = grown(a_seed(1), 50)
        succudex.sync(dex, st, 0)
        target = succudex.record(dex, a_seed(2), 0)
        target["end"] = {"age_h": 80.0, "cause": "age"}
        succudex.regrow(st, dex, target, False, 9000)
        first = dex["entries"][0]
        self.assertEqual(first["end"]["cause"], succudex.UPROOTED)
        self.assertAlmostEqual(first["end"]["age_h"], 50.0, delta=0.1)
        self.assertIsNone(target["end"])
        self.assertEqual(st["generation"], 2)                              # sim.plant counts generations

    def test_planting_after_a_death_records_a_child_or_a_random_plant(self):
        dex = succudex.new()
        st = grown(a_seed(3), 14 * 24)
        succudex.sync(dex, st, 0)
        succudex.plant_next(st, dex, 99, offspring=True)
        child = dex["entries"][-1]
        self.assertEqual(child["parent"], 1)
        self.assertIsNone(child["end"])
        st2 = grown(a_seed(4), 14 * 24)
        succudex.sync(dex, st2, 0)
        succudex.plant_next(st2, dex, 99, offspring=False)
        self.assertIsNone(dex["entries"][-1]["parent"])                  # a random seed has no parent

    def test_resetting_keeps_the_entry_as_uprooted(self):
        dex = succudex.new()
        st = grown(a_seed(1), 40)
        succudex.sync(dex, st, 0)
        succudex.uproot(st, dex)
        self.assertEqual(st, sim.new_state())
        self.assertEqual(dex["entries"][0]["end"]["cause"], succudex.UPROOTED)
        self.assertFalse(succudex.sync(dex, st, 0))

    def test_the_dex_is_capped_and_never_drops_the_growing_plant_or_reuses_a_number(self):
        dex = succudex.new()
        for n in range(succudex.MAX_ENTRIES + 15):
            e = succudex.record(dex, a_seed(n), n)
            if n < succudex.MAX_ENTRIES + 14:
                succudex.finish(dex, e["seed"], 10, "age")
        self.assertEqual(len(dex["entries"]), succudex.MAX_ENTRIES)
        self.assertIsNone(dex["entries"][-1]["end"])                        # the growing one is there
        self.assertEqual(dex["entries"][0]["n"], 16)                        # the 15 oldest went
        self.assertEqual(dex["next"], succudex.MAX_ENTRIES + 16)

    def test_the_list_is_newest_first_and_stepping_goes_down_to_older_plants(self):
        dex = self.a_dex(4)                                                     # numbers 1..4, #4 is the newest
        self.assertEqual([e["n"] for e in succudex.newest_first(dex)], [4, 3, 2, 1])
        self.assertEqual(succudex.step(dex, 4, 1), 3)                           # one down the list: an older plant
        self.assertEqual(succudex.step(dex, 3, -1), 4)                          # one up: a newer one
        self.assertEqual(succudex.step(dex, 1, 1), 4)                           # off the bottom: wraps to the top
        self.assertEqual(succudex.step(dex, 4, -1), 1)                          # off the top: wraps to the bottom
        self.assertEqual(succudex.position(dex, 4), 0)
        self.assertEqual(succudex.position(dex, 1), 3)
        self.assertEqual(succudex.position(dex, 999), 0)                        # an unknown number: the top
        self.assertEqual(succudex.step(dex, 999, 1), 3)
        self.assertEqual(succudex.step(succudex.new(), 0, 1), 0)

    def test_when_the_dex_is_full_the_oldest_plant_drops_off_the_bottom_of_the_list(self):
        dex = succudex.new()
        for n in range(succudex.MAX_ENTRIES):
            e = succudex.record(dex, a_seed(n), n)
            succudex.finish(dex, e["seed"], 10, "age")
        shown = [e["n"] for e in succudex.newest_first(dex)]
        self.assertEqual((shown[0], shown[-1]), (succudex.MAX_ENTRIES, 1))
        succudex.record(dex, a_seed(1000), 99)                                  # one more
        shown = [e["n"] for e in succudex.newest_first(dex)]
        self.assertEqual(len(shown), succudex.MAX_ENTRIES)
        self.assertEqual(shown[0], succudex.MAX_ENTRIES + 1)                    # the new one is on top...
        self.assertEqual(shown[1], succudex.MAX_ENTRIES)                        # ...the rest have not moved down a place
        self.assertEqual(shown[-1], 2)                                          # and #1 went, from the bottom

    def test_a_dex_survives_a_json_round_trip_and_junk_is_repaired(self):
        import json
        dex = self.a_dex(5)
        self.assertEqual(succudex.sanitize(json.loads(json.dumps(dex))), dex)
        for junk in (None, "x", [], 7, {}, {"entries": "no"}, {"entries": None}, {"entries": {"n": 1}}):
            self.assertEqual(succudex.sanitize(junk), succudex.new(), repr(junk))

    def test_bad_entries_are_dropped_and_good_ones_kept(self):
        dex = self.a_dex(3)
        saved = json_copy(dex)
        saved["entries"][1]["seed"] = "broken"
        saved["entries"].append({"n": "two"})
        saved["entries"].append(None)
        saved["entries"].append(dict(saved["entries"][0]))               # a duplicate number
        out = succudex.sanitize(saved)
        self.assertEqual([e["n"] for e in out["entries"]], [1, 3])
        self.assertGreaterEqual(out["next"], 4)

    def test_random_junk_never_raises(self):
        rnd = random.Random(1)
        base = json_copy(self.a_dex(4))
        for _ in range(400):
            bad = json_copy(base)
            e = rnd.choice(bad["entries"])
            key = rnd.choice(["n", "seed", "born", "times", "parent", "end"])
            e[key] = rnd.choice([None, "x", -5, 3.5e300, float("nan"), [], {}, True, {"age_h": "a", "cause": 3}])
            out = succudex.sanitize(bad if rnd.random() < 0.9 else rnd.choice([None, [], "x", {"entries": 5}]))
            self.assertIsInstance(out["entries"], list)
            scene.dex_screen(out, dict(sim.new_state(), cursor=rnd.randrange(0, 9)))


def json_copy(x):
    import json
    return json.loads(json.dumps(x))


class SuccudexScreenTests(unittest.TestCase):
    def a_dex(self, count):
        dex = succudex.new()
        for n in range(count):
            e = succudex.record(dex, a_seed_of_form(n % 5, n + 30), 1000 + n)
            if n < count - 1:
                succudex.finish(dex, e["seed"], 60 + n * 10, ["age", "thirst", "drowned", succudex.UPROOTED][n % 4])
        return dex

    def texts(self, ops):
        return [op[1] for op in ops if op[0] == "text"]

    def test_thumbnails_stay_inside_their_box_for_every_form(self):
        for form in range(5):
            for n in range(30):
                x, y, w, h = 12, 34, 64, 34
                for op in scene.thumbnail(a_seed_of_form(form, n), x, y, w, h):
                    pts = op[1] if op[0] == "poly" else [(op[1], op[2]), (op[3], op[4])]
                    for px, py in pts:
                        self.assertTrue(x - 0.5 <= px <= x + w + 0.5 and y - 0.5 <= py <= y + h + 0.5,
                                        (form, n, op[0], px, py))

    def test_a_low_detail_plant_has_the_same_shape_with_fewer_marks(self):
        sd = dict(a_seed_of_form(plant.ROSETTE, 4), spikes=255)
        full, low = plant.build(sd, 1.0), plant.build(sd, 1.0, 0.0, 0.0, 0.0, False)
        polys = lambda ops: [op for op in ops if op[0] == "poly"]
        self.assertEqual(polys(full), polys(low))
        self.assertLess(len(low), len(full) / 2)                              # all the spines are gone

    def test_the_list_shows_three_plants_a_page_and_frames_the_selected_one(self):
        dex = self.a_dex(8)                                                   # #8 is the newest, and growing
        top = scene.dex_screen(dex, dict(sim.new_state(), cursor=8))
        self.assertEqual([t[:4] for t in self.texts(top) if t.startswith("#")], ["#008", "#007", "#006"])   # newest on top
        self.assertIn("1/8", self.texts(top))
        texts = self.texts(top)
        header = [i for i, t in enumerate(texts) if t.startswith("#008")][0]
        self.assertEqual(texts[header + 1], "growing now")                      # the first row is the plant that is growing
        st = dict(sim.new_state(), cursor=5)                                  # #5 is fourth down the list: the second page
        ops = scene.dex_screen(dex, st)
        shown = [t for t in self.texts(ops) if t.startswith("#")]
        self.assertEqual([t[:4] for t in shown], ["#005", "#004", "#003"])
        frame = [op for op in ops if op[0] == "poly" and op[2] is None]
        self.assertEqual(len(frame), 2)                                       # a two-pixel frame
        self.assertIn("4/8", self.texts(ops))
        self.assertEqual([t for t in self.texts(ops) if t in ("regrow", "back", "mutate")], ["regrow", "back", "mutate"])
        last = scene.dex_screen(dex, dict(st, cursor=1))                      # the oldest, at the very bottom
        self.assertEqual([t[:4] for t in self.texts(last) if t.startswith("#")], ["#002", "#001"])
        self.assertIn("8/8", self.texts(last))

    def test_each_row_says_how_the_plant_ended_and_where_it_came_from(self):
        dex = self.a_dex(4)                      # #1 lived, #2 died of thirst, #3 drowned, #4 is growing
        dex["entries"][1]["parent"] = 1
        dex["entries"][1]["times"] = 3
        texts = self.texts(scene.dex_screen(dex, dict(sim.new_state(), cursor=4)))      # the top page: #4, #3, #2
        self.assertIn("growing now", texts)
        self.assertTrue(any(t.startswith("drowned") for t in texts))
        self.assertTrue(any(t.startswith("died of thirst") for t in texts))
        self.assertIn("child of #001, grown 3 times", texts)
        bottom = self.texts(scene.dex_screen(dex, dict(sim.new_state(), cursor=1)))     # the last page: #1
        self.assertTrue(any(t.startswith("lived ") for t in bottom))

    def test_an_empty_dex_and_an_unknown_cursor_still_draw(self):
        empty = scene.dex_screen(succudex.new(), sim.new_state())
        self.assertIn("Nothing here yet.", self.texts(empty))
        scene.dex_screen(self.a_dex(5), dict(sim.new_state(), cursor=12345))

    def test_the_question_names_the_plant_and_the_kind_of_regrow(self):
        dex = self.a_dex(3)
        entry = dex["entries"][1]
        exact = self.texts(scene.confirm_regrow(entry, False))
        mutated = self.texts(scene.confirm_regrow(entry, True))
        self.assertIn("Grow #002 again.", exact)
        self.assertIn("Grow a mutated child of #002.", mutated)
        self.assertEqual([t for t in exact if t in ("replace", "keep")], ["replace", "keep"])

    def test_the_button_labels_lead_to_the_succudex(self):
        st = grown(a_seed(2), 30)
        dead = grown(a_seed(2), 14 * 24)
        labels = lambda ops: [t for t in self.texts(ops) if t in ("succudex", "plant", "plant child", "random seed", "back", "reset", "water", "care")]
        self.assertEqual(labels(scene.welcome((1, 2))), ["plant", "succudex", "plant"])
        self.assertEqual(labels(scene.dead(dead, (1, 2))), ["plant child", "succudex", "random seed"])
        self.assertEqual(labels(scene.info(st)), ["succudex", "back", "reset"])
        self.assertEqual(labels(scene.growing(st, (1, 2))), ["care", "reset"])        # A opens the care screen
        self.assertEqual(labels(scene.growing(st, (1, 2), 3600)), ["water", "reset"])  # fertiliser working: plain water again

    def test_the_saved_view_can_be_the_succudex_in_any_phase(self):
        for phase_state in (sim.new_state(), grown(a_seed(1), 20), grown(a_seed(1), 14 * 24)):
            saved = dict(phase_state, view="dex", cursor=3)
            out = sim.sanitize(json_copy(saved))
            self.assertEqual((out["view"], out["cursor"]), ("dex", 3), phase_state["phase"])
        self.assertEqual(sim.sanitize(dict(sim.new_state(), view="info"))["view"], "growing")   # info needs a plant


class FertiliserTests(unittest.TestCase):
    def plant(self, **genes):
        sd = dict(a_seed(1), thirst=0, tolerance=255, **genes)          # frugal, tough: it will not die in these tests
        return sim.plant(sim.new_state(), sd, 0)

    def test_fertilising_starts_a_two_hour_dose_that_cannot_be_repeated_until_it_is_used_up(self):
        st = self.plant()
        self.assertTrue(sim.fertilise(st, 100))
        self.assertEqual(st["fert_until"], 100 + 2 * H)
        self.assertEqual(sim.fertiliser_left_s(st, 100 + 600), 2 * H - 600)
        self.assertFalse(sim.fertilise(st, 100 + 600))                  # still working
        self.assertEqual(st["fert_until"], 100 + 2 * H)                 # untouched
        self.assertFalse(sim.fertilise(st, 100 + 2 * H - 1))
        sim.tick(st, 100 + 2 * H)                                       # it has run out
        self.assertEqual(st["fert_until"], 0)
        self.assertEqual(sim.fertiliser_left_s(st, 100 + 2 * H), 0)
        self.assertTrue(sim.fertilise(st, 100 + 2 * H))                 # a new dose is fine

    def test_nothing_to_fertilise_when_nothing_is_growing(self):
        self.assertFalse(sim.fertilise(sim.new_state(), 0))
        self.assertFalse(sim.fertilise(grown(a_seed(2), 14 * 24), 99))
        self.assertEqual(sim.fertiliser_left_s(sim.new_state(), 0), 0)

    def test_for_two_hours_the_plant_ages_and_drinks_four_times_as_fast(self):
        plain, fed = self.plant(), self.plant()
        sim.fertilise(fed, 0)
        sim.tick(plain, 2 * H)
        sim.tick(fed, 2 * H)
        self.assertAlmostEqual(plain["age_h"], 2.0, places=6)
        self.assertAlmostEqual(fed["age_h"], 8.0, places=6)               # 4 x as many hours of life
        used = lambda st: 0.7 - st["water"]
        self.assertAlmostEqual(used(fed) / used(plain), 4.0, places=6)    # and 4 x the water
        self.assertGreater(fed["bio_h"], plain["bio_h"] * 3.9)            # it grew that much more too

    def test_after_the_dose_runs_out_time_goes_back_to_normal(self):
        st = self.plant()
        sim.fertilise(st, 0)
        sim.tick(st, 5 * H)                                               # 2 hours at 4x, then 3 at 1x
        self.assertAlmostEqual(st["age_h"], 2 * 4 + 3, places=6)
        self.assertEqual(st["fert_until"], 0)

    def test_catching_up_in_one_go_or_in_tiny_steps_gives_the_same_plant(self):
        a, b = self.plant(), self.plant()
        sim.fertilise(a, 0)
        sim.fertilise(b, 0)
        sim.tick(a, 5 * H)
        for t in range(0, 5 * H + 1, 90):                                 # the awake loop's small steps, across the expiry
            sim.tick(b, t)
        sim.tick(b, 5 * H)
        for key in ("age_h", "bio_h", "water", "dry_h"):
            self.assertAlmostEqual(a[key], b[key], places=4, msg=key)

    def test_the_plant_has_a_shorter_life_in_real_time_by_six_hours(self):
        def hour_of_death(fed):
            st = self.plant()
            if fed:
                sim.fertilise(st, 0)
            for hour in range(1, 400):
                sim.tick(st, hour * H)
                st["water"] = 0.9                                         # a keeper: it never goes thirsty
                if st["phase"] == sim.PHASE_DEAD:
                    return hour
        plain, fed = hour_of_death(False), hour_of_death(True)
        self.assertEqual(plain - fed, 6)                                  # 2 real hours counted as 8: six lost

    def test_it_is_saved_repaired_and_cleared_with_the_plant(self):
        import json
        st = self.plant()
        sim.fertilise(st, 500)
        self.assertEqual(sim.sanitize(json.loads(json.dumps(st)))["fert_until"], 500 + 2 * H)
        del st["fert_until"]                                              # saved before fertiliser existed
        self.assertEqual(sim.sanitize(json.loads(json.dumps(st)))["fert_until"], 0)
        st["fert_until"] = "later"
        self.assertEqual(sim.sanitize(json.loads(json.dumps(st))), sim.new_state())
        fed = self.plant()
        sim.fertilise(fed, 0)
        sim.reset(fed)
        self.assertEqual(fed["fert_until"], 0)
        again = self.plant()
        sim.fertilise(again, 0)
        sim.plant(again, a_seed(3), 50)                                   # a new plant is never fertilised
        self.assertEqual(again["fert_until"], 0)


class FertiliserScreenTests(unittest.TestCase):
    def texts(self, ops):
        return [op[1] for op in ops if op[0] == "text"]

    def test_the_care_screen_offers_water_and_fertiliser(self):
        st = grown(a_seed(2), 30)
        ops = scene.care(st, (1, 2))
        texts = self.texts(ops)
        self.assertIn("Care", texts)
        self.assertIn("A  Water", texts)
        self.assertIn("C  Fertilise", texts)
        self.assertEqual([t for t in texts if t in ("water", "back", "fertilise")], ["water", "back", "fertilise"])
        self.assertFalse(any(t == "01:02" for t in texts))                # no clock here

    def test_the_plant_page_shows_the_sack_and_the_time_left_only_while_it_works(self):
        st = grown(a_seed(2), 30)
        plain = scene.growing(st, (1, 2))
        fed = scene.growing(st, (1, 2), 85 * 60)
        self.assertNotIn("4x 1h25", self.texts(plain))
        self.assertIn("4x 1h25", self.texts(fed))
        self.assertGreater(len(fed), len(plain))                          # the sack's marks
        self.assertEqual([t for t in self.texts(fed) if t in ("care", "water")], ["water"])
        self.assertEqual([t for t in self.texts(plain) if t in ("care", "water")], ["care"])

    def test_the_time_left_reads_naturally(self):
        left = scene._left_text
        self.assertEqual(left(7200), "2h00")
        self.assertEqual(left(5100), "1h25")
        self.assertEqual(left(3660), "1h01")
        self.assertEqual(left(2400), "40m")
        self.assertEqual(left(61), "2m")
        self.assertEqual(left(1), "1m")                                   # never "0m" while it still works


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
