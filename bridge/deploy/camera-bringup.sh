#!/bin/sh
# Camera bring-up for the H2's head cameras on the Jetson Thor, run once at boot by
# h2-camera-bringup.service (as root). Runs the vendor's two scripts, which are needed after
# each reboot (docs/CAMERAS.md, "Bring-up"): set the I2C bus, then load the GMSL2 camera drivers.
#
#   camera-bringup.sh <unitree dir>      # e.g. /home/unitree/.Unitree
#
# Skips everything if the camera driver is already loaded (a second run would fail on insmod).
# Reads and changes nothing else; it never touches the robot's motors.
set -eu

UNITREE_DIR="${1:?usage: camera-bringup.sh <unitree dir, e.g. /home/unitree/.Unitree>}"
DRIVER_DIR="$UNITREE_DIR/YUSHU_4A_AGTH_G2Y_7.1"
# The GMSL2 camera driver (vendor readme: insmod ko/sgcam-gmsl2.ko); lsmod shows - as _.
MODULE="sgcam_gmsl2"

if lsmod | grep -q "^$MODULE "; then
    echo "camera driver $MODULE already loaded: nothing to do"
    exit 0
fi

echo "setting up the camera I2C bus ($UNITREE_DIR/set_i2c3.sh)"
cd "$UNITREE_DIR" && ./set_i2c3.sh

echo "loading the camera drivers ($DRIVER_DIR/load_modules.sh)"
cd "$DRIVER_DIR" && ./load_modules.sh

if lsmod | grep -q "^$MODULE "; then
    echo "camera driver $MODULE loaded"
else
    echo "camera driver $MODULE still not loaded after the bring-up" >&2
    exit 1
fi
