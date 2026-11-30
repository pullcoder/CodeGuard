def average(values):
    return sum(values) / len(values)


def safe_average(values):
    if not values:
        return 0.0
    return sum(values) / len(values)


def evaluate(expr):
    return eval(expr)


def evaluate_constant():
    return eval("1 + 1")


def is_adult(age):
    return age > 19
