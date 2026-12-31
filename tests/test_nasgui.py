import ast, http.client, json, os, re, sys, threading, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devserver
sys.path.insert(0, os.path.join(devserver.ROOT, "tools"))
import build_update

T, app, server = devserver.setup()
# Names of their own, so that no service of this computer is counted or even stopped
app.SERVICES = {k: (label, scripts, ["znt_" + k]) for k, (label, scripts, _) in app.SERVICES.items()}
app.WAIT = {"stop": 0.5, "term": 1, "start": 2, "settle": 0.3}
devserver.put_service(T, "samba.sh", "znt_samba")
threading.Thread(target=server.serve_forever, daemon=True).start()
PORT = server.server_address[1]
COOKIE = ""


def call(method, path, body=None, cookie=None, header=True):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
    head = {"Cookie": COOKIE if cookie is None else cookie}
    if header:
        head["X-Nasgui"] = "1"
    c.request(method, "/api/" + path, None if body is None else json.dumps(body), head)
    r = c.getresponse()
    data = json.loads(r.read())
    c.close()
    return r.status, data, r.getheader("Set-Cookie")


FINISHED = []


def started_append(version):
    FINISHED.append(version)


def conf(name="smb.conf"):
    with open(os.path.join(T, name)) as f:
        return f.read()


def share(**kw):
    s = dict(new=True, name="Test", path=T + "/media/DISK_1/Fotos", comment="", read_only=True,
             browseable=True, guest_ok=False, valid_users=[], force_user="")
    s.update(kw)
    return s


def existing(name, **kw):
    s = next(s for s in call("GET", "shares")[1]["shares"] if s["name"] == name)
    return dict(s, new=False, **kw)


class Tests(unittest.TestCase):
    def setUp(self):
        global COOKIE
        app.FAILS.clear()
        COOKIE = call("POST", "login", {"password": "geheim-123"})[2].split(";")[0]
        with open(T + "/smb.conf", "w") as f:
            f.write(devserver.SMB.format(t=T))
        with open(T + "/extra.conf", "w") as f:
            f.write("[Extern]\n    path = %s/media/DISK_1/Fotos" % T)

    def test_auth(self):
        for path in app.GET:
            self.assertEqual(call("GET", path[5:], cookie="")[0], 401, path)
        for path in app.POST:
            self.assertEqual(call("POST", path[5:], {}, cookie="")[0], 401, path)
            self.assertEqual(call("POST", path[5:], {}, header=False)[0], 403, path)
        for _ in range(5):
            self.assertEqual(call("POST", "login", {"password": "x"})[0], 401)
        self.assertEqual(call("POST", "login", {"password": "geheim-123"})[0], 429)

    def test_no_path_traversal(self):
        c = http.client.HTTPConnection("127.0.0.1", PORT)
        c.request("GET", "/../nasgui.py", headers={"Cookie": COOKIE})
        self.assertEqual(c.getresponse().status, 404)

    def test_read_shares(self):
        d = {s["name"]: s for s in call("GET", "shares")[1]["shares"]}
        self.assertEqual(set(d), {"Daten", "Musik", "Extern"})
        self.assertFalse(d["Daten"]["read_only"])
        self.assertTrue(d["Daten"]["guest_ok"])
        self.assertEqual(d["Musik"]["valid_users"], ["anna", "bernd"])
        self.assertIn("Laute", d["Musik"]["comment"])

    def test_edit_keeps_everything_else(self):
        before = conf()
        st, d, _ = call("POST", "shares/save", existing("Daten", read_only=True))
        self.assertEqual(st, 200, d)
        self.assertEqual(conf(), before.replace("    writeable = yes\n", "    read only = yes\n"))
        self.assertEqual(os.stat(T + "/smb.conf").st_mode & 0o777, 0o640)

    def test_unchanged_save_writes_nothing(self):
        before = conf()
        self.assertEqual(call("POST", "shares/save", existing("Musik"))[1]["message"], "Keine Änderung.")
        self.assertEqual(conf(), before)

    def test_edit_in_include(self):
        before = conf()
        st, d, _ = call("POST", "shares/save", existing("Extern", comment="Bilder"))
        self.assertEqual(st, 200, d)
        self.assertEqual(conf(), before)
        self.assertIn("Fotos\n    comment = Bilder\n", conf("extra.conf"))

    def test_create_and_delete(self):
        before = conf()
        st, d, _ = call("POST", "shares/save", share(path=T + "/media/DISK_1/Neu", create=True, valid_users=["anna"]))
        self.assertEqual(st, 200, d)
        self.assertTrue(os.path.isdir(T + "/media/DISK_1/Neu"))
        self.assertTrue(conf().startswith(before))
        self.assertEqual(call("POST", "shares/save", share())[0], 409)
        self.assertEqual(call("POST", "shares/delete", {"name": "Test"})[0], 200)
        self.assertTrue(os.path.isdir(T + "/media/DISK_1/Neu"))
        self.assertEqual(conf().rstrip(), before.rstrip())

    def test_delete_keeps_next_comment(self):
        call("POST", "shares/delete", {"name": "Daten"})
        self.assertNotIn("[Daten]", conf())
        self.assertIn("# gehoert zu Musik\n[Musik]", conf())
        self.assertEqual(call("POST", "shares/delete", {"name": "global"})[0], 400)

    def test_includes_below_a_share_are_kept(self):
        """OpenPLi puts its include lines at the end of the file, below the share [root]."""
        tail = "\n# user overrides\ninclude = %s/user.conf\n\n# more shares\ninclude = %s/extra.conf\ninclude = %s/empty.conf\n" % (T, T, T)
        for name, text in (("user.conf", "[global]\n    server string = secured\n"), ("empty.conf", ""),
                           ("own.conf", "hide files = /x/\n")):
            with open(os.path.join(T, name), "w") as f:
                f.write(text)
        stock = "[global]\n    workgroup = WORKGROUP\n\n[root]\n    # everything\n    path = %s/media/DISK_1\n    include = %s/own.conf\n" % (T, T)
        with open(T + "/smb.conf", "w") as f:
            f.write(stock + tail)
        # a new parameter must end up in [root], not behind the includes
        self.assertEqual(call("POST", "shares/save", existing("root", comment="Box"))[0], 200)
        self.assertEqual(conf(), stock + "    comment = Box\n" + tail)
        self.assertEqual(call("POST", "shares/delete", {"name": "root"})[0], 200)
        self.assertEqual(conf(), "[global]\n    workgroup = WORKGROUP\n\n" + tail)
        self.assertEqual([s["name"] for s in call("GET", "shares")[1]["shares"]], ["Extern"])

    def test_rejects_bad_input(self):
        before = conf()
        for bad in (dict(name="a]\n[b"), dict(name="global"), dict(comment="x\nroot preexec = id"),
                    dict(comment="x\\"), dict(path="/etc"), dict(path=T + "/media"), dict(path=T + "/media/../bin"),
                    dict(path=T + "/media/%U"), dict(path=T + "/media/DISK_1/fehlt"),
                    dict(path=T + "/media/WEG/x", create=True),
                    dict(valid_users=["a\nb"]), dict(force_user="niemand"), dict(comment=5)):
            self.assertEqual(call("POST", "shares/save", share(**bad))[0], 400, bad)
        self.assertEqual(conf(), before)

    def test_system_device_refused(self):
        app.system_devices, old = lambda: {os.stat(T).st_dev}, app.system_devices
        try:
            self.assertEqual(call("POST", "shares/save", share())[0], 400)
        finally:
            app.system_devices = old

    def test_rollback(self):
        before = conf()
        with open(T + "/bin/testparm", "w") as f:
            f.write("#!/bin/sh\necho kaputt\nexit 1\n")
        os.chmod(T + "/bin/testparm", 0o755)
        try:
            st, d, _ = call("POST", "shares/save", share())
        finally:
            os.unlink(T + "/bin/testparm")
        self.assertEqual(st, 400)
        self.assertIn("wiederhergestellt", d["error"])
        self.assertEqual(conf(), before)

    def test_users(self):
        self.assertEqual(call("POST", "users/save", {"new": True, "name": "carla", "password": "pässwort 1"})[0], 200)
        self.assertEqual(conf("lastpw"), "pässwort 1\n")
        self.assertIn("carla", conf("passwd"))
        self.assertIn("carla", call("GET", "users")[1]["users"])
        self.assertEqual(call("POST", "users/delete", {"name": "carla"})[0], 200)
        for name in ("-x", "a b", "a;id", "Ä", ""):
            self.assertEqual(call("POST", "users/save", {"new": True, "name": name, "password": "12345"})[0], 400)
        self.assertEqual(call("POST", "users/save", {"new": True, "name": "ok", "password": "123\n45"})[0], 400)

    def test_services_do_not_block(self):
        t0 = time.time()
        self.assertEqual(call("POST", "services", {"id": "samba", "action": "restart"})[0], 200)
        self.assertLess(time.time() - t0, 4)
        st, d, _ = call("POST", "services", {"id": "minidlna", "action": "start"})
        self.assertEqual((st, "kaputt" in d["error"]), (500, True))
        self.assertEqual(call("POST", "services", {"id": "samba", "action": "x"})[0], 400)

    def test_service_actions_are_verified(self):
        def act(action):
            return call("POST", "services", {"id": "minisatip", "action": action})[:2]
        def install(cases, trap=""):
            devserver.put_service(T, "minisatip", "znt_minisatip", cases, trap)
        def pids():
            return app.service_pids("minisatip")
        def cleanup():
            for name in ("init.d/minisatip", "bin/znt_minisatip"):  # the process ends without its file
                if os.path.exists(os.path.join(T, name)):
                    os.unlink(os.path.join(T, name))
            self.assertTrue(app.wait_for(lambda: not pids(), 5))
        self.addCleanup(cleanup)
        good = "start) start ;;\nstop) stop ;;\nrestart) stop; start ;;"
        # Like MiniDLNA on OpenPLi 8.3: no restart, stop fails, success is reported nevertheless
        poor = "start) start ;;\nstop) echo not running; exit 1 ;;\n*) echo Usage ;;"
        for cases in (good, poor):
            install(cases)
            self.assertEqual(act("start")[0], 200)
            before = pids()
            self.assertEqual(len(before), 1)
            self.assertEqual(act("restart"), (200, {"message": "minisatip (SAT>IP-Server) wurde neu gestartet."}))
            self.assertEqual((len(pids()), before & pids()), (1, set()))
            self.assertEqual(act("stop")[0], 200)
            self.assertEqual(pids(), set())
            self.assertEqual(act("restart")[0], 200)  # also starts a stopped service
            self.assertEqual(len(pids()), 1)
            self.assertEqual(act("stop")[0], 200)
        # The process ends right after the start, for example because its port is taken
        install("start) start; stop ;;")
        st, d = act("start")
        self.assertEqual((st, "läuft nach dem Start nicht" in d["error"]), (500, True), d)
        # The process ignores every request to end
        install(poor, trap="trap '' TERM")
        self.assertEqual(act("start")[0], 200)
        for action in ("restart", "stop"):
            st, d = act(action)
            self.assertEqual((st, "lässt sich nicht beenden" in d["error"], len(pids())), (500, True, 1), d)

    def test_spindown(self):
        def disk():
            return call("GET", "disks")[1]["disks"][0]
        before = conf("hddsleep.sh")
        self.assertIn("TIMEOUT=600 ", before)
        self.assertEqual(disk()["spindown"], {"minutes": 10, "running": False})
        for minutes, seconds in ((20, 1200), (0, app.NEVER)):
            st, d, _ = call("POST", "disks/spindown", {"dev": "sda", "minutes": minutes})
            self.assertEqual(st, 200, d)
            self.assertEqual(disk()["spindown"], {"minutes": minutes, "running": True})
            self.assertEqual(len(app.spindown_pids()), 1)
            self.assertIn("TIMEOUT=%d " % seconds, conf("hddsleep.sh"))
        # all other lines unchanged, the file stays executable
        rest = lambda t: [l for l in t.split("\n") if not l.startswith("TIMEOUT=")]
        self.assertEqual(rest(conf("hddsleep.sh")), rest(before))
        self.assertEqual(os.stat(T + "/hddsleep.sh").st_mode & 0o777, 0o755)
        after = conf("hddsleep.sh")
        for bad in (1, 4, 721, -5, "10", 10.5, True, None):
            self.assertEqual(call("POST", "disks/spindown", {"dev": "sda", "minutes": bad})[0], 400, bad)
        self.assertEqual(call("POST", "disks/spindown", {"dev": "sdb", "minutes": 10})[0], 404)
        self.assertEqual(conf("hddsleep.sh"), after)

    def test_display_text(self):
        d = app.display
        self.assertEqual(d.pages("192.168.100.48"), ["IP 192.168.", "   100.48"])
        self.assertEqual(d.pages("255.255.255.255"), ["IP 255.255.", "   255.255"])
        self.assertEqual(d.pages("10.0.0.5"), ["10.0.0.5"])
        # every item fits on one screen, even where the unit changes
        for n in (1, 999, 999499, 999600, 999.6e6, 596492820480, 999.6e9, 1.5e12, 22e12):
            self.assertLessEqual(len("Frei: " + d.short_size(n)), 12, n)
        self.assertLessEqual(len("HDD Standby"), 12)
        for used, total, want in ((52e6, 281583616, "RAM:52/282MB"), (152e6, 281583616, "RAM:152/282M"),
                                  (13e9, 16e9, "RAM:13/16GB"), (281583616, 281583616, "RAM:282/282M")):
            self.assertEqual(d.ram_text(used, total), want)
        self.assertRegex(app.display_cpu(), r"^CPU: \d{1,3}%$")
        end = time.time() + 1  # full load on one core must be visible
        while time.time() < end:
            pass
        load = int(app.display_cpu()[5:-1])
        self.assertTrue(80 // os.cpu_count() <= load <= 100, load)
        self.assertEqual([d.short_size(n) for n in (596492820480, 6254592, 1.5e12)], ["596 GB", "6 MB", "1.5 TB"])
        self.assertRegex(d.ip_address(), r"^[\d.]+$|^Kein Netz$")
        self.assertEqual((app.display_disk(), app.display_free()[:6]), ("HDD aktiv", "Frei: "))
        ok = dict(d.DEFAULT)
        self.assertTrue(d.valid(ok))
        for bad in (dict(items=[]), dict(items=["ip", "ip"]), dict(items=["x"]), dict(items="ip"), dict(items=[[]]),
                    dict(seconds=0), dict(seconds=True), dict(enabled=1)):
            self.assertFalse(d.valid(dict(ok, **bad)), bad)

    def test_display_device(self):
        # A regular file below /dev is not a display, and none is ever created
        import importlib.util
        spec = importlib.util.spec_from_file_location("display_raw", app.display.__file__)
        raw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(raw)
        self.assertTrue(raw.is_device("/dev/null"))
        self.assertFalse(raw.is_device(T + "/oled0"))
        raw.DEVICES = [T + "/fehlt"]
        p = raw.Display(lambda: raw.DEFAULT, {})
        p.write("x")
        self.assertFalse(os.path.exists(T + "/fehlt"))

    def test_display_loop(self):
        save = lambda **kw: call("POST", "display", {**app.display.DEFAULT, "seconds": 2, **kw})
        def until(want):
            for _ in range(60):
                if want in conf("oled0"):
                    return True
                time.sleep(0.1)
        password = json.loads(conf("nasgui.json"))["password"]
        self.assertEqual(save(items=["disk", "ram", "cpu", "free"])[0], 200)
        self.assertEqual(json.loads(conf("nasgui.json"))["password"], password)
        class Os:  # record calls without changing the os module of the other tests
            log = []
            def __getattr__(self, name):
                return getattr(os, name)
            def open(self, *a):
                self.log.append("open")
                return os.open(*a)
            def close(self, fd):
                self.log.append("close")
                os.close(fd)
            def write(self, fd, data):
                self.log.append(data)
                return os.write(fd, data)
        app.display.os = fake = Os()
        self.addCleanup(setattr, app.display, "os", os)
        app.start_panel()
        for want in ("HDD aktiv   ", "RAM:", "CPU: ", "Frei: "):
            self.assertTrue(until(want), want)
        self.assertEqual(call("GET", "display")[1]["current"][:6], "Frei: ")
        self.assertEqual(save(items=[], enabled=True)[0], 400)
        self.assertEqual(save(enabled=False)[0], 200)
        time.sleep(0.5)
        self.assertEqual(conf("oled0")[-12:], " " * 12)
        self.assertEqual(call("GET", "display")[1]["current"], "")
        # opened exactly once, never closed, always exactly 12 bytes
        self.assertEqual((fake.log[0], fake.log.count("open"), fake.log.count("close")), ("open", 1, 0))
        self.assertEqual({len(b) for b in fake.log if isinstance(b, bytes)}, {12})

    def test_translations_complete(self):
        """Every text is translated, no translation is unused, placeholders match."""
        src = os.path.join(devserver.ROOT, "nasgui")
        used, loose = {v[0] for v in app.SERVICES.values()}, []
        for name in ("nasgui.py", "updater.py", "display.py"):
            tree = ast.parse(open(os.path.join(src, name), encoding="utf-8").read())
            skip = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
                    and n.body and isinstance(n.body[0], ast.Expr)}
            for n in ast.walk(tree):
                if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr" and isinstance(n.args[0], ast.Constant):
                    used.add(n.args[0].value)
                    skip.add(id(n.args[0]))
            loose += [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                      and id(n) not in skip and re.search("[äöüßÄÖÜ„]", n.value)]
        same = {"NFS"}
        self.assertEqual(loose, [])
        self.assertEqual(used - same, set(app.lang.EN))
        for de, en in app.lang.EN.items():
            self.assertEqual(re.findall("%.", de), re.findall("%.", en), de)

        js = open(os.path.join(src, "static/i18n.js"), encoding="utf-8").read()
        en = json.loads(js[js.index("const EN = ") + 11:js.index("};") + 1])
        code = open(os.path.join(src, "static/app.js"), encoding="utf-8").read()
        html = open(os.path.join(src, "static/index.html"), encoding="utf-8").read()
        keys = {json.loads(m) for m in re.findall(r'\bt\(("(?:[^"\\]|\\.)*")', code)}
        keys |= set(re.findall('data-t="([^"]+)"', html))
        keys |= set(re.findall(r'\w+: \["([^"]+)", \w+\]', code[code.index("const pages"):code.index("async function refresh")]))
        self.assertEqual(keys, set(en))
        for a, b in en.items():
            self.assertEqual(sorted(re.findall(r"\{\d\}", a)), sorted(re.findall(r"\{\d\}", b)), a)
        for text in list(en.values()) + list(app.lang.EN.values()):
            self.assertNotRegex(text, "[äöüßÄÖÜ„]")

    def test_all_services_in_both_languages(self):
        """Names such as NFS are the same in both languages and have no translation."""
        added = []
        def cleanup():
            app.lang.use("de")
            for path in added:
                os.unlink(path)
        self.addCleanup(cleanup)
        for label, scripts, names in app.SERVICES.values():
            path = os.path.join(T, "init.d", scripts[0])
            if not os.path.exists(path):
                devserver.put_service(T, scripts[0], names[0])
                added += [path, os.path.join(T, "bin", names[0])]
        for code in app.lang.LANGUAGES:
            app.lang.use(code)
            st, d, _ = call("GET", "services")
            self.assertEqual((st, len(d.get("services", []))), (200, len(app.SERVICES)), d)
            for key in app.SERVICES:
                if key not in ("samba", "minidlna"):  # these two have stubs of their own
                    st, d, _ = call("POST", "services", {"id": key, "action": "start"})
                    self.assertEqual(st, 200, d)

    def test_minisatip_is_only_listed_when_installed(self):
        path = os.path.join(T, "init.d", "minisatip")
        found = lambda: {s["id"]: s for s in call("GET", "services")[1]["services"]}.get("minisatip")
        self.assertIsNone(found())
        self.assertEqual(call("POST", "services", {"id": "minisatip", "action": "start"})[0], 400)
        with open(path, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        self.addCleanup(os.unlink, path)
        real = app.running_names
        self.addCleanup(setattr, app, "running_names", real)
        for names in (set(), {"znt_minisatip"}):
            app.running_names = lambda: names
            self.assertEqual(found(), {"id": "minisatip", "label": "minisatip (SAT>IP-Server)", "running": bool(names)})

    def test_status_names_the_release(self):
        d = call("GET", "status")[1]
        self.assertEqual((d["version"], d["release"]), (app.VERSION, app.RELEASE))

    def test_home_screen_icons(self):
        def get(path):
            c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=15)
            c.request("GET", path)  # without login: phones fetch these on their own
            r = c.getresponse()
            data = r.read()
            c.close()
            return r.status, r.getheader("Content-Type"), data
        page = get("/")[2].decode()
        links = dict(re.findall(r'<link rel="(apple-touch-icon|manifest)" href="([^"]+)"', page))
        st, ctype, data = get("/" + links["manifest"])
        self.assertEqual((st, ctype.split(";")[0]), (200, "application/manifest+json"))
        found = {(i["src"], i["sizes"]) for i in json.loads(data)["icons"]}
        self.assertEqual(len(found), 2)
        for path, sizes in found | {("/" + links["apple-touch-icon"], "180x180")}:
            st, ctype, data = get(path)
            self.assertEqual((st, ctype, data[:8]), (200, "image/png", b"\x89PNG\r\n\x1a\n"), path)
            self.assertEqual("%dx%d" % (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")), sizes)

    def test_language(self):
        self.addCleanup(app.lang.use, "de")
        self.assertEqual(call("GET", "session", cookie="")[1]["language"], "de")
        self.assertEqual(call("POST", "language", {"language": "fr"})[0], 400)
        self.assertEqual(call("POST", "language", {"language": "en"})[1]["message"], "The language is now English.")
        self.assertEqual(json.loads(conf("nasgui.json"))["language"], "en")
        self.assertEqual(call("POST", "shares/save", share(path="/etc"))[1]["error"].split(" /")[0], "The folder must be below")
        self.assertEqual(call("POST", "update", {})[1]["error"], "This is not a ZapNAS update.")
        self.assertIn("Samba (Windows shares)", [s["label"] for s in call("GET", "services")[1]["services"]])
        self.assertEqual((app.display_disk(), app.display_free()[:6]), ("HDD active", "Free: "))
        for text in ("HDD active", "No network", "Free: 999 GB"):
            self.assertLessEqual(len(text), app.display.WIDTH)
        app.load_config()  # survives a restart
        self.assertEqual(app.lang.current, "en")
        self.assertEqual(call("POST", "language", {"language": "de"})[1]["message"], "Die Sprache ist jetzt Deutsch.")

    def test_update(self):
        good, pack = build_update.build(), build_update.pack
        files = good["files"]
        def variant(version="99.0", **kw):
            f = {**files, "nasgui.py": files["nasgui.py"].replace('VERSION = "%s"' % good["version"], 'VERSION = "99.0"')}
            f.update({k.replace("__", "/"): v for k, v in kw.items()})
            return pack(version, {k: v for k, v in f.items() if v is not None})
        app.start_finisher = started_append
        FINISHED.clear()
        def tree():
            return {n: conf("app/" + n) for n in files}
        before = tree()
        broken = dict(variant(), sha256="0" * 64)
        traversal = pack("99.0", {**files, "../boese.py": "x"})
        absolute = pack("99.0", {**files, "/etc/x.sh": "x"})
        nofile = variant(); nofile = pack("99.0", {k: v for k, v in nofile["files"].items() if k != "smbconf.py"})
        syntax = pack("99.0", {**files, "smbconf.py": "def ("})
        crash = pack("99.0", {**files, "smbconf.py": "import gibtsnicht"})
        for bad, text in ((None, "kein ZapNAS"), ({}, "kein ZapNAS"), (broken, "Prüfsumme"), (traversal, "Dateiname"),
                          (absolute, "Dateiname"), (nofile, "smbconf.py"), (syntax, "Python dieser Box"),
                          (crash, "Probelauf"), (variant("98.0"), "Probelauf"), (pack("1;x", files), "Versionsnummer")):
            st, d, _ = call("POST", "update", bad or {})
            self.assertEqual(st, 400, text)
            self.assertIn(text, d["error"])
            self.assertEqual(tree(), before)
            self.assertFalse(os.path.exists(T + "/app.new"))
        self.assertEqual(FINISHED, [])
        self.assertEqual(call("POST", "update", variant(), cookie="")[0], 413)  # not even read without a login
        st, d, _ = call("POST", "update", variant())
        self.assertEqual((st, d.get("version"), FINISHED), (200, "99.0", ["99.0"]), d)
        self.assertIn('VERSION = "99.0"', conf("app/nasgui.py"))
        self.assertIn('VERSION = "%s"' % good["version"], conf("app.old/nasgui.py"))
        self.assertEqual(os.stat(T + "/init.d/nasgui").st_mode & 0o777, 0o755)
        self.assertEqual(call("POST", "update", variant())[0], 409)
        app.UPDATING.clear()

    def test_smart(self):
        d = app.parse_smart(devserver.SMART)
        self.assertEqual(d["health"], "PASSED")
        self.assertEqual([a["raw"] for a in d["attributes"]], ["0", "36 (Min/Max 14/50)", "8"])
        self.assertEqual(call("GET", "smart?dev=../sda")[0], 404)

    def test_status_logs_power(self):
        d = call("GET", "status")[1]
        self.assertGreater(d["mem_total"], d["mem_used"])
        # one second of full load on one core must show up in the CPU counters
        end = time.time() + 1
        while time.time() < end:
            pass
        now = call("GET", "status")[1]["cpu"]
        busy, total = now["busy"] - d["cpu"]["busy"], now["total"] - d["cpu"]["total"]
        self.assertTrue(80 <= busy <= total, (busy, total))
        self.assertIn("Testeintrag", call("GET", "logs")[1]["text"])
        self.assertEqual(call("GET", "logs?name=/etc/shadow")[0], 404)
        call("POST", "power", {"action": "reboot"})
        time.sleep(1.5)
        self.assertEqual(conf("init-level"), "6\n")

    def test_z_password(self):
        self.assertEqual(call("POST", "password", {"old": "falsch", "new": "neues-pw-1"})[0], 403)
        self.assertEqual(call("POST", "password", {"old": "geheim-123", "new": "kurz"})[0], 400)
        self.assertEqual(call("POST", "password", {"old": "geheim-123", "new": "neues-pw-1"})[0], 200)
        self.assertEqual(call("GET", "status")[0], 401)
        self.assertEqual(os.stat(T + "/nasgui.json").st_mode & 0o777, 0o600)


unittest.main(verbosity=1)
