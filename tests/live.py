#!/usr/bin/env python3
"""End-to-end tests: the built binary against servers on 127.0.0.1, without internet access.

    python3 tests/live.py bin/vein              every case, in under a minute
    python3 tests/live.py bin/vein proxy rate   only cases with these words in their name
    python3 tests/live.py bin/vein --slow       also the ones that take half a minute each

The unit tests replace libcurl with a fake. These go through it, and mostly look at what the
server saw, since that is where a wrong argument to libcurl shows.
"""
import contextlib, gzip, hashlib, http.server, itertools, json, os, pathlib, re, shutil, signal
import socket, socketserver, sqlite3, ssl, struct, subprocess, sys, tempfile, threading, time, urllib.parse, zlib

CASE_SECONDS = 40
CASES, SLOW = [], []


class Failed(Exception):
    pass


class Skipped(Exception):
    pass


def check(ok, message):
    if not ok:
        raise Failed(message)


def same(got, want, what):
    if isinstance(want, set):
        twice = sorted({g for g in got if got.count(g) > 1}) if isinstance(got, list) else []
        check(not twice, f"{what}: more than once: {twice[:10]}")
        got = set(got)
        check(got == want, f"{what}: missing {sorted(want - got)}, unexpected {sorted(got - want)[:10]}")
    check(got == want, f"{what}: got {got!r:.300}, expected {want!r:.300}")


def case(function):
    CASES.append(function)
    return function


def known(bug):
    """Marks a case that fails for a bug in vein, and tells when it no longer does."""
    def mark(function):
        function.bug = bug
        return case(function)
    return mark


def slow(function):
    SLOW.append(function)
    return function


# The server

def reply(body="", status=200, *headers, kind="text/html", length=None):
    """A raw answer. `length` overrides the announced length, False leaves it out."""
    body = body.encode() if isinstance(body, str) else body
    lines = [f"HTTP/1.1 {status} Status", f"Content-Type: {kind}", *headers]
    if length is not False:
        lines.append(f"Content-Length: {len(body) if length is None else length}")
    return "\r\n".join(lines).encode("latin-1") + b"\r\n\r\n" + body


def chunked(body, *headers, size=1000):
    parts = [body[i:i + size] for i in range(0, len(body), size)] + [b""]
    return reply(b"".join(b"%x\r\n%s\r\n" % (len(p), p) for p in parts), 200, "Transfer-Encoding: chunked", *headers, length=False)


def planted(*names):
    """Pages that differ in size, so none is taken for a copy of another."""
    return {f"/{n}": reply(f"<title>Page {n}</title>" + "text " * (20 + 7 * i)) for i, n in enumerate(names)}


def misses(count):
    return [f"miss{i:04}" for i in range(count)]


class Request:
    def __init__(self, handler, body):
        self.method, self.target = handler.requestline.split(" ")[:2]
        self.path = self.target.split("?")[0]
        self.headers, self.body = handler.headers, body
        self.connection, self.at = handler.number, time.monotonic()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def setup(self):
        super().setup()
        self.number = next(self.server.numbers)

    def handle(self):
        # A scan without a scheme tries https first. Waiting for a line in that would take forever.
        if not self.server.tls and self.connection.recv(1, socket.MSG_PEEK) == b"\x16":
            return
        super().handle()

    def log_message(self, *_):
        pass

    def __getattr__(self, name):
        if name.startswith("do_"):
            return self.answer
        raise AttributeError(name)

    def answer(self):
        site = self.server
        request = Request(self, self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        with site.lock:
            site.log.append(request)
            site.active += 1
            site.peak = max(site.peak, site.active)
        try:
            data = site.routes.get(request.path, site.missing)
            if callable(data):
                data = data(request)
        finally:
            # Before the answer goes out, or the client's next request could overlap with this one.
            with site.lock:
                site.active -= 1
        if callable(data):
            self.close_connection = True
            return data(self.connection)
        if not data:
            self.close_connection = True
            return
        head, _, _ = data.partition(b"\r\n\r\n")
        self.wfile.write(head + b"\r\n\r\n" if request.method == "HEAD" else data)
        if site.hang_up or b"\r\nConnection: close" in head:
            self.close_connection = True


class Site(socketserver.ThreadingTCPServer):
    """Answers paths from `routes`: raw bytes, or a function of the request that answers bytes,
    nothing to hang up, or a function that takes over the socket. Keeps every request in `log`."""
    daemon_threads = True
    block_on_close = False
    request_queue_size = 128

    def __init__(self, routes=(), missing=None, tls=None, hang_up=False):
        self.routes = {"/": reply("<title>Home</title>welcome"), **dict(routes)}
        self.missing = missing or reply("<title>Not found</title>nothing here", 404)
        self.tls, self.hang_up = tls, hang_up
        self.log, self.problems, self.lock = [], [], threading.Lock()
        self.active = self.peak = 0
        self.numbers, self.closing = itertools.count(1), threading.Event()
        super().__init__(("127.0.0.1", 0), Handler)
        self.port = self.server_address[1]
        self.url = f"{'https' if tls else 'http'}://127.0.0.1:{self.port}"

    def __enter__(self):
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()
        return self

    def __exit__(self, kind, *_):
        self.closing.set()
        self.shutdown()
        self.server_close()
        if kind is None:
            check(not self.problems, f"the test server failed: {self.problems[:1]}")

    def finish_request(self, request, address):
        if not self.tls:
            return super().finish_request(request, address)
        with self.tls.wrap_socket(request, server_side=True) as secure:
            super().finish_request(secure, address)

    def handle_error(self, *_):
        # Clients hang up all the time. Anything else is a mistake in a case.
        if not isinstance(sys.exc_info()[1], OSError):
            self.problems.append(repr(sys.exc_info()[1]))

    def asked(self, path, method=None):
        return [r for r in list(self.log) if r.path == path and method in (None, r.method)]


# The client

class Result:
    def __init__(self, code, out, err, seconds):
        self.code, self.err, self.seconds = code, err, seconds
        try:
            self.rows = [json.loads(line) for line in out.decode().splitlines()]
        except ValueError as e:
            raise Failed(f"stdout is not JSON lines: {e}: {out[:300]!r}")
        self.paths = [r.get("path") for r in self.rows]

    def row(self, path):
        found = [r for r in self.rows if r["path"] == path]
        check(len(found) == 1, f"{path} was reported {len(found)} times")
        return found[0]


class Vein:
    """Starts the binary in a directory of its own, and keeps what a failure report needs."""

    def __init__(self, binary, home):
        self.binary, self.home, self.running = binary, home, set()
        self.fresh()

    def fresh(self):
        self.dir = pathlib.Path(tempfile.mkdtemp(dir=self.home))
        self.deadline = time.monotonic() + CASE_SECONDS
        self.last = ""

    def file(self, name, content):
        path = self.dir / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return str(path)

    def start(self, *flags, **more):
        # Nothing of the caller's environment but this: a proxy set there would get the requests.
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.dir), "XDG_CONFIG_HOME": str(self.dir), **more}
        command = [self.binary, "-duc", "-j", *map(str, flags)]
        self.last = "$ " + " ".join(c if len(c) < 200 else c[:200] + "..." for c in command)
        process = subprocess.Popen(command, env=env, cwd=self.dir, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.running.add(process)
        process.began = time.monotonic()
        return process

    def finish(self, process, code=0):
        try:
            out, err = process.communicate(timeout=max(1, self.deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            process.kill()
            out, err = process.communicate()
            self.last += "\n" + err.decode(errors="replace")
            raise Failed(f"no end after {CASE_SECONDS} seconds")
        self.running.discard(process)
        self.last += "\n" + err.decode(errors="replace")
        same(process.returncode, code, "exit status")
        return Result(process.returncode, out, err.decode(errors="replace"), time.monotonic() - process.began)

    def run(self, *flags, **more):
        return self.finish(self.start(*flags, **more))

    def fingerprint(self, *flags):
        rows = self.run(*flags, "-fpo").rows
        same(len(rows), 1, "fingerprints")
        return rows[0]

    def words(self, words):
        return ["-w", self.file("words.txt", "\n".join(words) + "\n")]

    def plain(self, words, *flags):
        """Flags for a scan of just these words, as fast as it goes."""
        return [*self.words(words), "-nfp", "-na", "-nm", *([] if "-rl" in flags else ["-rl", 0]), *flags]

    def stop_all(self):
        for process in list(self.running):
            process.kill()
            process.wait()


# Finding things

@case
def ordinary_scan(vein):
    """an ordinary scan finds exactly what is there"""
    there = planted("admin/", "login.php", "backup.zip", "deep/er/file.txt", "about")
    there["/"] = reply('<title>Home</title><a href="/about">About us</a>')
    with Site(there) as site:
        got = vein.run("-u", site.url, "-rl", 0, *vein.words(misses(150) + ["admin/", "login.php", "backup.zip", "deep/er/file.txt"] + misses(300)[150:]))
        same(got.paths, {"/admin/", "/login.php", "/backup.zip", "/deep/er/file.txt", "/about"}, "findings")
        row = got.row("/login.php")
        same((row["url"], row["status_code"], row["title"], row["method"]), (f"{site.url}/login.php", 200, "Page login.php", "GET"), "row")
        same(row["content_length"], len(there["/login.php"].split(b"\r\n\r\n")[1]), "length")


@case
def automatic_lists(vein):
    """the built-in lists find common paths without any help"""
    with Site({**planted("admin", ".env"), "/.git/HEAD": reply("ref: refs/heads/main\n", kind="text/plain")}) as site:
        got = vein.run("-u", site.url, "-rl", 0)
        same(got.paths, {"/admin", "/.env", "/.git/HEAD"}, "findings")


@case
def common_api_routes(vein):
    """routes other APIs have are tried where the target has its own, and only on one with an API"""
    data = lambda *names: {f"/{n}": reply(json.dumps({n: "x" * 9 * i}), kind="application/json") for i, n in enumerate(names)}
    there = data("shop/api/cart", "shop/api/stores", "shop/api/reviews/summary", "api/webinars", "api/v1/banners")
    for page, found in [('<script>fetch("/shop/api/cart")</script>', {"/shop/api/cart", "/shop/api/stores", "/shop/api/reviews/summary"}), ("", {"/api/webinars", "/api/v1/banners"})]:
        with Site({**there, "/": reply(f"<title>Shop</title>{page}", 200, "X-Powered-By: Express")}) as site:
            got = vein.run("-u", site.url, "-rl", 0, "-nh")
            same(got.paths, found, "findings")
            same({r["source"] for r in got.rows} - {"observed"}, {"derived" if page else "routes"}, "sources")
    with Site({**there, "/": reply("<title>Shop</title>", 200, "X-Powered-By: PHP/8.2")}) as site:
        vein.run("-u", site.url, "-rl", 0, "-nh")
        check(not site.asked("/api/webinars"), "routes were tried without a sign of an API")



@case
def api_at_the_base(vein):
    """resource names are tried in the base folder where an API starts there, and nowhere else"""
    data = lambda names: {f"/shop/{n}": reply(json.dumps({n: "x" * 9 * i}), kind="application/json") for i, n in enumerate(names)}
    there = data(["revisions", "articles/popular", "users", "orders", "products"])
    front = {"/shop/": reply("<title>Shop</title>", 200, "X-Powered-By: PHP/8.2")}
    signs = [
        (there, reply('{"error":"no such route"}', 404, kind="application/json")),
        ({**there, "/shop/": reply('{"name":"shop"}', kind="application/json")}, None),
        (there, None),
    ]
    for routes, missing in signs:
        with Site({**front, **routes}, missing) as site:
            got = vein.run("-u", f"{site.url}/shop/", "-rl", 0, "-nh")
            same(set(got.paths) - {"/shop/"}, set(there), "findings")
            same((got.row("/shop/revisions")["source"], got.row("/shop/articles/popular")["source"]), ("resources", "routes"), "sources")
    login = reply('{"error":"login"}', 401, kind="application/json")
    for routes, missing in [(data(["users", "orders", "health", "api/teams", "orders/1"]), None), (data(["users", "orders"]), login)]:
        with Site({**front, **routes}, missing) as site:
            vein.run("-u", f"{site.url}/shop/", "-rl", 0, "-nh")
            check(not site.asked("/shop/revisions") and not site.asked("/shop/articles/popular"), "names were tried without a sign of an API")

@case
def missing_numbers(vein):
    """gaps in numbered pages are tried, also where a number that doesn't exist gets a page"""
    page = lambda n: reply(f"<title>Report {n}</title>" + "row " * n)
    def report(r):
        n = int(re.sub(r"\D", "", r.path) or 0)
        return page(n) if 0 < n < 9 else reply("<title>Reports</title>no such report")
    linked = ["/reports/1.html", "/reports/2.html", "/reports/3.html", "/reports/5.html", "/log-2024-01.txt", "/log-2024-02.txt", "/log-2024-04.txt"]
    there = {"/": reply("".join(f'<a href="{p}">x</a>' for p in linked)), **{f"/log-2024-0{n}.txt": page(n) for n in range(1, 5)}}
    class Numbered(dict):
        def get(self, path, other=None):
            return super().get(path) or (report if re.fullmatch(r"/reports/\d+\.html", path) else other)
    found = {"/reports/4.html", "/reports/6.html", "/reports/7.html", "/log-2024-03.txt"}
    for flags, more in [([], found), (["-nm"], set())]:
        with Site(there) as site:
            site.routes = Numbered(site.routes)
            got = vein.run("-u", site.url, "-rl", 0, *vein.words(misses(20)), *flags)
            same(got.paths, {*linked, *more}, "findings")
            same({r["path"] for r in got.rows if r["source"] == "numbers"}, more, "found by counting")


@case
def one_page_for_everything(vein):
    """a site that answers 200 to everything yields only the real pages"""
    with Site(planted("admin", "config.php", "api/users"), missing=reply("<title>App</title>" + "shell " * 50)) as site:
        got = vein.run("-u", site.url, "-rl", 0, *vein.words(misses(100) + ["admin", "config.php", "api/users", ".env", "x.html"]))
        same(got.paths, {"/admin", "/config.php", "/api/users"}, "findings")


@case
def scheme_fallback(vein):
    """a target without a scheme falls back from https to http"""
    with Site(planted("here")) as site:
        got = vein.run("-u", f"127.0.0.1:{site.port}", *vein.plain(["here", *misses(10)]))
        same(got.row("/here")["url"], f"{site.url}/here", "url")


# What goes out

@case
def headers_arrive(vein):
    """headers, cookies and the user agent go with every request"""
    many = {f"X-Many-{i}": f"value {i}" for i in range(60)}
    given = {"X-Test": "one, two: three", "Cookie": "sid=abc; theme=dark", **many}
    with Site(planted("here")) as site:
        flags = itertools.chain.from_iterable(("-H", f"{k}: {v}") for k, v in given.items())
        got = vein.run("-u", site.url, "-rl", 0, "-ua", "tester/1.0 (ü)", *flags, *vein.words(["here", *misses(20)]))
        same(got.paths, {"/here"}, "findings")
        for r in site.log:
            for name, value in {**given, "Host": f"127.0.0.1:{site.port}"}.items():
                same(r.headers.get_all(name), [value], f"{name} of {r.method} {r.path}")
            same(r.headers["User-Agent"].encode("latin-1").decode(), "tester/1.0 (ü)", "user agent")
            check("gzip" in r.headers.get("Accept-Encoding", ""), "compressed answers were not asked for")


@case
def browser_versions(vein):
    """the user agent has the browser versions learned last, and never anything else from that file"""
    stored = vein.dir / "vein" / "library" / "browsers"
    stored.parent.mkdir(parents=True)
    now = int(time.time())
    for text, versions in [
        (f"chrome 160 {now}\nfirefox 163 {now}\nsafari 28.1 {now}\n", r"Chrome/160\.0\.0\.0 |Firefox/163\.0$|Version/28\.1 Safari/"),
        (f"chrome 160\r\nX-Evil: 1 {now}\nfirefox 9999 {now}\nsafari 28.1\r\nX-Evil: 1 {now}\n", r"Chrome/1\d\d\.0\.0\.0 |Firefox/1\d\d\.0$|Version/27\.\d+ Safari/"),
    ]:
        stored.write_text(text)
        with Site(planted("here")) as site:
            vein.run("-u", site.url, *vein.plain(["here", *misses(5)]))
            agents = {r.headers["User-Agent"] for r in site.log}
            check(len(agents) == 1 and re.search(versions, *agents), f"user agents: {agents}")
            check(not any("X-Evil" in r.headers for r in site.log), "a header was injected")


@case
def methods_without_body(vein):
    """POST and PUT without a body announce length 0, GET and HEAD nothing"""
    # Of different sizes, since the same answer to another method is left out.
    sizes = {"GET": 5, "POST": 15, "PUT": 25, "DELETE": 35}
    with Site({"/here": lambda r: reply("answer " * sizes[r.method])}) as site:
        got = vein.run("-u", site.url, "-x", ",".join(sizes), *vein.plain(["here", *misses(10)]))
        same([(r["method"], r["path"]) for r in got.rows], {(m, "/here") for m in sizes}, "findings")
        for r in site.log:
            same(r.body, b"", f"body of {r.method}")
            if r.method != "DELETE":
                same(r.headers.get("Content-Length"), "0" if r.method in ("POST", "PUT") else None, f"length of {r.method}")


@case
def head_requests(vein):
    """HEAD doesn't wait for a body, and reports the announced length"""
    with Site({"/here": reply("x" * 4321)}) as site:
        got = vein.run("-u", site.url, "-x", "HEAD", *vein.plain(["here", *misses(20)]))
        same(got.paths, {"/here"}, "findings")
        same(got.row("/here")["content_length"], 4321, "length")
        same({r.method for r in site.log if r.path != "/"}, {"HEAD"}, "methods")
        check(got.seconds < 9, f"took {got.seconds:.1f} s, as if it waited for bodies")


@case
def bodies_arrive(vein):
    """-body arrives byte for byte, also a large one from a file"""
    text, large = '{"name":"Zoë","n":1}', "field=" + "0123456789" * 130_000
    here = {"/here": lambda r: reply("stored " * 9, 201) if r.body else reply("", 400)}
    for given, want, kind, extra in [
        (text, text, "application/json", []),
        (text, text, "text/x-own", ["-H", "Content-Type: text/x-own"]),
        # libcurl would announce one this size with Expect: 100-continue and wait.
        ("@" + vein.file("body.txt", large + "\n"), large, "application/x-www-form-urlencoded", ["-x", "PUT"]),
    ]:
        with Site(here) as site:
            got = vein.run("-u", site.url, "-body", given, *extra, *vein.plain(["here", "gone"]))
            same(got.paths, {"/here"}, "findings")
            sent = site.asked("/here")
            check(sent, "/here was never requested")
            for r in sent:
                same((r.method, r.body.decode(), r.headers.get_all("Content-Type")), ("PUT" if extra[:1] == ["-x"] else "POST", want, [kind]), "request")
                same(r.headers.get("Expect"), None, "Expect")


@case
def saved_request(vein):
    """-rr sends the method, headers, cookies and body of a saved request"""
    with Site({"/api/item": lambda r: reply("changed " * 9) if r.method == "PATCH" else reply("", 404)}) as site:
        raw = (f"PATCH /api/item?x=1 HTTP/1.1\r\nHost: 127.0.0.1:{site.port}\r\nUser-Agent: saved/2\r\nCookie: sid=saved\r\n"
               "X-Token: t0k=en\r\nContent-Type: text/plain\r\nIf-None-Match: \"old\"\r\nContent-Length: 9\r\n\r\nkeep=this")
        got = vein.run("-rr", vein.file("request.txt", raw), *vein.words(misses(10)), "-rl", 0)
        same([(r["method"], r["path"]) for r in got.rows], {("PATCH", "/api/item")}, "findings")
        for r in site.log:
            same([r.headers[n] for n in ("User-Agent", "Cookie", "X-Token", "If-None-Match")], ["saved/2", "sid=saved", "t0k=en", None], "headers")
        for r in site.asked("/api/item", "PATCH"):
            same((r.body, r.headers["Content-Type"]), (b"keep=this", "text/plain"), "request")


# What comes back

@case
def encoded_bodies(vein):
    """gzip, deflate and chunked bodies are read as their content"""
    def text(name):
        return f"<title>{name}</title>{name} ".encode() + b"content " * 700
    with Site({
        "/gzip": reply(gzip.compress(text("gzip")), 200, "Content-Encoding: gzip"),
        "/deflate": reply(zlib.compress(text("deflate")), 200, "Content-Encoding: deflate"),
        "/chunked": chunked(text("chunked")),
        "/both": chunked(gzip.compress(text("both")), "Content-Encoding: gzip", size=7),
    }) as site:
        names = ["gzip", "deflate", "chunked", "both"]
        got = vein.run("-u", site.url, *vein.plain(names + misses(20)))
        same(got.paths, {f"/{n}" for n in names}, "findings")
        for n in names:
            same((got.row(f"/{n}")["title"], got.row(f"/{n}")["content_length"]), (n, len(text(n))), n)


@case
def body_above_limit(vein):
    """a body above -rsr is cut, and its announced length reported"""
    size = 3_000_000
    with Site({**planted("small"), "/large": reply("large " * (size // 6)), "/endless": chunked(b"chunk " * (size // 6), size=8000)}) as site:
        got = vein.run("-u", site.url, "-rsr", 2048, *vein.plain(["large", "endless", "small", *misses(20)]))
        same(got.paths, {"/large", "/endless", "/small"}, "findings")
        same(got.row("/large")["content_length"], size, "announced length")
        check(2048 <= got.row("/endless")["content_length"] < size, "a body without a length was not cut")


def express(routes):
    """A server that answers like Express: any method without a route gets a 404, also where another
    method has one, and OPTIONS tells the methods of a route."""
    def answer(r):
        methods = routes.get(r.path) or routes.get(re.sub(r"/\d+$", "/:id", r.path)) or {}
        if r.method in methods:
            return methods[r.method]
        if r.method == "OPTIONS" and methods:
            return reply(",".join(methods), 200, "Allow: " + ",".join(methods))
        return reply(f"<title>Error</title><pre>Cannot {r.method} {r.path}</pre>", 404)
    return Site({"/": answer}, missing=answer)


def shop():
    """Three endpoints that only take POST, named in a script, a form and an API description."""
    return express({
        "/": {"GET": reply('<title>Shop</title><script src="/app.js"></script><form method="post" action="/subscribe"></form><a href="/user/logout">bye</a>')},
        "/app.js": {"GET": reply('x.post("/api/import",d);fetch("/api/me",{method:"PUT"});x.delete(`/api/orders/${o.id}`);x.post("/user/logout");x.post("/private/x")', kind="text/javascript")},
        "/openapi.json": {"GET": reply(json.dumps({"openapi": "3.0.0", "paths": {"/api/import": {"post": {}}, "/api/pets/{id}": {"get": {}, "patch": {}}, "/api/search": {"post": {}}}}), kind="application/json")},
        "/api/me": {"GET": reply('{"me":1}', kind="application/json")},
        "/api/import": {"POST": reply("imported", 201)}, "/subscribe": {"POST": reply("welcome to it", 201)}, "/api/search": {"POST": reply("all of the results", 200)},
    })


@case
def endpoints_for_other_methods(vein):
    """endpoints that only take POST are listed as not checked, and nobody sends them one"""
    listed = {"POST /api/import", "POST /subscribe", "POST /api/search", "DELETE /api/orders/{id}", "PATCH /api/pets/{id}"}
    flags = ["-rl", 0, "-nm", "-ep", "/private", "-H", "Cookie: sid=1", *vein.words(["openapi.json", *misses(20)])]
    for extra, left, sent in [([], listed, set()), (["-mc", 200, "-ml", 77777], listed, set()), (["-x", "GET,POST"], {m for m in listed if "POST" not in m}, {"POST"})]:
        with shop() as site:
            got = vein.run("-u", site.url, *extra, *flags)
            unchecked = [r for r in got.rows if r["source"] == "unchecked"]
            same([f"{r['method']} {r['path']}" for r in unchecked], left, "unchecked endpoints")
            check(all(r["status_code"] == 0 and r["mentioned_in"] and r["url"] == site.url + r["path"] for r in unchecked), f"rows: {unchecked}")
            check(not any("mentioned_in" in r for r in got.rows if r["status_code"]), "a finding looks unchecked")
            same({r.method for r in site.log} - {"GET", "HEAD", "OPTIONS", "VEIN"}, sent, "methods that were sent")
            check(f"{len(got.rows) - len(unchecked)} matches found. {len(unchecked)} more endpoints are only mentioned" in got.err, "the summary is wrong")
            if sent:
                same([r["path"] for r in got.rows if r["method"] == "POST" and r["status_code"]], {"/api/import", "/subscribe", "/api/search"}, "endpoints found with POST")


@case
def unchecked_endpoints_in_the_output(vein):
    """text and CSV mark endpoints that were not checked, and a resumed scan lists none twice"""
    saved, out = vein.dir / "vein" / "resume", vein.dir / "out.jsonl"
    with shop() as site:
        flags = ["-u", site.url, "-nm", "-o", out, *vein.words([*misses(60), "openapi.json", *misses(200)[60:]])]
        first = vein.start(*flags, "-rl", 60)
        while len(site.log) < 150:
            check(first.poll() is None and time.monotonic() < vein.deadline, "the scan ended before it could be stopped")
            time.sleep(0.01)
        first.send_signal(signal.SIGINT)
        vein.finish(first)
        vein.run(*flags, "-rl", 0, "-resume", next(saved.glob("*.txt")))
        rows = [f"{r['method']} {r['path']}" for r in map(json.loads, out.read_text().splitlines()) if r["source"] == "unchecked"]
        check({"POST /api/import", "POST /subscribe", "POST /api/search"} <= set(rows), f"rows: {rows}")
        same(len(rows), len(set(rows)), "rows without repeats")
        for flag, line in ("-csv", r",http://[^,]+/subscribe,0,0,0,0,,,,unchecked,POST,/$"), ("-silent", r"^http://\S+/subscribe \[POST\] \[not checked\] \[in /\]$"):
            # Without -j, which the other cases all use.
            got = subprocess.run([vein.binary, "-duc", "-u", site.url, "-nm", "-rl", "0", flag, *vein.words(misses(5))], capture_output=True, text=True, timeout=CASE_SECONDS,
                                 env={"PATH": os.environ.get("PATH", ""), "HOME": str(vein.dir), "XDG_CONFIG_HOME": str(vein.dir)}, stdin=subprocess.DEVNULL)
            check(re.search(line, got.stdout, re.M), f"{flag}: {got.stdout[:500]}")
        print_only = vein.fingerprint("-u", site.url, "-ep", "/private")
        check({"method": "POST", "path": "/subscribe", "mentioned_in": "/"} in print_only["endpoints"] and not any("private" in e["path"] for e in print_only["endpoints"]), "endpoints of -fpo -j")
        same({r.method for r in site.log} - {"GET", "HEAD", "OPTIONS", "VEIN"}, set(), "methods that were sent")


def webpack_map(code, size):
    """A source map as webpack writes it: most of the file comes before the code."""
    return json.dumps({"version": 3, "file": "app.js", "mappings": "AAAA,SAASA;" * (size // 11), "sources": ["webpack:///./node_modules/x/i.js", "webpack:///./src/api.js"],
                       "sourcesContent": ["get('/noise')", code], "names": [], "sourceRoot": ""})


@case
def large_source_map(vein):
    """a source map above -rsr is read again in full, just once and without a second row"""
    body = webpack_map("const c = make({ baseURL: '/api/v9' }); c.get('/orders')", 5_000_000).encode()
    small = webpack_map("get('/small')", 1000)
    there = {**planted("api/v9/orders", "small", "noise"), "/small.js.map": reply(small, kind="application/json")}
    # As plain bytes, packed, and as a server that doesn't know the type sends it.
    plain, packed = reply(body, kind="application/json"), reply(gzip.compress(body, 1), 200, "Content-Encoding: gzip", kind="application/octet-stream")
    for answer, flags, times, finds in [(plain, [], 2, True), (packed, [], 2, True), (plain, ["-rsr", 20_000_000], 1, True), (plain, ["-na"], 1, False)]:
        with Site({**there, "/app.js.map": answer}) as site:
            got = vein.run("-u", site.url, "-rl", 0, "-nm", *flags, *vein.words(["app.js.map", "small.js.map", *misses(60)]))
            same(got.paths, {"/app.js.map", "/small.js.map", *(["/api/v9/orders", "/small"] if finds else [])}, "findings")
            same((len(site.asked("/app.js.map")), len(site.asked("/small.js.map"))), (times, 1), "requests for the maps")
            if finds:
                same(got.row("/api/v9/orders")["source"], "sourcemap", "source")
            if answer is plain:
                same(got.row("/app.js.map")["content_length"], len(body), "length")


@case
def large_source_map_cut_short(vein):
    """a second look that keeps breaking off or being refused loses only itself"""
    body = webpack_map("get('/orders')", 3_000_000)
    for second in (reply("no", 403), reply("no", 503), None, reply(body[:2_000_000], 200, "Connection: close", length=len(body))):
        answers = itertools.chain([reply(body, kind="application/json")], itertools.repeat(second))
        with Site({**planted("before", "after", "orders"), "/app.js.map": lambda r: next(answers)}) as site:
            got = vein.run("-u", site.url, "-rl", 0, "-nm", "-v", *vein.words(["before", "app.js.map", *misses(100), "after"]))
            same(got.paths, {"/before", "/after", "/app.js.map"}, "findings")
            # Without any answer, libcurl tries the other open connections first.
            check(3 <= len(site.asked("/app.js.map")) <= (5 if second else 40), f"{len(site.asked('/app.js.map'))} requests for the map")
            same(got.err.count(f"Could not read all of {site.url}/app.js.map: "), 1, "lines that tell")


@case
def large_source_map_later(vein):
    """a second look that fails once is taken again later, and holds up no other map"""
    first, other = (reply(webpack_map(f"get('/{p}')", 3_000_000), kind="application/json") for p in ("orders", "other"))
    for failure in (reply("no", 403), reply("no", 503)):
        answers = itertools.chain([first, failure], itertools.repeat(first))
        with Site({**planted("orders", "other"), "/app.js.map": lambda r: next(answers), "/other.js.map": other}) as site:
            got = vein.run("-u", site.url, "-rl", 0, "-nm", "-c", 4, "-v", *vein.words(["app.js.map", "other.js.map", *misses(200)]))
            same(got.paths, {"/orders", "/other", "/app.js.map", "/other.js.map"}, "findings")
            asked = [r.path for r in site.log]
            same((asked.count("/app.js.map"), asked.count("/other.js.map")), (3, 2), "requests for the maps")
            last, before = [i for i, p in enumerate(asked) if p == "/app.js.map"][:-3:-1]
            check(last - before > 3, "it was asked for again straight away")
            check("blocking" not in got.err and "Could not read" not in got.err, "it was taken for a block, or for lost")


@case
def paths_from_text_files(vein):
    """a plain text sitemap and an API description with braces lead to their paths"""
    with Site(planted("listed", "v1/users", "v1/pets/1")) as site:
        site.routes["/robots.txt"] = reply(f"Sitemap: {site.url}/sitemap.txt\n", kind="text/plain")
        site.routes["/sitemap.txt"] = reply(f"{site.url}/listed\nhttp://elsewhere.test/away\n", kind="text/plain")
        site.routes["/openapi.yaml"] = reply('openapi: 3.0.0\nservers: [{url: /v1}]\npaths: {\n  /users: {get: {}},\n  "/pets/{id}": {get: {}}}\n', kind="text/plain")
        got = vein.run("-u", site.url, "-rl", 0, "-nm", *vein.words(["openapi.yaml", *misses(20)]))
        same(got.paths, {"/listed", "/openapi.yaml", "/v1/users", "/v1/pets/1"}, "findings")


def git_index(names, version=2):
    """A git index as git writes it, with hashes that are no text."""
    out, last = b"DIRC" + struct.pack(">II", version, len(names)), b""
    for name in sorted(n.encode() for n in names):
        entry = bytes(range(160, 200)) + hashlib.sha1(name).digest() + struct.pack(">H", min(len(name), 4095))
        if version == 4:
            keep = next((i for i, (a, b) in enumerate(zip(last, name)) if a != b), min(len(last), len(name)))
            check(len(last) - keep < 128, "the name is too long for this writer")
            out += entry + bytes([len(last) - keep]) + name[keep:] + b"\0"
        else:
            out += entry + name + b"\0" * (8 - (len(entry) + len(name)) % 8)
        last = name
    return out + hashlib.sha1(out).digest()


def ds_store(names):
    """Records like Finder's, without the tree around them."""
    records = (struct.pack(">I", len(n)) + n.encode("utf-16-be") + b"Ilocblob" + struct.pack(">I", 16) + b"\xff" * 16 for n in names)
    return b"\0\0\0\1Bud1" + bytes(28) + b"".join(records)


@case
def files_that_list_a_folder(vein):
    """git's index and .DS_Store lead to what they name, also when cut, and not with -na"""
    # Long enough for the smallest limit to cut it.
    names = ["app.env", "old stuff/käse.php", "logo.png", "node_modules/x/config.json", *(f"zzz/{i:05}.txt" for i in range(3000))]
    for version, flags in [(2, []), (4, []), (2, ["-rsr", 1024]), (4, ["-na"])]:
        with Site(planted("site/app.env", "site/old%20stuff/k%C3%A4se.php", "site/logo.png", "site/node_modules/x/config.json", "pics/Ordner%20%C3%BC", "zzz/00001.txt")) as site:
            site.routes["/site/.git/index"] = reply(git_index(names, version), kind="application/octet-stream")
            site.routes["/pics/.DS_Store"] = reply(ds_store(["Ordner ü", "x.jpg"]), kind="application/octet-stream")
            got = vein.run("-u", site.url, "-rl", 0, "-nm", *flags, *vein.words(["site/.git/index", "pics/.DS_Store", *misses(20)]))
            more = [] if "-na" in flags else ["/site/app.env", "/site/old%20stuff/k%C3%A4se.php", "/pics/Ordner%20%C3%BC"]
            same(got.paths, {"/site/.git/index", "/pics/.DS_Store", *more}, "findings")
            if more:
                same((got.row(more[0])["source"], got.row(more[2])["source"]), ("git-index", "ds-store"), "sources")
            check(len(site.log) < 2150, f"{len(site.log)} requests")
            check(not site.asked("/pics/x.jpg") and not site.asked("/site/logo.png"), "a picture was asked for")


def svn_database(names):
    """A database as Subversion keeps it since 1.7, as far as vein reads it."""
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder, "wc.db")
        db = sqlite3.connect(path)
        db.execute("""CREATE TABLE nodes (wc_id INTEGER NOT NULL, local_relpath TEXT NOT NULL, op_depth INTEGER NOT NULL, parent_relpath TEXT, repos_id INTEGER, repos_path TEXT,
            revision INTEGER, presence TEXT NOT NULL, moved_here INTEGER, moved_to TEXT, kind TEXT NOT NULL, properties BLOB, depth TEXT, checksum TEXT, PRIMARY KEY (wc_id, local_relpath, op_depth))""")
        db.executemany("INSERT INTO nodes VALUES (1, ?, 0, '', 1, 'trunk/' || ?, 1000, ?, NULL, NULL, 'file', X'2829', NULL, '$sha1$0123456789012345678901234567890123456789')",
            [(n, n, "not-present" if n.startswith("gone") else "normal") for n in names])
        db.commit()
        db.close()
        return path.read_bytes()


@case
def long_lists_of_files(vein):
    """a git index or Subversion database above the limit is read to its end, where the telling name is"""
    names = ["gone.env", *(f"docs/{i:05}-{'x' * 30}.html" for i in range(16000)), "zoo/käse 1.env"]
    for path, body, source in [("/.git/index", git_index(names[1:]), "git-index"), ("/.svn/wc.db", svn_database(names), "svn-db")]:
        check(len(body) > 1 << 20, "the file is too short")
        with Site(planted("gone.env", "zoo/k%C3%A4se%201.env")) as site:
            site.routes[path] = reply(body, kind="application/octet-stream")
            got = vein.run("-u", site.url, "-rl", 0, "-nm", *vein.words([path[1:], *misses(20)]))
            same(got.paths, {path, "/zoo/k%C3%A4se%201.env"}, "findings")
            same(got.row("/zoo/k%C3%A4se%201.env")["source"], source, "source")
            same(len([r for r in site.log if r.path == path]), 2, "requests for the file")
            check(len(site.log) < 2150, f"{len(site.log)} requests")


@case
def paths_in_json_and_text(vein):
    """addresses in JSON and plain text are tried, and a long list doesn't use up the scan"""
    with Site(planted("orders/2", "shop/item3", "shop/item900", "token", "policy", "away")) as site:
        for path, kind, body in [
            ("/", "application/json", json.dumps({"orders_url": f"{site.url}/orders/2"})),
            ("/list", "application/json", json.dumps({"items": [{"url": f"/shop/item{i}", "day": "01/02/2026", "type": "text/html"} for i in range(1000)]})),
            ("/.well-known/openid-configuration", "application/json", json.dumps({"token_endpoint": f"{site.url}/token", "jwks_uri": "https://elsewhere.test/away"})),
            ("/.well-known/security.txt", "text/plain", f"Contact: mailto:a@b.test\nPolicy: {site.url}/policy\n"),
        ]:
            site.routes[path] = reply(body, kind=kind)
        words = ["list", ".well-known/openid-configuration", ".well-known/security.txt"]
        got = vein.run("-u", site.url, "-rl", 0, "-nm", *vein.words([*words, *misses(20)]))
        same(got.paths, {*(f"/{w}" for w in words), "/orders/2", "/shop/item3", "/token", "/policy"}, "findings")
        same(len([r for r in site.log if r.path.startswith("/shop/item")]), 20, "requests for the list")


@case
def paths_in_comments(vein):
    """paths in HTML comments are tried, and those that close an element aren't"""
    home = "<title>Home</title><!-- old admin: /admin-old/ --><!-- <a href='/disabled'>x</a> --><p>x</p><!-- /wp:paragraph --><!-- /.container --><!-- /footer -->"
    with Site(planted("admin-old/", "disabled", "footer", "deeper/still", "second")) as site:
        site.routes["/"] = reply(home)
        site.routes["/second"] = reply(f"<title>Second</title><!-- see {site.url}/deeper/still -->" + "text " * 99)
        got = vein.run("-u", site.url, "-rl", 0, "-nm", *vein.words(["second", *misses(20)]))
        same(got.paths, {"/admin-old/", "/disabled", "/second", "/deeper/still"}, "findings")
        same((got.row("/admin-old/")["source"], got.row("/deeper/still")["source"]), ("observed", "linked"), "sources")
        check(not site.asked("/footer") and not site.asked("/.container"), "the end of an element was taken for a path")
        check("/admin-old/" in vein.fingerprint("-u", site.url)["paths"], "the fingerprint doesn't show it")


@case
def routes_in_scripts(vein):
    """routes that scripts put together, and scripts they load later, lead to findings"""
    def script(text):
        return reply(text, kind="text/javascript")
    there = {
        **planted("api/accounts/1/ledger", "api/import", "backend/users", "orders/1/lines", "billing", "deep", "admin/users"),
        "/app": reply('<title>App</title><script src="/static/js/main.js"></script><script src="/assets/index.js"></script><script src="/_next/static/b1/_buildManifest.js"></script>'),
        "/static/js/main.js": script('const API="/backend";get(API+"/users");get(`/api/accounts/${id}/ledger`);get("/api/"+"import");'
                                     'r.u=e=>"static/js/"+({12:"admin",40:"billing"}[e]||e)+"."+{12:"a1b2",40:"c3d4",41:"e5f6"}[e]+".chunk.js",r.p="/"'),
        "/static/js/admin.a1b2.chunk.js": script('get("/orders/"+e.id+"/lines")'),
        "/static/js/billing.c3d4.chunk.js": script('get("/billing")'),
        "/assets/index.js": script('const __vite__mapDeps=(i,m=__vite__mapDeps,d=(m.f||(m.f=["assets/Deep-x1.js","assets/x.css"])))=>i.map(i=>d[i]);t(()=>import("./Page-y2.js"))'),
        "/assets/Page-y2.js": script('t(()=>import("./Deep-x1.js"))'),
        "/assets/Deep-x1.js": script('get("/deep")'),
        "/_next/static/b1/_buildManifest.js": script('self.__BUILD_MANIFEST={"/admin/users":["static/chunks/pages/users-3f.js"],sortedPages:["/_app"]}'),
    }
    later = ["/static/js/admin.a1b2.chunk.js", "/static/js/billing.c3d4.chunk.js", "/static/js/41.e5f6.chunk.js", "/assets/Page-y2.js", "/assets/Deep-x1.js", "/_next/static/chunks/pages/users-3f.js"]
    found = {"/api/accounts/1/ledger", "/api/import", "/backend/users", "/orders/1/lines", "/billing", "/deep", "/admin/users"}
    # Read while fingerprinting, and when the page only turns up in the scan.
    for front, words, flags in [(there["/app"], [], []), (reply("<title>Home</title>"), ["app"], []), (reply("<title>Home</title>"), ["app"], ["-nfp"])]:
        with Site({**there, "/": front}) as site:
            got = vein.run("-u", site.url, "-rl", 0, "-nm", *flags, *vein.words([*words, *misses(20)]))
            same(set(got.paths), found | {f"/{w}" for w in words}, "findings")
            same([len(site.asked(p)) for p in later], [1] * len(later), "requests for each script")
    with Site(there) as site:
        got = vein.run("-u", site.url, "-rl", 0, "-nm", "-ep", "/static/js/admin", *vein.words(["app", *misses(20)]))
        same(set(got.paths), found - {"/orders/1/lines"} | {"/app"}, "findings with -ep")
        check(not site.asked(later[0]), "an excluded script was requested")
    with Site(there) as site:
        got = vein.run("-u", site.url, "-rl", 0, "-nm", "-na", *vein.words(["app", *misses(20)]))
        same(got.paths, {"/app"}, "findings with -na")
        check(not any(site.asked(p) for p in later), "-na read scripts")


@case
def many_scripts(vein):
    """of hundreds of scripts that load later, 50 are read, the telling ones first"""
    names = ",".join(f'{i}:"{i:04x}"' for i in range(400))
    main = reply('r.u=e=>"js/"+({399:"internal"}[e]||e)+"."+{' + names + '}[e]+".js",r.p="/"', kind="text/javascript")
    for front, words in [(reply('<script src="/main.js"></script>'), []), (reply("home"), ["app"])]:
        with Site({"/": front, "/app": reply('<title>App</title><script src="/main.js"></script>'), "/main.js": main}) as site:
            vein.run("-u", site.url, "-rl", 0, "-nm", *vein.words([*words, *misses(20)]))
            asked = [r.path for r in site.log if re.fullmatch(r"/js/\w+\.[0-9a-f]{4}\.js", r.path)]
            same(len(asked), 50, "scripts")
            check("/js/internal.018f.js" in asked, "the telling one was left out")


@case
def wrong_lengths(vein):
    """a wrong Content-Length spoils only its own request, which is tried again"""
    once = iter([reply("half", length=400)])
    with Site({
        **planted("before", "after", "last-header"),
        "/cut": lambda r: reply("half", 200, "Connection: close", length=400),
        "/cut-once": lambda r: next(once, reply("whole " * 50)),
        "/more": reply("12345 and more than announced", 200, "Connection: close", length=5),
    }, hang_up=True) as site:
        got = vein.run("-u", site.url, *vein.plain(["before", "cut", "cut-once", "more", "after", *misses(20)]))
        check({"/before", "/after", "/cut-once", "/more"} <= set(got.paths), f"findings: {got.paths}")
        same(got.row("/cut-once")["content_length"], 300, "length of the second try")
        same(got.row("/more")["content_length"], 5, "length")
        check(len(site.asked("/cut")) >= 2, "a broken answer was not asked for again")


@case
def no_answer(vein):
    """a connection closed without an answer doesn't stop the scan"""
    with Site({**planted("before", "after", "last-header"), "/drop": lambda r: None}) as site:
        got = vein.run("-u", site.url, *vein.plain(["before", "drop", "after", *misses(40)]))
        same(got.paths, {"/before", "/after"}, "findings")
        check(site.asked("/drop"), "/drop was never requested")


@case
def slow_answer(vein):
    """an answer slower than -timeout is given up"""
    with Site(planted("before", "after")) as site:
        site.routes["/slow"] = lambda r: site.closing.wait(30) and None
        got = vein.run("-u", site.url, "-timeout", 1, "-retries", 0, *vein.plain(["before", "slow", "after", *misses(20)]))
        same(got.paths, {"/before", "/after"}, "findings")
        check(site.asked("/slow"), "/slow was never requested")
        check(got.seconds < 20, f"took {got.seconds:.1f} s")


@case
def odd_bytes(vein):
    """NUL bytes, broken UTF-8 and letters that grow in lowercase are survived"""
    binary = bytes(range(256)) * 20
    turkish = "<title>İstanbul</title>" + "İ" * 300 + '<A HREF="/behind">x</A><p>' + "İI " * 99
    with Site({
        **planted("behind"),
        "/": reply("İ" * 99 + "<TITLE>Ana sayfa İ</TITLE>"),
        "/binary": reply(binary, 200, "X-Odd: \xff\xfe", kind="application/octet-stream"),
        "/latin": reply("<title>Caf\xe9</title>".encode("latin-1") + b"\0\0 text \xff" * 9),
        "/turkish": reply(turkish),
    }) as site:
        got = vein.run("-u", site.url, "-rl", 0, *vein.words(["binary", "latin", "turkish", *misses(20)]))
        same(got.paths, {"/binary", "/latin", "/turkish", "/behind"}, "findings")
        same(got.row("/binary")["content_length"], len(binary), "length of the binary page")
        same(got.row("/turkish")["title"], "İstanbul", "title")
        check(got.row("/latin")["title"].startswith("Caf"), "no title for the latin-1 page")


@case
def many_headers(vein):
    """an answer with a thousand headers is read to the last one"""
    many = [f"X-Filler-{i}: {i:030}" for i in range(1000)]
    with Site({
        **planted("before", "after", "last-header"),
        "/many": reply("", 302, *many, "Location: /last-header"),
        # More than libcurl takes.
        "/flood": reply("flood", 200, *many * 10),
    }) as site:
        got = vein.run("-u", site.url, *vein.plain(["before", "many", "flood", "after", *misses(20)]))
        check({"/before", "/many", "/after"} <= set(got.paths), f"findings: {got.paths}")
        same(got.row("/many")["location"], "/last-header", "location")


# Connections and pace

@case
def connections_are_reused(vein):
    """connections are kept open, and no more than -c used at once"""
    def brief(r):
        time.sleep(0.005)
        return reply("nothing", 404)
    with Site(planted("here"), missing=brief) as site:
        got = vein.run("-u", site.url, "-c", 4, *vein.plain(misses(200) + ["here"]))
        same(got.paths, {"/here"}, "findings")
        used = len({r.connection for r in site.log})
        check(used < len(site.log) / 4, f"{used} connections for {len(site.log)} requests")
        check(1 < site.peak <= 4, f"{site.peak} requests at once")


@case
def connections_are_closed(vein):
    """servers that close every connection, with or without a word, lose nothing"""
    for hang_up in (False, True):
        names = [f"real{i}" for i in range(8)]
        there = {p: a if hang_up else a.replace(b"\r\n", b"\r\nConnection: close\r\n", 1) for p, a in planted(*names).items()}
        gone = reply("nothing", 404) if hang_up else reply("nothing", 404, "Connection: close")
        words = [w for i in range(8) for w in [names[i], *misses(200)[i * 25:i * 25 + 25]]]
        with Site(there, missing=gone, hang_up=hang_up) as site:
            got = vein.run("-u", site.url, "-retries", 3, *vein.plain(words))
            same(got.paths, set(there), "findings")


@case
def too_many_requests(vein):
    """429 with Retry-After pauses the scan, and the path is still found"""
    refused = []
    def limited(r):
        refused.append(r.at)
        return reply("slow down", 429, "Retry-After: 2") if len(refused) == 1 else reply("<title>Limited</title>" + "text " * 40)
    with Site({"/limited": limited}) as site:
        # One at a time, so nothing is under way when the answer comes.
        got = vein.run("-u", site.url, "-c", 1, *vein.plain(misses(20) + ["limited"] + misses(40)[20:]))
        same(got.paths, {"/limited"}, "findings")
        check(len(refused) > 1, "/limited was not asked for again")
        early = [r.path for r in site.log if 0 < r.at - refused[0] < 1.9]
        check(not early, f"requested during the pause: {early[:5]}")


@case
def rate_limit(vein):
    """-rl holds, seen from the server"""
    with Site(planted("here")) as site:
        got = vein.run("-u", site.url, *vein.plain(["here", *misses(60)], "-rl", 25))
        same(got.paths, {"/here"}, "findings")
        # Only too fast is wrong: a busy machine may be slower, and may bunch up a few requests.
        rate = (len(site.log) - 1) / (site.log[-1].at - site.log[0].at)
        check(rate < 25 * 1.4, f"{rate:.0f} requests per second instead of 25")


@case
def total_rate_limit(vein):
    """-trl holds for two targets together"""
    with Site() as one, Site() as two:
        hosts = [one.url, f"http://localhost:{two.port}"]
        vein.run("-l", vein.file("targets.txt", "\n".join(hosts)), "-trl", 30, *vein.plain(misses(50)))
        times = sorted(r.at for r in one.log + two.log)
        check(len(one.log) > 50 and len(two.log) > 50, "a target was not scanned")
        rate = (len(times) - 1) / (times[-1] - times[0])
        check(rate < 30 * 1.4, f"{rate:.0f} requests per second instead of 30")


@case
def blocked_from_the_start(vein):
    """paths refused by a block that began before the scan are asked for again"""
    asked = itertools.count()
    def guarded(page):
        return lambda r: reply("<title>Blocked</title>", 403) if next(asked) < 60 else page
    there = {p: guarded(a) for p, a in {**planted("early", "late"), "/": reply("<title>Home</title>")}.items()}
    with Site(there, missing=guarded(reply("nothing", 404))) as site:
        got = vein.run("-u", site.url, *vein.plain(["early", *misses(400), "late"]))
        same(got.paths, {"/early", "/late"}, "findings")


@case
def fingerprint_after_a_block(vein):
    """a block that hid the front page from the fingerprint hides nothing once it is over"""
    home = reply('<title>Blog</title><link href="/wp-content/themes/x/style.css"><a href="/from-front">x</a>')
    asked = itertools.count()
    def guarded(page):
        return lambda r: reply("<title>Blocked</title>", 403) if next(asked) < 120 else page
    there = {p: guarded(a) for p, a in {"/": home, **planted("wp-login.php", "from-front", "late")}.items()}
    with Site(there, missing=guarded(reply("nothing", 404))) as site:
        got = vein.run("-u", site.url, "-rl", 0, "-fpl", 1, "-nm", "-aw", vein.file("own.txt", "\n".join([*misses(300), "late"])))
        same(got.paths, {"/wp-login.php", "/from-front", "/late"}, "findings")
        check("Newly identified: " in got.err and "WordPress" in got.err, "what is new was not logged")
        # The front page and made-up names are asked for on purpose, and what was refused once more.
        later = [r.target for r in site.log[130:] if "/vn" not in r.path and r.path != "/"]
        twice = sorted({p for p in later if later.count(p) > 1})
        check(not twice, f"asked for twice after the block: {twice[:5]}")


@case
def fingerprint_cut_by_a_block(vein):
    """a block that began behind the front page hides nothing either, and costs other targets nothing"""
    robots = reply("Disallow: /from-robots\n", kind="text/plain")
    def scan(blocked, missing=reply("nothing", 404), **odd):
        asked = itertools.count(1)
        def guarded(page):
            return lambda r: reply("<title>Blocked</title>", 403) if next(asked) in blocked else page
        pages = {"/": reply("<title>Home</title>welcome"), "/robots.txt": robots, **planted("from-robots", "late"), "/wp-login.php": reply('<input id="user_login">')}
        pages.update({f"/{p}": reply("no", status) for p, status in odd.items()})
        with Site({p: guarded(a) for p, a in pages.items()}, missing=guarded(missing)) as site:
            words = vein.file("own.txt", "\n".join(["robots.txt", "actuator", *misses(200), "late"]))
            return site, vein.run("-u", site.url, "-rl", 0, "-fpl", 2, "-nm", "-aw", words)
    # From the made-up names on, and only after them, when nothing but a path tells that it is over.
    for start in (3, 17):
        site, got = scan(range(start, 50))
        check({"/from-robots", "/late", "/wp-login.php"} <= set(got.paths), f"blocked from request {start}: only found {got.paths}")
        check("Newly identified: " in got.err and "WordPress" in got.err, "what is new was not logged")
        same(len([r for r in site.log if r.method == "VEIN"]), 2, "fingerprints")
    for missing in (404, 403):
        site, got = scan((), reply("nothing", missing), actuator=403, graphql=401)
        same(len([r for r in site.log if r.method == "VEIN"]), 1, f"fingerprints of a target that answers {missing}")


@case
def word_limit_after_a_block(vein):
    """with -mw, what a block refused takes no places, and better lists come first once it is over"""
    home = reply('<title>Blog</title><link href="/wp-content/themes/x/style.css"><a href="/from-front">x</a>')
    def answered(blocked):
        asked, seen = itertools.count(1), []
        def guarded(page):
            def answer(r):
                if next(asked) in blocked:
                    return reply("<title>Blocked</title>", 403)
                seen.append(r.target)
                return page
            return answer
        there = {p: guarded(a) for p, a in {"/": home, **planted("wp-login.php", "from-front")}.items()}
        with Site(there, missing=guarded(reply("nothing", 404))) as site:
            got = vein.run("-u", site.url, "-rl", 0, "-c", 5, "-fpl", 1, "-nm", "-nh", "-mw", 150)
            same(got.paths, {"/wp-login.php", "/from-front"}, "findings")
            return [p for p in seen if p != "/" and not re.search("vn[0-9a-f]{12}", p)], len(site.log)
    (usual, few), (late, many) = answered(()), answered(range(1, 130))
    same(len(usual), 150, "listed words without a block")
    same(len(set(late)), 150, "listed words that got an answer")
    # The first path of the second fingerprint. From there on it goes as if there had been no block.
    later = set(late[late.index("/from-front"):])
    check(len(later) > 50 and later <= set(usual), f"worse words went first: {sorted(later - set(usual))[:5]}")
    check(many <= few + 150 + 20, f"{many} requests instead of {few}")


@case
def refused_to_the_end(vein):
    """a target that refuses everything is named at the end, and asked again once with -resume"""
    saved = vein.dir / "vein" / "resume"
    words = [*misses(200), "open"]
    no = reply("<title>Denied</title>", 403)
    with Site({**planted("open"), "/": no}, missing=no) as shut, Site(planted("open")) as fine:
        hosts = vein.file("targets.txt", f"{shut.url}\nhttp://localhost:{fine.port}\n")
        flags = ["-l", hosts, *vein.plain(words)]
        got = vein.run(*flags)
        same([r["url"] for r in got.rows], {f"{shut.url}/open", f"http://localhost:{fine.port}/open"}, "findings")
        check(f"127.0.0.1:{shut.port} refused its front page and 200 of 201 requests (status 403)" in got.err, "the refusal was not reported")
        check("completed" in got.err and "1 target refused nearly everything" in got.err, "the summary doesn't count it")
        files = list(saved.glob("*.txt"))
        same(len(files), 1, "saved files")
        for site in (shut, fine):
            site.log.clear()
        got = vein.run(*flags, "-resume", files[0])
        same(got.rows, [], "findings of the second run")
        check({f"/{w}" for w in words} <= {r.path for r in shut.log}, "refused paths were not asked for again")
        check(not any("miss" in r.path for r in fine.log), "the other target was scanned again")
        check("counts as finished now" in got.err and not files[0].exists(), "the target is still unfinished")


@case
def login_for_everything(vein):
    """a target that asks for a login everywhere is named at the end, and scanned without delay"""
    saved, words = vein.dir / "vein" / "resume", [*misses(200), "login"]
    closed = reply("<title>Who are you?</title>", 401, 'WWW-Authenticate: Basic realm="x"')
    def away(r):
        return reply("", 302, f"Location: /login?next={urllib.parse.quote(r.target)}")
    for site, line in [(Site({"/": closed}, missing=closed), "wants a login for its front page and 201 of 201 requests (status 401)"),
                       (Site({"/": away, **planted("login")}, missing=away), "redirects its front page and 200 of 201 requests to /login, which looks like a login"),
                       (Site({"/login": closed, **{f"/{m}": closed for m in misses(100)}}), "")]:
        with site, Site() as fine:
            got = vein.run("-l", vein.file("targets.txt", f"{site.url}\nhttp://localhost:{fine.port}\n"), *vein.plain(words))
            check(line in got.err if line else "login" not in got.err.replace("/login", ""), f"{line or 'nothing'!r} was expected")
            check(("1 target refused nearly everything" in got.err) == bool(line), "the summary is wrong")
            check("completed" in got.err and not list(saved.glob("*.txt")), "the target counts as unfinished")
            if line:
                made_up = [r for r in site.log if "/vn" in r.path]
                check(len(site.log) <= 201 + 2 + 4 + 4, f"{len(site.log)} requests")
                check(len(made_up) <= 5 and got.seconds < 10, "it was taken for a block")


@case
def login_in_another_language(vein):
    """a page that everything leads to counts as a login for its password field or its name, and is read once"""
    form = reply('<form><input name="u"><input type="password" name="p"></form>')
    for to, page, asked, told in [("/willkommen", form, 1, True), ("/%D0%B2%D1%85%D0%BE%D0%B4", reply("single sign-on"), 0, True), ("/de/", reply("<title>Hallo</title>"), 1, False)]:
        away = reply("", 302, f"Location: {to}")
        with Site({"/": away, to: page}, missing=away) as site:
            got = vein.run("-u", site.url, *vein.plain(misses(200)))
            same(f"redirects its front page and 200 of 200 requests to {to}, which looks like a login" in got.err, told, "told about a login")
            # Once more at the start, when vein follows the front page to find its target.
            same([(r.method, r.body) for r in site.asked(to)], [("GET", b"")] * (1 + asked), "requests for the page")


@case
def targets_in_parallel(vein):
    """two hosts are scanned at the same time, and keep their findings apart"""
    met = threading.Barrier(2)
    def meet(r):
        # Each waits for the other, which only works while both scans run.
        with contextlib.suppress(threading.BrokenBarrierError):
            met.wait(8)
        return reply("nothing", 404)
    with Site({**planted("first"), "/meet": meet}) as one, Site({**planted("second"), "/meet": meet}) as two:
        # Names, since targets on one host take turns.
        hosts = [one.url, f"http://localhost:{two.port}"]
        got = vein.run("-l", vein.file("targets.txt", "\n".join(hosts)), *vein.plain(["meet", "first", "second", *misses(30)]))
        check(not met.broken, "the second scan waited for the first")
        same([r["url"] for r in got.rows], {f"{hosts[0]}/first", f"{hosts[1]}/second"}, "findings")


# Scope

@case
def excluded_paths(vein):
    """-ep paths are never requested, however they come up"""
    there = planted("privateer", "open/", "open/page")
    there["/"] = reply('<title>Home</title><a href="/private/linked">x</a> <a href="/user/logout">bye</a> <a href="/open/">o</a><script src="/private/app.js"></script>')
    there["/robots.txt"] = reply("User-agent: *\nDisallow: /private/robots\nDisallow: /open/page\n", kind="text/plain")
    there["/go"] = reply("", 302, "Location: /private/target")
    there["/favicon.ico"] = reply("", 302, "Location: /private/icon")
    with Site(there) as site:
        words = ["private", "private/", "private/word", "%70rivate/encoded", "open/../private/dots", "PRIVATE/upper", "logout", "privateer", "go", *misses(20)]
        got = vein.run("-u", site.url, "-rl", 0, "-r", "-ep", "/private,logout", *vein.words(words))
        check({"/privateer", "/open/", "/open/page", "/go"} <= set(got.paths), f"findings: {got.paths}")
        for r in site.log:
            path = os.path.normpath(urllib.parse.unquote(r.path)).lower()
            check(not re.match(r"/+private(/|$)", path) and "logout" not in path, f"{r.method} {r.target} was requested")


@case
def redirects_on_the_host(vein):
    """redirects on the same host are followed to what they lead to"""
    there = {**planted("new-place", "app/inside", "app/"), "/": reply("", 302, "Location: /app/"), "/old": reply("", 301, "Location: /new-place")}
    with Site(there) as site:
        got = vein.run("-u", site.url, "-rl", 0, *vein.words(["old", "app/inside", *misses(20)]))
        check({"/old", "/new-place", "/app/inside"} <= set(got.paths), f"findings: {got.paths}")
        same((got.row("/old")["status_code"], got.row("/old")["location"]), (301, "/new-place"), "redirect")


@case
def redirects_to_nowhere(vein):
    """a redirect to a missing page is no finding, a folder without an index page is one"""
    guess = reply("", 301, "Location: /12/", "X-Redirect-By: WordPress")
    there = {**planted("new-place"), "/1": guess, "/12": guess, "/x(2)": reply("", 301, "Location: /x(2"), "/folder": reply("", 301, "Location: /folder/"),
             "/old": reply("", 301, "Location: /new-place"), "/older": reply("", 301, "Location: /new-place"), "/left": reply("", 301, "Location: /secret/page")}
    for flags in ([], ["-na"], ["-x", "POST", "-body", "a=1"]):
        with Site(there) as site:
            got = vein.run("-u", site.url, "-rl", 0, "-nfp", "-ep", "/secret", *flags, *vein.words(["1", "12", "x(2)", "folder", "old", "older", "left", *misses(20)]))
            same(set(got.paths) - {"/new-place"}, {"/folder", "/old", "/older", "/left"}, "findings")
            same([(r.method, r.body) for r in site.asked("/12/")], [("GET", b"")], "requests for a missing target")
            same(len(site.asked("/new-place", "GET")), 1, "requests for a target")
            same(site.asked("/secret/page"), [], "requests for an excluded target")


@case
def redirects_to_another_host(vein):
    """another host gets no request without -fr, and the scan with it"""
    for follow in (False, True):
        with Site(planted("theirs")) as other:
            away = f"http://localhost:{other.port}"
            with Site({**planted("ours"), "/": reply("", 302, f"Location: {away}/"), "/out": reply("", 302, f"Location: {away}/theirs")}) as site:
                got = vein.run("-u", site.url, "-rl", 0, *(["-fr"] if follow else []), *vein.words(["ours", "theirs", "out", *misses(20)]))
                if follow:
                    same([r["url"] for r in got.rows], {f"{away}/theirs"}, "findings")
                else:
                    same([r.target for r in other.log], [], "requests to the other host")
                    same(got.paths, {"/ours", "/out"}, "findings")
                    same(got.row("/out")["location"], f"{away}/theirs", "location")


# TLS and proxies

NAMES = {"vein.test", "api.vein.test", "*.dev.vein.test"}


def secure(vein, version=None):
    """A server context with a fresh self-signed certificate, for one TLS version or any."""
    if not shutil.which("openssl"):
        raise Skipped("openssl is not installed")
    # A file instead of -addext, which not every LibreSSL has.
    config = vein.file("openssl.cnf", "[req]\nprompt=no\ndistinguished_name=name\nx509_extensions=more\n[name]\nCN=vein.test\n"
                       "[more]\nsubjectAltName=DNS:vein.test,DNS:api.vein.test,DNS:*.Dev.vein.test,IP:127.0.0.1\n")
    key, cert = str(vein.dir / "key.pem"), str(vein.dir / "cert.pem")
    made = subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-config", config, "-keyout", key, "-out", cert],
                          capture_output=True, timeout=30)
    check(made.returncode == 0, f"openssl: {made.stderr.decode(errors='replace')[-300:]}")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    if version:
        context.minimum_version = context.maximum_version = version
    return context


@case
def https_self_signed(vein):
    """https works with a self-signed certificate, whose names are reported"""
    if not ssl.HAS_TLSv1_3:
        raise Skipped("this Python has no TLS 1.3")
    with Site(planted("here"), tls=secure(vein, ssl.TLSVersion.TLSv1_3)) as site:
        row = vein.fingerprint("-u", site.url)
        same(row["certificate_names"], NAMES, "certificate names")
        same((row["ip"], row["protocol"], row["title"]), ("127.0.0.1", "HTTP/1.1", "Home"), "fingerprint")
        # Without a scheme, https comes first.
        got = vein.run("-u", f"127.0.0.1:{site.port}", *vein.plain(["here", *misses(30)]))
        same([r["url"] for r in got.rows], {f"{site.url}/here"}, "findings")


@case
def certificates_are_checked(vein):
    """-vc sends nothing to a host with a self-signed certificate"""
    with Site(planted("here"), tls=secure(vein)) as site:
        for target in site.url, f"127.0.0.1:{site.port}":
            process = vein.start("-u", target, "-vc", "-H", "Cookie: sid=secret", *vein.plain(["here"]))
            out, err = process.communicate(timeout=CASE_SECONDS)
            vein.last += "\n" + err.decode(errors="replace")
            same(out, b"", "findings")
        same([r.target for r in site.log], [], "requests")


def refused(vein, *flags, **more):
    """Runs a scan with -vc that has to end because of the certificate."""
    got = vein.run(*flags, "-vc", **more)
    same(got.rows, [], "findings")
    check("its certificate is not trusted" in got.err, "the certificate was not what stopped the scan")


SECRET = ["-H", "Cookie: sid=secret", "-H", "Authorization: Bearer secret"]


@case
def certificates_are_checked_through_proxy(vein):
    """-vc holds behind an http proxy, which never sees a header either way"""
    with tunneled(vein) as proxy:
        for target in "https://vein.test", "vein.test":
            flags = ["-u", target, "-p", proxy.url, *SECRET, *vein.plain(["here"])]
            proxy.behind.log.clear()
            refused(vein, *flags)
            same([r.target for r in proxy.behind.log], [], "requests")
            got = vein.run(*flags)
            same([r["url"] for r in got.rows], {"https://vein.test/here"}, "findings without -vc")
            same({r.headers["Cookie"] for r in proxy.behind.log}, {"sid=secret"}, "cookies without -vc")
        # Falling back to http would show as a GET.
        same({(r.method, r.target) for r in proxy.log}, {("CONNECT", "vein.test:443")}, "what the proxy saw")
        sent = {name for r in proxy.log for name in r.headers}
        check(sent <= {"Host", "User-Agent", "Proxy-Connection"}, f"headers for the proxy: {sent}")


@case
def certificates_are_checked_through_socks(vein):
    """-vc holds behind a socks5 proxy, and nothing goes out unencrypted"""
    with Site(planted("here"), tls=secure(vein)) as site, Socks() as proxy:
        for target in site.url, f"127.0.0.1:{site.port}":
            flags = ["-u", target, "-p", f"socks5://127.0.0.1:{proxy.port}", *SECRET, *vein.plain(["here"])]
            site.log.clear()
            refused(vein, *flags)
            same([r.target for r in site.log], [], "requests")
            got = vein.run(*flags)
            same([r["url"] for r in got.rows], {f"{site.url}/here"}, "findings without -vc")
        # How TLS begins, or nothing when the client gave up before.
        check(set(proxy.log) <= {b"\x16", b""}, f"first bytes of the connections: {set(proxy.log)}")


@case
def good_certificates_are_accepted(vein):
    """-vc scans a host whose certificate is trusted, but not under another name"""
    with Site(planted("here"), tls=secure(vein)) as site:
        trust = trusting(vein, vein.dir / "cert.pem")
        flags = ["-vc", *SECRET, *vein.plain(["here"])]
        got = vein.run("-u", site.url, *flags, **trust)
        same([r["url"] for r in got.rows], {f"{site.url}/here"}, "findings")
        site.log.clear()
        # The certificate is for 127.0.0.1.
        refused(vein, "-u", f"https://localhost:{site.port}", *flags, **trust)
        same([r.target for r in site.log], [], "requests under another name")


def trusting(vein, cert):
    """The environment in which vein's libcurl trusts a certificate. libcurl itself reads no variable
    for that, so a small library gets between the two."""
    if not shutil.which("clang"):
        raise Skipped("clang is not installed, and libcurl can't be told to trust a certificate without it")
    mac = sys.platform == "darwin"
    library = str(vein.dir / "trust.so")
    made = subprocess.run(["clang", "-shared", "-fPIC", "-o", library, vein.file("trust.c", TRUST), *(["-lcurl"] if mac else ["-ldl"])],
                          capture_output=True, timeout=30)
    check(made.returncode == 0, f"clang: {made.stderr.decode(errors='replace')[-300:]}")
    return {"DYLD_INSERT_LIBRARIES" if mac else "LD_PRELOAD": library, "TRUSTED": str(cert)}


TRUST = """
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdlib.h>
enum { CAINFO = 10065 };
int curl_easy_setopt(void *, int, ...);
int curl_multi_add_handle(void *, void *);
#ifdef __APPLE__
static int add(void *multi, void *easy) {
    curl_easy_setopt(easy, CAINFO, getenv("TRUSTED"));
    return curl_multi_add_handle(multi, easy);
}
__attribute__((used, section("__DATA,__interpose"))) static void *swap[] = { add, curl_multi_add_handle };
#else
int curl_multi_add_handle(void *multi, void *easy) {
    int (*real)(void *, void *) = dlsym(RTLD_NEXT, "curl_multi_add_handle");
    curl_easy_setopt(easy, CAINFO, getenv("TRUSTED"));
    return real(multi, easy);
}
#endif
"""


@case
def certificate_names_tls12(vein):
    """certificate names are reported with TLS 1.2 as well"""
    with Site(tls=secure(vein, ssl.TLSVersion.TLSv1_2)) as site:
        same(vein.fingerprint("-u", site.url)["certificate_names"], NAMES, "certificate names")


@case
def http_proxy(vein):
    """-p sends everything through the proxy, which resolves the name"""
    # The proxy answers for a host that doesn't exist, so nothing can get there around it.
    front = {"http://vein.test" + p: a for p, a in {**planted("here"), "/": reply("<title>Behind</title>")}.items()}
    with Site(front) as proxy:
        got = vein.run("-u", "http://vein.test", "-p", proxy.url, "-rl", 0, *vein.words(["here", *misses(30)]))
        same([r["url"] for r in got.rows], {"http://vein.test/here"}, "findings")
        for r in proxy.log:
            check(r.target.startswith("http://vein.test/") and r.headers["Host"] == "vein.test", f"{r.method} {r.target}")


@case
def https_through_proxy(vein):
    """https goes through the proxy in a tunnel, whose headers stay out"""
    with tunneled(vein) as proxy:
        flags = ["-u", "https://vein.test", "-p", proxy.url]
        same(vein.fingerprint(*flags)["webserver"], "inner", "server")
        got = vein.run(*flags, *vein.plain(["here", *misses(30)]))
        same([r["url"] for r in got.rows], {"https://vein.test/here"}, "findings")
        same({(r.method, r.target) for r in proxy.log}, {("CONNECT", "vein.test:443")}, "what the proxy saw")


@case
def body_through_tunnel(vein):
    """the first answer in a tunnel keeps the start of its body"""
    with tunneled(vein) as proxy:
        same(vein.fingerprint("-u", "https://vein.test", "-p", proxy.url)["title"], "Inside", "title")


@contextlib.contextmanager
def tunneled(vein):
    """The proxy that leads to an https server, `behind`, under any name."""
    with Site({**planted("here"), "/": reply("<title>Inside</title>", 200, "Server: inner")}, tls=secure(vein)) as site:
        def tunnel(r):
            return (lambda client: join(client, site.port)) if r.method == "CONNECT" else None
        with Site({"/": None}, missing=tunnel) as proxy:
            proxy.behind = site
            yield proxy


class Socks(Site):
    """A socks5 proxy for local addresses. Its log holds the first byte of every connection."""

    def finish_request(self, client, _):
        client.recv(64)
        client.sendall(b"\5\0")
        asked = client.recv(10, socket.MSG_WAITALL)
        client.sendall(b"\5\0\0\1" + bytes(6))
        self.log.append(client.recv(1, socket.MSG_PEEK))
        join(client, int.from_bytes(asked[8:], "big"), b"")


def join(client, port, hello=b"HTTP/1.1 200 Connected\r\nServer: proxyware\r\n\r\n"):
    """Connects a proxy's client with a local port, until either side is done."""
    with socket.create_connection(("127.0.0.1", port)) as server:
        client.sendall(hello)
        def copy(a, b):
            with contextlib.suppress(OSError):
                while data := a.recv(65536):
                    b.sendall(data)
            with contextlib.suppress(OSError):
                b.shutdown(socket.SHUT_WR)
        back = threading.Thread(target=copy, args=(server, client), daemon=True)
        back.start()
        copy(client, server)
        back.join()


# Stopping

def interrupt(vein, how, ready, rate):
    """Stops a scan once `ready(site, vein)` holds, resumes it, and answers the misses asked for
    twice and all paths of the first run."""
    real = [f"real{i}" for i in range(8)]
    words = [w for i, name in enumerate(real) for w in [name, *misses(400)[i * 50:i * 50 + 50]]]
    saved, found = vein.dir / "vein" / "resume", str(vein.dir / "found.jsonl")
    with Site(planted(*real)) as site:
        flags = ["-u", site.url, "-o", found, *vein.plain(words, "-rl", rate)]
        first = vein.start(*flags)
        while not ready(site, saved):
            check(first.poll() is None and time.monotonic() < vein.deadline, "the scan ended before it could be stopped")
            time.sleep(0.01)
        first.send_signal(how)
        before = vein.finish(first, code=0 if how == signal.SIGINT else -how)
        files = list(saved.glob("*.txt"))
        same(len(files), 1, "saved files")
        early = {r.path for r in site.log}
        check(len(early) < len(words), "nothing was left to resume")
        site.log.clear()
        after = vein.run(*flags, "-resume", files[0])
        written = [r["path"] for r in map(json.loads, pathlib.Path(found).read_text().splitlines())]
        for paths, what in (before.paths + after.paths, "findings of both runs"), (written, "output file"):
            # A crash may repeat what was found since the last save.
            same(paths if how == signal.SIGINT else set(paths), {f"/{r}" for r in real}, what)
        again = {r.path for r in site.log if "miss" in r.path} & early
        check(not files[0].exists(), "the saved file is still there")
        return again, early


@case
def interrupt_and_resume(vein):
    """Ctrl+C saves the progress, and -resume loses and repeats nothing"""
    again, early = interrupt(vein, signal.SIGINT, lambda site, _: len(site.log) > 180, 150)
    check(len(again) < len(early) / 2, f"{len(again)} of {len(early)} finished paths were requested again")


@case
def recursion_goes_on_where_it_pays(vein):
    """-r tries the long lists only where something was found, own lists everywhere, and -resume comes as far"""
    there = {**planted("empty/", "full/", "full/login", "full/swagger-resources", "img/x/"), "/": reply('<title>Home</title><a href="/img/x/">x</a><a href="/empty/">e</a><a href="/full/">f</a>')}
    for stopped in (False, True):
        vein.fresh()
        with Site(there) as site:
            flags = ["-u", site.url, "-rl", 1500 if stopped else 0, "-r", "-aw", vein.file("own.txt", "mine\n")]
            first = vein.start(*flags)
            if stopped:
                while not site.asked("/full/login"):
                    check(first.poll() is None and time.monotonic() < vein.deadline, "the scan ended before it could be stopped")
                    time.sleep(0.01)
                first.send_signal(signal.SIGINT)
            got = vein.finish(first)
            if stopped:
                got.paths += vein.run(*flags, "-resume", next((vein.dir / "vein" / "resume").glob("*.txt"))).paths
            check({"/empty/", "/full/", "/full/login", "/full/swagger-resources"} <= set(got.paths), f"findings: {got.paths}")
            for folder in ("empty", "full", "img/x"):
                check(site.asked(f"/{folder}/mine"), f"/{folder}/ did not get the user's own list")
            check(site.asked("/empty/admin") and not site.asked("/empty/swagger-resources"), "the long lists were tried in an empty folder")
            check(not site.asked("/img/x/admin"), "names were guessed below an asset folder")


@slow
def crash_and_resume(vein):
    """after a crash, -resume continues from the last save"""
    vein.deadline += 60
    interrupt(vein, signal.SIGKILL, lambda _, saved: list(saved.glob("*.txt")), 9)


def main():
    flags = [a for a in sys.argv[1:] if a.startswith("-")]
    binary, *names = [a for a in sys.argv[1:] if not a.startswith("-")] or [""]
    if not os.access(binary, os.X_OK) or os.path.isdir(binary) or set(flags) - {"--slow"}:
        sys.exit("usage: python3 tests/live.py path/to/vein [--slow] [case...]")
    chosen = [c for c in CASES + (SLOW if "--slow" in flags else []) if not names or any(n in c.__name__ for n in names)]
    if not chosen:
        sys.exit("no case has such a name")
    # An exit by signal would leave the temporary directory and a running scan behind.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    failed = skipped = bugs = 0
    began = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="vein-live-") as home:
        vein = Vein(os.path.abspath(binary), home)
        for run in chosen:
            vein.fresh()
            start, why, state = time.monotonic(), "", "ok"
            try:
                run(vein)
            except Skipped as e:
                skipped, state, why = skipped + 1, "SKIP", str(e)
            except Exception as e:
                why = str(e) if isinstance(e, Failed) else repr(e)
                bug = getattr(run, "bug", "")
                if bug:
                    bugs, state, why = bugs + 1, "BUG", f"known: {bug} ({why})"
                else:
                    failed, state = failed + 1, "FAIL"
            else:
                if hasattr(run, "bug"):
                    why = "a known bug that doesn't show here: if it is fixed, replace @known with @case"
            finally:
                vein.stop_all()
            print(f"{state:4} {time.monotonic() - start:5.1f}s  {run.__name__}: {run.__doc__}", flush=True)
            if why:
                print(f"      {why}")
            if state == "FAIL":
                print("\n".join("      | " + line for line in vein.last.splitlines()[-25:]), flush=True)
    print(f"{len(chosen) - failed - skipped - bugs} passed, {failed} failed, {bugs} known bugs, {skipped} skipped in {time.monotonic() - began:.1f}s")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
