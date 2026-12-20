#!/usr/bin/env python3
"""
Chef Gratin : figurine originale d'un petit rat cuisinier, pour impression 3D.

Personnage original (silhouette ronde, tablier, foulard, cuillère en bois,
légumes de ratatouille sur le socle) : ce n'est pas la reproduction d'un
personnage existant.

Modélisation par champs de distance signée (SDF) + marching cubes :
formes organiques lissées, maillage fermé (watertight), prêt pour le slicer.

Sorties (dossier ./stl) :
  - chef_gratin_monobloc.stl     figurine complète, une seule pièce
  - chef_gratin_corps.stl        version 2 pièces : corps + ergot de centrage
  - chef_gratin_toque.stl        version 2 pièces : toque avec logement d'ergot

Usage :
  python generate_chef_gratin.py [--hauteur 200] [--pas 0.4] [--faces 400000]
"""
import argparse
import os
import time

import numpy as np
from skimage.measure import marching_cubes
import trimesh
import fast_simplification

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

BIG = 1e3
MARGIN = 8.0  # marge de culling (> plus grand rayon de lissage utilisé)


# --------------------------------------------------------------------------
# Mini-moteur SDF avec culling par boîtes englobantes
# --------------------------------------------------------------------------
def _len(v):
    return np.sqrt(np.einsum("ij,ij->i", v, v))


def rot_x(a):
    a = np.radians(a); c, s = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(a):
    a = np.radians(a); c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_z(a):
    a = np.radians(a); c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


class Node:
    lo = None
    hi = None

    def hits(self, blo, bhi):
        return np.all(self.lo - MARGIN <= bhi) and np.all(self.hi + MARGIN >= blo)

    def ev(self, P, blo, bhi):
        if not self.hits(blo, bhi):
            return np.full(len(P), BIG, dtype=np.float32)
        return self._ev(P, blo, bhi)

    def __call__(self, P):  # évaluation directe, sans culling
        P = np.atleast_2d(np.asarray(P, dtype=np.float64))
        return self._ev(P, P.min(0) - 1e9, P.max(0) + 1e9)


class Ellipsoid(Node):
    def __init__(self, c, r, R=None):
        self.c = np.array(c, float); self.r = np.array(r, float)
        self.R = np.eye(3) if R is None else np.array(R, float)
        ext = np.sqrt(((self.R * self.r[None, :]) ** 2).sum(1))
        self.lo, self.hi = self.c - ext, self.c + ext

    def _ev(self, P, blo, bhi):
        q = (P - self.c) @ self.R  # coordonnées locales
        k0 = _len(q / self.r)
        k1 = _len(q / (self.r * self.r))
        return (k0 * (k0 - 1.0) / np.maximum(k1, 1e-9)).astype(np.float32)


def Sphere(c, r):
    return Ellipsoid(c, (r, r, r))


class RoundCone(Node):
    """Cône arrondi entre a (rayon r1) et b (rayon r2) ; capsule si r1 == r2."""

    def __init__(self, a, b, r1, r2=None):
        r2 = r1 if r2 is None else r2
        self.a = np.array(a, float); self.b = np.array(b, float)
        self.r1, self.r2 = float(r1), float(r2)
        rm = max(r1, r2)
        self.lo = np.minimum(self.a, self.b) - rm
        self.hi = np.maximum(self.a, self.b) + rm

    def _ev(self, P, blo, bhi):
        a, b, r1, r2 = self.a, self.b, self.r1, self.r2
        ba = b - a
        l2 = ba @ ba
        rr = r1 - r2
        a2 = l2 - rr * rr
        il2 = 1.0 / l2
        pa = P - a
        y = pa @ ba
        z = y - l2
        w = pa * l2 - y[:, None] * ba[None, :]
        x2 = np.einsum("ij,ij->i", w, w)
        y2 = y * y * l2
        z2 = z * z * l2
        k = np.sign(rr) * rr * rr * x2
        d3 = (np.sqrt(np.maximum(x2 * a2 * il2, 0)) + y * rr) * il2 - r1
        d1 = np.sqrt(x2 + z2) * il2 - r2
        d2 = np.sqrt(x2 + y2) * il2 - r1
        d = np.where(np.sign(z) * a2 * z2 > k, d1,
                     np.where(np.sign(y) * a2 * y2 < k, d2, d3))
        return d.astype(np.float32)


class Chain(Node):
    """Tube effilé passant par une suite de points (queue)."""

    def __init__(self, pts, radii):
        self.segs = [RoundCone(pts[i], pts[i + 1], radii[i], radii[i + 1])
                     for i in range(len(pts) - 1)]
        self.lo = np.min([s.lo for s in self.segs], 0)
        self.hi = np.max([s.hi for s in self.segs], 0)

    def _ev(self, P, blo, bhi):
        out = np.full(len(P), BIG, np.float32)
        for s in self.segs:
            out = np.minimum(out, s.ev(P, blo, bhi))
        return out


class RCylinder(Node):
    """Cylindre vertical (axe Z) aux arêtes arrondies, ondulation radiale optionnelle."""

    def __init__(self, c, r, z0, z1, rb=0.0, wave_n=0, wave_a=0.0):
        self.c = np.array(c, float); self.r = r; self.z0 = z0; self.z1 = z1
        self.rb = rb; self.wn = wave_n; self.wa = wave_a
        rr = r + abs(wave_a)
        self.lo = np.array([c[0] - rr, c[1] - rr, z0])
        self.hi = np.array([c[0] + rr, c[1] + rr, z1])

    def _ev(self, P, blo, bhi):
        dx = P[:, 0] - self.c[0]; dy = P[:, 1] - self.c[1]
        rad = np.sqrt(dx * dx + dy * dy)
        r = self.r
        if self.wn:
            r = r + self.wa * np.cos(self.wn * np.arctan2(dy, dx))
        h = 0.5 * (self.z1 - self.z0); zc = 0.5 * (self.z1 + self.z0)
        qx = rad - r + self.rb
        qz = np.abs(P[:, 2] - zc) - h + self.rb
        out = np.minimum(np.maximum(qx, qz), 0) + np.sqrt(
            np.maximum(qx, 0) ** 2 + np.maximum(qz, 0) ** 2) - self.rb
        return out.astype(np.float32)


class Box(Node):
    def __init__(self, lo, hi, rb=0.0):
        self.lo = np.array(lo, float); self.hi = np.array(hi, float); self.rb = rb

    def _ev(self, P, blo, bhi):
        c = 0.5 * (self.lo + self.hi); h = 0.5 * (self.hi - self.lo)
        q = np.abs(P - c) - h + self.rb
        return (_len(np.maximum(q, 0)) + np.minimum(q.max(1), 0) - self.rb).astype(np.float32)


class Crescent(Node):
    """Croissant (disque C1 privé du disque C2) dans le plan XZ, extrudé entre y0 et y1."""

    def __init__(self, c1, r1, c2, r2, y0, y1):
        self.c1 = np.array(c1, float); self.r1 = r1
        self.c2 = np.array(c2, float); self.r2 = r2
        self.y0, self.y1 = y0, y1
        self.lo = np.array([c1[0] - r1, y0, c1[1] - r1])
        self.hi = np.array([c1[0] + r1, y1, c1[1] + r1])

    def _ev(self, P, blo, bhi):
        x, y, z = P[:, 0], P[:, 1], P[:, 2]
        d1 = np.hypot(x - self.c1[0], z - self.c1[1]) - self.r1
        d2 = np.hypot(x - self.c2[0], z - self.c2[1]) - self.r2
        d = np.maximum(d1, -d2)
        dy = np.maximum(self.y0 - y, y - self.y1)
        return np.maximum(d, dy).astype(np.float32)


class HalfSpaceZ(Node):
    """z >= z0 (intérieur)."""

    def __init__(self, z0, above=True):
        self.z0 = z0; self.above = above
        self.lo = np.array([-BIG, -BIG, z0 if above else -BIG])
        self.hi = np.array([BIG, BIG, BIG if above else z0])

    def hits(self, blo, bhi):
        return True

    def _ev(self, P, blo, bhi):
        d = (self.z0 - P[:, 2]) if self.above else (P[:, 2] - self.z0)
        return d.astype(np.float32)


def smin(a, b, k):
    if k <= 0:
        return np.minimum(a, b)
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def smax(a, b, k):
    return -smin(-a, -b, k)


class Union(Node):
    def __init__(self, children, k=0.0):
        self.ch = list(children); self.k = k
        self.lo = np.min([c.lo for c in self.ch], 0)
        self.hi = np.max([c.hi for c in self.ch], 0)

    def _ev(self, P, blo, bhi):
        out = None
        for c in self.ch:
            if not c.hits(blo, bhi):
                continue
            v = c._ev(P, blo, bhi)
            out = v if out is None else smin(out, v, self.k)
        return np.full(len(P), BIG, np.float32) if out is None else out


class Inter(Node):
    def __init__(self, a, b, k=0.0):
        self.a, self.b, self.k = a, b, k
        self.lo = np.maximum(a.lo, b.lo); self.hi = np.minimum(a.hi, b.hi)

    def _ev(self, P, blo, bhi):
        return smax(self.a.ev(P, blo, bhi), self.b.ev(P, blo, bhi), self.k)


class Sub(Node):
    def __init__(self, a, b, k=0.0):
        self.a, self.b, self.k = a, b, k
        self.lo, self.hi = a.lo, a.hi

    def _ev(self, P, blo, bhi):
        va = self.a.ev(P, blo, bhi)
        if not self.b.hits(blo, bhi):
            return va
        return smax(va, -self.b._ev(P, blo, bhi), self.k)


class Offset(Node):
    """Gonfle une forme de d mm (couche : tablier, foulard, ceinture)."""

    def __init__(self, a, d):
        self.a, self.d = a, d
        self.lo, self.hi = a.lo - d, a.hi + d

    def _ev(self, P, blo, bhi):
        return self.a._ev(P, blo, bhi) - self.d


# --------------------------------------------------------------------------
# Le personnage (unités : mm, Z vers le haut, le personnage regarde vers -Y)
# Hauteur de conception ~200 mm ; remise à l'échelle exacte à la fin.
# --------------------------------------------------------------------------
def surface_y(node, x, z, y_start=-80.0, y_end=40.0, step=0.05):
    """Ordonnée Y de la surface avant de `node` le long d'un rayon (x, z)."""
    ys = np.arange(y_start, y_end, step)
    P = np.stack([np.full_like(ys, x), ys, np.full_like(ys, z)], 1)
    d = node(P)
    i = np.argmax(d < 0)
    return float(ys[i])


def catmull_rom(pts, n_per_seg=10):
    """Courbe lisse passant par les points de contrôle (queue)."""
    P = np.array(pts, float)
    P = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for t in np.linspace(0, 1, n_per_seg, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2])
    return np.array(out)


class Grid2D(Node):
    """Texte gravé sur le flanc cylindrique du socle (SDF 2D échantillonné)."""

    def __init__(self, text, radius, z_center, cap_height, depth, font_px_mm=24):
        from PIL import Image, ImageDraw, ImageFont
        from scipy.ndimage import distance_transform_edt
        import matplotlib
        font_path = os.path.join(matplotlib.get_data_path(), "fonts/ttf/DejaVuSans-Bold.ttf")
        px = font_px_mm
        font = ImageFont.truetype(font_path, int(cap_height * px / 0.73))
        l, t, r, b = font.getbbox(text)
        pad = 40
        img = Image.new("L", (r - l + 2 * pad, b - t + 2 * pad), 0)
        ImageDraw.Draw(img).text((pad - l, pad - t), text, fill=255, font=font)
        a = np.array(img) > 127
        sd = (distance_transform_edt(~a) - distance_transform_edt(a)) / px  # mm, <0 dedans
        self.sd = sd[::-1].astype(np.float32)  # ligne 0 = bas
        self.h, self.w = self.sd.shape
        self.px, self.R, self.zc, self.depth = px, radius, z_center, depth
        self.u0 = -0.5 * self.w / px
        self.v0 = z_center - 0.5 * self.h / px
        half_ang = 0.5 * self.w / px / radius
        self.lo = np.array([-radius * np.sin(half_ang) - 2, -radius - 2, self.v0])
        self.hi = np.array([radius * np.sin(half_ang) + 2, -radius * np.cos(half_ang) + depth + 2,
                            self.v0 + self.h / px])

    def _ev(self, P, blo, bhi):
        x, y, z = P[:, 0], P[:, 1], P[:, 2]
        rad = np.sqrt(x * x + y * y)
        u = np.arctan2(x, -y) * self.R  # abscisse curviligne, 0 = face avant
        fi = np.clip((u - self.u0) * self.px, 0, self.w - 1.001)
        fj = np.clip((z - self.v0) * self.px, 0, self.h - 1.001)
        i0 = fi.astype(int); j0 = fj.astype(int); di = fi - i0; dj = fj - j0
        s = self.sd
        g = ((s[j0, i0] * (1 - di) + s[j0, i0 + 1] * di) * (1 - dj)
             + (s[j0 + 1, i0] * (1 - di) + s[j0 + 1, i0 + 1] * di) * dj)
        out = np.maximum(g, (self.R - self.depth) - rad)
        out = np.where(y < 0, out, BIG)
        return out.astype(np.float32)


def surface_x(node, side, y, z, step=0.05):
    """Abscisse X de la surface latérale (side=+1 droite, -1 gauche) à (y, z)."""
    xs = side * np.arange(45.0, 0.0, -step)
    P = np.stack([xs, np.full_like(xs, y), np.full_like(xs, z)], 1)
    d = node(P)
    return float(xs[np.argmax(d < 0)])


def build_character():
    parts = {}

    # ---- Socle : disque Ø100 mm, bord supérieur arrondi, dessous plat, nom gravé
    socle = Inter(RCylinder((0, 0), 50.0, -12.0, 8.0, rb=2.5), HalfSpaceZ(-4.0))
    gravure = Grid2D("CHEF GRATIN", radius=50.0, z_center=1.6, cap_height=6.0, depth=0.8)
    socle = Sub(socle, gravure)

    # ---- Corps : poire dodue + cou ----------------------------------------
    ventre = Ellipsoid((0, 0, 54), (29, 25, 32))
    torse = Ellipsoid((0, 0, 84), (22, 20, 21))
    cou = RoundCone((0, 0, 92), (0, 0, 112), 12.5, 11.5)
    tronc = Union([ventre, torse, cou], k=8.0)

    # Jambes + pieds (pieds légèrement noyés dans le socle)
    jambes = []
    for s in (-1, 1):
        jambes.append(RoundCone((s * 12, -2, 34), (s * 15, -9, 14), 8.5, 6.5))
        jambes.append(Ellipsoid((s * 16, -15, 11.5), (9, 15.5, 5.8), rot_z(-s * 12)))
    jambes = Union(jambes, k=4.0)

    # ---- Bras --------------------------------------------------------------
    # Bras gauche (côté -X) : poing sur la hanche
    bras_g = Union([
        RoundCone((-19, -2, 93), (-35, 1, 76), 6.8, 5.8),
        RoundCone((-35, 1, 76), (-27, -7, 62), 5.8, 5.4),
        Sphere((-26.5, -7.5, 61.5), 6.6),
    ], k=3.0)
    # Bras droit (côté +X) : brandit la cuillère en bois
    main_d = (29.0, -25.0, 90.0)
    bras_d = Union([
        RoundCone((19, -2, 93), (34, -10, 81), 6.8, 5.8),
        RoundCone((34, -10, 81), main_d, 5.8, 5.4),
        Ellipsoid(main_d, (6.8, 6.4, 7.2)),
    ], k=3.0)

    corps_base = Union([tronc, jambes, bras_g, bras_d], k=4.0)

    # ---- Tête (grosse tête "chibi") ---------------------------------------
    crane = Ellipsoid((0, 0, 125), (23.5, 22, 22))
    museau = RoundCone((0, -9, 120), (0, -37, 117.0), 14.5, 5.6)
    joues = Union([Sphere((-12, -16, 116.5), 9.3), Sphere((12, -16, 116.5), 9.3)])
    menton = Ellipsoid((0, -28.5, 109.6), (8.6, 8.4, 4.4))  # mâchoire : support du sourire
    pommettes = Union([Sphere((sx * 11.8, -20.5, 121.5), 5.6) for sx in (-1, 1)])
    tete = Union([crane, museau, joues, menton, pommettes], k=4.0)

    nez = Ellipsoid((0, -42.0, 118.3), (4.8, 4.0, 4.0))

    # Yeux + pupilles (placés sur la surface réelle de la tête)
    yeux, pupilles = [], []
    for s in (-1, 1):
        ex, ez = s * 10.0, 130.5
        ey = surface_y(tete, ex, ez) + 2.0
        yeux.append(Ellipsoid((ex, ey, ez), (5.8, 5.4, 6.6)))
        n = np.array([s * 0.22, -1.0, 0.05]); n /= np.linalg.norm(n)
        pupilles.append(Sphere(np.array([ex, ey, ez + 1.4]) + 3.8 * n, 3.2))
    yeux = Union(yeux); pupilles = Union(pupilles)
    # Sourcils (expression)
    sourcils = []
    for s in (-1, 1):
        yb = surface_y(tete, s * 10.0, 139.0)
        sourcils.append(RoundCone((s * 5.5, yb + 1.2, 138.0), (s * 14.5, yb + 2.8, 139.5), 1.4, 1.1))
    sourcils = Union(sourcils)

    # Grand sourire : bouche ouverte à l'avant (dents + langue) prolongée par un
    # sillon qui remonte le long du museau jusqu'aux joues (coins relevés + fossettes)
    PROF = 2.8
    bouche = Sub(Crescent((0.0, 113.94), 6.94, (0.0, 120.51), 11.11, -60.0, -14.0),
                 Offset(tete, -PROF))
    yb0 = surface_y(tete, 0.0, 107.6)
    langue = Ellipsoid((0.0, yb0 + PROF - 0.1, 107.2), (3.8, 2.0, 1.4))
    yb1 = surface_y(tete, 0.0, 109.0)
    dents = Union([Box((sx - 1.25, yb1 + 0.4, 107.6), (sx + 1.25, yb1 + PROF + 0.4, 110.2), rb=0.45)
                   for sx in (-1.35, 1.35)])
    sillons, fossettes = [], []
    for sx in (-1, 1):
        pts = [np.array([sx * 6.3, surface_y(tete, sx * 6.3, 111.3) + 0.3, 111.3])]
        for (yy, zz) in ((-30.0, 112.0), (-26.5, 113.2), (-23.5, 115.0), (-21.5, 117.2)):
            pts.append(np.array([surface_x(tete, sx, yy, zz) - sx * 0.25, yy, zz]))
        rr = [1.15, 1.1, 1.05, 1.0, 0.95]
        sillons.append(Chain(catmull_rom(pts, 6), np.interp(np.linspace(0, 4, 25), range(5), rr)))
        fossettes.append(Sphere(pts[-1] + np.array([0, 0.3, 0.4]), 1.5))
    sillons = Union(sillons); fossettes = Union(fossettes)

    # Moustaches (Ø 2,4 mm : imprimables ; supports arborescents conseillés)
    moust = []
    for s in (-1, 1):
        for dz, dy, oz in ((1.6, 1.0, 3.0), (-1.0, -0.5, -2.5)):
            a = (s * 6.5, -34.0 + dy, 118.0 + dz)
            b = (s * 19.5, -31.0 + dy, 118.0 + dz + oz)
            moust.append(RoundCone(a, b, 1.3, 1.15))
    moust = Union(moust)

    # Oreilles : grands disques inclinés avec creux intérieur
    oreilles = []
    for s in (-1, 1):
        R = rot_z(s * 28) @ rot_y(s * 40)
        c = np.array([s * 25.5, 3.0, 137.0])
        ext = Ellipsoid(c, (12.5, 3.6, 14.5), R)
        creux = Ellipsoid(c + R @ np.array([0, -2.6, 0.8]), (9.0, 2.4, 10.8), R)
        oreilles.append(Sub(ext, creux, k=0.8))
    oreilles = Union(oreilles)

    # ---- Vêtements ---------------------------------------------------------
    # Tablier : couche de 1,6 mm sur l'avant du tronc (bavette + jupe)
    zone_tablier = Union([
        Box((-31, -40, 27), (31, -3.5, 79)),
        Box((-13, -40, 78), (13, -3.5, 89.5)),
    ])
    tablier = Inter(Offset(tronc, 1.6), zone_tablier, k=0.6)
    poche = Inter(Offset(tronc, 2.8), Box((-9, -40, 44), (9, -3, 56)), k=0.8)
    ceinture = Inter(Offset(tronc, 1.2), Box((-40, -40, 65.5), (40, 40, 69.5)), k=0.6)
    # Noeud du tablier dans le dos
    ys_ = np.arange(60, 0, -0.05)
    d = tronc(np.stack([np.zeros_like(ys_), ys_, np.full_like(ys_, 67.5)], 1))
    ydos = float(ys_[np.argmax(d < 0)])
    noeud_dos = Union([
        Sphere((0, ydos + 1.5, 67.5), 3.2),
        Ellipsoid((-6.5, ydos + 1.0, 69.0), (5.5, 2.2, 3.4), rot_y(-20)),
        Ellipsoid((6.5, ydos + 1.0, 69.0), (5.5, 2.2, 3.4), rot_y(20)),
    ], k=1.0)

    # Foulard noué autour du cou (pointes visibles sur la bavette)
    foulard_bande = Inter(Offset(tronc, 2.6), Box((-40, -40, 97.0), (40, 40, 104.0)), k=1.2)
    yf = surface_y(tronc, 0.0, 100.5) - 2.4
    yf2 = surface_y(tronc, 0.0, 91.0)
    foulard_noeud = Union([
        Sphere((0, yf, 100.0), 4.6),
        Ellipsoid((-4.0, yf2 - 1.6, 92.0), (3.6, 2.2, 7.5), rot_y(22) @ rot_x(-12)),
        Ellipsoid((4.0, yf2 - 1.6, 92.0), (3.6, 2.2, 7.5), rot_y(-22) @ rot_x(-12)),
    ], k=1.2)
    foulard = Union([foulard_bande, foulard_noeud], k=0.8)

    # Cuillère en bois tenue dans la main droite
    cuillere = Union([
        RoundCone((main_d[0] - 0.3, main_d[1] + 0.3, 75.0),
                  (main_d[0] + 0.6, main_d[1] - 0.8, 136.0), 2.6, 2.4),
        Ellipsoid((main_d[0] + 0.7, main_d[1] - 1.0, 142.5), (6.2, 2.8, 8.6)),
    ], k=1.5)

    # Queue enroulée posée sur le socle (courbe lisse)
    ctrl = [(0, 20, 42), (0, 31, 27), (3, 39, 16.5), (13, 41, 11.2), (25, 35, 10.8),
            (34, 26, 10.4), (38, 14, 10.0), (36, 3, 9.6), (31, -4, 9.3)]
    rctrl = [5.6, 5.0, 4.5, 4.0, 3.6, 3.2, 2.8, 2.4, 2.1]
    pts = catmull_rom(ctrl, 8)
    rad = np.interp(np.linspace(0, len(ctrl) - 1, len(pts)), np.arange(len(ctrl)), rctrl)
    queue = Chain(pts, rad)

    # ---- Légumes de ratatouille sur le socle -------------------------------
    tc = np.array([-30.0, -25.0])
    tomate = Union([
        Ellipsoid((tc[0], tc[1], 13.6), (8.0, 8.0, 6.6)),
        RCylinder(tc, 1.1, 19.0, 22.3, rb=0.4),
    ] + [Ellipsoid((tc[0] + 2.6 * np.cos(np.radians(a)), tc[1] + 2.6 * np.sin(np.radians(a)), 20.0),
                   (3.4, 1.3, 0.9), rot_z(a)) for a in range(0, 360, 72)], k=0.6)

    # Aubergine : bulbe + col + calice étoilé + pédoncule
    aR = rot_z(-35)
    ac = np.array([15.0, -36.0, 13.6])
    L = lambda v: ac + aR @ np.array(v, float)
    sepales = [Ellipsoid(L((-8.6, 3.4 * np.cos(np.radians(a)), 0.6 + 3.4 * np.sin(np.radians(a)))),
                         (4.2, 1.9, 1.0), aR @ rot_x(a)) for a in range(0, 360, 72)]
    aubergine = Union([
        Union([Ellipsoid(L((0, 0, 0)), (9.0, 6.6, 6.2), aR),
               Ellipsoid(L((-7.5, 0, 0.5)), (5.0, 4.4, 4.2), aR)], k=3.0),
        Union([Ellipsoid(L((-11.0, 0, 0.6)), (2.6, 3.6, 3.6), aR)] + sepales, k=0.8),
        RoundCone(L((-12.5, 0, 0.7)), L((-17.5, 0, 1.8)), 1.8, 1.3),
    ], k=0.6)

    # Rondelles de courgette (avec cercle de graines gravé)
    courgettes = []
    for (cx, cy) in ((-9.0, -40.5), (-19.5, -37.5)):
        tr = RCylinder((cx, cy), 5.8, 7.0, 11.0, rb=1.0)
        anneau = Sub(RCylinder((cx, cy), 4.2, 10.4, 12.0), RCylinder((cx, cy), 3.2, 10.0, 12.5))
        courgettes.append(Sub(tr, anneau))
    courgettes = Union(courgettes)

    # ---- Toque : bandeau plissé + champignon bouffant ----------------------
    Z_TOQUE = 139.0
    R_TOQUE = 19.5
    bandeau = RCylinder((0, 0), R_TOQUE, Z_TOQUE, 168.0, rb=1.2, wave_n=18, wave_a=0.55)
    bouffant = Union(
        [Ellipsoid((0, 0, 180.0), (26.5, 26.5, 17.0)), Sphere((0, 0, 189.0), 13.5)]
        + [Sphere((18.5 * np.cos(np.radians(a)), 18.5 * np.sin(np.radians(a)), 184.0), 10.5)
           for a in range(0, 360, 45)], k=5.0)
    toque = Union([bandeau, bouffant], k=4.0)

    # ---- Assemblage --------------------------------------------------------
    visage = Sub(Union([corps_base, tete], k=6.0), bouche, k=0.9)
    visage = Sub(visage, Union([sillons, fossettes]), k=0.6)
    figurine = Union([
        visage, langue, dents,
        nez, yeux, pupilles, sourcils, oreilles, moust,
        tablier, poche, ceinture, noeud_dos, foulard,
        cuillere, queue,
    ], k=0.8)
    decor = Union([socle, tomate, aubergine, courgettes])
    corps = Union([figurine, decor], k=1.5)

    parts.update(corps=corps, toque=toque, Z_TOQUE=Z_TOQUE, R_TOQUE=R_TOQUE)
    return parts


def build_variants():
    p = build_character()
    corps, toque, zt, rt = p["corps"], p["toque"], p["Z_TOQUE"], p["R_TOQUE"]
    monobloc = Union([corps, toque], k=0.0)

    # Version 2 pièces : tête arasée sous la toque + ergot Ø10 mm, toque avec logement
    jeu = 0.25
    arase = RCylinder((0, 0), rt + 0.8, zt, 260.0)
    ergot = RCylinder((0, 0), 5.0, zt - 3.0, zt + 8.0, rb=0.8)
    corps2 = Union([Sub(corps, arase), ergot])
    logement = RCylinder((0, 0), 5.0 + jeu, zt - 1.0, zt + 8.6, rb=0.6)
    toque2 = Sub(Inter(toque, HalfSpaceZ(zt)), logement)
    return {"monobloc": monobloc, "corps": corps2, "toque": toque2}


# --------------------------------------------------------------------------
# Échantillonnage + maillage
# --------------------------------------------------------------------------
def sample(node, lo, hi, step, block=48):
    xs = np.arange(lo[0], hi[0] + step, step)
    ys = np.arange(lo[1], hi[1] + step, step)
    zs = np.arange(lo[2], hi[2] + step, step)
    vol = np.empty((len(xs), len(ys), len(zs)), np.float32)
    for i in range(0, len(xs), block):
        for j in range(0, len(ys), block):
            for k in range(0, len(zs), block):
                X, Y, Z = np.meshgrid(xs[i:i + block], ys[j:j + block], zs[k:k + block], indexing="ij")
                P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], 1)
                blo = np.array([xs[i], ys[j], zs[k]])
                bhi = np.array([xs[min(i + block, len(xs)) - 1], ys[min(j + block, len(ys)) - 1],
                                zs[min(k + block, len(zs)) - 1]])
                vol[i:i + block, j:j + block, k:k + block] = node.ev(P, blo, bhi).reshape(X.shape)
    # bordure extérieure forcée -> maillage toujours fermé
    vol[0], vol[-1] = BIG, BIG
    vol[:, 0], vol[:, -1] = BIG, BIG
    vol[:, :, 0], vol[:, :, -1] = BIG, BIG
    return vol, np.array([xs[0], ys[0], zs[0]])


def decimate(m, target_faces):
    """Décimation quadrique préservant la topologie (pymeshlab), repli fast-simplification."""
    try:
        import pymeshlab
        ms = pymeshlab.MeshSet()
        ms.add_mesh(pymeshlab.Mesh(m.vertices, m.faces))
        ms.meshing_decimation_quadric_edge_collapse(
            targetfacenum=int(target_faces), qualitythr=0.5, preserveboundary=True,
            preservenormal=True, preservetopology=True, optimalplacement=True,
            planarquadric=True, autoclean=True)
        mm = ms.current_mesh()
        m2 = trimesh.Trimesh(mm.vertex_matrix(), mm.face_matrix(), process=True)
    except Exception as e:  # pragma: no cover
        print("   ! pymeshlab indisponible :", e)
        vv, ff = fast_simplification.simplify(m.vertices, m.faces,
                                              target_reduction=1 - target_faces / len(m.faces))
        m2 = trimesh.Trimesh(vv, ff, process=True)
    if m2.is_watertight and m2.is_winding_consistent:
        return m2
    print("   ! décimation non étanche, maillage plein conservé")
    return m


def mesh_from(node, step, target_faces):
    lo = np.maximum(node.lo - 2.0, [-56, -56, -5.0])
    hi = np.minimum(node.hi + 2.0, [56, 56, 230])
    vol, origin = sample(node, lo, hi, step)
    vol[np.abs(vol) < 1e-4] = 1e-4  # évite les sommets dégénérés (arêtes non-manifold)
    v, f, _, _ = marching_cubes(vol, level=0.0, spacing=(step, step, step))
    v = v + origin
    m = trimesh.Trimesh(v, f, process=True)
    if target_faces and len(m.faces) > target_faces:
        m = decimate(m, target_faces)
    trimesh.repair.fix_normals(m)
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hauteur", type=float, default=200.0, help="hauteur totale en mm")
    ap.add_argument("--pas", type=float, default=0.3, help="résolution de voxel en mm")
    ap.add_argument("--faces", type=int, default=450000, help="faces max par STL")
    ap.add_argument("--pieces", default="monobloc,corps,toque", help="pièces à générer")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "stl"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    variants = build_variants()
    t0 = time.time()
    meshes = {}
    pieces = args.pieces.split(",")
    for name in pieces:
        t = time.time()
        cible = args.faces if name != "toque" else args.faces // 3
        meshes[name] = mesh_from(variants[name], args.pas, cible)
        print(f"{name:9s} : {len(meshes[name].faces):7d} faces  "
              f"étanche={meshes[name].is_watertight}  ({time.time() - t:.0f}s)")

    # Mise à l'échelle uniforme : hauteur totale exacte (socle posé en z=0)
    zmin, zmax = meshes["monobloc"].bounds[:, 2]
    s = args.hauteur / (zmax - zmin)
    for m in meshes.values():
        m.apply_translation([0, 0, -zmin])
        m.apply_scale(s)

    files = {"monobloc": "chef_gratin_monobloc.stl",
             "corps": "chef_gratin_corps.stl",
             "toque": "chef_gratin_toque.stl"}
    for k, fn in files.items():
        if k not in meshes:
            continue
        m = meshes[k]
        if k == "toque":  # posée à plat sur le plateau
            m.apply_translation([0, 0, -m.bounds[0, 2]])
        m.export(os.path.join(args.out, fn))
        ext = m.extents
        print(f"-> {fn:28s} {ext[0]:6.1f} x {ext[1]:6.1f} x {ext[2]:6.1f} mm  "
              f"vol={m.volume / 1000:6.1f} cm3  étanche={m.is_watertight}")
    print(f"échelle appliquée : x{s:.4f}   durée totale {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
