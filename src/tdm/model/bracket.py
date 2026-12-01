"""Spec 5.1, 5.2 and 5.4: single-elimination bracket recursion and exact hedge ratios. Pure functions, no data access.
- reach_probs: for every player, the probability of winning 0, 1, ..., D matches (D = bracket depth; the last entry is the title probability).
- Node overrides: resolved nodes (known winner) and live matches (a market price replaces the strength model for that pair); byes (None slots) advance the opponent.
- hedge_ratios: exact change of every title probability between the two outcomes of one match (the probabilities are affine in that match's win probability).
"""

# Args: slots (list) player ids in draw order, None = bye; length a power of 2 (>= 2).
# Returns: int, the depth D (number of rounds). Raises ValueError for a bad length or a repeated player.
# Modifies: nothing.
# Goal: validate the bracket once.
def _depth(slots):
    n = len(slots)
    if n < 2 or n & (n - 1):
        raise ValueError(f'bracket size must be a power of 2, got {n}')
    players = [s for s in slots if s is not None]
    if len(players) != len(set(players)):
        raise ValueError('a player appears twice in the bracket')
    return n.bit_length() - 1


# Args: p_win (function) (i, j) -> P(i beats j) from the strength model; live (dict or None) (i, j) -> P(i beats j) for matches with a market price.
# Returns: function (i, j) -> float, the live price if the pair has one (either order), else the strength model.
# Modifies: nothing.
# Goal: the node-status rule: `live` matches use the market mid, `unplayed` ones the model. A pair can meet at only one node, so keying by pair is exact.
def _pair_prob(p_win, live):
    live = live or {}

    def prob(i, j):
        if (i, j) in live:
            return live[(i, j)]
        if (j, i) in live:
            return 1 - live[(j, i)]
        return p_win(i, j)
    return prob


# Args: slots (list) as in _depth; p_win, live as in _pair_prob; winners (dict or None) (level, index) -> player who won that node (level 1 = first-round match, index counted left to right).
# Returns: dict player -> list of D + 1 floats; entry r = P(player wins r matches), entry 0 = 1 for any player in the draw. A bye counts as a win with probability 1.
# Modifies: nothing. Raises ValueError if a resolved winner is not a possible winner of that node.
# Goal: the spec 5.2 recursion W_v(i) = W_L(i) * sum_j W_R(j) p_ij, bottom-up; resolved nodes put probability 1 on the actual winner (eliminated players get 0 above that point).
def reach_probs(slots, p_win, live=None, winners=None):
    depth, winners, prob = _depth(slots), winners or {}, _pair_prob(p_win, live)
    layer = [{s: 1.0} if s is not None else {} for s in slots]
    layers = [layer]
    for level in range(1, depth + 1):
        nxt = []
        for index in range(len(layer) // 2):
            left, right = layer[2 * index], layer[2 * index + 1]
            if (level, index) in winners:
                winner = winners[(level, index)]
                if winner not in left and winner not in right:
                    raise ValueError(f'resolved winner {winner} cannot win node {(level, index)}')
                nxt.append({winner: 1.0})
            elif not left or not right:                                  # a bye: whoever is present advances
                nxt.append(dict(left or right))
            else:
                node = {i: wi * sum(wj * prob(i, j) for j, wj in right.items()) for i, wi in left.items()}
                node.update({j: wj * sum(wi * prob(j, i) for i, wi in left.items()) for j, wj in right.items()})
                nxt.append(node)
        layer = nxt
        layers.append(layer)
    return {s: [layers[level][s_index >> level].get(s, 0.0) for level in range(depth + 1)]
            for s_index, s in enumerate(slots) if s is not None}


# Args: slots, p_win, winners as in reach_probs; live (dict or None) other live prices; a, b (player ids) the two players of the live match.
# Returns: dict player -> float, h_i = P(title_i | a wins now) - P(title_i | b wins now) for every player in the draw.
# Modifies: nothing.
# Goal: spec 5.4 exact hedge ratios, by forcing the match to each outcome (the title probabilities are affine in the match price, so this difference is the exact slope).
def hedge_ratios(slots, p_win, a, b, live=None, winners=None):
    def title(p_a):
        return {i: r[-1] for i, r in reach_probs(slots, p_win, {**(live or {}), (a, b): p_a}, winners).items()}
    a_wins, b_wins = title(1.0), title(0.0)
    return {i: a_wins[i] - b_wins[i] for i in a_wins}
