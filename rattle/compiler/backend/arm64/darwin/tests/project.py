# SPDX-License-Identifier: Apache-2.0
"""project.py: a small AnTT project for `antt nf`, with the parts of this crate that compute the bytes of files."""
import json, os, subprocess
crate = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
rattle = os.path.realpath(f"{crate}/../../../.."); antt = os.environ["ANTT"]
semantics = [("RattleIeee", "ieee"), ("RattleIntegers", "integers"), ("RattleLanguage", "language")]

def lay(at, name, text, *copies):
    """The project in the folder `at`, with a module `name` beside copies of others: (crate, its path, the module's path)."""
    mounts = {"std": f"{rattle}/../antt/lib", "native": f"{rattle}/../antt/lib/native", "RattleLemmas": f"{rattle}/compiler/lemmas",
              **{n: f"{rattle}/logic/semantics/{p}" for n, p in semantics}}
    modules = {("arm64_darwin", f"specs/{name}"): text}
    for owner, path, file in copies: modules[owner, path] = open(f"{rattle}/{file}").read()
    order = ["base", "link", "macho_image", "arm64_darwin"]; owners = [o for o in order if o in {o for o, _ in modules}]
    for (owner, path), text in modules.items():
        src = f"{at}/{owner}/src"; parent = src
        os.makedirs(os.path.dirname(f"{src}/{path}"), exist_ok=True); open(f"{src}/{path}.antt", "w").write(text)
        for part in path.split("/"):
            to = f"{src}/Lib.antt" if parent == src else parent + ".antt"; line = f"pub mod {part}\n"
            if not os.path.exists(to) or line not in open(to).readlines(): open(to, "a").write(line)
            parent += f"/{part}"
        below = {f"Rattle.{o}": f"../{o}" for o in owners[:owners.index(owner)]}
        json.dump({"name": owner, "mounts": {**mounts, **below, f"Rattle.{owner}": "."},
                   "native-extensions": ["nat", "char", "string"]}, open(f"{at}/{owner}/antt-project.json", "w"))
    return f"{at}/arm64_darwin/src/specs/{name}.antt"

darwin = "compiler/backend/arm64/darwin"
MACHO = ("arm64_darwin", "specs/MachO", f"{darwin}/specs/MachO.antt")
IMAGE = [("macho_image", "specs/Writing", "compiler/backend/macho/image/specs/Writing.antt")]
WRITING = [MACHO, *IMAGE, ("arm64_darwin", "specs/Writing", f"{darwin}/specs/Writing.antt"),
           ("base", "specs/Text", "compiler/base/specs/Text.antt"),
           ("link", "specs/Internal/Bytes", "compiler/backend/link/specs/Internal/Bytes.antt")]
WORDS = [("arm64_darwin", "specs/Lemmas/Words", f"{darwin}/lemmas/Words.antt")]

def normal(module, name, *more):
    """What `name` computes to: whether it did, and the text."""
    r = subprocess.run([antt, "nf", *more, module, name], capture_output=True, text=True)
    return r.returncode == 0, r.stdout if r.returncode == 0 else r.stdout + r.stderr
