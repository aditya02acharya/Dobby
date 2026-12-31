"""What a choice comes to, in three sentences with the values that make it so."""

from decimal import Decimal

from dobby.contract import Importance

from .matter import YES_OR_NO, Criterion, Matter, Option, Value, shown
from .swaying import Move, Shift, Swaying
from .weighing import NOTHING, WEIGHT, Weighed

COUNTS = {
    Importance.NONE: "did not count",
    Importance.LITTLE: "counted a little",
    Importance.SOME: "counted some",
    Importance.MUCH: "counted a lot",
    Importance.MOST: "counted most",
}


LEVEL_WORDS = {
    Importance.NONE: "does not count",
    Importance.LITTLE: "counts a little",
    Importance.SOME: "counts some",
    Importance.MUCH: "counts a lot",
    Importance.MOST: "counts most",
}


def counts(criterion: Criterion, level: Importance) -> str:
    """ "Delivery time counts a lot.", as an answer that can be given with one click."""
    return f"{criterion.name[:1].upper()}{criterion.name[1:]} {LEVEL_WORDS[level]}."


def result(weighed: Weighed, swaying: Swaying) -> str:
    if weighed.matter.of_people:
        return "Who it should be is for a person to decide, so nobody is ranked here."
    winner = weighed.winner
    if winner is not None:
        return f"{winner.name} comes first{', but it is close' if swaying.is_close else ''}."
    if not weighed.standing:
        return "None of them keeps to what you set as a limit."
    one, other = weighed.rivals[:2]
    lead = weighed.lead(one, other)
    if lead.likely <= NOTHING and lead.most > NOTHING:
        return (
            f"Nothing comes first: too little is known to tell {one.name} and {other.name} apart."
        )
    if lead.likely > NOTHING:
        return "Nothing comes first: each of them is behind another one."
    return f"Nothing comes first: {one.name} and {other.name} come out level."


def because(weighed: Weighed) -> str:
    """What the winner gains most from, against the one that comes nearest."""
    if weighed.matter.of_people:
        return ""
    standing = weighed.standing
    if not standing:
        return ""
    if len(standing) == 1:
        return "All the others break a limit."
    one, other = (
        (weighed.winner, weighed.rivals[0]) if weighed.winner else tuple(weighed.rivals[:2])
    )
    apart = weighed.leads(one, other)
    leads = [each.likely for each in apart]
    best, worst = max(leads), min(leads)
    if best <= 0:
        is_known = all(each.most - each.least <= NOTHING for each in apart)
        return "On what counts here they are the same." if worst >= 0 and is_known else ""
    ahead = _against(weighed.matter, leads.index(best), one, other)
    if worst >= 0:
        if weighed.winner is None:
            return f"{one.name} is ahead of {other.name} on {ahead}."
        return f"It is ahead of {other.name} on {ahead}, and behind on nothing that counts."
    at = leads.index(worst)
    behind = _against(weighed.matter, at, other, one)
    if weighed.winner is None:
        return f"{one.name} is ahead on {ahead}, {other.name} on {behind}."
    rest = " with the rest" if sum(each > 0 for each in leads) > 1 else ""
    mine, theirs = (weighed.matter.criteria[each] for each in (leads.index(best), at))
    if not rest and WEIGHT[theirs.importance] > WEIGHT[mine.importance]:
        # "Weighs more" would deny what the person has just set.
        return (
            f"It is ahead of {other.name} on {ahead}. {theirs.name[:1].upper()}{theirs.name[1:]} "
            f"counts more, but {other.name} is ahead there by less "
            f"({_values(weighed.matter, at, other, one)})."
        )
    return (
        f"It is ahead of {other.name} on {ahead}. Here that weighs more{rest} than "
        f"{behind}, where {other.name} is ahead."
    )


def _against(matter: Matter, at: int, one: Option, other: Option) -> str:
    criterion = matter.criteria[at]
    if criterion.unit == YES_OR_NO:
        return criterion.name
    return f"{criterion.name} ({_values(matter, at, one, other)})"


def _values(matter: Matter, at: int, one: Option, other: Option) -> str:
    unit = matter.criteria[at].unit
    return " against ".join(each.values[at].in_words(unit) for each in (one, other))


def would_change(weighed: Weighed, swaying: Swaying) -> str:
    """The likeliest thing only. A second one would hide it."""
    if weighed.matter.of_people or not weighed.standing:
        return ""
    if (winner := weighed.winner) is None:
        settles = next((if_it_counted(each) for each in swaying.shifts if each.winner), "")
        return _open_values(weighed, *weighed.rivals[:2]) or settles
    if swaying.guessed:  # first, because the person can settle it on the spot
        return if_it_counted(swaying.guessed)
    if text := _not_known(weighed, winner):
        return text
    if (moves := swaying.moves) and (moves[0].is_small or not swaying.shifts):
        return _if_it_moved(weighed, winner, moves[0])
    near = next((each for each in swaying.shifts if each.steps == 1), None)
    if near:
        return if_it_counted(near)
    if moves:
        return _if_it_moved(weighed, winner, moves[0])
    if swaying.shifts:
        return if_it_counted(swaying.shifts[0])
    if len(weighed.standing) == 1:
        return ""
    return "No single value or importance changes that, unless it is far from what it is here."


def _not_known(weighed: Weighed, winner: Option) -> str:
    """What is open and could turn the result round: a value of the winner or of a rival."""
    criteria = weighed.matter.criteria
    if unsure := weighed.may_break(winner):
        criterion = criteria[unsure[0]]
        return (
            f"It is not certain that {winner.name} keeps to your limit for {criterion.name} "
            f"({criterion.limit_in_words})."
        )
    if not (rivals := weighed.rivals_that_could):
        return ""
    rival = rivals[0]
    if unknown := _open_values(weighed, winner, rival):
        return f"{unknown.rstrip('.')}, which could put {rival.name} first."
    return f"The ranges overlap. At the ends that are good for it, {rival.name} would come first."


def _open_values(weighed: Weighed, one: Option, other: Option) -> str:
    """Which values of the two nobody knows, where they count."""
    unknown = [
        f"{criterion.name} of {each.name}"
        for at, criterion in enumerate(weighed.matter.criteria)
        if criterion.importance != Importance.NONE
        for each in (one, other)
        if not each.values[at].is_known
    ]
    if not unknown:
        return ""
    verb = "is" if len(unknown) == 1 else "are"
    return f"The {' and the '.join(unknown[:2])} {verb} not known."


def if_it_counted(shift: Shift) -> str:
    then = f"{shift.winner.name} would come first" if shift.winner else "nothing would come first"
    return f"If {shift.criterion.name} {COUNTS[shift.to]}, {then}."


def _if_it_moved(weighed: Weighed, winner: Option, move: Move) -> str:
    unit = move.criterion.unit
    now = move.option.values[weighed.matter.criteria.index(move.criterion)].middle
    moved = f"If the {move.criterion.name} of {move.option.name}"
    moved += " rose above" if move.to > now else " fell below"
    if move.breaks_limit:
        return f"{moved} your limit of {shown(move.to, unit)}, it would be out."
    whose = "it" if move.option == winner else winner.name
    to = shown(_rounded(move.to, apart_from=now), unit)
    return f"{moved} about {to}, {whose} would no longer come first."


def _rounded(value: float, *, apart_from: float) -> float:
    """To three digits, because a threshold is no measurement, or as many as it takes to stay on its
    side of the value as it is now."""
    exact, now = Decimal(repr(value)), Decimal(repr(apart_from))
    for digits in range(2, 15):
        near = round(exact, digits - exact.adjusted())
        if near != now and (near > now) == (exact > now):
            return float(near)
    return value


def recommended_instead(weighed: Weighed) -> str:
    instead, winner = weighed.matter.instead, weighed.winner
    if instead is None or (winner and winner.name == instead.option):
        return ""
    return f"Dobby recommends {instead.option} all the same: {instead.because.rstrip('.')}."


def limit_broken(criterion: Criterion, value: Value) -> str:
    """Why an option is out."""
    if criterion.limit is None or criterion.unit == YES_OR_NO:
        return f"Lacks {criterion.name}, which is a must for you"
    side = "under" if criterion.better == "high" else "over"
    limit = shown(criterion.limit, criterion.unit)
    return f"{value.in_words(criterion.unit)} is {side} your limit of {limit}"
