"""Light and dark colors. The interface asks for a light color and gets the active one."""
import colorsys
import re

mode = "light"
RED = "#c62828"      # The logo red, dark enough for white words on it.
FILL, FILL_HOVER = "#c52727", "#a51d1d"   # Red behind white words: the same in light and dark.
DARK = {
    "#ffffff": "#1f1f1f", "#f3f3f3": "#141414", "#e6e6e6": "#0e0e0e", "#f5f5f5": "#262626", "#fafafa": "#232323",
    "#f2f2f2": "#202020", "#ececec": "#2a2a2a", "#1f2328": "#e8eaed", "#5f6368": "#a8adb3", "#45484c": "#c4c7cc",
    "#80868b": "#9aa0a6", "#a6a6a6": "#6a6a6a", "#c2c2c2": "#4a4a4a", "#b9b9b9": "#4a4a4a",
    "#e2e2e2": "#333333", "#e0e0e0": "#333333", "#d4d4d4": "#3d3d3d", "#d6d6d6": "#3d3d3d", "#cdcdcd": "#444444",
    "#d0d0d0": "#444444", "#cfcfcf": "#444444", "#d9d9d9": "#3a3a3a",
    "#c62828": "#ff6b6b", "#b71c1c": "#ff8a80", "#a61f1f": "#ffb3ad", "#d43a3a": "#ff6b6b", "#e05252": "#ff8a80",
    "#e57373": "#ff8a80", "#fbe3e3": "#4a2323", "#fdecec": "#3a2020", "#fdf1f1": "#2e1c1c", "#fbeaea": "#3a2020",
    "#f5cccc": "#5a2a2a", FILL: FILL, FILL_HOVER: FILL_HOVER,
}


def color(value):
    if mode == "light" or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return value
    value = value.lower()
    if value in DARK:
        return DARK[value]
    r, g, b = (int(value[i:i+2], 16)/255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    if l > .8:
        l, s = .13 + (1-l)*.6, min(s, .38)
    elif l < .3:
        l = .9
    else:
        l, s = max(l, .7), min(s, .8)
    return "#" + "".join(f"{round(v*255):02x}" for v in colorsys.hls_to_rgb(h, l, s))


def sheet(text):
    """Convert a style sheet. Primary buttons and tooltips look the same in both modes."""
    if mode == "light":
        return text
    result = []
    for line in text.split("\n"):
        if "#primary" not in line and "QToolTip" not in line:
            line = line.replace("background:white", "background:#ffffff").replace("/up.svg", "/up-dark.svg").replace("/down.svg", "/down-dark.svg")
            line = re.sub(r"#[0-9a-fA-F]{6}\b", lambda m: color(m[0]), line)
        result.append(line)
    return "\n".join(result)
