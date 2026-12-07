from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter(name="inr")
def format_inr(value) -> str:
    """Format a number using Indian digit grouping with the rupee symbol."""
    if value is None or value == "":
        return ""
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return str(value)

    sign = "-" if amount < 0 else ""
    amount = abs(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    int_part, dec_part = f"{amount:.2f}".split(".")

    if len(int_part) > 3:
        last_three = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        grouped = f"{','.join(reversed(groups))},{last_three}"
    else:
        grouped = int_part

    return f"{sign}\u20b9{grouped}.{dec_part}"


@register.filter(name="accessible_field")
def accessible_field(bound_field):
    """Render a BoundField with aria-describedby and aria-invalid wired automatically."""
    described_by = []
    if bound_field.help_text:
        described_by.append(f"{bound_field.id_for_label}-help")
    if bound_field.errors:
        described_by.append(f"{bound_field.id_for_label}-error")
    attrs = {}
    if described_by:
        attrs["aria-describedby"] = " ".join(described_by)
    if bound_field.errors:
        attrs["aria-invalid"] = "true"
    return bound_field.as_widget(attrs=attrs) if attrs else bound_field.as_widget()
