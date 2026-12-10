"""Minimal S-expression reader/writer and KiCad symbol-library helpers.

Used by gen_pdu.py to copy official KiCad 9 library symbols into the
generated schematic (KiCad embeds a copy of every used symbol in lib_symbols).
"""
import math
import os
import re

KICAD_SYM_DIR = r"C:\Program Files\KiCad\9.0\share\kicad\symbols"


class Sym(str):
    """Unquoted atom."""


def tokenize(text):
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c == "(" or c == ")":
            yield c
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while text[j] != '"':
                if text[j] == "\\":
                    buf.append(text[j:j + 2])
                    j += 2
                else:
                    buf.append(text[j])
                    j += 1
            yield ("STR", "".join(buf))
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in " \t\r\n()":
                j += 1
            yield Sym(text[i:j])
            i = j


def parse(text):
    stack = [[]]
    for tok in tokenize(text):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            lst = stack.pop()
            stack[-1].append(lst)
        elif isinstance(tok, tuple):
            stack[-1].append(tok[1])  # plain str = quoted string
        else:
            stack[-1].append(tok)
    return stack[0][0]


def dump(e, indent=0):
    pad = "\t" * indent
    if isinstance(e, list):
        simple = all(not isinstance(x, list) for x in e)
        if simple or len(e) <= 1:
            return pad + "(" + " ".join(atom(x) for x in e) + ")"
        out = pad + "(" + " ".join(atom(x) for x in e if not isinstance(x, list))
        # keep head atoms on first line, then children
        heads = []
        rest = []
        seen_list = False
        for x in e:
            if isinstance(x, list):
                seen_list = True
            (rest if seen_list else heads).append(x)
        out = pad + "(" + " ".join(atom(x) for x in heads)
        for x in rest:
            if isinstance(x, list):
                out += "\n" + dump(x, indent + 1)
            else:
                out += " " + atom(x)
        out += "\n" + pad + ")"
        return out
    return pad + atom(e)


def atom(x):
    if isinstance(x, list):
        return dump(x)
    if isinstance(x, Sym):
        return str(x)
    if isinstance(x, (int, float)):
        return fmt(x)
    return '"' + str(x).replace('"', '\\"') + '"' if '\\' not in str(x) else '"' + str(x) + '"'


def fmt(v):
    if isinstance(v, int):
        return str(v)
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def find(e, key):
    return [x for x in e if isinstance(x, list) and x and x[0] == key]


def find1(e, key):
    r = find(e, key)
    return r[0] if r else None


_lib_cache = {}


def load_lib(lib):
    if lib not in _lib_cache:
        with open(os.path.join(KICAD_SYM_DIR, lib + ".kicad_sym"), encoding="utf-8") as f:
            tree = parse(f.read())
        _lib_cache[lib] = {x[1]: x for x in find(tree, "symbol")}
    return _lib_cache[lib]


def flat_symbol(lib, name):
    """Return the symbol sexpr with 'extends' resolved, named 'lib:name'."""
    syms = load_lib(lib)
    s = syms[name]
    ext = find1(s, "extends")
    if ext is None:
        out = deepcopy(s)
    else:
        parent = flat_symbol(lib, ext[1])  # already renamed lib:parent
        pname = ext[1]
        out = [Sym("symbol"), name]
        child_props = {p[1]: p for p in find(s, "property")}
        for x in parent[2:]:
            if isinstance(x, list) and x[0] == "property" and x[1] in child_props:
                out.append(deepcopy(child_props.pop(x[1])))
            elif isinstance(x, list) and x[0] == "symbol":
                y = deepcopy(x)
                y[1] = y[1].replace(pname + "_", name + "_", 1)
                out.append(y)
            else:
                out.append(deepcopy(x))
        # child-only properties go after the last property
        idx = max(i for i, x in enumerate(out) if isinstance(x, list) and x[0] == "property")
        for p in child_props.values():
            idx += 1
            out.insert(idx, deepcopy(p))
    out[1] = lib + ":" + name
    # sub-unit names must NOT carry the lib prefix
    return out


def deepcopy(e):
    if isinstance(e, list):
        return [deepcopy(x) for x in e]
    return e


def pins(flat):
    """{number: (x, y, angle, name, etype)} in library coordinates (y up)."""
    res = {}
    for unit in find(flat, "symbol"):
        for p in find(unit, "pin"):
            at = find1(p, "at")
            num = find1(p, "number")[1]
            nm = find1(p, "name")[1]
            res[num] = (float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0, nm, str(p[1]))
    return res


def xform(px, py, rot):
    """Library pin offset -> schematic offset (schematic y is down)."""
    a = math.radians(rot)
    x = px * math.cos(a) - py * math.sin(a)
    y = px * math.sin(a) + py * math.cos(a)
    return round(x, 4), round(-y, 4)
