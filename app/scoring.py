def size_multiplier(entrants: int) -> float:
    if entrants <= 15: return 0.85
    if entrants <= 31: return 1.00
    if entrants <= 63: return 1.15
    if entrants <= 99: return 1.30
    return 1.45

def base_points(place: int) -> int:
    if place == 1: return 100
    if place == 2: return 70
    if place == 3: return 55
    if place == 4: return 45
    if place == 5: return 35
    if place == 7: return 25
    if place == 9: return 15
    if place == 13: return 10
    return 0

def award_depth(entrants: int, place: int) -> bool:
    # NEW RULE: if < 10 entrants, everyone gets points
    if entrants < 10:
        return place <= entrants

    if entrants <= 15: return place <= 4
    if entrants <= 31: return place <= 8
    if entrants <= 63: return place <= 12
    return place <= 16

def small_bracket_base(entrants: int, place: int) -> float:
    """
    For entrants < 10: linearly scale base points from 100 (1st) down to 20 (last).
    """
    if entrants <= 1:
        return 0.0
    top = 100.0
    bottom = 20.0
    t = (entrants - place) / (entrants - 1)  # 1st => 1.0, last => 0.0
    return bottom + (top - bottom) * t

def score_points(entrants: int, place: int) -> int:
    if not award_depth(entrants, place):
        return 0

    mult = size_multiplier(entrants)

    if entrants < 10:
        return round(small_bracket_base(entrants, place) * mult)

    bp = base_points(place)
    if bp == 0:
        return 0
    return round(bp * mult)
