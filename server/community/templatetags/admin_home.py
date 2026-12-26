"""後台首頁（LK-345）把 community/admin_home.py 的資料交給範本。"""

from django import template

from community import admin_home

register = template.Library()


@register.simple_tag(takes_context=True)
def admin_decisions(context):
    return admin_home.decisions(context["request"])


@register.simple_tag(takes_context=True)
def admin_dashboard(context):
    return admin_home.dashboard(context["request"])
