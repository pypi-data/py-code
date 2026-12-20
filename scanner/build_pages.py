"""Write the data behind py-code.org's /module/<name>/ and /project/<name>/ pages.

Usage: python3 scanner/build_pages.py dist/api

Reads the project shards and tops.json that build_index.py wrote, and adds:
  api/mod/<crc32(module) % MOD_SHARDS>.json  {module: {"n": importers, "p": [[project, key, downloads, version], ...], "o": bool}}
      projects that import the top-level module (any name under it), and the PyPI projects that
      install it, most downloaded first; "o" is true when the first one's project page covers the module's users
  api/pages.json  which pages are indexable, for the site's robots tags, sitemaps and hub:
      modules: [[module, importers, n_providers], ...]  top MODULES by importing projects
      projects: [[key, downloads], ...]                  top PROJECTS by downloads
      shared:   [[module, importers, [[project, downloads], ...], name_match_key], ...]
                indexable modules that more than one project installs

A wheel's compiled-only module (ujson, pyodbc) is not in own_modules, because the scanner reads
only .py files. So a project whose normalized name matches the module also counts as a provider;
without that, ujson's only provider would be an unrelated package that vendors ujson.py.
"""
import json, os, sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from build_index import REMOVED_STDLIB, STDLIB, crc, dump, norm

# Indexable pages. Raise these once Search Console shows most of them indexed; below the current cut
# most modules are imported by a few dozen packages, so go up in steps.
MODULES = 2000
PROJECTS = 5000
# Fewer shards than idx/: Cloudflare Pages takes at most 20,000 files per deploy.
MOD_SHARDS = 512


def build(api):
    docs = []
    for name in os.listdir(os.path.join(api, "project")):
        with open(os.path.join(api, "project", name)) as f:
            docs.extend(json.load(f).values())
    by_key = {d["key"]: d for d in docs}

    prov = defaultdict(dict)  # module -> {key: doc}
    for d in docs:
        for m in d["own_modules"]:
            prov[m][d["key"]] = d
    with open(os.path.join(api, "tops.json")) as f:
        importers = dict(json.load(f))
    for m in importers:
        d = by_key.get(norm(m))
        if d and not d["own_modules"]:  # compiled-only wheel, or a scan that found no .py modules
            prov[m][d["key"]] = d

    shards = defaultdict(dict)
    for m in set(prov) | set(importers):
        rows = sorted(prov.get(m, {}).values(), key=lambda d: (-d["downloads"], d["key"]))
        shards[f"{crc(m) % MOD_SHARDS:03x}"][m] = {"n": importers.get(m, 0),
                                                   "p": [[d["name"], d["key"], d["downloads"], d["version"]] for d in rows],
                                                   # the top provider's project page lists this module's users
                                                   "o": bool(rows) and rows[0].get("primary_module") == m}
    for shard, obj in shards.items():
        dump(Path(api, "mod", f"{shard}.json"), obj)
    with open(os.path.join(api, "manifest.json")) as f:
        manifest = json.load(f)
    dump(Path(api, "manifest.json"), {**manifest, "mod_shards": MOD_SHARDS})

    # A module page is indexable when its most downloaded provider owns the module: it is named after
    # it, or has it as its primary module and few others ship it. That leaves out names many packages ship by mistake
    # (src, tests, utils) and Python 2 modules nobody installs. Removed stdlib modules always qualify.
    def owned(m):
        if m in REMOVED_STDLIB:
            return True
        top = min(prov[m].values(), key=lambda d: (-d["downloads"], d["key"]), default=None)
        if not top:
            return False
        few = len(prov[m]) <= 20
        # A generic name that many packages ship (config, common) needs a popular project of that name;
        # a primary module counts only for names few packages ship (hermes-agent's main module is utils).
        return (top["key"] == norm(m) and (few or top["downloads"] >= 1_000_000)) or (top.get("primary_module") == m and few)
    cands = sorted(((m, n) for m, n in importers.items() if (m not in STDLIB or m in REMOVED_STDLIB) and owned(m)),
                   key=lambda x: (-x[1], x[0]))[:MODULES]
    modules = [[m, n, len(prov[m])] for m, n in cands]
    shared = []
    for m, n in cands:
        if len(prov[m]) > 1:
            rows = sorted(prov[m].values(), key=lambda d: (-d["downloads"], d["key"]))
            shared.append([m, n, [[d["name"], d["downloads"]] for d in rows[:6]], norm(m) if norm(m) in prov[m] else None])
    projects = [[d["key"], d["downloads"]] for d in sorted(docs, key=lambda d: (-d["downloads"], d["key"]))[:PROJECTS]]
    dump(Path(api, "pages.json"), {"modules": modules, "projects": projects, "shared": shared})
    return modules, projects, shared


if __name__ == "__main__":
    mods, projs, shared = build(sys.argv[1] if len(sys.argv) > 1 else "dist/api")
    print(f"pages.json: {len(mods)} modules (min {mods[-1][1]} importers), {len(projs)} projects "
          f"(min {projs[-1][1]} downloads), {len(shared)} shared module names")
