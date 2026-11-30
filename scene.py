"""Procedural pinhole scene and illustrative sensor views. No image inference."""
from dataclasses import replace
from math import cos, exp, radians, sin, tan

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SIZE = (960, 540)
PALETTE = {0: (115, 174, 210), 1: (73, 107, 65), 2: (105, 111, 119), 3: (193, 161, 111), 4: (36, 82, 58), 5: (48, 110, 168)}


def project(points, s, down=False):
    pitch = radians(90 if down else 22)
    width, height = SIZE
    focal = width / (2 * tan(radians(s.hfov_deg / 2)))
    result = []
    for x, y, z in points:
        dz = z - s.altitude_m
        depth = y * cos(pitch) - dz * sin(pitch)
        vertical = y * sin(pitch) + dz * cos(pitch)
        if depth <= 1:
            return None
        result.append((int(np.clip(width / 2 + focal * x / depth, -5000, 5000)),
                       int(np.clip(height / 2 - focal * vertical / depth, -5000, 5000))))
    return result


def world(s):
    rng = np.random.default_rng(s.seed)
    spacing = {"Urban": 45, "Suburban": 65, "Built rural": 135, "Open field": 400}[s.environment]
    objects = []
    offset = (s.elapsed_s * s.speed_mps) % spacing
    for x_base in range(-450, 451, spacing):
        for y_base in range(-250, 1700, spacing):
            x = float(x_base + rng.uniform(-10, 10))
            y = float(y_base + rng.uniform(-10, 10) - offset)
            if abs(x) < 28 or abs(y - 35) < 20:
                continue
            width = float(rng.uniform(12, 22))
            length = float(rng.uniform(14, 26))
            height = float(rng.uniform(12, 55) if s.environment == "Urban" else rng.uniform(4, 10))
            objects.append((x, y, width, length, height, "building"))
    # A nearby reference structure keeps the low-altitude nadir footprint useful.
    if s.environment != "Open field":
        objects.append((28., -18. - offset / 3, 16., 20., 7., "building"))
    for i in range(160):
        objects.append((float(rng.uniform(-550, 550)), float(rng.uniform(-200, 1700) - offset),
                        5., 5., float(rng.uniform(6, 15)), "tree"))
    return sorted(objects, key=lambda item: item[1], reverse=True)


def render_base(s, down=False):
    image = Image.new("RGB", SIZE, PALETTE[0])
    labels = Image.new("L", SIZE, 0)
    drawing, mask = ImageDraw.Draw(image), ImageDraw.Draw(labels)
    if down:
        drawing.rectangle((0, 0, *SIZE), fill=PALETTE[1])
        mask.rectangle((0, 0, *SIZE), fill=1)
    else:
        focal = SIZE[0] / (2 * tan(radians(s.hfov_deg / 2)))
        horizon = int(SIZE[1] / 2 - focal * tan(radians(22)))
        drawing.rectangle((0, max(0, horizon), SIZE[0], SIZE[1]), fill=PALETTE[1])
        mask.rectangle((0, max(0, horizon), SIZE[0], SIZE[1]), fill=1)
    road = project([(-12, -2000 if down else 5, .1), (12, -2000 if down else 5, .1), (12, 30000, .1), (-12, 30000, .1)], s, down)
    if road:
        drawing.polygon(road, fill=PALETTE[2])
        mask.polygon(road, fill=2)
    cross = project([(-2000, 27, .2), (2000, 27, .2), (2000, 43, .2), (-2000, 43, .2)], s, down)
    if cross:
        drawing.polygon(cross, fill=PALETTE[2])
        mask.polygon(cross, fill=2)
    for y in range(-200 if down else 20, 2000, 22):
        line = project([(0, y, .3), (0, y + 9, .3)], s, down)
        if line:
            drawing.line(line, fill=(220, 211, 160), width=2)
    landmarks = []
    for x, y, w, length, height, kind in world(s):
        if kind == "tree":
            points = project([(x, y, height), (x-5, y, 0), (x+5, y, 0)], s, down)
            if points:
                drawing.polygon(points, fill=PALETTE[4])
                mask.polygon(points, fill=4)
            continue
        roof = [(x, y, height), (x+w, y, height), (x+w, y+length, height), (x, y+length, height)]
        wall = [(x, y, 0), (x+w, y, 0), (x+w, y, height), (x, y, height)]
        for polygon, color in [(wall, (158, 144, 124)), (roof, PALETTE[3])]:
            points = project(polygon, s, down)
            if points:
                drawing.polygon(points, fill=color, outline=(60, 65, 65))
                mask.polygon(points, fill=3)
        points = project(roof, s, down)
        if points:
            landmarks.extend((u,v) for u,v in points if 0 <= u < SIZE[0] and 0 <= v < SIZE[1])
    return image, labels, landmarks


def weather(image, labels, s, thermal=False):
    rng = np.random.default_rng(s.seed)
    array = np.asarray(image).astype(float)
    label_array = np.asarray(labels)
    if thermal:
        # Semantic intensities illustrate apparent contrast, not temperatures or radiometry.
        intensities = np.array([25, 100, 135, 210, 80, 110])[label_array]
        gray = 120 + (intensities - 120) * s.thermal_contrast
        array = np.repeat(gray[..., None], 3, axis=2)
    if s.ground_snow:
        ground = (label_array == 1) | (label_array == 2)
        array[ground] = array[ground] * .2 + np.array([221, 229, 232]) * .8
        if thermal:
            array[ground] = array[ground] * .5 + 65
    if not thermal:
        light = {"Day": 1., "Dusk": .48, "Night lit": .20, "Night unlit": .035}[s.lighting]
        array *= light * s.exposure_ms / 2 * (.85 if s.overcast else 1.)
        if s.lighting == "Night lit":
            roofs = label_array == 3
            array[roofs] = np.minimum(255, array[roofs] * 2 + 15)
    transmission = exp(-(2.0 if thermal else 3.912) * s.altitude_m * 1.5 / s.visibility_m)
    rain = {"None": 0, "Low": 1, "Medium": 2, "High": 3}[s.rain]
    snow = {"None": 0, "Low": 1, "Medium": 2, "High": 3}[s.snow]
    transmission *= 1 - .10 * rain - .12 * snow
    haze = 125 if thermal else (130 if s.lighting == "Day" else 30)
    array = transmission * array + (1-transmission) * haze
    array += rng.normal(0, 3 if thermal else 1.5, array.shape)
    result = Image.fromarray(np.uint8(np.clip(array, 0, 255)))
    # Exposure smear is translated into the display's pixel resolution.
    display_gsd = 2 * s.altitude_m * tan(radians(s.hfov_deg / 2)) / SIZE[0]
    smear = s.speed_mps * s.exposure_ms / 1000 / display_gsd
    if smear > .5:
        result = result.filter(ImageFilter.GaussianBlur(min(6, smear / 2)))
    draw = ImageDraw.Draw(result)
    for i in range(rain * 110):
        x, y = rng.integers(0, SIZE)
        draw.line((int(x), int(y), int(x-4), int(y+14)), fill=(125, 145, 157), width=1)
    for i in range(snow * 170):
        x, y = rng.integers(0, SIZE)
        radius = int(rng.integers(1, 4))
        draw.ellipse((int(x-radius), int(y-radius), int(x+radius), int(y+radius)), fill=(220, 225, 230))
    if s.wet_window:
        result = result.filter(ImageFilter.GaussianBlur(3))
        draw = ImageDraw.Draw(result)
        for i in range(20):
            x, y = rng.integers(0, SIZE)
            draw.ellipse((int(x-12), int(y-18), int(x+12), int(y+18)), outline=(155, 165, 171), width=3)
    # Render the selected sensor sampling before scaling to the display footprint.
    # A slight sampling PSF retains the resolution trend above the display width.
    result = result.filter(ImageFilter.GaussianBlur(SIZE[0] / s.image_width * .5))
    sample_size = (min(SIZE[0], s.image_width), min(SIZE[1], round(s.image_width * SIZE[1] / SIZE[0])))
    result = result.resize(sample_size, Image.Resampling.BOX).resize(SIZE, Image.Resampling.NEAREST)
    return result


def disabled_view(label):
    image = Image.new("RGB", SIZE, (14, 31, 48))
    ImageDraw.Draw(image).text((40, 245), label, fill=(190, 207, 222))
    return image


def image_layers(source, labels, landmarks, quality, enabled, threshold):
    """Illustrative layers for one view, retaining its geometry and modality."""
    if not enabled:
        placeholder = disabled_view("SELECTED CAMERA DISABLED")
        return {name: placeholder for name in ["Source image", "Edge features", "Scene labels", "Candidate tracks"]}
    semantic_array = np.zeros((SIZE[1], SIZE[0], 3), dtype=np.uint8)
    for value, color in PALETTE.items():
        semantic_array[np.asarray(labels) == value] = color
    tracks = source.copy()
    draw = ImageDraw.Draw(tracks)
    count = int(len(landmarks) * quality) if quality >= threshold else 0
    for u, v in landmarks[:count]:
        draw.ellipse((u-4,v-4,u+4,v+4), outline=(78,238,183), width=2)
    return {"Source image": source,
            "Edge features": source.convert("L").filter(ImageFilter.FIND_EDGES),
            "Scene labels": Image.fromarray(semantic_array), "Candidate tracks": tracks}


def views(s, result):
    forward, labels, landmarks = render_base(s)
    down, down_labels, down_landmarks = render_base(s, True)
    visible = weather(forward, labels, s)
    thermal_s = replace(s, image_width=s.thermal_image_width or s.image_width,
        hfov_deg=s.thermal_hfov_deg or s.hfov_deg,
        exposure_ms=s.thermal_exposure_ms if s.thermal_exposure_ms is not None else s.exposure_ms)
    thermal_forward_base, thermal_labels, thermal_landmarks = render_base(thermal_s)
    thermal_down_base, thermal_down_labels, thermal_down_landmarks = render_base(thermal_s, True)
    thermal = weather(thermal_forward_base, thermal_labels, thermal_s, True)
    nadir = weather(down, down_labels, s)
    thermal_down = weather(thermal_down_base, thermal_down_labels, thermal_s, True)
    camera_layers = {
        "Forward visible": image_layers(visible, labels, landmarks, result["qualities"]["Visible cameras"], s.visible, s.quality_threshold),
        "Downward visible": image_layers(nadir, down_labels, down_landmarks, result["qualities"]["Visible cameras"], s.visible, s.quality_threshold),
        "Forward thermal": image_layers(thermal, thermal_labels, thermal_landmarks, result["qualities"]["Thermal camera"], s.thermal, s.quality_threshold),
        "Downward thermal (simulated viewpoint)": image_layers(thermal_down, thermal_down_labels, thermal_down_landmarks, result["qualities"]["Thermal camera"], s.thermal, s.quality_threshold),
    }
    # Retain the legacy downward-layer products for existing consumers.
    legacy = camera_layers["Downward visible" if s.visible or not s.thermal else "Downward thermal (simulated viewpoint)"]
    edges, semantic, tracks = (legacy[name] for name in ["Edge features", "Scene labels", "Candidate tracks"])
    radar = Image.new("RGB", SIZE, (9, 22, 36))
    draw = ImageDraw.Draw(radar)
    for radius in [70, 140, 210, 280, 350, 420]:
        draw.arc((480-radius, 535-radius, 480+radius, 535+radius), 195, 345, fill=(38, 64, 79), width=1)
    rng = np.random.default_rng(s.seed)
    radar_quality = result["qualities"]["Radar"]
    if s.radar:
        for x,y,w,length,height,kind in world(s):
            distance = np.sqrt(x*x+y*y+s.altitude_m**2)
            if distance < 1600 and rng.random() < radar_quality:
                u = int(480 + x * .28)
                v = int(520 - y * .28)
                draw.ellipse((u-3,v-3,u+3,v+3), fill=(82, 219, 192))
        for i in range(int(90 * (1-radar_quality))):
            u,v=rng.integers(100,860),rng.integers(50,500)
            draw.point((int(u),int(v)), fill=(172,117,71))
    else:
        draw.text((390,260), "RADAR DISABLED", fill=(170,183,195))
    if not s.visible:
        visible = disabled_view("VISIBLE CAMERA DISABLED")
        nadir = disabled_view("VISIBLE CAMERA DISABLED")
    if not s.thermal:
        thermal = disabled_view("THERMAL CAMERA DISABLED")
    if not s.visible and not s.thermal:
        edges = disabled_view("NO CAMERA INPUT")
        tracks = disabled_view("NO CAMERA INPUT")
        semantic = disabled_view("NO CAMERA INPUT")
    return {"Reference scene": forward, "Visible forward": visible, "Thermal forward": thermal,
            "Visible downward": nadir, "Radar returns": radar, "Edge features": edges,
            "Scene labels": semantic, "Candidate tracks": tracks, "Camera layers": camera_layers}
