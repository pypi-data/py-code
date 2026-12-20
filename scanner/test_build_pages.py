"""Run: python3 scanner/test_build_pages.py"""
import json, os, sys, tempfile, zlib
sys.path.insert(0, os.path.dirname(__file__))
import build_pages
from build_pages import MOD_SHARDS


def doc(name, dl, own, primary=None):
    key = name.lower().replace("_", "-")
    return key, {"key": key, "name": name, "version": "1", "downloads": dl, "own_modules": own, "primary_module": primary}


with tempfile.TemporaryDirectory() as api:
    docs = dict([doc("python-docx", 5_000_000, ["docx"], "docx"), doc("docx", 50_000, ["docx"], "docx"),
                 doc("ujson", 4_000_000, []), doc("pybricks", 1_000, ["ujson"], "pybricks"),
                 doc("hermes", 100_000, ["utils"], "utils")]
                + [doc(f"u{i}", 10, ["utils"], "utils") for i in range(25)])
    os.makedirs(f"{api}/project")
    json.dump(docs, open(f"{api}/project/0000.json", "w"))
    json.dump({"idx_shards": 4096}, open(f"{api}/manifest.json", "w"))
    json.dump([["docx", 900], ["ujson", 400], ["utils", 800], ["distutils", 300]], open(f"{api}/tops.json", "w"))
    build_pages.build(api)
    pages = json.load(open(f"{api}/pages.json"))
    mods = {m for m, _, _ in pages["modules"]}
    assert mods == {"docx", "ujson", "distutils"}, mods  # utils: shipped by 26 packages, owner not named after it
    mod = lambda m: json.load(open(f"{api}/mod/{zlib.crc32(m.encode()) % MOD_SHARDS:03x}.json"))[m]["p"]
    assert [r[0] for r in mod("ujson")] == ["ujson", "pybricks"]  # compiled-only wheel counts as provider
    assert [r[0] for r in mod("docx")] == ["python-docx", "docx"]
    full = lambda m: json.load(open(f"{api}/mod/{zlib.crc32(m.encode()) % MOD_SHARDS:03x}.json"))[m]
    assert full("docx")["o"] and not full("ujson")["o"]  # ujson's project page has no primary module
    assert json.load(open(f"{api}/mod/{zlib.crc32(b'distutils') % MOD_SHARDS:03x}.json"))["distutils"] == {"n": 300, "p": [], "o": False}
    assert [s[0] for s in pages["shared"]] == ["docx", "ujson"] and pages["shared"][0][3] == "docx"
    assert pages["projects"][0] == ["python-docx", 5_000_000]
    assert json.load(open(f"{api}/manifest.json")) == {"idx_shards": 4096, "mod_shards": MOD_SHARDS}
print("ok")
