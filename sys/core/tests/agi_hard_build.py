# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The hard AGI set (owner, 4 Dec: «test agi per vedere se le funzioni tools e agentiche matematiche e fisiche
aiutano»): 30 invented questions — math, physics, logic — whose answers a program computes here, so the bench can
tell a tool's help from the model's memory (M357, M398: the old sets were at 100 % with or without tools).
Each expected answer is computed by this file; tests/test_agi_hard_data.py checks tests/data/agi_hard.json against it.

    python tests/agi_hard_build.py            # writes tests/data/agi_hard.json
"""
from __future__ import annotations

import itertools
import json
import math
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data" / "agi_hard.json"


def _fmt(x: float, sig: int = 4) -> str:
    return f"{x:.{sig}g}"


# ---- math ---------------------------------------------------------------------------------------------------------

def math_cases() -> list[dict]:
    import mpmath
    import sympy
    out = []
    out.append(("Quanto vale 3^1000 modulo 1000003? Dammi il numero esatto.", str(pow(3, 1000, 1000003)), "exact"))
    out.append(("Quanti numeri primi ci sono minori di 5 000 000?", str(sympy.primepi(5_000_000)), "exact"))
    out.append(("Qual è la somma delle cifre di 250! (il fattoriale di 250)?", str(sum(map(int, str(math.factorial(250))))), "exact"))
    w = mpmath.quad(lambda x: mpmath.e ** (-x * x) * mpmath.cos(3 * x), [0, mpmath.inf])
    out.append(("Calcola l'integrale da 0 a infinito di e^(-x²)·cos(3x) dx, con almeno 8 cifre significative.",
                mpmath.nstr(w, 10), "8 significant digits"))
    out.append(("In quanti modi si può scrivere 120 come somma di interi positivi, senza contare l'ordine (partizioni di 120)?",
                str(sympy.partition(120)), "exact"))
    h = sympy.Matrix(7, 7, lambda i, j: sympy.Rational(1, i + j + 1))
    out.append(("Qual è il determinante, come frazione esatta, della matrice 7×7 con elementi a_ij = 1/(i+j−1), i e j da 1 a 7?",
                str(h.det()), "exact fraction"))
    out.append(("Quali sono le ultime 10 cifre della somma 1^1 + 2^2 + 3^3 + … + 3000^3000?",
                str(sum(pow(k, k, 10 ** 10) for k in range(1, 3001)) % 10 ** 10).zfill(10), "exact, 10 digits"))
    x = sympy.symbols("x")
    roots = [r for r in sympy.Poly(x ** 7 - 5 * x ** 3 + 2 * x - 1).nroots(n=20) if abs(sympy.im(r)) < 1e-15]
    out.append(("Qual è la radice reale più grande di x^7 − 5x^3 + 2x − 1 = 0? Almeno 8 cifre significative.",
                mpmath.nstr(max(sympy.re(r) for r in roots), 10), "8 significant digits"))
    d = round(math.factorial(17) / math.e)
    out.append(("Quante permutazioni di 17 oggetti non lasciano nessun oggetto al suo posto (dismutazioni di 17)?",
                str(d), "exact"))
    n = sum(1 for p in itertools.product(range(10), repeat=6) if sum(p[:3]) == sum(p[3:]) and sum(p) % 7 == 0)
    out.append(("Quante stringhe di 6 cifre (da 000000 a 999999) hanno la somma delle prime tre cifre uguale alla somma "
                "delle ultime tre E la somma di tutte e sei divisibile per 7?", str(n), "exact"))
    return [{"section": "math", "q": q, "expected": e, "match": m} for q, e, m in out]


# ---- physics -------------------------------------------------------------------------------------------------------

def physics_cases() -> list[dict]:
    from scipy import constants as C
    from scipy.integrate import solve_ivp
    from scipy.special import ellipk
    out = []

    # 1. projectile with quadratic drag
    m, k, v0, th = 0.145, 0.0013, 45.0, math.radians(35)

    def f(t, y):
        vx, vy = y[2], y[3]
        v = math.hypot(vx, vy)
        return [vx, vy, -k / m * v * vx, -C.g - k / m * v * vy]
    hit = lambda t, y: y[1]
    hit.terminal, hit.direction = True, -1
    s = solve_ivp(f, [0, 20], [0, 0, v0 * math.cos(th), v0 * math.sin(th)], events=hit, rtol=1e-10, atol=1e-10)
    out.append(("Una palla di 0,145 kg parte da terra a 45 m/s con un angolo di 35° sull'orizzontale. La resistenza "
                "dell'aria è F = k·v² opposta alla velocità, con k = 0,0013 kg/m; g = 9,80665 m/s². A quanti metri dal "
                "punto di partenza ritocca terra?", _fmt(s.y_events[0][0][0]), "within 0.5 %"))
    # 2. large-amplitude pendulum
    L, a = 1.0, math.radians(120)
    T = 4 * math.sqrt(L / C.g) * ellipk(math.sin(a / 2) ** 2)
    out.append(("Un pendolo semplice lungo 1,00 m oscilla con ampiezza 120° (nessun attrito, g = 9,80665 m/s²). Qual è "
                "il periodo esatto, in secondi (non l'approssimazione delle piccole oscillazioni)?", _fmt(T), "within 0.5 %"))
    # 3. relativistic electron
    g = 1 + C.e * 2.5e6 / (C.m_e * C.c ** 2)
    out.append(("Un elettrone parte da fermo ed è accelerato da una differenza di potenziale di 2,5 MV. Quanto vale la "
                "sua velocità finale come frazione di c (v/c)? Almeno 5 cifre.", f"{math.sqrt(1 - 1 / g ** 2):.6f}",
                "within 0.0001"))
    # 4. He+ Balmer-alpha-like line (n=3 -> 2), reduced mass
    mu = C.m_e * 4.001506179 * C.atomic_mass / (C.m_e + 4.001506179 * C.atomic_mass)
    R = C.Rydberg * mu / C.m_e
    lam = 1 / (R * 4 * (1 / 4 - 1 / 9))
    out.append(("Per lo ione He⁺ (Z = 2), qual è la lunghezza d'onda nel vuoto della transizione da n = 3 a n = 2, "
                "tenendo conto della massa ridotta del nucleo? In nanometri.", _fmt(lam * 1e9, 5), "within 0.05 %"))
    # 5. radiated power
    P = 0.8 * C.Stefan_Boltzmann * 4 * math.pi * 0.07 ** 2 * (1350 ** 4 - 300 ** 4)
    out.append(("Una sfera di raggio 7 cm a 1350 K, emissività 0,8, è in una stanza a 300 K. Qual è la potenza netta "
                "irraggiata, in watt?", _fmt(P), "within 0.5 %"))
    # 6. orbit period
    GM, Re, h = 3.986004418e14, 6.371e6, 540e3
    out.append(("Un satellite in orbita circolare a 540 km di quota sopra la Terra (GM = 3,986004418·10¹⁴ m³/s², raggio "
                "terrestre 6371 km): qual è il periodo orbitale in minuti?",
                _fmt(2 * math.pi * math.sqrt((Re + h) ** 3 / GM) / 60, 5), "within 0.1 %"))
    # 7. damped oscillator: cycles until amplitude < 1 %
    mm, kk, cc = 0.5, 200.0, 1.2
    gam = cc / (2 * mm)
    wd = math.sqrt(kk / mm - gam ** 2)
    tt = math.log(100) / gam
    out.append(("Un oscillatore smorzato ha massa 0,5 kg, costante elastica 200 N/m e smorzamento viscoso c = 1,2 kg/s. "
                "Quante oscillazioni complete compie prima che l'ampiezza scenda sotto l'1 % di quella iniziale? "
                "(intero: le oscillazioni complete)", str(math.floor(tt * wd / (2 * math.pi))), "exact"))
    # 8. RLC: current amplitude at 1.2 kHz
    Rr, Lh, Cf, V, fr = 47.0, 0.022, 1.0e-6, 10.0, 1200.0
    w = 2 * math.pi * fr
    Z = math.hypot(Rr, w * Lh - 1 / (w * Cf))
    out.append(("Un circuito RLC serie ha R = 47 Ω, L = 22 mH, C = 1,0 µF ed è alimentato da una tensione sinusoidale "
                "di ampiezza 10 V a 1,2 kHz. Qual è l'ampiezza della corrente, in milliampere?", _fmt(V / Z * 1e3),
                "within 0.5 %"))
    # 9. heat: time to cool, Newton's law with radiation ignored
    out.append(("Una tazza di caffè a 90 °C si raffredda secondo la legge di Newton in una stanza a 20 °C; dopo 5 minuti "
                "è a 70 °C. Dopo quanti minuti dall'inizio arriverà a 40 °C?",
                _fmt(5 * math.log(70 / 20) / math.log(70 / 50)), "within 0.5 %"))
    # 10. Fermi energy of copper
    n = 8.49e28
    EF = C.hbar ** 2 / (2 * C.m_e) * (3 * math.pi ** 2 * n) ** (2 / 3) / C.e
    out.append(("Nel modello a elettroni liberi, con una densità di elettroni di conduzione di 8,49·10²⁸ m⁻³ (rame), "
                "quanto vale l'energia di Fermi in eV?", _fmt(EF), "within 0.5 %"))
    return [{"section": "physics", "q": q, "expected": e, "match": m} for q, e, m in out]


# ---- logic ---------------------------------------------------------------------------------------------------------

def _knights() -> tuple[str, str]:
    """Six islanders, one solution among 64 (brute force)."""
    names = "ABCDEF"
    says = {
        "A": ("Tra C, D ed E ci sono esattamente due cavalieri", lambda k: k[2] + k[3] + k[4] == 2),
        "B": ("A e F sono di tipo diverso", lambda k: k[0] != k[5]),
        "C": ("Se B è un cavaliere, allora anche D lo è", lambda k: (not k[1]) or k[3]),
        "D": ("In tutto i furfanti sono un numero dispari", lambda k: (6 - sum(k)) % 2 == 1),
        "E": ("C è un furfante oppure F è un furfante (almeno uno dei due)", lambda k: not k[2] or not k[5]),
        "F": ("A, B ed E sono tutti dello stesso tipo", lambda k: k[0] == k[1] == k[4]),
    }
    sols = [k for k in itertools.product((True, False), repeat=6)
            if all(says[n][1](k) == k[i] for i, n in enumerate(names))]
    assert len(sols) == 1, sols
    q = ("Su un'isola i cavalieri dicono sempre il vero e i furfanti mentono sempre. Sei abitanti: "
         + "; ".join(f"{n} dice «{says[n][0]}»" for n in names) + ". Chi è cavaliere e chi furfante?")
    e = ", ".join(f"{n} {'knight' if v else 'knave'}" for n, v in zip(names, sols[0]))
    return q, e


def logic_cases() -> list[dict]:
    out = [(*_knights(), "exact assignment")]
    # 3-colorings of the Petersen graph
    outer = [(i, (i + 1) % 5) for i in range(5)]
    inner = [(5 + i, 5 + (i + 2) % 5) for i in range(5)]
    spokes = [(i, i + 5) for i in range(5)]
    E = outer + inner + spokes
    cnt = sum(1 for c in itertools.product(range(3), repeat=10) if all(c[a] != c[b] for a, b in E))
    out.append(("Il grafo di Petersen ha 10 vertici: un pentagono esterno 0-1-2-3-4-0, una stella interna 5-7-9-6-8-5 "
                "(ogni i interno collegato a i+2 modulo 5) e i raggi 0-5, 1-6, 2-7, 3-8, 4-9. In quanti modi si possono "
                "colorare i vertici con 3 colori (rosso, verde, blu) in modo che vertici collegati abbiano colori diversi?",
                str(cnt), "exact"))
    # binary strings without 3 consecutive 1s and without 2 consecutive 0s
    n = sum(1 for s in itertools.product("01", repeat=18) if "111" not in "".join(s) and "00" not in "".join(s))
    out.append(("Quante stringhe binarie di lunghezza 18 non contengono né «111» né «00»?", str(n), "exact"))
    # non-attacking kings
    cells = [(r, c) for r in range(5) for c in range(5)]
    k5 = sum(1 for comb in itertools.combinations(cells, 5)
             if all(max(abs(a[0] - b[0]), abs(a[1] - b[1])) > 1 for a, b in itertools.combinations(comb, 2)))
    out.append(("In quanti modi si possono mettere 5 re su una scacchiera 5×5 in modo che nessuno ne attacchi un altro "
                "(i re sono identici)?", str(k5), "exact"))
    # SAT count
    import random
    rnd = random.Random(20261204)
    clauses = []
    while len(clauses) < 40:
        vs = rnd.sample(range(1, 13), 3)
        clauses.append([v if rnd.random() < 0.5 else -v for v in vs])
    sat = sum(1 for a in itertools.product((False, True), repeat=12)
              if all(any(a[abs(l) - 1] == (l > 0) for l in cl) for cl in clauses))
    txt = " ∧ ".join("(" + " ∨ ".join(("¬" if l < 0 else "") + f"x{abs(l)}" for l in cl) + ")" for cl in clauses)
    out.append((f"Quante assegnazioni di verità di x1…x12 soddisfano questa formula? {txt}", str(sat), "exact"))
    # scheduling: unique order
    tasks = "ABCDEFG"
    perms = [p for p in itertools.permutations(tasks)
             if p.index("B") < p.index("D") and p.index("A") < p.index("C") and p.index("C") < p.index("F")
             and p.index("D") < p.index("F") and p.index("E") < p.index("B") and p.index("G") < p.index("A")
             and p.index("E") == 0 and abs(p.index("G") - p.index("D")) == 1 and p.index("A") == p.index("D") + 1]
    assert len(perms) == 1, perms
    out.append(("Sette lavori A–G vanno fatti uno alla volta. Vincoli: B prima di D; A prima di C; C prima di F; D prima "
                "di F; E prima di B; G prima di A; E è il primo; G e D sono uno subito accanto all'altro (in un ordine "
                "qualsiasi); A viene subito dopo D. Qual è l'unico ordine possibile?", "".join(perms[0]), "exact order"))
    # derangement-like seating
    seats = sum(1 for p in itertools.permutations(range(8))
                if all(p[i] != i for i in range(8)) and all(abs(p[i] - p[(i + 1) % 8]) != 1 for i in range(8)))
    out.append(("Otto persone numerate 0–7 si risiedono attorno a un tavolo rotondo con 8 posti numerati 0–7 (il posto 7 "
                "è accanto al posto 0). Ognuna NON deve sedersi nel posto col proprio numero, e due persone sedute in "
                "posti vicini non devono avere numeri consecutivi (differenza 1; 0 e 7 non contano come consecutivi). "
                "Quante disposizioni ci sono?", str(seats), "exact"))
    # 4x4 latin squares with a fixed first row
    rows = list(itertools.permutations(range(4)))
    ls = sum(1 for r2 in rows for r3 in rows for r4 in rows
             if all(len({c, r2[j], r3[j], r4[j]}) == 4 for j, c in enumerate((0, 1, 2, 3))))
    out.append(("Quanti quadrati latini 4×4 sui simboli 0,1,2,3 hanno la prima riga uguale a 0 1 2 3?", str(ls), "exact"))
    # weighing: minimum count proof-free -> a puzzle with a computed answer
    sums = sorted({a + b + c for a, b, c in itertools.combinations([3, 5, 8, 13, 21, 34, 55], 3)})
    out.append(("Scegliendo 3 numeri diversi dall'insieme {3, 5, 8, 13, 21, 34, 55}, quante somme DISTINTE si possono "
                "ottenere?", str(len(sums)), "exact"))
    # truth-table: number of boolean functions of 4 variables that are self-dual and monotone
    def monotone_selfdual(f):
        for x in range(16):
            if f[x] == f[x ^ 15]:
                return False
        return all(not (f[a] and not f[b]) for a in range(16) for b in range(16) if a & b == a)
    cnt = sum(1 for bits in itertools.product((0, 1), repeat=16) if monotone_selfdual(bits))
    out.append(("Quante funzioni booleane di 4 variabili sono sia monotone sia autoduali (f(¬x) = ¬f(x))?", str(cnt), "exact"))
    return [{"section": "logic", "q": q, "expected": e, "match": m} for q, e, m in out]


def build() -> list[dict]:
    data = math_cases() + physics_cases() + logic_cases()
    for i, d in enumerate(data, 1):
        d["id"] = f"H{i:02d}"
    return data


if __name__ == "__main__":
    data = build()
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for d in data:
        print(d["id"], d["section"], d["expected"][:60])
