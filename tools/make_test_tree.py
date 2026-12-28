#!/usr/bin/env python3
"""Generate seed/sample.ged — the one tree every render check runs against.

WHY ONE TREE. Until 2026-08-24 the render harnesses ran against a 10-person
sample that happened to be lying around, and it kept failing to contain the
condition under test: no couple where exactly one partner had a photograph (so
the join-dot defect was invisible), and no child within 14px of its join dot
(so the straight-connector rule was never exercised). A fixture that cannot
express the bug turns a green run into a green light nobody should trust.

So this one is built to a shape, and the shape is written down: four
generations, spouses where a spouse changes the layout, two divorces, and
sibling groups of one, two, three and six so that every descent case appears.

  layer 1  the root, alone — six children of ONE recorded parent, which is the
           single-parent descent rule that half a hand-transcribed tree needs
  layer 2  child1+spouse, child2+spouse, child3, child4+spouse, child5,
           child6+spouse — married and unmarried siblings side by side
  layer 3  nine children; two of them (child2.2, child6.3) carry a spouse AND
           a divorced spouse, which is the three-card unit with the hub in the
           middle and the ex on the left
  layer 4  thirteen children, three with spouses; child2.2 has three, which is
           the odd-numbered sibling group whose middle child lands a few pixels
           off its parents' join dot

NAMES AND DATES ARE INVENTED AND DETERMINISTIC. Invented because no real
person's data ships in this repository; deterministic because a fixture that
changes between runs makes every screenshot diff meaningless. The seed is
fixed, so re-running this produces the identical file.

    python3 tools/make_test_tree.py seed/sample.ged
"""
import random
import sys

SEED = 20260824

# Two pools that do not overlap, so a spouse never shares a given name with a
# blood relative — which would make a screenshot ambiguous about who is who.
BLOOD_M = ["Аракел", "Бабкен", "Ваган", "Гурген", "Драстамат", "Езник", "Зорайр",
           "Икар", "Корюн", "Левон", "Мхитар", "Ншан", "Оганес", "Партев"]
BLOOD_F = ["Ануш", "Բյուրակն", "Вардуи", "Гаяне", "Դշխուհի", "Егине", "Զվարթ",
           "Իննա", "Կարինե", "Լուսինե", "Մանե", "Նվարդ", "Օվսաննա"]
SPOUSE_M = ["Тигран", "Сурен", "Рафаэл", "Погос", "Овик", "Норайр", "Микаэл",
            "Ласло", "Карен", "Йован", "Ишхан", "Завен"]
SPOUSE_F = ["Сирануш", "Рипсиме", "Прапион", "Ольга", "Наира", "Мариам",
            "Лилит", "Кнарик", "Изабелла", "Жанна", "Ерануи", "Диана"]
SURNAMES = ["Аревшатян", "Багратуни", "Варданян", "Гнуни", "Դիմաքսյան",
            "Ерзнкян", "Зурабян", "Ինճիկյան", "Կամսարական"]


class Gen:
    def __init__(self):
        self.rng = random.Random(SEED)
        self.people = []          # (xref, given, surname, sex, birth, death)
        self.fams = []            # (xref, husb, wife, [children], divorced)
        self.n = 0
        self.pools = {("blood", "M"): list(BLOOD_M), ("blood", "F"): list(BLOOD_F),
                      ("in", "M"): list(SPOUSE_M), ("in", "F"): list(SPOUSE_F)}
        for v in self.pools.values():
            self.rng.shuffle(v)
        self.surnames = list(SURNAMES)
        self.rng.shuffle(self.surnames)

    def name(self, kind, sex):
        pool = self.pools[(kind, sex)]
        if not pool:                     # deterministic recycling with a suffix
            pool.extend(BLOOD_M if (kind, sex) == ("blood", "M") else
                        BLOOD_F if (kind, sex) == ("blood", "F") else
                        SPOUSE_M if sex == "M" else SPOUSE_F)
        return pool.pop()

    def person(self, kind, sex, gen):
        """A birth year per generation, spread so the layout is not a grid of
        identical strings — 30 years a generation, jittered by up to 8."""
        self.n += 1
        x = f"I{self.n:04d}"
        base = 1900 + (gen - 1) * 30
        birth = base + self.rng.randint(0, 8)
        # The first two generations are dead, the rest living: a mix of open and
        # closed lifespans is what the timeline bars are drawn from.
        death = birth + self.rng.randint(58, 88) if gen <= 2 else None
        sn = self.surnames[self.rng.randrange(len(self.surnames))]
        self.people.append((x, self.name(kind, sex), sn, sex, birth, death))
        return x

    def family(self, a, b, children, divorced=False):
        x = f"F{len(self.fams) + 1:04d}"
        self.fams.append((x, a, b, list(children), divorced))
        return x

    def ged(self):
        out = ["0 HEAD", "1 SOUR HMTREE_TESTTREE", "2 VERS 2",
               "2 NAME Invented people — the canonical render fixture",
               "1 GEDC", "2 VERS 5.5.1", "2 FORM LINEAGE-LINKED", "1 CHAR UTF-8"]
        fam_of_child, fam_of_spouse = {}, {}
        for fx, a, b, kids, _ in self.fams:
            for k in kids:
                fam_of_child[k] = fx
            for s in (a, b):
                if s:
                    fam_of_spouse.setdefault(s, []).append(fx)
        for x, given, sn, sex, birth, death in self.people:
            out += [f"0 @{x}@ INDI", f"1 NAME {given} /{sn}/", "2 TYPE birth",
                    f"2 GIVN {given}", f"2 SURN {sn}", f"1 SEX {sex}",
                    "1 BIRT", f"2 DATE {birth}"]
            if death:
                out += ["1 DEAT", f"2 DATE {death}"]
            for fx in fam_of_spouse.get(x, []):
                out.append(f"1 FAMS @{fx}@")
            if x in fam_of_child:
                out.append(f"1 FAMC @{fam_of_child[x]}@")
        for fx, a, b, kids, divorced in self.fams:
            out.append(f"0 @{fx}@ FAM")
            if a:
                out.append(f"1 HUSB @{a}@")
            if b:
                out.append(f"1 WIFE @{b}@")
            for k in kids:
                out.append(f"1 CHIL @{k}@")
            if divorced:
                # A divorce is a fact about the marriage. hmtree reads it and
                # puts the ex-spouse on the LEFT of the person they married.
                out += ["1 DIV Y"]
        out += ["0 TRLR"]
        return "\n".join(out) + "\n"


def build():
    g = Gen()
    # --- layer 1: one person, no spouse -------------------------------------
    root = g.person("blood", "M", 1)

    # --- layer 2: six children, four of them married ------------------------
    l2 = [g.person("blood", "M" if i % 2 else "F", 2) for i in range(6)]
    g.family(root, None, l2)          # ONE recorded parent, on purpose
    l2_spouse = {}
    for i in (0, 1, 3, 5):            # child1, child2, child4, child6
        l2_spouse[i] = g.person("in", "F" if i % 2 else "M", 2)

    # --- layer 3 -------------------------------------------------------------
    # (parent index in l2, how many children)
    plan3 = {0: 2, 1: 2, 2: 1, 3: 1, 5: 3}
    l3, l3_parent = {}, {}
    for pi, count in plan3.items():
        kids = [g.person("blood", "F" if k % 2 else "M", 3) for k in range(count)]
        g.family(l2[pi], l2_spouse.get(pi), kids)
        for k, kid in enumerate(kids):
            l3[(pi, k)] = kid
            l3_parent[kid] = pi
    # every layer-3 person marries, except child4.1 — and two of them carry a
    # divorced spouse as well, which is the three-card unit
    l3_spouse, l3_ex = {}, {}
    for key, pid in l3.items():
        if key == (3, 0):             # child4.1: no spouse
            continue
        sex = "F" if key[1] % 2 == 0 else "M"
        l3_spouse[key] = g.person("in", sex, 3)
        if key in ((1, 1), (5, 2)):   # child2.2 and child6.3
            l3_ex[key] = g.person("in", sex, 3)

    # --- layer 4 -------------------------------------------------------------
    # key in l3 -> how many children. child2.2 gets THREE, which is the
    # odd-numbered sibling group the middle-connector rule needs.
    plan4 = {(0, 0): 2, (0, 1): 1, (1, 0): 1, (1, 1): 3,
             (2, 0): 1, (3, 0): 1, (5, 0): 1, (5, 1): 2, (5, 2): 1}
    l4 = {}
    for key, count in plan4.items():
        kids = [g.person("blood", "M" if k % 2 else "F", 4) for k in range(count)]
        g.family(l3[key], l3_spouse.get(key), kids)
        for k, kid in enumerate(kids):
            l4[(key, k)] = kid
    # three of them marry. The spouse takes the opposite sex to the person they
    # marry, so a screenshot never shows a couple the eye has to think about —
    # the fixture is here to make layout defects obvious, not to be interesting.
    for key in (((0, 1), 0), ((2, 0), 0), ((5, 1), 1)):
        who = l4[key]
        sex = next(p[3] for p in g.people if p[0] == who)
        g.family(who, g.person("in", "F" if sex == "M" else "M", 4), [])

    # the divorced marriages, recorded as their own family so the flag has
    # somewhere to live
    for key, ex in l3_ex.items():
        g.family(l3[key], ex, [], divorced=True)
    return g


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "seed/sample.ged"
    g = build()
    open(out, "w", encoding="utf-8").write(g.ged())
    print(f"  {len(g.people)} people, {len(g.fams)} families -> {out}")
