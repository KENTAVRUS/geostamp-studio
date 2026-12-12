import random
from collections import defaultdict
from math import cos, floor, radians, sin

from pyproj import Geod, Transformer
from shapely import constrained_delaunay_triangles, contains_xy, get_parts, union_all
from shapely import transform as transform_xy
from shapely.geometry import Point, shape


def transform(func, geometry):
    return transform_xy(geometry, func, interleaved=False)


project = Transformer.from_crs(4326, 6933, always_xy=True).transform
inverse = Transformer.from_crs(6933, 4326, always_xy=True).transform
earth = Geod(ellps="WGS84")


def distance(a, b):
    return earth.inv(*a, *b)[2]


def regions(features):
    result = []
    for i, f in enumerate(features, 1):
        p = shape(f["geometry"])
        if p.geom_type != "Polygon" or not p.is_valid or p.is_empty:
            raise ValueError(
                f"Некорректная геометрия области {i}. Проверьте пересечения границ."
            )
        x, y, u, v = p.bounds
        if x < -180 or u > 180 or y < -85 or v > 85 or u - x > 180:
            raise ValueError(
                "Разделите полигон на локальные области в пределах широт ±85°."
            )
        props = f.get("properties") or {}
        result.append((props.get("name") or f"Зона {i}", bool(props.get("exclude")), p))
    return result


def generate(n: int, c: dict, fixed=(), stop=lambda: False):
    zones = regions(c["zones"])
    banned = union_all([p for _, ex, p in zones if ex])
    allowed = [(name, p.difference(banned)) for name, ex, p in zones if not ex]
    if not allowed or any(p.is_empty for _, p in allowed):
        raise ValueError("Нарисуйте доступную территорию вне исключений")
    equal = c["distribution"] == "equal"
    rng = random.Random(c["seed"] or None)
    margin, space = c["margin"], c["space"]
    if not 1 <= c["precision"] <= 8 or min(margin, space) < 0:
        raise ValueError("Проверьте точность и расстояния")

    def mesh(poly):
        tris = list(get_parts(constrained_delaunay_triangles(transform(project, poly))))
        return [list(t.exterior.coords)[:3] for t in tris], [t.area for t in tris]

    meshes = (
        [mesh(p) for _, p in allowed]
        if equal
        else [mesh(union_all([p for _, p in allowed]))]
    )
    cell = defaultdict(list)
    seen = set()

    def register(pt):
        if pt in seen:
            return False
        if space:
            lon, lat = map(radians, pt)
            a, b, d = [
                floor(6300000 * t / space)
                for t in (cos(lon) * cos(lat), sin(lon) * cos(lat), sin(lat))
            ]
            for i in range(a - 1, a + 2):
                for j in range(b - 1, b + 2):
                    for k in range(d - 1, d + 2):
                        if any(
                            distance(pt, q) < space for q in cell.get((i, j, k), ())
                        ):
                            return False
            cell[a, b, d].append(pt)
        seen.add(pt)
        return True

    for p in fixed:
        if not register(tuple(p)):
            raise ValueError("Конфликт существующих точек")
    result = []
    for i in range(n):
        idx = i % len(meshes)
        tris, areas = meshes[idx]
        for attempt in range(3000):
            if stop():
                raise ValueError("Генерация отменена")
            a, b, d = rng.choices(tris, areas)[0]
            u, v = rng.random(), rng.random()
            if u + v > 1:
                u, v = 1 - u, 1 - v
            pt = tuple(
                round(t, c["precision"])
                for t in inverse(
                    *[(1 - u - v) * a[j] + u * b[j] + v * d[j] for j in (0, 1)]
                )
            )
            candidates = [allowed[idx]] if equal else allowed
            match = next(
                ((name, p) for name, p in candidates if contains_xy(p, *pt)), None
            )
            if not match:
                continue
            name, poly = match
            if margin:
                x, y = pt
                # Local tangent plane in metres, with scale from WGS84.
                sx = distance(pt, (x + 0.001, y)) * 1000
                sy = distance(pt, (x, y + 0.001)) * 1000
                from shapely.affinity import scale

                if scale(poly.boundary, sx, sy, origin=pt).distance(Point(pt)) < margin:
                    continue
            if register(pt):
                result.append((pt, name))
                break
        else:
            raise ValueError(
                f"Размещено {i} из {n}. Увеличьте область или ослабьте ограничения."
            )
    return result
