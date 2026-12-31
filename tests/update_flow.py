"""Real run against the installed interface: an update, then an update that does not start."""
import http.client, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import build_update
COOKIE = ""


def call(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", 8080, timeout=30 if path == "update" else 3)
    c.request(method, "/api/" + path, None if body is None else json.dumps(body), {"X-Nasgui": "1", "Cookie": COOKIE})
    r = c.getresponse()
    return r.status, json.loads(r.read()), r.getheader("Set-Cookie")


def login():
    global COOKIE
    COOKIE = call("POST", "login", {"password": "test-passwort"})[2].split(";")[0]


def wait():
    for _ in range(100):
        time.sleep(1)
        try:
            login()
            info = call("GET", "update")[1]
            if info["last"] and info["last"]["version"] == want:
                return info
        except OSError:
            pass
    sys.exit("FAILED: no result for " + want)


base = build_update.build()
old = 'VERSION = "%s"' % base["version"]
def package(version, extra=""):
    f = dict(base["files"])
    f["nasgui.py"] = f["nasgui.py"].replace(old, 'VERSION = "%s"' % version).replace(
        '    server = Server((', extra + '    server = Server((')
    return build_update.pack(version, f)

login()
assert sys.argv[1] == "update" or call("GET", "session")[1]["language"] == "de"
if sys.argv[1] == "update":
    want = base["version"]
    print("installed:", call("GET", "update")[1]["version"])
    first = dict(base)
    if os.environ.get("OLD"):  # an older version may expect another package format
        with open(os.environ["OLD"]) as f:
            first["format"] = json.load(f)["format"]
    print(call("POST", "update", first)[:2])
    info = wait(); print(info); assert info["version"] == want and info["last"]["ok"]
    print("Display:", call("GET", "display")[1])
    assert call("GET", "session")[1]["language"] == "de"  # the language is kept
    keep, want = want, "99.0"  # passes the trial run but crashes on startup
    print(call("POST", "update", package(want, '    raise RuntimeError("broken start")\n'))[:2])
else:
    keep, want = base["version"], "99.0"  # starts but never answers a request
    print(call("POST", "update", package(want, '    Server.serve_forever = lambda self: time.sleep(999)\n'))[:2])
t0 = time.time()
info = wait(); print(info, "after %d s" % (time.time() - t0))
assert info["version"] == keep and not info["last"]["ok"]
print("update and rollback ok")
