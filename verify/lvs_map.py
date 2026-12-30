"""DAC4-only, flat circuit comparison. Never execute data from the layout."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import os

HIGH_POLY = 'sky130_fd_pr__res_high_po_1p41'
MODEL_SHA = '125257861ec797b4abc7160c13b6a06f6ebaacbb43e1f32df0fe832c14a4cc77'


def symmetric_model():
    # The qualified TT model has series elements controlled by |V(P,N)|,
    # no internal shunt, and equal end capacitances to B. No other model is
    # covered by this permission. Never exchange B or any MOS terminal.
    model = Path(os.environ['PRISM_PDK_ROOT'], 'sky130A/libs.ref/sky130_fd_pr/spice',
                 HIGH_POLY+'.model.spice')
    return sha256(model.read_bytes()).hexdigest() == MODEL_SHA


def align(devices, reference, fixed, symmetric):
    """Return the actual bijection and exchange count, or None on mismatch."""
    ref = list(reference.elements())
    if len(devices) != len(ref):
        return None

    def incidence(cards):
        index = defaultdict(Counter)
        for pins, model, length, width in cards:
            for i, net in enumerate(pins):
                pos = 0 if symmetric and model == HIGH_POLY and i == 1 else i
                index[net][model, length, width, pos] += 1
        return {net: frozenset(profile.items()) for net, profile in index.items()}

    left, right = incidence(devices), incidence(ref)
    if Counter(left.values()) != Counter(right.values()):
        return None
    if any(k not in left or left[k] != right.get(k) for k in fixed):
        return None

    options = []
    for pins, model, l, w in devices:
        variants = []
        for j, (q, other, length, width) in enumerate(ref):
            if (model, l, w) != (other, length, width):
                continue
            flip = symmetric and model == HIGH_POLY
            for swap in range(1 + int(flip)):
                dest = (q[1], q[0], q[2]) if swap else q
                if all(left[x] == right[y] for x, y in zip(pins, dest, strict=True)):
                    variants.append((j, dest, swap))
        if not variants:
            return None
        options.append(variants)

    def search(rest, used, names, swapped):
        if not rest:
            return names, swapped
        i = min(rest, key=lambda n: (len(options[n]), -sum(p in names for p in devices[n][0]), n))
        for j, target, reverse in options[i]:
            if j in used:
                continue
            updated = names.copy()
            if not all(updated.setdefault(x, y) == y for x, y in zip(devices[i][0], target, strict=True)):
                continue
            if len(updated) != len(set(updated.values())):
                continue
            found = search(rest - {i}, used | {j}, updated, swapped + reverse)
            if found:
                return found
        return None

    return search(set(range(len(devices))), set(), {pin: pin for pin in fixed}, 0)
