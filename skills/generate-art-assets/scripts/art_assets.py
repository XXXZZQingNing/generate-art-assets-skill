#!/usr/bin/env python3
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from art_assets_lib.cli import main
from art_assets_lib.config import default_config, default_config_path, load_config, redact_secrets, save_config
from art_assets_lib.cutout import remove_background
from art_assets_lib.falai import dense_perception, generate_svg, upsample_image
from art_assets_lib.images import generate_image
from art_assets_lib.layers import decompose_layers
from art_assets_lib.manifest import ManifestError, validate_manifest_data
from art_assets_lib.runner import run_manifest
from art_assets_lib.runninghub import generate_gif
from art_assets_lib.three_d import animate, convert, generate_3d, rig
from art_assets_lib.ui import start_config_ui_server
from art_assets_lib.videos import (
    delete_video_task,
    download_video_task,
    generate_video,
    get_video_task,
    list_video_tasks,
)


if __name__ == "__main__":
    main()
