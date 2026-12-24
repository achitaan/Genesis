"""urllib.parse, written in Python."""
import addresses

SOURCE = '''
class SplitResult(NamedTuple):
    scheme: str
    netloc: str
    path: str
    query: str
    fragment: str

    SHARED

    def geturl(self):
        return url_join_(self.scheme, self.netloc, self.path, self.query, self.fragment)


class ParseResult(NamedTuple):
    scheme: str
    netloc: str
    path: str
    params: str
    query: str
    fragment: str

    SHARED

    def geturl(self):
        return url_join_(self.scheme, self.netloc, f"{self.path};{self.params}" if self.params else self.path, self.query, self.fragment)


def url_host_(netloc):
    rest = netloc.rpartition("@")[2]
    opened, bracket, inside = rest.partition("[")
    if bracket:
        host, closed, port = inside.partition("]")
        return host, port.partition(":")[2]
    host, colon, port = rest.partition(":")
    return host, port


def url_username_(netloc):
    user, at, host = netloc.rpartition("@")
    return user.partition(":")[0] if at else None


def url_password_(netloc):
    user, at, host = netloc.rpartition("@")
    if not at:
        return None
    name, colon, password = user.partition(":")
    return password if colon else None


def url_hostname_(netloc):
    host = url_host_(netloc)[0]
    if not host:
        return None
    name, percent, zone = host.partition("%")
    return name.lower() + percent + zone


def url_port_(netloc):
    port = url_host_(netloc)[1]
    if not port:
        return None
    if not (port.isdigit() and port.isascii()):
        raise ValueError(f"Port could not be cast to integer value as {port!r}")
    n = int(port)
    if not 0 <= n <= 65535:
        raise ValueError("Port out of range 0-65535")
    return n


def url_check_(netloc):
    if ("[" in netloc) != ("]" in netloc):
        raise ValueError("Invalid IPv6 URL")
    if "[" in netloc:
        before, bracket, rest = netloc.rpartition("@")[2].partition("[")
        host, closed, after = rest.partition("]")
        if before or not bracket or not closed or after and after[0] != ":":
            raise ValueError("Invalid IPv6 URL")
        if host[:1] == "v":
            native_stop("this form of a network address is not supported by the experiment")
        try:
            _parse4(host)
        except AddressValueError:
            try:
                _parse6(host)
            except AddressValueError:
                raise ValueError(f"{host!r} does not appear to be an IPv4 or IPv6 address") from None
        else:
            raise ValueError("An IPv4 address cannot be in brackets")
    if not netloc.isascii():
        for c in netloc:
            if not c.isascii() and any(x in "/?#@:" for x in native_normalize("NFKC", c)):
                raise ValueError("netloc '" + netloc + "' contains invalid characters under NFKC normalization")


def urlsplit(url, scheme="", allow_fragments=True):
    start = 0
    while start < len(url) and url[start] <= " ":
        start += 1
    url = url[start:].replace("\\t", "").replace("\\r", "").replace("\\n", "")
    end = len(scheme)
    while end > 0 and scheme[end - 1] <= " ":
        end -= 1
    start = 0
    while start < end and scheme[start] <= " ":
        start += 1
    scheme = scheme[start:end].replace("\\t", "").replace("\\r", "").replace("\\n", "")
    netloc = ""
    query = ""
    fragment = ""
    i = url.find(":")
    if i > 0 and url[0].isascii() and url[0].isalpha() and all(c.isascii() and c.isalnum() or c in "+-." for c in url[:i]):
        scheme = url[:i].lower()
        url = url[i + 1:]
    if url[:2] == "//":
        end = len(url)
        for c in "/?#":
            at = url.find(c, 2)
            if at >= 0:
                end = min(end, at)
        netloc = url[2:end]
        url = url[end:]
        url_check_(netloc)
    if allow_fragments and "#" in url:
        url, sharp, fragment = url.partition("#")
    if "?" in url:
        url, mark, query = url.partition("?")
    return SplitResult(scheme, netloc, url, query, fragment)


def urlparse(url, scheme="", allow_fragments=True):
    s = urlsplit(url, scheme, allow_fragments)
    path = s.path
    params = ""
    if ";" in path and s.scheme in ("", "ftp", "hdl", "prospero", "http", "imap", "https", "shttp", "rtsp", "rtsps", "rtspu", "sip", "sips", "mms", "sftp", "tel"):
        i = path.find(";", path.rfind("/")) if "/" in path else path.find(";")
        if i >= 0:
            params = path[i + 1:]
            path = path[:i]
    return ParseResult(s.scheme, s.netloc, path, params, s.query, s.fragment)


def url_join_(scheme, netloc, url, query, fragment):
    if netloc:
        if url and url[:1] != "/":
            url = "/" + url
        url = "//" + netloc + url
    elif url[:2] == "//":
        url = "//" + url
    elif scheme and (not url or url[:1] == "/") and scheme in ("ftp", "http", "gopher", "nntp", "telnet", "imap", "wais", "file", "mms", "https", "shttp", "snews", "prospero", "rtsp", "rtsps", "rtspu", "rsync", "svn", "svn+ssh", "sftp", "nfs", "git", "git+ssh", "ws", "wss", "itms-services"):
        url = "//" + url
    if scheme:
        url = scheme + ":" + url
    if query:
        url = url + "?" + query
    if fragment:
        url = url + "#" + fragment
    return url


def urlunsplit(parts):
    scheme, netloc, path, query, fragment = parts
    return url_join_(scheme, netloc, path, query, fragment)


def urlunparse(parts):
    scheme, netloc, path, params, query, fragment = parts
    return url_join_(scheme, netloc, f"{path};{params}" if params else path, query, fragment)


def urljoin(base, url, allow_fragments=True):
    if not base:
        return url
    if not url:
        return base
    b = urlparse(base, "", allow_fragments)
    u = urlparse(url, b.scheme, allow_fragments)
    if u.scheme != b.scheme or u.scheme not in ("", "ftp", "http", "gopher", "nntp", "imap", "wais", "file", "https", "shttp", "mms", "prospero", "rtsp", "rtsps", "rtspu", "sftp", "svn", "svn+ssh", "ws", "wss"):
        return url
    if u.netloc:
        return u.geturl()
    path = u.path
    params = u.params
    query = u.query
    if not path and not params:
        path = b.path
        params = b.params
        query = query or b.query
        return urlunparse((u.scheme, b.netloc, path, params, query, u.fragment))
    segments = path.split("/")
    if path[:1] != "/":
        known = b.path.split("/")
        if known[-1] != "":
            known.pop()
        segments = known + segments
        segments = segments[:1] + [s for s in segments[1:-1] if s] + (segments[-1:] if len(segments) > 1 else [])
    out = []
    for s in segments:
        if s == "..":
            if out:
                out.pop()
        elif s != ".":
            out.append(s)
    if segments[-1] in (".", ".."):
        out.append("")
    return urlunparse((u.scheme, b.netloc, "/".join(out) or "/", params, query, u.fragment))


def unquote(string, encoding="utf-8", errors="replace"):
    if "%" not in string:
        return string
    out = []
    held = []
    i = 0
    n = len(string)
    while i < n:
        if string[i] == "%" and i + 2 < n and string[i + 1] in "0123456789abcdefABCDEF" and string[i + 2] in "0123456789abcdefABCDEF":
            held.append(int(string[i + 1:i + 3], 16))
            i += 3
            continue
        if held:
            out.append(bytes(held).decode(encoding, errors))
            held = []
        end = string.find("%", i + 1)
        if end < 0:
            end = n
        out.append(string[i:end])
        i = end
    if held:
        out.append(bytes(held).decode(encoding, errors))
    return "".join(out)


def unquote_plus(string, encoding="utf-8", errors="replace"):
    return unquote(string.replace("+", " "), encoding, errors)


def quote(string, safe="/"):
    out = []
    for c in string:
        if c.isascii() and (c.isalnum() or c in "_.-~" or c in safe):
            out.append(c)
        else:
            for b in c.encode("utf-8"):
                out.append(f"%{b:02X}")
    return "".join(out)


def quote_plus(string, safe=""):
    if " " not in string:
        return quote(string, safe)
    return quote(string, safe + " ").replace(" ", "+")


def parse_qsl(qs, keep_blank_values=False, strict_parsing=False, encoding="utf-8", errors="replace", max_num_fields=None, separator="&"):
    if not separator:
        raise ValueError("Separator must be of type string or bytes.")
    out = []
    if not qs:
        return out
    if max_num_fields is not None and max_num_fields < 1 + qs.count(separator):
        raise ValueError("Max number of fields exceeded")
    for pair in qs.split(separator):
        if pair or strict_parsing:
            name, equals, value = pair.partition("=")
            if not equals and strict_parsing:
                raise ValueError(f"bad query field: {pair!r}")
            if value or keep_blank_values:
                out.append((unquote_plus(name, encoding, errors), unquote_plus(value, encoding, errors)))
    return out


def parse_qs(qs, keep_blank_values=False, strict_parsing=False, encoding="utf-8", errors="replace", max_num_fields=None, separator="&"):
    out = {}
    for name, value in parse_qsl(qs, keep_blank_values, strict_parsing, encoding, errors, max_num_fields, separator):
        out.setdefault(name, []).append(value)
    return out


def urlencode(query, doseq=False, safe=""):
    pairs = list(query.items()) if isinstance(query, dict) else list(query)
    out = []
    for k, v in pairs:
        name = quote_plus(str(k), safe)
        if doseq and isinstance(v, (list, tuple)):
            for x in v:
                out.append(name + "=" + quote_plus(str(x), safe))
        else:
            out.append(name + "=" + quote_plus(str(v), safe))
    return "&".join(out)
'''
SHARED = "\n\n    ".join(f"@property\n    def {n}(self):\n        return url_{n}_(self.netloc)" for n in ("username", "password", "hostname", "port"))
PUBLIC = {"SplitResult", "ParseResult", "urlsplit", "urlparse", "urlunsplit", "urlunparse", "urljoin", "quote", "quote_plus", "unquote", "unquote_plus", "parse_qs", "parse_qsl", "urlencode"}


def source(used, octets):
    return addresses.needed(addresses.ERRORS + addresses.PARSE4 + addresses.PARSE6 + SOURCE.replace("SHARED", SHARED), used)
