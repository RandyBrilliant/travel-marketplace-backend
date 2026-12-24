from django import template
from django.conf import settings

register = template.Library()


@register.simple_tag
def email_logo_url():
    configured = getattr(settings, "EMAIL_LOGO_URL", "") or ""
    if configured:
        return configured
    frontend = getattr(settings, "FRONTEND_URL", "https://dc.goholiday.id").rstrip("/")
    return f"{frontend}/icon-192.png"


@register.simple_tag
def email_support_email():
    return getattr(settings, "SUPPORT_EMAIL", "dcgoholiday@gmail.com")


@register.simple_tag
def email_support_phone():
    return getattr(settings, "SUPPORT_PHONE", "+62811650123")
