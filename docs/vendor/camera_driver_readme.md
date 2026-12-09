#### Jetpack version

* Jetpack 7.1

#### Supported Camera Modules

* SHW5G (Monocular, RAW)
  * support max 4 cameras to bring up at the same time
  
* Astra S56 (Stereo, RAW)
  * support max 2 cameras to bring up at the same time

* Astra S36 (Stereo, YUV)
  * support max 2 cameras to bring up at the same time

* SGX-YUV-GMSL2 (Monocular, YUV)

   * SHF3L
      * support max 4 cameras to bring up at the same time

   * SHF3H
      * support max 4 cameras to bring up at the same time


#### Quick Bring Up

1. Connect the Camera to the ports on the adapter board.

   Note: Stereo camera needs an even port (CAM0/2/4/6) and the next port must be free.


   The correspondence between CAM ports and device nodes is as follows:

    ```
    PORT                    DeviceTree Node          DEV NODE                    
    CN2(CAM0)               cam_0                    /dev/video0                 
    CN2(CAM1)               cam_1                    /dev/video1                 
    CN2(CAM2)               cam_2                    /dev/video2                 
    CN2(CAM3)               cam_3                    /dev/video3                 
    
    ```  


2. Copy the driver package to the working directory of the Jetson device, such as “/home/nvidia”

   ```
   /home/nvidia/YUSHU_4A_AGTH_G2Y_7.1
   ```

3. Select camera for cam_0~cam_4

   Enter the driver directory, run the script "generate_camera_overlay.py" to select camera.

   ```
   cd YUSHU_4A_AGTH_G2Y_7.1
   python3 generate_camera_overlay.py
   ```

   for example
   ```   
   nvidia@nvidia:~/YUSHU_4A_AGTH_G2Y_7.1$ python3 generate_camera_overlay.py
   Available models:
     0: shw5g (raw10)
     1: sgx-yuv-gmsl2 (uyvy)
     2: s36 (uyvy)
     3: s56 (raw10)
   
   Select camera for cam_0 (0-3): 3
     Placed stereo pair 's56' on cam_0 and cam_1.
Select camera for cam_2 (0-3): 1
   Select camera for cam_3 (0-3): 1
   
   Selected configurations:
     cam_0 -> s56
     cam_1 -> s56
     cam_2 -> sgx-yuv-gmsl2
     cam_3 -> sgx-yuv-gmsl2
   
  Found cam_0@20
     Found cam_1@21
     Found cam_2@22
     Found cam_3@23
   
   Generated: dts/tegra264-camera-sgcamx4-overlay.dts
   Compiling...
   
   --- Final Port Configuration ---
   Port 0 (cam_0): s56 (raw10)
Port 1 (cam_1): s56 (raw10)
   Port 2 (cam_2): sgx-yuv-gmsl2 (uyvy)
   Port 3 (cam_3): sgx-yuv-gmsl2 (uyvy)
   --- End of Configuration ---
   nvidia@nvidia:~/YUSHU_4A_AGTH_G2Y_7.1$
   ```
   
   After execution, a new DTB file is generated:
   
dts/tegra264-camera-sgcamx4-overlay.dtbo
   
3. Install Kernel image and camera overly file

   ```
   cd YUSHU_4A_AGTH_G2Y_7.1$
   chmod a+x ./install.sh
   ./install.sh
   ```

4. Use the "sudo /opt/nvidia/jetson-io/jetson-io.py" command to select camera overly file

   ```
   sudo /opt/nvidia/jetson-io/jetson-io.py

   1.select "Configure Jetson AGX CSI Connector"
   2.select "Configure for compatible hardware"
   3.select "Jetson Sensing YUSHU_4A_AGTH_G2Y GMSL2X4"
   4.select "Save pin changes"
   5.select "Save and reboot to reconfigure pins"
   ```
   If you are unable to import the device tree using the Jetson-IO tool, please manually modify it using the following method:

   ```
   sudo vim /boot/extlinux/extlinux.conf
   ```

   Modify the selected dtbo file after the "OVERLAYS" field.For example:

   ```
   FDT /boot/dtb/kernel_tegra264-p4071-0000+p3834-0008-nv.dtb
   OVERLAYS /boot/tegra264-camera-sgcamx4-overlay.dtbo
   ```

5. After the device reboot, run the script "load_module.sh".

   5.1 Modify the script "load_modules.sh"

   Follow the "Camera Configuration Instructions.pdf" to modify load_modules.sh for the connected cameras.

   5.2 run the script "load_module.sh".
   ```
   sudo ./load_modules.sh
   ```
   After the module is loaded, the device nodes /dev/video0~video4will be generated.
   
   5.3 Mixed use of 3G mode cameras (with F identifier: XXX-GMSL2F-XXX) and 6G mode cameras (without F identifier)

   If you wish to use the mixed mode, we have provided the following methods in the driver for your use.

   a.Determine the corresponding mode for each camera channel, where 3G is represented by (1) and 6G by (0).

   b.Load the driver manually according to the actual situation.

   ```
   sudo insmod ./ko/max96712.ko
   sudo insmod ko/sgcam-gmsl2.ko enable_3G_0=1,1,0,0 enable_3G_1=0,0,1,1
   ```
   
   enable_3G_0 represents the first input channel. The value `1,1,0,0` indicates that the first and second cameras operate in 3G mode, while the third and fourth cameras operate in 6G mode.
   
   enable_3G_1 represents the second input channel. The value `0,0,1,1` indicates that the first and second cameras operate in 6G mode, while the third and fourth cameras operate in 3G mode.

6. Bring up the camera

   6.1 Install argus_camera
   ```
   sudo apt-get install nvidia-l4t-jetson-multimedia-api
   ```
   After installation, the jetson_multimedia_api folder can be found in the /usr/src directory. Then refer to the documentation "/usr/src/jetson_multimedia_api/argus/README.TXT" to install argus_camera.

   6.2 Bring up RAW Camera Modules

   Start nvargus-daemon in a terminal
   ```
   sudo service nvargus-daemon stop
   export NVCAMERA_NITO_PATH=CONFIG
   sudo -E enableCamInfiniteTimeout=1 nvargus-daemon
   ```

   Start argus_camera in another terminal
   ```
   ## CAM0
   argus_camera -d 0

   ## CAM1
   argus_camera -d 1

   ## CAM2
   argus_camera -d 2

   ## CAM3
   argus_camera -d 3
```
   
   6.3 Bring up YUV Camera Modules

   Run the gst-launch-1.0 in a terminal.
   ```
## CAM0
   gst-launch-1.0 v4l2src device=/dev/video0 ! xvimagesink -ev
   
## CAM1
   gst-launch-1.0 v4l2src device=/dev/video1 ! xvimagesink -ev
   
   ## CAM2
gst-launch-1.0 v4l2src device=/dev/video2 ! xvimagesink -ev
   
## CAM3
   gst-launch-1.0 v4l2src device=/dev/video3 ! xvimagesink -ev
   
   ```
   
7. Camera Trigger Sync

   7.1 Enable camera slave Mode

   Below is a reference configuration to enable camera slave mode:

   ```
# For SHF3L module
   v4l2-ctl -d /dev/video* -c sensor_mode=1,trig_pin=0x00020007,trig_mode=0
   
   # For S56 module
v4l2-ctl -d /dev/video* -c sensor_mode=0,trig_pin=0x00020007,trig_mode=1
   ```
   
These configurations are interpreted as follows:
   
   trig_mode
   ```
0 = Master mode, 1 = Slave mode
   ```

9. Version

   Using the instructions can obtain the version number information.

   ```
   v4l2-ctl -d /dev/video0 -C version
   
   version: 'linux-38.4-jetpack-7.1_S56C_SHF3L_Date20260506_V1.0'
   ```

   

















