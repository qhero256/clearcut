"""Reglas de edición del proyecto. Todas las pruebas: scripts/probar.sh"""
import json, os, random, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "AutoSuite"))
from studio.model import Clip, History, Project, Strangers, clip_from_dict, local, server


def proyecto(n=4):
    p = Project.new()
    for i in range(n):
        p.append_main(Clip(path=f"/v{i}.mp4", dur=5, src_in=2, media_dur=20, has_audio=True))
    return p


def sin_solapes(p):
    return all(a.end <= b.start + 1e-3 for t in p.tracks for a, b in zip(t.clips, t.clips[1:]))


class Modelo(unittest.TestCase):
    def test_partir_conserva_todo(self):
        for rev in (False, True):
            p = proyecto(1); c = p.main.clips[0]; c.reverse = rev
            antes = [c.source_time(r) for r in (0.5, 1.5, 3.5, 4.5)]
            b = p.split(c, 2)
            self.assertAlmostEqual(c.dur + b.dur, 5)
            despues = [c.source_time(0.5), c.source_time(1.5), b.source_time(1.5), b.source_time(2.5)]
            for x, y in zip(antes, despues):
                self.assertAlmostEqual(x, y, places=6)

    def test_recorte_no_pasa_del_archivo_ni_del_vecino(self):
        p = proyecto(2); a, b = p.main.clips
        p.trim(a, True, -50); self.assertGreaterEqual(a.start, 0)
        p.trim(a, False, 99); self.assertLessEqual(a.end, b.start + 1e-6)
        p.trim(b, False, 999); self.assertAlmostEqual(b.dur, 18, places=3)
        p.trim(a, False, 99, ripple=True); self.assertAlmostEqual(a.dur, 18, places=3)
        self.assertTrue(sin_solapes(p))

    def test_borrar_con_y_sin_hueco(self):
        p = proyecto(3); p.remove([p.main.clips[1]]); self.assertEqual(p.duration, 15)
        p = proyecto(3); p.remove([p.main.clips[1]], ripple=True); self.assertEqual(p.duration, 10)

    def test_insertar_velocidad_y_silencios(self):
        p = proyecto(3); p.insert_main(Clip(kind="image", dur=3), 5.4); self.assertEqual(p.duration, 18)
        self.assertTrue(sin_solapes(p))
        p.set_speed(p.main.clips[0], 0.5); self.assertTrue(sin_solapes(p)); self.assertEqual(p.main.clips[0].dur, 10)
        c = p.main.clips[-1]; fin = p.duration
        n = p.cut_segments(c, [(0, 3), (4, 5), (6, 99)])
        self.assertEqual([round(x.src_in, 2) for x in n], [2, 4, 6]); self.assertAlmostEqual(fin - p.duration, 2)

    def test_deshacer(self):
        p = proyecto(2); h = History(p); ids = [c.id for c in p.clips()]
        p.split(p.main.clips[0], 2); self.assertTrue(h.commit(p)); self.assertFalse(h.commit(p))
        p = h.undo(); self.assertEqual([c.id for c in p.clips()], ids); self.assertEqual(len(h.redo().main.clips), 3)

    def test_guardar_abrir_y_mover_carpeta(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(d + "/a"); open(d + "/a/v.mp4", "w").close()
            p = Project.new("9:16"); p.append_main(Clip(path=d + "/a/v.mp4", keys={"x": [[0, 0, "suave"], [1, .5, "lineal"]]}))
            p.save(d + "/a/p.clearcut"); os.rename(d + "/a", d + "/b")
            q = Project.load(d + "/b/p.clearcut")
            self.assertEqual(os.path.normpath(q.main.clips[0].path), os.path.normpath(d + "/b/v.mp4")); self.assertEqual(q.main.clips[0].value("x", .5), .25)
            self.assertEqual((q.width, q.height), (1080, 1920))

    def test_archivo_ajeno_hostil(self):
        base = Project.new().to_dict()
        malo = {"kind": "video", "path": "http://malo/x", "mask": "rtsp://x", "scale": 1e99, "speed": float("nan"), "dur": -5,
                "crop": [1, 1, 1, 1], "keys": {"x": [["a", 1]], "__class__": [[0, 0, "x"]], "y": [[0, 1e9, "zzz"]]},
                "words": [1, 2], "id": "x", "raro": 1, "volume": True, "text": 5, "w": float("inf")}
        base["tracks"][0]["clips"] = [malo]; base["width"] = 10 ** 9; base["fps"] = 0
        p = Project.from_dict(base); c = p.main.clips[0]
        self.assertEqual((c.scale, c.speed, c.crop, c.words, c.text), (20, 1, [0] * 4, [], ""))
        with tempfile.TemporaryDirectory() as d:        # al abrirlo se quitan las direcciones: la app no se conecta a nada
            base["media"] = ["http://malo/x", "//nas/v/a.mp4"]
            base["tracks"][0]["clips"] = [malo, malo | {"path": "//nas/v/a.mp4", "mask": "\\\\otro\\x"}]
            with open(d + "/p.clearcut", "w", encoding="utf-8") as o: json.dump(base, o)
            for conocidos, faltan in (([], ["nas", "otro"]), (["nas"], ["otro"])):     # ni se conecta ni se pierde el enlace: se pregunta
                with self.assertRaises(Strangers) as e: Project.load(d + "/p.clearcut", conocidos)
                self.assertEqual(e.exception.names, faltan)
            q = Project.load(d + "/p.clearcut", ["nas", "otro"])
            self.assertEqual([(x.path, x.mask) for x in q.clips()] + q.media, [("", ""), ("//nas/v/a.mp4", "\\\\otro\\x"), "//nas/v/a.mp4"])
            open(d + "/a.mp4", "w").close()             # el archivo está junto al proyecto: no hace falta el otro equipo
            base["tracks"][0]["clips"] = [{"kind": "video", "path": "//nas/v/a.mp4"}]; base["rel"] = {"//nas/v/a.mp4": "a.mp4"}
            with open(d + "/p.clearcut", "w", encoding="utf-8") as o: json.dump(base, o)
            self.assertEqual(next(Project.load(d + "/p.clearcut").clips()).path, os.path.join(d, "a.mp4"))
        for x, eq in (("/\\malo\\c\\x.mp4", "malo"), ("\\/malo/c", "malo"), ("//MALO/c", "malo"), ("\\\\?\\UNC\\malo\\c", ""),
                      ("\\\\.\\pipe\\x", ""), ("\\??\\UNC\\malo\\c", "")):
            self.assertEqual((server(x), local(x, ["nas"])), (eq, ""), x)
        self.assertEqual((local("/a/b.mp4"), local("C:\\v\\a.mp4"), server("/a/b")), ("/a/b.mp4", "C:\\v\\a.mp4", ""))
        base["tracks"][0]["clips"] = [malo]
        self.assertEqual(c.keys, {"y": [[0, 5, "suave"]]}); self.assertEqual((p.width, p.fps), (7680, 5)); self.assertEqual(c.w, 1)
        for x in ({}, [], {"app": "ClearCut", "version": 99}, {"app": "ClearCut", "version": "1"}):
            with self.assertRaises(ValueError): Project.from_dict(x)
        with self.assertRaises(ValueError): clip_from_dict({"kind": "exec"})

    def test_azar(self):
        """1200 operaciones al azar: nunca hay solapes, duraciones negativas ni tiempos fuera del archivo."""
        r = random.Random(7); p = proyecto(5); h = History(p)
        for n in range(1200):
            cs = [c for c in p.clips()]
            if not cs: p = proyecto(3); h = History(p); continue
            c = r.choice(cs); t = r.uniform(0, p.duration + 3); op = r.randrange(8); rip = r.random() < .5
            if op == 0: p.split(c, t)
            elif op == 1: p.trim(c, r.random() < .5, t, rip)
            elif op == 2 and len(cs) > 3: p.remove([c], rip)
            elif op == 3: p.set_speed(c, r.uniform(.1, 5), rip)
            elif op == 4: p.insert_main(Clip(path="/z", dur=r.uniform(.5, 4), media_dur=9), t)
            elif op == 5: p.place(Clip(kind=r.choice(["text", "audio", "video"]), start=t, dur=2), r.choice(p.tracks))
            elif op == 6: c.add_key("x", r.uniform(0, c.dur), r.random()); c.reverse = r.random() < .2
            elif op == 7: h.commit(p); p = h.undo() or p
            if n % 5 == 0: h.commit(p)
            self.assertTrue(sin_solapes(p), (n, op))
            for c in p.clips():
                self.assertGreater(c.dur, 0); self.assertGreaterEqual(c.start, -1e-6)
                if c.media_dur: self.assertLessEqual(c.src_in + c.dur * c.speed, c.media_dur + .3 * max(1, c.speed), (n, op))
        json.dumps(p.to_dict())


if __name__ == "__main__":
    unittest.main()
