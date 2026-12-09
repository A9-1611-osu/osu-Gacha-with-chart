from django import template

from ..gacha import RARITY_COLORS
from ..models import RARITY_NAMES

register = template.Library()


@register.filter
def rarity_name(value):
    return RARITY_NAMES.get(value, "N")


@register.filter
def rarity_color(value):
    return RARITY_COLORS.get(value, "#9a9ba6")
