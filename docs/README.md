# Documents

What the project is and how to set it up: the [main README](../README.md). Every command:
[`bridge/README.md`](../bridge/README.md), which also covers the scripts that command the robot
(`bridge/motion_tests/`) and the ones that add an ability to it (`bridge/features/`: head tracking, voice, vision).
The dashboard: [`dashboard/README.md`](../dashboard/README.md).

- [journal.md](journal.md): how the dashboard's design grew, in pictures, the problems that cost us time (cause, fix and lesson), and why some code is the way it is
- [data_catalog.md](data_catalog.md): every input the H2 gives us, by sense (sight, hearing, touch, ...), and how to read each one; `h2-doctor discovery` checks them on the robot
- [head_tracking_runbook.md](head_tracking_runbook.md): every command for the head-tracking demo (camera, YOLO container, head follows), in order, plus troubleshooting
- [cameras.md](cameras.md): where the cameras are (head stereo on the Thor, two wrist cameras on PC2), how to bring them up, test and view them by hand, and Unitree's stereo/depth service (not on our firmware yet)
- [voice.md](voice.md): the H2's speaker, microphone and speech recognition, the L1 + L2 voice modes, and every command to make it speak, listen, and hold a conversation (English or Chinese, local model via Ollama)
- [vendor/camera_driver_readme.md](vendor/camera_driver_readme.md): the camera adapter board's driver readme, copied from the Thor (not our text)
- [robot_findings.md](robot_findings.md): facts about the H2 learned from the bridge's tools and spec sheets (e.g. topics whose readers use the wrong message type, how the Dex5 hand spec maps onto its data), and bugs found in Unitree's SDK with our fixes
- [deploy.md](deploy.md): running `h2-doctor server live` on the Thor at boot (systemd service), the cameras at boot (what is installed, how to undo it), and the milestone tags (`v0.x.0`)
- [robot_models.md](robot_models.md): where the dashboard's H2 URDF and meshes came from, and how their joints match the bridge's
- [samples/](samples/README.md): a short recording for trying the project without a robot
