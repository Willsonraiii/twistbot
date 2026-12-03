#!/bin/bash
# One-time install (Linux / WSL Ubuntu)
set -e
sudo apt update
sudo apt install -y ffmpeg fonts-dejavu-core python3-pip
pip install -r requirements.txt --break-system-packages
echo "Install done. Now fill settings.env, then run: ./run.sh"
