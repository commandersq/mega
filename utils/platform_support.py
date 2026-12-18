"""Detect platforms implemented by Dkgap adapters and the installed Peyk build."""

from peyk.platform_core.capabilities import CAPABILITY_MATRIX


def supported_platforms():
    """Return platform IDs implemented by the installed Peyk capability matrix."""
    platforms = set(CAPABILITY_MATRIX.platforms)
    try:
        from pysoroush.bot.async_bot import AsyncBot  # noqa: F401
        platforms.add("splus")
    except ImportError:
        pass
    return frozenset(platforms)


def is_platform_supported(platform):
    """Return whether the installed Peyk build can construct this platform Bot."""
    return platform in supported_platforms()


def unsupported_platform_message(platform):
    available = ", ".join(sorted(supported_platforms())) or "none"
    return (
        f"پلتفرم «{platform}» در نصب فعلی Dkgap پشتیبانی نمی‌شود. "
        f"پلتفرم‌های قابل استفاده: {available}."
    )
