def running_sum(values):
    out, total = [], 0
    for v in values[1:]:
        total += v
        out.append(total)
    return out
