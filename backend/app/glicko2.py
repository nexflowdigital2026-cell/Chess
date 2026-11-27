"""Glicko-2 (Glickman, 2012) για μία αναμέτρηση: λύτης εναντίον puzzle."""
import math

SCALE = 173.7178
TAU = 0.5


def _g(phi: float) -> float:
    return 1 / math.sqrt(1 + 3 * phi * phi / math.pi ** 2)


def _e(mu: float, mu_j: float, phi_j: float) -> float:
    return 1 / (1 + math.exp(-_g(phi_j) * (mu - mu_j)))


def update(rating: float, rd: float, vol: float, opp_rating: float, opp_rd: float, score: float,
           tau: float = TAU) -> tuple[float, float, float]:
    mu, phi = (rating - 1500) / SCALE, rd / SCALE
    mu_j, phi_j = (opp_rating - 1500) / SCALE, opp_rd / SCALE
    g, e = _g(phi_j), _e(mu, mu_j, phi_j)
    v = 1 / (g * g * e * (1 - e))
    delta = v * g * (score - e)

    a = math.log(vol * vol)

    def f(x: float) -> float:
        ex = math.exp(x)
        return ex * (delta ** 2 - phi ** 2 - v - ex) / (2 * (phi ** 2 + v + ex) ** 2) - (x - a) / tau ** 2

    big_a = a
    if delta ** 2 > phi ** 2 + v:
        big_b = math.log(delta ** 2 - phi ** 2 - v)
    else:
        k = 1
        while f(a - k * tau) < 0:
            k += 1
        big_b = a - k * tau
    fa, fb = f(big_a), f(big_b)
    for _ in range(100):
        if abs(big_b - big_a) <= 1e-6:
            break
        c = big_a + (big_a - big_b) * fa / (fb - fa)
        fc = f(c)
        if fc * fb <= 0:
            big_a, fa = big_b, fb
        else:
            fa /= 2
        big_b, fb = c, fc
    new_vol = math.exp(big_a / 2)
    phi_star = math.sqrt(phi ** 2 + new_vol ** 2)
    new_phi = 1 / math.sqrt(1 / phi_star ** 2 + 1 / v)
    new_mu = mu + new_phi ** 2 * g * (score - e)
    new_rd = max(45.0, min(350.0, new_phi * SCALE))
    return new_mu * SCALE + 1500, new_rd, new_vol
