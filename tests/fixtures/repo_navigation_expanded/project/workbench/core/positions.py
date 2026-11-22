from fractions import Fraction

def anchor_point(record):
    """Source anchors have an integer at tick and a two-integer pos list/tuple."""
    return record['at'], record['pos'][0], record['pos'][1]

def position_row(tick, x_numerator, y_numerator, denominator):
    """Expose reduced exact rationals as strings; integral coordinates have no '/1'."""
    return {'at': tick, 'x': str(Fraction(x_numerator, denominator)),
            'y': str(Fraction(y_numerator, denominator))}
