"""Recognize the OBS scene and split composite or side-by-side recordings."""

import config
import configparser
import re



def scene_for(path, obs=None):
    cfg = config.load()
    obs = obs or config.path("obs.config", cfg)
    suffix = cfg["obs"]["rightSuffix"]
    for log in sorted((obs / "logs").glob("*.txt"), reverse=True):
        scene = collection = None
        for line in log.read_text(errors="replace").splitlines():
            match = re.search(r"switched to scene( collection)? '([^']+)'", line, re.I)
            if match:
                if match[1]:
                    collection = match[2]
                else:
                    scene = match[2]
            # Replays and full recordings: the scene when the file was written or started.
            if re.search(r"Wrote replay buffer to|Writing .*file '", line) and str(path) in line:
                if collection is None:
                    ini = configparser.ConfigParser(interpolation=None, strict=False)
                    ini.read(obs / "user.ini", encoding="utf-8-sig")
                    collection = ini.get("Basic", "SceneCollection", fallback="")
                return scene, "right" if collection.endswith(suffix) else "left"
    return None, None


# These pixel constants describe the default OBS layout with a lower corner camera.
# Gameplay frame in the 1920x1080 scene: x and width; the full height is kept.
# The tight frame (888 px) fills the 1080x1312 area under a 608 px camera.
TIGHT_FRAME = {"left": dict(x=596, w=888), "right": dict(x=436, w=888)}
DEFAULT_FRAME = TIGHT_FRAME


def valid_frame(frame):
    return (
        isinstance(frame, dict)
        and set(frame) == {"x", "w"}
        and type(frame["x"]) == int
        and type(frame["w"]) == int
        and 888 <= frame["w"] <= 1920
        and frame["w"] % 2 == 0
        and 0 <= frame["x"] <= 1920 - frame["w"]
    )


def camera_height(frame):
    """A wider frame is shorter at full width; the camera grows into the space left."""
    if not frame or frame["w"] == 888:
        return 608
    return 1920 - 2 * round(1080 * 1080 / frame["w"] / 2)


def split_graph(side, frame=None, camera_input=None):
    # The overlay frame has a name tag and rounded borders. Inset the camera
    # and shift the gameplay crop away from the lower camera corner.
    # camera_input: the input label of the full-resolution camera file (camera.py),
    # cropped to the same view; without it the overlay is cut from the scene.
    if side == "wide":
        camera = "crop=iw/2:ih:iw/2:0,scale=1080:608"
        game = "crop=iw/2:ih:0:0,scale=2332:1312,crop=1080:1312"
    else:
        x = 88 if side == "left" else 1384
        frame = frame or TIGHT_FRAME[side]
        # The full camera is the overlay scaled by 4, from the overlay's corner (x-16, 738).
        k, ox, oy = (4, x - 16, 738) if camera_input else (1, 0, 0)
        prefix = "scale=1920:1080," if camera_input else ""
        if frame["w"] == 888:
            camera = f"{prefix}crop={448 * k}:{252 * k}:{(x - ox) * k}:{(742 - oy) * k},scale=1080:608"
            game = f"crop=888:1080:{frame['x']}:0,scale=1080:1312"
        else:
            # Crop the camera's sides so the taller camera keeps its proportions.
            height = camera_height(frame)
            width = 2 * round(252 * 1080 / height / 2)
            left = x + (448 - width) // 2
            camera = (
                f"{prefix}crop={width * k}:{252 * k}:{(left - ox) * k}:{(742 - oy) * k},"
                f"scale=1080:{height}"
            )
            game = f"crop={frame['w']}:1080:{frame['x']}:0,scale=1080:{1920 - height}"
    if camera_input:
        return (
            f"[0:v]fps=30,{game},setsar=1[game];"
            f"[{camera_input}]fps=30,{camera},setsar=1[cam];"
            "[cam][game]vstack=inputs=2[portrait];"
        )
    return (
        "[0:v]fps=30,split[a][b];"
        f"[a]{game},setsar=1[game];[b]{camera},setsar=1[cam];"
        "[cam][game]vstack=inputs=2[portrait];"
    )
