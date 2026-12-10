"""Generate the CubeSat PDU KiCad 9 hierarchical schematic.

The .kicad_sch files are written as native KiCad 9 S-expression files.
Every symbol is copied from the official KiCad 9.0 symbol libraries
(lib_symbols section), so the files open and edit normally in Eeschema.
Pin coordinates come from the library pin data, so wires end exactly on pins.
Connectivity is then checked independently with kicad-cli (netlist + ERC).

Usage:  python gen_pdu.py <output_dir>
"""
import json
import os
import sys
import uuid as _uuid

import kisexpr as K

PROJECT = "CubeSat_PDU"
DATE = "2026-12-10"
REV = "1.0"
COMPANY = "Educational design - NOT flight qualified"

NS = _uuid.UUID("6f1c3a52-6a40-4c1b-9a8e-3b9d1c2e7f10")


def uid(*parts):
    """Deterministic UUIDs so regenerating gives stable files."""
    return str(_uuid.uuid5(NS, "/".join(str(p) for p in parts)))


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def f(v):
    return K.fmt(float(v))


FONT = "(effects (font (size 1.27 1.27))%s)"


def eff(justify=None, hide=False, size=1.27, bold=False):
    j = ""
    if bold:
        j = ""
    s = "(effects (font (size %s %s)%s)" % (f(size), f(size), " (bold yes)" if bold else "")
    if justify:
        s += " (justify %s)" % justify
    if hide:
        s += " (hide yes)"
    return s + ")"


ROOT_UUID = uid("root")


class Part:
    def __init__(self, sheet, lib_id, ref, value, x, y, rot, mirror, flat, fields):
        self.sheet, self.lib_id, self.ref, self.value = sheet, lib_id, ref, value
        self.x, self.y, self.rot, self.mirror = x, y, rot, mirror
        self.flat, self.fields = flat, fields
        self.pin_data = K.pins(flat)

    def p(self, num):
        px, py, _, _, _ = self.pin_data[str(num)]
        if self.mirror:
            px = -px
        dx, dy = K.xform(px, py, self.rot)
        return (round(self.x + dx, 4), round(self.y + dy, 4))


class Sheet:
    def __init__(self, key, filename, title, paper="A4", page="1"):
        self.key, self.filename, self.title, self.paper, self.page = key, filename, title, paper, page
        self.parts, self.wires, self.labels, self.hlabels = [], [], [], []
        self.texts, self.rects, self.sheets, self.polys = [], [], [], []
        self.libs = {}
        self.pwr_count = 0
        self.extra_junctions = []
        self.path = "/" + ROOT_UUID if key == "root" else None

    # ---- placement helpers -------------------------------------------------
    def part(self, lib, name, ref, value, x, y, rot=0, mirror=False, fp=None,
             ref_at=None, val_at=None, fields=None, ref_just=None, val_just=None, show_fields=()):
        flat = K.flat_symbol(lib, name)
        lib_id = lib + ":" + name
        self.libs[lib_id] = flat
        props = {p[1]: p[2] for p in K.find(flat, "property")}
        flds = {
            "Reference": ref,
            "Value": value,
            "Footprint": fp if fp is not None else props.get("Footprint", ""),
            "Datasheet": props.get("Datasheet", ""),
            "Description": props.get("Description", ""),
        }
        if fields:
            flds.update(fields)
        pt = Part(self, lib_id, ref, value, x, y, rot, mirror, flat, flds)
        pt.ref_at, pt.val_at = ref_at, val_at
        pt.ref_just, pt.val_just = ref_just, val_just
        pt.show_fields = show_fields
        self.parts.append(pt)
        return pt

    def gnd(self, x, y):
        self.pwr_count += 1
        ref = "#PWR%s%02d" % (self.page, self.pwr_count)
        return self.part("power", "GND", ref, "GND", x, y, ref_at=(x, y + 6.35), val_at=(x, y + 4.4))

    def pwr_flag(self, x, y, rot=0):
        self.pwr_count += 1
        ref = "#FLG%s%02d" % (self.page, self.pwr_count)
        return self.part("power", "PWR_FLAG", ref, "PWR_FLAG", x, y, rot=rot,
                         ref_at=(x, y - 1.9), val_at=(x, y - 4.2))

    def wire(self, *pts):
        for a, b in zip(pts, pts[1:]):
            if a != b:
                self.wires.append((a, b))

    def label(self, name, x, y, rot=0):
        self.labels.append((name, x, y, rot))

    def hlabel(self, name, x, y, rot, shape):
        self.hlabels.append((name, x, y, rot, shape))

    def text(self, s, x, y, size=1.27, bold=False):
        self.texts.append((s, x, y, size, bold))

    def rect(self, x1, y1, x2, y2, title=None):
        self.rects.append((x1, y1, x2, y2))
        if title:
            self.text(title, x1 + 1.27, y1 + 1.27, size=1.5, bold=True)

    def poly(self, *pts):
        self.polys.append(pts)

    # ---- connectivity sanity: auto junctions ------------------------------
    def junctions(self):
        cnt = {}
        for a, b in self.wires:
            for p in (a, b):
                cnt[p] = cnt.get(p, 0) + 1
        pinpts = set()
        for pt in self.parts:
            for n in pt.pin_data:
                pinpts.add(pt.p(n))
        for p in list(cnt):
            if p in pinpts:
                cnt[p] += 1
        # a wire end landing on the middle of another wire also needs a dot
        for (a, b) in self.wires:
            for p in list(cnt):
                if p in (a, b):
                    continue
                if a[0] == b[0] == p[0] and min(a[1], b[1]) < p[1] < max(a[1], b[1]):
                    cnt[p] += 2
                if a[1] == b[1] == p[1] and min(a[0], b[0]) < p[0] < max(a[0], b[0]):
                    cnt[p] += 2
        return sorted(p for p, c in cnt.items() if c >= 3) + self.extra_junctions

    # ---- output -------------------------------------------------------------
    def render(self, comments=()):
        o = []
        o.append("(kicad_sch")
        o.append('\t(version 20250114)\n\t(generator "eeschema")\n\t(generator_version "9.0")')
        o.append("\t(uuid %s)" % q(self.uuid))
        o.append('\t(paper "%s")' % self.paper)
        tb = '\t(title_block\n\t\t(title %s)\n\t\t(date "%s")\n\t\t(rev "%s")\n\t\t(company %s)' % (
            q(self.title), DATE, REV, q(COMPANY))
        for i, c in enumerate(comments, 1):
            tb += "\n\t\t(comment %d %s)" % (i, q(c))
        o.append(tb + "\n\t)")
        o.append("\t(lib_symbols")
        for lid, flat in sorted(self.libs.items()):
            fl = K.deepcopy(flat)
            fl[1] = lid
            o.append(K.dump(fl, 2))
        o.append("\t)")
        for j in self.junctions():
            o.append("\t(junction (at %s %s) (diameter 0) (color 0 0 0 0) (uuid %s))" % (
                f(j[0]), f(j[1]), q(uid(self.key, "j", j))))
        for i, (a, b) in enumerate(self.wires):
            o.append("\t(wire (pts (xy %s %s) (xy %s %s)) (stroke (width 0) (type default)) (uuid %s))" % (
                f(a[0]), f(a[1]), f(b[0]), f(b[1]), q(uid(self.key, "w", i, a, b))))
        for i, pts in enumerate(self.polys):
            o.append("\t(polyline (pts %s) (stroke (width 0.254) (type dash)) (uuid %s))" % (
                " ".join("(xy %s %s)" % (f(x), f(y)) for x, y in pts), q(uid(self.key, "pl", i))))
        for i, (x1, y1, x2, y2) in enumerate(self.rects):
            o.append("\t(rectangle (start %s %s) (end %s %s) (stroke (width 0.254) (type dash) (color 0 72 132 1)) (fill (type none)) (uuid %s))" % (
                f(x1), f(y1), f(x2), f(y2), q(uid(self.key, "r", i))))
        for i, (s, x, y, size, bold) in enumerate(self.texts):
            o.append("\t(text %s (exclude_from_sim no) (at %s %s 0) %s (uuid %s))" % (
                q(s), f(x), f(y), eff("left top", size=size, bold=bold), q(uid(self.key, "t", i))))
        for i, (name, x, y, rot) in enumerate(self.labels):
            just = "left bottom" if rot in (0, 90) else "right bottom"
            o.append("\t(label %s (at %s %s %d) (fields_autoplaced yes) %s (uuid %s))" % (
                q(name), f(x), f(y), rot, eff(just), q(uid(self.key, "l", i, name))))
        for i, (name, x, y, rot, shape) in enumerate(self.hlabels):
            just = "left" if rot == 0 else "right"
            o.append("\t(hierarchical_label %s (shape %s) (at %s %s %d) (fields_autoplaced yes) %s (uuid %s))" % (
                q(name), shape, f(x), f(y), rot, eff(just), q(uid(self.key, "h", i, name))))
        for pt in self.parts:
            o.append(self.render_part(pt))
        for sh in self.sheets:
            o.append(sh)
        if self.key == "root":
            o.append('\t(sheet_instances\n\t\t(path "/" (page "1"))\n\t)')
        o.append("\t(embedded_fonts no)")
        o.append(")")
        return "\n".join(o) + "\n"

    def render_part(self, pt):
        u = uid(self.key, "sym", pt.ref)
        is_pwr = pt.ref.startswith("#")
        s = "\t(symbol (lib_id %s) (at %s %s %d)%s (unit 1) (exclude_from_sim no) (in_bom %s) (on_board %s) (dnp no) (uuid %s)\n" % (
            q(pt.lib_id), f(pt.x), f(pt.y), pt.rot, " (mirror y)" if pt.mirror else "",
            "no" if is_pwr else "yes", "no" if is_pwr else "yes", q(u))
        rx, ry = pt.ref_at or (pt.x + 2.54, pt.y - 1.27)
        vx, vy = pt.val_at or (pt.x + 2.54, pt.y + 1.27)
        rj = pt.ref_just if pt.ref_just is not None else ("left" if pt.ref_at is None else None)
        vj = pt.val_just if pt.val_just is not None else ("left" if pt.val_at is None else None)
        fa = 90 if pt.rot in (90, 270) else 0
        rj = rj or None
        vj = vj or None
        if pt.rot == 90:  # KiCad mirrors horizontal justification of fields on 90-deg symbols
            sw = {"left": "right", "right": "left"}
            rj, vj = sw.get(rj, rj), sw.get(vj, vj)
        for k, v in pt.fields.items():
            if k == "Reference":
                s += "\t\t(property \"Reference\" %s (at %s %s %d) %s)\n" % (q(v), f(rx), f(ry), fa, eff(rj, hide=is_pwr))
            elif k == "Value":
                s += "\t\t(property \"Value\" %s (at %s %s %d) %s)\n" % (q(v), f(vx), f(vy), fa, eff(vj))
            else:
                show = k in pt.show_fields
                s += "\t\t(property %s %s (at %s %s 0) %s)\n" % (
                    q(k), q(v), f(vx), f(vy + 2.54), eff(vj, hide=not show))
        for n in pt.pin_data:
            s += "\t\t(pin %s (uuid %s))\n" % (q(n), q(uid(self.key, "pin", pt.ref, n)))
        s += "\t\t(instances (project %s (path %s (reference %s) (unit 1))))\n\t)" % (
            q(PROJECT), q(self.path), q(pt.ref))
        return s


def sheet_symbol(root, child, x, y, w, h, pins, page, title_extra=""):
    """pins: list of (name, side, ypos, type)."""
    su = uid("sheetsym", child.key)
    child.path = "/%s/%s" % (ROOT_UUID, su)
    s = "\t(sheet (at %s %s) (size %s %s) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (fields_autoplaced yes)\n" % (
        f(x), f(y), f(w), f(h))
    s += "\t\t(stroke (width 0.1524) (type solid)) (fill (color 0 0 0 0.0000)) (uuid %s)\n" % q(su)
    s += "\t\t(property \"Sheetname\" %s (at %s %s 0) %s)\n" % (q(child.key), f(x), f(y - 0.7116), eff("left bottom"))
    s += "\t\t(property \"Sheetfile\" %s (at %s %s 0) %s)\n" % (q(child.filename), f(x), f(y + h + 0.5884), eff("left top"))
    for name, side, py, typ in pins:
        if side == "right":
            s += "\t\t(pin %s %s (at %s %s 0) (uuid %s) %s)\n" % (q(name), typ, f(x + w), f(py), q(uid("sp", child.key, name)), eff("right"))
        else:
            s += "\t\t(pin %s %s (at %s %s 180) (uuid %s) %s)\n" % (q(name), typ, f(x), f(py), q(uid("sp", child.key, name)), eff("left"))
    s += "\t\t(instances (project %s (path %s (page %s))))\n\t)" % (q(PROJECT), q("/" + ROOT_UUID), q(page))
    root.sheets.append(s)
    if title_extra:
        root.text(title_extra, x + 1.27, y + 2.54, size=1.27)


# =============================================================================
#  Common part shortcuts
# =============================================================================
FP_C0603 = "Capacitor_SMD:C_0603_1608Metric"
FP_C1206 = "Capacitor_SMD:C_1206_3216Metric"
FP_TANT_B = "Capacitor_Tantalum_SMD:CP_EIA-3528-21_Kemet-B"
FP_R0603 = "Resistor_SMD:R_0603_1608Metric"
FP_XH2 = "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical"
FP_TP = "TestPoint:TestPoint_Pad_D1.5mm"


def cap(sh, ref, val, x, rail_y, kind="ceramic", gnd=True, mpn="", spec=""):
    """Vertical capacitor hanging below a horizontal rail at rail_y."""
    cy = rail_y + 6.35
    if kind == "tant":
        c = sh.part("Device", "C_Polarized", ref, val, x, cy, fp=FP_TANT_B,
                    fields={"Spec": spec, "MPN": mpn, "Datasheet": "", "Description": "Tantalum capacitor"})
    else:
        fp = FP_C1206 if val.startswith("10u") else FP_C0603
        c = sh.part("Device", "C", ref, val, x, cy, fp=fp,
                    fields={"Spec": spec, "MPN": mpn, "Datasheet": "", "Description": "Ceramic capacitor"})
    sh.wire((x, rail_y), c.p(1))
    if gnd:
        sh.gnd(*c.p(2))
    return c


def tp(sh, ref, net_desc, x, rail_y):
    """Test point on a short stub above a horizontal rail."""
    y = rail_y - 5.08
    sh.wire((x, rail_y), (x, y))
    t = sh.part("Connector", "TestPoint", ref, net_desc, x, y, fp=FP_TP,
                ref_at=(x + 1.905, y - 4.445), val_at=(x + 1.905, y - 2.54),
                ref_just="left", val_just="left",
                fields={"Datasheet": "", "Spec": "1.5 mm round SMD test pad (no part)"})
    return t


def conn2(sh, ref, val, x, y, mirror, desc):
    c = sh.part("Connector_Generic", "Conn_01x02", ref, val, x, y, mirror=mirror, fp=FP_XH2,
                ref_at=(x, y - 3.81), val_at=(x, y + 6.35),
                ref_just=None, val_just=None,
                fields={"Datasheet": "https://www.jst-mfg.com/product/pdf/eng/eXH.pdf",
                        "Description": desc,
                        "MPN": "JST B2B-XH-A (header) / XHP-2 (housing)",
                        "Manufacturer": "JST", "Spec": "2-pin 2.50 mm pitch, 3 A / 250 V AC/DC"})
    return c


C10U = "10uF 25V"
C100N = "100nF 50V"
SPEC10U = "10uF 25V X7R 1206"
SPEC100N = "100nF 50V X7R 0603"


# =============================================================================
#  Sheet 01  POWER_INPUT
# =============================================================================
def build_power_input():
    sh = Sheet("POWER_INPUT", "01_POWER_INPUT.kicad_sch", "CubeSat PDU - Sheet 01: POWER_INPUT", page="2")
    sh.uuid = uid("sheetfile", sh.key)
    xor = 129.54
    ybus = 78.74
    for blk, y0, jref, jval, net, cA, cB, dref in (
            ("SOLAR PANEL INPUT", 50.8, "J1", "SOLAR_PANEL", "SOLAR_IN", "C1", "C2", "D1"),
            ("BATTERY INPUT (2S Li-ion, 7.4 V nom.)", 106.68, "J2", "BATTERY_2S", "BATTERY_IN", "C3", "C4", "D2")):
        sh.rect(20.32, y0 - 15.24, 92.71, y0 + 22.86, blk)
        j = conn2(sh, jref, jval, 38.1, y0, True,
                  "2-pin JST XH 2.50 mm input connector: pin 1 = +, pin 2 = GND")
        sh.text("Pin 1: %s (+)\nPin 2: GND (-)" % net, 22.86, y0 + 8.89)
        p1, p2 = j.p(1), j.p(2)
        sh.wire(p2, (50.8, p2[1]), (50.8, y0 + 10.16))
        sh.gnd(50.8, y0 + 10.16)
        sh.wire(p1, (66.04, y0), (83.82, y0), (102.87, y0))
        cap(sh, cA, C10U, 66.04, y0, spec=SPEC10U)
        cap(sh, cB, C100N, 83.82, y0, spec=SPEC100N)
        sh.label(net, 48.26, y0)
        d = sh.part("Diode", "SS34", dref, "SS34", 106.68, y0, rot=180, fp="Diode_SMD:D_SMC",
                    ref_at=(106.68, y0 - 3.81), val_at=(106.68, y0 + 3.81),
                    fields={"Manufacturer": "Vishay", "MPN": "SS34-E3/57T",
                            "Datasheet": "https://www.vishay.com/docs/88751/ss32.pdf",
                            "Spec": "40 V, 3 A Schottky, VF <= 0.5 V @ 3 A, SMC (DO-214AB)"})
        assert d.p(2) == (102.87, y0), d.p(2)
        sh.wire(d.p(1), (xor, y0), (xor, ybus))
    # GND power flag (external battery/panel return is the GND source)
    sh.pwr_flag(66.04, 139.7)
    sh.wire((66.04, 139.7), (66.04, 142.24))
    sh.gnd(66.04, 142.24)
    sh.text("PWR_FLAG: GND is supplied\nby the external sources", 73.66, 137.16, size=1.0)
    sh.wire((xor, ybus), (170.18, ybus))
    sh.label("VIN_MAIN", 140.97, ybus)
    sh.hlabel("VIN_MAIN", 170.18, ybus, 0, "output")
    sh.rect(95.25, 35.56, 137.16, 129.54, "SOURCE OR-ING")
    sh.text(
        "DESIGN NOTES - POWER_INPUT\n"
        "1. J1 solar panel string: assumed Voc(max, cold) <= 10 V (limited by D3 SMAJ10A stand-off, sheet 02).\n"
        "2. J2 battery: 2S Li-ion pack, 6.0 V (empty) .. 7.4 V (nominal) .. 8.4 V (full).\n"
        "   Battery charging / MPPT / cell protection are NOT part of this PDU (external BMS assumed).\n"
        "3. D1/D2 Vishay SS34 diode-OR: no back-feed battery -> panel in eclipse, no uncontrolled charging.\n"
        "   40 V / 3 A, VF ~0.35-0.45 V at the ~0.5 A bus current. Package is SMC (DO-214AB) per the\n"
        "   Vishay datasheet, so the KiCad library default footprint D_SMA was replaced by D_SMC.\n"
        "4. C1-C4: decoupling at each connector. X7R loses ~50-60 % capacitance at 8 V DC bias.",
        22.86, 152.4, size=1.27)
    return sh


# =============================================================================
#  Sheet 02  INPUT_PROTECTION
# =============================================================================
def build_protection():
    sh = Sheet("INPUT_PROTECTION", "02_INPUT_PROTECTION.kicad_sch", "CubeSat PDU - Sheet 02: INPUT_PROTECTION", page="3")
    sh.uuid = uid("sheetfile", sh.key)
    y = 71.12
    sh.hlabel("VIN_MAIN", 22.86, y, 180, "input")
    f1 = sh.part("Device", "Fuse", "F1", "2A 0466002.NR", 45.72, y, rot=90,
                 fp="Fuse:Fuse_1206_3216Metric", ref_at=(45.72, y - 3.81), val_at=(45.72, y + 3.81),
                 fields={"Manufacturer": "Littelfuse", "MPN": "0466002.NR",
                         "Datasheet": "https://www.littelfuse.com/products/fuses/surface-mount-fuses/thin-film-chip-fuses/466",
                         "Spec": "2 A, 63 V AC/DC, very fast-acting thin-film chip fuse, 1206"})
    assert f1.p(1) == (41.91, y), f1.p(1)
    sh.wire((22.86, y), f1.p(1))
    sh.label("VIN_MAIN", 27.94, y)
    d3 = sh.part("Diode", "SMAJ10A", "D3", "SMAJ10A", 63.5, y + 10.16, rot=270,
                 ref_at=(66.04, y + 8.89), val_at=(66.04, y + 11.43), ref_just="left", val_just="left",
                 fields={"Manufacturer": "Littelfuse", "MPN": "SMAJ10A",
                         "Spec": "400 W TVS, VR 10 V, VBR 11.1-12.3 V, VC 17.0 V @ 23.5 A, SMA"})
    assert d3.p(1) == (63.5, round(y + 6.35, 4)), d3.p(1)
    sh.gnd(*d3.p(2))
    q1 = sh.part("Transistor_FET", "DMP3099L", "Q1", "DMP3099L", 91.44, y + 2.54, rot=90,
                 ref_at=(91.44, y - 6.35), val_at=(91.44, y - 3.81), ref_just="", val_just="",
                 fields={"Manufacturer": "Diodes Inc.", "MPN": "DMP3099L-7",
                         "Spec": "P-ch MOSFET, VDS -30 V, VGS +/-20 V, ID -3.8 A, RDS(on) 65 mOhm @ -10 V, SOT-23"})
    assert q1.p(3) == (86.36, y) and q1.p(2) == (96.52, y) and q1.p(1) == (91.44, round(y + 7.62, 4)), (q1.p(1), q1.p(2), q1.p(3))
    sh.wire(f1.p(2), (63.5, y), q1.p(3))
    sh.wire((63.5, y), d3.p(1))
    sh.label("VIN_FUSED", 50.8, y)
    r1 = sh.part("Device", "R", "R1", "10k", 91.44, y + 15.24, fp=FP_R0603,
                 fields={"Spec": "10 kOhm 1% 0.1 W 0603", "Datasheet": ""})
    sh.wire(q1.p(1), r1.p(1))
    sh.gnd(*r1.p(2))
    sh.wire(q1.p(2), (111.76, y), (129.54, y), (144.78, y), (154.94, y), (190.5, y))
    cap(sh, "C5", C10U, 111.76, y, spec=SPEC10U)
    cap(sh, "C6", C100N, 129.54, y, spec=SPEC100N)
    tp(sh, "TP1", "VIN_PROTECTED", 144.78, y)
    sh.pwr_flag(154.94, y)
    sh.label("VIN_PROTECTED", 160.02, y)
    sh.hlabel("VIN_PROTECTED", 190.5, y, 0, "output")
    sh.rect(33.02, y - 17.78, 76.2, y + 25.4, "FUSE + TVS CLAMP")
    sh.rect(78.74, y - 17.78, 104.14, y + 25.4, "REVERSE POLARITY")
    sh.rect(106.68, y - 17.78, 176.53, y + 25.4, "FILTER / OUTPUT")
    sh.text(
        "DESIGN NOTES - INPUT_PROTECTION\n"
        "1. F1 Littelfuse 0466002.NR: 2 A / 63 V very fast-acting 1206 chip fuse (cold R ~30 mOhm).\n"
        "   Normal bus current ~0.5 A (see power budget) = 25 % of rating.\n"
        "2. D3 Littelfuse SMAJ10A: 400 W TVS, VR 10 V, VBR 11.1-12.3 V, VC 17.0 V @ 23.5 A.\n"
        "   Placed after F1: a sustained over-voltage makes D3 conduct and opens F1 (crowbar).\n"
        "3. Q1 Diodes Inc. DMP3099L P-MOSFET: drain = input, source = output, gate to GND via R1.\n"
        "   Correct polarity: body diode conducts first, then VGS = -VIN (-6 .. -10 V) turns Q1 fully on (65 mOhm).\n"
        "   Reversed input: VGS >= 0, Q1 off, body diode reverse-biased -> downstream protected.\n"
        "   Worst-case |VGS| = D3 clamp 17 V < 20 V VGS(max). D1/D2 already block reversed connectors;\n"
        "   Q1 is a second, independent layer against harness / bus-injection faults.\n"
        "4. PWR_FLAG on VIN_PROTECTED: power reaches this net only through passive parts (F1, Q1),\n"
        "   so the flag tells ERC this net is intentionally supplied. It does not hide any error.",
        22.86, 116.84, size=1.27)
    return sh


# =============================================================================
#  Sheet 03  VOLTAGE_REGULATION
# =============================================================================
def build_regulation():
    sh = Sheet("VOLTAGE_REGULATION", "03_VOLTAGE_REGULATION.kicad_sch", "CubeSat PDU - Sheet 03: VOLTAGE_REGULATION", page="4")
    sh.uuid = uid("sheetfile", sh.key)
    y5, y3 = 48.26, 101.6
    ym = 74.93
    sh.hlabel("VIN_PROTECTED", 22.86, ym, 180, "input")
    sh.wire((22.86, ym), (35.56, ym))
    sh.wire((35.56, y5), (35.56, ym), (35.56, y3))
    sh.label("VIN_PROTECTED", 24.13, ym)

    stages = (
        ("5 V REGULATOR STAGE (U1 TI LM2937IMP-5.0)", y5, "U1", "LM2937xMP", "LM2937IMP-5.0", "C7", "C8", "C9", "TP2", "+5V_MAIN",
         {"Manufacturer": "Texas Instruments", "MPN": "LM2937IMP-5.0/NOPB",
          "Datasheet": "https://www.ti.com/lit/ds/symlink/lm2937.pdf",
          "Spec": "5.0 V LDO, 400 mA max (SOT-223), VIN 26 V max, dropout 0.5 V typ / 1 V max"}),
        ("3.3 V REGULATOR STAGE (U2 TI LM1117IMP-3.3)", y3, "U2", "LM1117MP-3.3", "LM1117IMP-3.3", "C10", "C11", "C12", "TP3", "+3V3_MAIN",
         {"Manufacturer": "Texas Instruments", "MPN": "LM1117IMP-3.3/NOPB",
          "Datasheet": "https://www.ti.com/lit/ds/symlink/lm1117.pdf",
          "Spec": "3.3 V LDO, 800 mA, VIN 15 V rec. / 20 V abs max, dropout 1.2 V max @ 800 mA"}),
    )
    for title, y, uref, sym, val, cin, cin2, cout, tpref, net, flds in stages:
        sh.rect(30.48, y - 15.24, 187.96, y + 20.32, title)
        sh.wire((35.56, y), (50.8, y), (68.58, y), (91.44, y))
        cap(sh, cin, C10U, 50.8, y, spec=SPEC10U)
        cap(sh, cin2, C100N, 68.58, y, spec=SPEC100N)
        u = sh.part("Regulator_Linear", sym, uref, val, 99.06, y,
                    ref_at=(99.06, y - 7.62), val_at=(99.06, y - 5.08), ref_just="", val_just="",
                    fields=flds)
        assert u.p({"U1": 1, "U2": 3}[uref]) == (91.44, y)
        sh.gnd(*u.p({"U1": 2, "U2": 1}[uref]))
        sh.wire(u.p({"U1": 3, "U2": 2}[uref]), (124.46, y), (142.24, y), (182.88, y))
        cap(sh, cout, "22uF 10V tant.", 124.46, y, kind="tant",
            spec="22uF 10V solid tantalum, case B 3528, ESR 0.3-3 Ohm (meets LM2937 0.01-3 Ohm and LM1117 0.3-22 Ohm)")
        tp(sh, tpref, net, 142.24, y)
        sh.label(net, 157.48, y)
        sh.hlabel(net, 182.88, y, 0, "output")
    sh.text(
        "DESIGN NOTES - VOLTAGE_REGULATION  (fixed-output linear regulators: no feedback divider required)\n"
        "U1 TI LM2937IMP-5.0, SOT-223: pin 1 INPUT, pin 2 GND (= tab), pin 3 OUTPUT. 400 mA max in SOT-223,\n"
        "   VIN up to 26 V (60 V transient), dropout 0.5 V typ / 1.0 V max. COUT >= 10 uF, ESR 0.01-3 Ohm -> C9.\n"
        "   Recommended VIN >= VOUT + 1 V: full 5 V regulation is guaranteed for VIN_PROTECTED >= 6.0 V.\n"
        "U2 TI LM1117IMP-3.3, SOT-223: pin 1 GND, pin 2 OUTPUT (= tab), pin 3 INPUT. 800 mA, VIN 15 V rec.\n"
        "   (20 V abs max), dropout 1.2 V max. COUT >= 10 uF tantalum, ESR 0.3-22 Ohm -> C12. CIN 10 uF (C10).\n"
        "   Fed from VIN_PROTECTED (not from +5V) so that U1 stays inside its 400 mA SOT-223 limit.\n"
        "Thermal, worst case VIN_PROTECTED = 8.05 V (full battery):  U1 0.76 W -> +44 C (RthJA 58.3 C/W),\n"
        "   U2 0.95 W -> +59 C (RthJA 61.6 C/W). In vacuum there is no convection: use large copper pours.",
        22.86, 132.08, size=1.27)
    return sh


# =============================================================================
#  Sheet 04  POWER_DISTRIBUTION
# =============================================================================
def build_distribution():
    sh = Sheet("POWER_DISTRIBUTION", "04_POWER_DISTRIBUTION.kicad_sch", "CubeSat PDU - Sheet 04: POWER_DISTRIBUTION", page="5")
    sh.uuid = uid("sheetfile", sh.key)
    XJ, XG, XP = 182.88, 170.18, 177.8

    def led_branch(x, rail_y, rref, rval, dref, rspec):
        r = sh.part("Device", "R", rref, rval, x, rail_y + 7.62, fp=FP_R0603,
                    fields={"Spec": rspec, "Datasheet": ""})
        sh.wire((x, rail_y), r.p(1))
        d = sh.part("Device", "LED", dref, "GREEN", x, rail_y + 19.05, rot=90, fp="LED_SMD:LED_0805_2012Metric",
                    ref_at=(x + 3.81, rail_y + 17.78), val_at=(x + 3.81, rail_y + 20.32),
                    ref_just="left", val_just="left",
                    fields={"Manufacturer": "Kingbright", "MPN": "APT2012SGC",
                            "Datasheet": "https://www.kingbrightusa.com/images/catalog/SPEC/APT2012SGC.pdf",
                            "Spec": "Green GaP LED 0805, VF 2.2 V typ @ 20 mA, IF(max) 25 mA"})
        assert d.p(2) == (x, round(rail_y + 15.24, 4)), d.p(2)
        sh.wire(r.p(2), d.p(2))
        sh.gnd(*d.p(1))
        sh.text("POWER\nINDICATOR", x - 15.24, rail_y + 16.51, size=1.0)

    def out_conn(ref, val, y, desc, title, net):
        j = conn2(sh, ref, val, XJ, y, False, desc)
        assert j.p(1) == (XP, y), j.p(1)
        sh.wire(j.p(2), (XG, y + 2.54), (XG, y + 7.62))
        sh.gnd(XG, y + 7.62)
        sh.text("%s\nPin 1: %s\nPin 2: GND" % (title, net), XJ + 5.08, y - 2.54)

    y = 45.72
    sh.rect(17.78, 33.02, 218.44, 73.66, "5 V PAYLOAD OUTPUT")
    sh.hlabel("+5V_MAIN", 22.86, y, 180, "input")
    sh.wire((22.86, y), (48.26, y), (76.2, y), (XP, y))
    sh.label("+5V_MAIN", 101.6, y)
    led_branch(48.26, y, "R2", "1k5", "D4", "1.5 kOhm 1% 0603: (5.0-1.9) V / 1.5k = 2.1 mA")
    cap(sh, "C13", "10uF 10V tant.", 76.2, y, kind="tant", spec="10uF 10V tantalum case B 3528")
    out_conn("J3", "PAYLOAD_5V", y, "Payload 5 V output: pin 1 = +5V_MAIN, pin 2 = GND", "J3 PAYLOAD 5 V", "+5V_MAIN")

    y, y2, xs = 96.52, 132.08, 127.0
    sh.rect(17.78, 83.82, 218.44, 152.4, "3.3 V OUTPUTS: ONBOARD COMPUTER + SENSORS")
    sh.hlabel("+3V3_MAIN", 22.86, y, 180, "input")
    sh.wire((22.86, y), (48.26, y), (76.2, y), (xs, y), (XP, y))
    sh.label("+3V3_MAIN", 96.52, y)
    led_branch(48.26, y, "R3", "680", "D5", "680 Ohm 1% 0603: (3.3-1.9) V / 680 = 2.1 mA")
    cap(sh, "C14", "10uF 10V tant.", 76.2, y, kind="tant", spec="10uF 10V tantalum case B 3528")
    out_conn("J4", "OBC_3V3", y, "Onboard computer 3.3 V output: pin 1 = +3V3_MAIN, pin 2 = GND", "J4 OBC 3.3 V", "+3V3_MAIN")
    sh.wire((xs, y), (xs, y2), (152.4, y2), (XP, y2))
    cap(sh, "C15", "10uF 10V tant.", 152.4, y2, kind="tant", spec="10uF 10V tantalum case B 3528")
    out_conn("J5", "SENSOR_3V3", y2, "Sensor 3.3 V output: pin 1 = +3V3_MAIN, pin 2 = GND", "J5 SENSORS 3.3 V", "+3V3_MAIN")

    tp(sh, "TP4", "GND", 236.22, 101.6)
    sh.gnd(236.22, 101.6)
    sh.text("TP4: GND reference\nfor TP1-TP3", 230.0, 106.68, size=1.0)

    sh.text(
        "DESIGN NOTES - POWER_DISTRIBUTION\n"
        "1. J3/J4/J5: JST XH 2.50 mm 2-pin (B2B-XH-A), 3 A / 250 V AC/DC per contact, -25..+85 C.\n"
        "   Pin 1 = supply, pin 2 = GND on every connector (same orientation everywhere).\n"
        "2. D4/D5 Kingbright APT2012SGC green 0805 power indicators, ~2 mA each (VF ~1.9 V at 2 mA).\n"
        "3. C13-C15 tantalum bulk capacitors at the connectors keep total output ESR inside the\n"
        "   LDO stability windows (LM2937: 0.01-3 Ohm, LM1117: 0.3-22 Ohm). Avoid large ceramic-only banks.\n"
        "4. No per-output current limiting / load switches in v1.0: a short on one output is limited\n"
        "   only by the LDO internal current limit and F1 (see limitations in the documentation).",
        22.86, 160.02, size=1.27)
    return sh


# =============================================================================
#  ROOT
# =============================================================================
def build_root(subs):
    root = Sheet("root", PROJECT + ".kicad_sch", "CubeSat PDU - Sheet 00: ROOT / System architecture", paper="A3", page="1")
    root.uuid = ROOT_UUID
    pi, pr, rg, ds = subs
    top, h, w = 101.6, 50.8, 50.8
    xs = [63.5, 152.4, 241.3, 330.2]
    # inputs (graphic blocks only; the real connectors J1/J2 live in POWER_INPUT)
    root.rect(15.24, 99.06, 45.72, 116.84, "SOLAR PANEL")
    root.text("Input block: J1\nVoc <= 10 V", 16.51, 105.41)
    root.rect(15.24, 127.0, 45.72, 144.78, "BATTERY 2S Li-ion")
    root.text("Input block: J2\n6.0-8.4 V (7.4 V nom.)", 16.51, 133.35)
    root.poly((45.72, 107.95), (63.5, 115.57))
    root.poly((45.72, 135.89), (63.5, 135.89))

    sheet_symbol(root, pi, xs[0], top, w, h, [("VIN_MAIN", "right", 127.0, "output")], "2",
                 "Solar input block (J1)\nBattery input block (J2)\nSS34 diode-OR\n-> VIN_MAIN")
    sheet_symbol(root, pr, xs[1], top, w, h, [("VIN_MAIN", "left", 127.0, "input"),
                                             ("VIN_PROTECTED", "right", 127.0, "output")], "3",
                 "Input protection block\nF1 2 A fuse, D3 SMAJ10A TVS\nQ1 P-FET reverse polarity")
    sheet_symbol(root, rg, xs[2], top, w, h, [("VIN_PROTECTED", "left", 127.0, "input"),
                                             ("+5V_MAIN", "right", 116.84, "output"),
                                             ("+3V3_MAIN", "right", 137.16, "output")], "4",
                 "Voltage regulation block\nU1 LM2937-5.0  -> +5V_MAIN\nU2 LM1117-3.3  -> +3V3_MAIN")
    sheet_symbol(root, ds, xs[3], top, w, h, [("+5V_MAIN", "left", 116.84, "input"),
                                             ("+3V3_MAIN", "left", 137.16, "input")], "5",
                 "Power distribution block\nJ3 Payload 5 V\nJ4 OBC 3.3 V, J5 Sensors 3.3 V\nLED indicators, test points")
    root.wire((xs[0] + w, 127.0), (xs[1], 127.0))
    root.label("VIN_MAIN", xs[0] + w + 3.81, 127.0)
    root.wire((xs[1] + w, 127.0), (xs[2], 127.0))
    root.label("VIN_PROTECTED", xs[1] + w + 3.81, 127.0)
    root.wire((xs[2] + w, 116.84), (xs[3], 116.84))
    root.label("+5V_MAIN", xs[2] + w + 3.81, 116.84)
    root.wire((xs[2] + w, 137.16), (xs[3], 137.16))
    root.label("+3V3_MAIN", xs[2] + w + 3.81, 137.16)

    root.text("CUBESAT ELECTRICAL POWER DISTRIBUTION UNIT (PDU) - v1.0", 15.24, 30.48, size=3.0, bold=True)
    root.text("Educational Earth-observation CubeSat PDU. NOT a flight-qualified design.\n"
              "Power flow (left -> right): solar panel / battery -> diode-OR -> fuse + TVS + reverse-polarity FET\n"
              "-> 5 V and 3.3 V linear regulators -> separate payload, OBC and sensor output connectors.\n"
              "GND is common to all sheets (global power symbol). Hierarchical sheet pins carry the power nets.",
              15.24, 38.1, size=1.5)
    root.text("NET SUMMARY\n"
              "SOLAR_IN       J1 pin 1 (sheet 01)\n"
              "BATTERY_IN     J2 pin 1 (sheet 01)\n"
              "VIN_MAIN       diode-OR output, 5.6-8.1 V\n"
              "VIN_FUSED      after F1 (sheet 02, local)\n"
              "VIN_PROTECTED  after Q1, feeds both LDOs\n"
              "+5V_MAIN       U1 output, 250 mA budget\n"
              "+3V3_MAIN      U2 output, 200 mA budget\n"
              "GND            common return",
              15.24, 175.26, size=1.5)
    root.text("POWER BUDGET (v1.0, nominal 7.4 V battery)\n"
              "Payload  5 V   250 mA  1.25 W   (J3)\n"
              "OBC      3.3 V 150 mA  0.50 W   (J4)\n"
              "Sensors  3.3 V  50 mA  0.17 W   (J5)\n"
              "LEDs           ~4 mA   0.02 W\n"
              "Total load              1.93 W\n"
              "Bus input ~0.47 A x 7.4 V = 3.5 W  (linear: ~55 % efficient)",
              152.4, 175.26, size=1.5)
    return root


def write_project(out):
    pro = {
        "board": {"design_settings": {}},
        "boards": [],
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": PROJECT + ".kicad_pro", "version": 3},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25,
                                      "via_diameter": 0.6, "via_drill": 0.3, "wire_width": 6,
                                      "bus_width": 12, "line_style": 0, "schematic_color": "rgba(0, 0, 0, 0.000)",
                                      "pcb_color": "rgba(0, 0, 0, 0.000)", "diff_pair_gap": 0.25,
                                      "diff_pair_via_gap": 0.25, "diff_pair_width": 0.2,
                                      "microvia_diameter": 0.3, "microvia_drill": 0.1, "priority": 2147483647}],
                         "meta": {"version": 4}},
        "pcbnew": {"last_paths": {}, "page_layout_descr_file": ""},
        "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
        "sheets": [[ROOT_UUID, "Root"]] + [[uid("sheetsym", k), k] for k in
                                            ("POWER_INPUT", "INPUT_PROTECTION", "VOLTAGE_REGULATION", "POWER_DISTRIBUTION")],
        "text_variables": {},
    }
    with open(os.path.join(out, PROJECT + ".kicad_pro"), "w", encoding="utf-8") as fh:
        json.dump(pro, fh, indent=2)


def main(out):
    subs = [build_power_input(), build_protection(), build_regulation(), build_distribution()]
    root = build_root(subs)
    comments = {
        "root": ("Sheet 00 ROOT - system architecture", "Battery bus 7.4 V nom. | +5V_MAIN | +3V3_MAIN | common GND"),
    }
    for sh in subs + [root]:
        cm = comments.get(sh.key, ("Hierarchical sheet " + sh.key, "Parent: ROOT (" + PROJECT + ".kicad_sch)"))
        with open(os.path.join(out, sh.filename), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(sh.render(cm))
        print("wrote", sh.filename, len(sh.parts), "symbols,", len(sh.wires), "wires")
    write_project(out)


if __name__ == "__main__":
    main(sys.argv[1])
