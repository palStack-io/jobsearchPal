"""Dates without leading zeros on every system.

`%-d`, `%-m` and `%-I` work in glibc and macOS strftime but raise ValueError on Windows, so the code and the templates
write `nopad(d, "%b %-d")` instead of `d.strftime("%b %-d")`."""
import re

_NOPAD = {"d": lambda d: d.day, "m": lambda d: d.month, "I": lambda d: (d.hour % 12) or 12,
          "H": lambda d: d.hour, "M": lambda d: d.minute, "j": lambda d: d.timetuple().tm_yday}


def nopad(d, fmt: str) -> str:
    """d.strftime(fmt), where %-d, %-m, %-I, %-H, %-M and %-j give the number with no leading zero."""
    def one(m):
        if m.group(0) == "%%":
            return "%%"
        return str(_NOPAD[m.group(1)](d))
    return d.strftime(re.sub(r"%%|%-([dmIHMj])", one, fmt))
