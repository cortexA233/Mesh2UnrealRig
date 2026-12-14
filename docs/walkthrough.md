# Recording notes · 实机录制说明

[English README](../README.md) · [中文首页](../README.zh-CN.md) · [Full video](https://raw.githubusercontent.com/cortexA233/Mesh2UnrealRig/main/media/Iron-and-Fox.mp4) · [Measurements](walkthrough-checks.json)

## What the video shows

The walkthrough was recorded in the English Unreal Editor 5.8.3 on Windows with Mesh to Rig 2.0. Both builds started with unweighted Static Mesh assets. The project already contained the studio lighting and Iron's materials. The input FBX and static GLB were imported into separate folders. The recording used Unreal Python to drive the editor, camera, plugin fitting, guide overlays, binding and Sequencer. Titles, settings labels, synthetic English narration, music and subtitles were added during editing. Some waits were removed and some views are cropped or retimed.

- **Iron** uses the Biped profile and Auto skinning. Inspect the hard transition between upper arm and forearm. Move a hand target and lower the pelvis to check the feet.
- **Fox** uses Quadruped and Smooth. Check the four leg branches, then follow the tail from the pelvis to the tip. Compare the weights on a hind thigh and a front lower leg.

The two performances were keyed on the generated Control Rig tracks for this video. They do not use animation imported with the source models.

## Verification

A fresh UE process reopened both Skeletal Meshes, their Skeletons, default Control Rigs and Level Sequences. Each binding passed four isolated motion probes. We then read joint transforms every third display frame at 30 fps, including the first and last frames. Displacements are straight-line distances from the initial position in mesh space.

| Take | Guides | Bones including root | Samples | Moving joint | Maximum | Reference joint | Maximum |
| --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| Iron | 19 | 20 | 111 | `hand_r` | 53.37 cm | `foot_l` | < 0.001 cm |
| Fox | 21 | 22 | 81 | `front_foot_l` | 15.61 cm | `front_foot_r` | < 0.001 cm |

These measurements cover two specific takes. Other poses, mesh intersections and contacts still need review. A second blank project loaded the packaged plugin, passed the built-in acceptance suite and opened the panel with all 19 buttons bound.

## 录制与复核

视频在 Windows 上用英文版 UE 5.8.3 实机录制。摄影棚灯光和 Iron 材质已提前准备，两个角色从无骨骼、无蒙皮权重的静态网格开始。Unreal Python 驱动导入、拟合、引导显示、绑定和 Sequencer。视频经过剪辑、裁切和局部变速，另加设置说明、英文合成旁白、配乐及字幕。

Iron 使用 Biped 和 Auto，重点看上臂、前臂的刚性过渡，以及下蹲时的脚部支撑。狐狸使用 Quadruped 和 Smooth，重点看四条腿、尾部骨链及前后腿权重。两段动作均在新生成的控制器上另设关键帧。

重启 UE 后重新加载两套绑定和序列，四肢分别通过独立运动检查。按 30 fps 的显示帧率每隔 3 帧取样，包含首尾帧。上表记录关节在网格空间中相对首帧的最大直线位移。数据只覆盖示例片段，其他姿势和碰撞仍需另行检查。另在空白工程验收安装包，内置验收脚本通过，面板的 19 个按钮均已绑定命令。

## Model credits · 模型来源

- **Iron** is the robot from the project’s rigging assignment. Its mesh, textures and source project are not distributed here.
- **[Fox](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/Fox)** from Khronos glTF Sample Assets. Model by PixelMannen, 2014 ([CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)). Original rig and animation by tomkranis, 2014, and glTF conversion by @AsoboStudio and @scurest, 2017 ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). [Upstream credits](https://github.com/KhronosGroup/glTF-Sample-Assets/blob/main/Models/Fox/LICENSE.md). For this video, the original skin, skeleton and animations were removed from a copy, the model was scaled by 0.01, and a new rig and motion were created in Unreal. The model file is not included.
- English speech was synthesized locally with Kokoro. The background score was synthesized for this video.
