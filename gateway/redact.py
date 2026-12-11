import re

_AUTHORIZATION = re.compile(
    r"""(?im)(?P<prefix>["']?authorization["']?\s*[:=]\s*)"""
    r"""(?P<value>"[^"\r\n]*"|'[^'\r\n]*'|[^\r\n]*)"""
)
_BEARER = re.compile(r"(?i)(\bbearer\s+)[^\s,;\"']+")
_SENSITIVE_PAIR = re.compile(
    r"""(?i)(?P<prefix>["']?(?:password|token|secret|api[_-]?key)["']?\s*[:=]\s*)"""
    r"""(?P<value>"[^"\r\n]*"|'[^'\r\n]*'|[^\r\n,;&}]+)"""
)
_HEX = re.compile(r"(?i)(?<![0-9a-f])[0-9a-f]{32,}(?![0-9a-f])")
_BASE64 = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{40,}={0,2}(?![A-Za-z0-9+/_=-])")


def redact(text: str) -> str:
    """Redact credential-shaped values before untrusted logs leave the gateway."""
    def redact_authorization(match: re.Match[str]) -> str:
        value = match.group("value")
        if value.startswith(('"', "'")) and value[-1:] == value[0]:
            return f'{match.group("prefix")}{value[0]}[REDACTED]{value[0]}'
        return f'{match.group("prefix")}[REDACTED]'

    text = _AUTHORIZATION.sub(redact_authorization, text)
    text = _BEARER.sub(r"\1[REDACTED]", text)

    def redact_sensitive_pair(match: re.Match[str]) -> str:
        value = match.group("value")
        if value[0] in {"'", '"'}:
            return f'{match.group("prefix")}{value[0]}[REDACTED]{value[0]}'
        return f'{match.group("prefix")}[REDACTED]'

    text = _SENSITIVE_PAIR.sub(redact_sensitive_pair, text)
    text = _HEX.sub("[REDACTED]", text)
    return _BASE64.sub("[REDACTED]", text)
