import hashlib
import json
import subprocess
import threading
import traceback
import uuid
from pathlib import Path

import customtkinter as ctk
import requests
import minecraft_launcher_lib as mll

INSTANCES_DIR = Path(__file__).parent / "instances"
DATA_DIR = Path.home() / "MyLauncherData"
MC_DIR = DATA_DIR / "minecraft"  # shared: versions, libraries, assets, Java
GAMES_DIR = DATA_DIR / "games"  # one folder per instance: worlds, settings

state = {"status": "Ready", "progress": 0, "max": 1, "busy": False}
API = "https://api.modrinth.com/v2"
HEADERS = {"User-Agent": "MC-Launcher/0.1 (personal hobby launcher)"}


def load_instances():
    instances = []
    for file in sorted(INSTANCES_DIR.glob("*.json")):
        with open(file, encoding="utf-8") as f:
            instances.append(json.load(f))
    return instances


def offline_login(username):
    digest = hashlib.md5(f"OfflinePlayer:{username}".encode()).digest()
    return {
        "username": username,
        "uuid": str(uuid.UUID(bytes=digest, version=3)),
        "token": "",
    }


def get_java_path(version):
    version_json = MC_DIR / "versions" / version / f"{version}.json"
    with open(version_json, encoding="utf-8") as f:
        component = json.load(f)["javaVersion"]["component"]
    return mll.runtime.get_executable_path(component, str(MC_DIR))


def ensure_fabric(version, callbacks):
    loader = mll.fabric.get_latest_loader_version()
    fabric_id = f"fabric-loader-{loader}-{version}"
    installed = [v["id"] for v in mll.utils.get_installed_versions(str(MC_DIR))]
    if fabric_id not in installed:
        state["status"] = "Installing Fabric..."
        mll.fabric.install_fabric(
            version,
            str(MC_DIR),
            loader_version=loader,
            callback=callbacks,
            java=get_java_path(version),
        )
    return fabric_id


def install_mods(inst, game_dir):
    mods_dir = game_dir / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    seen = set()
    skipped = []
    queue = list(inst.get("mods", []))

    while queue:
        project = queue.pop(0)
        if project in seen:
            continue
        seen.add(project)
        state["status"] = f"Mods: checking {project}..."

        try:
            response = requests.get(
                f"{API}/project/{project}/version",
                params={
                    "loaders": json.dumps([inst["loader"]]),
                    "game_versions": json.dumps([inst["minecraft_version"]]),
                },
                headers=HEADERS,
                timeout=30,
            )
            response.raise_for_status()
        except requests.HTTPError:
            skipped.append(project)
            continue
        versions = response.json()
        releases = [v for v in versions if v["version_type"] == "release"]
        versions = releases or versions
        if not versions:
            skipped.append(project)
            continue

        latest = versions[0]
        for dep in latest["dependencies"]:
            if dep["dependency_type"] == "required" and dep["project_id"]:
                queue.append(dep["project_id"])

        file = next((f for f in latest["files"] if f["primary"]), latest["files"][0])
        target = mods_dir / file["filename"]
        if not target.exists():
            state["status"] = f"Mods: downloading {file['filename']}..."
            download = requests.get(file["url"], headers=HEADERS, timeout=120)
            download.raise_for_status()
            target.write_bytes(download.content)

    return skipped


def launch_worker(inst, username):
    try:
        version = inst["minecraft_version"]
        state["status"] = f"Installing Minecraft {version}..."
        callbacks = {
            "setStatus": lambda text: state.update(status=text),
            "setProgress": lambda value: state.update(progress=value),
            "setMax": lambda value: state.update(max=max(value, 1)),
        }
        mll.install.install_minecraft_version(
            version, str(MC_DIR), callback=callbacks
        )

        launch_id = version
        skipped = []
        if inst.get("loader") == "fabric":
            launch_id = ensure_fabric(version, callbacks)
            skipped = install_mods(inst, GAMES_DIR / inst["name"])

        game_dir = GAMES_DIR / inst["name"]
        game_dir.mkdir(parents=True, exist_ok=True)

        options = offline_login(username)
        options["gameDirectory"] = str(game_dir)
        options["jvmArguments"] = [
            f"-Xms{inst['memory_mb']}M",
            f"-Xmx{inst['memory_mb']}M",
        ]

        command = mll.command.get_minecraft_command(launch_id, str(MC_DIR), options)
        state["status"] = f"Starting {inst['name']}..."
        subprocess.Popen(command, cwd=game_dir)
        state["status"] = f"Launched {inst['name']}"
        if skipped:
            state["status"] += f" (no compatible version: {', '.join(skipped)})"
    except Exception as error:
        traceback.print_exc()
        state["status"] = f"Error: {error}"
    finally:
        state["busy"] = False


def on_play(inst):
    if state["busy"]:
        return
    state["busy"] = True
    state["progress"] = 0
    username = username_entry.get().strip() or "Player"
    threading.Thread(
        target=launch_worker, args=(inst, username), daemon=True
    ).start()


def refresh():
    status_label.configure(text=state["status"])
    progress_bar.set(min(state["progress"] / state["max"], 1))
    app.after(200, refresh)


ctk.set_appearance_mode("dark")

app = ctk.CTk()
app.title("My Launcher")
app.geometry("800x560")

progress_bar = ctk.CTkProgressBar(app)
progress_bar.set(0)
progress_bar.pack(side="bottom", fill="x", padx=40, pady=(0, 20))

status_label = ctk.CTkLabel(app, text="Ready")
status_label.pack(side="bottom", pady=5)

title = ctk.CTkLabel(app, text="Minecraft Launcher", font=("Arial", 28, "bold"))
title.pack(pady=15)

username_entry = ctk.CTkEntry(app, placeholder_text="Username", width=220)
username_entry.pack(pady=(0, 10))

for inst in load_instances():
    card = ctk.CTkFrame(app)
    card.pack(pady=8, padx=40, fill="x")

    name = ctk.CTkLabel(card, text=inst["name"], font=("Arial", 20, "bold"))
    name.pack(side="left", padx=20, pady=15)

    version = ctk.CTkLabel(card, text=f"Minecraft {inst['minecraft_version']}")
    version.pack(side="left")

    play = ctk.CTkButton(
        card, text="Play", width=100, command=lambda i=inst: on_play(i)
    )
    play.pack(side="right", padx=20)

refresh()
app.mainloop()