"""The parts of the WHATWG URL standard that upstream gets from ``new URL()``.

``urllib.parse`` follows RFC 3986 instead. It differs from browsers in percent-encoding, host
normalization, backslashes and relative special URLs.
"""

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl

import idna

_DEFAULT_PORTS = {"http": "80", "https": "443", "ws": "80", "wss": "443", "ftp": "21", "file": ""}
_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):")
_C0_AND_SPACE = "".join(map(chr, range(0x21)))
_FRAGMENT = ' "<>`'
_QUERY = ' "#<>'
_SPECIAL_QUERY = _QUERY + "'"
# The standard also encodes "^" in paths. Node 22 and current browsers don't.
_PATH = _QUERY + "?`{}"
_USERINFO = _PATH + "/:;=@[\\]^|"
_FORBIDDEN_HOST = re.compile(r"[\x00\t\n\r #/:<>?@\[\\\]^|]")
_FORBIDDEN_DOMAIN = re.compile(r"[\x00-\x20#/:<>?@\[\\\]^|%\x7f]")


class InvalidURL(ValueError):
    """``new URL()`` throws a ``TypeError`` for this input."""


def _encode(text: str, unsafe: str) -> str:
    if text.isascii() and text.isprintable() and not any(c in text for c in unsafe):
        return text
    out = []
    for char in text:
        if "\x20" <= char <= "\x7e" and char not in unsafe:
            out.append(char)
        else:
            out.extend(f"%{byte:02X}" for byte in char.encode("utf-8", "replace"))
    return "".join(out)


def _percent_decode(text: str) -> str:
    raw = re.sub(rb"%([0-9A-Fa-f]{2})", lambda m: bytes([int(m[1], 16)]), text.encode("utf-8", "replace"))
    return raw.decode("utf-8", "replace")


def _ipv4(host: str) -> str | None:
    """The dotted form if the host ends in a number, else ``None``."""
    parts = host.removesuffix(".").split(".")
    if not re.fullmatch(r"[0-9]+|0[xX][0-9A-Fa-f]*", parts[-1]):
        return None
    if len(parts) > 4:
        raise InvalidURL(host)
    numbers = []
    for part in parts:
        try:
            if part[:2].lower() == "0x":
                numbers.append(int(part[2:] or "0", 16))
            elif len(part) > 1 and part[0] == "0":
                numbers.append(int(part, 8))
            elif part.isascii() and part.isdigit():
                numbers.append(int(part))
            else:
                raise InvalidURL(host)
        except ValueError:
            raise InvalidURL(host) from None
    if any(n > 255 for n in numbers[:-1]) or numbers[-1] >= 256 ** (5 - len(numbers)):
        raise InvalidURL(host)
    value = numbers[-1] + sum(n * 256 ** (3 - i) for i, n in enumerate(numbers[:-1]))
    return str(ipaddress.IPv4Address(value))


def _parse_host(host: str, special: bool) -> str:
    if host.startswith("["):
        try:
            address = ipaddress.IPv6Address(host[1:-1] if host.endswith("]") else "")
        except ValueError:
            raise InvalidURL(host) from None
        if address.ipv4_mapped:
            value = int(address.ipv4_mapped)
            return f"[::ffff:{value >> 16:x}:{value & 0xFFFF:x}]"
        return f"[{address}]"
    if not special:
        if _FORBIDDEN_HOST.search(host):
            raise InvalidURL(host)
        return _encode(host, "")
    host = _percent_decode(host)
    if not host:
        raise InvalidURL("empty host")
    if host.isascii() and "xn--" not in host.lower():
        host = host.lower()
    else:
        try:
            host = idna.uts46_remap(host, std3_rules=False, transitional=False)
            host = ".".join(_to_ascii(label) for label in host.split("."))
        except UnicodeError:  # includes idna.IDNAError
            raise InvalidURL(host) from None
    if not host or _FORBIDDEN_DOMAIN.search(host):
        raise InvalidURL(host)
    return _ipv4(host) or host


def _to_ascii(label: str) -> str:
    # Browsers accept labels that strict IDNA 2008 rejects, such as emoji.
    if label.isascii():
        return label
    if label.startswith("xn--"):
        raise InvalidURL(label)
    return "xn--" + label.encode("punycode").decode("ascii")


@dataclass(frozen=True, slots=True)
class URL:
    scheme: str
    username: str = ""
    password: str = ""
    hostname: str | None = None
    port: str = ""
    # The path of a URL such as mailto:a@b.c is opaque: a single string, not a list of segments.
    path: tuple[str, ...] | str = ()
    query: str | None = None
    fragment: str | None = None

    @property
    def is_special(self) -> bool:
        return self.scheme in _DEFAULT_PORTS

    @property
    def pathname(self) -> str:
        return self.path if isinstance(self.path, str) else "".join("/" + p for p in self.path)

    @property
    def host(self) -> str:
        return (self.hostname or "") + (f":{self.port}" if self.port else "")

    @property
    def origin(self) -> str:
        if self.scheme == "file" or not self.is_special:
            return "null"
        return f"{self.scheme}://{self.host}"

    @property
    def search(self) -> str:
        return f"?{self.query}" if self.query else ""

    def search_param(self, name: str) -> str | None:
        """``url.searchParams.get(name)``."""
        pairs = parse_qsl(self.query or "", keep_blank_values=True, errors="replace")
        return next((value for key, value in pairs if key == name), None)

    @property
    def href(self) -> str:
        out = self.scheme + ":"
        if self.hostname is not None:
            out += "//"
            if self.username or self.password:
                out += self.username + (f":{self.password}" if self.password else "") + "@"
            out += self.host
        elif not isinstance(self.path, str) and len(self.path) > 1 and self.path[0] == "":
            out += "/."
        out += self.pathname
        if self.query is not None:
            out += "?" + self.query
        if self.fragment is not None:
            out += "#" + self.fragment
        return out

    __str__ = href.fget  # type: ignore[assignment]


def _parse_path(text: str, base: tuple[str, ...], scheme: str) -> tuple[str, ...]:
    """Resolve ``text`` against the directory segments in ``base``."""
    special = scheme in _DEFAULT_PORTS
    segments = list(base)
    parts = re.split(r"[/\\]" if special else "/", text)
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        dots = re.sub(r"%2e", ".", part, flags=re.I)
        if dots == "..":
            is_drive = scheme == "file" and len(segments) == 1 and re.fullmatch(r"[A-Za-z]:", segments[0])
            if segments and not is_drive:
                segments.pop()
            if last:
                segments.append("")
        elif dots == ".":
            if last:
                segments.append("")
        else:
            if scheme == "file" and not segments and re.fullmatch(r"[A-Za-z][:|]", part):
                part = part[0] + ":"
            segments.append(_encode(part, _PATH))
    return tuple(segments)


def _parse_authority(text: str, scheme: str) -> tuple[str, str, str, str]:
    special = scheme in _DEFAULT_PORTS
    userinfo, at, host_port = text.rpartition("@")
    username, _, password = userinfo.partition(":")
    m = re.fullmatch(r"(\[[^\]]*\]|[^:]*)(?::([^:]*))?", host_port)
    if not m:
        raise InvalidURL(text)
    host, port = m[1], m[2] or ""
    if not host and (special or at or port):
        raise InvalidURL(text)
    if port:
        if not (port.isascii() and port.isdigit()) or int(port) > 65535:
            raise InvalidURL(text)
        port = str(int(port))
        if port == _DEFAULT_PORTS.get(scheme):
            port = ""
    hostname = _parse_host(host, special) if host else ""
    return _encode(username, _USERINFO), _encode(password, _USERINFO), hostname, port


def parse_url(text: str, base: "str | URL | None" = None) -> URL:
    """``new URL(text, base)``. Raises :class:`InvalidURL` where JavaScript throws."""
    base_url = parse_url(base) if isinstance(base, str) else base
    text = re.sub(r"[\t\n\r]", "", text.strip(_C0_AND_SPACE))

    rest, hash_mark, fragment_text = text.partition("#")
    fragment = _encode(fragment_text, _FRAGMENT) if hash_mark else None
    m = _SCHEME.match(rest)
    scheme = m[1].lower() if m else ""
    if m:
        rest = rest[m.end() :]
    elif base_url is None:
        raise InvalidURL(text)
    else:
        scheme = base_url.scheme
    special = scheme in _DEFAULT_PORTS

    rest, question_mark, query_text = rest.partition("?")
    query = _encode(query_text, _SPECIAL_QUERY if special else _QUERY) if question_mark else None
    slashes = "/\\" if special else "/"
    leading = len(rest) - len(rest.lstrip(slashes))

    if m and special and scheme != "file" and not (base_url and base_url.scheme == scheme and leading < 2):
        # Browsers accept any number of slashes here, as in "https:/example.com".
        authority, path = _split_authority(rest[leading:], slashes)
        return URL(scheme, *_parse_authority(authority, scheme), _parse_path(path, (), scheme), query, fragment)

    if m and not special:
        if leading >= 2:
            authority, path = _split_authority(rest[2:], slashes)
            segments = _parse_path(path, (), scheme) if path or authority + rest[2:] else ()
            has_path = len(rest) > 2 + len(authority)
            credentials = _parse_authority(authority, scheme)
            return URL(scheme, *credentials, segments if has_path else (), query, fragment)
        if leading == 1:
            return URL(scheme, path=_parse_path(rest[1:], (), scheme), query=query, fragment=fragment)
        opaque = _encode(rest, "")
        return URL(scheme, path=opaque, query=query, fragment=fragment)

    if scheme == "file":
        return _parse_file(rest, leading, slashes, base_url, query, fragment)

    assert base_url is not None
    if isinstance(base_url.path, str):
        if rest or query is not None or fragment is None:
            raise InvalidURL(text)
        return URL(scheme, path=base_url.path, query=base_url.query, fragment=fragment)
    if leading >= 2:
        authority, path = _split_authority(rest[leading if special else 2 :], slashes)
        return URL(scheme, *_parse_authority(authority, scheme), _parse_path(path, (), scheme), query, fragment)
    keep = (scheme, base_url.username, base_url.password, base_url.hostname, base_url.port)
    if leading == 1:
        return URL(*keep, _parse_path(rest[1:], (), scheme), query, fragment)
    if rest:
        return URL(*keep, _parse_path(rest, base_url.path[:-1], scheme), query, fragment)
    return URL(*keep, base_url.path, query if query is not None else base_url.query, fragment)


def _split_authority(text: str, slashes: str) -> tuple[str, str]:
    for i, char in enumerate(text):
        if char in slashes:
            return text[:i], text[i + 1 :]
    return text, ""


def _parse_file(
    rest: str, leading: int, slashes: str, base: URL | None, query: str | None, fragment: str | None
) -> URL:
    base = base if base and base.scheme == "file" and not isinstance(base.path, str) else None
    if leading >= 2:
        authority, path = _split_authority(rest[2:], slashes)
        if re.fullmatch(r"[A-Za-z][:|]", authority):
            authority, path = "", rest[2:]
        host = _parse_host(authority, True) if authority else ""
        host = "" if host == "localhost" else host
        return URL("file", hostname=host, path=_parse_path(path, (), "file"), query=query, fragment=fragment)
    host = base.hostname if base else ""
    base_path = base.path if base and not isinstance(base.path, str) else ()
    if leading == 1:
        drive = base_path[:1] if base_path and re.fullmatch(r"[A-Za-z]:", base_path[0]) else ()
        path = _parse_path(rest[1:], () if re.match(r"[A-Za-z][:|]([/\\]|\Z)", rest[1:]) else drive, "file")
        return URL("file", hostname=host, path=path, query=query, fragment=fragment)
    if rest or base is None:
        return URL(
            "file", hostname=host, path=_parse_path(rest, base_path[:-1], "file"), query=query, fragment=fragment
        )
    return URL("file", hostname=host, path=base_path, query=base.query if query is None else query, fragment=fragment)
